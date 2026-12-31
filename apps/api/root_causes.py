"""Evidence-based hypotheses. Scores order alternatives and never confirm causation."""

import re
from bisect import bisect_right
from collections import defaultdict
from datetime import timedelta

from .anomalies import failed

WINDOW = timedelta(minutes=15)
# A general category or status code alone is a symptom, not a specific mechanism.
RULES = [
    (
        "pool",
        r"\b(?:connection|database|db) pool (?:is )?(?:exhausted|exhaustion|full|at capacity)\b|too many connections",
        "Database connection pool exhaustion",
        "Check pool saturation, connection lifetimes and slow transactions against the healthy baseline.",
    ),
    (
        "deadlock",
        r"\bdeadlock(?:ed|s)?\b",
        "Database lock contention",
        "Inspect blocked queries and transaction lock order.",
    ),
    (
        "memory",
        r"out of memory|outofmemoryerror|\boom(?:killed)?\b|memory limit exceeded",
        "Memory exhaustion",
        "Compare heap usage, container limits and termination events.",
    ),
    (
        "storage",
        r"no space left|disk full|\benospc\b",
        "Storage exhaustion",
        "Check disk space, inode usage and write failures.",
    ),
    (
        "dns",
        r"nxdomain|enotfound|name resolution|dns (?:lookup )?(?:failure|failed|timeout)",
        "DNS resolution failure",
        "Compare resolver responses from affected and healthy instances.",
    ),
    (
        "refused",
        r"connection refused|econnrefused",
        "Upstream connection refusal",
        "Verify target port, listener availability and endpoint health.",
    ),
    (
        "token",
        r"(?:token|jwt) (?:has )?expired|expired (?:token|jwt)|invalid (?:issuer|audience)",
        "Token validity or identity configuration failure",
        "Check expiry, clock skew, issuer and audience.",
    ),
    (
        "timeout",
        r"\b(?:timed out|timeouts?|etimedout)\b",
        "Dependency or connection timeout",
        "Inspect upstream spans and timeout budgets to distinguish delay from resource saturation.",
    ),
]
RULES = [
    (key, re.compile(pattern, re.IGNORECASE), title, check)
    for key, pattern, title, check in RULES
]
GENERIC = {
    "Database": "Database dependency failure",
    "Network": "Network or dependency disruption",
    "HTTP": "Upstream HTTP service failure",
    "Resource": "Resource pressure",
    "Authentication": "Authentication configuration issue",
    "Application": "Application execution failure",
    "Deployment": "Release process failure",
}


def scope(event):
    return (
        event["service"].strip().casefold(),
        (event.get("environment") or "").strip().casefold(),
    )


def mechanism(text):
    text = text.replace("_", " ")
    if re.search(
        r"\b(?:no evidence of|not caused by|ruled out|no longer)\b", text, re.IGNORECASE
    ):
        return None
    return next(
        (
            (k, title, check)
            for k, pattern, title, check in RULES
            for match in pattern.finditer(text)
            if not re.search(
                r"\b(?:no|without|not|never)(?:\s+(?:a|an|any))?\s+$",
                text[: match.start()],
                re.IGNORECASE,
            )
            and not re.match(
                r"\s+(?:(?:was|is|were)\s+)?(?:not detected|not observed|ruled out)\b",
                text[match.end() :],
                re.IGNORECASE,
            )
        ),
        None,
    )


def correlation(event):
    if event.get("trace_id"):
        return "trace", scope(event)[1], event["trace_id"]
    if event.get("request_id"):
        return "request", scope(event), event["request_id"]
    return None


def evidence(kind, points, detail, rows=(), **extra):
    return {
        "kind": kind,
        "points": points,
        "detail": detail,
        "rows": list(dict.fromkeys(rows))[:10],
        **extra,
    }


