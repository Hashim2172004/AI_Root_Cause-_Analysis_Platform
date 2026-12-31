import { useState } from "react";
import { Workflow, Download, Play, CheckCircle2, Info } from "lucide-react";
import { request } from "./data";
import { Hypotheses, Analysis } from "./Hypotheses";

type WindowCounts = {
  events: number;
  failures: number;
  failure_rows: number[];
};
type Report = {
  analysis: Analysis;
  generated_at: string;
  summary: string;
  root_cause: string;
  events: number;
  failures: number;
  agents: Record<string, string>;
  anomaly_counts: Record<string, number>;
  checks: {
    category: string;
    service: string;
    environment: string | null;
    count: number;
    critical: number;
    rows: number[];
    example: string;
  }[];
  deployments: {
    row: number;
    message: string;
    timestamp: string | null;
    assessment: string;
    before?: WindowCounts;
    after?: WindowCounts;
    service: string;
    environment: string | null;
  }[];
  guidance: {
    status: string;
    question?: string;
    sources: { title: string; text: string; passage: number; kind: string }[];
  };
  gaps: string[];
  next_steps: string[];
  check_ranking: string;
};
const agents: Record<string, string> = {
  log_analysis: "Log analysis",
  retrieval: "Retrieval",
  deployment_analysis: "Deployment analysis",
  verification: "Verification",
  reporting: "Reporting",
};
const labels: Record<string, string> = {
  no_release: "No release",
  complete: "Complete",
  no_match: "No match",
  skipped: "Skipped",
  hybrid: "Hybrid search",
  bm25: "BM25 fallback",
  unavailable: "Unavailable",
  temporal_association: "Failures increased after the change",
  failures_predate_change: "Failures were already present before the change",
  no_clear_increase: "No clear increase in failures",
  insufficient_samples: "Too few events to compare",
  missing_context: "Missing deployment context",
};
export function Investigation({
  token,
  workspace,
  upload,
  file,
  onRows,
}: {
  token: string;
  workspace: string;
  upload?: string;
  file: File | null;
  onRows: (rows: number[], name: string) => void;
}) {
  const [report, set] = useState<Report | null>(null);
  const [busy, wait] = useState(false),
    [error, fail] = useState("");
  async function start() {
    wait(true);
    fail("");
    set(null);
    try {
      if (!token && file) {
        const form = new FormData();
        form.append("file", file);
        const response = await fetch("/v1/investigations/preview", {
          method: "POST",
          body: form,
        });
        if (!response.ok)
          throw new Error(
            "The file could not be investigated. Try previewing it again.",
          );
        set(await response.json());
      } else {
        if (token && !upload) throw new Error("Select a saved upload first.");
        set(
          await request<Report>(
            "investigations/" + (token ? upload : "sample"),
            token,
            workspace,
            "POST",
          ),
        );
      }
    } catch (e) {
      fail((e as Error).message);
    } finally {
      wait(false);
    }
  }
  function download() {
    const a = document.createElement("a");
    a.href = URL.createObjectURL(
      new Blob([JSON.stringify(report, null, 2)], { type: "application/json" }),
    );
    a.download = "investigation.json";
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  }
  return (
    <section className="investigate" aria-label="AI investigation">
      <div className="between">
        <h2 className="row">
          <Workflow />
          AI investigation
        </h2>
        <button className="primary" disabled={busy} onClick={start}>
          <Play />
          {busy ? "Investigating…" : report ? "Run again" : "Run investigation"}
        </button>
      </div>
      <p>
        Five LangGraph agents review the full upload using{" "}
        {token ? "workspace knowledge" : "sample runbooks"}.{" "}
        {file && !token
          ? "The original file is sent to the local server again for this run."
          : ""}
      </p>
      {error && <p role="alert">{error}</p>}
      {report && (
        <>
          <div className="summary">
            <b>{report.summary}</b>
            <p>
              {report.failures} failed entries out of {report.events} · Cause
              unconfirmed
            </p>
          </div>
          <details>
            <summary>Agent results</summary>
            {Object.entries(report.agents).map(([agent, outcome]) => (
              <div key={agent} className="between agent">
                <span>{agents[agent]}</span>
                <span className="row">
                  {["complete", "hybrid"].includes(outcome) ? (
                    <CheckCircle2 />
                  ) : (
                    <Info />
                  )}
                  {labels[outcome] || outcome}
                </span>
              </div>
            ))}
          </details>
          <Hypotheses analysis={report.analysis} onRows={onRows} />
          {report.checks.length > 0 && (
            <>
              <h3>Failure evidence</h3>
              {report.checks.map((c, i) => (
                <div className="proof" key={i}>
                  <b>
                    {c.service} · {c.category}
                  </b>
                  <p>
                    {c.environment || "Environment unknown"} · {c.count} failed
                    · {c.critical} critical
                  </p>
                  <pre>{c.example}</pre>
                  <button
                    className="link"
                    onClick={() => onRows(c.rows, c.category + " failures")}
                  >
                    View {c.rows.length} evidence{" "}
                    {c.rows.length === 1 ? "row" : "rows"}
                  </button>
                </div>
              ))}
            </>
          )}
          {report.deployments.length > 0 && (
            <>
              <h3>Deployment comparison</h3>
              {report.deployments.map((d) => (
                <div key={d.row} className="proof">
                  <b>{labels[d.assessment]}</b>
                  <p>
                    {d.service} · {d.environment} · Row {d.row}
                  </p>
                  <pre>{d.message}</pre>
                  {d.timestamp && <p>{new Date(d.timestamp).toISOString()}</p>}
                  {d.before && d.after && (
                    <p>
                      Failed entries in the 15 minutes before and after release
                    </p>
                  )}
                  {d.before && d.after && (
                    <div className="comparison">
                      <span>
                        Before{" "}
                        <b>
                          {d.before.failures} / {d.before.events}
                        </b>
                      </span>
                      <span>
                        After{" "}
                        <b>
                          {d.after.failures} / {d.after.events}
                        </b>
                      </span>
                    </div>
                  )}
                  <button
                    className="link"
                    onClick={() =>
                      onRows(
                        [
                          d.row,
                          ...(d.before?.failure_rows || []),
                          ...(d.after?.failure_rows || []),
                        ],
                        "Deployment comparison",
                      )
                    }
                  >
                    Inspect change and failure rows
                  </button>
                </div>
              ))}
            </>
          )}
          {report.guidance.sources.length > 0 && (
            <>
              <h3>Related guidance</h3>
              {report.guidance.sources.map((s, i) => (
                <details key={i}>
                  <summary>
                    {s.title} · Passage {s.passage}
                  </summary>
                  <p>{s.text}</p>
                </details>
              ))}
            </>
          )}
          {report.gaps.length > 0 && (
            <>
              <h3>Evidence limits</h3>
              <ul>
                {report.gaps.map((g) => (
                  <li key={g}>{g}</li>
                ))}
              </ul>
            </>
          )}
          <h3>Recommended checks</h3>
          {report.check_ranking === "minilm" && (
            <p>Ordered by MiniLM using the observed failures.</p>
          )}
          <ol>
            {report.next_steps.map((g) => (
              <li key={g}>{g}</li>
            ))}
          </ol>
          <button className="link" onClick={download}>
            <Download />
            Download investigation JSON
          </button>
        </>
      )}
    </section>
  );
}
