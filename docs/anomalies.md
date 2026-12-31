# Anomaly detection

Open [Logs](http://127.0.0.1:8000/#logs) and select **Try anomaly detection with sample logs**, or upload [the example CSV](../examples/anomalies.csv). Select a finding type, then **View records** to inspect the evidence. **Report** exports the complete analysis. **Export JSON** downloads the currently filtered log entries. A row can support several findings. The affected count includes it once.

The engine analyzes each file independently, grouped by service and environment. Supply both fields to avoid combining unrelated streams under an unknown service or environment. Timestamped records are ordered in UTC, with source row breaking ties. Untimed records are analyzed separately in file order. Findings describe symptoms and require investigation.

## How detection works

| Finding | Trigger |
| --- | --- |
| Unusual error | First occurrence of a failure pattern after 10 earlier events. Critical patterns are flagged immediately, including escalation from a lower level. |
| Error surge | At least three failures in a UTC calendar minute. The fraction of log entries that failed must at least double and increase by 25 percentage points relative to the previous ten calendar minutes, which must contain at least ten entries. |
| Latency spike | Compare each measurement against the last 5–100 prior measurements. Flag when it reaches the largest of twice the median, median plus 100 ms, and median plus six scaled median absolute deviations. Scaling factor is 1.4826. |
| Recurring failure | At least three matches within ten minutes or within 50 untimed entries. Matching clusters are combined per pattern. |
| Pattern burst | First five consecutive matches ending in a nonfailure when that pattern represented at most 10% of the preceding 10–56 entries. |

A failure is an ERROR or CRITICAL event, an HTTP 5xx event, or an unlabelled message containing a failure keyword. Patterns retain error code and HTTP status, case-fold messages and replace common identifiers and numbers with placeholders. These heuristics can group different messages. The error fraction measures logged events, not the fraction of failed requests.

Use `latency_ms`, `duration_ms`, `response_time_ms`, `elapsed_ms` or `request_time_ms`. Suffixes `_s` and `_us` indicate seconds and microseconds. Bare numeric values default to milliseconds. Values can also include units, such as `1.5s`. The parser recognizes inline measurements such as `latency=320ms` and `took 2 s`. Structured measurements must be nonnegative and at most 24 hours. Earlier uploads can recover inline measurements but require re-upload to capture previously discarded fields.

## API

- `POST /v1/logs/preview` and `POST /v1/logs` include an `anomalies` report.
- `GET /v1/logs/{upload_id}/anomalies` recomputes a report from stored entries for authorized investigators.
- `GET /v1/logs/sample/anomalies` returns synthetic data only.

Coverage counters show whether latency, error surge and pattern checks had sufficient history. A quiet report from a small sample does not establish a healthy service. No cross-file training, background monitoring, alerts or automated incident changes are enabled.