def incident_links(events, incidents, key):
    if not events:
        return []
    service, environment = scope(events[0])
    if service == "unknown" or not environment:
        return []
    links = []
    for incident in incidents:
        if scope(incident) != (service, environment):
            continue
        opened = incident["created_at"]
        end = incident.get("resolved_at") or opened
        hit = next(
            (
                r
                for r in events
                if r["timestamp"]
                and opened - r["timestamp"] <= WINDOW
                and r["timestamp"] - end <= WINDOW
            ),
            None,
        )
        if not hit:
            continue
        match = mechanism(incident["title"])
        supports = bool(match and match[0] == key)
        links.append((supports, incident, hit))
    links.sort(
        key=lambda v: (
            not v[0],
            abs((v[2]["timestamp"] - v[1]["created_at"]).total_seconds()),
            str(v[1]["id"]),
        )
    )
    return [
        evidence(
            "incident",
            int(supports and i == 0),
            (
                "Matching mechanism in incident"
                if supports
                else "Incident overlaps the event window"
            )
            + f" · {item['title']}",
            [hit["source_row"]],
            incident_id=str(item["id"]),
            created_at=item["created_at"],
            resolved_at=item.get("resolved_at"),
        )
        for i, (supports, item, hit) in enumerate(links[:3])
    ]


def hypothesis(title, group, items, check, mechanism_found=False):
    row = group[0]
    score = sum(i["points"] for i in items)
    return {
        "title": title,
        "service": row["service"],
        "environment": row.get("environment"),
        "score": score,
        "evidence": items,
        "next_check": check,
        "mechanism": mechanism_found,
        "rows": list(dict.fromkeys(n for item in items for n in item["rows"])),
    }


