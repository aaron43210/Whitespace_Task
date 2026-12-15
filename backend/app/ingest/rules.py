# Rule registry: data-quality rules R1-R16 (PRD 9.3)
# Each rule is one class with an id, an action and a check() method.
# Adding a rule = 1 class here + 1 test in tests/test_rules.py + 1 line in RULES.
import datetime

from app.ingest.contract import LEVEL_COLUMNS

COACHES = "coaches.csv"
COACHEES = "coachees.csv"
GOALS = "goals.csv"
SESSIONS = "sessions.csv"

KEY_COLUMN = {COACHES: "coach_id", COACHEES: "coachee_id", GOALS: "goal_id", SESSIONS: "session_id"}
VALID_SCORES = {"-2", "-1", "0", "1", "2"}
YES_VALUES = {"Y", "YES", "TRUE", "1"}
NO_VALUES = {"N", "NO", "FALSE", "0"}
ROLE_TYPES = {"finance": "Finance", "non-finance": "Non-finance"}
NAT_TRACKS = {"none": "None", "emiratisation": "Emiratisation", "saudisation": "Saudisation"}


class Context:
    """Holds the rows of one batch while the rules run.
    rows: file -> list of row dicts (string values, '_row' = file line number).
    issues: list of issue dicts, one per problem found.
    excluded: set of (file, row_no) that must not be used (blocked, or dropped as a duplicate).
    no_ai_goals: goal_ids that may not be sent for AI drafting (R10)."""

    def __init__(self, rows, as_of):
        self.rows = rows
        self.as_of = as_of
        self.issues = []
        self.excluded = set()
        self.no_ai_goals = set()

    def live(self, file_name):
        """Rows of a file that are still usable."""
        result = []
        for row in self.rows[file_name]:
            if (file_name, row["_row"]) not in self.excluded:
                result.append(row)
        return result

    def add_issue(self, rule, file_name, row, column, note, action=None):
        """Record one issue. Block and duplicate-drop exclude the row from use."""
        if action is None:
            action = rule.action
        bad_value = None
        if column is not None:
            bad_value = row.get(column)
        self.issues.append({
            "file": file_name, "row_no": row["_row"], "key": row.get(KEY_COLUMN[file_name]),
            "column_name": column, "bad_value": bad_value,
            "rule_id": rule.rule_id, "action": action, "note": note,
        })
        if action == "block":
            self.excluded.add((file_name, row["_row"]))

    def drop(self, file_name, row):
        """Exclude a row that was corrected away (an exact duplicate)."""
        self.excluded.add((file_name, row["_row"]))


def parse_date(text):
    """ISO date or None."""
    try:
        return datetime.date.fromisoformat(text.strip())
    except ValueError:
        return None


class Rule:
    rule_id = ""
    action = ""

    def check(self, ctx):
        raise NotImplementedError


# R12 enum variants, case, whitespace -> correct with note; unknown value -> block
class R12EnumVariants(Rule):
    rule_id = "R12"
    action = "correct"

    def check(self, ctx):
        # Yes/no columns in sessions
        for row in ctx.live(SESSIONS):
            for column in ["sponsor_checkin", "escalation_flag"]:
                value = row[column]
                upper = value.strip().upper()
                if value in ("Y", "N"):
                    continue
                if upper in YES_VALUES:
                    ctx.add_issue(self, SESSIONS, row, column, "'" + value + "' read as Y")
                    row[column] = "Y"
                elif upper in NO_VALUES:
                    ctx.add_issue(self, SESSIONS, row, column, "'" + value + "' read as N")
                    row[column] = "N"
                else:
                    ctx.add_issue(self, SESSIONS, row, column, "not a yes/no value", action="block")
        # Coachee enums
        for row in ctx.live(COACHEES):
            for column, allowed in [("role_type", ROLE_TYPES), ("nationalisation_track", NAT_TRACKS)]:
                value = row[column]
                canonical = allowed.get(value.strip().lower())
                if canonical is None:
                    ctx.add_issue(self, COACHEES, row, column, "unknown value", action="block")
                elif canonical != value:
                    ctx.add_issue(self, COACHEES, row, column, "'" + value + "' read as '" + canonical + "'")
                    row[column] = canonical


