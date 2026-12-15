# Tool A — 1:1 Coaching Pathway Tracker: Problem Statement and Design

Status: draft v1, 2026-12-15. Column names below come from the brief. Check them against the real CSVs in `toolA_coaching/` before building.

## 1. Problem statement

White Spaces coaches BFSI middle managers in the UAE and Saudi Arabia with Goal Attainment Scaling (GAS). Each manager has 2–3 goals. Each goal has five written levels (−2 to +2), a baseline and a rating at every session. Today this lives in notes and spreadsheets, so:

- a coach cannot see before a session who needs attention and why;
- a manager cannot see where they stand on each goal and what they committed to;
- a sponsor (line manager or HR) cannot see progress without also seeing private notes;
- the partners cannot see caseload and outcomes across all coachees;
- bad data (planted errors) quietly corrupts the scores.

**Build:** a local web tool that loads the 4 CSV files as they are. It checks every row, quarantines and logs bad rows, and computes one GAS score per coachee with the formula shown on screen. It raises five coach flags and shows each of four roles only the fields that role may see. It works fully with AI switched off. With AI on, it drafts the five GAS levels for a goal, which a coach must approve.

**As-of date:** 2026-12-10. Every date calculation uses this constant, never today's date.

## 2. Users and access (enforced on the server, not only hidden in the UI)

| Field / feature | Coachee (own record only) | Coach (own caseload) | Sponsor (own coachee) | Partner (all, aggregate) |
|---|---|---|---|---|
| Goals, 5 levels, baseline, ratings, trend | yes | yes | yes | yes |
| Commitments made / kept | yes | yes | yes | counts only |
| Private coach note | no | yes | **never** | no |
| Escalation alert "Refer under the wellbeing protocol" | no | **only role** | no | no |
| Caseload flags | no | yes | no | counts only |
| Data issues log | no | yes | no | yes |
| AI draft + approve | no | yes | no | no |

Rule: the API builds each response from a per-role column whitelist. `private_note` and `escalation_flag` are never selected for any role except coach. The AI module never receives them (Section 7.3).

## 3. Scope

**Must have (all):** CSV load without hand edits · pathway view · GAS score with the formula shown and tested · coach caseload with 5 flags · role switch · coach-only escalation alert · data-issues list.

**Should have (pick 2):**
1. AI drafts the five GAS levels from a goal statement. The output is labelled **Draft** until a coach approves it, then shows `approved_by` and `approved_at`. This is the main AI piece.
2. Split by finance vs non-finance role and by nationalisation track (Emiratisation / Saudisation). This is one `GROUP BY`, so nearly free.

**Will not have:** coaching chat, video, booking, payments, login (the role switch stands in), HR integration, Arabic RTL (noted as a next step).

## 4. Definitions (exact; each one gets a unit test)

Let `AS_OF = 2026-12-10`. Use only **valid** session rows (rows that pass Section 5).

| Term | Definition |
|---|---|
| Latest rating of a goal | `gas_rating` of the valid session with the max `session_date` for that goal. A goal with no valid session falls back to `baseline`, flagged "no sessions yet". |
| Coachee GAS score | `mean(latest rating of each of the coachee's goals)`, equal weights, 2 decimals. Shown on screen as `GAS = (r1 + r2 + … + rk) / k`, with the coachee's actual numbers filled in. |
| Share at or above target | `count(coachees with GAS ≥ 0) / count(coachees with a score)`, shown as `x / n = p%`. |
| Trend | the ordered list of (session_date, rating) per goal, drawn as an inline SVG sparkline. |
| F1 No recent session | `AS_OF − last valid session_date > 28 days` (strictly more than 28). |
| F2 Stalled | for any goal, its last 3 valid ratings are equal. Needs ≥ 3 sessions. |
| F3 Commitments low | `sum(kept) / sum(made) < 0.50` across the coachee's valid sessions. Skip if `sum(made) = 0`. |
| F4 Escalation | any valid session has the escalation flag set. Shown only to the coach as "Refer under the wellbeing protocol". |
| F5 Coach over capacity | count of the coach's **active** coachees (`start ≤ AS_OF ≤ end`, or no end date) `> max_active_coachees`. Flags the coach, not the coachee. |

