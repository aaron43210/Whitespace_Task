# PRD — Tool A: 1:1 Coaching Pathway Tracker

| | |
|---|---|
| Version | 1.0 — 2026-12-15 |
| Owner | Aaron R |
| Builds on | `docs/problem_statement.md` (definitions, schema). Where they differ, this PRD wins. |
| As-of date | 2026-12-10 (constant `AS_OF`, used for every date calculation) |
| Time box | about 3 hours of build |
| Data | `toolA_coaching/` — coachees.csv (22 rows), goals.csv, sessions.csv, coaches.csv. Column names still to be checked against the files. |

---

## 1. Background and goal

White Spaces coaches BFSI middle managers (finance and non-finance roles, UAE and KSA) with Goal Attainment Scaling (GAS). Each goal has five written levels from −2 to +2, a baseline, and a rating at every session. Today that lives in notes and spreadsheets: coaches miss who needs attention, sponsors cannot see progress without seeing private notes, and bad data goes unnoticed.

**Goal:** one local web tool that turns the 4 CSVs into trustworthy GAS pathways and coach alerts, shown to each role at the right level of detail. It runs fully without AI, and uses AI only for drafts that a person approves.

**Success measures**

| Metric | Target |
|---|---|
| Planted data errors found and logged | 100% |
| Figures matching hand calculation (tests) | 100% |
| Private note or escalation text leaked to a sponsor, coachee or the AI | 0 (tested) |
| First run on a clean laptop | ≤ 3 commands, < 10 s to first page |
| API latency on a laptop | p95 < 20 ms at 500 requests/s (Section 9) |

---

## 2. Users and needs

| ID | Persona | Need (from the brief) | What they get |
|---|---|---|---|
| P1 | Coachee — BFSI middle manager | "Show me where I am on each goal, and what I committed to do." | Own pathway: goals, 5 levels, baseline, latest rating, trend, commitments |
| P2 | Coach — White Spaces expert | "Before each session, show me who needs attention and why." | Caseload sorted by urgency, flags with reasons, escalation alert, AI drafting |
| P3 | Sponsor — line manager or HR | "Show me the agreed goals and the progress, but not the private notes." | Pathway without private notes or escalation |
| P4 | White Spaces partner | "Show me the caseload and outcomes across all coachees." | Portfolio: GAS distribution, share ≥ 0, splits, coach load, data issues |

### User stories

| ID | Story | Acceptance |
|---|---|---|
| US-1 | As a coachee, I see each goal with its 5 level texts and my position marked. | The latest level is highlighted; the baseline is marked; the trend line shows every valid session. |
| US-2 | As a coachee, I see commitments made and kept. | The totals match the sum over my valid sessions. |
| US-3 | As a coach, I open my caseload and see the most urgent coachee first. | Sorted by flag severity, then by days since last session. |
| US-4 | As a coach, I see why a coachee is flagged. | Each flag shows its rule and the numbers behind it, e.g. "34 days since last session (> 28)". |
| US-5 | As a coach, I see "Refer under the wellbeing protocol" when escalation is set. | Only in the coach view; the AI never receives that data. |
| US-6 | As a coach, I get AI-drafted GAS levels for a goal and approve or edit them. | Labelled **Draft** until approved; then shows "Approved by … at …". |
| US-7 | As a sponsor, I see goals and progress for my coachee only. | The response has no `private_note` or escalation field (tested). |
| US-8 | As a partner, I see the overall GAS outcome with the formula. | Formula shown with real numbers: `GAS = (r1+…+rk)/k`, share `x/n = p%`. |
| US-9 | As a partner, I see results split by finance vs non-finance and by nationalisation track. | Splits add up to the total. |
| US-10 | As any role, I can switch role without logging in. | The role switcher reloads the view; the server enforces the scope. |
| US-11 | As a coach or partner, I see every bad row and what the tool did with it. | List of file, row, column, value, rule, action, note. |

---

## 3. Scope

