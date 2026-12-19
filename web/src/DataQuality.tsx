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
  const blockedRoots = Array.from(new Set(
    cascade.map((i) => i.bad_value).filter((v): v is string => !!v && all.some((r) => r.rule_id !== "R16" && r.action === "block" && r.row_key === v)),
  )).sort();
  const rows = all.filter((i) =>
    (action === "all" || i.action === action) && (file === "all" || i.file === file) && (showCascade || i.rule_id !== "R16") &&
    (search === "" || [i.row_key, i.note, i.bad_value, RULE_NAMES[i.rule_id]].join(" ").toLowerCase().includes(search.toLowerCase())));

  const blockN = all.filter((i) => i.action === "block").length;
  const flagN  = all.filter((i) => i.action === "flag").length;
  const correctN = all.filter((i) => i.action === "correct").length;

  return (
    <>
      {/* ── SF Record Header ── */}
      <div className="sf-record-header" style={{ marginInline: 0 }}>
        <div className="wrap">
          <div className="sf-record-title-row">
            <span className="sf-record-icon" style={{ background: "#6B3FA0", color: "#fff", fontSize: 14 }}>DQ</span>
            <div>
              <h1>Data Quality</h1>
              <div className="sf-record-subtitle">Source files never edited · batch {issues.data.batch_id}</div>
            </div>
          </div>
          <div className="sf-highlights">
            {Object.entries(ACTIONS).map(([id, a]) => {
              const n = id === "block" ? blockN : id === "flag" ? flagN : correctN;
              return (
                <button key={id} className="sf-hl" aria-pressed={action === id}
                  style={{ cursor: "pointer", textAlign: "left", border: "none", background: action === id ? "var(--sf-info-lt)" : "none" }}
                  onClick={() => setAction(action === id ? "all" : id)}>
                  <div className="sf-hl-label">{a.label}</div>
                  <div className="sf-hl-value" style={id === "block" && n > 0 ? { color: "var(--sf-error)" } : id === "flag" && n > 0 ? { color: "var(--sf-warning)" } : id === "correct" ? { color: "var(--sf-success)" } : {}}>{n}</div>
                  <div className="sf-hl-sub">{a.meaning}</div>
                </button>
              );
            })}
          </div>
        </div>
      </div>

      <div className="wrap" style={{ paddingBlock: 16 }}>
        {/* ── SF Listview controls ── */}
        <div className="sf-listview-controls" style={{ flexWrap: "wrap", gap: 8 }}>
          <div className="sf-seg" role="group" aria-label="File">
            {["all", ...files].map((f) => <button key={f} aria-pressed={file === f} onClick={() => setFile(f)}>{f === "all" ? "All files" : f}</button>)}
          </div>
          <input className="search" type="search" placeholder="🔍  Search id, value or note" aria-label="Search issues" value={search} onChange={(e) => setSearch(e.target.value)} />
          {cascade.length > 0 && (
            <label className="small" style={{ display: "flex", alignItems: "center", gap: 6, marginInlineStart: "auto", fontSize: 12, color: "var(--sf-text-weak)" }}>
              <input type="checkbox" checked={showCascade} onChange={(e) => setShowCascade(e.target.checked)} />
              Show {cascade.length} cascade row{cascade.length === 1 ? "" : "s"}{blockedRoots.length > 0 ? " (" + blockedRoots.join(", ") + ")" : ""}
            </label>
          )}
        </div>

        {/* ── SF Data Table ── */}
        <div className="sf-table-wrap">
          <div className="sf-table-header">
            <h2>{rows.length} issue{rows.length === 1 ? "" : "s"} <span className="pill" style={{ marginInlineStart: 6 }}>{action !== "all" ? ACTIONS[action]?.label : "all"}</span></h2>
            <span className="sf-table-actions" style={{ fontSize: 12, color: "var(--sf-text-weak)" }}>
              Line numbers count the header as line 1.
            </span>
          </div>
          <table className="sf-table">
            <thead>
              <tr>
                <th>What Happened</th>
                <th>Problem</th>
                <th>Where</th>
                <th>Value</th>
                <th>Detail</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((i) => {
                const a = ACTIONS[i.action];
                return (
                  <tr key={i.issue_id}>
                    <td><StatusBadge severity={a.severity} icon={a.icon}>{a.label}</StatusBadge></td>
                    <td><b>{RULE_NAMES[i.rule_id] ?? i.rule_id}</b> <span className="muted small">{i.rule_id}</span></td>
                    <td style={{ fontSize: 12 }}>{i.row_key} <span className="muted small">· {i.file} line {i.row_no}{i.column_name ? " · " + i.column_name : ""}</span></td>
                    <td>{i.bad_value === null ? "" : i.bad_value === "" ? <span className="muted">(empty)</span> : <code>{i.bad_value}</code>}</td>
                    <td className="small">{i.note}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </div>
    </>
  );
}
