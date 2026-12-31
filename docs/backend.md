# Backend quick start

Run PowerShell in `C:\AI_Root`. The project uses uv, Python 3.12 and PostgreSQL 19. The local helper expects PostgreSQL binaries under `C:\Program Files\PostgreSQL\19\bin`. Set `PG_BIN` to override this path.

## Start locally

```powershell
uv sync --locked --cache-dir .uv-cache
.\.venv\Scripts\python.exe scripts/local_db.py
.\.venv\Scripts\alembic.exe upgrade head
# First use only. Choose a password when prompted.
.\.venv\Scripts\python.exe -m apps.api.provision Operations alice investigator
.\.venv\Scripts\python.exe -m uvicorn apps.api.main:app --host 127.0.0.1 --port 8000
```

The helper creates or restarts a private PostgreSQL cluster on 127.0.0.1 port 55438, with separate `rca` and `rca_test` databases. Development credentials, logs and data live under the ignored `.local` directory. Keep that directory private. No default application account exists. The provisioning command creates a new identity and one membership. Use a unique subject for each new identity.

Open [Swagger UI](http://127.0.0.1:8000/docs). For local access, submit the username and password to `POST /v1/auth/login`. Paste the returned access token into **Authorize**. Use `GET /v1/auth/me` to find the workspace UUID and enter it as `X-Workspace-ID` for incident requests. Sessions expire after eight hours. `POST /v1/auth/logout` revokes the current session.

Create a record with `POST /v1/incidents` using this example.

```json
{"title":"Checkout errors","service":"checkout","environment":"staging","severity":"high"}
```

| Route | Purpose |
| --- | --- |
| GET `/v1/incidents` | List by UUID cursor with optional status and limit |
| GET `/v1/incidents/{id}` | Fetch current details and revision |
| PATCH `/v1/incidents/{id}` | Send the current revision with status, severity or owner_id. A stale revision returns 409. |
| GET `/v1/incidents/{id}/history` | List changes with actor, revision and time |
| GET `/health/live` and `/health/ready` | Check HTTP service and database role with row security |

Only investigators can create and edit incidents. Viewers and admins have read access in their own workspace. Administration endpoints are future work. API clients send bearer tokens in the Authorization header. No browser cookie flow is implemented.

## Test and stop

With PostgreSQL running, use a second terminal. Tests add synthetic records to the local test database and leave them there.

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\ruff.exe check apps db scripts tests
```

Stop Uvicorn with Ctrl+C, then run `.\.venv\Scripts\python.exe scripts/local_db.py stop`. Data persists across restarts.

## External configuration

For a separate PostgreSQL environment, create a database owned by the migration user and a dedicated login named `rca_api` without superuser, database ownership or BYPASSRLS privileges. Use `postgresql+psycopg://...` URLs. Supply `MIGRATION_URL` to Alembic and provisioning only, and `DATABASE_URL` for the API. Keep the local development directory out of deployed images.

To enable external JWT authentication, set `OIDC_ISSUER`, `OIDC_JWKS_URL` and `OIDC_AUDIENCE` before starting the API and provisioning users. Use the exact HTTPS issuer and signing-key endpoint and a dedicated API audience. Provision each external subject using the same CLI with the provider's subject in place of alice. This mode disables local login and logout routes. Clients obtain RS256 access tokens from the provider. Interactive browser sign-in and provider logout are outside this backend.

Before exposing the service, validate the real provider and account lifecycle, configure TLS and request limits at the gateway, verify database backups, and schedule expired session cleanup. Local password mode is intended for loopback development only. The [architecture](architecture.md) describes subsequent ingestion, analysis and reporting work.