# R6 date not ISO -> DD/MM/YYYY with day > 12 corrected; anything else blocked
class R6DateFormat(Rule):
    rule_id = "R6"
    action = "correct"

    def fix_or_block(self, ctx, file_name, row, column, optional):
        value = row[column].strip()
        if value == "" and optional:
            return
        if parse_date(value) is not None:
            return
        parts = value.split("/")
        if len(parts) == 3 and parts[0].isdigit() and parts[1].isdigit() and parts[2].isdigit():
            day, month, year = int(parts[0]), int(parts[1]), int(parts[2])
            # Only unambiguous when the day cannot be a month
            if day > 12 and 1 <= month <= 12:
                try:
                    fixed = datetime.date(year, month, day).isoformat()
                    ctx.add_issue(self, file_name, row, column, "DD/MM/YYYY corrected to " + fixed)
                    row[column] = fixed
                    return
                except ValueError:
                    pass
        ctx.add_issue(self, file_name, row, column, "unparseable or ambiguous date", action="block")

    def check(self, ctx):
        for row in ctx.live(COACHEES):
            self.fix_or_block(ctx, COACHEES, row, "engagement_start", optional=False)
            self.fix_or_block(ctx, COACHEES, row, "engagement_end", optional=True)
        for row in ctx.live(SESSIONS):
            self.fix_or_block(ctx, SESSIONS, row, "session_date", optional=False)


# R1 duplicate primary key: identical copy dropped (correct); different rows with one key -> block all
class R1DuplicateKey(Rule):
    rule_id = "R1"
    action = "block"

    def check(self, ctx):
        for file_name, key_column in KEY_COLUMN.items():
            groups = {}
            for row in ctx.live(file_name):
                groups.setdefault(row[key_column], []).append(row)
            for key, rows in groups.items():
                if len(rows) < 2:
                    continue
                first = rows[0]
                all_identical = True
                for other in rows[1:]:
                    if not same_values(first, other):
                        all_identical = False
                if all_identical:
                    for other in rows[1:]:
                        ctx.add_issue(self, file_name, other, key_column,
                                      "exact duplicate of line " + str(first["_row"]) + "; copy dropped", action="correct")
                        ctx.drop(file_name, other)
                else:
                    for row in rows:
                        ctx.add_issue(self, file_name, row, key_column, "same key with different values; all copies blocked")


def same_values(row_a, row_b):
    """True when two rows match on every column except the line number."""
    for column in row_a:
        if column != "_row" and row_a[column] != row_b.get(column):
            return False
    return True


# R4a rating empty or not an integer in -2..+2 -> block
class R4aRating(Rule):
    rule_id = "R4a"
    action = "block"

    def check(self, ctx):
        for row in ctx.live(SESSIONS):
            if row["gas_rating"].strip() not in VALID_SCORES:
                ctx.add_issue(self, SESSIONS, row, "gas_rating", "rating must be an integer in -2..+2")


# R4b baseline empty -> flag; goal kept with no baseline
class R4bBaselineMissing(Rule):
    rule_id = "R4b"
    action = "flag"

    def check(self, ctx):
        for row in ctx.live(GOALS):
            if row["baseline_rating"].strip() == "":
                ctx.add_issue(self, GOALS, row, "baseline_rating", "baseline missing; goal kept, latest rating comes from sessions")


# R4c baseline present but not an integer in -2..+2 -> block
class R4cBaselineRange(Rule):
    rule_id = "R4c"
    action = "block"

    def check(self, ctx):
        for row in ctx.live(GOALS):
            value = row["baseline_rating"].strip()
            if value != "" and value not in VALID_SCORES:
                ctx.add_issue(self, GOALS, row, "baseline_rating", "baseline must be an integer in -2..+2")


# R5 commitments: negative, not a number, or kept > made -> block
class R5Commitments(Rule):
    rule_id = "R5"
    action = "block"

    def check(self, ctx):
        for row in ctx.live(SESSIONS):
            made_text = row["commitments_made"].strip()
            kept_text = row["commitments_kept"].strip()
            if not made_text.isdigit() or not kept_text.isdigit():
                ctx.add_issue(self, SESSIONS, row, "commitments_made", "counts must be whole numbers >= 0")
            elif int(kept_text) > int(made_text):
                ctx.add_issue(self, SESSIONS, row, "commitments_kept", "kept " + kept_text + " > made " + made_text)


