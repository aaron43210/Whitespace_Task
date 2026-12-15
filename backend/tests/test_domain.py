# Unit, boundary and property tests for the domain rules (PRD section 8)
import datetime

from hypothesis import given, strategies as st

from app import domain

AS_OF = datetime.date(2026, 12, 10)


def session(day_text, rating, made=3, kept=3):
    return {"date": datetime.date.fromisoformat(day_text), "rating": rating, "made": made, "kept": kept}


def test_latest_rating_takes_latest_date_not_file_order():
    sessions = [session("2026-11-01", 2), session("2026-10-01", -1)]
    assert domain.latest_rating(sessions, -1) == (2, "session")


def test_latest_rating_falls_back_to_baseline():
    assert domain.latest_rating([], -2) == (-2, "baseline")


def test_coachee_gas_is_mean_two_dp():
    assert domain.coachee_gas([2, 1, 2]) == 1.67
    assert domain.coachee_gas([]) is None


def test_share_at_target_counts_zero_as_at_target():
    result = domain.share_at_target({"A": 0.0, "B": -0.5, "C": 1.0, "D": None})
    assert result["at_target"] == 2
    assert result["n"] == 3
    assert result["formula"].endswith("2 / 3 = 66.7%")


def test_f1_boundary_28_days_is_not_flagged_29_is():
    assert domain.flag_no_recent_session(28) is False
    assert domain.flag_no_recent_session(29) is True
    assert domain.flag_no_recent_session(None) is True


def test_f2_needs_three_equal_latest_ratings():
    flat = [session("2026-10-01", 1), session("2026-10-02", 0), session("2026-10-03", 0), session("2026-10-04", 0)]
    moving = [session("2026-10-01", 0), session("2026-10-02", 0), session("2026-10-03", 1)]
    two_only = [session("2026-10-01", 0), session("2026-10-02", 0)]
    assert domain.flag_stalled({"G1": flat}) == (True, ["G1"])
    assert domain.flag_stalled({"G1": moving})[0] is False
    assert domain.flag_stalled({"G1": two_only})[0] is False


def test_f3_boundary_half_kept_is_not_low():
    assert domain.flag_commitments_low(10, 5) is False
    assert domain.flag_commitments_low(10, 4) is True
    assert domain.flag_commitments_low(0, 0) is False


def test_f5_boundary_and_unknown_capacity():
    assert domain.flag_over_capacity(4, 4) is False
    assert domain.flag_over_capacity(5, 4) is True
    assert domain.flag_over_capacity(9, None) is False


def test_is_active_inclusive_dates():
    start = datetime.date(2026, 6, 1)
    assert domain.is_active(start, AS_OF, AS_OF) is True
    assert domain.is_active(AS_OF, None, AS_OF) is True
    assert domain.is_active(start, datetime.date(2026, 12, 9), AS_OF) is False


def test_severity_escalation_always_on_top():
    rows = [
        {"id": "everything_but_f4", "escalation": False, "severity": domain.severity(False, True, True, True), "days_since_last": 90},
        {"id": "escalation_only", "escalation": True, "severity": domain.severity(True, False, False, False), "days_since_last": 1},
    ]
    # Regression (AI log entry 1): weights alone give 6 > 4, so escalation must be the first sort key
    ranked = domain.rank_caseload(rows)
    assert ranked[0]["id"] == "escalation_only"


@given(st.lists(st.integers(min_value=-2, max_value=2), min_size=1, max_size=3))
def test_property_gas_always_in_range(ratings):
    gas = domain.coachee_gas(ratings)
    assert -2 <= gas <= 2


@given(st.dictionaries(st.text(min_size=1, max_size=3), st.floats(min_value=-2, max_value=2), min_size=1))
def test_property_share_between_zero_and_one(gas_by_coachee):
    result = domain.share_at_target(gas_by_coachee)
    assert 0 <= result["value"] <= 1
