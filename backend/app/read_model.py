# Read model: load rows through RLS, compute figures with the domain rules, project fields per role.
# Policy layer 1 lives here too: Restricted fields are only added for the coach role.
import collections

from app import config, domain
from app.db import fetch_all, fetch_one


async def snapshot(conn):
    """Current published batch: (batch_id, snapshot_version, as_of)."""
    return await fetch_one(conn, "SELECT batch_id, snapshot_version, as_of FROM ops.ingest_batch"
                                 " WHERE status = 'published' ORDER BY snapshot_version DESC LIMIT 1")


async def cache_stamp(conn):
    """Published snapshot version plus AI draft state so every worker invalidates on draft changes."""
    return await fetch_one(
        conn,
        "SELECT b.batch_id, b.snapshot_version, b.as_of, d.stamp"
        " FROM ops.ingest_batch b"
        " CROSS JOIN ("
        "   SELECT coalesce(max(draft_id), 0) || ':' ||"
        "          count(*) FILTER (WHERE status = 'draft') || ':' ||"
        "          coalesce(max(decided_at)::text, '') AS stamp"
        "   FROM ops.ai_draft"
        " ) d"
        " WHERE b.status = 'published' ORDER BY b.snapshot_version DESC LIMIT 1",
    )


async def load_rows(conn, coachee_filter_sql="", params=()):
    """Purpose: coachees visible to this identity (RLS), with their goals, current levels and sessions.
    Arguments: coachee_filter_sql - extra 'AND ...' on core.coachee c, with params.
    Returns: dict with 'coachees', 'goals', 'levels', 'sessions' lists. One query per table."""
    coachees = await fetch_all(conn, "SELECT * FROM core.coachee c WHERE true " + coachee_filter_sql + " ORDER BY coachee_id", params)
    ids = [c["coachee_id"] for c in coachees]
    goals = await fetch_all(conn, "SELECT * FROM core.goal WHERE coachee_id = ANY(%s) ORDER BY goal_id", (ids,))
    goal_ids = [g["goal_id"] for g in goals]
    levels = await fetch_all(conn, "SELECT goal_id, level, description, source FROM core.goal_level"
                                   " WHERE goal_id = ANY(%s) AND valid_to IS NULL ORDER BY goal_id, level", (goal_ids,))
    sessions = await fetch_all(conn, "SELECT session_id, goal_id, session_date, gas_rating, commitments_made, commitments_kept,"
                                     " sponsor_checkin, source_row_no FROM core.session WHERE goal_id = ANY(%s) ORDER BY session_date",
                               (goal_ids,))
    return {"coachees": coachees, "goals": goals, "levels": levels, "sessions": sessions}


async def load_restricted(conn, identity):
    """Restricted rows: only ever queried for the coach role (layer 1); RLS limits them to the owner (layer 2)."""
    if identity["role"] != "coach":
        return {}
    rows = await fetch_all(conn, "SELECT session_id, escalation, pgp_sym_decrypt(private_note_enc, %s) AS private_note"
                                 " FROM restricted.session_private", (config.PRIVATE_NOTE_KEY,))
    by_session = {}
    for row in rows:
        by_session[row["session_id"]] = row
    return by_session


def to_session(row):
    return {"date": row["session_date"], "rating": row["gas_rating"], "made": row["commitments_made"], "kept": row["commitments_kept"]}