| In (must) | In (should — 2 chosen) | Out (will not) |
|---|---|---|
| CSV load with no hand edits, pathway view, GAS + formula, 5 caseload flags, role switch, coach-only escalation, data-issue list | S1: AI drafts the 5 GAS levels with approval · S2: finance/non-finance and nationalisation splits | AI chat, video, booking, payments, login, HR integration, Arabic RTL (next step), editing source CSVs |

---

## 4. Functional requirements

Priority: **M** = must, **S** = should.

### 4.1 Ingestion and data quality

| ID | Pri | Requirement |
|---|---|---|
| FR-1 | M | On startup, load the 4 CSVs from `data/toolA_coaching/` without changing them. Keep each row's source row number. |
| FR-2 | M | Validate every row against the rule set (Section 7.3). Give each failure one action: **block** (excluded), **flag** (used, with a warning) or **correct** (fixed, with a note). |
| FR-3 | M | Log every non-ok result to `data_issue` (file, row_no, column, value, rule, action, note). No bad row is used silently. |
| FR-4 | M | Run cross-file checks: session → goal, goal → coachee, coachee → coach, and session date inside the engagement window. |
| FR-5 | M | A missing file or header stops startup with a message naming the file and the expected columns. A bad row never stops startup. |

### 4.2 Metrics

| ID | Pri | Requirement |
|---|---|---|
| FR-6 | M | Latest rating per goal = rating at the latest valid session date. With no valid session, use the baseline and mark "no sessions yet". |
| FR-7 | M | Coachee GAS = mean of the latest goal ratings, equal weights, rounded to 2 decimals. |
| FR-8 | M | Portfolio share = coachees with GAS ≥ 0 ÷ coachees with a score. |
| FR-9 | M | Every figure is returned as `{value, formula, inputs}` and the UI shows the formula filled in with the real numbers. |
| FR-10 | M | Flags: F1 more than 28 days since the last session · F2 any goal's last 3 ratings equal · F3 kept/made < 50% (skipped when made = 0) · F4 escalation set · F5 coach's active coachees > their maximum. |
| FR-11 | S | Group GAS and share by `role_type` and by `nat_track`. |

### 4.3 Views and access

| ID | Pri | Requirement |
|---|---|---|
| FR-12 | M | A role switcher with coachee, coach, sponsor and partner, plus a subject picker (which coachee, coach or sponsor). |
| FR-13 | M | Pathway view: goals, 5 levels, baseline, latest, trend sparkline, commitments. |
| FR-14 | M | Caseload view (coach): own coachees with flags and reasons, sorted by severity. |
| FR-15 | M | Portfolio view (partner): totals, distribution, splits, coach load vs maximum, data-issue count. |
| FR-16 | M | The server enforces the field allow-list and the row scope per role. Out-of-scope requests return 403 and are logged. |
| FR-17 | M | Escalation alert text appears only in coach responses. |
| FR-18 | M | Data-issues view for coach and partner. |

### 4.4 AI (optional)

| ID | Pri | Requirement |
|---|---|---|
| FR-19 | M | One switch, `AI_ENABLED`. When false, AI endpoints are off, the UI hides AI buttons, and every other feature works. |
| FR-20 | M | All model calls go through one gateway module. The provider is chosen by config (any OpenAI-compatible endpoint, a UAE/KSA-hosted model, or a local model). |
| FR-21 | S | Draft the 5 GAS levels from the goal statement, competency, role type and sector pack. The output is validated: exactly 5 levels, non-empty, distinct, ordered. |
| FR-22 | M | Every AI output is stored as `draft`, labelled **Draft**, and needs a coach to approve, edit and approve, or reject. Approval records who and when in `audit_log`. |
| FR-23 | M | The AI never receives `private_note` or escalation data. The prompt builder only accepts an allow-listed input type (tested). |

---

## 5. Non-functional requirements