# R7 session after AS_OF -> block
class R7FutureSession(Rule):
    rule_id = "R7"
    action = "block"

    def check(self, ctx):
        for row in ctx.live(SESSIONS):
            session_date = parse_date(row["session_date"])
            if session_date is not None and session_date > ctx.as_of:
                ctx.add_issue(self, SESSIONS, row, "session_date", "after AS_OF " + ctx.as_of.isoformat())


# R9 engagement end before start -> block coachee (children cascade via R16)
class R9EngagementOrder(Rule):
    rule_id = "R9"
    action = "block"

    def check(self, ctx):
        for row in ctx.live(COACHEES):
            start = parse_date(row["engagement_start"])
            end = parse_date(row["engagement_end"])
            if start is not None and end is not None and end < start:
                ctx.add_issue(self, COACHEES, row, "engagement_end", "end before start")


# R3 orphan reference: parent key not in the parent file at all -> block
class R3Orphan(Rule):
    rule_id = "R3"
    action = "block"
    # (child file, child column, parent file)
    LINKS = [(COACHEES, "coach_id", COACHES), (GOALS, "coachee_id", COACHEES), (SESSIONS, "goal_id", GOALS)]

    def check(self, ctx):
        for child_file, column, parent_file in self.LINKS:
            parent_keys = set()
            for parent in ctx.rows[parent_file]:
                parent_keys.add(parent[KEY_COLUMN[parent_file]])
            for row in ctx.live(child_file):
                if row[column] not in parent_keys:
                    ctx.add_issue(self, child_file, row, column, row[column] + " not found in " + parent_file)


# R16 parent exists but was blocked -> block the child, so one root cause is visible as one cause
class R16BlockedParent(Rule):
    rule_id = "R16"
    action = "block"
    LINKS = [(GOALS, "coachee_id", COACHEES), (SESSIONS, "goal_id", GOALS)]   # order matters: goals first

    def check(self, ctx):
        for child_file, column, parent_file in self.LINKS:
            all_keys = set()
            for parent in ctx.rows[parent_file]:
                all_keys.add(parent[KEY_COLUMN[parent_file]])
            live_keys = set()
            for parent in ctx.live(parent_file):
                live_keys.add(parent[KEY_COLUMN[parent_file]])
            for row in ctx.live(child_file):
                key = row[column]
                if key in all_keys and key not in live_keys:
                    ctx.add_issue(self, child_file, row, column, "parent " + key + " is blocked (see its own issue)")


# R15 session coachee_id differs from the goal's coachee -> block
class R15SessionCoachee(Rule):
    rule_id = "R15"
    action = "block"

    def check(self, ctx):
        goal_owner = {}
        for goal in ctx.live(GOALS):
            goal_owner[goal["goal_id"]] = goal["coachee_id"]
        for row in ctx.live(SESSIONS):
            owner = goal_owner.get(row["goal_id"])
            if owner is not None and owner != row["coachee_id"]:
                ctx.add_issue(self, SESSIONS, row, "coachee_id", "goal belongs to " + owner)


# R2 two sessions for one goal on one date: identical -> drop copy; conflicting -> block both + flag goal
class R2DuplicateSession(Rule):
    rule_id = "R2"
    action = "block"

    def check(self, ctx):
        groups = {}
        for row in ctx.live(SESSIONS):
            groups.setdefault((row["goal_id"], row["session_date"]), []).append(row)
        goals_by_id = {}
        for goal in ctx.live(GOALS):
            goals_by_id[goal["goal_id"]] = goal
        for (goal_id, session_date), rows in groups.items():
            if len(rows) < 2:
                continue
            identical = True
            for other in rows[1:]:
                for column in ["gas_rating", "commitments_made", "commitments_kept", "sponsor_checkin", "escalation_flag"]:
                    if other[column] != rows[0][column]:
                        identical = False
            if identical:
                for other in rows[1:]:
                    ctx.add_issue(self, SESSIONS, other, "session_date", "same goal and date as line " + str(rows[0]["_row"]) + "; copy dropped", action="correct")
                    ctx.drop(SESSIONS, other)
            else:
                for row in rows:
                    ctx.add_issue(self, SESSIONS, row, "session_date", "conflicting sessions for " + goal_id + " on " + session_date)
                if goal_id in goals_by_id:
                    ctx.add_issue(self, GOALS, goals_by_id[goal_id], None, "had conflicting sessions on " + session_date, action="flag")


