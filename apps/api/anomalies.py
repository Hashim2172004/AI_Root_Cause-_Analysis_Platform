"""Explainable, batch-local detection. No model training or external calls."""

import math
import re
from collections import defaultdict, deque
from statistics import median

DURATION = re.compile(
    r"(?P<number>\d+(?:\.\d+)?)\s*(?P<unit>ms|s|us|µs|milliseconds?|seconds?)?",
    re.IGNORECASE,
)
INLINE = re.compile(
    r"\b(?P<label>latency|duration|elapsed|response[ _]time|request[ _]time|took)(?:_(?P<suffix>ms|s|us))?\s*(?:[:=]\s*|\s+)(?P<value>\d+(?:\.\d+)?\s*(?:ms|us|µs|s|milliseconds?|seconds?)?)\b",
    re.IGNORECASE,
)
SCALES = {
    "ms": 1,
    "s": 1000,
    "us": 0.001,
    "µs": 0.001,
    "millisecond": 1,
    "milliseconds": 1,
    "second": 1000,
    "seconds": 1000,
}


def duration(value, default):
    parsed = DURATION.fullmatch(str(value).strip())
    if not parsed:
        raise ValueError("Invalid latency. Use a nonnegative number and ms, s or us.")
    scale = SCALES[(parsed["unit"] or default).lower()]
    result = float(parsed["number"]) * scale
    if not math.isfinite(result) or result > 86400000:
        raise ValueError("Latency must be at most 24 hours.")
    return round(result, 6)


def latency(record, message):
    for base in ("latency", "duration", "response_time", "elapsed", "request_time"):
        for suffix in ("ms", "s", "us", ""):
            key = base + "_" + suffix if suffix else base
            value = record.get(key)
            if value not in (None, ""):
                return duration(value, suffix or "ms")
    match = INLINE.search(message)
    if match:
        try:
            return duration(match["value"], match["suffix"] or "ms")
        except ValueError:
            return None
    return None


VARIABLE = re.compile(
    r"\b(?:trace[_-]?id|request[_-]?id|correlation_id|user_id|id)\s*[:=]\s*[\w.-]+|\b[0-9a-f]{8}-[0-9a-f-]{25,}\b|\b[0-9a-f]{12,}\b|\b\d+(?:\.\d+)?(?:ms|s|us)?\b",
    re.IGNORECASE,
)


def template(r):
    return (
        r["error_code"],
        r["http_status"],
        VARIABLE.sub("#", r["message"].casefold()),
    )


def failed(r):
    return (
        r["level"] in ("ERROR", "CRITICAL")
        or (r["http_status"] or 0) >= 500
        or (
            r["level"] == "UNKNOWN"
            and bool(
                re.search(
                    r"\b(?:error|failed|failure|fatal|exception|panic)\b",
                    r["message"],
                    re.IGNORECASE,
                )
            )
        )
    )


