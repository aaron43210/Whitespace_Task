import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { get, Goal, Level, Me, Pathway, post } from "./api";
import { TrendChart } from "./charts";
import { ErrorCard, FlagBadge, gasWords, Loading, signed, StatusBadge, useToast } from "./ui";

const LEVEL_NAMES: Record<number, string> = { 2: "Best plausible", 1: "Better than expected", 0: "Expected", [-1]: "Less than expected", [-2]: "Worse than today" };

// AI draft drawer (coach only): side by side with the current text, editable, Draft until approved
function DraftDrawer({ goal, coacheeId, onClose }: { goal: Goal; coacheeId: string; onClose: () => void }) {
  const queryClient = useQueryClient();
  const toast = useToast();
  const [edited, setEdited] = useState<Level[] | null>(null);
  const [error, setError] = useState("");
  const refresh = () => queryClient.invalidateQueries({ queryKey: ["pathway", coacheeId] });

  const create = useMutation({
    mutationFn: () => post("/v1/goals/" + goal.goal_id + "/level-drafts"),
    onSuccess: () => { setError(""); refresh(); },
    onError: (e: Error) => setError(e.message),
  });
  const decide = useMutation({
    mutationFn: (action: "approve" | "reject") =>
      post("/v1/level-drafts/" + goal.pending_draft!.draft_id + "/" + action, action === "approve" ? { levels: edited ?? goal.pending_draft!.levels } : undefined),
    onSuccess: (_, action) => {
      refresh();
      toast(action === "approve" ? "Levels approved and saved for " + goal.goal_id : "Draft rejected. The levels are unchanged.");
      onClose();
    },
    onError: (e: Error) => setError(e.message),
  });

  const draft = goal.pending_draft;
  const current: Record<number, string> = {};
  goal.levels.forEach((l) => { current[l.level] = l.description; });
  const levels = edited ?? draft?.levels ?? [];
  return (
    <>
      <div className="scrim" onClick={onClose} />
      <aside className="drawer" role="dialog" aria-modal="true" aria-label={"AI draft for " + goal.goal_id}>
        <div className="card-head">
          <div><h2>Draft levels with AI</h2><span className="muted small">{goal.goal_id} · {goal.competency}</span></div>
          <button className="btn ghost" onClick={onClose} aria-label="Close">✕</button>
        </div>
        <p className="small">The AI sees only the goal statement, competency, role type and sector. It never sees session notes or escalations. Nothing changes until you approve.</p>
        {!draft && (
          <button className="btn" onClick={() => create.mutate()} disabled={create.isPending}>{create.isPending ? "Drafting…" : "Create a draft"}</button>
        )}
        {draft && (
          <>
            <p><span className="pill draft-label">Draft</span> <span className="muted small">Edit any level, then approve or reject.</span></p>
            {[...levels].sort((a, b) => b.level - a.level).map((level) => (
              <div key={level.level} className="draft-level">
                <span className="lvl" style={{ fontWeight: 800 }}>{signed(level.level)}</span>
                <div>
                  <label className="small" style={{ fontWeight: 700 }} htmlFor={"lvl" + level.level}>{LEVEL_NAMES[level.level]}</label>
                  <textarea id={"lvl" + level.level} value={level.description} onChange={(e) => {
                    const copy = levels.map((l) => (l.level === level.level ? { ...l, description: e.target.value } : { ...l }));
                    setEdited(copy);
                  }} />
                  <div className="was">Now: {current[level.level] ?? "–"}</div>
                </div>
              </div>
            ))}
            <div style={{ display: "flex", gap: 10, marginBlockStart: 16 }}>
              <button className="btn green" onClick={() => decide.mutate("approve")} disabled={decide.isPending}>Approve and save</button>
              <button className="btn ghost" onClick={() => decide.mutate("reject")} disabled={decide.isPending}>Reject</button>
            </div>
          </>
        )}
        {error && <p role="alert" style={{ color: "#a11d1e" }}>{error}</p>}
      </aside>
    </>
  );
}

