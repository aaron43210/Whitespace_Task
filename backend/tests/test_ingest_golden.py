# Golden test over the real sample files: every planted error and the expected figures (PRD 9.3.2, 9.3.3)
import collections
import datetime
import os

from app import domain
from app.ingest import clean as clean_module
from app.ingest import contract, rules

DATA_DIR = os.environ.get("DATA_DIR", "/data")
AS_OF = datetime.date(2026, 12, 10)


def load():
    rows, file_info = contract.read_files(DATA_DIR)
    ctx = rules.run_rules(rows, AS_OF)
    return ctx, clean_module.build_clean(ctx)


def test_every_planted_error_is_logged_with_its_action():
    ctx, clean = load()
    found = set()
    for issue in ctx.issues:
        if issue["rule_id"] != "R16":
            found.add((issue["file"], issue["row_no"], issue["rule_id"], issue["action"]))
    expected = {
        ("coachees.csv", 23, "R1", "correct"),   # CE07 exact duplicate
        ("coachees.csv", 22, "R3", "block"),     # CE21 -> coach C05
        ("goals.csv", 51, "R3", "block"),        # G050 -> coachee CE99
        ("goals.csv", 6, "R4b", "flag"),         # G005 baseline empty
        ("sessions.csv", 24, "R4a", "block"),    # S0023 rating 3
        ("sessions.csv", 59, "R4a", "block"),    # S0058 rating empty
        ("sessions.csv", 93, "R5", "block"),     # S0092 kept 5 > made 3
        ("sessions.csv", 126, "R7", "block"),    # S0125 after AS_OF
        ("sessions.csv", 213, "R6", "correct"),  # S0212 22/09/2026
        ("sessions.csv", 15, "R12", "correct"),  # S0014 escalation 'yes'
        ("sessions.csv", 162, "R8", "flag"),     # S0161 before engagement start
    }
    assert found == expected


def test_ce21_cascade_blocks_its_3_goals_and_15_sessions():
    ctx, clean = load()
    cascade = collections.Counter(i["file"] for i in ctx.issues if i["rule_id"] == "R16")
    assert cascade == {"goals.csv": 3, "sessions.csv": 15}
    assert len(ctx.issues) == 29


def test_clean_counts():
    ctx, clean = load()
    assert len(clean["coachees"]) == 20
    assert len(clean["goals"]) == 46
    assert len(clean["sessions"]) == 245 - 15 - 4


def figures(clean):
    """Recompute GAS and flags from clean rows with the domain functions."""
    sessions_by_goal = collections.defaultdict(list)
    for s in clean["sessions"]:
        sessions_by_goal[s["goal_id"]].append({"date": s["session_date"], "rating": s["gas_rating"],
                                               "made": s["commitments_made"], "kept": s["commitments_kept"],
                                               "escalation": s["escalation"]})
    result = {}
    for coachee in clean["coachees"]:
        goal_sessions = {}
        latest = []
        for goal in clean["goals"]:
            if goal["coachee_id"] == coachee["coachee_id"]:
                goal_sessions[goal["goal_id"]] = sessions_by_goal[goal["goal_id"]]
                latest.append(domain.latest_rating(sessions_by_goal[goal["goal_id"]], goal["baseline"])[0])
        all_sessions = [s for group in goal_sessions.values() for s in group]
        days = domain.days_since_last_session(all_sessions, AS_OF)
        made = sum(s["made"] for s in all_sessions)
        kept = sum(s["kept"] for s in all_sessions)
        result[coachee["coachee_id"]] = {
            "gas": domain.coachee_gas(latest),
            "f1": domain.flag_no_recent_session(days),
            "f2": domain.flag_stalled(goal_sessions)[0],
            "f3": domain.flag_commitments_low(made, kept),
            "f4": any(s["escalation"] for s in all_sessions),
        }
    return result


def test_hand_checked_coachees_match_prd():
    ctx, clean = load()
    result = figures(clean)
    # Hand-calculated in PRD 9.3.3
    assert result["CE03"]["gas"] == 1.67     # G005 latest 2 (S0023 blocked), G006 1, G007 2
    assert result["CE08"]["gas"] == 0.0 and result["CE08"]["f2"] is True
    assert result["CE14"]["f3"] is True      # 5 kept of 35 made


def test_expected_flags_across_the_sample():
    ctx, clean = load()
    result = figures(clean)
    flagged = {}
    for coachee_id, r in result.items():
        names = [name for name in ["f1", "f2", "f3", "f4"] if r[name]]
        if names:
            flagged[coachee_id] = names
    assert flagged == {"CE02": ["f4"], "CE17": ["f4"], "CE05": ["f1"], "CE12": ["f1"], "CE14": ["f3"], "CE08": ["f2"]}
    share = domain.share_at_target({k: v["gas"] for k, v in result.items()})
    assert (share["at_target"], share["n"]) == (20, 20)


def test_active_coachees_per_coach_counts_each_coachee_once():
    # Regression (AI log entry 2): the duplicate CE07 row must not count twice toward C02
    ctx, clean = load()
    active = collections.Counter()
    for c in clean["coachees"]:
        if domain.is_active(c["engagement_start"], c["engagement_end"], AS_OF):
            active[c["coach_id"]] += 1
    assert active == {"C01": 5, "C02": 5, "C03": 4, "C04": 6}
    capacity = {c["coach_id"]: c["max_active_coachees"] for c in clean["coaches"]}
    over = [coach for coach in capacity if domain.flag_over_capacity(active[coach], capacity[coach])]
    assert over == ["C04"]