Boundary choices (> 28 not ≥ 28, the baseline fallback) are written in the README so assessors can see the decision.

## 5. Data checks: quarantine, never silent

Pipeline: **CSV → `raw_*` tables (all TEXT, keeping the source row number) → validators → clean tables + `data_issue` rows.**

Every issue records `file, row_no, column, bad_value, rule, action, note`. The action is one of:
- **block** — row excluded from all figures (e.g. rating outside −2..+2, unknown goal_id);
- **flag** — row used, with a warning shown (e.g. a session after the engagement end date);
- **correct** — value fixed with a note (e.g. `"Yes"/"Y"/"1"` → `1`, trimmed whitespace, `dd/mm/yyyy` → ISO).

Rule checklist. Run all of them, then confirm which ones the data actually trips:
- duplicate primary key (coachee, goal, coach) or duplicate session (`goal_id + session_date`);
- orphan foreign keys: session → goal, goal → coachee, coachee → coach (these only show when you join two files);
- rating or baseline not an integer in −2..+2;
- `commitments_kept > commitments_made`, or a negative count;
- date unparseable, after `AS_OF`, or before the engagement start;
- engagement end before start;
- a goal missing any of its 5 level texts, or 2 levels with the same text;
- a coachee with < 2 or > 3 goals;
- a coach's `max_active_coachees` missing or ≤ 0;
- enum values outside the allowed set (role type, nationalisation track, location).

The data-issues screen and `docs/data_issues_log.md` are both generated from the `data_issue` table, so they cannot drift apart.

## 6. Database design (SQLite, STRICT tables, foreign keys on)

Why SQLite: about 22 coachees, about 60 goals, a few hundred sessions. It is built into Python's standard library, needs no server and no install, lives in one file, and supports window functions. Postgres would add a container and gain nothing at this size.

