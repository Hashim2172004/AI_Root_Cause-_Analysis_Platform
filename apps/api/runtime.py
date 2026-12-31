"""Deployment settings shared by the API and database management commands."""

import os
from pathlib import Path

from sqlalchemy import URL

PRODUCTION = os.getenv("RCA_ENV") == "production"
CA = "/run/secrets/ca"


def secret(name):
    value = Path(os.environ[name + "_FILE"]).read_text(encoding="utf8").strip()
    if len(value) < 32:
        raise RuntimeError(f"Missing or short {name} secret")
    return value


def database_url(*, owner=False):
    if not PRODUCTION:
        return os.environ["MIGRATION_URL" if owner else "DATABASE_URL"]
    return URL.create(
        "postgresql+psycopg",
        username="rca_owner" if owner else "rca_api",
        password=secret("PG_PASSWORD"),
        host="postgres",
        database="rca",
        query={"sslmode": "verify-full", "sslrootcert": CA},
    )