def summarise_coachee(coachee, goals, sessions_by_goal, restricted, as_of, batch_id, include_flags):
    """Purpose: GAS figure, flags with reasons and severity for one coachee.
    Returns: dict. Every figure is {value, formula, inputs, n, batch_id} so it can be traced (FR-8)."""
    latest_values = []
    latest_inputs = []
    goal_sessions = {}
    all_sessions = []
    escalation = False
    for goal in goals:
        rows = sessions_by_goal.get(goal["goal_id"], [])
        sessions = [to_session(r) for r in rows]
        goal_sessions[goal["goal_id"]] = sessions
        all_sessions.extend(sessions)
        rating, source = domain.latest_rating(sessions, goal["baseline"])
        latest_values.append(rating)
        latest_inputs.append({"goal_id": goal["goal_id"], "latest": rating, "source": source})
        for r in rows:
            if r["session_id"] in restricted and restricted[r["session_id"]]["escalation"]:
                escalation = True

    gas = domain.coachee_gas(latest_values)
    shown = [str(v) for v in latest_values if v is not None]
    gas_figure = {
        "value": gas,
        "formula": "mean(latest rating per goal) = (" + " + ".join(shown) + ") / " + str(len(shown)) + " = " + ("n/a" if gas is None else format(gas, ".2f")),
        "inputs": latest_inputs, "n": len(shown), "batch_id": batch_id,
    }
    summary = {"coachee_id": coachee["coachee_id"], "display_name": coachee["display_name"], "gas": gas_figure}
    if not include_flags:
        return summary

    # Flags with the numbers behind them
    days = domain.days_since_last_session(all_sessions, as_of)
    made = sum(s["made"] for s in all_sessions)
    kept = sum(s["kept"] for s in all_sessions)
    f1 = domain.flag_no_recent_session(days)
    f2, stalled_goals = domain.flag_stalled(goal_sessions)
    f3 = domain.flag_commitments_low(made, kept)
    flags = []
    if escalation:
        flags.append({"code": "F4", "reason": config.ESCALATION_MESSAGE})
    if f1:
        reason = "No session yet" if days is None else "No session in " + str(days) + " days (limit " + str(domain.NO_SESSION_DAYS) + ")"
        flags.append({"code": "F1", "reason": reason})
    if f3:
        pct = int(domain.COMMITMENT_THRESHOLD * 100)
        flags.append({"code": "F3", "reason": "Commitments kept " + str(kept) + " / " + str(made) + " = " + format(100 * kept / made, ".0f") + "% (< " + str(pct) + "%)"})
    if f2:
        flags.append({"code": "F2", "reason": "No rating change over last " + str(domain.STALL_WINDOW) + " sessions: " + ", ".join(stalled_goals)})
    summary.update({
        "flags": flags, "escalation": escalation, "days_since_last": days,
        "commitments": {"made": made, "kept": kept},
        "severity": domain.severity(escalation, f1, f3, f2),
    })
    return summary


def group_by(rows, key):
    groups = collections.defaultdict(list)
    for row in rows:
        groups[row[key]].append(row)
    return groups


