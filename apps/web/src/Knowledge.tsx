import { useState, useEffect, FormEvent } from "react";
import {
  BookOpen,
  Search,
  Plus,
  ArrowUpRight,
  Files,
  Trash2,
  Library,
  X,
} from "lucide-react";
import { request } from "./data";

type Source = {
  title: string;
  kind: string;
  id: string;
  chunks: number;
  created_at: string;
};
type Result = {
  method: "hybrid" | "bm25" | "vector";
  reranker: "cross_encoder" | "term_coverage" | "none";
  mode: "extractive" | "generated" | "no_match";
  answer: string;
  sources: {
    source_id: string;
    title: string;
    kind: string;
    text: string;
    vector_score: number | null;
    bm25_score: number | null;
    rrf_score: number | null;
    rerank_score: number | null;
    passage: number;
  }[];
};
const examples = [
  "Why do checkout requests time out waiting for a database connection?",
  "What should I check after a spike in 401 errors?",
  "Why are workers running out of memory?",
  "How do I investigate a payment gateway outage?",
];
const sampleTitles = [
  "Database pool exhaustion",
  "Authentication failures",
  "Memory pressure on workers",
  "Payment gateway errors",
];
export function Knowledge({
  token,
  workspace,
  editable,
}: {
  token: string;
  workspace: string;
  editable: boolean;
}) {
  const [docs, setDocs] = useState<Source[]>([]);
  const [question, ask] = useState("");
  const [method, setMethod] = useState("hybrid");
  const [rerank, setRerank] = useState(true);
  const [filterKind, setKind] = useState("");
  const [filterTitle, setTitle] = useState("");
  const [limit, setLimit] = useState(4);
  const [result, answer] = useState<Result | null>(null);
  const [adding, form] = useState(false);
  const [selected, select] = useState<(Source & { passages: string[] }) | null>(
    null,
  );
  const [title, name] = useState(""),
    [content, write] = useState(""),
    [kind, type] = useState("Runbook");
  const [busy, wait] = useState(false),
    [error, fail] = useState(""),
    [confirm, remove] = useState(false);
  const demo = !token;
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
  const api = <T,>(path: string, method = "GET", body?: unknown) =>
    request<T>("knowledge" + path, token, workspace, method, body);
  useEffect(() => {
    if (!demo && editable) run(async () => setDocs(await api<Source[]>("")));
  }, []);
  if (!editable)
    return (
      <section className="card">
        <h1>Knowledge base</h1>
        <p>Only investigators can search or manage workspace documents.</p>
      </section>
    );
  function search(q: string) {
    if (!q.trim() || busy) return;
    ask(q);
    answer(null);
    run(async () =>
      answer(
        await api<Result>(demo ? "/demo/ask" : "/ask", "POST", {
          question: q,
          method,
          rerank,
          kind: filterKind || null,
          title: filterTitle,
          limit,
        }),
      ),
    );
  }
  function save(e: FormEvent) {
    e.preventDefault();
    run(async () => {
      const doc = await api<Source>("", "POST", { title, kind, content });
      setDocs([doc, ...docs]);
      name("");
      write("");
      form(false);
      answer(null);
    });
  }
  async function readFile(file?: File) {
    if (!file) return;
    if (!/\.(txt|md)$/i.test(file.name) || file.size > 200000) {
      fail("Select a UTF-8 .md or .txt file up to 50,000 characters.");
      return;
    }
    try {
      const text = new TextDecoder("utf-8", { fatal: true }).decode(
        await file.arrayBuffer(),
      );
      if (!text.trim() || text.length > 50000 || text.includes("\0"))
        throw Error();
      write(text);
      name(file.name.replace(/\.[^.]+$/, "").slice(0, 150));
      fail("");
    } catch {
      fail("Choose a non-empty UTF-8 text file of at most 50,000 characters.");
    }
  }
  return (
    <div className="kb">
      <div className="between intro">
        <div>
          <h1>Knowledge base</h1>
          <p>
            {demo
              ? "Explore four sample sources. Sign in to index your own documents."
              : "Search runbooks, postmortems and notes in this workspace."}
          </p>
        </div>
        {!demo && (
          <button
            className="primary"
            disabled={busy}
            onClick={() => {
              form(!adding);
              fail("");
              select(null);
            }}
          >
            {adding ? <X /> : <Plus />}
            {adding ? "Close" : "Add source"}
          </button>
        )}
      </div>
      {error && <p role="alert">{error}</p>}
      {adding && (
        <form onSubmit={save} className="card sourceform">
          <h2>Index a source</h2>
          <p>
            Paste text or choose a Markdown or text file. Remove secrets and
            private information first.
          </p>
          <fieldset disabled={busy}>
            <label>
              Import file
              <input
                type="file"
                accept=".md,.txt"
                onChange={(e) => readFile(e.target.files?.[0])}
              />
            </label>
            <label>
              Title
              <input
                required
                value={title}
                maxLength={150}
                onChange={(e) => name(e.target.value)}
              />
            </label>
            <label>
              Source type
              <select value={kind} onChange={(e) => type(e.target.value)}>
                {["Runbook", "Postmortem", "Note"].map((k) => (
                  <option key={k}>{k}</option>
                ))}
              </select>
            </label>
            <label>
              Document text
              <textarea
                rows={9}
                required
                maxLength={50000}
                value={content}
                onChange={(e) => write(e.target.value)}
              />
            </label>
            <div className="between">
              <p>{content.length.toLocaleString()} / 50,000</p>
              <button
                className="primary"
                disabled={!title.trim() || !content.trim() || busy}
              >
                {busy ? "Indexing…" : "Index source"}
              </button>
            </div>
          </fieldset>
        </form>
      )}
      {!adding && (
        <section className="card ask">
          <div className="row">
            <span className="glyph">
              <Library />
            </span>
            <h2>Ask the knowledge base</h2>
          </div>
          <form
            onSubmit={(e) => {
              e.preventDefault();
              search(question);
            }}
          >
            <input
              aria-label="Question"
              maxLength={800}
              placeholder="Describe a symptom or ask a question…"
              value={question}
              disabled={busy}
              onChange={(e) => {
                ask(e.target.value);
                answer(null);
              }}
            />
            <button className="primary" disabled={busy || !question.trim()}>
              <Search />
              {busy ? "Working…" : "Search"}
            </button>
          </form>
          <fieldset className="retrieval" disabled={busy}>
            <div className="methods" role="group" aria-label="Search method">
              {["hybrid", "bm25", "vector"].map((value, i) => (
                <button
                  key={value}
                  type="button"
                  aria-pressed={method === value}
                  onClick={() => {
                    setMethod(value);
                    answer(null);
                  }}
                >
                  {["Hybrid", "BM25", "Vector"][i]}
                </button>
              ))}
            </div>
            <label className="rerank">
              <input
                type="checkbox"
                checked={rerank}
                onChange={(e) => {
                  setRerank(e.target.checked);
                  answer(null);
                }}
              />
              Rerank
            </label>
            <div className="metadata">
              <label>
                Source type
                <select
                  value={filterKind}
                  onChange={(e) => {
                    setKind(e.target.value);
                    answer(null);
                  }}
                >
                  <option value="">All types</option>
                  {["Runbook", "Postmortem", "Note"].map((k) => (
                    <option key={k}>{k}</option>
                  ))}
                </select>
              </label>
              <label>
                Title contains
                <input
                  value={filterTitle}
                  maxLength={150}
                  placeholder="Any title"
                  onChange={(e) => {
                    setTitle(e.target.value);
                    answer(null);
                  }}
                />
              </label>
              <label>
                Results
                <select
                  value={limit}
                  onChange={(e) => {
                    setLimit(+e.target.value);
                    answer(null);
                  }}
                >
                  {[1, 2, 3, 4, 5, 6, 7, 8].map((n) => (
                    <option key={n}>{n}</option>
                  ))}
                </select>
              </label>
            </div>
            <p>
              {method === "hybrid"
                ? "Combines BM25 keywords and vector similarity."
                : method === "bm25"
                  ? "Matches keywords and exact error codes."
                  : "Matches meaning with local embeddings."}
            </p>
            {(filterKind || filterTitle || limit !== 4) && (
              <button
                className="link"
                onClick={() => {
                  setKind("");
                  setTitle("");
                  setLimit(4);
                  answer(null);
                }}
              >
                Clear filters
              </button>
            )}
          </fieldset>
        </section>
      )}
      {result && !adding && (
        <section className="card">
          <h2>
            {result.mode === "generated"
              ? "Generated answer"
              : result.mode === "extractive"
                ? "Best matching passage"
                : "No matching evidence"}
          </h2>
          <div className="answer">{result.answer}</div>
          {result.sources.length > 0 && (
            <p className="ranking">
              {result.method === "bm25"
                ? "BM25"
                : result.method === "vector"
                  ? "Vector search"
                  : "Hybrid search"}{" "}
              ·{" "}
              {result.reranker === "cross_encoder"
                ? "MiniLM reranking"
                : result.reranker === "term_coverage"
                  ? "Term coverage reranking"
                  : "Reranking off"}
            </p>
          )}
          {result.sources.length > 0 && (
            <h3>Sources · {result.sources.length}</h3>
          )}
          {result.sources.map((s, i) => (
            <details key={i} className="citation">
              <summary>
                [{i + 1}] {s.title} · Passage {s.passage}
              </summary>
              <div className="scoreline">
                <span>{s.kind}</span>
                {s.bm25_score != null && (
                  <span>BM25 {s.bm25_score.toFixed(3)}</span>
                )}
                {s.vector_score != null && (
                  <span>Cosine {s.vector_score.toFixed(3)}</span>
                )}
                {s.rrf_score != null && (
                  <span>Fusion {s.rrf_score.toFixed(5)}</span>
                )}
                {s.rerank_score != null && (
                  <span>Rerank {s.rerank_score.toFixed(3)}</span>
                )}
              </div>
              <div className="excerpt">{s.text}</div>
            </details>
          ))}
        </section>
      )}
      <section className="card">
        <h2 className="row">
          <Files />
          {demo ? "Sample sources" : "Indexed sources"} ·{" "}
          {demo ? examples.length : docs.length}
        </h2>
        {demo
          ? examples.map((q, i) => (
              <button
                className="source"
                key={q}
                disabled={busy}
                onClick={() => search(q)}
              >
                <BookOpen />
                <span>
                  {sampleTitles[i]}
                  <sub>{q}</sub>
                </span>
                <ArrowUpRight />
              </button>
            ))
          : docs.map((doc) => (
              <button
                key={doc.id}
                disabled={busy}
                className="source"
                onClick={() =>
                  run(async () => {
                    form(false);
                    remove(false);
                    select(
                      await api<Source & { passages: string[] }>("/" + doc.id),
                    );
                  })
                }
              >
                <BookOpen />
                <span>
                  {doc.title}
                  <sub>
                    {doc.kind} · {doc.chunks}{" "}
                    {doc.chunks === 1 ? "passage" : "passages"} ·{" "}
                    {new Date(doc.created_at).toLocaleDateString()}
                  </sub>
                </span>
                <ArrowUpRight />
              </button>
            ))}
        {!demo && !docs.length && !busy && (
          <p>Add a source to start searching this workspace.</p>
        )}
      </section>
      {selected && (
        <section className="card">
          <div className="between">
            <h2>{selected.title}</h2>
            <button aria-label="Close document" onClick={() => select(null)}>
              <X />
            </button>
          </div>
          {selected.passages.map((p, i) => (
            <div className="excerpt" key={i}>
              <b>Passage {i + 1}</b>
              <br />
              {p}
            </div>
          ))}
          <footer>
            {confirm ? (
              <>
                <button onClick={() => remove(false)}>Cancel</button>
                <button
                  disabled={busy}
                  onClick={() =>
                    run(async () => {
                      await api("/" + selected.id, "DELETE");
                      setDocs(docs.filter((d) => d.id !== selected.id));
                      select(null);
                      answer(null);
                    })
                  }
                >
                  Confirm permanent deletion
                </button>
              </>
            ) : (
              <button onClick={() => remove(true)}>
                <Trash2 />
                Delete source
              </button>
            )}
          </footer>
        </section>
      )}
    </div>
  );
}
export function RelatedKnowledge({
  token,
  workspace,
  question,
}: {
  token: string;
  workspace: string;
  question: string;
}) {
  const [result, set] = useState<Result | null>(null);
  const [busy, wait] = useState(false),
    [error, fail] = useState("");
  async function retrieve() {
    if (result) {
      set(null);
      return;
    }
    wait(true);
    fail("");
    try {
      set(
        await request<Result>(
          token ? "knowledge/ask" : "knowledge/demo/ask",
          token,
          workspace,
          "POST",
          { question: question.slice(0, 400), limit: 3 },
        ),
      );
    } catch (e) {
      fail((e as Error).message);
    } finally {
      wait(false);
    }
  }
  return (
    <div className="kb related">
      <button type="button" className="link" disabled={busy} onClick={retrieve}>
        <BookOpen />
        {busy
          ? "Searching…"
          : result
            ? "Hide related guidance"
            : "Find related guidance"}
      </button>
      {error && <p role="alert">{error}</p>}
      {result && (
        <>
          <p>
            {result.mode === "generated"
              ? "Generated answer"
              : result.mode === "extractive"
                ? "Best matching passage"
                : "No match"}
            {!token ? " · Demo sources" : ""}
          </p>
          <div className="answer">{result.answer}</div>
          {result.sources.map((s, i) => (
            <details key={i} className="citation">
              <summary>
                [{i + 1}] {s.title} · Passage {s.passage}
              </summary>
              <div className="excerpt">{s.text}</div>
            </details>
          ))}
        </>
      )}
    </div>
  );
}
