import os
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from argon2 import PasswordHasher
from dotenv import dotenv_values
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

payload = {
    "title": "Payment failures",
    "environment": "staging",
    "service": "checkout",
    "severity": "high",
}


@pytest.fixture(scope="module")
def api():
    local = dotenv_values(".local/database.env")
    for key in ("DATABASE_URL", "MIGRATION_URL"):
        assert local[key].endswith("@127.0.0.1:55438/rca")
        os.environ[key] = local[key] + "_test"
    os.environ["OIDC_ISSUER"] = ""
    command.upgrade(Config("alembic.ini"), "head")
    from apps.api.main import app

    owner = create_engine(os.environ["MIGRATION_URL"])
    password = uuid4().hex
    users = {}
    with owner.begin() as db:
        hashed = PasswordHasher().hash(password)
        for role in ("investigator", "viewer", "other"):
            if role != "viewer":
                w = db.scalar(
                    text("INSERT INTO workspaces(name) VALUES (:n) RETURNING id"),
                    {"n": uuid4().hex},
                )
            name = uuid4().hex
            user = db.scalar(
                text("""INSERT INTO users(issuer,subject,password_hash)
                VALUES ('local',:n,:p) RETURNING id"""),
                {"n": name, "p": hashed},
            )
            db.execute(
                text("INSERT INTO memberships VALUES (:w,:u,:r)"),
                {
                    "w": w,
                    "u": user,
                    "r": "viewer" if role == "viewer" else "investigator",
                },
            )
            users[role] = (name, str(w), str(user))
    with TestClient(app) as client:

        def login(role):
            name, w, _ = users[role]
            res = client.post(
                "/v1/auth/login", json={"username": name, "password": password}
            )
            assert res.status_code == 200
            return {
                "Authorization": "Bearer " + res.json()["access_token"],
                "X-Workspace-ID": w,
            }

        yield client, login, users


def test_production_guard_and_metrics(api, monkeypatch):
    from redis.exceptions import ConnectionError

    from apps.api import main, operations

    client, _, _ = api
    monkeypatch.setattr(main, "PRODUCTION", True)
    monkeypatch.setattr(operations, "cache", lambda: object())
    counts = {}

    def hit(client, key):
        counts[key] = counts.get(key, 0) + 1
        return counts[key]

    monkeypatch.setattr(operations, "consume", hit)
    headers = {"X-RCA-Peer": "192.0.2.42"}
    assert client.get("/v1/auth/me").status_code == 403
    for path in operations.DEMO:
        assert client.post(path, headers=headers).status_code == 404
    for _ in range(10):
        assert (
            client.post("/v1/auth/login", json={}, headers=headers).status_code == 422
        )
    rejected = client.post("/v1/auth/login", json={}, headers=headers)
    assert rejected.status_code == 429 and rejected.headers["Retry-After"] == "60"
    assert client.get("/v1/auth/me", headers=headers).status_code == 401

    def offline(*args):
        raise ConnectionError()

    monkeypatch.setattr(operations, "consume", offline)
    assert client.get("/v1/auth/me", headers=headers).status_code == 503
    assert client.get("/health/live").status_code == 200
    metrics = client.get("/metrics").text
    assert (
        "rca_http_requests_total" in metrics and "rca_request_seconds_bucket" in metrics
    )
    assert "192.0.2.42" not in metrics and "Bearer " not in metrics


def test_browser_routes(api):
    client, _, _ = api
    home = client.get("/")
    assert home.status_code == 200
    if home.url.path == "/":
        assert 'id="root"' in home.text
    assert client.get("/docs").status_code == 200
    icon = client.get("/favicon.ico")
    assert icon.status_code == 200
    assert icon.headers["content-type"] == "image/svg+xml"


def test_health(api):
    client, _, _ = api
    assert client.get("/health/live").status_code == 200
    assert client.get("/health/ready").status_code == 200
    assert "/v1/incidents" in client.get("/openapi.json").json()["paths"]


def test_auth(api):
    c, login, users = api
    assert c.get("/v1/auth/me").status_code == 401
    assert (
        c.post(
            "/v1/auth/login", json={"username": "missing", "password": "wrong"}
        ).status_code
        == 401
    )
    h = login("viewer")
    assert c.get("/v1/auth/me", headers=h).json()["id"] == users["viewer"][2]
    assert c.post("/v1/auth/logout", headers=h).status_code == 204
    assert c.get("/v1/auth/me", headers=h).status_code == 401


