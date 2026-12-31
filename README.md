# RootScope · AI Root Cause Analysis Platform

RootScope helps on-call engineers investigate application failures. Upload logs, compare failures with changes and incidents, retrieve relevant runbooks and inspect the evidence behind each ranked hypothesis. A human investigator confirms the cause. The core workflow runs without an external generative model.

[Deployment](docs/deployment.md) · [Local development](docs/backend.md) · [Security policy](SECURITY.md) · [Evaluation](docs/evaluation.md) · [Publication checklist](docs/publication.md)

**Release status** — The [security review](docs/security-review.md) lists unresolved container findings. Keep deployments private pending review.

## Run with Docker

Use Docker Compose with Linux containers, uv and Python 3.12 or 3.13. Run these commands from the repository root. The model script downloads the pinned MiniLM and reranker inputs from Hugging Face, checks their SHA-256 hashes and reuses verified files.

```sh
uv sync --locked
uv run --locked python scripts/models.py
uv run --locked python deploy/prepare.py
docker compose build api
docker compose up -d --no-build --wait --wait-timeout 240
uv run --locked python deploy/smoke.py
docker compose run --rm --no-deps migrate python -m apps.api.provision Operations analyst investigator
```

Open [the local HTTPS dashboard](https://localhost:8443) and sign in as `analyst` with the password you chose. Provision an account only once. For the local certificate, follow [the trust instructions](docs/deployment.md). Keep credentials, the generated TLS directory and real logs private. Run `docker compose stop` to stop the stack while preserving the data.

## Current architecture

```mermaid
flowchart LR
    Browser[React dashboard] -->|HTTPS| Edge[Caddy]
    Edge -->|HTTPS| API[FastAPI]
    API -->|TLS| DB[(PostgreSQL)]
    API -->|TLS| Redis[(Redis rate limits)]
    API --> Graph[LangGraph investigation]
    Graph --> RCA[Evidence scoring]
    Graph --> Search[LangChain hybrid search]
    API --> Search
    Search --> Models[MiniLM and cross-encoder]
    Search -->|HTTPS| Qdrant[(Qdrant)]
    Prometheus -->|HTTPS metrics| API
```

FastAPI serves the React build and runs investigations on demand. PostgreSQL stores workspace records and knowledge passages. Qdrant stores vectors and document references. The graph checks log patterns, deployment timing, related incidents and retrieval results before reporting evidence. [Architecture plans](docs/architecture.md) describe possible future connectors and workers separately.

## Try the local development demo

Run [start-local.cmd](start-local.cmd) after backend setup and open [RootScope](http://127.0.0.1:8000/). The demo uses sample records stored only in the tab. Run [create-account.cmd](create-account.cmd) once to provision a local investigator, then [sign in](http://127.0.0.1:8000/#login) for PostgreSQL-backed incidents. The UI supports local sign-in only. Investigations run on demand from the Logs screen and require human review.

The React source lives in [apps/web](apps/web). Use Node 22.12+ and run `npm.cmd --prefix apps/web ci` then `npm.cmd --prefix apps/web run build` from the project root before starting the API. For frontend development use `npm.cmd --prefix apps/web run dev` alongside FastAPI on port 8000. Keep Swagger at [the API documentation URL](http://127.0.0.1:8000/docs).

## Log ingestion

Open [Application logs](http://127.0.0.1:8000/#logs). Select one UTF-8 file up to 5 MiB and 10,000 records. Demo preview sends the file to the local API without saving a batch. Signed-in investigators can store and review normalized records in their workspace. The selector shows the latest 100 uploads. Remove sensitive data first. Pattern-based masking cannot identify every secret.

Try [CSV](examples/logs.csv), [JSON](examples/logs.json), [JSON Lines](examples/processing.jsonl) or [TXT](examples/logs.txt). Use a header in CSV and an object, object array or logs array in JSON. JSONL and NDJSON use one object per nonblank line. TXT attaches recognized exception frames to the preceding message. A failed record rejects the batch. Extra fields and the original file are discarded.

### Processing rules

- Supply a message, optionally a timestamp, service and level. Recognized aliases include msg, log.message, error.message, service.name, @timestamp, ts and log.level. Explicit fields take precedence over inferred values.
- Times use ISO 8601 or Unix seconds and milliseconds. Times without a zone assume UTC. Missing times stay null. Unknown levels default to UNKNOWN when absent. Invalid explicit levels reject the record.
- The engine normalizes Unicode, spacing, terminal colors and level aliases. It extracts environment, request and trace IDs, HTTP status, error code and stack trace where available. Repeated events remain distinct. Source numbers refer to the JSON array index starting at one, the CSV record ending line or the first text line.
- HTTP 401 and 403 map to Authentication. Otherwise the first keyword match wins in this order â€” Authentication, Database, Resource, Network, Deployment, HTTP. Remaining events use HTTP if a status exists and Application otherwise. These rules categorize symptoms and do not establish causation.
- Click a trace ID to isolate it in the current upload. Export JSON includes all matching records across pages. The new context fields are empty on pre-migration uploads. Re-upload the original file to process it again.

Send multipart field `file` to `POST /v1/logs/preview` or authenticated `POST /v1/logs`. Use `GET /v1/logs` and `GET /v1/logs/{upload_id}` with the bearer token and X-Workspace-ID to review saved entries. Restrict preview to local development and configure access controls, rate limits and retention before external deployment.

## Deployment

Use the [single-host deployment guide](docs/deployment.md) for Docker Compose, HTTPS, PostgreSQL, Redis, Qdrant, Prometheus, backups and rollback. The production stack uses separate data volumes and credentials from the local development launcher.

## Evaluation and testing

See [evaluation results and reproduction steps](docs/evaluation.md) for the API and React suites, labeled retrieval and root cause benchmarks, evidence checks and local latency measurements.

## Contributing and reuse

Read [SECURITY.md](SECURITY.md) before staging changes. The repository includes a local secret-scanning hook, GitHub Actions checks and a Dependabot schedule. See [LICENSE](LICENSE) for the current rights notice. Model weights and third-party dependencies are distributed separately under their respective terms.
