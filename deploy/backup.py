"""Create an owner-only, checked PostgreSQL dump on the Docker host."""

import os
import subprocess
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    directory = ROOT / ".local" / "deployment" / "backups"
    directory.mkdir(exist_ok=True, mode=0o700, parents=True)
    output = directory / datetime.now(UTC).strftime("rca-%Y%m%dT%H%M%SZ.dump")
    staging = output.with_suffix(".partial")
    prefix = ["docker", "compose", "exec", "-T", "postgres"]
    with os.fdopen(
        os.open(staging, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb"
    ) as dump:
        subprocess.run(
            prefix + ["pg_dump", "-U", "postgres", "-Fc", "rca"],
            cwd=ROOT,
            check=True,
            stdout=dump,
        )
    with staging.open("rb") as dump:
        subprocess.run(
            prefix + ["pg_restore", "--file=/dev/null"],
            cwd=ROOT,
            check=True,
            stdin=dump,
        )
    staging.rename(output)
    print(output)


if __name__ == "__main__":
    main()
