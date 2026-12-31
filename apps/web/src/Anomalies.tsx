import { useState } from "react";
import { Activity, ArrowDown, Download } from "lucide-react";

export type Finding = {
  type: string;
  severity: string;
  service: string;
  environment: string | null;
  source_rows: number[];
  summary: string;
  start: string | null;
  end: string | null;
  example: string;
};
export type Report = {
  findings: Finding[];
  events: number;
  affected: number;
  timed: number;
  latency_samples: number;
  latency_evaluated: number;
  surge_windows: number;
  pattern_streams: number;
};

export function Anomalies({
  report,
  focus,
}: {
  report: Report;
  focus: (f: Finding) => void;
}) {
  const [kind, select] = useState("");
  const [limit, more] = useState(5);
  const matches = report.findings.filter((f) => !kind || kind === f.type);
  function download() {
    const url = URL.createObjectURL(
      new Blob([JSON.stringify(report, null, 2)], { type: "application/json" }),
    );
    const link = document.createElement("a");
    link.download = "anomalies.json";
    link.href = url;
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
  return (
    <section className="detection">
      <div className="between">
        <h2 className="row">
          <Activity />
          Anomaly detection
        </h2>
        <button className="link" onClick={download}>
          <Download />
          Report
        </button>
      </div>
      <p>
        {report.findings.length} findings · {report.affected} of {report.events}{" "}
        records flagged across this file
      </p>
      <details>
        <summary>Detection coverage</summary>
        <p>
          Events are compared within the same service and environment. Findings
          can overlap.
        </p>
        <p>
          {report.latency_evaluated} of {report.latency_samples} latency values
          tested. Each needs five earlier measurements.
        </p>
        <p>
          {report.surge_windows} UTC minutes checked for error surges. Each
          needs ten prior events in the preceding ten minutes.
        </p>
        <p>
          {report.pattern_streams} streams had the 15 events needed to check for
          pattern bursts. New errors require ten prior events, except critical
          errors.
        </p>
        <p>
          Recurring failures require three matches in ten minutes.{" "}
          {report.events - report.timed} records without timestamps use a
          separate 50-entry window.
        </p>
      </details>
      {!!report.findings.length && (
        <div className="anomalytypes">
          <button
            aria-pressed={!kind}
            onClick={() => {
              select("");
              more(5);
            }}
          >
            All
          </button>
          {[...new Set(report.findings.map((f) => f.type))].map((t) => (
            <button
              key={t}
              aria-pressed={kind === t}
              onClick={() => {
                select(t);
                more(5);
              }}
            >
              {t}
            </button>
          ))}
        </div>
      )}
      {matches.slice(0, limit).map((f, i) => (
        <section className="finding" key={i}>
          <div className="row">
            <span className={"badge " + f.severity}>{f.severity}</span>
            <b>{f.type}</b>
          </div>
          <p className="hint">
            {[
              f.service,
              f.environment,
              f.start
                ? new Date(f.start)
                    .toISOString()
                    .replace("T", " ")
                    .replace(".000Z", " UTC")
                : "File order",
            ]
              .filter(Boolean)
              .join(" · ")}
          </p>
          <p>{f.summary}</p>
          <pre>{f.example}</pre>
          <button className="link" onClick={() => focus(f)}>
            View {f.source_rows.length}{" "}
            {f.source_rows.length === 1 ? "record" : "records"}
            <ArrowDown />
          </button>
        </section>
      ))}
      {matches.length > limit && (
        <button className="more" onClick={() => more(limit + 10)}>
          Show more findings
        </button>
      )}
      {!report.findings.length && (
        <p>
          No anomalies met the thresholds. Check coverage before drawing
          conclusions.
        </p>
      )}
    </section>
  );
}