| ID | Area | Requirement | How it is met / checked |
|---|---|---|---|
| NFR-1 | Performance | Cached read API p95 < 20 ms, p99 < 50 ms at 500 requests/s on a laptop | Precomputed read models (Section 8); load test with `hey` |
| NFR-2 | Concurrency | 1,000 concurrent read connections, 0 errors | Async server, lock-free in-memory reads, no DB on the read path |
| NFR-3 | Startup | Load, validate and build read models in < 1 s for the sample data; O(N log N) | Section 10 algorithms; timed in the startup log |
| NFR-4 | Memory | < 50 MB RSS per worker | Read models about 1 MB; no ORM |
| NFR-5 | Client | First page load < 60 KB gzipped, no framework, interactive in < 1 s | Static HTML/JS, inline SVG, no chart library |
| NFR-6 | Network | Unchanged data is never sent twice | Strong `ETag` per response; 304 on `If-None-Match`; pre-gzipped bodies |
| NFR-7 | Privacy | Sponsor and coachee payloads have no private note or escalation field | Separate read models per role (the data is not there to leak) + test |
| NFR-8 | AI safety | AI calls limited and isolated: timeout 15 s, 1 retry, max 4 in flight, circuit breaker | Section 8.5; AI failure never affects reads |
| NFR-9 | Reliability | Bad data never crashes the app; a failed load leaves no partial state | Load in one transaction; atomic swap of the read model |
| NFR-10 | Correctness | Every figure has a test against a hand calculation | pytest suite (Section 12) |
| NFR-11 | Portability | Runs on macOS, Linux and Windows with Python 3.11+, ≤ 3 commands, no paid service, no Docker | README |
| NFR-12 | Maintainability | Adding a data rule or a flag = 1 class + 1 test, no other file changes | Rule registry (Section 7.3); this is also the live follow-up task |
| NFR-13 | Observability | Structured JSON logs; `/health` and `/metrics` (request count, p95, AI calls, issues by action) | Middleware counters |
| NFR-14 | Security | Parameterised SQL only; role and id validated; no secrets in the repo (`.env`, `.gitignore`); CORS same-origin | Code review + test |
| NFR-15 | Ethics (ICF) | AI output marked as Draft, approved by a human, no AI on the coaching/therapy boundary | FR-22, FR-23 |

---

## 6. Architecture

### 6.1 Principle

The data is a **fixed snapshot** as of 2026-12-10. Reads are about 99.9% of traffic; writes are only AI draft approvals. So the design is **CQRS** (separate read and write paths):

- **Write and compute path, once at startup:** CSV → validate → SQLite (source of truth) → build an **immutable read model per role**.
- **Read path, every request:** dictionary lookup → pre-serialised, pre-gzipped bytes → HTTP. No database, no JSON encoding, no locks.
- **Rare write path:** AI draft and approval → SQLite (WAL mode) → patch only the affected read-model entries.

### 6.2 Component diagram

```mermaid
flowchart TB
  subgraph Client["Browser (static, no build)"]
    UI[index.html + app.js<br/>role switcher · SVG sparklines<br/>ETag cache per URL]
  end

  subgraph Server["Python process (uvicorn, N workers)"]
    MW[Middleware<br/>gzip pass-through · ETag/304 · rate limit · metrics]
    API[API routes<br/>RoleContext + scope check]
    RM[(Read models<br/>per role, immutable,<br/>bytes + etag)]
    SVC[Services<br/>metrics · flags · access policy · drafts]
    ING[Ingest<br/>reader → rule chain → writer]
    AIG[AI gateway<br/>provider strategy · semaphore ·<br/>single-flight · cache · breaker]
  end

  DB[(SQLite WAL<br/>raw_* · clean · views ·<br/>data_issue · ai_draft · audit_log)]
  CSV[/toolA_coaching/*.csv/]
  LLM{{LLM provider<br/>optional}}

  UI -- HTTPS GET/POST --> MW --> API
  API -- GET: O(1) lookup --> RM
  API -- POST draft/approve --> SVC
  SVC --> DB
  SVC -- rebuild changed entries --> RM
  SVC --> AIG -.-> LLM
  CSV --> ING --> DB
  DB -- build at startup --> SVC --> RM
```

### 6.3 Layers

