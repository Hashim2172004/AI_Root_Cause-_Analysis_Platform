"""Reproducible local RCA and retrieval evaluation with isolated synthetic data."""

import argparse
import json
import os
from datetime import UTC, datetime
from math import ceil
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter
from unittest.mock import patch

import httpx

from apps.api import knowledge_index as kb
from apps.api.investigation_graph import investigate
from apps.api.log_processing import parse

# Each query has one relevant source. Labels are independent of model output.
QUERIES = [
    ("How do I diagnose leaking database connections?", "Database pool exhaustion"),
    ("checkout blocked waiting for a free SQL session", "Database pool exhaustion"),
    ("active connections reached pool limit", "Database pool exhaustion"),
    ("HTTP 503 from payment gateway", "Payment gateway errors"),
    ("upstream card processor unavailable during checkout", "Payment gateway errors"),
    ("payments retries and request IDs", "Payment gateway errors"),
    ("401 after identity provider changes", "Authentication failures"),
    ("Why are sign-ins rejected?", "Authentication failures"),
    ("JWT audience and issuer mismatch", "Authentication failures"),
    (
        "worker containers killed for exceeding memory limits",
        "Memory pressure on workers",
    ),
    ("heap keeps growing after release", "Memory pressure on workers"),
    ("queue consumers restart under RAM pressure", "Memory pressure on workers"),
]

# Failure, incident description and expected first choice.
CASES = [
    ("SQL too many connections", "DB pool full", "Database connection pool exhaustion"),
    ("database deadlock detected", "Transaction deadlocks", "Database lock contention"),
    ("worker OOMKilled", "Memory limit exceeded", "Memory exhaustion"),
    ("write failed ENOSPC", "Disk full on host", "Storage exhaustion"),
    ("getaddrinfo ENOTFOUND", "DNS lookup failed", "DNS resolution failure"),
    ("socket ECONNREFUSED", "Connection refused", "Upstream connection refusal"),
    (
        "login JWT expired",
        "Expired token",
        "Token validity or identity configuration failure",
    ),
]
NEGATIVES = [
    "No deadlock detected",
    "Disk full ruled out",
    "No evidence of memory limit exceeded",
    "Timeout waiting for response",
    "Unexpected exception",
    "DNS lookup failed",  # unrelated incident
]


def scenario(message, title):
    base = {
        "service": "Orders",
        "environment": "prod",
        "trace_id": "abc123",
        "level": "ERROR",
    }
    data = [
        dict(
            base,
            timestamp="2026-03-01T09:00:00Z",
            level="INFO",
            message="Deployment completed",
        ),
        dict(base, timestamp="2026-03-01T09:00:05Z", message=message),
        dict(
            base,
            timestamp="2026-03-01T09:00:06Z",
            service="Gateway",
            message="HTTP 503",
        ),
    ]
    rows = parse(json.dumps(data).encode(), "json")
    incident = {
        "id": "synthetic",
        "title": title,
        "service": "Orders",
        "environment": "prod",
        "created_at": rows[1]["timestamp"],
    }
    return rows, [incident]


def search(question, method="hybrid"):
    corpus = kb.sample_sources()
    return kb.ask(
        "demo",
        question,
        lambda ids: {i: corpus[i] for i in ids},
        set(corpus),
        3,
        method,
        method == "hybrid",
    )


def grounded(result):
    corpus = kb.sample_sources()
    for s in result["sources"]:
        doc = corpus.get(s["source_id"])
        if (
            not doc
            or s["title"] != doc["title"]
            or s["passage"] != 1
            or s["text"] != doc["passages"][0]
        ):
            return False
    if not result["sources"]:
        return result["mode"] == "no_match" and result["answer"] == (
            "No matching evidence found. Try a different question or add a relevant source."
        )
    return (
        result["mode"] == "extractive"
        and result["answer"] == result["sources"][0]["text"] + " [1]"
    )


def retrieval_scores(method):
    ranks, misses, ungrounded, modes = [], [], [], set()
    for question, expected in QUERIES:
        result = search(question, method)
        modes.add(result["reranker"])
        hits = [s["title"] for s in result["sources"]]
        rank = hits.index(expected) + 1 if expected in hits else 0
        ranks.append(rank)
        if rank != 1:
            misses.append({"query": question, "expected": expected, "returned": hits})
        if not grounded(result):
            ungrounded.append(question)
    return {
        "queries": len(ranks),
        "top1": ranks.count(1),
        "hits_at_3": sum(bool(r) for r in ranks),
        "mrr_at_3": round(sum(1 / r for r in ranks if r) / len(ranks), 4),
        "rerankers": sorted(modes),
        "top1_misses": misses,
        "unsupported": ungrounded,
    }