def detect(rows):
    groups = defaultdict(list)
    for r in rows:
        groups[r["service"], r["environment"]].append(r)
    findings = []
    eligible = 0
    timed = 0
    surge_windows = 0
    pattern_streams = 0

    def emit(kind, severity, events, summary):
        first = events[0]
        findings.append(
            {
                "type": kind,
                "severity": severity,
                "service": first["service"],
                "environment": first["environment"],
                "summary": summary,
                "source_rows": [r["source_row"] for r in events],
                "start": first["timestamp"],
                "end": events[-1]["timestamp"],
                "example": first["message"][:180],
            }
        )

    for group in groups.values():
        # Untimed events are isolated so they cannot change time-window baselines.
        dated = sorted(
            (r for r in group if r["timestamp"]),
            key=lambda r: (r["timestamp"], r["source_row"]),
        )
        undated = [r for r in group if not r["timestamp"]]
        timed += len(dated)
        for stream in (dated, undated):
            if not stream:
                continue
            history = deque(maxlen=100)
            recent = deque(maxlen=60)
            pending = set()
            if len(stream) >= 15:
                pattern_streams += 1
            seen = set()
            errors = defaultdict(list)
            spikes = []
            for i, r in enumerate(stream):
                ms = r["latency_ms"]
                if ms is not None:
                    if len(history) >= 5:
                        eligible += 1
                        center = median(history)
                        mad = median(abs(x - center) for x in history)
                        threshold = max(
                            center * 2, center + 100, center + 6 * 1.4826 * mad
                        )
                        if ms >= threshold:
                            spikes.append((r, center, threshold))
                    history.append(ms)
                key = template(r)
                if failed(r):
                    errors[key].append((i, r))
                    if (key, r["level"] == "CRITICAL") not in seen and (
                        i >= 10 or r["level"] == "CRITICAL"
                    ):
                        reason = (
                            f"First occurrence after {i} earlier events."
                            if i
                            else "Critical event at the start of this stream."
                        )
                        emit(
                            "Unusual error",
                            "critical" if r["level"] == "CRITICAL" else "high",
                            [r],
                            reason,
                        )
                    seen.add((key, r["level"] == "CRITICAL"))
                elif i >= 14:
                    # Last five entries are compared only with earlier observations.
                    window = list(recent)
                    baseline = window[:-4]
                    if (
                        key not in pending
                        and all(k == key for k in window[-4:])
                        and baseline.count(key) / len(baseline) <= 0.1
                    ):
                        pending.add(key)
                        emit(
                            "Pattern burst",
                            "medium",
                            stream[i - 4 : i + 1],
                            f"5 consecutive matching messages. Previously {baseline.count(key)} of {len(baseline)} events.",
                        )
                recent.append(key)
            if spikes:
                peak, base, cutoff = max(spikes, key=lambda x: x[0]["latency_ms"])
                emit(
                    "Latency spike",
                    "high",
                    [s[0] for s in spikes],
                    f"Peak {peak['latency_ms']:g} ms at row {peak['source_row']}. Prior median {base:g} ms, threshold {cutoff:g} ms.",
                )
            for repeats in errors.values():
                left = 0
                included = []
                last = -1
                for right, (position, event) in enumerate(repeats):

                    def outside(start, event=event, position=position):
                        if event["timestamp"]:
                            return (
                                event["timestamp"] - start[1]["timestamp"]
                            ).total_seconds() > 600
                        return position - start[0] >= 50

                    while outside(repeats[left]):
                        left += 1
                    if right - left >= 2:
                        included.extend(
                            x[1] for x in repeats[max(last + 1, left) : right + 1]
                        )
                        last = right
                if included:
                    window = (
                        "10 minutes"
                        if included[0]["timestamp"]
                        else "50 entries in file order"
                    )
                    emit(
                        "Recurring failure",
                        "high",
                        included,
                        f"{len(included)} matching failures in clusters of at least 3 within {window}.",
                    )
        if dated:
            buckets = defaultdict(list)
            for r in dated:
                buckets[int(r["timestamp"].timestamp() // 60)].append(r)
            for minute, events in buckets.items():
                before = [
                    x for m in range(minute - 10, minute) for x in buckets.get(m, ())
                ]
                if len(before) < 10:
                    continue
                surge_windows += 1
                bad = [x for x in events if failed(x)]
                prior = sum(failed(x) for x in before) / len(before)
                rate = len(bad) / len(events)
                if len(bad) >= 3 and rate >= max(prior + 0.25, prior * 2):
                    emit(
                        "Error surge",
                        "high",
                        bad,
                        f"{len(bad)} of {len(events)} entries failed in one UTC minute ({rate:.0%}). Prior 10 minutes: {prior:.0%} of {len(before)} entries.",
                    )

    order = {"critical": 0, "high": 1, "medium": 2}
    findings.sort(
        key=lambda f: (
            order[f["severity"]],
            -len(f["source_rows"]),
            f["source_rows"][0],
        )
    )
    return {
        "findings": findings,
        "events": len(rows),
        "affected": len({i for f in findings for i in f["source_rows"]}),
        "timed": timed,
        "latency_samples": sum(r["latency_ms"] is not None for r in rows),
        "latency_evaluated": eligible,
        "surge_windows": surge_windows,
        "pattern_streams": pattern_streams,
    }