| Layer | Folder | Knows about | Never does |
|---|---|---|---|
| Presentation | `web/` | API JSON | Hide secrets (the server already removed them) |
| API | `app/api/` | RoleContext, read models, services | SQL, business rules |
| Services | `app/services/` | Repository, AI gateway | HTTP, HTML |
| Repository | `app/repo/` | SQL | Business rules |
| AI gateway | `app/ai/` | Provider interface, allow-listed input type | Touch the database or private fields |
| Ingest | `app/ingest/` | CSV, rule registry, repository | Serve requests |

### 6.4 Startup sequence

```mermaid
sequenceDiagram
  participant M as main
  participant I as Ingest
  participant D as SQLite
  participant B as ReadModelBuilder
  participant R as ReadModelStore
  M->>I: load(data_dir)
  I->>D: BEGIN, write raw_* (streamed)
  I->>I: rule chain per row (hash-set checks, O(1) each)
  I->>D: write clean rows + data_issue, COMMIT
  M->>B: build(AS_OF)
  B->>D: one ordered scan per table
  B->>B: compute metrics + flags (O(N log N))
  B->>B: project per role → serialise → gzip → sha256 ETag
  B->>R: atomic swap (one reference assignment)
  M->>M: start serving
```

### 6.5 Read request sequence

```mermaid
sequenceDiagram
  participant U as Browser
  participant A as API
  participant R as ReadModelStore
  U->>A: GET /api/sponsor/S07/pathway/C03  (If-None-Match: "e1f…")
  A->>A: validate role, id + scope check (sponsor S07 → C03?) O(1)
  A->>R: get(("sponsor", "C03"))  O(1)
  alt ETag matches
    A-->>U: 304 Not Modified (0 body bytes)
  else
    A-->>U: 200 gzip bytes + ETag + Cache-Control: private, max-age=60
  end
```

### 6.6 AI draft sequence

```mermaid
sequenceDiagram
  participant U as Coach UI
  participant A as API
  participant G as AI gateway
  participant P as LLM provider
  participant D as SQLite
  U->>A: POST /api/coach/K02/goals/G11/draft-levels
  A->>A: AI_ENABLED? scope check, rate limit
  A->>G: draft(GoalPromptInput{statement, competency, role_type, sector_pack})
  G->>G: cache hit by sha256(input)? → return
  G->>G: single-flight: join an in-flight call for the same key
  G->>G: semaphore(4) · breaker open? → fail fast
  G->>P: complete(prompt), timeout 15 s, 1 retry
  P-->>G: text
  G->>G: parse + validate 5 levels
  G-->>A: levels
  A->>D: INSERT ai_draft(status='draft')
  A-->>U: 201 {draft_id, levels, label:"Draft"}
  U->>A: POST /api/coach/K02/drafts/7/approve
  A->>D: UPDATE ai_draft approved_by/at + INSERT audit_log
  A->>A: rebuild read-model entries for goal G11 only
  A-->>U: 200 "Approved by K02 at 2026-12-…"
```

---

## 7. Data design

### 7.1 Storage zones

| Zone | Tables | Lifetime |
|---|---|---|
| Raw | `raw_coaches`, `raw_coachees`, `raw_goals`, `raw_sessions` (all TEXT + `row_no`) | Rebuilt each start; keeps the lineage back to the source |
| Clean | `coach`, `coachee`, `goal`, `session` (typed, STRICT, CHECK, FK) | Rebuilt each start |
| Derived | views `goal_latest`, `coachee_gas`, `coachee_flags` | Used as a cross-check in tests; the runtime uses the builder |
| Operational | `data_issue`, `ai_draft`, `audit_log` | `ai_draft` and `audit_log` persist |

The full DDL is in `problem_statement.md` Section 6, plus:

```sql
PRAGMA journal_mode = WAL;      -- readers never block the single writer
PRAGMA synchronous = NORMAL;    -- safe with WAL, fewer fsyncs
PRAGMA busy_timeout = 3000;
PRAGMA foreign_keys = ON;
```

### 7.2 Indexes (only what a query uses)

| Index | Serves |
|---|---|
| `session(goal_id, session_date)` | ordered scan for latest rating, trend and stall check; uniqueness of a session |
| `goal(coachee_id)` | goals per coachee |
| `coachee(coach_id)` | caseload per coach |
| `ai_draft(goal_id, status)` | pending drafts per goal |

