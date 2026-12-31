"""Read-only LangGraph investigation agents. Never execute log or document text."""

import logging
import re
from collections import Counter, defaultdict
from collections.abc import Callable
from datetime import UTC, datetime
from typing import TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime
from langsmith import tracing_context

from .anomalies import detect, failed
from .retrieval import encoder
from .root_causes import rank_causes

# Hypotheses require observable failure evidence. Semantic search supplies guidance only.
CHECKS = {
    "Database": "Compare pool wait times, active connections and slow transactions with the service baseline.",
    "Network": "Trace the failed calls and compare upstream latency with successful requests.",
    "HTTP": "Compare failing routes and status codes with gateway and upstream logs.",
    "Authentication": "Check token expiry, issuer and clock alignment at the time of failure.",
    "Resource": "Compare memory, CPU and disk usage with workload and container limits.",
    "Deployment": "Compare the affected version against a healthy instance on the previous version.",
    "Application": "Compare the first failing stack frame with a successful trace from the same service.",
}

RELEASE = re.compile(
    r"\b(?:deployed|rolled back|(?:deployment|rollout|release|rollback)\s+(?:completed|succeeded|successful|finished))\b",
    re.IGNORECASE,
)
NEGATED = re.compile(
    r"\b(?:not|never|failed|cancelled|canceled|unsuccessful|would|if|wasn't)\b",
    re.IGNORECASE,
)


class State(TypedDict, total=False):
    rows: list[dict]
    incidents: list[dict]
    analysis: dict
    signals: dict
    changes: dict
    guidance: dict
    review: dict
    report: dict


class Tools(TypedDict):
    search: Callable


def analyze_logs(state: State):
    rows = state["rows"]
    anomalies = detect(rows)
    failures = [r for r in rows if failed(r)]
    # Pick an evidence-backed query, prioritizing critical and repeated errors.
    grouped = defaultdict(list)
    for r in failures:
        grouped[r["service"], r["environment"], r["category"]].append(r)
    candidates = []
    for (service, env, category), group in grouped.items():
        group.sort(key=lambda r: r["level"] != "CRITICAL")
        candidates.append(
            {
                "service": service,
                "environment": env,
                "category": category,
                "critical": sum(r["level"] == "CRITICAL" for r in group),
                "rows": [r["source_row"] for r in group],
                "example": group[0]["message"][:180],
            }
        )
    candidates.sort(key=lambda c: (-c["critical"], -len(c["rows"]), c["rows"][0]))
    return {
        "signals": {
            "total": len(rows),
            "failures": len(failures),
            "groups": len(candidates),
            "candidates": candidates[:5],
            "anomalies": anomalies,
        }
    }


def retrieve_guidance(state: State, runtime: Runtime[Tools]):
    signals = state["signals"]
    candidates = signals["candidates"]
    if candidates:
        first = candidates[0]
        question = f"{first['service']} {first['category']} {first['example']}"
    elif signals["anomalies"]["findings"]:
        first = signals["anomalies"]["findings"][0]
        question = f"{first['service']} {first['type']} {first['example']}"
    else:
        return {"guidance": {"status": "skipped", "sources": []}}
    # A failed embedding or ranking service should not suppress the log report.
    for method in ("hybrid", "bm25"):
        try:
            result = runtime.context["search"](question[:220], method)
            sources = [
                s
                for s in result["sources"]
                if s.get("rerank_score") is None or s["rerank_score"] >= 0.10
            ]
            return {
                "guidance": {
                    "status": method if sources else "no_match",
                    "sources": sources,
                    "question": question[:220],
                }
            }
        except (RuntimeError, ValueError, TimeoutError):
            continue
    return {"guidance": {"status": "unavailable", "sources": []}}


def is_release(r):
    return (
        not failed(r)
        and RELEASE.search(r["message"])
        and not NEGATED.search(r["message"])
    )


