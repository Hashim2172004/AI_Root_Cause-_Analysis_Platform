from pathlib import Path
from time import perf_counter
from uuid import uuid4

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from sqlalchemy.exc import OperationalError

from . import auth, incidents, investigations, knowledge, logs, operations
from .database import row
from .runtime import PRODUCTION

app = FastAPI(
    title="AI Root Cause Analysis",
    version="0.2.0",
    openapi_url=None if PRODUCTION else "/openapi.json",
)
app.include_router(auth.router, prefix="/v1")
app.include_router(incidents.router, prefix="/v1")
app.include_router(logs.router, prefix="/v1")
app.include_router(knowledge.router, prefix="/v1")
app.include_router(investigations.router, prefix="/v1")
web = Path(__file__).resolve().parents[1] / "web" / "dist"
if (web / "assets").is_dir():
    app.mount("/assets", StaticFiles(directory=web / "assets"), name="assets")


@app.get("/", include_in_schema=False)
def home(request: Request):
    if (web / "index.html").is_file() and (web / "assets").is_dir():
        return FileResponse(web / "index.html")
    return RedirectResponse(request.url_for("swagger_ui_html").path)


@app.get("/v1/workspace/members", tags=["Workspace"])
def members(db: auth.DB, member=Depends(auth.scope)):
    from sqlalchemy import text

    return (
        db.execute(
            text("""SELECT u.id, CASE WHEN u.issuer='local' THEN u.subject
                ELSE 'Member ' || left(u.id::text,8) END AS name
                FROM users u JOIN memberships m ON m.user_id=u.id
                WHERE m.workspace_id=:workspace AND u.active ORDER BY name"""),
            {"workspace": member.workspace_id},
        )
        .mappings()
        .all()
    )


@app.get("/favicon.ico", include_in_schema=False)
def favicon():
    return Response(
        content="""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">
        <rect width="32" height="32" rx="7" fill="#10243b"/>
        <path d="M3 17h6l4-10 6 18 4-8h6" fill="none" stroke="#5eead4"
              stroke-width="3" stroke-linejoin="round"/></svg>""",
        media_type="image/svg+xml",
    )


@app.middleware("http")
async def request_id(request: Request, call_next):
    started = perf_counter()
    status = 500
    try:
        response = await handle(request, call_next)
        response.headers["X-Request-ID"] = str(uuid4())
        response.headers["Cache-Control"] = "no-store"
        status = response.status_code
        return response
    finally:
        route = getattr(request.scope.get("route"), "path", "other")
        if request.url.path == "/health/ready":
            operations.ready.set(int(status == 200))
        if route != "/metrics":
            operations.requests.labels(route, str(status)).inc()
            operations.latency.labels(route).observe(perf_counter() - started)


async def handle(request, call_next):
    if PRODUCTION:
        rejection = await operations.guard(request)
        if rejection is not None:
            return rejection
    if request.method == "POST" and request.url.path.rstrip("/") in {
        "/v1/logs",
        "/v1/logs/preview",
        "/v1/investigations/preview",
    }:
        size = request.headers.get("content-length", "")
        if (
            not size.isdecimal()
            or len(size) > 12
            or "transfer-encoding" in request.headers
        ):
            return JSONResponse({"detail": "Content-Length required."}, status_code=411)
        if int(size) > logs.MAX_BYTES + 65536:
            return JSONResponse({"detail": "File exceeds 5 MiB."}, status_code=413)
    return await call_next(request)


@app.get("/metrics", include_in_schema=False)
def metrics():
    return Response(generate_latest(), headers={"Content-Type": CONTENT_TYPE_LATEST})


@app.exception_handler(RequestValidationError)
async def invalid(request, exc):
    return JSONResponse(
        status_code=422,
        content={
            "detail": "validation_error",
            "fields": [{"location": e["loc"], "type": e["type"]} for e in exc.errors()],
        },
    )


@app.exception_handler(OperationalError)
async def unavailable(request, exc):
    return JSONResponse(status_code=503, content={"detail": "database_unavailable"})


@app.get("/health/live", tags=["Health"])
def live():
    return {"status": "ok"}


@app.get("/health/ready", tags=["Health"])
def ready(db: auth.DB):
    check = row(
        db,
        """SELECT to_regclass('public.incidents') IS NOT NULL
        AND current_user='rca_api' AND row_security_active(to_regclass('public.incidents'))
        AND row_security_active(to_regclass('public.log_entries'))
        AND row_security_active(to_regclass('public.knowledge_documents'))
        AND EXISTS (SELECT 1 FROM information_schema.columns WHERE table_schema='public'
            AND table_name='log_entries' AND column_name='latency_ms') AS ok""",
    )
    if not check.ok:
        raise HTTPException(503, "database_not_ready")
    if PRODUCTION:
        from .knowledge_index import COLLECTION, index

        try:
            operations.cache().ping()
            index().client.get_collection(COLLECTION)
        except Exception:  # noqa: BLE001 - isolate third-party model and service failures
            raise HTTPException(503, "dependencies_not_ready") from None
    return {"status": "ready"}
