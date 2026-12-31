"""Normalize application events with deterministic rules and no external services."""

import re
import unicodedata
from datetime import UTC, datetime, timedelta

from .anomalies import latency

LEVELS = {
    "WARN": "WARNING",
    "WRN": "WARNING",
    "ERR": "ERROR",
    "FATAL": "CRITICAL",
    "CRIT": "CRITICAL",
    "PANIC": "CRITICAL",
    "INFORMATION": "INFO",
    "INF": "INFO",
    "DBG": "DEBUG",
}
ALLOWED = {"TRACE", "DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL", "UNKNOWN"}
PREFIX = re.compile(
    r"^\s*\[?(?P<time>\d{4}-\d\d-\d\d[T ]\d\d:\d\d:\d\d(?:[.,]\d+)?(?:Z|[+-]\d\d:?\d\d)?|\d{10}(?:\d{3})?(?:\.\d+)?)\]?(?:\s+|(?=\[)|$)"
)
LEVEL = re.compile(
    r"^\s*\[?(" + "|".join(sorted(ALLOWED | LEVELS.keys())) + r")\b\]?\s*[:|-]?\s*",
    re.IGNORECASE,
)
ANSI = re.compile(r"\x1b\[[0-9;]*m")
CONTINUATION = re.compile(
    r'^\s*(?:at\s+\S+\(|Caused by:|Suppressed:|File ".+", line \d+|Traceback \(most recent call last\):|\.\.\. \d+ more)'
)
CATEGORIES = {
    "Authentication": r"\b(login|auth|authentication|authorization|unauthorized|forbidden|invalid credentials)\b",
    "Database": r"\b(database|postgres(?:ql)?|sql|mysql|deadlock|query|sqlite|mongodb|redis)\b",
    "Resource": r"\b(memory|cpu|disk|oom|storage|outofmemoryerror)\b",
    "Network": r"\b(dns|timeout|timed out|socket|connection|network|econnrefused|etimedout|timeouterror)\b",
    "Deployment": r"\b(deploy(?:ment|ed)?|rollback|rollout|release)\b",
    "HTTP": r"\b(http|request|response|404|5\d\d)\b",
}
ATTRIBUTES = {
    "service": (
        "service.name",
        "service",
        "service_name",
        "application",
        "app",
        "logger",
        "source",
    ),
    "environment": (
        "environment",
        "env",
        "deployment.environment",
        "service.environment",
    ),
    "trace_id": ("trace_id", "trace.id", "traceid", "trace-id"),
    "request_id": (
        "request_id",
        "request.id",
        "requestid",
        "request-id",
        "x-request-id",
        "correlation_id",
    ),
    "error_code": (
        "error.code",
        "error_code",
        "errorcode",
        "exception.type",
        "error.type",
    ),
    "http_status": (
        "http.response.status_code",
        "http.status_code",
        "http_status",
        "status_code",
        "status",
    ),
}
INLINE = re.compile(
    r'(?i)(?<![\w.-])(service|env|environment|trace[_-]?id|request[_-]?id|x-request-id|correlation_id|error_code|http_status|status_code|status)\s*[:=]\s*["\x27]?([\w./:-]{1,128})(?![\w./:-])'
)


def clean(value):
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Expected non-empty text.")
    value = unicodedata.normalize("NFC", ANSI.sub("", value))
    if len(value) > 8192 or re.search(
        r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f\ud800-\udfff]", value
    ):
        raise ValueError("Invalid text or field longer than 8,192 characters.")
    value = re.sub(r"\s+", " ", value).strip()
    if not value:
        raise ValueError("Expected non-empty text.")
    value = re.sub(r"(?i)\b(bearer|basic)\s+[^\s,;]+", r"\1 [redacted]", value)
    value = re.sub(r"(?i)(://[^/\s:@]+:)[^@\s/]+@", r"\1[redacted]@", value)
    return re.sub(
        r"""(?i)(["']?\b(?:password|passwd|token|access_token|refresh_token|secret|client_secret|api[-_]?key|authorization)["']?\s*[:=]\s*)(?:"[^"]*"|'[^']*'|[^\s,;]+)""",
        r"\1[redacted]",
        value,
    )


def text_records(lines):
    """Attach recognized stack frames without merging unrelated plain text events."""
    start = None
    message = ""
    stack = []
    for number, line in enumerate(lines, 1):
        line = line.rstrip("\r\n")
        if not line.strip():
            continue
        if start and (
            CONTINUATION.match(line)
            or (
                stack
                and (
                    line[0].isspace() or re.match(r"^[\w.]+(?:Error|Exception):", line)
                )
                and not PREFIX.match(line)
                and not LEVEL.match(line)
            )
        ):
            stack.append(line)
            if len(stack) > 256:
                raise ValueError(f"Line {start}: stack exceeds 256 lines.")
            continue
        if start:
            yield start, {"message": message, "stack": "\n".join(stack)}
        start, message, stack = number, line, []
    if start:
        yield start, {"message": message, "stack": "\n".join(stack)}


