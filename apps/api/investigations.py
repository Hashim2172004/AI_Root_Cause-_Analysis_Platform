"""Run bounded, read-only investigations over trusted server-side inputs."""

from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, UploadFile
from sqlalchemy import text

from . import knowledge, logs
from .auth import DB, writer
from .investigation_graph import investigate
from .root_causes import WINDOW

router = APIRouter(prefix="/investigations", tags=["Investigations"])


def run(rows, lookup, incidents=()):
    def search(question, method):
        try:
            return lookup(
                knowledge.Query(
                    question=question, method=method, rerank=method == "hybrid", limit=3
                )
            )
        except HTTPException as exc:
            if exc.status_code not in (422, 503):
                raise
            raise RuntimeError("Search unavailable") from exc

    return investigate(rows, search, incidents)


@router.post("/sample")
def sample_report():
    """Investigate the fixed synthetic checkout sample against sample knowledge."""
    return run(
        logs.sample()["items"],
        lambda q: knowledge.demo_search(q, generate=False),
        [
            {
                "id": "DEMO-1048",
                "title": "Checkout database pool exhaustion",
                "service": "Checkout",
                "environment": "production",
                "created_at": datetime.fromisoformat("2026-12-28T09:01:14Z"),
                "resolved_at": None,
            }
        ],
    )


@router.post("/preview")
def preview(file: UploadFile):
    """Re-parse a file locally without saving it. Only bundled runbooks are used."""
    return run(logs.validate(file), lambda q: knowledge.demo_search(q, generate=False))


@router.post("/{upload_id}")
def saved(upload_id: UUID, db: DB, member=Depends(writer)):
    """Investigate a stored batch using this investigator's workspace knowledge."""
    rows = logs.entries(upload_id, db, member)
    times = [r["timestamp"] for r in rows if r["timestamp"]]
    incidents = []
    if times:
        incidents = [
            dict(r)
            for r in db.execute(
                text("""
            SELECT id,title,service,environment,created_at,resolved_at FROM incidents
            WHERE workspace_id=:w AND created_at<=:latest
              AND coalesce(resolved_at,created_at)>=:earliest
        """),
                {
                    "w": member.workspace_id,
                    "earliest": min(times) - WINDOW,
                    "latest": max(times) + WINDOW,
                },
            ).mappings()
        ]
    report = run(
        rows,
        lambda q: knowledge.workspace_search(q, db, member, generate=False),
        incidents,
    )
    return {**report, "upload_id": upload_id}
