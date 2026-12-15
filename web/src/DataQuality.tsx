import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { DataIssue, get } from "./api";
import { ErrorCard, Loading, StatusBadge } from "./ui";

// Plain names for the data rules (PRD 9.3)
const RULE_NAMES: Record<string, string> = {
  R1: "Duplicate row", R2: "Two sessions on one day", R3: "Points to something that does not exist", R4a: "Rating outside -2..+2",
  R4b: "Starting rating missing", R4c: "Starting rating outside -2..+2", R5: "More commitments kept than made", R6: "Date in the wrong format",
  R7: "Session after the data date", R8: "Session outside the engagement dates", R9: "Engagement ends before it starts",
  R10: "Level text missing or repeated", R11: "Too few or too many goals", R12: "Yes/no written differently",
  R13: "Coach capacity missing", R14: "Escalation with no coach", R15: "Session for the wrong coachee", R16: "Depends on a row that was left out",
};
const ACTIONS: Record<string, { label: string; severity: "critical" | "warning" | "good"; icon: string; meaning: string }> = {
  block: { label: "Left out", severity: "critical", icon: "×", meaning: "not used in any figure" },
  flag: { label: "Used, marked", severity: "warning", icon: "!", meaning: "kept, and marked where it shows" },
  correct: { label: "Fixed", severity: "good", icon: "✓", meaning: "corrected, with a note" },
};

export function DataQuality({ initialAction }: { initialAction?: string }) {
  const issues = useQuery({ queryKey: ["issues"], queryFn: () => get<{ batch_id: number; issues: DataIssue[] }>("/v1/data-issues") });
  const [action, setAction] = useState(initialAction ?? "all");
  const [file, setFile] = useState("all");
  const [search, setSearch] = useState("");
  const [showCascade, setShowCascade] = useState(false);

  if (issues.isLoading) return <div className="wrap"><Loading /></div>;
  if (issues.error || !issues.data) return <div className="wrap"><ErrorCard error={issues.error} /></div>;
  const all = issues.data.issues;
  const files = Array.from(new Set(all.map((i) => i.file))).sort();
  const cascade = all.filter((i) => i.rule_id === "R16");
  const rows = all.filter((i) =>
    (action === "all" || i.action === action) && (file === "all" || i.file === file) && (showCascade || i.rule_id !== "R16") &&
    (search === "" || [i.row_key, i.note, i.bad_value, RULE_NAMES[i.rule_id]].join(" ").toLowerCase().includes(search.toLowerCase())));

  return (
    <>
      <section className="hero">
        <div className="wrap">
          <h1>Data quality</h1>
          <p>The source files are never edited. Each problem row is caught by a rule, logged here, and handled one of three ways.</p>
          <div className="kpis">
            {Object.entries(ACTIONS).map(([id, a]) => (
              <button key={id} className="kpi" aria-pressed={action === id} onClick={() => setAction(action === id ? "all" : id)}
                style={action === id ? { background: "#fff", color: "var(--navy)" } : undefined}>
                <div className="value">{all.filter((i) => i.action === id).length}</div>
                <div className="label">{a.label}: {a.meaning}</div>
              </button>
            ))}
          </div>
        </div>
      </section>
      <div className="wrap content">
        <div className="filters">
          <span className="seg" role="group" aria-label="File">
            {["all", ...files].map((f) => <button key={f} aria-pressed={file === f} onClick={() => setFile(f)}>{f === "all" ? "All files" : f}</button>)}
          </span>
          <input className="search" type="search" placeholder="Search id, value or note" aria-label="Search issues" value={search} onChange={(e) => setSearch(e.target.value)} />
        </div>
        <section className="card">
          <div className="card-head">
            <div><h2>{rows.length} issue{rows.length === 1 ? "" : "s"} shown</h2>
              <span className="muted small">Line numbers count the header as line 1. Batch {issues.data.batch_id}.</span></div>
            {cascade.length > 0 && (
              <label className="small"><input type="checkbox" checked={showCascade} onChange={(e) => setShowCascade(e.target.checked)} /> Also show the {cascade.length} rows left out only because their parent was (CE21's goals and sessions)</label>
            )}
          </div>
          <table>
            <thead><tr><th>What happened</th><th>Problem</th><th>Where</th><th>Value</th><th>Detail</th></tr></thead>
            <tbody>
              {rows.map((i) => {
                const a = ACTIONS[i.action];
                return (
                  <tr key={i.issue_id}>
                    <td><StatusBadge severity={a.severity} icon={a.icon}>{a.label}</StatusBadge></td>
                    <td><b>{RULE_NAMES[i.rule_id] ?? i.rule_id}</b> <span className="muted small">{i.rule_id}</span></td>
                    <td>{i.row_key} <span className="muted small">· {i.file} line {i.row_no}{i.column_name ? " · " + i.column_name : ""}</span></td>
                    <td>{i.bad_value === null ? "" : i.bad_value === "" ? <span className="muted">(empty)</span> : <code>{i.bad_value}</code>}</td>
                    <td className="small">{i.note}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </section>
      </div>
    </>
  );
}
