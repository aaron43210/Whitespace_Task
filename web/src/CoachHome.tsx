import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Caseload, get } from "./api";
import { ErrorCard, FlagBadge, gasWords, Loading, StatusBadge } from "./ui";

// Coach caseload: who needs attention before the next session, and why (journey J1)
export function CoachHome({ coachId, isOwner, onOpen, onBack }: { coachId: string; isOwner: boolean; onOpen: (id: string) => void; onBack?: () => void }) {
  const caseload = useQuery({ queryKey: ["caseload", coachId], queryFn: () => get<Caseload>("/v1/coaches/" + coachId + "/caseload") });
  const [view, setView] = useState<"all" | "attention" | "ok">("all");
  const [search, setSearch] = useState("");

  if (caseload.isLoading) return <div className="wrap"><Loading /></div>;
  if (caseload.error || !caseload.data) return <div className="wrap"><ErrorCard error={caseload.error} /></div>;
  const data = caseload.data;

  const flagged = data.coachees.filter((c) => c.flags.length > 0);
  const escalations = data.coachees.filter((c) => c.escalation).length;
  const scores = data.coachees.map((c) => c.gas.value ?? 0);
  const meanGas = scores.length ? scores.reduce((a, b) => a + b, 0) / scores.length : 0;
  const firstName = data.coach.display_name.replace("Coach ", "");

  const rows = data.coachees.filter((c) =>
    (view === "all" || (view === "attention" ? c.flags.length > 0 : c.flags.length === 0)) &&
    (search === "" || (c.display_name + " " + c.coachee_id).toLowerCase().includes(search.toLowerCase())));

  let headline = "Everyone is on track for their next session.";
  if (flagged.length === 1) headline = "1 coachee needs your attention before their next session.";
  if (flagged.length > 1) headline = flagged.length + " coachees need your attention before their next session.";

  return (
    <>
      <section className="hero">
        <div className="wrap">
          {onBack && <button className="back" onClick={onBack}>‹ Back to overview</button>}
          <h1>{isOwner ? "Hello, " + firstName : data.coach.display_name + "'s caseload"}</h1>
          <p>{headline} Speaks {data.coach.languages.join(", ")}.</p>
          <div className="kpis">
            <button className="kpi" onClick={() => setView("attention")}><div className="value">{flagged.length}</div><div className="label">need attention →</div></button>
            {isOwner && <div className="kpi"><div className="value">{escalations}</div><div className="label">escalations (only you see these)</div></div>}
            <div className="kpi">
              <div className="value">{data.capacity.active}<span style={{ fontSize: "1rem", opacity: 0.7 }}> / {data.capacity.max ?? "?"}</span></div>
              <div className="label">active coachees{data.capacity.over_capacity ? " · over your maximum" : ""}</div>
            </div>
            <div className="kpi"><div className="value">{meanGas.toFixed(2)}</div><div className="label">average GAS (0 = expected)</div></div>
          </div>
        </div>
      </section>

      <div className="wrap content">
        {data.capacity.over_capacity && (
          <div className="card" style={{ marginBlockEnd: 18 }}>
            <StatusBadge severity="serious" icon="+">Over capacity</StatusBadge>{" "}
            <span>{data.capacity.active} active coachees against a maximum of {data.capacity.max}. Consider moving a coachee to another coach.</span>
          </div>
        )}
        <div className="filters">
          <span className="seg" role="group" aria-label="Show">
            {([["all", "Everyone"], ["attention", "Needs attention"], ["ok", "On track"]] as const).map(([id, text]) => (
              <button key={id} aria-pressed={view === id} onClick={() => setView(id)}>{text}</button>
            ))}
          </span>
          <input className="search" type="search" placeholder="Search a coachee" aria-label="Search a coachee" value={search} onChange={(e) => setSearch(e.target.value)} />
        </div>

        <section className="card">
          <div className="card-head">
            <div><h2>{view === "attention" ? "Needs attention" : view === "ok" ? "On track" : "Your coachees"}</h2>
              <span className="muted small">Ordered by urgency: escalations first, then the most serious flags, then the longest since a session.</span></div>
            <span className="pill">{rows.length}</span>
          </div>
          {rows.length === 0 && <p className="muted">Nobody here.</p>}
          {rows.map((c) => {
            const words = gasWords(c.gas.value);
            const keptPct = c.commitments.made ? Math.round((100 * c.commitments.kept) / c.commitments.made) : 0;
            return (
              <button key={c.coachee_id} className="person-row" onClick={() => onOpen(c.coachee_id)} aria-label={"Open " + c.display_name}>
                <span className="avatar" style={{ background: c.escalation ? "#fde8e8" : "#e5f5eb", color: c.escalation ? "#a11d1e" : "#0b6b2e" }}>{c.coachee_id.slice(2)}</span>
                <span>
                  <b>{c.display_name}</b>{" "}
                  <span className="muted small">· last session {c.days_since_last === null ? "never" : c.days_since_last + " days ago"} · kept {c.commitments.kept}/{c.commitments.made} commitments ({keptPct}%)</span>
                  <span className="reasons">
                    {c.flags.length === 0 ? <StatusBadge severity="good" icon="✓">On track</StatusBadge> : c.flags.map((f) => <FlagBadge key={f.code} flag={f} withReason />)}
                  </span>
                </span>
                <span style={{ textAlign: "end" }}>
                  <span className="gas-chip" style={{ display: "block" }}>{c.gas.value?.toFixed(2)}</span>
                  <span className={"pill " + words.tone}>{words.text}</span>
                </span>
                <span className="chev">›</span>
              </button>
            );
          })}
        </section>
        <details className="card" style={{ marginBlockStart: 18 }}>
          <summary>How is urgency worked out?</summary>
          <p><code>{data.severity_formula}</code></p>
          <p className="muted small">No recent session = more than 28 days. Stalled = same rating in the last 3 sessions of a goal. Commitments slipping = fewer than half kept. Data as of {data.as_of}.</p>
        </details>
      </div>
    </>
  );
}