async def pathway(conn, identity, coachee_id):
    """Pathway for one coachee, projected for the caller's role. None when not visible (RLS)."""
    snap = await snapshot(conn)
    data = await load_rows(conn, "AND c.coachee_id = %s", (coachee_id,))
    if not data["coachees"]:
        return None
    coachee = data["coachees"][0]
    restricted = await load_restricted(conn, identity)
    sessions_by_goal = group_by(data["sessions"], "goal_id")
    levels_by_goal = group_by(data["levels"], "goal_id")
    role = identity["role"]

    # Approved or pending AI drafts for these goals (Draft label + who approved and when)
    drafts = await fetch_all(conn, "SELECT draft_id, goal_id, levels, status, prompt_version, model, created_by, decided_by, decided_at"
                                   " FROM ops.ai_draft WHERE goal_id = ANY(%s) AND status IN ('draft','approved') ORDER BY draft_id",
                             ([g["goal_id"] for g in data["goals"]],))
    approved = {}
    pending = {}
    for d in drafts:
        if d["status"] == "approved":
            approved[d["goal_id"]] = {"approved_by": d["decided_by"], "approved_at": d["decided_at"].isoformat(),
                                      "model": d["model"], "prompt_version": d["prompt_version"]}
        else:
            pending[d["goal_id"]] = {"draft_id": d["draft_id"], "levels": d["levels"], "label": "Draft"}

    no_ai = await fetch_all(conn, "SELECT row_key FROM ops.data_issue WHERE batch_id = %s AND rule_id = 'R10'", (snap["batch_id"],))
    no_ai_goals = {r["row_key"] for r in no_ai}

    goals_out = []
    for goal in data["goals"]:
        rows = sessions_by_goal.get(goal["goal_id"], [])
        rating, source = domain.latest_rating([to_session(r) for r in rows], goal["baseline"])
        trend = []
        for r in rows:
            point = {"session_id": r["session_id"], "date": r["session_date"].isoformat(), "rating": r["gas_rating"],
                     "commitments_made": r["commitments_made"], "commitments_kept": r["commitments_kept"],
                     "sponsor_checkin": r["sponsor_checkin"], "source_row_no": r["source_row_no"]}
            # Restricted: private note only for the owning coach
            if role == "coach" and r["session_id"] in restricted:
                point["private_note"] = restricted[r["session_id"]]["private_note"]
            trend.append(point)
        current_levels = levels_by_goal.get(goal["goal_id"], [])
        has_ai_level = any(l["source"] == "ai_draft_approved" for l in current_levels)
        goal_out = {
            "goal_id": goal["goal_id"], "statement": goal["statement"], "competency": goal["competency"],
            "baseline": goal["baseline"], "baseline_missing": goal["baseline"] is None,
            "levels": [{"level": l["level"], "description": l["description"], "source": l["source"]} for l in current_levels],
            "latest": {"rating": rating, "source": source, "label": "no sessions yet" if source == "baseline" else None},
            "trend": trend, "source_row_no": goal["source_row_no"],
            "ai_assisted": approved.get(goal["goal_id"]) if has_ai_level else None,
        }
        if role == "coach":
            goal_out["pending_draft"] = pending.get(goal["goal_id"])
            goal_out["ai_drafting_allowed"] = goal["goal_id"] not in no_ai_goals
        goals_out.append(goal_out)

    include_flags = role in ("coach", "partner")
    summary = summarise_coachee(coachee, data["goals"], sessions_by_goal, restricted, snap["as_of"], snap["batch_id"], include_flags)
    result = {
        "coachee": {k: coachee[k] for k in ["coachee_id", "display_name", "bank", "sub_sector", "location", "function",
                                            "role_type", "nat_track", "coach_id", "sponsor_role"]},
        "engagement": {"start": coachee["engagement_start"].isoformat(),
                       "end": coachee["engagement_end"].isoformat() if coachee["engagement_end"] else None},
        "gas": summary["gas"], "goals": goals_out, "as_of": snap["as_of"].isoformat(),
        "snapshot_version": snap["snapshot_version"],
    }
    if include_flags:
        result["flags"] = summary["flags"]
        result["severity"] = summary["severity"]
    # Escalation banner: owning coach only (FR-16)
    if role == "coach" and summary["escalation"]:
        result["escalation_banner"] = config.ESCALATION_MESSAGE
    return result


async def caseload(conn, identity, coach_id):
    """Ranked caseload for one coach (coach self or partner)."""
    snap = await snapshot(conn)
    coach = await fetch_one(conn, "SELECT coach_id, display_name, languages, max_active_coachees FROM core.coach WHERE coach_id = %s", (coach_id,))
    if coach is None:
        return None
    data = await load_rows(conn, "AND c.coach_id = %s", (coach_id,))
    restricted = await load_restricted(conn, identity)
    sessions_by_goal = group_by(data["sessions"], "goal_id")
    goals_by_coachee = group_by(data["goals"], "coachee_id")
    rows = []
    active = 0
    for c in data["coachees"]:
        if domain.is_active(c["engagement_start"], c["engagement_end"], snap["as_of"]):
            active = active + 1
        rows.append(summarise_coachee(c, goals_by_coachee.get(c["coachee_id"], []), sessions_by_goal, restricted,
                                      snap["as_of"], snap["batch_id"], True))
    ranked = domain.rank_caseload(rows)
    # Partner never sees escalation (Restricted); the coach does
    if identity["role"] != "coach":
        for row in ranked:
            row.pop("escalation", None)
    over = domain.flag_over_capacity(active, coach["max_active_coachees"])
    return {
        "coach": {"coach_id": coach["coach_id"], "display_name": coach["display_name"], "languages": coach["languages"]},
        "capacity": {"active": active, "max": coach["max_active_coachees"], "over_capacity": over,
                     "reason": ("F5: " + str(active) + " active coachees > max " + str(coach["max_active_coachees"])) if over else None},
        "severity_formula": "severity = 4*F4 + 3*F1 + 2*F3 + 1*F2; escalation always first, then severity, then days since last session",
        "coachees": ranked, "as_of": snap["as_of"].isoformat(), "snapshot_version": snap["snapshot_version"],
    }


