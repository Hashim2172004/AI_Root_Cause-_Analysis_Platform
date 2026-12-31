from contextlib import contextmanager
from hashlib import sha256
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import text

from .auth import DB, writer
from .database import row
from .knowledge_index import ask, index, sample_sources
from .log_events import clean
from .retrieval import invalidate

router = APIRouter(prefix="/knowledge", tags=["Knowledge base"])


class Source(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    title: str = Field(min_length=1, max_length=150)
    kind: Literal["Runbook", "Postmortem", "Note"]
    content: str = Field(min_length=1, max_length=50000)


class Query(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    question: str = Field(min_length=1, max_length=800)
    limit: int = Field(default=4, ge=1, le=8)
    method: Literal["hybrid", "bm25", "vector"] = "hybrid"
    rerank: bool = True
    kind: Literal["Runbook", "Postmortem", "Note"] | None = None
    source_id: UUID | None = None
    title: str = Field(default="", max_length=150)

    def eligible(self, doc_id, title, kind):
        return (
            (not self.kind or self.kind == kind)
            and (not self.source_id or str(self.source_id) == str(doc_id))
            and self.title.casefold() in title.casefold()
        )


@contextmanager
def processing():
    try:
        yield
    except HTTPException:
        raise
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    except Exception as exc:
        raise HTTPException(
            503,
            "Knowledge index unavailable. Check the local model and Qdrant directory.",
        ) from exc


@router.get("")
def documents(db: DB, member=Depends(writer)):
    return (
        db.execute(
            text("""SELECT id,title,kind,cardinality(passages) AS chunks,created_at
        FROM knowledge_documents WHERE workspace_id=:w ORDER BY created_at DESC"""),
            {"w": member.workspace_id},
        )
        .mappings()
        .all()
    )


@router.post("", status_code=201)
def create(source: Source, db: DB, member=Depends(writer)):
    w = member.workspace_id
    with processing():
        title = clean(source.title)
        content = "\n".join(
            clean(line) if line.strip() else "" for line in source.content.splitlines()
        )
        chunks = index().passages(content)
        result = row(
            db,
            """INSERT INTO knowledge_documents(workspace_id,author_id,title,kind,digest,passages)
          VALUES (:w,:u,:title,:kind,:digest,:chunks) ON CONFLICT(workspace_id,digest) DO NOTHING
          RETURNING id,title,kind,cardinality(passages) AS chunks,created_at""",
            w=w,
            u=member.user_id,
            title=title,
            kind=source.kind,
            digest=sha256(content.encode()).hexdigest(),
            chunks=chunks,
        )
        if not result:
            raise HTTPException(
                409, "This content is already indexed in your workspace."
            )
        index().add(w, result.id, title, chunks)
        db.commit()
        invalidate(w)
        return result


@router.get("/{source_id}")
def detail(source_id: UUID, db: DB, member=Depends(writer)):
    result = row(
        db,
        """SELECT id,title,kind,passages FROM knowledge_documents
        WHERE workspace_id=:w AND id=:id""",
        w=member.workspace_id,
        id=source_id,
    )
    if not result:
        raise HTTPException(404, "Source not found.")
    return result


@router.delete("/{source_id}", status_code=204)
def delete(source_id: UUID, db: DB, member=Depends(writer)):
    result = row(
        db,
        "DELETE FROM knowledge_documents WHERE workspace_id=:w AND id=:id RETURNING id",
        w=member.workspace_id,
        id=source_id,
    )
    if not result:
        raise HTTPException(404, "Source not found.")
    with processing():
        index().remove(member.workspace_id, source_id)
        db.commit()
        invalidate(member.workspace_id)


@router.post("/ask")
def query(payload: Query, db: DB, member=Depends(writer)):
    return workspace_search(payload, db, member)


def workspace_search(payload, db, member, *, generate=True):
    def load(ids):
        records = db.execute(
            text("""SELECT id,title,kind,passages FROM knowledge_documents
            WHERE workspace_id=:w AND id=ANY(:ids)"""),
            {"w": member.workspace_id, "ids": [UUID(i) for i in ids]},
        ).mappings()
        return {str(r.id): r for r in records}

    with processing():
        metadata = db.execute(
            text("SELECT id,title,kind FROM knowledge_documents WHERE workspace_id=:w"),
            {"w": member.workspace_id},
        )
        ids = {str(r.id) for r in metadata if payload.eligible(r.id, r.title, r.kind)}
        return ask(
            member.workspace_id,
            clean(payload.question),
            load,
            ids,
            payload.limit,
            payload.method,
            payload.rerank,
            generate=generate,
        )


@router.post("/demo/ask")
def demo_query(payload: Query):
    """Read only the built-in example runbooks. No workspace content is accessible."""
    return demo_search(payload)


def demo_search(payload, *, generate=True):
    with processing():
        sources = {
            key: doc
            for key, doc in sample_sources().items()
            if payload.eligible(key, doc["title"], doc["kind"])
        }
        return ask(
            "demo",
            clean(payload.question),
            lambda ids: sources,
            set(sources),
            payload.limit,
            payload.method,
            payload.rerank,
            generate=generate,
        )
