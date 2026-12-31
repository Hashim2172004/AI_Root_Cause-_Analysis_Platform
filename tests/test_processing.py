import json
from datetime import UTC, datetime

import pytest

from apps.api.log_processing import parse


def test_text_stack_and_provenance():
    rows = parse(
        b"\x1b[31m2026-02-01 12:13:14,125 ERROR [billing] Database timeout trace_id=a1 request_id=42\x1b[0m\n  at Pool.query(pool.js:30)\nCaused by: connection failure password=hidden\n\nINFO [billing] retry",
        "txt",
    )
    first, second = rows
    assert first["timestamp"] == datetime(2026, 2, 1, 12, 13, 14, 125000, tzinfo=UTC)
    assert first["trace_id"] == "a1" and first["request_id"] == "42"
    assert first["service"] == "billing" and first["category"] == "Database"
    assert first["stack_trace"].count("\n") == 1
    assert "hidden" not in first["stack_trace"]
    assert second["source_row"] == 5 and second["stack_trace"] is None
    assert second["level"] == "INFO" and second["message"] == "retry"


@pytest.mark.parametrize(
    "value",
    [1704067200, 1704067200000, "2024-01-01T01:00:00+01:00", "2024-01-01T00:00:00"],
)
def test_time_and_nested_fields(value):
    row = parse(
        json.dumps(
            {
                "ts": value,
                "service": {"name": "edge"},
                "log": {"level": "wrn", "message": " Access   denied "},
                "trace": {"id": "T42"},
                "status_code": 403,
            }
        ).encode(),
        "json",
    )[0]
    assert row["timestamp"] == datetime(2024, 1, 1, tzinfo=UTC)
    assert row["level"] == "WARNING" and row["category"] == "Authentication"
    assert row["message"] == "Access denied" and row["trace_id"] == "T42"
    assert row["http_status"] == 403 and row["service"] == "edge"


def test_nested_stack_and_masks():
    row = parse(
        json.dumps(
            {
                "message": "Connection postgres://alex:hidden@localhost/db\n  at db.read(file.py:32)",
                "timestamp": 0,
            }
        ).encode(),
        "json",
    )[0]
    assert row["timestamp"].year == 1970
    assert row["stack_trace"] == "at db.read(file.py:32)"
    assert "hidden" not in row["message"]


def test_json_lines_malformed():
    with pytest.raises(ValueError, match="line 3"):
        parse(b'{"message":"ok"}\n\n{"msg":}', "jsonl")


def test_csv_aliases_and_repetition():
    rows = parse(
        b"ts,service.name,level,msg,request_id,environment\n1704067200000,api,err,HTTP 503,r1,prod\n1704067200000,api,err,HTTP 503,r1,prod",
        "csv",
    )
    assert len(rows) == 2 and rows[0]["http_status"] == 503
    assert rows[0]["environment"] == "prod" and rows[0]["level"] == "ERROR"
    assert rows[0]["request_id"] == "r1" and rows[0]["service"] == "api"