def window_stats(rows):
    errors = [r for r in rows if failed(r)]
    return {
        "events": len(rows),
        "failures": len(errors),
        "failure_rows": [r["source_row"] for r in errors[:8]],
    }


def analyze_deployments(state: State):
    changes = []
    rows = state["rows"]
    releases = [r for r in rows if is_release(r)]
    releases.sort(
        key=lambda r: r["timestamp"] or datetime.min.replace(tzinfo=UTC), reverse=True
    )
    for r in releases[:10]:
        moment = r["timestamp"]
        change = {
            "service": r["service"],
            "environment": r["environment"],
            "timestamp": moment,
            "row": r["source_row"],
            "message": r["message"][:180],
        }
        if not moment or r["service"] == "Unknown" or not r["environment"]:
            changes.append({**change, "assessment": "missing_context"})
            continue
        before, after = [], []
        for event in rows:
            if (
                event["service"] != r["service"]
                or event["environment"] != r["environment"]
                or not event["timestamp"]
                or is_release(event)
            ):
                continue
            delta = (event["timestamp"] - moment).total_seconds()
            if -900 <= delta < 0:
                before.append(event)
            if 0 < delta <= 900:
                after.append(event)
        changes.append(
            {**change, "before": window_stats(before), "after": window_stats(after)}
        )
    return {"changes": {"count": len(releases), "events": changes}}


def verify(state: State):
    evidence = {r["source_row"]: r for r in state["rows"]}
    signals = state["signals"]
    checks = []
    for c in signals["candidates"]:
        valid = [
            n
            for n in c["rows"]
            if n in evidence
            and failed(evidence[n])
            and all(
                evidence[n][k] == c[k] for k in ("service", "environment", "category")
            )
        ]
        if valid and len(set(valid)) == len(c["rows"]):
            checks.append(
                {
                    **c,
                    "example": evidence[valid[0]]["message"][:180],
                    "count": len(valid),
                    "critical": sum(evidence[n]["level"] == "CRITICAL" for n in valid),
                    "rows": valid[:10],
                    "next_check": CHECKS.get(c["category"], CHECKS["Application"]),
                }
            )
    changes = []
    for change in state["changes"]["events"]:
        release = evidence.get(change["row"])
        if not release or not is_release(release):
            continue
        if "before" in change:
            b, a = change["before"], change["after"]
            if b["failures"]:
                outcome = "failures_predate_change"
            elif min(b["events"], a["events"]) < 5:
                outcome = "insufficient_samples"
            elif a["failures"] >= 3 and a["failures"] / a["events"] >= 0.25:
                outcome = "temporal_association"
            else:
                outcome = "no_clear_increase"
            change = {**change, "assessment": outcome}
        changes.append(change)
    gaps = []
    if not changes:
        gaps.append(
            "No completed deployment or rollback was identified in the log messages."
        )
    if any(c["assessment"] == "missing_context" for c in changes):
        gaps.append("Some releases lack a timestamp, environment or known service.")
    if state["changes"]["count"] > len(changes):
        gaps.append("Only the ten most recent release markers are shown.")
    if signals["groups"] > len(checks):
        gaps.append(
            "Only the five leading failure groups with valid evidence are shown."
        )
    if signals["anomalies"]["timed"] < signals["total"]:
        gaps.append("Untimed rows were excluded from release comparisons.")
    if state["guidance"]["status"] in ("unavailable", "no_match"):
        gaps.append(
            "Knowledge retrieval was unavailable."
            if state["guidance"]["status"] == "unavailable"
            else "No relevant knowledge passage was found."
        )
    if not signals["anomalies"]["latency_evaluated"]:
        gaps.append(
            "There were too few comparable latency measurements to test for spikes."
        )
    if changes:
        gaps.append(
            "Deployment timing is observational. Compare versions and control traffic before attributing cause."
        )
    return {"review": {"checks": checks, "deployments": changes, "gaps": gaps}}


