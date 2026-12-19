import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Caseload, get } from "./api";
import { ErrorCard, FlagBadge, formatDate, gasWords, Loading, StatusBadge } from "./ui";

export function CoachHome({ coachId, isOwner, onOpen, onBack }: {
  coachId: string; isOwner: boolean;
  onOpen: (id: string) => void; onBack?: () => void;
}) {
  const caseload = useQuery({ queryKey: ["caseload", coachId], queryFn: () => get<Caseload>("/v1/coaches/" + coachId + "/caseload") });
  const [view, setView] = useState<"all" | "attention" | "ok">("all");
  const [search, setSearch] = useState("");
  const [sortCol, setSortCol] = useState<"urgency" | "name" | "gas" | "days" | "flags">("urgency");
  const [sortAsc, setSortAsc] = useState(true);

  if (caseload.isLoading) return <div className="wrap" style={{ padding: 24 }}><Loading /></div>;
  if (caseload.error || !caseload.data) return <div className="wrap" style={{ padding: 24 }}><ErrorCard error={caseload.error} /></div>;
  const data = caseload.data;

  const flagged = data.coachees.filter((c) => c.flags.length > 0);
  const escalations = data.coachees.filter((c) => c.escalation).length;
  const scores = data.coachees.map((c) => c.gas.value ?? 0);
  const meanGas = scores.length ? scores.reduce((a, b) => a + b, 0) / scores.length : 0;
  const firstName = data.coach.display_name.replace("Coach ", "");

  const rows = data.coachees
    .filter((c) =>
      (view === "all" || (view === "attention" ? c.flags.length > 0 : c.flags.length === 0)) &&
      (search === "" || (c.display_name + " " + c.coachee_id).toLowerCase().includes(search.toLowerCase())))
    .sort((a, b) => {
      if (sortCol === "urgency") return 0; // preserve API order: escalation -> severity -> days since session
      let v = 0;
      if (sortCol === "gas")   v = (a.gas.value ?? -99) - (b.gas.value ?? -99);
      if (sortCol === "days")  v = (a.days_since_last ?? 999) - (b.days_since_last ?? 999);
      if (sortCol === "flags") v = a.flags.length - b.flags.length;
      if (sortCol === "name")  v = a.display_name.localeCompare(b.display_name);
      return sortAsc ? v : -v;
    });

  function thClick(col: Exclude<typeof sortCol, "urgency">) {
    if (sortCol === col) setSortAsc(!sortAsc);
    else { setSortCol(col); setSortAsc(col === "flags" ? false : true); }
  }
  const sortIcon = (col: typeof sortCol) => sortCol === col ? (sortAsc ? " ▲" : " ▼") : "";

  let headline = "All coachees are on track.";
  if (flagged.length === 1) headline = "1 coachee needs attention.";
  if (flagged.length > 1) headline = flagged.length + " coachees need attention.";

  return (
    <div className="wrap" style={{ paddingBlock: 16 }}>
      {/* ── SF Record Header ── */}
      <div className="sf-record-header" style={{ marginInline: -16, paddingInline: 16, marginBottom: 14 }}>
        {onBack && (
          <div className="sf-breadcrumb">
            <button className="sf-bc-btn" onClick={onBack}>Coaches</button>
            <span className="sf-breadcrumb-sep">›</span>
            <span>{data.coach.display_name}</span>
          </div>
        )}
        <div className="sf-record-title-row">
          <span className="sf-record-icon" style={{ background: "#1B5FA8", color: "#fff", fontSize: 16 }}>
            {coachId.slice(0, 2)}
          </span>
          <div>
            <h1>{isOwner ? "Hello, " + firstName : data.coach.display_name}</h1>
            <div className="sf-record-subtitle">
              Speaks {data.coach.languages.join(", ")} · {data.coach.languages.length} language{data.coach.languages.length !== 1 ? "s" : ""}
              {data.capacity.over_capacity && (
                <span className="sf-badge error" style={{ marginInlineStart: 10 }}>Over capacity</span>
              )}
            </div>
          </div>
          <div className="sf-actions">
            {data.capacity.over_capacity && (
              <span className="sf-badge error">⚠ {data.capacity.active}/{data.capacity.max} coachees</span>
            )}
          </div>
        </div>

        {/* Highlights panel */}
        <div className="sf-highlights">
          <div className="sf-hl">
            <div className="sf-hl-label">Need Attention</div>
            <div className="sf-hl-value" style={flagged.length > 0 ? { color: "var(--sf-error)" } : {}}>{flagged.length}</div>
            <div className="sf-hl-sub">of {data.coachees.length} coachees</div>
          </div>
          {isOwner && (
            <div className="sf-hl">
              <div className="sf-hl-label">Escalations</div>
              <div className="sf-hl-value" style={escalations > 0 ? { color: "var(--sf-error)" } : {}}>{escalations}</div>
              <div className="sf-hl-sub">coach-only</div>
            </div>
          )}
          <div className="sf-hl">
            <div className="sf-hl-label">Caseload</div>
            <div className="sf-hl-value">{data.capacity.active}<span style={{ fontSize: 13, color: "var(--sf-text-weak)" }}>/{data.capacity.max ?? "?"}</span></div>
            <div className="sf-hl-sub">active / max</div>
          </div>
          <div className="sf-hl">
            <div className="sf-hl-label">Avg GAS</div>
            <div className={`sf-hl-value ${meanGas >= 0 ? "gas-positive" : "gas-negative"}`}>{meanGas.toFixed(2)}</div>
            <div className="sf-hl-sub">0 = expected</div>
          </div>
          <div className="sf-hl">
            <div className="sf-hl-label">As Of</div>
            <div className="sf-hl-value" style={{ fontSize: 14 }}>{formatDate(data.as_of)}</div>
            <div className="sf-hl-sub">data snapshot</div>
          </div>
        </div>
      </div>

      {/* ── List view controls ── */}
      <div className="sf-listview-controls">
        <div className="sf-seg" role="group" aria-label="Filter view">
          {([["all", "All"], ["attention", "Needs Attention"], ["ok", "On Track"]] as const).map(([id, text]) => (
            <button key={id} aria-pressed={view === id} onClick={() => setView(id)}>{text}</button>
          ))}
        </div>
        <input
          className="search" type="search"
          placeholder="🔍  Search coachees…"
          aria-label="Search coachees"
          value={search} onChange={(e) => setSearch(e.target.value)}
        />
        <span style={{ marginInlineStart: "auto", fontSize: 12, color: "var(--sf-text-weak)" }}>
          {headline}
        </span>
      </div>

      {/* ── SF Data Table ── */}
      <div className="sf-table-wrap">
        <div className="sf-table-header">
          <h2>Coachees <span className="pill" style={{ marginInlineStart: 6 }}>{rows.length}</span></h2>
          <div className="sf-table-actions">
            <span style={{ fontSize: 12, color: "var(--sf-text-weak)" }}>
              Urgency: escalation → severity → days since session
            </span>
          </div>
        </div>
        {rows.length === 0 ? (
          <div style={{ padding: "24px 16px", color: "var(--sf-text-weak)", fontSize: 13 }}>No coachees match the current filter.</div>
        ) : (
          <table className="sf-table">
            <thead>
              <tr>
                <th></th>
                <th className="sortable" onClick={() => thClick("name")}>Name{sortIcon("name")}</th>
                <th className="sortable" onClick={() => thClick("gas")}>GAS Score{sortIcon("gas")}</th>
                <th className="sortable" onClick={() => thClick("days")}>Last Session{sortIcon("days")}</th>
                <th>Commitments</th>
                <th className="sortable" onClick={() => thClick("flags")}>Flags{sortIcon("flags")}</th>
                <th></th>
              </tr>
            </thead>
            <tbody>
              {rows.map((c) => {
                const words = gasWords(c.gas.value);
                const keptPct = c.commitments.made ? Math.round((100 * c.commitments.kept) / c.commitments.made) : null;
                return (
                  <tr key={c.coachee_id} style={{ cursor: "pointer" }} onClick={() => onOpen(c.coachee_id)}>
                    <td style={{ width: 36, paddingInline: "12px 4px" }}>
                      <span className="avatar" style={{
                        background: c.escalation ? "var(--sf-error-lt)" : "var(--sf-info-lt)",
                        color: c.escalation ? "var(--sf-error)" : "var(--sf-brand)",
                      }}>
                        {c.coachee_id.slice(2)}
                      </span>
                    </td>
                    <td>
                      <button className="sf-row-link" onClick={(e) => { e.stopPropagation(); onOpen(c.coachee_id); }}>
                        {c.display_name}
                      </button>
                      <div style={{ fontSize: 11, color: "var(--sf-text-weak)" }}>{c.coachee_id}</div>
                    </td>
                    <td>
                      <span style={{ fontWeight: 800, fontSize: 15, color: (c.gas.value ?? 0) >= 0 ? "var(--sf-success)" : "var(--sf-error)" }}>
                        {c.gas.value?.toFixed(2) ?? "—"}
                      </span>
                      <div>
                        <span className={"pill " + words.tone} style={{ fontSize: 10 }}>{words.text}</span>
                      </div>
                    </td>
                    <td style={{ fontSize: 12 }}>
                      {c.days_since_last === null ? (
                        <span className="sf-badge neutral">Never</span>
                      ) : c.flags.some((f) => f.code === "F1") ? (
                        <span className="sf-badge error">{c.days_since_last} days ago</span>
                      ) : (
                        <span>{c.days_since_last} days ago</span>
                      )}
                    </td>
                    <td style={{ fontSize: 12 }}>
                      {keptPct === null ? "—" : (
                        <>
                          {c.commitments.kept}/{c.commitments.made}
                          <span style={{ marginInlineStart: 6, color: c.flags.some((f) => f.code === "F3") ? "var(--sf-error)" : "var(--sf-success)" }}>
                            ({keptPct}%)
                          </span>
                        </>
                      )}
                    </td>
                    <td>
                      <div style={{ display: "flex", flexWrap: "wrap", gap: 4 }}>
                        {c.flags.length === 0
                          ? <StatusBadge severity="good" icon="✓">On track</StatusBadge>
                          : c.flags.map((f) => <FlagBadge key={f.code} flag={f} />)}
                      </div>
                    </td>
                    <td className="sf-actions-cell" style={{ width: 40 }}>
                      <span style={{ color: "var(--sf-text-weak)", fontSize: 16 }}>›</span>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        )}
      </div>

      {/* ── Severity formula (collapsed) ── */}
      <details className="card" style={{ marginTop: 14 }}>
        <summary>How is urgency calculated?</summary>
        <p style={{ marginTop: 8 }}><code>{data.severity_formula}</code></p>
        <p className="muted small" style={{ marginTop: 4 }}>
          No recent session = more than 28 days. Stalled = same rating across the last 3 sessions of a goal.
          Commitments slipping = fewer than half kept. Data as of {data.as_of}.
        </p>
      </details>
    </div>
  );
}
