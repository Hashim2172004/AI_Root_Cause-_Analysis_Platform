from datetime import datetime
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import text

from .auth import DB, scope, writer
from .database import row

router = APIRouter(prefix="/incidents", tags=["Incidents"])
Status = Literal["open", "investigating", "resolved"]
Severity = Literal["low", "medium", "high", "critical"]


class NewIncident(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    title: str = Field(min_length=1, max_length=240)
    environment: str = Field(min_length=1, max_length=80)
    service: str = Field(min_length=1, max_length=120)
    severity: Severity


class Incident(NewIncident):
    id: UUID
    workspace_id: UUID
    status: Status
    owner_id: UUID | None
    created_by: UUID
    created_at: datetime
    updated_at: datetime
    resolved_at: datetime | None
    revision: int


class EditIncident(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: int = Field(ge=1)
    status: Status | None = None
    owner_id: UUID | None = None
    severity: Severity | None = None


class Page(BaseModel):
    items: list[Incident]
    next_cursor: UUID | None


def record(db, member, item, action):
    db.execute(
        text("""INSERT INTO audit_events(workspace_id,incident_id,actor_id,action,revision)
        VALUES (:w,:id,:actor,:action,:rev)"""),
        {
            "w": member.workspace_id,
            "id": item.id,
            "actor": member.user_id,
            "action": action,
            "rev": item.revision,
        },
    )
    db.commit()
    return item


@router.post("", status_code=201, response_model=Incident)
def create(payload: NewIncident, db: DB, member=Depends(writer)):
    item = row(
        db,
        """INSERT INTO incidents(workspace_id,created_by,title,service,environment,severity)
        VALUES (:w,:actor,:title,:service,:environment,:severity) RETURNING *""",
        w=member.workspace_id,
        actor=member.user_id,
        **payload.model_dump(),
    )
    return record(db, member, item, "created")


@router.get("", response_model=Page)
def queue(
    db: DB,
    status: Status | None = None,
    cursor: UUID | None = None,
    limit: int = Query(25, ge=1, le=100),
    member=Depends(scope),
):
    query = "SELECT * FROM incidents WHERE workspace_id=:w"
    if status:
        query += " AND status=:status"
    if cursor:
        query += " AND id>:cursor"
    items = (
        db.execute(
            text(query + " ORDER BY id LIMIT :n"),
            {
                "w": member.workspace_id,
                "status": status,
                "cursor": cursor,
                "n": limit + 1,
            },
        )
        .mappings()
        .all()
    )
    return {
        "items": items[:limit],
        "next_cursor": items[limit - 1].id if len(items) > limit else None,
    }


def lookup(db, member, incident_id, lock=False):
    item = row(
        db,
        "SELECT * FROM incidents WHERE workspace_id=:w AND id=:id"
        + (" FOR UPDATE" if lock else ""),
        w=member.workspace_id,
        id=incident_id,
    )
    if not item:
        raise HTTPException(404, "incident_not_found")
    return item


@router.get("/{incident_id}", response_model=Incident)
def get_incident(incident_id: UUID, db: DB, member=Depends(scope)):
    return lookup(db, member, incident_id)


@router.get("/{incident_id}/history")
def history(incident_id: UUID, db: DB, member=Depends(scope)):
    lookup(db, member, incident_id)
    return (
        db.execute(
            text("""SELECT actor_id,action,revision,occurred_at FROM audit_events
        WHERE workspace_id=:w AND incident_id=:id ORDER BY revision"""),
            {"w": member.workspace_id, "id": incident_id},
        )
        .mappings()
        .all()
    )


@router.patch("/{incident_id}", response_model=Incident)
def update(incident_id: UUID, payload: EditIncident, db: DB, member=Depends(writer)):
    old = lookup(db, member, incident_id, True)
    if old.revision != payload.revision:
        raise HTTPException(409, "revision_conflict")
    fields = payload.model_dump(exclude_unset=True, exclude={"revision"})
    if not fields or any(v is None and k != "owner_id" for k, v in fields.items()):
        raise HTTPException(422, "invalid_changes")
    if payload.owner_id and not row(
        db,
        "SELECT 1 FROM memberships WHERE workspace_id=:w AND user_id=:u",
        w=member.workspace_id,
        u=payload.owner_id,
    ):
        raise HTTPException(422, "invalid_owner")
    item = row(
        db,
        """UPDATE incidents SET status=:status,severity=:severity,owner_id=:owner_id,
        revision=revision+1,updated_at=now(),
        resolved_at=CASE WHEN :status='resolved' THEN coalesce(resolved_at,now()) ELSE NULL END
        WHERE workspace_id=:w AND id=:id RETURNING *""",
        w=member.workspace_id,
        id=incident_id,
        **{
            key: fields.get(key, old[key]) for key in ("status", "severity", "owner_id")
        },
    )
    return record(db, member, item, "updated " + ",".join(sorted(fields)))