```sql
PRAGMA foreign_keys = ON;

CREATE TABLE coach (
  coach_id            TEXT PRIMARY KEY,
  display_name        TEXT NOT NULL,
  languages           TEXT NOT NULL,              -- comma list as given
  max_active_coachees INTEGER NOT NULL CHECK (max_active_coachees > 0)
) STRICT;

CREATE TABLE coachee (
  coachee_id      TEXT PRIMARY KEY,
  display_name    TEXT NOT NULL,
  bank            TEXT NOT NULL,
  sub_sector      TEXT,
  location        TEXT NOT NULL,
  function        TEXT NOT NULL,
  role_type       TEXT NOT NULL CHECK (role_type IN ('finance','non-finance')),
  nat_track       TEXT CHECK (nat_track IN ('Emiratisation','Saudisation','None')),
  coach_id        TEXT NOT NULL REFERENCES coach(coach_id),
  sponsor_role    TEXT,
  engagement_start TEXT NOT NULL,                  -- ISO yyyy-mm-dd
  engagement_end   TEXT,
  CHECK (engagement_end IS NULL OR engagement_end >= engagement_start)
) STRICT;
CREATE INDEX ix_coachee_coach ON coachee(coach_id);

CREATE TABLE goal (
  goal_id     TEXT PRIMARY KEY,
  coachee_id  TEXT NOT NULL REFERENCES coachee(coachee_id),
  statement   TEXT NOT NULL,
  competency  TEXT NOT NULL,
  level_m2 TEXT NOT NULL, level_m1 TEXT NOT NULL, level_0 TEXT NOT NULL,
  level_p1 TEXT NOT NULL, level_p2 TEXT NOT NULL,
  baseline    INTEGER NOT NULL CHECK (baseline BETWEEN -2 AND 2)
) STRICT;
CREATE INDEX ix_goal_coachee ON goal(coachee_id);

CREATE TABLE session (
  session_id        INTEGER PRIMARY KEY,           -- surrogate
  goal_id           TEXT NOT NULL REFERENCES goal(goal_id),
  session_date      TEXT NOT NULL,
  gas_rating        INTEGER NOT NULL CHECK (gas_rating BETWEEN -2 AND 2),
  commitments_made  INTEGER NOT NULL CHECK (commitments_made >= 0),
  commitments_kept  INTEGER NOT NULL CHECK (commitments_kept BETWEEN 0 AND commitments_made),
  sponsor_checkin   INTEGER NOT NULL CHECK (sponsor_checkin IN (0,1)),
  private_note      TEXT,                          -- coach-only column
  escalation_flag   INTEGER NOT NULL CHECK (escalation_flag IN (0,1)),
  UNIQUE (goal_id, session_date)
) STRICT;
-- covers latest rating, trend, last-3 stall check and last session date
CREATE INDEX ix_session_goal_date ON session(goal_id, session_date);

CREATE TABLE data_issue (
  issue_id   INTEGER PRIMARY KEY,
  file       TEXT NOT NULL,
  row_no     INTEGER NOT NULL,
  column_name TEXT,
  bad_value  TEXT,
  rule       TEXT NOT NULL,
  action     TEXT NOT NULL CHECK (action IN ('block','flag','correct')),
  note       TEXT NOT NULL
) STRICT;

CREATE TABLE ai_draft (
  draft_id     INTEGER PRIMARY KEY,
  goal_id      TEXT REFERENCES goal(goal_id),
  input_statement TEXT NOT NULL,
  levels_json  TEXT NOT NULL,                       -- {"-2":..,"+2":..}
  model        TEXT NOT NULL,
  created_at   TEXT NOT NULL,
  status       TEXT NOT NULL CHECK (status IN ('draft','approved','rejected')),
  approved_by  TEXT,
  approved_at  TEXT,
  CHECK ((status = 'approved') = (approved_by IS NOT NULL AND approved_at IS NOT NULL))
) STRICT;

CREATE TABLE audit_log (
  audit_id  INTEGER PRIMARY KEY,
  at        TEXT NOT NULL,
  actor     TEXT NOT NULL,                       -- role:id from the role switch
  action    TEXT NOT NULL,                       -- approve_draft, reject_draft, denied_access
  target    TEXT NOT NULL
) STRICT;
```

The CHECK constraints are a second wall behind the validators. A bad row that gets past Python still cannot enter a clean table.

Figures are **views**, not stored copies, so there is one source of truth and nothing to go stale:

```sql
CREATE VIEW goal_latest AS
SELECT g.goal_id, g.coachee_id, g.baseline,
       COALESCE(s.gas_rating, g.baseline) AS latest_rating,
       s.session_date AS last_session_date,
       (s.goal_id IS NULL) AS no_sessions
FROM goal g
LEFT JOIN (
  SELECT goal_id, gas_rating, session_date,
         ROW_NUMBER() OVER (PARTITION BY goal_id ORDER BY session_date DESC) AS rn
  FROM session
) s ON s.goal_id = g.goal_id AND s.rn = 1;

CREATE VIEW coachee_gas AS
SELECT coachee_id, ROUND(AVG(latest_rating), 2) AS gas_score, COUNT(*) AS k
FROM goal_latest GROUP BY coachee_id;
```

Flags F1–F5 are one view, `coachee_flags`, using the same window-function pattern.

## 7. System design

### 7.1 Requirements that drive the design

| Requirement (from brief) | Design answer |
|---|---|
| Runs on a laptop, no paid service, ≤ 3 run commands | Single process, embedded DB, no containers |
| Bad rows never used silently | Staging → validation → clean store; quarantine table |
| Each role sees only what it needs | Server-side projection per role; the UI never filters secrets |
| AI optional, model swappable (UAE/KSA hosting) | One AI gateway behind an interface; feature flag |
| AI must not read the private note / escalation | Allow-list prompt builder + test |
| Human approves AI output | Draft state machine: draft → approved / rejected, with who and when |
| Every figure traceable | Figures computed in SQL views over clean rows; formula returned with the numbers |

