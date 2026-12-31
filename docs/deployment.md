# RootScope single-host deployment

This Compose stack targets one trusted Linux host with Docker Compose v2 or newer, x86-64 with AVX2, and a private Docker engine. Docker Desktop with Linux containers works for staging. Use a separate project directory, host identity and storage for each environment. Do not reuse local development databases, Docker volumes or keys. PostgreSQL holds the authoritative records. The default installation starts empty.

## Upgrade from the original Compose stack

Back up your database and preserve .local/deployment/secrets. Schedule a restart, run `python deploy/prepare.py` to create internal certificates and rebuild the API. Use `docker compose up -d --force-recreate --no-build --wait` so all peers move to TLS together. Check the smoke test before resuming traffic.

## First launch

Use Python 3.12+ with the project's locked dependencies on the host for the helper commands. Run from the repository root. Follow [the model instructions](knowledge.md) for MiniLM and the cross-encoder. Set RCA_MINILM_PATH and RCA_RERANKER_PATH to their respective model directories when using non-default paths.

```sh
python scripts/models.py
python deploy/prepare.py
docker compose config --quiet
docker compose build api
docker compose up -d --wait --wait-timeout 240
docker compose ps -a
python deploy/smoke.py
```

On Windows, use `.venv\Scripts\python.exe` for Python commands. The setup script stages only the required ONNX and tokenizer files. It creates random secrets once under `.local/deployment/secrets`. Protect the directory with owner-only permissions or Windows ACLs. Preserve this set in an encrypted secret store before use. Missing keys on a previously initialized volume require restoration. Changing a file alone does not rotate existing database credentials. See [Docker Compose secrets](https://docs.docker.com/compose/how-tos/use-secrets/).

The default HTTPS site is [localhost on port 8443](https://localhost:8443). Caddy issues a local certificate. The smoke test trusts the stack's public root certificate only for that run. Inspect the root with `docker compose exec edge cat /data/caddy/pki/authorities/local/root.crt` and follow your organization's trust policy. Never publish the CA private key. The development launcher and port 8000 remain separate.

Create a named account interactively after migration. The command prompts twice for the password. Use a unique credential and the minimum role required. The bundled login screen uses local accounts.

```sh
docker compose run --rm --no-deps migrate python -m apps.api.provision Operations analyst investigator
```

Check sign-in, a sample upload, runbook creation, hybrid search, an investigation and sign-out in a staging workspace. The anonymous demo and preview endpoints are disabled in production.

## Network and access

Only Caddy publishes a port. For an approved internet-facing deployment, set these non-secret values in a dedicated Compose env file and use `docker compose --env-file deploy.env` consistently for the deployment. Replace the example domain, point DNS at the host and allow inbound TCP 443 for direct TLS and certificate issuance. Verify DNS and certificates before directing traffic. Run the smoke script on that Docker host with `--url https://your-real-domain`.

```ini
RCA_DOMAIN=rca.example.org
RCA_BIND=0.0.0.0
RCA_HTTPS_PORT=443
RCA_TAG=release-001
```

Caddy overwrites the peer header. Configure a separate trusted-proxy policy before placing another proxy in front. Clients sharing an IP share a fixed 60-second bucket of 10 login requests and a separate bucket of 180 other API requests. Redis keeps only expiring counters. A Redis outage blocks API calls with 503. The health and metrics routes stay private. The production API runs as UID 10001 with a read-only root filesystem. Its PostgreSQL role has row-level access and never receives the migration or bootstrap credentials.

Internal services use TLS with a deployment-specific CA. Protect the host and Docker engine and follow the [certificate rotation instructions](../SECURITY.md). See [Qdrant security guidance](https://qdrant.tech/documentation/security/). Encrypt the host volumes and backups. Review access, log retention, model provenance, available memory, image vulnerability scans and image digests before release. Restrict Docker administration to trusted operators.

## Health and monitoring

- The API probes PostgreSQL row security and schema, Redis and the Qdrant collection. Use `docker compose ps -a` and `docker compose logs --tail 80 api migrate`. The migration job should exit with status zero. An unhealthy container needs investigation even when its process is running.
- Prometheus scrapes the API every 15 seconds. It retains up to 15 days or 2 GB. Query `rca_ready`, `rca_http_requests_total` and `rca_request_seconds_bucket` for dependency readiness, response codes and latency to response headers. Labels use route templates and status codes. The private endpoint omits request content and user identifiers.
- Inspect active alerts from the private network with `docker compose exec api python -c "import httpx,ssl; print(httpx.get('https://prometheus:9090/api/v1/alerts',verify=ssl.create_default_context(cafile='/run/secrets/ca')).json())"`. Rules cover scrape failures, dependency failures and repeated server errors. Connect Alertmanager to your approved on-call destination and configure external uptime, disk usage and backup monitoring before go-live. The stack sends no external notifications.

## Backup, recovery and release

1. Before changes, run `python deploy/backup.py`. The command streams a PostgreSQL custom-format archive and checks it with pg_restore. Schedule regular backups, encrypt and copy completed dumps off-host, and record restore drills. Back up keys and the Caddy data volume separately. Redis counters and metrics are disposable.
2. To restore, use a **fresh isolated Compose project** with the matching schema release, models and secrets. Set a unique project name with COMPOSE_PROJECT_NAME. Start PostgreSQL, Redis and Qdrant only. Restore the dump into the empty initialized rca database before performing migrations. For example, use the following commands in a POSIX shell.

   ```sh
   docker compose up -d --wait postgres redis qdrant
   docker compose exec -T postgres pg_restore -U postgres -d rca --exit-on-error --single-transaction < backup.dump
   docker compose run --rm migrate
   docker compose run --rm --no-deps migrate python -m apps.api.rebuild_knowledge
   docker compose up -d --wait
   python deploy/smoke.py
   ```

3. Verify workspace membership, incident totals and a known runbook search before switching traffic. Revoke restored sessions under your incident recovery policy. Rebuild into a fresh Qdrant volume with writes stopped. The rebuild upserts PostgreSQL passages and does not clean stale vectors.
4. Use a unique RCA_TAG per release. Keep the previous application image and a pre-migration backup. Drain writes, stop edge and API, build the new image, bring the stack up and verify it. If the schema remains compatible, switch back to the prior tag with `docker compose up -d --no-build --wait`. Otherwise restore the prior backup in a separate project and reconcile subsequent writes. Avoid volume removal during rollback.

This is a single-host deployment. Host failure interrupts service. Set recovery objectives, validate concurrent load and arrange failover before adopting an availability commitment.
