import { useState } from "react";
import { Layers3, CircleDot, ScanSearch, CircleCheck } from "lucide-react";
import { Item, levels, cap, states } from "./data";

function line(values: number[], w: number, h: number, max: number) {
  const step = w / (values.length - 1);
  const y = (v: number) => h - (h * v) / max;
  return values.reduce(
    (p, v, i) =>
      i
        ? p +
          ` C${(i - 0.6) * step},${y(values[i - 1])} ${(i - 0.4) * step},${y(v)} ${i * step},${y(v)}`
        : "M0," + y(v),
    "",
  );
}
const colors = ["#0d9488", "#ed665e", "#8372df", "#2aa475"];
export function Charts({
  items,
  days,
  filter,
}: {
  items: Item[];
  days: number;
  filter: (status: string, level: string) => void;
}) {
  const [hover, setHover] = useState<number | null>(null);
  const dates = Array.from({ length: days }, (_, i) => {
    const d = new Date();
    d.setDate(d.getDate() + i - days + 1);
    return d;
  });
  const counts = (rows: Item[]) =>
    dates.map(
      (d) =>
        rows.filter(
          (x) => new Date(x.created_at).toDateString() === d.toDateString(),
        ).length,
    );
  const total = counts(items),
    urgent = counts(
      items.filter((x) => ["high", "critical"].includes(x.severity)),
    );
  const max = Math.ceil(Math.max(...total, 4) / 4) * 4;
  const label = (d: Date) =>
    d.toLocaleDateString("en-US", { month: "short", day: "numeric" });
  const levelsCount = levels.map(
    (l) => items.filter((i) => i.severity === l).length,
  );
  let start = 0;
  const ring = levelsCount
    .map((n, i) => {
      const from = start;
      start += (n / items.length) * 100;
      return `var(--${levels[i]}) ${from}% ${Math.max(from, start - 0.6)}%, white ${Math.max(from, start - 0.6)}% ${start}%`;
    })
    .join(",");
  return (
    <>
      <div className="metrics">
        {["Total incidents", "Open", "Investigating", "Resolved"].map(
          (name, i) => {
            const Icon = [Layers3, CircleDot, ScanSearch, CircleCheck][i];
            const rows = i
              ? items.filter((x) => x.status === states[i - 1])
              : items;
            const series = counts(rows);

            return (
              <button
                className="card metric"
                key={name}
                onClick={() => filter(states[i - 1] || "", "")}
              >
                <div className="row">
                  <span
                    className="glyph"
                    style={{ background: colors[i] + "16", color: colors[i] }}
                  >
                    <Icon size={18} />
                  </span>
                  {name}
                </div>
                <div className="between">
                  <strong>{rows.length}</strong>
                  <svg width="90" height="32" viewBox="0 0 90 32">
                    <defs>
                      <linearGradient id={"fill" + i} x2="0" y2="1">
                        <stop stopColor={colors[i]} stopOpacity=".22" />
                        <stop
                          offset="1"
                          stopColor={colors[i]}
                          stopOpacity="0"
                        />
                      </linearGradient>
                    </defs>
                    <path
                      d={
                        line(series, 90, 26, Math.max(...series, 1)) +
                        " L90 32 H0Z"
                      }
                      fill={`url(#fill${i})`}
                    />
                    <path
                      d={line(series, 90, 26, Math.max(...series, 1))}
                      stroke={colors[i]}
                      strokeWidth="2"
                      fill="none"
                    />
                  </svg>
                </div>
              </button>
            );
          },
        )}
      </div>
      <div className="charts">
        <section className="card trend">
          <div className="between">
            <h2>Incident trends</h2>
            <div className="legend">
              <span>Total</span>
              <span>High & critical</span>
            </div>
          </div>
          <div
            className="plot"
            onMouseLeave={() => setHover(null)}
            onMouseMove={(e) => {
              const r = e.currentTarget.getBoundingClientRect();
              setHover(
                Math.max(
                  0,
                  Math.min(
                    days - 1,
                    Math.round(((e.clientX - r.left) / r.width) * (days - 1)),
                  ),
                ),
              );
            }}
          >
            {[0, 1, 2, 3, 4].map((n) => (
              <div className="gridline" style={{ top: n * 25 + "%" }} key={n}>
                <span>{max - (n * max) / 4}</span>
              </div>
            ))}
            <svg
              viewBox="0 0 600 170"
              preserveAspectRatio="none"
              width="100%"
              height="100%"
            >
              <defs>
                <linearGradient id="area" x2="0" y2="1">
                  <stop stopColor="#10b7a2" stopOpacity=".22" />
                  <stop offset="1" stopColor="#10b7a2" stopOpacity=".01" />
                </linearGradient>
              </defs>
              <path
                d={line(total, 600, 170, max) + " L600 170 H0Z"}
                fill="url(#area)"
              />
              {[total, urgent].map((s, i) => (
                <path
                  key={i}
                  d={line(s, 600, 170, max)}
                  stroke={i ? "#9480ed" : "#0baa99"}
                  strokeWidth="2.6"
                  vectorEffect="non-scaling-stroke"
                  fill="none"
                />
              ))}
            </svg>
            {dates.map(
              (d, i) =>
                (i % (days === 30 ? 5 : days === 14 ? 2 : 1) === 0 ||
                  (i === days - 1 && days !== 14)) && (
                  <span
                    className="x"
                    key={i}
                    style={{ left: (i / (days - 1)) * 100 + "%" }}
                  >
                    {label(d)}
                  </span>
                ),
            )}
            {hover !== null && dates[hover] && (
              <div
                className="tip"
                style={{ left: Math.min(75, (hover / (days - 1)) * 100) + "%" }}
              >
                {label(dates[hover])} · {total[hover]} total
                <br />
                {urgent[hover]} high & critical
              </div>
            )}
          </div>
        </section>
        <section className="card severity">
          <h2>Severity breakdown</h2>
          <div className="distribution">
            <div
              className="ring"
              style={{
                background: items.length
                  ? "conic-gradient(" + ring + ")"
                  : "#edf1f5",
              }}
            >
              <div>
                <strong>{items.length}</strong>Total
              </div>
            </div>
            <div className="key">
              {levels.map((l, i) => (
                <button key={l} onClick={() => filter("", l)}>
                  <i className={l} />
                  {cap(l)}
                  <b>{levelsCount[i]}</b>
                </button>
              ))}
            </div>
          </div>
        </section>
      </div>
    </>
  );
}
