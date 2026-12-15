# One test per data rule (PRD 9.3): each builds a tiny batch with one planted problem
import datetime

from app.ingest import rules

AS_OF = datetime.date(2026, 12, 10)

COACH = {"_row": 2, "coach_id": "C01", "coach_name": "Coach A", "languages": "English", "max_active_coachees": "5"}
COACHEE = {"_row": 2, "coachee_id": "CE01", "display_name": "Coachee 01", "bank": "Bank", "sub_sector": "Retail",
           "location": "Dubai", "function": "HR", "role_type": "Non-finance", "nationalisation_track": "None",
           "coach_id": "C01", "sponsor_role": "Line manager", "engagement_start": "2026-06-01", "engagement_end": "2027-03-01"}
GOAL = {"_row": 2, "goal_id": "G1", "coachee_id": "CE01", "goal_statement": "Improve", "competency": "Delegation",
        "level_minus2": "worse", "level_minus1": "same", "level_0": "expected", "level_plus1": "better",
        "level_plus2": "best", "baseline_rating": "-1"}
SESSION = {"_row": 2, "session_id": "S1", "goal_id": "G1", "coachee_id": "CE01", "session_date": "2026-11-01",
           "gas_rating": "0", "commitments_made": "3", "commitments_kept": "3", "sponsor_checkin": "Y",
           "private_note": "note", "escalation_flag": "N"}


def make_batch():
    """A clean batch: 1 coach, 1 coachee with 2 goals, 1 session per goal."""
    goal_2 = dict(GOAL, _row=3, goal_id="G2")
    session_2 = dict(SESSION, _row=3, session_id="S2", goal_id="G2")
    return {
        "coaches.csv": [dict(COACH)], "coachees.csv": [dict(COACHEE)],
        "goals.csv": [dict(GOAL), goal_2], "sessions.csv": [dict(SESSION), session_2],
    }


def issues_for(batch, rule_id):
    ctx = rules.run_rules(batch, AS_OF)
    found = []
    for issue in ctx.issues:
        if issue["rule_id"] == rule_id:
            found.append(issue)
    return found, ctx


def test_clean_batch_has_no_issues():
    ctx = rules.run_rules(make_batch(), AS_OF)
    assert ctx.issues == []


def test_r1_identical_duplicate_is_dropped_with_note():
    batch = make_batch()
    batch["coachees.csv"].append(dict(COACHEE, _row=3))
    found, ctx = issues_for(batch, "R1")
    assert [(i["row_no"], i["action"]) for i in found] == [(3, "correct")]
    assert len(ctx.live("coachees.csv")) == 1


def test_r1_conflicting_duplicate_blocks_both():
    batch = make_batch()
    batch["coachees.csv"].append(dict(COACHEE, _row=3, bank="Other"))
    found, ctx = issues_for(batch, "R1")
    assert [i["action"] for i in found] == ["block", "block"]


def test_r2_conflicting_sessions_same_day_block_both_and_flag_goal():
    batch = make_batch()
    batch["sessions.csv"].append(dict(SESSION, _row=4, session_id="S9", gas_rating="2"))
    found, ctx = issues_for(batch, "R2")
    actions = sorted(i["action"] for i in found)
    assert actions == ["block", "block", "flag"]


def test_r3_orphan_coach_blocks_coachee_and_r16_cascades():
    batch = make_batch()
    batch["coachees.csv"][0]["coach_id"] = "C05"
    found, ctx = issues_for(batch, "R3")
    assert [(i["file"], i["key"]) for i in found] == [("coachees.csv", "CE01")]
    cascade = [i for i in ctx.issues if i["rule_id"] == "R16"]
    assert len(cascade) == 4   # 2 goals + 2 sessions, each pointing at the blocked parent


def test_r4a_rating_out_of_range_or_empty_is_blocked():
    batch = make_batch()
    batch["sessions.csv"][0]["gas_rating"] = "3"
    batch["sessions.csv"][1]["gas_rating"] = ""
    found, ctx = issues_for(batch, "R4a")
    assert len(found) == 2 and ctx.live("sessions.csv") == []


def test_r4b_missing_baseline_is_flagged_and_goal_kept():
    batch = make_batch()
    batch["goals.csv"][0]["baseline_rating"] = ""
    found, ctx = issues_for(batch, "R4b")
    assert found[0]["action"] == "flag" and len(ctx.live("goals.csv")) == 2


