# Domain rules for GAS scoring and coach flags (PRD section 8).
# Pure functions: no database, no web framework, so each rule is tested in milliseconds.

NO_SESSION_DAYS = 28        # F1: more than this many days since the last session
STALL_WINDOW = 3            # F2: last 3 ratings equal
COMMITMENT_THRESHOLD = 0.50 # F3: kept / made below this


def latest_rating(sessions, baseline):
    """Purpose: rating of the most recent valid session for one goal.
    Arguments: sessions - list of dicts with 'date' and 'rating'; baseline - int or None.
    Returns: (rating, source) where source is 'session' or 'baseline'.
    Assumption: sessions are already validated (blocked rows removed)."""
    latest = None
    for session in sessions:
        if latest is None or session["date"] > latest["date"]:
            latest = session
    # No valid session yet: fall back to the baseline, marked "no sessions yet"
    if latest is None:
        return baseline, "baseline"
    return latest["rating"], "session"


def coachee_gas(latest_ratings):
    """Purpose: coachee GAS = mean of the latest rating of each goal, equal weights, 2 dp.
    Arguments: latest_ratings - list of ints in -2..+2 (None entries are skipped).
    Returns: float, or None when there is no rating at all."""
    total = 0
    count = 0
    for rating in latest_ratings:
        if rating is not None:
            total = total + rating
            count = count + 1
    if count == 0:
        return None
    return round(total / count, 2)


def share_at_target(gas_by_coachee):
    """Purpose: share of coachees with GAS >= 0, over coachees that have a score.
    Arguments: gas_by_coachee - dict coachee_id -> GAS (float or None).
    Returns: dict with at_target, n, value (0..1 or None) and the formula text."""
    at_target = 0
    n = 0
    for gas in gas_by_coachee.values():
        if gas is not None:
            n = n + 1
            if gas >= 0:
                at_target = at_target + 1
    value = None
    percent_text = "n/a"
    if n > 0:
        value = at_target / n
        percent_text = format(100 * value, ".1f") + "%"
    formula = "count(GAS >= 0) / count(coachees with a score) = " + str(at_target) + " / " + str(n) + " = " + percent_text
    return {"at_target": at_target, "n": n, "value": value, "formula": formula}


def days_since_last_session(all_sessions, as_of):
    """Purpose: days from the last session (any goal) to AS_OF. None if no sessions."""
    last_date = None
    for session in all_sessions:
        if last_date is None or session["date"] > last_date:
            last_date = session["date"]
    if last_date is None:
        return None
    return (as_of - last_date).days


def flag_no_recent_session(days_since_last):
    """F1: more than 28 days since the last session. No session at all also counts."""
    if days_since_last is None:
        return True
    return days_since_last > NO_SESSION_DAYS


def flag_stalled(sessions_by_goal):
    """Purpose: F2, true when any goal's last 3 valid ratings are all equal.
    Arguments: sessions_by_goal - dict goal_id -> list of session dicts.
    Returns: (flag, list of stalled goal_ids)."""
    stalled_goals = []
    for goal_id, sessions in sessions_by_goal.items():
        ordered = sorted(sessions, key=lambda s: s["date"])
        if len(ordered) >= STALL_WINDOW:
            last_ratings = []
            for session in ordered[-STALL_WINDOW:]:
                last_ratings.append(session["rating"])
            if len(set(last_ratings)) == 1:
                stalled_goals.append(goal_id)
    return len(stalled_goals) > 0, stalled_goals


def flag_commitments_low(total_made, total_kept):
    """F3: kept / made < 0.50 over valid sessions. Not raised when nothing was made."""
    if total_made == 0:
        return False
    return total_kept / total_made < COMMITMENT_THRESHOLD


def is_active(engagement_start, engagement_end, as_of):
    """Active coachee: start <= AS_OF <= end, or no end date."""
    if engagement_start > as_of:
        return False
    if engagement_end is not None and engagement_end < as_of:
        return False
    return True


def flag_over_capacity(active_count, max_active):
    """F5: coach has more active coachees than their maximum. Skipped (False) when max is unknown (R13)."""
    if max_active is None:
        return False
    return active_count > max_active


def severity(f4_escalation, f1_no_recent, f3_commitments, f2_stalled):
    """Severity = 4*F4 + 3*F1 + 2*F3 + 1*F2 (booleans count as 0 or 1)."""
    return 4 * int(f4_escalation) + 3 * int(f1_no_recent) + 2 * int(f3_commitments) + 1 * int(f2_stalled)


def rank_caseload(rows):
    """Purpose: sort caseload rows: escalation first, then severity (desc), then days since last session (desc).
    Arguments: rows - list of dicts with 'escalation', 'severity' and 'days_since_last' (None = never met).
    Returns: new sorted list. Time O(k log k).
    Escalation is its own first key because 3+2+1 = 6 would otherwise outrank 4*F4 alone."""
    def sort_key(row):
        days = row["days_since_last"]
        if days is None:
            days = 10 ** 6
        return (-int(row.get("escalation", False)), -row["severity"], -days)
    return sorted(rows, key=sort_key)
