from pathlib import Path

import pytest

from apps.api.anomalies import detect, latency
from apps.api.log_processing import parse


@pytest.mark.parametrize(
    ("data", "message", "expected"),
    [
        ({"duration_s": 1.25}, "", 1250),
        ({"response_time": "450us"}, "", 0.45),
        ({}, "GET /api took 130 ms", 130),
        ({}, "latency_ms=242.2", 242.2),
        ({}, "elapsed: 1.5s", 1500),
        ({"latency_ms": 0}, "latency=999ms", 0),
        ({}, "timeout after 5000 ms", None),
    ],
)
def test_units(data, message, expected):
    assert latency(data, message) == expected


@pytest.mark.parametrize("bad", ["-10", "NaN", "1hour", 999999999])
def test_invalid_latency(bad):
    with pytest.raises(ValueError):
        latency({"latency_ms": bad}, "")


def test_sample():
    rows = parse(Path("examples/anomalies.csv").read_bytes(), "csv")
    result = detect(list(reversed(rows)))
    assert result == detect(rows)
    findings = {f["type"]: f for f in result["findings"]}
    assert [
        f["source_rows"] for f in result["findings"] if f["type"] == "Unusual error"
    ] == [[16], [13]]
    assert findings["Latency spike"]["source_rows"] == [12, 13, 14, 15]
    assert findings["Error surge"]["source_rows"] == [13, 14, 15, 16]
    assert findings["Recurring failure"]["source_rows"] == [13, 14, 15]
    assert findings["Pattern burst"]["source_rows"] == [17, 18, 19, 20, 21]
    assert result["affected"] == 10 and result["latency_evaluated"] == 9


def test_flat_baseline_and_isolation():
    rows = parse(
        b"INFO [api] latency=80ms\n" * 30
        + b"INFO [worker] latency=1500ms\nINFO [api] latency=1200ms",
        "txt",
    )
    rows[-1]["environment"] = "test"
    report = detect(rows)
    assert (
        not report["findings"]
        and report["timed"] == 0
        and report["latency_evaluated"] == 25
    )
    rows[-1]["environment"] = None
    assert detect(rows)["findings"][0]["source_rows"] == [32]


def test_failure_windows():
    rows = parse(
        b"ERROR payment failed request_id=ABC\nERROR payment failed request_id=DEF\nERROR payment failed request_id=GHI",
        "txt",
    )
    assert detect(rows)["findings"][0]["type"] == "Recurring failure"
    rows = parse(
        b"2026-01-01T01:00:00Z ERROR failed\n2026-01-01T01:01:00Z ERROR failed\n2026-01-01T01:10:01Z ERROR failed",
        "txt",
    )
    assert not detect(rows)["findings"]


def test_small_sample_and_critical():
    r = detect(parse(b"INFO latency_ms=4200\nCRITICAL database offline", "txt"))
    assert r["latency_evaluated"] == 0
    assert len(r["findings"]) == 1 and r["findings"][0]["severity"] == "critical"


def test_unlabelled_server_failure():
    rows = parse(b"HTTP 502 upstream unavailable\n" * 3, "txt")
    assert detect(rows)["findings"][0]["type"] == "Recurring failure"
