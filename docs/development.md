# Development and release plan

[Project overview](../README.md) · [Architecture](architecture.md)

## Proposed monorepo

```text
apps/
  web/src/                 routes, incident views, review forms, generated client
  api/                     FastAPI routes, session handling and dependency wiring
  worker/                  job claims, scheduling and process lifecycle
packages/
  domain/                  incident state, evidence types and scoring rules
  application/             use cases and interfaces for storage, sources and models
  adapters/                PostgreSQL, object store, telemetry and model clients
  analysis/                signal comparison, prompt templates and validators
contracts/                 OpenAPI snapshot, webhook schemas and examples
db/migrations/             Alembic revisions
tests/
  fixtures/                synthetic incidents and expected evidence
  integration/             database, adapter and queue tests
  replay/                  labeled cases and evaluation reports
  e2e/                     browser journeys
infra/                     Compose, Terraform and monitoring configuration
docs/                      architecture, decisions, runbooks and onboarding
.github/workflows/         checks, staging deployment and release
```

This is the target layout for implementation. Keep domain code independent of frameworks. Application services depend on interfaces. API and worker entry points wire concrete adapters. Generate the TypeScript client from reviewed OpenAPI changes. Keep rule and prompt versions tied to the release that produced each result.

## People and sequence

Planning estimate of eight weeks for two backend engineers, one frontend engineer and one data or ML engineer with part-time infrastructure, security and on-call support. Re-estimate after confirming source access and reviewing pilot data. The pilot is the end of this estimate. General availability requires separate approval.

| Window | Lead | Deliverable and exit test |
| --- | --- | --- |
| Week 1 | Product and platform | Confirm pilot, data policy, identifiers and source access. Collect sanitized examples, baseline investigation times and agree on the evaluation rubric. |
| Week 2 | Backend and infrastructure | Bootstrap repository, CI, local services, database, login and workspace policies. A user opens a manual incident and another workspace cannot read it. |
| Weeks 3–4 | Backend and frontend | Deliver alert intake, release events, job execution, metrics and incident timeline. Replay duplicate and out-of-order alerts and restart a worker without duplicating results. |
| Week 5 | Data and backend | Add log and trace retrieval, redaction, comparison rules and evidence links. Demonstrate the checkout failure and a timestamp-only false lead with AI disabled. |
| Week 6 | Data and frontend | Add validated model summaries, counterevidence, review history and action tracking. A fabricated citation triggers fallback and a reviewer can record an unknown cause. |
| Week 7 | Infrastructure and QA | Run load, isolation, retention, restore and replay tests in staging. Resolve release blockers and publish operator runbooks. |
| Week 8 | Pilot lead | Run in shadow mode alongside the team's existing workflow. Compare time and quality, review failures and decide whether to expand, revise or pause. |

Source access and consistent service identifiers are the main dependencies. Start with recorded fixtures while access is pending. Missing identifiers should produce visible gaps. Do not infer service identity from similar names alone.

## First implementation backlog

1. **Bootstrap.** Create the repository layout, Python workspace with uv, frontend with pnpm, lockfiles, linting, example configuration and Compose services for PostgreSQL, S3-compatible storage, mock identity and fixture endpoints. Exclude secrets and live telemetry from Git.
2. **Build a working path.** Seed two workspaces and one checkout alert. Persist the incident and job atomically. Process the job with a fixture connector and display the result in the UI. Test duplicate delivery and cross-workspace rejection.
3. **Replace fixtures incrementally.** Integrate one source at a time using the same contract tests. Verify query bounds, time zones, source links, invalid credentials and unavailable sources.
4. **Add explainable analysis.** Implement the scoring table and abstention tests before enabling model calls. Store the exact rule contributions and run metadata needed to reproduce a ranking.
5. **Close the review loop.** Save human decisions, unresolved questions and follow-up owners. Compare later runs without overwriting prior findings. Export a redacted Markdown incident report.

## Engineering workflow

- Use short-lived branches and reviewed pull requests. Capture changes to storage, trust boundaries and model providers in decision records.
- Run Ruff, mypy, pytest, ESLint, TypeScript checks and Vitest on each change. Run migration and integration tests against real disposable PostgreSQL and object storage. Use Playwright for the main investigator journey.
- CI checks schema drift, dependency vulnerabilities and secret leakage. Run deterministic model stubs in CI. Evaluate approved models separately against a fixed replay set when prompts, rules or models change.
- Build immutable images once, promote the tested digests to staging and production, and use backward-compatible migrations. Roll back the application image or disable AI through configuration. Delay destructive schema cleanup until the previous build is retired.
- Include observability, failure behavior, access tests and operator documentation in each feature's definition of done.

## Pilot scorecard

Proposed acceptance targets require validation with the pilot team. Split historical incidents by time and keep related incidents together to prevent leakage. Hide postmortem conclusions, later fixes and future telemetry from analysis. Use two reviewers to adjudicate disputed labels.

| Measure | Proposed gate |
| --- | --- |
| Ranking quality | On at least 30 held-out incidents with known causes, an accepted cause appears in the first three candidates in at least 80% of cases. Count abstentions as misses here. |
| Restraint | On at least 10 deliberately inconclusive cases, withhold a leading hypothesis in at least 90%. |
| Evidence quality | Every displayed citation resolves to authorized evidence at generation time. Reviewers find support for at least 95% of sampled factual claims. |
| Investigation speed | Reduce median time from alert receipt to a reviewer-rated useful hypothesis by 25% in matched exercises. Record unresolved exercises separately and require no drop in completion rate. |
| Responsiveness | At the assumed burst load, p95 alert acknowledgment under two seconds and p95 first evidence-backed or insufficient-evidence result within two minutes. Report degraded runs separately. |
| Isolation and recovery | Zero unauthorized reads or seeded secret disclosures in tests. Pass duplicate delivery, worker interruption, provider outage and restore drills. |

Report raw counts with percentages. Small samples provide an initial signal only. If labeled history is insufficient, continue shadow evaluation and avoid claims of production accuracy. Compare model-assisted analysis with rules alone on the same cases. Keep the model disabled if it adds cost without improving reviewer outcomes.

## Operational handoff

Before expansion, assign owners for failed job replay, credential rotation, source outages, data deletion and restoration. Document the AI disable switch and the procedure for investigating a misleading recommendation. Record cost per incident, review pilot feedback weekly and prioritize recurring evidence gaps before adding more integrations.