def test_incident(api):
    c, login, users = api
    h = login("investigator")
    created = c.post("/v1/incidents", json=payload, headers=h)
    assert created.status_code == 201, created.text
    path = "/v1/incidents/" + created.json()["id"]
    assert c.get(path, headers=h).json()["revision"] == 1
    assert (
        c.patch(
            path, headers=h, json={"revision": 1, "owner_id": users["other"][2]}
        ).status_code
        == 422
    )
    patch = {"revision": 1, "owner_id": users["investigator"][2], "status": "resolved"}
    assert c.patch(path, headers=h, json=patch).json()["resolved_at"]
    assert c.patch(path, headers=h, json=patch).status_code == 409
    assert len(c.get(path + "/history", headers=h).json()) == 2


def test_permissions(api):
    c, login, users = api
    h = login("investigator")
    v = login("viewer")
    other = login("other")
    members = c.get("/v1/workspace/members", headers=h).json()
    assert {m["id"] for m in members} == {users["investigator"][2], users["viewer"][2]}
    path = "/v1/incidents"
    assert c.post(path, headers=v, json=payload).status_code == 403
    item = c.post(path, headers=h, json=payload).json()
    url = path + "/" + item["id"]
    assert c.get(url, headers=v).status_code == 200
    assert c.get(url, headers=other).status_code == 404
    assert (
        c.get(url, headers={**other, "X-Workspace-ID": h["X-Workspace-ID"]}).status_code
        == 403
    )
    assert c.get(path, headers=other).json()["items"] == []
    assert (
        c.post(
            path, headers=h, json={**payload, "workspace_id": users["other"][1]}
        ).status_code
        == 422
    )
    from apps.api.database import engine

    with engine.begin() as db:
        assert db.scalar(text("SELECT count(*) FROM incidents")) == 0
        db.execute(
            text(
                "SELECT set_config('rca.workspace',:w,true),set_config('rca.actor',:u,true)"
            ),
            {"w": h["X-Workspace-ID"], "u": users["other"][2]},
        )
        assert db.scalar(text("SELECT count(*) FROM incidents")) == 0


def test_pagination(api):
    c, login, _ = api
    h = login("investigator")
    for _ in range(2):
        c.post("/v1/incidents", headers=h, json=payload)
    page = c.get("/v1/incidents?limit=1", headers=h).json()
    assert page["next_cursor"]
    second = c.get("/v1/incidents?cursor=" + page["next_cursor"], headers=h).json()
    assert second["items"][0]["id"] != page["items"][0]["id"]


def test_external_identity(api, monkeypatch):
    import time
    from types import SimpleNamespace

    import jwt
    from cryptography.hazmat.primitives.asymmetric import rsa

    from apps.api import auth

    client, _, _ = api
    issuer = "https://example.invalid"
    subject = uuid4().hex
    with create_engine(os.environ["MIGRATION_URL"]).begin() as db:
        user = db.scalar(
            text("INSERT INTO users(issuer,subject) VALUES (:i,:s) RETURNING id"),
            {"i": issuer, "s": subject},
        )
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    monkeypatch.setattr(auth, "issuer", issuer)
    monkeypatch.setattr(auth, "audience", "rca-api", raising=False)
    monkeypatch.setattr(
        auth,
        "keys",
        SimpleNamespace(
            get_signing_key_from_jwt=lambda token: SimpleNamespace(key=key.public_key())
        ),
        raising=False,
    )
    now = int(time.time())

    def call(**changes):
        claims = {
            "iss": issuer,
            "sub": subject,
            "aud": "rca-api",
            "iat": now,
            "exp": now + 60,
            **changes,
        }
        token = jwt.encode(claims, key, algorithm="RS256")
        return client.get("/v1/auth/me", headers={"Authorization": "Bearer " + token})

    assert call().json()["id"] == str(user)
    assert call(aud="other").status_code == 401
    assert call(exp=now - 1).status_code == 401
    assert call(sub="unknown").status_code == 401


