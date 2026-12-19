import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { get, Portfolio } from "./api";
import { CapacityBars, DotStrip, GroupBars } from "./charts";
import { ErrorCard, FlagBadge, formatDate, Loading, StatusBadge } from "./ui";

type Nav = { pathway: (id: string) => void; caseload: (id: string) => void; issues: (action?: string) => void };

function Seg<T extends string>({ label, value, options, onChange }: { label: string; value: T; options: { id: T; text: string }[]; onChange: (v: T) => void }) {
  return (
    <>
      <span className="seg-label">{label}</span>
      <span className="seg" role="group" aria-label={label}>
        {options.map((o) => <button key={o.id} aria-pressed={value === o.id} onClick={() => onChange(o.id)}>{o.text}</button>)}
      </span>
    </>
  );
}

// Partner overview: one filter row drives every tile and chart below it
export function Overview({ nav }: { nav: Nav }) {
  const portfolio = useQuery({ queryKey: ["portfolio"], queryFn: () => get<Portfolio>("/v1/portfolio") });
  const [roleType, setRoleType] = useState("all");
  const [track, setTrack] = useState("all");
  const [coach, setCoach] = useState("all");

  const data = portfolio.data;
  const shown = useMemo(() => {
    if (!data) return [];
    return data.coachees.filter((c) =>
      (roleType === "all" || c.role_type === roleType) && (track === "all" || c.nat_track === track) && (coach === "all" || c.coach_id === coach));
  }, [data, roleType, track, coach]);

  if (portfolio.isLoading) return <div className="wrap"><Loading /></div>;
  if (portfolio.error || !data) return <div className="wrap"><ErrorCard error={portfolio.error} /></div>;

  // Figures for the filtered set, from the API's per-coachee GAS values
  const atTarget = shown.filter((c) => c.gas >= 0).length;
  const sharePct = shown.length ? Math.round((100 * atTarget) / shown.length) : 0;
  const attention = shown.filter((c) => c.flags.length > 0);
  const overCoaches = data.coach_load.filter((c) => c.over_capacity);
  const filtered = roleType !== "all" || track !== "all" || coach !== "all";
  const counts = { block: 0, flag: 0, correct: 0 } as Record<string, number>;
  data.data_quality.forEach((q) => { counts[q.action] += q.n; });

  function groupRows(key: "role_type" | "nat_track") {
    const groups: Record<string, number[]> = {};
    shown.forEach((c) => { (groups[c[key]] ??= []).push(c.gas); });
    return Object.entries(groups).sort().map(([group, values]) => ({
      group: group === "finance" ? "Finance roles" : group === "non-finance" ? "Non-finance roles" : group === "None" ? "No track" : group,
      n: values.length, atTarget: values.filter((v) => v >= 0).length,
      mean: Math.round((100 * values.reduce((a, b) => a + b, 0)) / values.length) / 100,
    }));
  }

  return (
    <>
      {/* ── SF Record Header ── */}
      <div className="sf-record-header" style={{ marginInline: 0 }}>
        <div className="wrap">
          <div className="sf-record-title-row">
            <span className="sf-record-icon" style={{ background: "#1B7A44", color: "#fff", fontSize: 14 }}>WS</span>
            <div>
              <h1>Coaching Outcomes</h1>
              <div className="sf-record-subtitle">
                All coachees · data as of {formatDate(data.as_of, { day: "numeric", month: "long", year: "numeric" })}
              </div>
            </div>
          </div>
          <div className="sf-highlights">
            <div className="sf-hl">
              <div className="sf-hl-label">At / Above Expected</div>
              <div className="sf-hl-value" style={{ color: "var(--sf-success)" }}>{sharePct}%</div>
              <div className="sf-hl-sub">{atTarget} of {shown.length}</div>
            </div>
            <div className="sf-hl">
              <div className="sf-hl-label">Coachees</div>
              <div className="sf-hl-value">{shown.length}</div>
              <div className="sf-hl-sub">{filtered ? "in this filter" : "scored"}</div>
            </div>
            <button className="sf-hl" style={{ cursor: "pointer", textAlign: "left", border: "none", background: "none" }}
              onClick={() => document.getElementById("attention")?.scrollIntoView({ behavior: "smooth" })}>
              <div className="sf-hl-label">Need Attention</div>
              <div className="sf-hl-value" style={attention.length > 0 ? { color: "var(--sf-error)" } : {}}>{attention.length}</div>
              <div className="sf-hl-sub">click to jump ↓</div>
            </button>
            <button className="sf-hl" style={{ cursor: "pointer", textAlign: "left", border: "none", background: "none" }}
              onClick={() => nav.issues()}>
              <div className="sf-hl-label">Data Issues</div>
              <div className="sf-hl-value">{counts.block + counts.flag + counts.correct}</div>
              <div className="sf-hl-sub">click to review →</div>
            </button>
            {overCoaches.length > 0 && (
              <div className="sf-hl">
                <div className="sf-hl-label">Over Capacity</div>
                <div className="sf-hl-value" style={{ color: "var(--sf-error)" }}>{overCoaches.length}</div>
                <div className="sf-hl-sub">coach{overCoaches.length !== 1 ? "es" : ""}</div>
              </div>
            )}
          </div>
        </div>
      </div>

      <div className="wrap" style={{ paddingBlock: 16 }}>
        {/* ── SF Listview controls ── */}
        <div className="sf-listview-controls" style={{ flexWrap: "wrap", gap: 8 }}>
          <Seg label="Role" value={roleType} onChange={setRoleType}
            options={[
              { id: "all", text: "All" },
              ...(data.splits.role_type ?? []).map((s) => ({
                id: s.group,
                text: s.group === "finance" ? "Finance" : s.group === "non-finance" ? "Non-finance" : s.group,
              })),
            ]} />
          <Seg label="Track" value={track} onChange={setTrack}
            options={[
              { id: "all", text: "All" },
              ...(data.splits.nat_track ?? []).map((s) => ({ id: s.group, text: s.group })),
            ]} />
          <Seg label="Coach" value={coach} onChange={setCoach}
            options={[{ id: "all", text: "All" }, ...data.coach_load.map((c) => ({ id: c.coach_id, text: c.display_name.replace("Coach ", "") }))]} />
          {filtered && <button className="btn-sf ghost" onClick={() => { setRoleType("all"); setTrack("all"); setCoach("all"); }}>Clear filters</button>}
        </div>

        <div className="grid">
          <section className="card span-7">
            <div className="card-head">
              <div><h2>Where each coachee is</h2><span className="muted small">Each dot is one coachee. 0 is the outcome they agreed as expected. Click a dot to open their pathway.</span></div>
            </div>
            {shown.length === 0 ? <p className="muted">No coachees match this filter.</p> : (
              <DotStrip onPick={nav.pathway} points={shown.map((c) => ({ id: c.coachee_id, label: c.display_name, value: c.gas, detail: c.coach_id + (c.flags.length ? " · " + c.flags.join(", ") : "") }))} />
            )}
          </section>

          <section className="card span-5" id="attention">
            <div className="card-head"><div><h2>Needs attention</h2><span className="muted small">Escalations are shown only to the coach.</span></div><span className="pill">{attention.length}</span></div>
            {attention.length === 0 && <p className="muted">Nobody in this filter is flagged.</p>}
            {attention.map((c) => (
              <button key={c.coachee_id} className="person-row" onClick={() => nav.pathway(c.coachee_id)}>
                <span className="avatar" style={{ background: "#e5f5eb", color: "#0b6b2e" }}>{c.coachee_id.slice(2)}</span>
                <span><b>{c.display_name}</b> <span className="muted small">· {c.coach_id}</span><span className="reasons">{c.flags.map((f) => <FlagBadge key={f} flag={f} />)}</span></span>
                <span className="gas-chip">{c.gas.toFixed(2)}</span><span className="chev">›</span>
              </button>
            ))}
          </section>

          <section className="card span-6">
            <div className="card-head"><div><h2>Coach load</h2><span className="muted small">Active coachees against each coach's maximum. Click to open a caseload.</span></div>
              {overCoaches.length > 0 && <StatusBadge severity="serious" icon="+">{overCoaches.length} over capacity</StatusBadge>}</div>
            <CapacityBars onPick={nav.caseload} rows={data.coach_load.map((c) => ({ id: c.coach_id, label: c.display_name, active: c.active, max: c.max, over: c.over_capacity }))} />
          </section>

          <section className="card span-6">
            <div className="card-head"><div><h2>Average progress by group</h2><span className="muted small">Mean GAS (0 = expected, +2 = best plausible){filtered ? ", within the filter" : ""}.</span></div></div>
            <h3 className="small muted">Finance vs non-finance</h3>
            <GroupBars rows={groupRows("role_type")} />
            <h3 className="small muted" style={{ marginBlockStart: 14 }}>Nationalisation track</h3>
            <GroupBars rows={groupRows("nat_track")} />
          </section>

          <section className="card span-12">
            <div className="card-head"><div><h2>Data we could not use as-is</h2><span className="muted small">The source files are never edited. Every bad row is listed with what the tool did.</span></div>
              <button className="btn ghost" onClick={() => nav.issues()}>See all issues</button></div>
            <div className="grid">
              <button className="card span-4 role-card" onClick={() => nav.issues("block")}><StatusBadge severity="critical" icon="×">Left out</StatusBadge><div style={{ fontSize: "1.8rem", fontWeight: 800 }}>{counts.block}</div><span className="muted small">rows not used anywhere</span></button>
              <button className="card span-4 role-card" onClick={() => nav.issues("flag")}><StatusBadge severity="warning" icon="!">Used, marked</StatusBadge><div style={{ fontSize: "1.8rem", fontWeight: 800 }}>{counts.flag}</div><span className="muted small">rows kept with a warning</span></button>
              <button className="card span-4 role-card" onClick={() => nav.issues("correct")}><StatusBadge severity="good" icon="✓">Fixed</StatusBadge><div style={{ fontSize: "1.8rem", fontWeight: 800 }}>{counts.correct}</div><span className="muted small">rows corrected, with a note</span></button>
            </div>
          </section>
        </div>

        <details className="card" style={{ marginTop: 18 }}>
          <summary>How are these numbers calculated?</summary>
          <p><code>{data.gas_formula}</code></p>
          <p><code>{data.share_at_target.formula}</code> (all coachees, no filter)</p>
          <p className="muted small">Snapshot {data.snapshot_version}, batch {data.share_at_target.batch_id}. Filtered figures are recounted from the same per-coachee GAS values.</p>
        </details>
      </div>
    </>
  );
}