function GoalCard({ goal, me, coacheeId, onDraft }: { goal: Goal; me: Me; coacheeId: string; onDraft: () => void }) {
  const [openLevel, setOpenLevel] = useState<number | null>(goal.latest.rating);
  const made = goal.trend.reduce((t, p) => t + p.commitments_made, 0);
  const kept = goal.trend.reduce((t, p) => t + p.commitments_kept, 0);
  const keptPct = made ? Math.round((100 * kept) / made) : 0;
  const byLevel: Record<number, string> = {};
  goal.levels.forEach((l) => { byLevel[l.level] = l.description; });
  const moved = goal.latest.rating !== null && goal.baseline !== null ? goal.latest.rating - goal.baseline : null;

  return (
    <section className="card span-12">
      <div className="card-head">
        <div>
          <span className="pill blue">{goal.competency}</span>{" "}
          <span className="muted small">{goal.goal_id}</span>
          <h2 style={{ marginBlockStart: 8 }}>{goal.statement}</h2>
        </div>
        <div style={{ textAlign: "end" }}>
          <div style={{ fontSize: "1.6rem", fontWeight: 800 }}>{signed(goal.latest.rating)}</div>
          <div className="small muted">{goal.latest.label ?? (moved === null ? "baseline missing" : moved > 0 ? "up " + moved + " since the start" : moved === 0 ? "same as the start" : "down " + -moved + " since the start")}</div>
        </div>
      </div>
      <div className="grid">
        <div className="span-6">
          <div className="ladder" role="list" aria-label="GAS levels, best at the top">
            {[2, 1, 0, -1, -2].map((lvl) => {
              const isNow = lvl === goal.latest.rating;
              const isStart = lvl === goal.baseline;
              return (
                <button key={lvl} role="listitem" className={"rung" + (isNow ? " now" : "")} onClick={() => setOpenLevel(openLevel === lvl ? null : lvl)} aria-expanded={openLevel === lvl}>
                  <span className="lvl">{signed(lvl)}</span>
                  <span className="text"><b>{LEVEL_NAMES[lvl]}</b>{openLevel === lvl && <><br />{byLevel[lvl] ?? "–"}</>}</span>
                  <span style={{ display: "flex", gap: 4 }}>
                    {isNow && <span className="marker now">Now</span>}
                    {isStart && <span className="marker start">Start</span>}
                  </span>
                </button>
              );
            })}
          </div>
          {goal.baseline_missing && <p className="small muted">The starting rating is missing in the source data, so no start marker is shown.</p>}
          {goal.ai_assisted && <p className="small muted">Levels drafted with AI assistance, approved by {goal.ai_assisted.approved_by} on {new Date(goal.ai_assisted.approved_at).toLocaleDateString("en-GB")}.</p>}
        </div>
        <div className="span-6">
          <h3 className="small muted" style={{ margin: "0 0 4px" }}>Rating at each session</h3>
          <TrendChart baseline={goal.baseline} points={goal.trend.map((p) => ({ id: p.session_id, date: p.date, rating: p.rating, made: p.commitments_made, kept: p.commitments_kept }))} />
          <div style={{ marginBlockStart: 12 }}>
            <div className="small" style={{ display: "flex", justifyContent: "space-between" }}><b>Commitments kept</b><span>{kept} of {made} ({keptPct}%)</span></div>
            <div className={"meter" + (keptPct < 50 ? " low" : "")} role="meter" aria-valuenow={keptPct} aria-valuemin={0} aria-valuemax={100} aria-label="Commitments kept"><span style={{ inlineSize: keptPct + "%" }} /></div>
          </div>
          {me.role === "coach" && me.ai_enabled && (
            <div style={{ marginBlockStart: 14 }}>
              {goal.ai_drafting_allowed ? (
                <button className="btn ghost" onClick={onDraft}>{goal.pending_draft ? "Review AI draft" : "✨ Draft new levels with AI"}</button>
              ) : <span className="small muted">AI drafting is off for this goal (level text issue, rule R10).</span>}
              {goal.pending_draft && <> <span className="pill draft-label">Draft waiting</span></>}
            </div>
          )}
        </div>
      </div>
      <details>
        <summary>All sessions ({goal.trend.length})</summary>
        <table>
          <thead><tr><th>Date</th><th>Rating</th><th>Commitments</th><th>Sponsor check-in</th><th>Source</th>{me.role === "coach" && <th>Private note (only you)</th>}</tr></thead>
          <tbody>
            {goal.trend.map((p) => (
              <tr key={p.session_id}>
                <td>{p.date}</td><td>{signed(p.rating)}</td><td>{p.commitments_kept} of {p.commitments_made} kept</td>
                <td>{p.sponsor_checkin ? "Yes" : "No"}</td><td className="muted">sessions.csv line {p.source_row_no}</td>
                {me.role === "coach" && <td>{p.private_note}</td>}
              </tr>
            ))}
          </tbody>
        </table>
      </details>
    </section>
  );
}