def test_r4c_baseline_out_of_range_is_blocked():
    batch = make_batch()
    batch["goals.csv"][0]["baseline_rating"] = "5"
    found, ctx = issues_for(batch, "R4c")
    assert found[0]["action"] == "block"


def test_r5_kept_more_than_made_is_blocked():
    batch = make_batch()
    batch["sessions.csv"][0]["commitments_kept"] = "5"
    found, ctx = issues_for(batch, "R5")
    assert found[0]["column_name"] == "commitments_kept"


def test_r6_unambiguous_ddmm_is_corrected_ambiguous_is_blocked():
    batch = make_batch()
    batch["sessions.csv"][0]["session_date"] = "22/09/2026"
    batch["sessions.csv"][1]["session_date"] = "05/09/2026"
    found, ctx = issues_for(batch, "R6")
    assert [i["action"] for i in found] == ["correct", "block"]
    assert batch["sessions.csv"][0]["session_date"] == "2026-09-22"


def test_r7_session_after_as_of_is_blocked_but_as_of_itself_is_fine():
    batch = make_batch()
    batch["sessions.csv"][0]["session_date"] = "2026-12-11"
    batch["sessions.csv"][1]["session_date"] = "2026-12-10"
    found, ctx = issues_for(batch, "R7")
    assert [i["key"] for i in found] == ["S1"]


def test_r8_session_before_engagement_is_flagged_and_kept():
    batch = make_batch()
    batch["sessions.csv"][0]["session_date"] = "2026-05-01"
    found, ctx = issues_for(batch, "R8")
    assert found[0]["action"] == "flag" and len(ctx.live("sessions.csv")) == 2


def test_r9_end_before_start_blocks_coachee():
    batch = make_batch()
    batch["coachees.csv"][0]["engagement_end"] = "2026-01-01"
    found, ctx = issues_for(batch, "R9")
    assert found[0]["action"] == "block" and ctx.live("goals.csv") == []


def test_r10_duplicate_level_text_flags_and_excludes_from_ai():
    batch = make_batch()
    batch["goals.csv"][0]["level_plus2"] = "Better"
    found, ctx = issues_for(batch, "R10")
    assert "G1" in ctx.no_ai_goals and found[0]["action"] == "flag"


def test_r11_one_goal_only_is_flagged():
    batch = make_batch()
    batch["goals.csv"].pop()
    batch["sessions.csv"].pop()
    found, ctx = issues_for(batch, "R11")
    assert found[0]["key"] == "CE01"


def test_r12_yes_variant_is_corrected_to_y():
    batch = make_batch()
    batch["sessions.csv"][0]["escalation_flag"] = "yes"
    found, ctx = issues_for(batch, "R12")
    assert found[0]["action"] == "correct" and batch["sessions.csv"][0]["escalation_flag"] == "Y"


def test_r13_missing_capacity_is_flagged():
    batch = make_batch()
    batch["coaches.csv"][0]["max_active_coachees"] = "0"
    found, ctx = issues_for(batch, "R13")
    assert found[0]["action"] == "flag" and batch["coaches.csv"][0]["max_active_coachees"] == ""


def test_r14_escalation_without_coach_is_blocked_as_ops_alert():
    batch = make_batch()
    batch["coachees.csv"][0]["coach_id"] = "C05"
    batch["sessions.csv"][0]["escalation_flag"] = "Y"
    found, ctx = issues_for(batch, "R14")
    assert "OPS ALERT" in found[0]["note"]


def test_r15_session_coachee_must_match_goal_owner():
    batch = make_batch()
    batch["sessions.csv"][0]["coachee_id"] = "CE02"
    found, ctx = issues_for(batch, "R15")
    assert found[0]["key"] == "S1"


def test_r16_sessions_of_a_blocked_goal_are_blocked_with_pointer():
    batch = make_batch()
    batch["goals.csv"][0]["baseline_rating"] = "7"   # R4c blocks G1
    found, ctx = issues_for(batch, "R16")
    assert [(i["key"], i["action"]) for i in found] == [("S1", "block")]
    assert "G1 is blocked" in found[0]["note"]


def test_every_registered_rule_has_a_test_here():
    with open(__file__) as test_file:   # with closes the file automatically
        source = test_file.read()
    for rule in rules.RULES:
        assert "test_" + rule.rule_id.lower() + "_" in source, rule.rule_id
