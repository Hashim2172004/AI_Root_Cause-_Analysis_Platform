"""Private development cluster. Run from the repository root."""

import os
import secrets
import subprocess
import sys
from pathlib import Path

import psycopg
from dotenv import dotenv_values
from psycopg import sql

root = Path(".local").absolute()
data = root / "pgdata"
pg = Path(os.getenv("PG_BIN", r"C:\Program Files\PostgreSQL\19\bin"))
port = 55438


def run(name, *args, check=True):
    return subprocess.run([str(pg / name), *args], check=check)


def main():
    root.mkdir(exist_ok=True, mode=0o700)
    if os.name == "posix":
        root.chmod(0o700)
    if sys.argv[1:] == ["stop"]:
        run("pg_ctl", "-D", data, "-m", "fast", "stop")
        return
    if sys.argv[1:]:
        raise SystemExit("Expected no arguments or stop")
    secret = root / "admin"
    if not (data / "PG_VERSION").exists():
        secret.write_text(secrets.token_urlsafe(36), encoding="ascii")
        run(
            "initdb",
            "-D",
            data,
            "-U",
            "postgres",
            "--auth=scram-sha-256",
            "--pwfile",
            secret,
            "-E",
            "UTF8",
            "--locale=C",
        )
    if run("pg_ctl", "-D", data, "status", check=False).returncode == 3:
        run(
            "pg_ctl",
            "-D",
            data,
            "-l",
            root / "postgres.log",
            "-o",
            f"-p {port} -h 127.0.0.1",
            "-w",
            "start",
        )
    with psycopg.connect(
        host="127.0.0.1",
        port=port,
        user="postgres",
        password=secret.read_text(),
        dbname="postgres",
        autocommit=True,
    ) as db:
        env = root / "database.env"
        if not env.exists():
            with env.open("x") as out:
                for key, role in [
                    ("MIGRATION_URL", "rca_owner"),
                    ("DATABASE_URL", "rca_api"),
                ]:
                    out.write(
                        f"{key}=postgresql+psycopg://{role}:{secrets.token_hex(32)}@127.0.0.1:{port}/rca\n"
                    )
        for url in dotenv_values(env).values():
            role, password = url.split("//")[1].split("@")[0].split(":")
            if not db.execute(
                "SELECT 1 FROM pg_roles WHERE rolname=%s", (role,)
            ).fetchone():
                db.execute(
                    sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(
                        sql.Identifier(role), sql.Literal(password)
                    )
                )
        for name in ("rca", "rca_test"):
            if not db.execute(
                "SELECT 1 FROM pg_database WHERE datname=%s", (name,)
            ).fetchone():
                db.execute(
                    sql.SQL("CREATE DATABASE {} OWNER rca_owner").format(
                        sql.Identifier(name)
                    )
                )


if __name__ == "__main__":
    main()
