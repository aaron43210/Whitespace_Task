import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { get, post, Goal, Level, Me, Pathway, TrendPoint } from "./api";

const signed = (n: number | null) => (n === null ? "n/a" : n > 0 ? "+" + n : String(n));

// Sparkline: GAS rating per session on a -2..+2 scale, with the 0 (expected) line
export function Sparkline({ points }: { points: TrendPoint[] }) {
  const width = 160, height = 48, pad = 4;
  if (points.length === 0) return <span className="muted">no sessions yet</span>;
  const x = (i: number) => pad + (points.length === 1 ? 0 : (i * (width - 2 * pad)) / (points.length - 1));
  const y = (rating: number) => pad + ((2 - rating) * (height - 2 * pad)) / 4;
  const path = points.map((p, i) => (i === 0 ? "M" : "L") + x(i) + "," + y(p.rating)).join(" ");
  const label = "Ratings over sessions: " + points.map((p) => signed(p.rating)).join(", ");
  return (
    <svg width={width} height={height} role="img" aria-label={label}>
      <line x1={pad} x2={width - pad} y1={y(0)} y2={y(0)} className="zero" />
      <path d={path} className="line" />
      {points.map((p, i) => <circle key={p.session_id} cx={x(i)} cy={y(p.rating)} r={2.5} />)}
    </svg>
  );
}

// AI draft panel (coach only): request, edit, approve or reject. Output is always labelled Draft.
function DraftPanel({ goal, coacheeId }: { goal: Goal; coacheeId: string }) {
  const queryClient = useQueryClient();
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
    onSuccess: () => { setEdited(null); setError(""); refresh(); },
    onError: (e: Error) => setError(e.message),
  });

  if (!goal.ai_drafting_allowed) return <p className="muted">AI drafting off for this goal: level text issue (rule R10).</p>;
  const draft = goal.pending_draft;
  if (!draft) {
    return (
      <div>
        <button onClick={() => create.mutate()} disabled={create.isPending}>{create.isPending ? "Drafting…" : "Draft new levels with AI"}</button>
        {error && <p role="alert" className="error">{error}</p>}
      </div>
    );
  }
  const levels = edited ?? draft.levels;
  return (
    <div className="draft">
      <p><span className="badge draft-badge">Draft</span> AI-suggested levels. Edit them, then approve or reject. Nothing changes until you approve.</p>
      {levels.map((level, i) => (
        <label key={level.level} className="draft-row">
          <span className="level">{signed(level.level)}</span>
          <input value={level.description} onChange={(e) => {
            const copy = levels.map((l) => ({ ...l }));
            copy[i].description = e.target.value;
            setEdited(copy);
          }} />
        </label>
      ))}
      <button onClick={() => decide.mutate("approve")} disabled={decide.isPending}>Approve</button>{" "}
      <button onClick={() => decide.mutate("reject")} disabled={decide.isPending}>Reject</button>
      {error && <p role="alert" className="error">{error}</p>}
    </div>
  );
}

function GoalCard({ goal, me, coacheeId }: { goal: Goal; me: Me; coacheeId: string }) {
  const made = goal.trend.reduce((total, p) => total + p.commitments_made, 0);
  const kept = goal.trend.reduce((total, p) => total + p.commitments_kept, 0);
  const showNotes = me.role === "coach";
  return (
    <section className="card">
      <h3>{goal.goal_id} · {goal.competency}</h3>
      <p>{goal.statement}</p>
      <div className="goal-summary">
        <div><span className="muted">Baseline</span><strong>{goal.baseline_missing ? "missing (R4b)" : signed(goal.baseline)}</strong></div>
        <div><span className="muted">Latest</span><strong>{signed(goal.latest.rating)}</strong>{goal.latest.label && <em> ({goal.latest.label})</em>}</div>
        <div><span className="muted">Trend</span><Sparkline points={goal.trend} /></div>
        <div><span className="muted">Commitments kept</span><strong>{kept} / {made}</strong></div>
      </div>
      <table>
        <caption className="sr">Five GAS levels for {goal.goal_id}</caption>
        <thead><tr><th scope="col">Level</th><th scope="col">Description</th><th scope="col">Position</th></tr></thead>
        <tbody>
          {goal.levels.map((level) => (
            <tr key={level.level} className={level.level === goal.latest.rating ? "current" : ""}>
              <td>{signed(level.level)}</td>
              <td>{level.description}</td>
              <td>{[level.level === goal.latest.rating ? "▶ latest" : "", level.level === goal.baseline ? "baseline" : ""].filter(Boolean).join(" · ")}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {goal.ai_assisted && (
        <p className="muted">Levels drafted with AI assistance ({goal.ai_assisted.model}), approved by {goal.ai_assisted.approved_by} on {new Date(goal.ai_assisted.approved_at).toLocaleString()}.</p>
      )}
      <details>
        <summary>Sessions ({goal.trend.length})</summary>
        <table>
          <thead><tr><th>Date</th><th>Rating</th><th>Made</th><th>Kept</th><th>Sponsor check-in</th><th>Source row</th>{showNotes && <th>Private note (coach only)</th>}</tr></thead>
          <tbody>
            {goal.trend.map((p) => (
              <tr key={p.session_id}>
                <td>{p.date}</td><td>{signed(p.rating)}</td><td>{p.commitments_made}</td><td>{p.commitments_kept}</td>
                <td>{p.sponsor_checkin ? "Yes" : "No"}</td><td>sessions.csv:{p.source_row_no}</td>{showNotes && <td>{p.private_note}</td>}
              </tr>
            ))}
          </tbody>
        </table>
      </details>
      {me.role === "coach" && me.ai_enabled && <DraftPanel goal={goal} coacheeId={coacheeId} />}
    </section>
  );
}

export function PathwayView({ coacheeId, me }: { coacheeId: string; me: Me }) {
  const pathway = useQuery({ queryKey: ["pathway", coacheeId], queryFn: () => get<Pathway>("/v1/coachees/" + coacheeId + "/pathway") });
  if (pathway.isLoading) return <p>Loading…</p>;
  if (pathway.error) return <p role="alert" className="error">{(pathway.error as Error).message}</p>;
  const data = pathway.data!;
  const c = data.coachee;
  return (
    <div>
      {data.escalation_banner && <div role="alert" className="banner">⚠ Escalation: {data.escalation_banner}</div>}
      <h2>{c.display_name} ({c.coachee_id})</h2>
      <p className="muted">{c.function} · {c.role_type} · {c.bank}, {c.location} · track: {c.nat_track} · coach {c.coach_id} · engagement {data.engagement.start} to {data.engagement.end ?? "open"} · as of {data.as_of}</p>
      <div className="figure">
        <span className="big">GAS {data.gas.value === null ? "n/a" : data.gas.value.toFixed(2)}</span>
        <code>{data.gas.formula}</code>
        <span className="muted">batch {data.gas.batch_id}</span>
      </div>
      {data.flags && data.flags.length > 0 && (
        <ul className="flags" aria-label="Flags">
          {data.flags.map((f) => <li key={f.code}><span className="badge">{f.code}</span> {f.reason}</li>)}
        </ul>
      )}
      {data.goals.map((goal) => <GoalCard key={goal.goal_id} goal={goal} me={me} coacheeId={coacheeId} />)}
    </div>
  );
}