### 7.2 Layered architecture (each layer only calls the one below)

```
┌──────────────────────────────────────────────────────────────┐
│ Presentation   web/ — static HTML + JS, role switcher,       │
│                SVG sparklines, "Draft" badges                │
├──────────────────────────────────────────────────────────────┤
│ API            api/ — REST, read-only GETs + AI POSTs        │
│                · RoleContext(role, subject_id) per request   │
│                · response schemas per role (projection)      │
├──────────────────────────────────────────────────────────────┤
│ Services       services/ — PathwayService, CaseloadService,  │
│                PortfolioService, DraftService                │
│                (business rules: flags, GAS, access policy)   │
├───────────────────────────────┬──────────────────────────────┤
│ Repository     repo/ — SQL    │ AI Gateway   ai/             │
│ only here; returns plain rows │ LLMProvider interface        │
│                               │ (Groq / Azure UAE / local /  │
│                               │  NullProvider when AI off)   │
├───────────────────────────────┴──────────────────────────────┤
│ Storage        SQLite: raw_* | clean tables | views |        │
│                data_issue | ai_draft | audit_log             │
├──────────────────────────────────────────────────────────────┤
│ Ingestion      ingest/ — CSV reader → Validator chain →      │
│                Writer (clean or quarantine), runs at startup │
└──────────────────────────────────────────────────────────────┘
```

### 7.3 Components

| Component | Responsibility | Key design pattern |
|---|---|---|
| `ingest.reader` | Stream each CSV row with its row number into `raw_*` | Streaming, O(1) memory per row |
| `ingest.rules` | One class per rule (`RatingRange`, `OrphanFK`, `DuplicateKey`, `DateWindow`, …), each returning `ok / correct(value, note) / flag(note) / block(note)` | Chain of Responsibility; adding a rule = one class + one test (the follow-up interview task) |
| `ingest.writer` | Clean rows to clean tables; every non-ok result to `data_issue` | Single transaction, so a failed load leaves no half state |
| `repo` | All SQL, parameterised, read-only connection for the API | Repository |
| `services.access` | `Policy[role] → allowed fields + row scope` (coachee: own id; coach: own caseload; sponsor: sponsored coachee; partner: aggregates) | Policy / allow-list, deny by default |
| `services.metrics` | GAS, share ≥ 0, flags F1–F5 from views; returns `{value, formula, inputs}` | Explainable result object |
| `ai.gateway` | `LLMProvider.complete(prompt) → text`; picked by env `AI_PROVIDER`; `NullProvider` when `AI_ENABLED=false` | Strategy + Null Object |
| `ai.prompts` | Builds prompts from an allow-listed DTO (`statement, competency, role_type, sector_pack`) | Anti-corruption layer; sensitive fields are not in the type |
| `services.drafts` | Draft lifecycle + `audit_log` entry on approve/reject | State machine |

### 7.4 Request flows

**Read (sponsor opens a pathway):**
`GET /api/pathway/{coachee_id}?role=sponsor&as=S07` → API builds RoleContext → `access.check(scope)` (403 if not their coachee) → PathwayService → repo (indexed reads on `goal`, `session` by `(goal_id, session_date)`) → projected to the `SponsorPathway` schema (no `private_note`, no escalation) → JSON.

**AI draft (coach):**
`POST /api/goals/{id}/draft-levels` → feature flag check → prompt built from the allow-list DTO → gateway call (timeout 15 s, 1 retry) → JSON parsed and validated (exactly 5 levels, non-empty, distinct) → stored as `status='draft'` → UI shows a **Draft** badge.
`POST /api/drafts/{id}/approve` → writes `approved_by, approved_at` and an audit row → badge becomes "Approved by X at T".

### 7.5 Storage zones

