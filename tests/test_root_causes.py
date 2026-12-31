from datetime import timedelta
from pathlib import Path

import pytest

from apps.api.investigation_graph import investigate
from apps.api.log_processing import parse


def events():
    return parse(Path("examples/anomalies.csv").read_bytes(), "csv")


def incident(rows, **overrides):
    return {
        "id": "inc-1",
        "title": "Database pool exhaustion",
        "service": "checkout",
        "environment": "Production",
        "created_at": rows[-1]["timestamp"],
        "resolved_at": None,
        **overrides,
    }


def analyze(rows, incidents=()):
    return investigate(rows, lambda q, m: {"sources": []}, incidents)["analysis"]


def test_ranked():
    rows = events()
    result = analyze(rows, [incident(rows), incident(rows, id="duplicate")])
    assert result["status"] == "leading"
    top = result["hypotheses"][0]
    assert top["rank"] == 1 and top["score"] == 4
    assert {e["kind"] for e in top["evidence"]} == {
        "anomaly",
        "incident",
        "log",
        "deployment",
        "sequence",
    }
    assert set(top["rows"]) == {11, 12, 13, 16}
    for h in result["hypotheses"]:
        assert sum(e["points"] for e in h["evidence"]) == h["score"]


@pytest.mark.parametrize(
    "overrides",
    [{"service": "another"}, {"environment": "test"}, {"service": "Unknown"}],
)
def test_unrelated_incidents(overrides):
    rows = events()
    result = analyze(rows, [incident(rows, **overrides)])
    assert result["status"] == "insufficient_evidence"
    assert not any(
        e["kind"] == "incident" for h in result["hypotheses"] for e in h["evidence"]
    )


def test_time_boundaries():
    rows = events()
    result = analyze(
        rows, [incident(rows, created_at=rows[-1]["timestamp"] + timedelta(hours=1))]
    )
    assert result["status"] == "insufficient_evidence"
    assert all(
        e["kind"] != "incident" for h in result["hypotheses"] for e in h["evidence"]
    )
    rows[0]["level"] = "ERROR"
    change = next(
        h for h in analyze(rows)["hypotheses"] if h["title"] == "Release regression"
    )
    assert change["score"] == -2 and any(
        e["kind"] == "counterevidence" for e in change["evidence"]
    )


def test_ties_and_trace_scope():
    rows = events()
    rows += [dict(r, source_row=r["source_row"] + 100, service="West") for r in rows]
    result = analyze(rows, [incident(rows), incident(rows, service="West", id="inc-2")])
    assert result["status"] == "competing"
    assert [h["rank"] for h in result["hypotheses"][:2]] == [1, 1]
    assert all(n < 100 for n in result["hypotheses"][0]["rows"])


def test_cross_service_trace():
    rows = events()
    rows[10].update(trace_id="trace1")
    rows[11].update(trace_id="trace1", service="Billing")
    result = analyze(rows, [incident(rows)])
    assert result["status"] == "leading"
    rows[11]["environment"] = "staging"
    assert analyze(rows, [incident(rows)])["status"] == "insufficient_evidence"


def test_healthy():
    assert not analyze(parse(b"INFO service is ready", "txt"))["hypotheses"]
