import re
from pathlib import Path
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, UploadFile
from sqlalchemy import text

from .anomalies import detect, latency
from .auth import DB, writer
from .database import row
from .log_processing import MAX_BYTES, TYPES, parse

router = APIRouter(prefix="/logs", tags=["Logs"])


def validate(file):
    name = file.filename or ""
    if not re.fullmatch(r"[^/\\:\x00-\x1f\x7f]{1,175}\.[a-zA-Z]+", name):
        raise HTTPException(422, "Use a short file name without paths.")
    kind = name.rsplit(".", 1)[1].lower()
    if kind not in TYPES or (file.content_type or "").lower().split(";")[
        0
    ] not in TYPES[kind] | {"", "application/octet-stream"}:
        raise HTTPException(
            415, "Use CSV, JSON, JSON Lines or TXT with a matching content type."
        )
    data = file.file.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise HTTPException(413, "File exceeds 5 MiB.")
    try:
        return parse(data, kind)
    except ValueError as e:
        raise HTTPException(422, str(e)) from None


@router.post("/preview")
def preview(file: UploadFile):
    """Parse locally without storing records or accessing any workspace."""
    items = validate(file)
    return {
        "filename": file.filename,
        "size_bytes": file.size,
        "records": len(items),
        "items": items,
        "anomalies": detect(items),
    }


@router.post("", status_code=201)
def upload(file: UploadFile, db: DB, member=Depends(writer)):
    items = validate(file)
    report = detect(items)
    batch = row(
        db,
        """INSERT INTO log_uploads(workspace_id,uploaded_by,filename,size_bytes,records)
        VALUES (:w,:u,:name,:size,:count) RETURNING id,filename,size_bytes,records,created_at""",
        w=member.workspace_id,
        u=member.user_id,
        name=file.filename,
        size=file.size,
        count=len(items),
    )
    db.execute(
        text("""INSERT INTO log_entries (workspace_id,upload_id,source_row,timestamp,level,category,service,message,
            environment,trace_id,request_id,error_code,http_status,stack_trace,latency_ms)
        VALUES (:w,:batch,:source_row,:timestamp,:level,:category,:service,:message,
            :environment,:trace_id,:request_id,:error_code,:http_status,:stack_trace,:latency_ms)"""),
        [dict(w=member.workspace_id, batch=batch.id, **item) for item in items],
    )
    db.commit()
    return {**batch, "anomalies": report}


@router.get("/sample/anomalies")
def sample():
    """Synthetic checkout events, independent of workspace data."""
    path = Path(__file__).resolve().parents[2] / "examples" / "anomalies.csv"
    items = parse(path.read_bytes(), "csv")
    return {
        "filename": path.name,
        "records": len(items),
        "items": items,
        "anomalies": detect(items),
    }


@router.get("")
def uploads(db: DB, member=Depends(writer)):
    return (
        db.execute(
            text("""SELECT id,filename,size_bytes,records,created_at FROM log_uploads
        WHERE workspace_id=:w ORDER BY created_at DESC LIMIT 100"""),
            {"w": member.workspace_id},
        )
        .mappings()
        .all()
    )


@router.get("/{upload_id}")
def entries(upload_id: UUID, db: DB, member=Depends(writer)):
    params = {"w": member.workspace_id, "id": upload_id}
    if not row(
        db, "SELECT 1 FROM log_uploads WHERE workspace_id=:w AND id=:id", **params
    ):
        raise HTTPException(404, "Upload not found.")
    records = (
        db.execute(
            text("""SELECT source_row,timestamp,level,category,service,message,
            environment,trace_id,request_id,error_code,http_status,stack_trace,latency_ms FROM log_entries
        WHERE workspace_id=:w AND upload_id=:id ORDER BY source_row"""),
            params,
        )
        .mappings()
        .all()
    )
    return [
        dict(r, latency_ms=latency({}, r.message)) if r.latency_ms is None else dict(r)
        for r in records
    ]


@router.get("/{upload_id}/anomalies")
def anomalies(upload_id: UUID, db: DB, member=Depends(writer)):
    return detect(entries(upload_id, db, member))