def prioritize(actions, checks):
    """Rank only vetted checks. The model cannot add actions or change evidence."""
    actions = list(dict.fromkeys(actions))
    if len(actions) > 1 and checks:
        try:
            model = encoder()
            if model:
                query = " ".join(c["example"] for c in checks)[:400]
                scores = model.predict(query, actions)
                ranked = sorted(
                    zip(scores, actions, strict=True), key=lambda item: -item[0]
                )
                return [action for _, action in ranked], "minilm"
        except Exception:  # noqa: BLE001 - optional ONNX and tokenizer errors must not discard verified findings
            logging.getLogger(__name__).warning("Checklist reranking unavailable")
    return actions, "rules"


def correlate(state: State):
    analysis = rank_causes(
        state["rows"], state["signals"], state["review"], state["incidents"]
    )
    return {"analysis": analysis}


def report(state: State):
    signals = state["signals"]
    review = state["review"]
    findings = signals["anomalies"]["findings"]
    primary = review["checks"][0] if review["checks"] else None
    if primary:
        summary = f"Start with {primary['service']} ({primary['category'].lower()}). Row {primary['rows'][0]} reports “{primary['example']}”."
    elif findings:
        summary = f"Review {findings[0]['type'].lower()} in {findings[0]['service']}. No verified failure group was found."
    else:
        summary = "No failures or threshold violations were identified in this batch."
    analysis = state["analysis"]
    if analysis["status"] == "leading":
        top = analysis["hypotheses"][0]
        summary = f"Leading hypothesis for {top['service']}: {top['title']}. Verify against the cited evidence."
    elif analysis["status"] == "competing":
        summary = "Several hypotheses have equal support. Compare their evidence before selecting a cause."
    actions = list(dict.fromkeys(c["next_check"] for c in review["checks"]))
    if any(c["assessment"] == "temporal_association" for c in review["deployments"]):
        actions.append(CHECKS["Deployment"])
    if any(f["type"] == "Latency spike" for f in findings):
        actions.append(
            "Compare the slow requests with nearby normal requests and inspect downstream timing."
        )
    if not actions:
        actions.append("Collect a longer time window and compare with healthy traffic.")
    actions, ranking = prioritize(actions, review["checks"])
    return {
        "report": {
            "generated_at": datetime.now(UTC),
            "summary": summary,
            "root_cause": "unconfirmed",
            "analysis": analysis,
            "events": signals["total"],
            "failures": signals["failures"],
            "anomaly_counts": dict(Counter(f["type"] for f in findings)),
            "signals": [
                {**f, "source_rows": f["source_rows"][:10]} for f in findings[:5]
            ],
            "guidance": state["guidance"],
            "next_steps": actions,
            "check_ranking": ranking,
            **review,
            "agents": {
                "log_analysis": "complete",
                "retrieval": state["guidance"]["status"],
                "deployment_analysis": "complete"
                if review["deployments"]
                else "no_release",
                "verification": "complete",
                "reporting": "complete",
            },
        }
    }


def build_graph():
    graph = StateGraph(State, context_schema=Tools)
    graph.add_node("log_analysis", analyze_logs)
    graph.add_node("retrieval", retrieve_guidance)
    graph.add_node("deployment_analysis", analyze_deployments)
    graph.add_node("verification", verify)
    graph.add_node("correlation", correlate)
    graph.add_node("reporting", report)
    graph.add_edge(START, "log_analysis")
    graph.add_edge("log_analysis", "retrieval")
    graph.add_edge("log_analysis", "deployment_analysis")
    graph.add_edge(["retrieval", "deployment_analysis"], "verification")
    graph.add_edge("verification", "correlation")
    graph.add_edge("correlation", "reporting")
    graph.add_edge("reporting", END)
    return graph.compile()


workflow = build_graph()


def investigate(rows, search, incidents=()):
    with tracing_context(enabled=False):
        result = workflow.invoke(
            {"rows": rows, "incidents": list(incidents)}, context={"search": search}
        )
    return result["report"]
