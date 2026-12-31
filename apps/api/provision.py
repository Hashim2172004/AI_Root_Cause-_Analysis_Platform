"""Provision identities through the migration account, outside the web process."""

import argparse
import os
from getpass import getpass

from argon2 import PasswordHasher
from dotenv import load_dotenv
from sqlalchemy import create_engine, text

from .runtime import database_url


def main():
    load_dotenv(".env")
    load_dotenv(".local/database.env")
    parser = argparse.ArgumentParser()
    parser.add_argument("workspace", nargs="?")
    parser.add_argument("subject", nargs="?")
    parser.add_argument(
        "role",
        nargs="?",
        default="investigator",
        choices=["investigator", "viewer", "admin"],
    )
    args = parser.parse_args()
    args.workspace = (
        args.workspace or input("Workspace name [Operations]: ").strip() or "Operations"
    )
    args.subject = args.subject or input("Username or external subject: ").strip()
    if not 1 <= len(args.subject) <= 128:
        raise SystemExit("Use a username with 1 to 128 characters")
    issuer = os.getenv("OIDC_ISSUER") or "local"
    hashed = None
    if issuer == "local":
        password = getpass("New local password: ")
        if not 12 <= len(password) <= 512 or password != getpass("Confirm password: "):
            raise SystemExit("Use matching passwords of 12 to 512 characters")
        hashed = PasswordHasher().hash(password)
    with create_engine(database_url(owner=True), hide_parameters=True).begin() as db:
        workspace = db.scalar(
            text("""INSERT INTO workspaces(name) VALUES (:name)
            ON CONFLICT(name) DO UPDATE SET name=excluded.name RETURNING id"""),
            {"name": args.workspace},
        )
        user = db.scalar(
            text("""INSERT INTO users(issuer,subject,password_hash) VALUES (:iss,:sub,:pw)
            RETURNING id"""),
            {"iss": issuer, "sub": args.subject, "pw": hashed},
        )
        db.execute(
            text("INSERT INTO memberships VALUES (:w,:u,:r)"),
            {"w": workspace, "u": user, "r": args.role},
        )
    print("Workspace ID", workspace)


if __name__ == "__main__":
    main()