### 7.3 Validation rule registry

Each rule is a small class `check(row, ctx) → Ok | Correct(value, note) | Flag(note) | Block(note)`, registered in one list. `ctx` holds hash sets of known ids, built in pass 1.

| Rule | File(s) | Action |
|---|---|---|
| R1 duplicate primary key | all | block the second row |
| R2 duplicate session (goal, date) | sessions | block the second row, unless identical (then correct and drop) |
| R3 orphan FK | sessions→goals, goals→coachees, coachees→coaches | block |
| R4 rating or baseline not an integer in −2..+2 | goals, sessions | block |
| R5 kept > made, or a negative count | sessions | block |
| R6 date unparseable | all dates | block; a known non-ISO format → correct to ISO with a note |
| R7 session after `AS_OF` | sessions | block |
| R8 session outside the engagement window | sessions × coachees | flag |
| R9 end date before start | coachees | block the coachee and cascade a flag to their goals |
| R10 missing or duplicate level text | goals | flag (shown, excluded from AI drafting) |
| R11 goal count not 2–3 | goals × coachees | flag |
| R12 enum variants (`Y`/`yes`/`1`, case, whitespace) | all | correct with a note |
| R13 coach maximum ≤ 0 or missing | coaches | block the F5 check for that coach, flag |

Rules R3, R8, R9 and R11 only show up when two files are joined.

---

## 8. Load, concurrency and efficiency design

### 8.1 Read path: immutable per-role read models

```python
# built once; values are bytes, never mutated
store = {
  ("coachee", "C03"): Entry(body_gz=b"...", etag='"a1b2"'),
  ("sponsor", "C03"): Entry(...),        # built WITHOUT private_note / escalation
  ("coach",   "K02"): Entry(...),        # caseload, sorted by severity
  ("partner", "*"):   Entry(...),
  ...
}
```

- **O(1) per request**: one dict lookup, no SQL, no JSON encoding, no compression at request time.
- **Lock-free**: values never change. An update builds a new dict and swaps one reference, which is atomic in Python. Readers see either the old snapshot or the new one, never a mix.
- **Privacy by construction**: a sponsor entry is built from a projection that lacks the private fields, so no code path can leak them.
- **Size**: 22 coachees × 2 roles + about 5 coaches + 1 partner ≈ 50 entries, a few KB each, under 1 MB in total.

### 8.2 Network efficiency

| Technique | Effect |
|---|---|
| Pre-gzipped bodies, `Content-Encoding: gzip` | about 70–80% fewer bytes, zero CPU per request |
| Strong `ETag` = sha256 of the body; 304 on match | repeat views cost a header only |
| `Cache-Control: private, max-age=60` on API, `immutable` + hashed names on static files | browser skips the request entirely |
| HTTP keep-alive | no TCP/TLS setup per request |
| One request per screen | no request waterfalls |

### 8.3 Concurrency model

- **Uvicorn with N workers** (N = CPU cores). Each worker builds its own read model at startup (< 1 s) and shares nothing, so there is no cross-process locking.
- **Async handlers**: reads finish in microseconds and the event loop never blocks. Blocking SQLite writes run in a thread pool (`run_in_threadpool`).
- **SQLite WAL**: unlimited concurrent readers and one writer. Writes are rare (approvals); `busy_timeout` absorbs collisions.
- **Cross-worker freshness after an approval**: each entry carries a snapshot version. A worker compares its version with `PRAGMA data_version` at most once per second and rebuilds only the affected entries. Cost: one cheap check per second, not per request.

### 8.4 Load handling and protection

| Mechanism | Setting | Protects |
|---|---|---|
| Token-bucket rate limit per (role, id) | 50 requests/s burst 100 for reads; 5/min for AI | one client starving others |
| Max request body | 8 KB | memory |
| Server backlog and limit | `--limit-concurrency 2000`, `--backlog 2048` | overload → fast 503 instead of collapse |
| Timeouts | 5 s per request; AI 15 s | stuck connections |
| Graceful degradation | AI down → reads unaffected; UI says "AI unavailable, write levels manually" | core features |