async def portfolio(conn, identity):
    """Partner view: share at GAS >= 0 with formula, splits, coach load, data quality."""
    snap = await snapshot(conn)
    data = await load_rows(conn)
    sessions_by_goal = group_by(data["sessions"], "goal_id")
    goals_by_coachee = group_by(data["goals"], "coachee_id")
    gas_by_coachee = {}
    rows = []
    for c in data["coachees"]:
        s = summarise_coachee(c, goals_by_coachee.get(c["coachee_id"], []), sessions_by_goal, {}, snap["as_of"], snap["batch_id"], True)
        gas_by_coachee[c["coachee_id"]] = s["gas"]["value"]
        rows.append({"coachee_id": c["coachee_id"], "display_name": c["display_name"], "coach_id": c["coach_id"],
                     "role_type": c["role_type"], "nat_track": c["nat_track"], "gas": s["gas"]["value"],
                     "flags": [f["code"] for f in s["flags"]]})
    share = domain.share_at_target(gas_by_coachee)

    # Splits by role type and nationalisation track (FR-11): counts must sum to the total
    splits = {}
    for dimension in ["role_type", "nat_track"]:
        groups = collections.defaultdict(dict)
        for r in rows:
            groups[r[dimension]][r["coachee_id"]] = r["gas"]
        splits[dimension] = []
        for name in sorted(groups):
            sub = domain.share_at_target(groups[name])
            scores = [v for v in groups[name].values() if v is not None]
            mean = round(sum(scores) / len(scores), 2) if scores else None
            splits[dimension].append({"group": name, "n": sub["n"], "at_target": sub["at_target"], "value": sub["value"], "mean_gas": mean, "formula": sub["formula"]})

    # Coach load vs capacity
    coaches = await fetch_all(conn, "SELECT coach_id, display_name, max_active_coachees FROM core.coach ORDER BY coach_id")
    load = []
    for coach in coaches:
        active = 0
        for c in data["coachees"]:
            if c["coach_id"] == coach["coach_id"] and domain.is_active(c["engagement_start"], c["engagement_end"], snap["as_of"]):
                active = active + 1
        load.append({"coach_id": coach["coach_id"], "display_name": coach["display_name"], "active": active,
                     "max": coach["max_active_coachees"], "over_capacity": domain.flag_over_capacity(active, coach["max_active_coachees"])})

    quality = await fetch_all(conn, "SELECT rule_id, action, count(*)::int AS n FROM ops.data_issue WHERE batch_id = %s"
                                    " GROUP BY rule_id, action ORDER BY rule_id", (snap["batch_id"],))
    return {
        "share_at_target": {"value": share["value"], "formula": share["formula"], "n": share["n"],
                            "inputs": gas_by_coachee, "batch_id": snap["batch_id"]},
        "gas_formula": "coachee GAS = mean(latest rating of each goal), equal weights, 2 dp",
        "coachees": rows, "splits": splits, "coach_load": load, "data_quality": quality,
        "as_of": snap["as_of"].isoformat(), "snapshot_version": snap["snapshot_version"],
    }


async def data_issues(conn):
    snap = await snapshot(conn)
    rows = await fetch_all(conn, "SELECT issue_id, file, row_no, row_key, column_name, bad_value, rule_id, action, note"
                                 " FROM ops.data_issue WHERE batch_id = %s ORDER BY file, row_no", (snap["batch_id"],))
    return {"batch_id": snap["batch_id"], "issues": rows, "as_of": snap["as_of"].isoformat(),
            "snapshot_version": snap["snapshot_version"]}
