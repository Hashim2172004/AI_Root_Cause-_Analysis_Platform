"""Strict file parsing and normalization. Never include input values in errors."""

import csv
import io
import json
import re

from .log_events import ANSI, normalize, text_records

MAX_BYTES = 5 * 1024 * 1024
MAX_ROWS = 10000
TYPES = {
    "csv": {"text/csv", "application/csv", "application/vnd.ms-excel", "text/plain"},
    "json": {"application/json", "text/json", "text/plain"},
    "jsonl": {
        "application/x-ndjson",
        "application/json",
        "application/jsonl",
        "text/plain",
    },
    "txt": {"text/plain"},
}
TYPES["ndjson"] = TYPES["jsonl"]


def fields(pairs):
    out = {}
    for key, value in pairs:
        key = key.strip().lower()
        if not key or key in out:
            raise ValueError("Empty or duplicate field name.")
        out[key] = value
    return out


def records(text, kind):
    if kind == "txt":
        yield from text_records(io.StringIO(text, newline=None))
    elif kind == "csv":
        reader = csv.reader(io.StringIO(text, newline=""), strict=True)
        try:
            header = next(reader, [])
            if not header or len(header) > 100:
                raise ValueError("Expected 1–100 CSV columns.")
            fields(zip(header, header))
            for row in reader:
                if not row:
                    continue
                if len(row) != len(header):
                    raise ValueError(
                        f"Line {reader.line_num}: column count differs from header."
                    )
                yield reader.line_num, fields(zip(header, row))
        except csv.Error:
            raise ValueError(f"Invalid CSV near line {reader.line_num}.") from None
    else:

        def reject(_):
            raise ValueError("Invalid JSON number.")

        try:
            if kind in ("jsonl", "ndjson"):
                for number, line in enumerate(io.StringIO(text, newline=None), 1):
                    if line.strip():
                        try:
                            item = json.loads(
                                line, object_pairs_hook=fields, parse_constant=reject
                            )
                        except ValueError:
                            raise ValueError(
                                f"Invalid JSON object on line {number}."
                            ) from None
                        yield number, item
                return
            obj = json.loads(text, object_pairs_hook=fields, parse_constant=reject)
        except json.JSONDecodeError as e:
            raise ValueError(
                f"Invalid JSON at line {e.lineno}, column {e.colno}."
            ) from None
        except (RecursionError, OverflowError):
            raise ValueError("JSON exceeds nesting or numeric limits.") from None
        if isinstance(obj, dict) and "logs" in obj:
            obj = obj["logs"]
            if not isinstance(obj, list):
                raise ValueError("Expected logs to be an array.")
        yield from enumerate(obj if isinstance(obj, list) else [obj], 1)


def parse(data, kind):
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise ValueError("Use a UTF-8 text file.") from None
    text = ANSI.sub("", text)
    if re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]", text):
        raise ValueError("Binary or control characters are not allowed.")
    rows = []
    for number, record in records(text, kind):
        if len(rows) >= MAX_ROWS:
            raise ValueError("Limit exceeded. Use at most 10,000 records per file.")
        try:
            rows.append(dict(source_row=number, **normalize(record)))
        except (TypeError, ValueError) as e:
            raise ValueError(f"Record {number}: {e}") from None
    if not rows:
        raise ValueError("The file contains no log records.")
    return rows