def field(record, keys):
    for key in keys:
        value = record.get(key)
        if value is None:
            value = record
            for part in key.split("."):
                value = value.get(part) if isinstance(value, dict) else None
        if value is not None and value != "" and not isinstance(value, dict):
            return value
    return None


def timestamp(value):
    if value is None:
        return None
    try:
        raw = str(value).strip()
        if re.fullmatch(r"-?\d+(?:\.\d+)?", raw):
            scale = 1000 if len(raw.split(".")[0].lstrip("-")) >= 12 else 1
            return datetime(1970, 1, 1, tzinfo=UTC) + timedelta(
                seconds=float(raw) / scale
            )
        when = datetime.fromisoformat(raw)
        return when.astimezone(UTC) if when.tzinfo else when.replace(tzinfo=UTC)
    except (ValueError, OverflowError):
        raise ValueError("Use ISO 8601 or Unix seconds or milliseconds.") from None


def category(message, status):
    if status in (401, 403):
        return "Authentication"
    for label, pattern in CATEGORIES.items():
        if re.search(pattern, message, re.IGNORECASE):
            return label
    return "HTTP" if status else "Application"


def normalize(record):
    if not isinstance(record, dict):
        raise TypeError("Expected a log object.")
    raw = field(
        record,
        (
            "message",
            "msg",
            "log.message",
            "log",
            "event.message",
            "event",
            "description",
            "error.message",
            "body",
        ),
    )
    if raw is None:
        raise ValueError("A message, msg, log, event or description field is required.")
    embedded = None
    if isinstance(raw, str) and "\n" in raw:
        head, tail = raw.split("\n", 1)
        if head.strip() and CONTINUATION.match(tail):
            raw, embedded = head, tail
    message = clean(raw)
    time = field(record, ("timestamp", "time", "datetime", "@timestamp", "date", "ts"))
    if time is None and (match := PREFIX.match(message)):
        time = match["time"]
        message = message[match.end() :] or message
    level = field(
        record,
        ("level", "severity", "loglevel", "log_level", "log.level", "severitytext"),
    )
    if level is None and (match := LEVEL.match(message)):
        level = match[1]
        message = message[match.end() :] or message
    level = clean(level).upper() if level is not None else "UNKNOWN"
    level = LEVELS.get(level, level)
    if level not in ALLOWED:
        raise ValueError("Unsupported log level.")
    inline = {k.lower(): v for k, v in INLINE.findall(message)}
    attrs = {}
    for name, keys in ATTRIBUTES.items():
        value = field(record, keys)
        if value is None:
            value = field(inline, keys)
        if name == "http_status":
            if value is None and (
                match := re.search(
                    r'\bHTTP(?:/\d(?:\.\d)?)?[" ]+\s*([1-5]\d\d)\b',
                    message,
                    re.IGNORECASE,
                )
            ):
                value = match[1]
            attrs[name] = int(value) if re.fullmatch(r"[1-5]\d\d", str(value)) else None
        else:
            if isinstance(value, int) and not isinstance(value, bool):
                value = str(value)
            value = clean(value) if value is not None else None
            if value and len(value) > 128:
                raise ValueError(f"{name} exceeds 128 characters.")
            attrs[name] = value
    if not attrs["service"] and (
        match := re.match(r"^\[([\w.-]{1,128})\]\s+(.+)$", message)
    ):
        attrs["service"], message = match.groups()
    attrs["service"] = attrs["service"] or "Unknown"
    stack = field(
        record,
        (
            "stack",
            "stack_trace",
            "stacktrace",
            "error.stack_trace",
            "exception.stacktrace",
        ),
    )
    if stack is None:
        stack = embedded
    if stack is not None and (
        not isinstance(stack, str) or len(stack) > 32768 or stack.count("\n") >= 256
    ):
        raise ValueError("Stack must be text up to 32,768 characters and 256 lines.")
    trace = (
        "\n".join(clean(line) for line in stack.split("\n") if line.strip())
        if stack
        else None
    )
    return {
        **attrs,
        "timestamp": timestamp(time),
        "level": level,
        "message": message,
        "category": category(
            message + " " + (attrs["error_code"] or ""), attrs["http_status"]
        ),
        "stack_trace": trace or None,
        "latency_ms": latency(record, message),
    }
