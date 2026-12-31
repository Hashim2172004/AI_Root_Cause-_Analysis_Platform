# Investigation agents

In [Application logs](http://127.0.0.1:8000/#logs), preview a file, open a saved upload or choose **Try anomaly detection with sample logs**. Choose **Run investigation**. It always analyzes the whole batch, regardless of current table filters. Use the evidence buttons to inspect source rows. Download the JSON before navigating away. The server does not retain investigation reports.

## LangGraph workflow

```mermaid
flowchart LR
  A[Log analysis] --> B[Retrieval]
  A --> C[Deployment analysis]
  B --> D[Verification]
  C --> D
  D --> F[Rank root cause hypotheses]
  F --> E[Reporting]
```

- **Log analysis** runs the [anomaly checks](anomalies.md) and groups failed entries by service, environment and category. It prioritizes the five groups with the most critical entries, then the most failures. Evidence links include up to ten rows per group.
- **Retrieval** searches the [knowledge base](knowledge.md) for the leading failure or anomaly, using at most three passages. It skips uneventful batches. Reranked passages below 0.10 are omitted. If hybrid search fails, it retries with BM25. Guidance is context only. Retrieved text cannot initiate actions.
- **Deployment analysis** recognizes up to ten recent successful release and rollback markers in messages, such as `Deployment completed version=1.8.2` or `Rolled back to 1.8.1`. Include timestamp, service and environment. It compares logged events within 15 minutes on each side of a marker, excluding release events and equal timestamps. No CI/CD feed is connected.
- **Verification** checks failure membership against source rows. It flags prior failures, missing deployment context and sparse samples. Temporal association requires no prior failures in the window, at least five entries on each side, and at least three failed entries making up at least 25% of the later window. Other changes and sampling differences can confound this comparison.
- **Reporting** compiles the evidence, caveats and read-only diagnostic checks. The local MiniLM cross-encoder prioritizes multiple checks against observed failures. Without it the report uses rule order. Reports always leave the cause unconfirmed. No LLM, cloud key, remediation rights or LangSmith tracing are required.

## Ranked root cause hypotheses

Run an investigation and expand a hypothesis to see its evidence, score components and proposed check. Click a row number to inspect only the cited events. The JSON report includes `analysis.status`, `analysis.total` and up to eight ranked `analysis.hypotheses`. Equal scores share a rank.

Signed-in investigations automatically match workspace incidents by service and environment, ignoring case. A timestamped event must fall between 15 minutes before creation and 15 minutes after resolution. For an unresolved incident, the window is 15 minutes either side of creation. Creation time is a proxy for reporting time, not the start of the outage. Unknown services, missing environments and untimed rows do not earn incident support. The sample endpoint supplies a synthetic incident named DEMO-1048. Preview uploads never search private incidents.

The engine groups diagnostic messages by service, environment and mechanism in 15-minute episodes. It checks for pool exhaustion, deadlocks, memory or disk exhaustion, DNS failures, refused connections, token validity problems and timeouts. Generic failures and isolated latency spikes remain investigative leads.

| Observed evidence | Points |
| --- | --- |
| A specific mechanism appears in a failed entry | +2 |
| A different failure category follows within 15 minutes on the same trace in the same environment, or the same request ID within a service and environment | +1 |
| An overlapping incident title names the same mechanism | +1 |
| Release followed by an elevated failure share meeting the deployment comparison criteria | +1 for the release hypothesis |
| Failures already occurred before the change | −2 for the release hypothesis |
| Repeated copies, anomalies calculated from cited logs, generic timeouts, background knowledge and nearby release markers | 0 additional points |

This provisional rubric ranks support, not probability. It makes no assumption that before-and-after batches are version-controlled experiments. A leader requires four points, a specific mechanism and a matching incident. Ties at this threshold return `competing`. Weaker cases return `insufficient_evidence` with available leads. The engine does not modify incidents or mark causes as confirmed.

## Endpoints

| POST endpoint | Input and access |
| --- | --- |
| `/v1/investigations/sample` | Fixed synthetic checkout batch and demo documents |
| `/v1/investigations/preview` | Multipart `file`, same limits as [log ingestion](../README.md). The browser resends the preview file. Uses only sample documents. |
| `/v1/investigations/{upload_id}` | Existing stored upload, investigator bearer token and X-Workspace-ID. Searches only the authorized workspace. |

Calls run synchronously. The JSON includes agent statuses, findings, source row references, deployment comparisons, cited passages, gaps and recommended checks. Reports can contain sensitive excerpts. Handle exports with the same care as the original logs.
