import { ReactNode, useState } from "react";
import { signed } from "./ui";

// Hand-drawn SVG charts (no chart library: keeps the bundle small). One series each, so no legend;
// every chart has a hover tooltip and a table view for screen readers and exact values.

type Tip = { x: string; y: string; content: ReactNode } | null;

const pct = (part: number, whole: number) => (part / whole) * 100 + "%";

function Tooltip({ tip }: { tip: Tip }) {
  if (!tip) return null;
  return <div className="tooltip" style={{ insetInlineStart: tip.x, insetBlockStart: tip.y }}>{tip.content}</div>;
}

// GAS spread: one dot per coachee on the -2..+2 scale; equal scores stack upwards. Click opens the pathway.
export interface DotPoint { id: string; label: string; value: number; detail: string }

export function DotStrip({ points, onPick }: { points: DotPoint[]; onPick: (id: string) => void }) {
  const [tip, setTip] = useState<Tip>(null);
  const width = 640, pad = 28, step = 18;
  const x = (v: number) => pad + ((v + 2) / 4) * (width - 2 * pad);
  // Stack dots that share a score (rounded to 0.05 so near-equal values stack too)
  const stacks: Record<string, number> = {};
  points.forEach((p) => { const k = (Math.round(p.value * 20) / 20).toFixed(2); stacks[k] = (stacks[k] ?? 0) + 1; });
  const tallest = Math.max(1, ...Object.values(stacks));
  const baseY = Math.max(150, 40 + tallest * step);
  const height = baseY + 30;
  for (const k in stacks) stacks[k] = 0;
  const placed = [...points].sort((a, b) => a.value - b.value).map((p) => {
    const key = (Math.round(p.value * 20) / 20).toFixed(2);
    stacks[key] = (stacks[key] ?? 0) + 1;
    return { ...p, cx: x(p.value), cy: baseY - 14 - (stacks[key] - 1) * step };
  });
  return (
    <div className="chart-box">
      <svg className="chart" viewBox={`0 0 ${width} ${height}`} role="img" aria-label={`GAS score of ${points.length} coachees on a scale from -2 to +2`}>
        <rect x={x(-2)} y={8} width={x(0) - x(-2)} height={baseY - 8} fill="#f8f6f2" />
        <line className="zero" x1={x(0)} x2={x(0)} y1={8} y2={baseY} />
        <text className="tick" x={x(0) + 6} y={20}>expected (0)</text>
        <line className="axis" x1={pad} x2={width - pad} y1={baseY} y2={baseY} />
        {[-2, -1, 0, 1, 2].map((v) => <text key={v} className="tick" x={x(v)} y={baseY + 18} textAnchor="middle">{signed(v)}</text>)}
        {placed.map((p) => (
          <g key={p.id}>
            <circle className="pt" cx={p.cx} cy={p.cy} r={6} />
            <circle className="hit" cx={p.cx} cy={p.cy} r={11} tabIndex={0} role="button" aria-label={`${p.label}, GAS ${p.value.toFixed(2)}`}
              onMouseEnter={() => setTip({ x: pct(p.cx, width), y: pct(p.cy, height), content: <><b>{p.label}</b><br />GAS {p.value.toFixed(2)} · {p.detail}</> })}
              onMouseLeave={() => setTip(null)} onFocus={() => setTip({ x: pct(p.cx, width), y: pct(p.cy, height), content: <><b>{p.label}</b><br />GAS {p.value.toFixed(2)}</> })}
              onBlur={() => setTip(null)} onClick={() => onPick(p.id)} onKeyDown={(e) => e.key === "Enter" && onPick(p.id)} />
          </g>
        ))}
      </svg>
      <Tooltip tip={tip} />
      <details>
        <summary>Show as table</summary>
        <table><thead><tr><th>Coachee</th><th>GAS</th><th>Detail</th></tr></thead>
          <tbody>{placed.map((p) => <tr key={p.id}><td>{p.label}</td><td>{p.value.toFixed(2)}</td><td>{p.detail}</td></tr>)}</tbody></table>
      </details>
    </div>
  );
}

// Rating trend for one goal: x = session, y = -2..+2, crosshair + tooltip on hover
export interface TrendPoint { id: string; date: string; rating: number; made: number; kept: number }