def rank_causes(rows, signals, review, incidents):
    by_row = {r["source_row"]: r for r in rows}
    groups = defaultdict(list)
    diagnostics = defaultdict(list)
    traces = defaultdict(lambda: defaultdict(list))
    diagnostic_ids = set()
    anomaly_rows = defaultdict(set)
    candidates = []
    for finding in signals["anomalies"]["findings"]:
        for n in finding["source_rows"]:
            if n in by_row:
                anomaly_rows[n].add(finding["type"])
    for r in rows:
        key = scope(r)
        if correlation(r) and r["timestamp"] and failed(r):
            traces[correlation(r)][r["category"]].append(
                (r["timestamp"], r["source_row"])
            )
        if failed(r):
            groups[key, r["category"]].append(r)
        if failed(r) or r["source_row"] in anomaly_rows:
            rule = mechanism(
                " ".join(
                    [
                        r["message"],
                        r.get("error_code") or "",
                        (r.get("stack_trace") or "")[:512],
                    ]
                )
            )
            if rule:
                diagnostics[key, rule].append(r)
                diagnostic_ids.add(r["source_row"])
    for categories in traces.values():
        for times in categories.values():
            times.sort()

    # Include only categories verified by the graph, plus diagnostic latency signals.
    checked = {(scope(c), c["category"]): c for c in review["checks"]}
    episodes = []
    for (key, rule), matches in diagnostics.items():
        batch = []
        for r in sorted(
            matches,
            key=lambda x: (x["timestamp"] is None, x["timestamp"], x["source_row"]),
        ):
            moment = r["timestamp"]
            if (
                not batch
                or (moment is None) != (batch[0]["timestamp"] is None)
                or (moment and moment - batch[0]["timestamp"] > WINDOW)
            ):
                batch = []
                episodes.append((key, rule, batch))
            batch.append(r)
    for key, rule, events in episodes:
        events = [r for r in events if (key, r["category"]) in checked or not failed(r)]
        if not events:
            continue
        name, title, check = rule
        direct = any(failed(r) for r in events) and name != "timeout"
        events.sort(key=lambda r: (not failed(r), r["source_row"]))
        ids = [r["source_row"] for r in events]
        facts = [
            evidence(
                "log",
                2 if direct else 0,
                f"Row {ids[0]} · {events[0]['message'][:180]}",
                ids,
            )
        ]
        hits = sorted({kind for n in ids for kind in anomaly_rows[n]})
        if hits:
            facts.append(
                evidence(
                    "anomaly",
                    0,
                    "Same log evidence · " + ", ".join(hits),
                    [n for n in ids if anomaly_rows[n]],
                )
            )
        facts.extend(incident_links(events, incidents, name))
        # Do not count reprinted copies or an isolated slow request as independent effects.
        linked = []
        for r in events:
            trace = correlation(r)
            if not trace or not r["timestamp"] or not key[1] or key[0] == "unknown":
                continue
            for category, times in traces[trace].items():
                if category == r["category"]:
                    continue
                pos = bisect_right(times, (r["timestamp"], float("inf")))
                if pos < len(times) and times[pos][0] - r["timestamp"] <= WINDOW:
                    linked = [r["source_row"], times[pos][1]]
                    break
            if linked:
                break
        if linked:
            facts.append(
                evidence(
                    "sequence",
                    1,
                    f"A different failure followed in {by_row[linked[1]]['service']} on the same {trace[0]} ID ({trace[-1]}).",
                    linked,
                )
            )
        for change in review["deployments"]:
            if scope(change) != key or "after" not in change:
                continue
            overlaps = [
                r["source_row"]
                for r in events
                if r["timestamp"]
                and abs(r["timestamp"] - change["timestamp"]) <= WINDOW
            ]
            if overlaps:
                facts.append(
                    evidence(
                        "deployment",
                        0,
                        "Nearby deployment marker, for context only. "
                        + change["message"],
                        [change["row"], *overlaps],
                    )
                )
                break
        candidates.append(hypothesis(title, events, facts, check, direct))

    for (key, category), c in checked.items():
        events = groups[key, category]
        if not events or any(r["source_row"] in diagnostic_ids for r in events):
            continue
        facts = [
            evidence(
                "log",
                0,
                "Category alone does not establish a mechanism. " + c["example"],
                c["rows"],
            )
        ]
        hits = sorted({kind for n in c["rows"] for kind in anomaly_rows[n]})
        if hits:
            facts.append(
                evidence(
                    "anomaly",
                    0,
                    ", ".join(hits),
                    [n for n in c["rows"] if anomaly_rows[n]],
                )
            )
        facts.extend(incident_links(events, incidents, None))
        candidates.append(
            hypothesis(
                GENERIC.get(category, "Application failure"),
                events,
                facts,
                c["next_check"],
            )
        )

    for change in review["deployments"]:
        release = by_row[change["row"]]
        if "after" not in change:
            continue
        before, after = change["before"], change["after"]
        if not before["failures"] and not after["failures"]:
            continue
        facts = [evidence("deployment", 0, change["message"], [change["row"]])]
        facts.append(
            evidence(
                "comparison",
                0,
                f"Failed entries before: {before['failures']}/{before['events']}. After: {after['failures']}/{after['events']}.",
                before["failure_rows"] + after["failure_rows"],
            )
        )
        if before["failures"]:
            facts.append(
                evidence(
                    "counterevidence",
                    -2,
                    "Failures were already present before this change.",
                    before["failure_rows"],
                )
            )
        elif change["assessment"] == "temporal_association":
            facts.append(
                evidence(
                    "sequence",
                    1,
                    "Release preceded a higher failure share. No version control group was observed.",
                    [change["row"], *after["failure_rows"]],
                )
            )
        else:
            facts.append(
                evidence(
                    "limit", 0, "Insufficient samples or no clear failure increase."
                )
            )
        related = [by_row[n] for n in after["failure_rows"]]
        facts.extend(incident_links(related, incidents, None))
        candidates.append(
            hypothesis(
                "Release regression",
                [release],
                facts,
                "Compare the affected build with a healthy control version under similar traffic.",
            )
        )

    if not candidates:
        for f in signals["anomalies"]["findings"][:5]:
            ids = f["source_rows"]
            candidates.append(
                hypothesis(
                    "Service slowdown"
                    if f["type"] == "Latency spike"
                    else "Unexpected change in workload",
                    [by_row[ids[0]]],
                    [evidence("anomaly", 0, f["summary"], ids)],
                    "Compare this window with normal traffic and request traces.",
                )
            )

    candidates.sort(
        key=lambda h: (
            -h["score"],
            not h["mechanism"],
            h["service"],
            h["title"],
            h["rows"][0],
        )
    )
    top = candidates[0] if candidates else None
    tied = len(candidates) > 1 and top["score"] == candidates[1]["score"]
    eligible = (
        top
        and top["mechanism"]
        and top["score"] >= 4
        and any(e["kind"] == "incident" and e["points"] for e in top["evidence"])
    )
    status = (
        ("competing" if tied else "leading") if eligible else "insufficient_evidence"
    )
    for i, h in enumerate(candidates):
        h["rank"] = (
            candidates[i - 1]["rank"]
            if i and h["score"] == candidates[i - 1]["score"]
            else i + 1
        )
    return {"status": status, "hypotheses": candidates[:8], "total": len(candidates)}