# R8 session outside the coachee's engagement window -> flag, session still counts
class R8OutsideEngagement(Rule):
    rule_id = "R8"
    action = "flag"

    def check(self, ctx):
        coachees = {}
        for coachee in ctx.live(COACHEES):
            coachees[coachee["coachee_id"]] = coachee
        for row in ctx.live(SESSIONS):
            coachee = coachees.get(row["coachee_id"])
            session_date = parse_date(row["session_date"])
            if coachee is None or session_date is None:
                continue
            start = parse_date(coachee["engagement_start"])
            end = parse_date(coachee["engagement_end"])
            if (start is not None and session_date < start) or (end is not None and session_date > end):
                ctx.add_issue(self, SESSIONS, row, "session_date",
                              "outside engagement " + coachee["engagement_start"] + " to " + (coachee["engagement_end"] or "open"))


# R10 missing or duplicate level text -> flag; goal excluded from AI drafting
class R10LevelText(Rule):
    rule_id = "R10"
    action = "flag"

    def check(self, ctx):
        for row in ctx.live(GOALS):
            seen = set()
            problem = None
            for level, column in LEVEL_COLUMNS:
                text = row[column].strip().lower()
                if text == "":
                    problem = column + " is empty"
                elif text in seen:
                    problem = column + " repeats another level"
                seen.add(text)
            if problem is not None:
                ctx.add_issue(self, GOALS, row, None, problem + "; goal excluded from AI drafting")
                ctx.no_ai_goals.add(row["goal_id"])


# R11 coachee with fewer than 2 or more than 3 usable goals -> flag
class R11GoalCount(Rule):
    rule_id = "R11"
    action = "flag"

    def check(self, ctx):
        counts = {}
        for goal in ctx.live(GOALS):
            counts[goal["coachee_id"]] = counts.get(goal["coachee_id"], 0) + 1
        for row in ctx.live(COACHEES):
            count = counts.get(row["coachee_id"], 0)
            if count < 2 or count > 3:
                ctx.add_issue(self, COACHEES, row, None, "has " + str(count) + " usable goals (expected 2-3)")


# R13 coach capacity missing or <= 0 -> flag; F5 skipped for that coach
class R13Capacity(Rule):
    rule_id = "R13"
    action = "flag"

    def check(self, ctx):
        for row in ctx.live(COACHES):
            value = row["max_active_coachees"].strip()
            if not value.isdigit() or int(value) <= 0:
                ctx.add_issue(self, COACHES, row, "max_active_coachees", "capacity unknown; over-capacity flag skipped")
                row["max_active_coachees"] = ""


# R14 escalation set but the coachee has no assigned coach -> block from Restricted, ops alert
class R14EscalationNoCoach(Rule):
    rule_id = "R14"
    action = "block"

    def check(self, ctx):
        coach_ids = set()
        for coach in ctx.live(COACHES):
            coach_ids.add(coach["coach_id"])
        coach_of = {}
        for coachee in ctx.live(COACHEES):
            coach_of[coachee["coachee_id"]] = coachee["coach_id"]
        for row in ctx.live(SESSIONS):
            if row["escalation_flag"] == "Y" and coach_of.get(row["coachee_id"]) not in coach_ids:
                ctx.add_issue(self, SESSIONS, row, "escalation_flag", "OPS ALERT: escalation with no assigned coach")


# Order matters: normalise values first, then row rules, then cross-file rules on what is left
RULES = [
    R12EnumVariants(), R6DateFormat(), R1DuplicateKey(),
    R4aRating(), R4bBaselineMissing(), R4cBaselineRange(), R5Commitments(), R7FutureSession(), R9EngagementOrder(),
    R13Capacity(), R14EscalationNoCoach(),
    R3Orphan(), R16BlockedParent(), R15SessionCoachee(), R2DuplicateSession(),
    R8OutsideEngagement(), R10LevelText(), R11GoalCount(),
]


def run_rules(rows, as_of):
    """Purpose: run every rule in order over one batch.
    Arguments: rows - file -> list of row dicts; as_of - date.
    Returns: the Context with issues, excluded rows and corrected values.
    Time O(N): each rule is one pass with dict / set lookups."""
    ctx = Context(rows, as_of)
    for rule in RULES:
        rule.check(ctx)
    return ctx