### 8.5 AI gateway

| Control | Why |
|---|---|
| `Semaphore(4)` for calls in flight | cost and provider rate limits |
| Single-flight per input hash | 10 clicks on the same goal = 1 model call |
| LRU cache keyed by sha256(input), 256 entries | repeat drafts free and instant |
| Circuit breaker: 3 failures → open for 60 s | fail fast while the provider is down |
| Allow-listed `GoalPromptInput` dataclass | the type cannot carry private fields |
| Strict output parser | rejects anything other than 5 valid levels; no partial save |

### 8.6 Client efficiency

- Plain HTML + about 300 lines of JS; no framework, no bundler, no chart library.
- Sparklines are generated SVG paths: O(points), crisp at any size, about 200 bytes each.
- An in-memory `Map<url, {etag, data}>` cache; role switches reuse cached data.
- Event delegation (one listener per list), and DOM built once per view with `DocumentFragment`.

---

## 9. Capacity estimate

| Item | Estimate |
|---|---|
| Request CPU | lookup + write about 30–80 µs → about 10k requests/s per core in theory; the target of 500 requests/s leaves 20× headroom |
| Memory per worker | Python + FastAPI about 35 MB + read model about 1 MB |
| Startup | about 0.3 s for the sample data |
| Scale to 10k coachees | read models about 400 MB in total → move to Redis or a shared cache, Postgres, and incremental rebuilds (memo "next step"; not built) |

Verified with: `hey -z 20s -c 200 http://localhost:8000/api/partner/*/portfolio`, reporting p50/p95/p99 and the error rate in the README.

---

## 10. Algorithms and complexity

N = rows in all files, C = coachees, G = goals, S = sessions, K = coaches, k = coachees per coach.

| Step | Algorithm | Time | Space |
|---|---|---|---|
| Read CSVs | streamed `csv.reader`, one pass | O(N) | O(N) |
| Duplicate / FK checks | pass 1 builds hash sets of ids; pass 2 is an O(1) membership test per row | O(N) | O(N) |
| Group sessions by goal | hash map `goal_id → list` | O(S) | O(S) |
| Order each goal's sessions | sort per goal (or ordered read via the `(goal_id, date)` index → already sorted) | O(S log S) worst; O(S) with the index | O(S) |
| Latest rating, last date | last element of the sorted list | O(1) per goal | — |
| Trend | the sorted list itself | O(1) extra | — |
| F2 stall | compare the last 3 elements | O(1) per goal | — |
| F3 commitments | running sums per coachee | O(S) | O(C) |
| F1 days since last session | max over the coachee's goals' last dates | O(G) | O(C) |
| GAS per coachee | running sum + count | O(G) | O(C) |
| Share ≥ 0 and splits | one pass with counters per group | O(C) | O(groups) |
| F5 coach load | count active coachees per coach | O(C) | O(K) |
| Caseload order | sort each coach's list by (severity desc, days desc) | O(C log k) total | O(C) |
| Build read models | project + `json.dumps` + gzip per entry | O(N) | O(N) |
| **Startup total** | | **O(N log N)**, or **O(N)** with the indexed ordered scan | **O(N)** |
| **Per read request** | dict lookup + ETag compare | **O(1)** | O(1) |
| Approval update | rebuild one coachee's entries | O(goals + sessions of that coachee) | O(1) extra |

Severity score for sorting: `4·F4 + 3·F1 + 2·F3 + 1·F2`, so escalation always comes first. The weights are shown in the UI legend.

---

## 11. API

All responses carry `as_of` and `snapshot_version`. `role` and `id` come from the path; the server checks the scope.

