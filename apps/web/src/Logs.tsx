import { useEffect, useRef, useState } from "react";
import {
  CloudUpload,
  FileText,
  RefreshCw,
  Search,
  CheckCircle2,
  Download,
} from "lucide-react";
import { request } from "./data";
import { RelatedKnowledge } from "./Knowledge";
import { Anomalies, Report, Finding } from "./Anomalies";
import { Investigation } from "./Investigation";
type Entry = {
  source_row: number;
  timestamp: string | null;
  message: string;
  service: string;
  category: string;
  level: string;
  trace_id: string | null;
  request_id: string | null;
  environment: string | null;
  error_code: string | null;
  http_status: number | null;
  stack_trace: string | null;
  latency_ms: number | null;
};
type Batch = {
  id: string;
  filename: string;
  size_bytes: number;
  records: number;
  created_at: string;
};
const limit = 5 * 1024 * 1024;
export function Logs({
  token,
  workspace,
  editable,
}: {
  token: string;
  workspace: string;
  editable: boolean;
}) {
  const [files, list] = useState<Batch[]>([]);
  const [selected, select] = useState<Batch | null>(null);
  const [rows, show] = useState<Entry[]>([]);
  const [report, setReport] = useState<Report | null>(null);
  const [finding, focus] = useState<Pick<
    Finding,
    "type" | "source_rows"
  > | null>(null);
  const [previewFile, keepFile] = useState<File | null>(null);
  const [batchKey, nextBatch] = useState(0);
  const evidence = useRef<HTMLDivElement>(null);
  const [file, choose] = useState<File | null>(null);
  const [busy, wait] = useState(false);
  const [error, fail] = useState("");
  const [query, search] = useState(""),
    [level, filter] = useState(""),
    [category, group] = useState("");
  const [page, go] = useState(0);
  const [service, setService] = useState("");
  const [trace, setTrace] = useState("");
  const [drag, hover] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  const reset = () => {
    focus(null);
    setTrace("");
    setService("");
    search("");
    filter("");
    group("");
    go(0);
  };
  async function load(batch: Batch, analysis?: Report) {
    nextBatch((n) => n + 1);
    keepFile(null);
    select(batch);
    show([]);
    setReport(null);
    reset();
    const path = "logs/" + batch.id;
    const [entries, report] = await Promise.all([
      request<Entry[]>(path, token, workspace),
      analysis || request<Report>(path + "/anomalies", token, workspace),
    ]);
    show(entries);
    setReport(report);
  }
  function sample() {
    run(async () => {
      const data = await request<Batch & { items: Entry[]; anomalies: Report }>(
        "logs/sample/anomalies",
      );
      reset();
      choose(null);
      keepFile(null);
      nextBatch((n) => n + 1);
      select(data);
      show(data.items);
      setReport(data.anomalies);
    });
  }
  async function run(action: () => Promise<void>) {
    wait(true);
    fail("");
    try {
      await action();
    } catch (e) {
      fail((e as Error).message);
    } finally {
      wait(false);
    }
  }
  function refresh() {
    if (token && editable)
      run(async () => {
        const result = await request<Batch[]>("logs", token, workspace);
        list(result);
        if (result.length)
          await load(result.find((b) => b.id === selected?.id) || result[0]);
      });
  }
  useEffect(refresh, []);
  if (!editable)
    return (
      <section className="card">
        <h1>Logs</h1>
        <p>Only investigators can upload and inspect application logs.</p>
      </section>
    );
  function pick(set: FileList | null) {
    hover(false);
    if (busy || !set?.length) return;
    choose(null);
    fail("");
    const f = set[0];
    if (set.length !== 1) return fail("Select one file at a time.");
    if (!/\.(csv|json|jsonl|ndjson|txt)$/i.test(f.name))
      return fail("Select a CSV, JSON, JSON Lines or TXT file.");
    if (!f.size || f.size > limit)
      return fail("Choose a non-empty file up to 5 MiB.");
    choose(f);
  }
  function send() {
    if (!file) return;
    run(async () => {
      const form = new FormData();
      form.append("file", file);
      const response = await fetch(token ? "/v1/logs" : "/v1/logs/preview", {
        method: "POST",
        headers: token
          ? { Authorization: "Bearer " + token, "X-Workspace-ID": workspace }
          : {},
        body: form,
      });
      const data = await response.json();
      if (!response.ok) {
        if (response.status === 401) window.dispatchEvent(new Event("expired"));
        throw Error(
          typeof data.detail === "string"
            ? data.detail
            : "Could not read this file.",
        );
      }
      choose(null);
      reset();
      if (token) {
        list([data, ...files].slice(0, 100));
        await load(data, data.anomalies);
      } else {
        keepFile(file);
        nextBatch((n) => n + 1);
        select(data);
        show(data.items);
        setReport(data.anomalies);
      }
    });
  }
  const evidenceRows = finding ? new Set(finding.source_rows) : null;
  const filtered = rows.filter(
    (x) =>
      (!evidenceRows || evidenceRows.has(x.source_row)) &&
      (!trace || x.trace_id === trace) &&
      (!service || x.service === service) &&
      (!category || x.category === category) &&
      (!level || x.level === level) &&
      [
        x.message,
        x.service,
        x.trace_id,
        x.request_id,
        x.environment,
        x.error_code,
        x.http_status,
        x.stack_trace,
      ]
        .join(" ")
        .toLowerCase()
        .includes(query.trim().toLowerCase()),
  );
  const offset = page * 25;
  function exportRows() {
    const url = URL.createObjectURL(
      new Blob([JSON.stringify(filtered, null, 2)], {
        type: "application/json",
      }),
    );
    const link = document.createElement("a");
    link.href = url;
    link.download = "processed-logs.json";
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
  return (
    <div className="logs">
      <div className="between intro">
        <div>
          <h1>Application logs</h1>
          <p>
            {token
              ? "Upload a file to your workspace and inspect normalized entries."
              : "Preview a file on the local server without saving it. Sign in to store logs."}
          </p>
        </div>
        {token && (
          <button className="date" disabled={busy} onClick={refresh}>
            <RefreshCw />
            Refresh
          </button>
        )}
      </div>
      <section className="card">
        <button
          className={"drop " + (drag ? "drag" : "")}
          disabled={busy}
          onClick={() => input.current?.click()}
          onDragOver={(e) => {
            e.preventDefault();
            hover(true);
          }}
          onDragLeave={() => hover(false)}
          onDrop={(e) => {
            e.preventDefault();
            pick(e.dataTransfer.files);
          }}
        >
          <CloudUpload />
          <b>{file ? file.name : "Drop a log file here or browse"}</b>
          <span>
            {file
              ? Math.ceil(file.size / 1024) + " KiB · Choose another file"
              : "CSV, JSON, JSON Lines or TXT · UTF-8 · Up to 5 MiB and 10,000 records"}
          </span>
        </button>
        <input
          hidden
          type="file"
          ref={input}
          accept=".csv,.json,.jsonl,.ndjson,.txt"
          aria-label="Log file"
          onChange={(e) => {
            pick(e.target.files);
            e.target.value = "";
          }}
        />
        <div className="between uploadbar">
          <details>
            <summary>Supported formats</summary>
            <p>
              Use a header row in CSV. JSON accepts an object, an array of
              objects or a logs array. Include a message field. Optional fields
              include timestamp (ISO 8601 or Unix seconds or milliseconds),
              level, service and latency_ms. Use one object per line in JSONL or
              NDJSON. TXT groups recognized stack frames with their event. Times
              without a zone are treated as UTC.
            </p>
          </details>
          <button className="primary" disabled={!file || busy} onClick={send}>
            {busy ? "Processing…" : token ? "Upload logs" : "Preview logs"}
          </button>
        </div>
        <p className="hint">
          Remove sensitive data before uploading. Only recognized fields are
          kept.
        </p>
        {!token && (
          <button
            disabled={busy}
            className="link tryAnomalies"
            onClick={sample}
          >
            Try anomaly detection with sample logs
          </button>
        )}
        {error && <p role="alert">{error}</p>}
      </section>
      {files.length > 0 && (
        <label>
          Recent uploads
          <select
            disabled={busy}
            value={selected?.id || ""}
            onChange={(e) => {
              const batch = files.find((f) => f.id === e.target.value)!;
              run(() => load(batch));
            }}
          >
            {files.map((b) => (
              <option key={b.id} value={b.id}>
                {b.filename} · {b.records} records ·{" "}
                {new Date(b.created_at).toLocaleString()}
              </option>
            ))}
          </select>
        </label>
      )}
      {selected && (
        <section className="card results">
          <div className="between logtitle">
            <div className="row">
              <FileText />
              <h2>{selected.filename}</h2>
            </div>
            <button
              className="link"
              disabled={!filtered.length}
              onClick={exportRows}
            >
              <Download />
              Export JSON
            </button>
          </div>
          {rows.length > 0 && (
            <p className="row">
              <CheckCircle2 />
              {rows.length.toLocaleString()}{" "}
              {rows.length === 1 ? "record" : "records"}{" "}
              {token ? "stored" : "previewed"} ·{" "}
              {
                rows.filter((r) => ["ERROR", "CRITICAL"].includes(r.level))
                  .length
              }{" "}
              at error or critical level
            </p>
          )}
          {rows.length > 0 && (
            <div className="logstats">
              <div>
                <b>
                  {
                    new Set(
                      rows.map((x) => x.service).filter((s) => s !== "Unknown"),
                    ).size
                  }
                </b>
                Known services
              </div>
              <div>
                <b>
                  {new Set(rows.map((x) => x.trace_id).filter(Boolean)).size}
                </b>
                Distinct traces
              </div>
              <div>
                <b>{rows.filter((x) => x.stack_trace).length}</b>Stack traces
              </div>
              <div>
                <b>{rows.filter((x) => !x.timestamp).length}</b>Missing
                timestamps
              </div>
            </div>
          )}
          {report && (
            <Investigation
              key={batchKey}
              file={previewFile}
              token={token}
              workspace={workspace}
              upload={selected.id}
              onRows={(source_rows, type) => {
                reset();
                focus({ source_rows, type });
                requestAnimationFrame(() =>
                  evidence.current?.scrollIntoView({ block: "start" }),
                );
              }}
            />
          )}
          {report && (
            <Anomalies
              key={selected.id || selected.filename}
              report={report}
              focus={(f) => {
                reset();
                focus(f);
                requestAnimationFrame(() =>
                  evidence.current?.scrollIntoView({ block: "start" }),
                );
              }}
            />
          )}
          <div ref={evidence} className="evidence">
            {finding && (
              <div className="between">
                <b>{finding.type} · Evidence</b>
                <button className="link" onClick={reset}>
                  Show all logs
                </button>
              </div>
            )}
          </div>
          {trace && (
            <button
              className="link tracefilter"
              onClick={() => {
                setTrace("");
                go(0);
              }}
            >
              Trace {trace} · Clear ×
            </button>
          )}
          <div className="filters">
            <div className="search">
              <Search />
              <input
                aria-label="Search logs"
                value={query}
                placeholder="Search logs or IDs"
                onChange={(e) => {
                  search(e.target.value);
                  go(0);
                }}
              />
            </div>
            <select
              aria-label="Log level"
              value={level}
              onChange={(e) => {
                filter(e.target.value);
                go(0);
              }}
            >
              <option value="">All levels</option>
              {[...new Set(rows.map((x) => x.level))].sort().map((l) => (
                <option key={l}>{l}</option>
              ))}
            </select>
            <select
              aria-label="Category"
              value={category}
              onChange={(e) => {
                group(e.target.value);
                go(0);
              }}
            >
              <option value="">All categories</option>
              {[...new Set(rows.map((x) => x.category))].sort().map((c) => (
                <option key={c}>{c}</option>
              ))}
            </select>
            <select
              aria-label="Service"
              value={service}
              onChange={(e) => {
                setService(e.target.value);
                go(0);
              }}
            >
              <option value="">All services</option>
              {[...new Set(rows.map((x) => x.service))].sort().map((s) => (
                <option key={s}>{s}</option>
              ))}
            </select>
            <button className="link" onClick={reset}>
              Reset
            </button>
          </div>
          {filtered.slice(offset, offset + 25).map((x) => (
            <div className="entry" key={x.source_row}>
              <div className="row">
                <span
                  className={
                    "badge " +
                    (["ERROR", "CRITICAL"].includes(x.level)
                      ? "critical"
                      : x.level === "WARNING"
                        ? "high"
                        : "low")
                  }
                >
                  {x.level}
                </span>
                <b>{x.service}</b>
                <span>{x.category}</span>
                <span>
                  {x.timestamp
                    ? new Date(x.timestamp).toISOString()
                    : "No timestamp"}
                </span>
                <span>#{x.source_row}</span>
              </div>
              <pre>{x.message}</pre>
              <div className="context">
                {x.latency_ms != null && <span>{x.latency_ms} ms</span>}
                {x.environment && <span>{x.environment}</span>}
                {x.http_status && <span>HTTP {x.http_status}</span>}
                {x.error_code && <span>{x.error_code}</span>}
                {x.trace_id && (
                  <button
                    title="Show all events for this trace"
                    onClick={() => {
                      reset();
                      setTrace(x.trace_id!);
                    }}
                  >
                    Trace {x.trace_id}
                  </button>
                )}
                {x.request_id && <span>Request {x.request_id}</span>}
              </div>
              {x.stack_trace && (
                <details>
                  <summary>Stack trace</summary>
                  <pre>{x.stack_trace}</pre>
                </details>
              )}
              <RelatedKnowledge
                token={token}
                workspace={workspace}
                question={[x.service, x.message, x.error_code].join(" ")}
              />
            </div>
          ))}
          {!filtered.length && !busy && <p>No matching records.</p>}
          <footer>
            <span>
              {filtered.length ? offset + 1 : 0}–
              {Math.min(offset + 25, filtered.length)} of {filtered.length}
            </span>
            <button disabled={!page} onClick={() => go(page - 1)}>
              Previous
            </button>
            <button
              disabled={offset + 25 >= filtered.length}
              onClick={() => go(page + 1)}
            >
              Next
            </button>
          </footer>
        </section>
      )}
    </div>
  );
}