@pytest.mark.parametrize(
    ("name", "data", "code"),
    [
        ("bad.exe", b"test", 415),
        ("../bad.csv", b"message\nok", 422),
        ("empty.txt", b"  \n", 422),
        ("binary.txt", b"abc\x00", 422),
        ("bad.txt", b"\xff", 422),
        ("bad.json", b"[", 422),
        ("bad.json", b"[42]", 422),
        ("bad.json", b'{"message":"ok","timestamp":"yesterday"}', 422),
        ("duplicate.csv", b"message,Message\ntest,test", 422),
        ("bad.csv", b"level,message\nINFO,ok\nWARN", 422),
        ("bad.csv", b"message\n", 422),
        ("big.txt", b"x" * 5242881, 413),
        ("many.txt", b"ok\n" * 10001, 422),
        ("bad.json", b'{"message":"a","message":"b"}', 422),
    ],
)
def test_invalid_log(api, name, data, code):
    c, _, _ = api
    assert (
        c.post(
            "/v1/logs/preview", files={"file": (name, data, "application/octet-stream")}
        ).status_code
        == code
    )


def test_ingestion(api):
    from pathlib import Path

    c, login, _ = api
    h = login("investigator")
    v = login("viewer")
    other = login("other")
    path = "/v1/logs"
    assert c.get(path).status_code == 401
    for ext, mime, count in [
        ("csv", "text/csv", 3),
        ("json", "application/json", 2),
        ("txt", "text/plain", 2),
    ]:
        name = "logs." + ext
        file = {"file": (name, (Path("examples") / name).read_bytes(), mime)}
        assert c.post(path, headers=v, files=file).status_code == 403
        result = c.post(path, headers=h, files=file)
        assert result.status_code == 201, result.text
        assert result.json()["records"] == count
        url = path + "/" + result.json()["id"]
        assert c.get(url, headers=other).status_code == 404
        assert c.get(url, headers=v).status_code == 403
        entries = c.get(url, headers=h).json()
        assert len(entries) == count
        assert entries[0]["timestamp"] and entries[0]["message"]
    before = c.get(path, headers=h).json()
    assert len(before) == 3
    bad = {"file": ("bad.json", b'[{"message":"ok"},{}]', "application/json")}
    assert c.post(path, headers=h, files=bad).status_code == 422
    assert c.get(path, headers=h).json() == before
    assert c.get(path, headers=other).json() == []


def test_preview(api):
    c, _, _ = api
    r = c.post(
        "/v1/logs/preview",
        files={
            "file": (
                "trace.TXT",
                b"\xef\xbb\xbf2026-12-28T11:00:00+02:00 WARN   DNS timeout password=testtoken",
                "text/plain",
            )
        },
    )
    item = r.json()["items"][0]
    assert item["category"] == "Network"
    assert item["level"] == "WARNING"
    assert item["timestamp"].startswith("2026-12-28T09:00")
    assert item["message"] == "DNS timeout password=[redacted]"
    assert (
        c.post(
            "/v1/logs/preview", files={"file": ("bad.csv", b"abc", "image/png")}
        ).status_code
        == 415
    )


def test_structured_upload(api):
    from pathlib import Path

    c, login, _ = api
    h = login("investigator")
    files = {
        "file": (
            "events.jsonl",
            Path("examples/processing.jsonl").read_bytes(),
            "application/x-ndjson",
        )
    }
    preview = c.post("/v1/logs/preview", files=files).json()["items"]
    batch = c.post("/v1/logs", headers=h, files=files)
    assert batch.status_code == 201, batch.text
    stored = c.get("/v1/logs/" + batch.json()["id"], headers=h).json()
    assert stored == preview
    assert stored[1]["error_code"] == "DB_TIMEOUT" and stored[1]["stack_trace"]
    assert stored[2]["http_status"] == 503
    assert len({x["trace_id"] for x in stored}) == 2


