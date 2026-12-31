"""Build a new embedded index offline from the canonical PostgreSQL passages."""

import argparse
import os
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import create_engine, text

from .runtime import PRODUCTION, database_url


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("new_directory", nargs="?" if PRODUCTION else None, type=Path)
    args = parser.parse_args()
    load_dotenv(".env")
    load_dotenv(".local/database.env")
    if PRODUCTION:
        if args.new_directory:
            parser.error("Production uses the configured Qdrant server")
    else:
        target = args.new_directory.resolve()
        target.mkdir(exist_ok=False)
        os.environ["RCA_QDRANT_PATH"] = str(target)
    from .knowledge_index import index

    kb = index()
    count = 0
    try:
        with create_engine(
            database_url(owner=True), hide_parameters=True
        ).connect() as db:
            for source in db.execution_options(stream_results=True).execute(
                text("SELECT id,workspace_id,title,passages FROM knowledge_documents")
            ):
                kb.add(source.workspace_id, source.id, source.title, source.passages)
                count += 1
    finally:
        kb.client.close()
        kb.demo.close()
    print(f"Indexed {count} documents.")
    if not PRODUCTION:
        print(f"Set RCA_QDRANT_PATH to {target} before restarting.")


if __name__ == "__main__":
    main()
