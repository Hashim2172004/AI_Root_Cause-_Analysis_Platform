# Proposed architecture and roadmap

The [running stack](../README.md#current-architecture) uses a single API process. This design includes future workers, external integrations and scaling plans.

[Project overview](../README.md) Â· [Delivery plan](development.md)

## 1. Design decision

Use a **modular monolith with separate API and worker processes**. The API owns interactive requests. Workers run slow connector queries and model calls. Both use the same domain code, schema and release artifact. PostgreSQL holds the job queue and incident state so accepting an alert and scheduling work can succeed in one transaction. Scale worker replicas independently. Revisit a dedicated broker if queue contention measurably degrades interactive queries.

Keep high-volume telemetry in the systems that collected it. Store bounded, redacted snapshots and query provenance so a reviewer can inspect what the analysis actually saw after a dashboard changes. This limits duplication, at the cost of depending on source availability for new analyses.

```mermaid
flowchart LR
  U[Investigator] --> UI[React web app]
  UI --> G[HTTPS gateway]
  ID[OIDC provider] <--> A
  AM[Alertmanager] --> G
  CD[Deployment pipeline] --> G
  G --> A[FastAPI]
  A --> DB[(PostgreSQL and job queue)]
  W[Analysis workers] <--> DB
  W --> C[Read-only adapters]
  C --> T[Prometheus / Loki / Tempo]
  W --> S[(Private evidence storage)]
  A --> S
  W --> P[Model adapter and output checks]
  P --> M[Approved LLM endpoint]
  A --> O[OpenTelemetry collector]
  W --> O
```

## 2. Technology choices

| Layer | Proposed stack | Reason |
| --- | --- | --- |
| Web | React, TypeScript, Vite, TanStack Query, Apache ECharts | Typed client, cached incident views, aligned time-series charts |
| Service | Python, FastAPI, Pydantic, SQLAlchemy, Alembic | Shared validation, OpenAPI contract and transactional migrations |
| Work scheduling | PostgreSQL jobs table, Python worker with leased claims | Durable handoff with few infrastructure dependencies |
| Data | Managed PostgreSQL, private S3-compatible object storage | Relational history, searchable metadata and expiring evidence objects |
| Analysis | NumPy, SciPy, versioned rules, provider-neutral structured LLM client | Reproducible comparisons and replaceable text generation |
| Access | OIDC through backend session, managed secrets and encryption keys | Integrates with organization identity and key management |
| Delivery | Docker Compose locally, managed containers in production, Terraform, GitHub Actions | Similar runtime across environments and reviewable infrastructure |
| Operations | OpenTelemetry, Prometheus, Grafana and centralized logs | Trace a request across acceptance, jobs and external calls |

Pin supported versions and commit lockfiles during bootstrap. Choose the cloud and model provider after data handling, region, cost and latency review. Start with SQL filters and full-text search for reviewed incidents. Add semantic retrieval only if replay tests demonstrate a gap.

## 3. Module responsibilities

| Module | Owns | Boundary |
| --- | --- | --- |
| Identity and workspaces | Sessions, memberships, roles, connector permissions | Supplies verified workspace context to each use case |
| Ingestion | Authenticated webhooks, schema mapping, deduplication, timestamps | Produces normalized events and rejects invalid payloads |
| Incident management | Grouping, lifecycle, severity, ownership and timeline | Allows manual split and merge with recorded provenance |
| Connectors | Credentials by reference, source queries, pagination, health | Returns typed evidence or explicit coverage gaps |
| Evidence | Redaction, snapshots, source links, retention, access checks | Supplies immutable evidence IDs for each run |
| Correlation | Baselines, anomalies, release comparisons and dependency paths | Produces candidates with supporting and conflicting evidence |
| AI analysis | Prompt versions, bounded context, output validation, fallback | Drafts explanations and read-only investigation steps |
| Review and reporting | Decisions, contributing factors, actions, searchable incident reports | Only authorized human review can confirm a cause |
| Jobs and audit | Leases, retries, run history, actor and action log | Keeps execution state separate from incident status |

The browser offers an incident queue, incident timeline with evidence drawer, ranked hypotheses with counterevidence, review and action form, and administrator connector health page. Show source freshness and missing data beside results. Poll active runs with backoff and stop at terminal states.

## 4. From alert to reviewed finding

1. **Accept.** Authenticate the source, derive the workspace from its registration, enforce size and rate limits, normalize timestamps to UTC and retain both occurrence and receipt time. In one transaction record the event, incident association and job. Acknowledge after commit. Deduplicate on source delivery ID or a canonical event hash including status and occurrence time.
2. **Group.** Prefer an explicit incident ID. Otherwise group matching open alerts by workspace, environment, service and alert fingerprint within a rolling ten-minute window. Resolutions update their matching alert. Preserve separate incidents across services and link them through dependency evidence. Keep release events as context.
3. **Collect.** Begin with 30 minutes before onset through the latest available point up to 15 minutes after onset. Compare with the preceding hour. Query bounded series, log templates, representative failed and successful traces, and nearby releases. Capture query, time bounds, sampling, counts, retrieval time and source health. Schedule a refresh for incomplete windows. Late data creates a new run.
4. **Compare.** Detect changes using median and median absolute deviation with a minimum effect threshold per metric. For flat baselines use the absolute threshold. Mark sparse series unavailable. Compare affected and unaffected versions where traffic permits. Follow observed trace edges to locate the earliest abnormal dependency. Record clock uncertainty and sampling gaps.
5. **Rank.** Use the transparent rubric below. Supply only redacted, relevant evidence to the model. Treat logs and retrieved text as untrusted data. The model cannot run tools, execute commands, change scores or approve findings.
6. **Validate.** Require a structured response containing the candidate ID, explanation, evidence IDs, counterevidence, unknowns and proposed checks. Reject unknown candidates, cross-run references, unsupported numeric claims and invalid schemas. Render measurements from stored facts. Fall back to deterministic results on rejection, timeout or disabled AI. Reviewers assess whether the cited evidence actually supports the prose.
7. **Review.** An investigator can accept, reject or amend individual hypotheses, record multiple contributing factors, or mark the cause unknown. Save rationale and evidence references. Resolution of service impact and confirmation of cause are independent. Reanalysis preserves previous runs and decisions.

### Initial scoring rubric

Add two points for an observed mechanism connecting the candidate to the failure, two for a discriminating comparison such as an unaffected control version, one for temporal precedence and one for independent corroboration. Subtract two for each direct contradiction. Count repeated copies of one signal once. Store each component and its evidence IDs. Scores express ordering only.

Require a mechanism, at least two distinct evidence types and a score of four or more to show a leading hypothesis. Surface ties as competing explanations. Otherwise show **insufficient evidence**, the observed facts and the next useful check. Calibrate these provisional rules against reviewed incidents before pilot use.

**Example.** A release precedes checkout errors. Failed traces show a timeout in the new client's payment call. Comparable old-version traffic succeeds and a configuration event shows a shorter timeout. Investigate that configuration first. If both versions fail together and payment latency rose before rollout, show that contradiction and investigate the shared dependency.

## 5. Persistence and contracts

Use UUIDs, UTC timestamps and mandatory workspace scope on business records. Composite foreign keys include workspace ID. Index events by workspace, service and occurrence time, incidents by workspace, status and updated time, and runnable jobs by state and next attempt.

| Tables | Essential fields and relationships |
| --- | --- |
| workspaces, users, memberships | Identity issuer and subject, role per workspace |
| connectors, services, service_aliases | Source type, secret reference, environment, canonical service and aliases |
| events, incident_events | Unique connector delivery key, event kind, status, times, fingerprint, redacted attributes, incident links |
| incidents | Service, environment, onset, severity, owner, impact status, resolution time, revision |
| jobs | Unique operation key, state, attempt, due time, lease expiry, claim token, error class |
| analysis_runs | Incident, input cutoff, coverage, rule and prompt versions, model ID, status, duration and usage |
| evidence, run_evidence | Source, query bounds, object key, digest, redacted excerpt, expiry and run links |
| hypotheses, hypothesis_evidence | Run, candidate, score breakdown, explanation, evidence role and next checks |
| reviews, actions, audit_events | Reviewer, decision, rationale, run and hypothesis links, action owner, due date, actor and timestamp |

Use versioned REST under `/v1`. Browser routes derive access from the session and selected membership. Webhooks use source-specific credentials. Return request IDs, stable error codes and cursor pagination for lists.

| Method and path | Behavior |
| --- | --- |
| POST `/webhooks/{connector_id}` | Accept alert or release event, return 202 with receipt ID, reuse receipt on duplicate |
| GET / POST `/incidents` | Filter queue or open a manual investigation |
| GET / PATCH `/incidents/{id}` | Read timeline and current summary or update ownership and impact status using revision checks |
| POST `/incidents/{id}/runs` | Schedule an analysis with an idempotency key, return 202 and run ID |
| GET `/runs/{id}` | Return progress, source coverage, ranked candidates and citations |
| GET `/evidence/{id}` | Check access and return redacted evidence or explicit expiry status |
| POST `/runs/{id}/reviews` | Append decision, rationale, contributing factors and optional actions |
| PATCH `/actions/{id}` | Update assignment, due date or completion |
| GET / POST `/connectors` | List health or register approved source configuration |

## 6. Deployment, controls and recovery

- **Environment separation.** Use independent development, staging and production credentials, databases and buckets. Serve static assets and API on one origin. Keep workers and data services private. Allow outbound traffic only to registered sources and approved providers.
- **Access.** Viewers read authorized incident summaries. Investigators inspect evidence, run analyses and review findings. Administrators manage membership and connectors. Require separate investigator rights for evidence access. Apply database row policies with a non-owner runtime role, scope object reads through the API, use secure session cookies and CSRF checks, and audit sensitive reads and writes.
- **Data minimization.** Allowlist fields and redact before persistence or model submission. Exclude credentials, raw request bodies and personal identifiers. Disable model calls when policy approval or redaction fails. Encrypt transport and storage. Proposed retention is 30 days for snapshots and 365 days for reviewed records and audit history, subject to approval. Purge excerpts alongside objects and mark expired citations.
- **Job reliability.** Claim due jobs using `FOR UPDATE SKIP LOCKED` in a short transaction. Renew leases and check claim tokens before publishing. Enforce unique run outputs. Retry transient errors with backoff and jitter up to three attempts, then quarantine for operator replay. Use source timeouts and per-workspace concurrency and token budgets. Show partial results if one source fails.
- **Operations.** Track intake failures, oldest queued job, run latency, connector coverage, abstention, citation rejection, reviewer overrides and model cost. Keep telemetry content out of application logs. Route platform failures to an independent alert channel to avoid feedback loops.
- **Recovery.** Enable database point-in-time recovery and object versioning with lifecycle expiry. Target at most 15 minutes of data loss and four hours to restore. Rehearse restoration in isolation, reconcile missing snapshots and replay unfinished jobs before reopening intake. Validate targets in staging.