def valid_evidence(report, rows, incidents):
    events = {r["source_row"]: r for r in rows}
    titles = {i["id"]: i["title"] for i in incidents}
    if report["root_cause"] != "unconfirmed":
        return False
    for h in report["analysis"]["hypotheses"]:
        cited = {n for e in h["evidence"] for n in e["rows"]}
        if not cited or cited != set(h["rows"]) or not cited <= events.keys():
            return False
        if sum(e["points"] for e in h["evidence"]) != h["score"]:
            return False
        for e in h["evidence"]:
            if e["kind"] == "incident":
                title = titles.get(e.get("incident_id"))
                if not title or title not in e["detail"]:
                    return False
            if e["kind"] == "log" and not any(
                events[n]["message"][:180] in e["detail"] for n in e["rows"]
            ):
                return False
    return True


def rca_scores():
    errors, false_leads, invalid, top1, leading = [], [], [], 0, 0
    for msg, title, expected in CASES + [
        (m, "Transaction deadlock", None) for m in NEGATIVES
    ]:
        rows, incidents = scenario(msg, title)
        report = investigate(rows, search, incidents)
        analysis = report["analysis"]
        candidates = analysis["hypotheses"]
        first = candidates[0]["title"] if candidates else None
        if expected:
            correct = first == expected and sum(h["rank"] == 1 for h in candidates) == 1
            top1 += correct
            leading += correct and analysis["status"] == "leading"
            if not correct or analysis["status"] != "leading":
                errors.append(
                    {
                        "case": msg,
                        "expected": expected,
                        "actual": first,
                        "status": analysis["status"],
                    }
                )
        elif analysis["status"] != "insufficient_evidence":
            false_leads.append(msg)
        if not valid_evidence(report, rows, incidents):
            invalid.append(msg)
    return {
        "positive_cases": len(CASES),
        "top1": top1,
        "correct_leaders": leading,
        "misses": errors,
        "negative_cases": len(NEGATIVES),
        "false_leads": false_leads,
        "invalid_references_or_confirmation": invalid,
    }


def measure(fn, runs):
    fn()
    elapsed = []
    for _ in range(runs):
        start = perf_counter()
        fn()
        elapsed.append((perf_counter() - start) * 1000)
    return {
        "runs": runs,
        "median_ms": round(median(elapsed), 2),
        "p95_ms": round(sorted(elapsed)[ceil(0.95 * runs) - 1], 2),
    }


def performance(runs, live):
    data = (
        b"2026-03-01T09:00:00Z INFO service=Orders OK\n" * 990
        + b"2026-03-01T09:00:01Z ERROR service=Orders database pool full\n" * 10
    )
    times = {
        "parse_10000": measure(lambda: parse(data * 10, "txt"), runs),
        "hybrid_search": measure(lambda: search(QUERIES[0][0]), runs),
        "parse_and_investigate_1000": measure(
            lambda: investigate(parse(data, "txt"), search), runs
        ),
    }
    if live:
        with httpx.Client(
            base_url="http://127.0.0.1:8000", trust_env=False, timeout=60
        ) as client:

            def sample():
                result = (
                    client.post("/v1/investigations/sample").raise_for_status().json()
                )
                if (
                    result["analysis"]["status"] != "leading"
                    or result["agents"]["retrieval"] != "hybrid"
                ):
                    raise ValueError("Sample investigation degraded")

            times["http_sample"] = measure(sample, runs)
    return times


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--runs", type=int, default=20)
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()
    if args.runs < 1:
        parser.error("runs must be positive")
    with (
        TemporaryDirectory() as temp,
        patch.dict(os.environ, RCA_QDRANT_PATH=temp, RCA_OLLAMA_MODEL=""),
    ):
        index = kb.index()
        try:
            results = {
                "timestamp": datetime.now(UTC).isoformat(),
                "mode": "extractive",
                "retrieval": {
                    m: retrieval_scores(m) for m in ("bm25", "vector", "hybrid")
                },
                "rca": rca_scores(),
                "latency": performance(args.runs, args.live),
            }
        finally:
            index.client.close()
            index.demo.close()
            kb.INDEX = None
    out = Path(".local/evaluation.json")
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(results, indent=2), encoding="utf8")
    print(out, results)


if __name__ == "__main__":
    main()