export function PathwayView({ coacheeId, me, onBack }: { coacheeId: string; me: Me; onBack?: () => void }) {
  const pathway = useQuery({ queryKey: ["pathway", coacheeId], queryFn: () => get<Pathway>("/v1/coachees/" + coacheeId + "/pathway") });
  const [draftGoal, setDraftGoal] = useState<string | null>(null);
  if (pathway.isLoading) return <div className="wrap"><Loading /></div>;
  if (pathway.error || !pathway.data) return <div className="wrap"><ErrorCard error={pathway.error} /></div>;
  const data = pathway.data;
  const c = data.coachee;
  const words = gasWords(data.gas.value);
  const own = me.role === "coachee";
  const allSessions = data.goals.flatMap((g) => g.trend);
  const made = allSessions.reduce((t, p) => t + p.commitments_made, 0);
  const kept = allSessions.reduce((t, p) => t + p.commitments_kept, 0);
  const lastDate = allSessions.map((p) => p.date).sort().pop();
  const goalForDrawer = data.goals.find((g) => g.goal_id === draftGoal);

  return (
    <>
      <section className="hero">
        <div className="wrap">
          {onBack && <button className="back" onClick={onBack}>‹ Back</button>}
          <h1>{own ? "Your coaching pathway" : c.display_name}</h1>
          <p>{c.function} · {c.role_type === "finance" ? "Finance role" : "Non-finance role"} · {c.bank}, {c.location}{c.nat_track !== "None" ? " · " + c.nat_track : ""} · coach {c.coach_id}</p>
          <div className="kpis">
            <div className="kpi"><div className="value">{data.gas.value?.toFixed(2) ?? "–"}</div><div className="label">GAS score · {words.text.toLowerCase()}</div></div>
            <div className="kpi"><div className="value">{data.goals.length}</div><div className="label">goals in the pathway</div></div>
            <div className="kpi"><div className="value">{made ? Math.round((100 * kept) / made) : 0}%</div><div className="label">commitments kept ({kept} of {made})</div></div>
            <div className="kpi"><div className="value" style={{ fontSize: "1.3rem", paddingBlock: 6 }}>{lastDate ? new Date(lastDate).toLocaleDateString("en-GB", { day: "numeric", month: "short" }) : "–"}</div><div className="label">last session · engagement to {data.engagement.end ? new Date(data.engagement.end).toLocaleDateString("en-GB", { month: "short", year: "numeric" }) : "open"}</div></div>
          </div>
        </div>
      </section>

      <div className="wrap content">
        {data.escalation_banner && (
          <div className="banner" role="alert">
            <StatusBadge severity="critical" icon="!">Escalation</StatusBadge>
            <div><strong>{data.escalation_banner}.</strong> <span className="small">Visible only to you as the coach. AI tools never read this note.</span></div>
          </div>
        )}
        {data.flags && data.flags.filter((f) => f.code !== "F4").length > 0 && (
          <div className="card" style={{ marginBlockEnd: 18, display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center" }}>
            <b className="small">Why this coachee is flagged:</b>
            {data.flags.filter((f) => f.code !== "F4").map((f) => <FlagBadge key={f.code} flag={f} withReason />)}
          </div>
        )}
        <div className="grid">
          {data.goals.map((goal) => <GoalCard key={goal.goal_id} goal={goal} me={me} coacheeId={coacheeId} onDraft={() => setDraftGoal(goal.goal_id)} />)}
        </div>
        <details className="card" style={{ marginBlockStart: 18 }}>
          <summary>How is the GAS score calculated?</summary>
          <p><code>{data.gas.formula}</code></p>
          <p className="muted small">Each goal counts equally. The latest rating is the most recent valid session; a goal with no session uses its starting rating. Data as of {data.as_of}, batch {data.gas.batch_id}.</p>
        </details>
      </div>
      {goalForDrawer && <DraftDrawer goal={goalForDrawer} coacheeId={coacheeId} onClose={() => setDraftGoal(null)} />}
    </>
  );
}