def test_knowledge(api, tmp_path, monkeypatch):
    from apps.api import knowledge_index as kb

    monkeypatch.setenv("RCA_QDRANT_PATH", str(tmp_path / "vectors"))
    monkeypatch.delenv("RCA_OLLAMA_MODEL", raising=False)
    monkeypatch.setattr(kb, "INDEX", None)
    c, login, _ = api
    h, v, other = login("investigator"), login("viewer"), login("other")
    base = "/v1/knowledge"
    source = {
        "title": "Orchid connection runbook",
        "kind": "Runbook",
        "content": "Database connection timeouts in Orchid require checking pool saturation and active SQL transactions. password=removeThis",
    }
    q = {"question": "How do I diagnose Orchid database timeouts?"}
    assert c.get(base).status_code == 401
    assert c.post(base, headers=v, json=source).status_code == 403
    created = c.post(base, headers=h, json=source)
    assert created.status_code == 201, created.text
    path = base + "/" + created.json()["id"]
    assert c.post(base, headers=h, json=source).status_code == 409
    assert c.get(path, headers=other).status_code == 404
    assert c.delete(path, headers=other).status_code == 404
    assert len(c.get(base, headers=h).json()) == 1
    assert c.post(base + "/ask", headers=other, json=q).json()["mode"] == "no_match"
    assert c.post(base + "/ask", headers=v, json=q).status_code == 403
    for _ in range(2):
        result = c.post(base + "/ask", headers=h, json=q)
        assert result.status_code == 200, result.text
        assert result.json()["mode"] == "extractive"
        assert result.json()["sources"][0]["source_id"] == created.json()["id"]
        assert "removeThis" not in result.text and "saturation" in result.text
        kb.index().client.close()
        kb.index().demo.close()
        kb.INDEX = None
    assert "Orchid" not in c.post(base + "/demo/ask", json=q).text
    assert c.delete(path, headers=h).status_code == 204
    assert c.post(base + "/ask", headers=h, json=q).json()["mode"] == "no_match"
    assert kb.index().client.count(kb.COLLECTION).count == 0
    chunks = kb.index().passages("The request failed after a worker restart. " * 100)
    assert len(chunks) > 1
    assert all(kb.index().model.length(x) <= 200 for x in chunks)
    kb.index().client.close()
    kb.index().demo.close()


def test_generation_fallback(monkeypatch):
    from langchain_core.documents import Document

    from apps.api import knowledge_index as kb

    monkeypatch.setenv("RCA_OLLAMA_MODEL", "fixture")
    docs = [Document(page_content="Inspect the pool.")]
    for response_text, mode in [
        ("Inspect the pool [1].", "generated"),
        ("Invented [7]", "extractive"),
        ("Missing citations", "extractive"),
    ]:

        def generate(*args, reply=response_text, **kwargs):
            return kb.httpx.Response(
                200, request=kb.httpx.Request("POST", args[0]), json={"response": reply}
            )

        monkeypatch.setattr(kb.httpx, "post", generate)
        assert kb.respond("What failed?", docs)["mode"] == mode


def test_advanced_retrieval(api, tmp_path, monkeypatch):
    from apps.api import knowledge_index as kb

    monkeypatch.setenv("RCA_QDRANT_PATH", str(tmp_path / "vectors"))
    monkeypatch.delenv("RCA_OLLAMA_MODEL", raising=False)
    monkeypatch.setattr(kb, "INDEX", None)
    c, login, _ = api
    h = login("investigator")
    other = login("other")
    base = "/v1/knowledge"

    def add(title, kind, body):
        r = c.post(
            base, headers=h, json={"title": title, "kind": kind, "content": body}
        )
        assert r.status_code == 201, r.text
        return r.json()["id"]

    def ask(method, headers=h, **settings):
        r = c.post(
            base + "/ask",
            headers=headers,
            json={"question": "DB_TIMEOUT", "method": method, **settings},
        )
        assert r.status_code == 200, r.text
        return r.json()

    one = add(
        "Checkout pool",
        "Runbook",
        "DB_TIMEOUT means database connections have timed out.",
    )
    assert ask("bm25", rerank=False)["sources"][0]["source_id"] == one
    two = add(
        "Billing incident",
        "Postmortem",
        "DB_TIMEOUT occurred when the billing database failed.",
    )
    for method in ["bm25", "vector", "hybrid"]:
        assert ask(method, other)["mode"] == "no_match"
        result = ask(
            method, question="database connections timed out", source_id=one, limit=1
        )
        assert result["sources"][0]["source_id"] == one
        assert result["method"] == method
        assert result["reranker"] in ("cross_encoder", "term_coverage")
        assert ask(method, kind="Runbook", title="billing")["mode"] == "no_match"
    hit = ask("bm25", kind="Postmortem", title="BILL", rerank=False)["sources"][0]
    assert (
        hit["source_id"] == two
        and hit["vector_score"] is None
        and hit["bm25_score"] > 0
    )
    assert (
        ask("vector", question="database connection timeout")["sources"][0][
            "bm25_score"
        ]
        is None
    )
    assert c.delete(base + "/" + two, headers=h).status_code == 204
    assert ask("bm25", kind="Postmortem")["sources"] == []
    assert c.delete(base + "/" + one, headers=h).status_code == 204
    assert ask("hybrid")["sources"] == []
    assert (
        c.post(
            base + "/ask", headers=h, json={"method": "invalid", "question": "a"}
        ).status_code
        == 422
    )
    kb.index().client.close()
    kb.index().demo.close()


