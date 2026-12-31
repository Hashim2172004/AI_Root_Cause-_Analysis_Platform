from pathlib import Path

import pytest

from apps.api.investigation_graph import analyze_logs, investigate, verify
from apps.api.log_processing import parse


def events():
    return parse(Path("examples/anomalies.csv").read_bytes(), "csv")


def empty(question, method):
    return {"sources": []}


def test_real_graph():
    report = investigate(events(), empty)
    assert len(report["agents"]) == 5
    change = report["deployments"][0]
    assert change["row"] == 11
    assert change["before"]["failures"] == 0
    assert change["after"]["failure_rows"] == [13, 14, 15, 16]
    assert change["assessment"] == "temporal_association"
    assert report["root_cause"] == "unconfirmed"
    assert report["checks"][0]["rows"] == [16]
    assert report["failures"] == 4


@pytest.mark.parametrize(
    ("field", "value", "assessment"),
    [
        ("level", "ERROR", "failures_predate_change"),
        ("environment", "staging", "insufficient_samples"),
        ("timestamp", None, "missing_context"),
    ],
)
def test_release_counterevidence(field, value, assessment):
    rows = events()
    rows[0 if field == "level" else 9][field] = value
    change = investigate(rows, empty)["deployments"][0]
    assert change["assessment"] == assessment


def test_clean_and_negated():
    rows = parse(
        b"INFO Deployment not completed\nINFO never deployed\nINFO Service healthy",
        "txt",
    )

    def unexpected(*args):
        pytest.fail("No search should run without an investigation signal")

    report = investigate(rows, unexpected)
    assert report["guidance"]["status"] == "skipped"
    assert not report["checks"] and not report["deployments"]


def test_retrieval_fallback():
    methods = []

    def offline(q, method):
        methods.append(method)
        raise RuntimeError("offline")

    report = investigate(events(), offline)
    assert methods == ["hybrid", "bm25"]
    assert report["agents"]["retrieval"] == "unavailable"
    assert report["checks"]


def test_verification_rejects_wrong_row():
    rows = events()
    state = {
        "rows": rows,
        "changes": {"count": 0, "events": []},
        "guidance": {"status": "no_match"},
    }
    state.update(analyze_logs(state))
    state["signals"]["candidates"][0]["rows"] = [2, 999]
    result = verify(state)
    assert all(c["category"] != "Database" for c in result["review"]["checks"])