| Method | Path | Role | Returns |
|---|---|---|---|
| GET | `/api/subjects` | any | ids for the role switcher |
| GET | `/api/coachee/{cid}/pathway` | coachee (self) | own pathway |
| GET | `/api/sponsor/{sid}/pathway/{cid}` | sponsor | pathway without private fields |
| GET | `/api/coach/{kid}/caseload` | coach | flagged caseload, escalation alerts |
| GET | `/api/coach/{kid}/pathway/{cid}` | coach | full pathway including notes |
| GET | `/api/partner/portfolio` | partner | aggregates, splits, coach load |
| GET | `/api/issues` | coach, partner | data-issue list |
| POST | `/api/coach/{kid}/goals/{gid}/draft-levels` | coach, AI on | Draft levels |
| POST | `/api/coach/{kid}/drafts/{did}/approve` / `reject` | coach | approved draft + audit |
| GET | `/health`, `/metrics` | ops | status, counters |

Errors: 400 invalid id · 403 out of scope · 404 unknown or AI off · 429 rate-limited · 503 AI breaker open or overloaded.

---

## 12. Testing and traceability

| Test | Covers |
|---|---|
| `test_metrics.py` — hand-computed GAS for 3 coachees; share ≥ 0; splits sum to the total | FR-6–9, FR-11, NFR-10 |
| `test_flags.py` — each flag on both sides of its boundary (28 vs 29 days; 49% vs 50%; 2 vs 3 equal ratings; at vs above the maximum) | FR-10 |
| `test_rules.py` — every planted error → the expected `data_issue` and action; blocked rows absent from all figures | FR-2–5 |
| `test_access.py` — sponsor and coachee bodies contain no `private_note` or escalation key or value; out-of-scope → 403 | FR-16–17, NFR-7 |
| `test_ai_guard.py` — the prompt contains no private text; `AI_ENABLED=false` → AI 404 and all reads OK; bad model output rejected | FR-19–23 |
| `test_readmodel.py` — read-model output equals the SQL view output (two independent calculations agree) | NFR-10 |
| `test_cache.py` — same ETag → 304; approval changes only that coachee's ETag | NFR-6 |
| Load test (`hey`) — p95 and error rate recorded in the README | NFR-1–2 |

---

## 13. Build plan (about 3 hours)

| # | Block | Time | Output |
|---|---|---|---|
| 1 | Inspect the CSVs, fix column names, list planted errors | 20 min | updated rule table |
| 2 | Ingest + rule registry + `data_issue` + tests | 40 min | FR-1–5 |
| 3 | Read-model builder: metrics, flags, per-role projection + tests | 40 min | FR-6–11, 16–17 |
| 4 | API + ETag/gzip middleware | 20 min | Section 11 |
| 5 | Web page: role switcher, pathway, caseload, portfolio, issues | 35 min | FR-12–18 |
| 6 | AI gateway + draft/approve + guard test | 25 min | FR-19–23 |
| 7 | Load test, README, memo, AI log, data-issues log, demo | rest | deliverables |

If time runs short, cut in this order: the cross-worker freshness check (run 1 worker), rate limiting, then the S2 splits. Never cut a must-have, the data checks or the privacy tests.

---

## 14. Risks

| Risk | Mitigation |
|---|---|
| Brief column names differ from the CSVs | Block 1 inspects first; the rule registry is data-driven |
| Planted error missed | Rules cover every field and every join; the issue count is reviewed against a manual scan |
| AI returns wrong or unsafe levels | Strict parser, Draft label, human approval; logged as the AI-error entry |
| Over-engineering eats the 3 hours | Concurrency features are small (about 60 lines); cut order in Section 13 |
| Private note leaks through a new endpoint | Per-role read models + key/value scan test on every endpoint |

---

## 15. Deliverables checklist

- [ ] Code + README (≤ 3 run commands; what was built; what was left out and why; load-test numbers)
- [ ] Demo ≤ 2 minutes: role switch → coach flags → escalation only for the coach → AI draft → approve → AI off
- [ ] Partner memo, 1 page: leads with the answer; what it does, what the data shows, top 3 risks, next build
- [ ] AI log: tools used, 3–5 entries, one real AI mistake + how it was caught + the test that now prevents it
- [ ] Data-issues log generated from the `data_issue` table
- [ ] Email to jyoti@whitespaces.com, subject "Tool A – Aaron R", before 22 Dec 2026, 11:59 pm IST