| Zone | Tables | Mutability |
|---|---|---|
| Raw | `raw_coachees`, `raw_goals`, `raw_sessions`, `raw_coaches` (all TEXT + `row_no`) | rebuilt each start, never edited |
| Clean | `coach`, `coachee`, `goal`, `session` (Section 6) | rebuilt each start |
| Derived | views `goal_latest`, `coachee_gas`, `coachee_flags`, `portfolio_summary` | computed, never stored |
| Operational | `data_issue`, `ai_draft`, `audit_log` | `ai_draft` / `audit_log` persist across restarts |

Raw keeps the lineage: every issue points back to file + row number, so any figure can be traced to source rows.

### 7.6 Failure handling

| Failure | Behaviour |
|---|---|
| CSV missing / wrong header | Startup stops with a clear message naming the file and the expected columns |
| Bad row | Quarantined or corrected with a note; the app still starts |
| LLM down, timeout, bad JSON | Draft not saved; UI shows "AI unavailable, write levels manually"; nothing else is affected |
| Role asks for out-of-scope id | 403, logged |

### 7.7 Trade-offs (stated in the README)

| Chose | Over | Because |
|---|---|---|
| Embedded SQLite | Postgres server | < 1k rows, laptop-only, zero ops; swap the repo layer later |
| SQL views | Precomputed tables | One source of truth, no staleness; materialise only at scale |
| Static HTML + JS | SPA framework with a build | No build step, smaller payload, fits the 3-command rule |
| Role switch + server policy | Real auth | Brief excludes login; policy layer is where auth plugs in later |
| Rebuild on start | Incremental ingest | Data is a fixed as-of snapshot |

### 7.8 Layout

```
app/
  ingest/   reader.py  rules.py  writer.py
  repo/     queries.py
  services/ access.py  metrics.py  pathway.py  caseload.py  drafts.py
  ai/       gateway.py  prompts.py
  api/      routes.py  schemas.py
  main.py   config.py (AS_OF, AI_ENABLED, AI_PROVIDER)
sql/        schema.sql  views.sql
web/        index.html  app.js  style.css
tests/      test_metrics.py  test_rules.py  test_access.py  test_ai_guard.py
data/       toolA_coaching/*.csv  (untouched)
docs/
```

**Run in 3 commands:**
```
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python -m app.main        # loads CSVs, starts http://localhost:8000
```

## 8. Efficiency choices

- **Server time:** load and validate once at startup, O(n) in one pass. Every request is an indexed lookup or a view over fewer than 1,000 rows, so under 1 ms. No ORM, no caching layer; neither is needed.
- **Server space:** one SQLite file, about 100 KB. No database server, no Docker, 3 dependencies (`fastapi`, `uvicorn`, `httpx` for the AI call).
- **User side:** one HTML page, no framework bundle, no chart library (inline SVG). One request per screen, with payloads trimmed to the role's whitelist, so the sponsor's payload physically lacks `private_note`.
- **Scale path (memo only):** at 10k+ coachees, move to Postgres, materialise `coachee_flags` nightly and add pagination. Not built now.

## 9. Tests (pytest; the evidence for "every figure traceable")

1. GAS formula: hand-computed scores for 3 named coachees match `coachee_gas`.
2. Share ≥ 0: hand count matches.
3. Each flag F1–F5: a fixture row on both sides of the boundary (e.g. 28 vs 29 days).
4. Every planted error appears in `data_issue` with its expected action, and blocked rows are absent from all figures.
5. Sponsor and coachee responses contain no `private_note` and no escalation text (scan the JSON keys and values).
6. The prompt built by `llm.py` contains no `private_note` text and no escalation field (this guards the "AI must not read that note" rule).
7. With `AI_ENABLED=false`, every screen loads and the AI endpoints are off.

## 10. Done means

- It runs first time with the 3 commands on the sample data.
- All must-haves work in all 4 roles.
- Every planted error is listed with block, flag or correct.
- The GAS formula is visible on screen with real numbers and passes test 1.
- AI drafts show **Draft**, and after approval show approver and time; the tool works fully with AI off.
- README, partner memo (1 page), AI log (3–5 entries, one real AI mistake plus the test that now catches it), data-issues log and a demo of 2 minutes or less.