def test_saved_anomalies(api):
    from pathlib import Path

    c, login, _ = api
    h = login("investigator")
    path = "/v1/logs"
    files = {
        "file": (
            "checkout.csv",
            Path("examples/anomalies.csv").read_bytes(),
            "text/csv",
        )
    }
    sample = c.get(path + "/sample/anomalies").json()
    preview = c.post(path + "/preview", files=files).json()
    assert preview["anomalies"] == sample["anomalies"]
    saved = c.post(path, headers=h, files=files)
    assert saved.status_code == 201, saved.text
    url = path + "/" + saved.json()["id"] + "/anomalies"
    assert (
        c.get(url, headers=h).json()
        == saved.json()["anomalies"]
        == preview["anomalies"]
    )
    assert c.get(url, headers=login("viewer")).status_code == 403
    assert c.get(url, headers=login("other")).status_code == 404
    assert c.get(url).status_code == 401


def test_investigation_routes(api, tmp_path, monkeypatch):
    from pathlib import Path

    from apps.api import knowledge_index as kb

    monkeypatch.setenv("RCA_QDRANT_PATH", str(tmp_path / "vectors"))
    monkeypatch.setattr(kb, "INDEX", None)
    c, login, _ = api
    h = login("investigator")
    other = login("other")
    viewer = login("viewer")
    path = "/v1/investigations/"
    file = {
        "file": (
            "checkout.csv",
            Path("examples/anomalies.csv").read_bytes(),
            "text/csv",
        )
    }
    sample = c.post(path + "sample")
    assert sample.status_code == 200, sample.text
    assert (
        sample.json()["guidance"]["sources"][0]["title"] == "Database pool exhaustion"
    )
    preview = c.post(path + "preview", files=file)
    assert preview.json()["checks"] == sample.json()["checks"]
    assert (
        c.post(
            path + "preview", files={"file": ("bad.json", b"{", "application/json")}
        ).status_code
        == 422
    )
    saved = c.post("/v1/logs", headers=h, files=file).json()
    url = path + saved["id"]
    assert c.post(url).status_code == 401
    assert c.post(url, headers=other).status_code == 404
    assert c.post(url, headers=viewer).status_code == 403
    assert c.post(url, headers=h).json()["guidance"]["sources"] == []
    doc = c.post(
        "/v1/knowledge",
        headers=h,
        json={
            "title": "Checkout database pool",
            "kind": "Runbook",
            "content": "Database pool exhausted. Inspect checkout connections.",
        },
    ).json()
    result = c.post(url, headers=h)
    assert result.status_code == 200, result.text
    assert result.json()["guidance"]["sources"][0]["source_id"] == doc["id"]
    assert result.json()["deployments"] == sample.json()["deployments"]
    kb.index().client.close()
    kb.index().demo.close()


def test_workspace_root_cause(api, tmp_path, monkeypatch):
    import csv
    import io
    from datetime import UTC, datetime, timedelta
    from pathlib import Path

    from apps.api import knowledge_index as kb

    monkeypatch.setenv("RCA_QDRANT_PATH", str(tmp_path / "vectors"))
    monkeypatch.setattr(kb, "INDEX", None)
    c, login, _ = api
    headers = login("investigator")
    other = login("other")
    body = {
        **payload,
        "environment": "production",
        "title": "Database pool exhaustion in checkout",
    }
    inc = c.post("/v1/incidents", headers=headers, json=body).json()
    private = c.post(
        "/v1/incidents",
        headers=other,
        json={**body, "title": "Database pool exhaustion private incident"},
    ).json()
    sample = Path("examples/anomalies.csv").read_text()
    output = io.StringIO()
    writer = csv.writer(output)
    for i, row in enumerate(csv.reader(io.StringIO(sample))):
        if i:
            row[0] = (datetime.now(UTC) - timedelta(seconds=60 - i)).isoformat()
        writer.writerow(row)
    saved = c.post(
        "/v1/logs",
        headers=headers,
        files={"file": ("case.csv", output.getvalue().encode(), "text/csv")},
    )
    assert saved.status_code == 201, saved.text
    result = c.post("/v1/investigations/" + saved.json()["id"], headers=headers)
    assert result.status_code == 200, result.text
    assert inc["id"] in result.text and private["id"] not in result.text
    assert result.json()["analysis"]["status"] == "leading"
    assert result.json()["root_cause"] == "unconfirmed"
    kb.index().client.close()
    kb.index().demo.close()