export function TrendChart({ points, baseline }: { points: TrendPoint[]; baseline: number | null }) {
  const [active, setActive] = useState<number | null>(null);
  const width = 420, height = 170, padX = 34, padY = 14;
  if (points.length === 0) return <p className="muted">No sessions yet.</p>;
  const x = (i: number) => padX + (points.length === 1 ? (width - 2 * padX) / 2 : (i * (width - 2 * padX)) / (points.length - 1));
  const y = (r: number) => padY + ((2 - r) * (height - 2 * padY - 20)) / 4;
  const path = points.map((p, i) => (i ? "L" : "M") + x(i) + "," + y(p.rating)).join(" ");
  const shortDate = (d: string) => new Date(d + "T00:00:00").toLocaleDateString("en-GB", { day: "numeric", month: "short" });
  const a = active === null ? null : points[active];
  return (
    <div className="chart-box" onMouseLeave={() => setActive(null)}>
      <svg className="chart" viewBox={`0 0 ${width} ${height}`} role="img"
        aria-label={"Ratings by session: " + points.map((p) => shortDate(p.date) + " " + signed(p.rating)).join(", ")}>
        {[-2, -1, 0, 1, 2].map((v) => (
          <g key={v}>
            <line className={v === 0 ? "zero" : "axis"} x1={padX} x2={width - 8} y1={y(v)} y2={y(v)} />
            <text className="tick" x={padX - 8} y={y(v) + 4} textAnchor="end">{signed(v)}</text>
          </g>
        ))}
        {baseline !== null && <text className="tick" x={width - 8} y={y(baseline) - 4} textAnchor="end">start {signed(baseline)}</text>}
        {a && <line className="cross" x1={x(active!)} x2={x(active!)} y1={padY} y2={height - 20} />}
        <path className="series" d={path} />
        {points.map((p, i) => <circle key={p.id} className={"pt" + (i === active ? " active" : "")} cx={x(i)} cy={y(p.rating)} r={5} />)}
        {points.map((p, i) => (
          <text key={"d" + p.id} className="tick" x={x(i)} y={height - 4} textAnchor="middle">{shortDate(p.date)}</text>
        ))}
        {/* Hit columns wider than the marks */}
        {points.map((p, i) => (
          <rect key={"h" + p.id} className="hit" x={x(i) - (width - 2 * padX) / Math.max(points.length - 1, 1) / 2} y={0}
            width={(width - 2 * padX) / Math.max(points.length - 1, 1)} height={height} onMouseEnter={() => setActive(i)} />
        ))}
      </svg>
      {a && (
        <div className="tooltip" style={{ insetInlineStart: (x(active!) / width) * 100 + "%", insetBlockStart: (y(a.rating) / height) * 100 + "%" }}>
          <b>{shortDate(a.date)}</b> · rating {signed(a.rating)}<br />commitments kept {a.kept} of {a.made}
        </div>
      )}
    </div>
  );
}

// Coach load: active coachees as a bar, the coach's maximum as a tick. Over capacity = serious colour + label.
export interface LoadRow { id: string; label: string; active: number; max: number | null; over: boolean }

export function CapacityBars({ rows, onPick }: { rows: LoadRow[]; onPick: (id: string) => void }) {
  const top = Math.max(...rows.map((r) => Math.max(r.active, r.max ?? 0)), 1);
  return (
    <div>
      {rows.map((r) => (
        <button key={r.id} className="bar-row" onClick={() => onPick(r.id)} aria-label={`${r.label}: ${r.active} active of max ${r.max ?? "unknown"}. Open caseload`}>
          <span><b>{r.label}</b></span>
          <span className="bar-track">
            <span className={"bar-fill" + (r.over ? " over" : "")} style={{ inlineSize: (r.active / top) * 100 + "%" }} />
            {r.max !== null && <span className="bar-cap" style={{ insetInlineStart: (r.max / top) * 100 + "%" }} title={"max " + r.max} />}
          </span>
          <span className="small">{r.active} / {r.max ?? "?"} {r.over && <b style={{ color: "#a4471b" }}>over</b>}</span>
        </button>
      ))}
      <div className="legend" style={{ marginBlockStart: 8 }}>
        <span><i style={{ background: "var(--blue)" }} />active coachees</span>
        <span><i style={{ background: "var(--ink)", inlineSize: 2 }} />maximum</span>
        <span><i style={{ background: "var(--serious)" }} />over maximum</span>
      </div>
    </div>
  );
}

// Mean GAS per group, bars from 0 on a 0..2 scale, n shown on every row
export function GroupBars({ rows }: { rows: { group: string; n: number; mean: number | null; atTarget: number }[] }) {
  return (
    <div>
      {rows.map((r) => (
        <div key={r.group} className="bar-row" title={`${r.atTarget} of ${r.n} at GAS ≥ 0`}>
          <span>{r.group} <span className="muted small">n={r.n}</span></span>
          <span className="bar-track">
            <span className="bar-fill" style={{ inlineSize: Math.max(0, (r.mean ?? 0) / 2) * 100 + "%" }} />
          </span>
          <span className="small"><b>{r.mean === null ? "–" : r.mean.toFixed(2)}</b></span>
        </div>
      ))}
    </div>
  );
}
