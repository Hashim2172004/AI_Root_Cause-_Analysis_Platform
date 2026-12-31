# Security policy

## Reporting a problem

Please use **Security → Report a vulnerability** on GitHub when available. If the button is unavailable, contact the repository owner privately through the contact method on their profile. Avoid public issues for sensitive reports. Include the affected commit, installation type, observed impact and a minimal example using synthetic data. Omit tokens, raw logs, personal details and database dumps.

The current main branch is the maintenance target. No independent security certification or guaranteed response window is claimed.

## Before committing

1. Install [Gitleaks](https://github.com/gitleaks/gitleaks/releases) and verify its release checksum. On a fresh clone run `git config --local core.hooksPath .githooks`. The hook fails closed when the scanner is missing.
2. Stage only intended files. Inspect `git diff --cached --name-only` and `git diff --cached` privately. Run `gitleaks git --pre-commit --staged --redact`. Scan all existing history with `gitleaks git --redact --log-opts=--all .` after the first commit.
3. Keep .local, credentials, model binaries, actual incidents, customer logs, backups and environment overrides out of Git. Use invented examples. Pattern masking and secret detection have gaps. Review all example files by hand.
4. Run `uv audit --locked`, `npm --prefix apps/web audit` and the [test suite](docs/evaluation.md). Run Trivy on all resolved images after building and pulling them, for example `trivy image --scanners vuln --severity HIGH,CRITICAL rootscope:local`. Review remaining findings even if an upstream fix is unavailable.

If credentials leak, immediately revoke or rotate them at the source. Invalidate affected sessions and review access logs. Coordinate history cleanup and notify affected parties through private channels. Adding an ignore rule cannot remove data from prior commits.

## Deployment controls

The production Compose stack uses a private CA and separate server certificates for the API, PostgreSQL, Redis, Qdrant and Prometheus. The API validates the CA and server names. PostgreSQL requires encrypted TCP connections. Redis disables its plaintext port. The health checks, proxy and monitoring client verify certificates. Keep the database and monitoring ports private. TLS authenticates servers. Passwords, application sessions, workspace authorization and network isolation remain necessary.

The signing key exists only during bundle creation. Internal certificates expire after 365 days. Schedule renewal at least 30 days before expiry. Check the deployment directory permissions and restrict Docker access. The parent directories protect the read-only keys that Compose mounts for different container users. On Windows apply owner-only ACLs to .local. The external Caddy certificate has its own lifecycle.

For coordinated renewal, back up the database and keys, schedule downtime, stop the stack with `docker compose down` preserving volumes, and move only the existing .local/deployment/tls directory to protected storage. Run `python deploy/prepare.py` to generate a fresh bundle, recreate all services together and run the smoke test. Preserve .local/deployment/secrets. In case of failure restore the previous complete, still-valid TLS directory and recreate all services. See the [deployment guide](docs/deployment.md) for backups and recovery.

## GitHub owner checklist

Before changing visibility, review [the release checklist](docs/publication.md). The private reporting channel and GitHub push protection require repository settings outside the codebase.
