type Evidence = {
  kind: string;
  detail: string;
  points: number;
  rows: number[];
  incident_id?: string;
  created_at?: string;
};
type Hypothesis = {
  title: string;
  rank: number;
  score: number;
  service: string;
  environment: string | null;
  evidence: Evidence[];
  next_check: string;
  rows: number[];
};
export type Analysis = {
  status: "leading" | "competing" | "insufficient_evidence";
  hypotheses: Hypothesis[];
  total: number;
};

const verdict = {
  leading: "Leading hypothesis · Human review required",
  competing: "Competing explanations · Shared highest score",
  insufficient_evidence: "Insufficient evidence to identify a leading cause",
};
export function Hypotheses({
  analysis,
  onRows,
}: {
  analysis: Analysis;
  onRows: (rows: number[], name: string) => void;
}) {
  return (
    <section className="causes">
      <h3>Ranked root cause hypotheses</h3>
      <p>{verdict[analysis.status]}</p>
      {analysis.total > 0 && (
        <details className="rubric">
          <summary>How scores work</summary>
          <p>
            A specific mechanism in a failed log adds 2 points. A later failure
            on the same trace or request adds 1. A matching incident adds 1. A
            release preceding an increase adds 1 to the release hypothesis,
            while earlier failures subtract 2. Repeated evidence adds no points.
          </p>
          <p>
            A leader needs 4 points, a mechanism and independent incident
            support. Points express relative support, not probability. Incident
            times use a 15-minute margin around the recorded interval.
          </p>
        </details>
      )}
      {analysis.hypotheses.map((h, i) => (
        <details key={i} className="cause" open={i === 0}>
          <summary>
            <span className="rank">#{h.rank}</span>
            <span>
              {h.title}
              <sub>
                {h.service} · {h.environment || "Environment unknown"}
              </sub>
            </span>
            <b>
              {h.score} {Math.abs(h.score) === 1 ? "pt" : "pts"}
            </b>
          </summary>
          <div className="reasons">
            {h.evidence.map((e, j) => (
              <div key={j} className="reason">
                <span
                  className={
                    e.points > 0 ? "support" : e.points < 0 ? "against" : ""
                  }
                >
                  {e.points > 0 ? "+" : ""}
                  {e.points}
                </span>
                <div>
                  <strong>{e.kind}</strong>
                  <p>{e.detail}</p>
                  {e.incident_id && (
                    <sub>
                      {e.incident_id} ·{" "}
                      {new Date(e.created_at!).toLocaleString()}
                    </sub>
                  )}
                  {e.rows.length > 0 && (
                    <button
                      className="link"
                      onClick={() => onRows(e.rows, h.title)}
                    >
                      {e.rows.length === 1 ? "Row" : "Rows"} {e.rows.join(", ")}
                    </button>
                  )}
                </div>
              </div>
            ))}
          </div>
          <div className="checknext">
            <strong>How to verify</strong>
            <p>{h.next_check}</p>
            <button className="link" onClick={() => onRows(h.rows, h.title)}>
              Inspect all cited rows
            </button>
          </div>
        </details>
      ))}
      {analysis.total > analysis.hypotheses.length && (
        <p>
          Showing the first {analysis.hypotheses.length} of {analysis.total}{" "}
          hypotheses.
        </p>
      )}
    </section>
  );
}
