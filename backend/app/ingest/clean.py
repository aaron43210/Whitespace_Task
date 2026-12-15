# Turn the rows that survived the rules into typed records for the core tables
import datetime

from app.ingest.contract import LEVEL_COLUMNS
from app.ingest.rules import COACHES, COACHEES, GOALS, SESSIONS


def to_date_or_none(text):
    if text.strip() == "":
        return None
    return datetime.date.fromisoformat(text.strip())


def build_clean(ctx):
    """Purpose: typed records from the live (non-excluded) rows.
    Arguments: ctx - rules.Context after run_rules.
    Returns: dict with lists 'coaches', 'coachees', 'goals', 'levels', 'sessions'.
    Assumption: every live row passed the rules, so the conversions cannot fail."""
    clean = {"coaches": [], "coachees": [], "goals": [], "levels": [], "sessions": []}

    # Coaches
    for row in ctx.live(COACHES):
        languages = []
        for language in row["languages"].split(";"):
            if language.strip() != "":
                languages.append(language.strip())
        max_active = None
        if row["max_active_coachees"].strip() != "":
            max_active = int(row["max_active_coachees"])
        clean["coaches"].append({
            "coach_id": row["coach_id"], "display_name": row["coach_name"], "languages": languages,
            "max_active_coachees": max_active, "source_row_no": row["_row"],
        })

    # Coachees (sponsor identity is synthetic: one sponsor per coachee)
    coach_of = {}
    for row in ctx.live(COACHEES):
        coach_of[row["coachee_id"]] = row["coach_id"]
        clean["coachees"].append({
            "coachee_id": row["coachee_id"], "display_name": row["display_name"], "bank": row["bank"],
            "sub_sector": row["sub_sector"], "location": row["location"], "function": row["function"],
            "role_type": row["role_type"].lower(), "nat_track": row["nationalisation_track"],
            "coach_id": row["coach_id"], "sponsor_id": "SP-" + row["coachee_id"], "sponsor_role": row["sponsor_role"],
            "engagement_start": to_date_or_none(row["engagement_start"]),
            "engagement_end": to_date_or_none(row["engagement_end"]),
            "source_row_no": row["_row"],
        })

    # Goals and their five levels (unpivoted)
    for row in ctx.live(GOALS):
        baseline = None
        if row["baseline_rating"].strip() != "":
            baseline = int(row["baseline_rating"])
        clean["goals"].append({
            "goal_id": row["goal_id"], "coachee_id": row["coachee_id"], "statement": row["goal_statement"],
            "competency": row["competency"], "baseline": baseline, "source_row_no": row["_row"],
        })
        for level, column in LEVEL_COLUMNS:
            if row[column].strip() != "":
                clean["levels"].append({"goal_id": row["goal_id"], "level": level, "description": row[column].strip()})

    # Sessions: public fields and Restricted fields are kept apart from here on
    for row in ctx.live(SESSIONS):
        clean["sessions"].append({
            "session_id": row["session_id"], "goal_id": row["goal_id"],
            "session_date": datetime.date.fromisoformat(row["session_date"]),
            "gas_rating": int(row["gas_rating"]),
            "commitments_made": int(row["commitments_made"]), "commitments_kept": int(row["commitments_kept"]),
            "sponsor_checkin": row["sponsor_checkin"] == "Y",
            "coach_id": coach_of[row["coachee_id"]],
            "private_note": row["private_note"], "escalation": row["escalation_flag"] == "Y",
            "source_row_no": row["_row"],
        })
    return clean
