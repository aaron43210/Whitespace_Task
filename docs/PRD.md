# PRD — GAS Coaching Pathway Platform (Tool A)

## 0. Document control

| | |
|---|---|
| Product | White Spaces — 1:1 Coaching Pathway Tracker (Tool A) |
| Version | 2.3 — 2026-12-17 |
| Status | Draft for review |
| Author / owner | Aaron R |
| Reviewers | White Spaces partners, programme lead, engineering |
| Supersedes | PRD v1.0 (`PRD_v1.md`) and `problem_statement.md` (SQLite design). Section 8 definitions are now the source of truth. |
| Data snapshot | `toolA_coaching/` (repo root) — 4 CSVs, as of **2026-12-10**. Profiled; see Section 9.3 |
| Release in scope now | **R0 — Interview MVP (about 3 h build)**. R1 and R2 are designed here and built later. |

**Changelog**

| Ver | Date | Change |
|---|---|---|
| 1.0 | 2026-12-15 | First PRD: single-process SQLite, in-memory read models |
| 2.3 | 2026-12-17 | Gaps against PRD v1 closed: 403s logged, `/health` and `/metrics`, JSON logs, invalid id → 400, `snapshot_version` on every read, 8 KB body cap, AI rate limit 5/min per coach, gateway in-flight limit, single-flight cache, retry and circuit breaker (503), `DEV_LOGIN` switch, non-root containers with healthchecks, HTTP end-to-end check (`e2e/smoke.py`, every read endpoint × role). Every error is problem+json; dev tokens only for known subjects; unknown body fields rejected; weak and list `If-None-Match` honoured; `Server`/`Via` headers removed. See 17.1 |
| 2.2 | 2026-12-16 | LLM gateway moved into its own `ai-gateway` service with no database credentials (5 compose services). Caseload order fixed: escalation is the first sort key (the weights alone broke FR-10). `data_issue.row_key` added. Section 17.1 lists how R0 was built and what was simplified |
| 2.1 | 2026-12-15 | Sample data profiled. Data contract fixed to the real column names (9.3.1). 13 planted errors listed with file line and action (9.3.2). Rules refined: R4 split (missing baseline → flag), R6 correct only when unambiguous, R15 added (session coachee ≠ goal owner), R16 added (dependent rows of a blocked parent). Expected golden figures added (9.3.3). `session_id` now the source text id. `baseline` nullable |
| 2.0 | 2026-12-15 | Production design: Postgres with row-level security, data classification and restricted-data split, multi-tenant and UAE/KSA residency model, identity seam (dev token now, OIDC later), governed AI pipeline (prompt registry, evals, guardrails, residency routing), versioned ingest with lineage, OpenTelemetry, CI/CD, SLOs, threat model, release tag on every requirement |

**Release tags used on every requirement**

| Tag | Meaning |
|---|---|
| **R0** | Built and demoed in the interview MVP |
| **R1** | Pilot with one client: designed now, seams in place in R0 code, not built |
| **R2** | Scale across clients and regions |

---

## 1. Executive summary

**The answer in one line:** a coaching-outcomes platform that turns raw GAS session data into trusted, role-safe pathways and coach alerts. The database itself enforces privacy, and AI is optional, governed and always approved by a person.

Three things set it apart from a dashboard:

1. **The database enforces privacy, not the UI.** Private coach notes and escalations live in a separate *Restricted* table that only the owning coach can read (Postgres row-level security). A bug in the API or UI cannot leak them.
2. **Every number is traceable.** Each figure comes back with its formula, its inputs, the ingest batch it came from and the source file row numbers. Bad rows are quarantined with a reason. Nothing is used silently.
3. **AI is a governed component, not a feature.** Every AI call goes through one gateway that routes to an in-country model per tenant, can be switched off per client (defence), versions its prompts, is tested against an eval set, and only produces drafts a coach approves.

---

## 2. Problem and opportunity

| Today | Impact |
|---|---|
| GAS goals, levels and ratings live in coach notes and spreadsheets | No consistent scoring, no portfolio view, slow sponsor reporting |
| Coaches have no early warning | Disengaged or stalled coachees are spotted late; escalations depend on memory |
| Sponsors need progress but must not see private notes | Manual redaction, risk of a confidentiality breach (ICF ethics, UAE/KSA PDPL) |
| Data quality is unknown | Scores built on bad rows erode client trust |
| Gulf BFSI and defence clients have data-residency and AI restrictions | One-size AI tools cannot be sold to them |

**Opportunity:** White Spaces sells measurable leadership outcomes to BFSI, energy and defence clients in the UAE and KSA, including nationalisation programmes (Emiratisation, Saudisation). A trusted GAS outcome layer is the evidence base for renewals and for sponsor reporting.

---

## 3. Goals, non-goals, success metrics

### 3.1 Goals
- G1 — Show each coachee's position and trend on every goal from one consistent GAS calculation.
- G2 — Give coaches a ranked, explained attention list before each session.
- G3 — Give sponsors and partners progress without exposing Restricted data.
- G4 — Make data quality visible and every figure auditable.
- G5 — Use AI to cut coach drafting time without breaking ethics, residency or client AI policy.

### 3.2 Non-goals
AI coaching chat, video, booking, payments, HR integrations, psychometrics, predictions about individuals.

### 3.3 Metrics

| Type | Metric | R0 target | R1 target |
|---|---|---|---|
| North star | Share of coachees at GAS ≥ 0 (reported with n) | shown with formula | tracked monthly per cohort |
| Quality | Planted data errors detected | 100% | 100% of contract rules automated |
| Quality | Figures matching hand calculation | 100% (tests) | 100% (CI gate) |
| Trust (guardrail) | Restricted-data exposures to sponsor, coachee or AI | 0 (DB-level tests) | 0 + quarterly pen test |
| Efficiency | Coach time to write 5 GAS levels | manual vs AI draft, measured in demo | −50% |
| Adoption | Coaches opening caseload before sessions | — | ≥ 80% |
| Performance | API p95 latency (cached read) | < 50 ms locally | < 200 ms at SLO load |

---

## 4. Personas and jobs to be done

| ID | Persona | Job to be done | Access limits |
|---|---|---|---|
| P1 | Coachee — BFSI middle manager (credit, treasury, FP&A; branch, HR, IT, compliance) | "Show me where I am on each goal and what I committed to." | Own record only. No private notes, no flags, no escalation |
| P2 | Coach — White Spaces expert | "Before each session, show me who needs attention and why." | Own caseload only. Sees own private notes and escalations |
| P3 | Sponsor — line manager or HR | "Show me agreed goals and progress, not private notes." | Only coachees they sponsor. No Restricted data |
| P4 | Partner — White Spaces | "Show me caseload and outcomes across all coachees." | All coachees in tenant, aggregates. No private-note text |
| P5 | Platform admin (R1) | "Load new data, see what failed, manage tenants and AI policy." | No coaching content |

### 4.1 Key journeys

| Journey | Steps |
|---|---|
| J1 Coach session prep | Open caseload → sorted by severity → open flagged coachee → flag reasons with numbers → escalation banner if set → goal trends |
| J2 Goal setup with AI | Coach enters goal statement → requests AI draft → 5 levels shown as **Draft** → edits → approves → saved as "Approved by K02 at time T, AI-assisted" |
| J3 Sponsor check-in | Sponsor opens their coachee → goals, levels, latest rating, trend, commitments → no notes, no flags |
| J4 Partner review | Portfolio → GAS distribution, share ≥ 0 with formula → splits by finance/non-finance and nationalisation track → coach load vs capacity → data-quality summary |
| J5 Data load | New batch → validated → issues report → publish → changed views refresh, unchanged views keep their cache |

---

## 5. Functional requirements

Priority: **M** must, **S** should, **C** could. Each row has a release tag.

### 5.1 Ingestion and data quality

| ID | Pri | Rel | Requirement | Acceptance criteria |
|---|---|---|---|---|
| FR-1 | M | R0 | Load the 4 CSVs as an **ingest batch** with file name, sha256, row count and loaded_at. Source files are never edited. | Re-running the same files is a no-op (same hashes → same batch) |
| FR-2 | M | R0 | Validate each file against a **data contract**: required columns, types, enums, ranges | Missing column → batch rejected with a clear message; app keeps serving the last good snapshot |
| FR-3 | M | R0 | Run the **rule registry** (Section 9.3) per row and across files; each failure → `block`, `flag` or `correct` | Every planted error appears in `data_issue` with its action |
| FR-4 | M | R0 | Keep **lineage**: every clean row stores `batch_id` and `source_row_no` | Any figure can be traced to file + row |
| FR-5 | M | R0 | Publish in **one transaction** and increase `snapshot_version` | A failed publish leaves the previous snapshot fully intact |
| FR-6 | S | R1 | Upload new batches through an admin screen, with a dry-run issue report before publish | — |

### 5.2 Scoring and flags

| ID | Pri | Rel | Requirement | Acceptance criteria |
|---|---|---|---|---|
| FR-7 | M | R0 | Latest rating per goal; coachee GAS score; share at GAS ≥ 0 (Section 8) | Hand-calculated values for 3 coachees match |
| FR-8 | M | R0 | Every figure returned as `{value, formula, inputs, n, batch_id}`; UI shows the formula with real numbers | Formula visible on coachee and portfolio screens |
| FR-9 | M | R0 | Flags F1–F5 with reasons and numbers | Boundary tests pass on both sides |
| FR-10 | M | R0 | Caseload ranked by severity score | Escalation always on top |
| FR-11 | S | R0 | Splits by role type (finance / non-finance) and nationalisation track | Split counts sum to the total |
| FR-12 | C | R2 | Kiresuk-Sherman GAS T-score as a secondary research metric | — |

### 5.3 Access, views and identity

| ID | Pri | Rel | Requirement | Acceptance criteria |
|---|---|---|---|---|
| FR-13 | M | R0 | Role switcher (coachee, coach, sponsor, partner) issuing a **signed dev token** with `tenant, role, subject` | All API calls carry the token; there is no other way in |
| FR-14 | M | R0 | Pathway, caseload, portfolio and data-issue views per Section 4 | — |
| FR-15 | M | R0 | Access enforced in **three layers**: API policy check, Postgres row-level security, restricted-table policy | Querying as a sponsor identity returns 0 Restricted rows |
| FR-16 | M | R0 | Escalation banner "Refer under the wellbeing protocol" visible only to the owning coach | Absent from every other role's payload |
| FR-17 | M | R1 | Replace the dev token with OIDC (Microsoft Entra ID or Keycloak); role and subject mapped from claims | Same middleware; only the token verifier changes |
| FR-18 | S | R1 | Arabic UI with right-to-left layout | Layout already built with CSS logical properties in R0 |

### 5.4 AI (optional, governed)

| ID | Pri | Rel | Requirement | Acceptance criteria |
|---|---|---|---|---|
| FR-19 | M | R0 | Global switch `AI_ENABLED` **and** per-tenant `ai_policy` (enabled / disabled) | AI off → AI endpoints return 404, UI hides AI, every other feature works |
| FR-20 | M | R0 | All model calls go through one **LLM gateway** with provider adapters | Swapping provider = config change |
| FR-21 | S | R0 | Draft 5 GAS levels from goal statement, competency, role type and sector pack | Output passes schema: 5 levels, ordered −2..+2, distinct, observable wording |
| FR-22 | M | R0 | Human in the loop: AI output stored as `draft`, labelled **Draft**, approved or rejected by the coach; approval records who, when, prompt version and model | Audit row exists for every decision |
| FR-23 | M | R0 | **Data firewall**: the gateway accepts only an allow-listed input type; Restricted fields cannot be passed | Test proves no Restricted text reaches the prompt |
| FR-24 | M | R0 | Every AI call logged in `ai_invocation`: prompt version, model, tokens, latency, outcome | — |
| FR-25 | S | R1 | **Residency routing**: tenant region UAE → UAE-hosted model, KSA → KSA-hosted model; no cross-border call | Router test per region |
| FR-26 | S | R1 | Coachee sees "Levels drafted with AI assistance, approved by your coach" (ICF transparency) | — |

---

## 6. Non-functional requirements (ISO/IEC 25010 categories)

| ID | Category | Requirement | Target | Verified by |
|---|---|---|---|---|
| NFR-1 | Performance | Cached read latency | p95 < 50 ms local (R0) · < 200 ms prod (R1) | k6 |
| NFR-2 | Performance | Throughput | 500 req/s on a laptop, 0 errors (R0) | k6 |
| NFR-3 | Scalability | Stateless API, horizontal scale | near-linear to 4 replicas (R1) | k6 in staging |
| NFR-4 | Performance | Ingest + publish + refresh for sample data | < 3 s (R0) | timed log |
| NFR-5 | Reliability | Availability | 99.5% in UAE/KSA business hours (R1 SLO) | uptime probe |
| NFR-6 | Reliability | Backup and recovery | RPO 15 min, RTO 4 h (R1, managed Postgres with point-in-time recovery) | restore drill |
| NFR-7 | Security | OWASP ASVS level 2 controls for auth, access, input, logging | R1 | checklist + scan |
| NFR-8 | Security | Restricted data encrypted at rest per column (pgcrypto) and in transit (TLS 1.2+) | R0 column, R1 TLS | test + config |
| NFR-9 | Privacy | Least privilege per role at the database level | R0 | RLS test suite |
| NFR-10 | Compliance | UAE PDPL (Federal Decree-Law 45/2021), KSA PDPL; in-country hosting for BFSI tenants (CBUAE, SAMA expectations) | R1 | data-flow map |
| NFR-11 | Auditability | Append-only, hash-chained `audit_log` for approvals, access denials and publishes | R0 | tamper test |
| NFR-12 | Usability | WCAG 2.2 AA; flags never shown by colour alone; keyboard navigation | R0 basics, R1 audit | axe-core |
| NFR-13 | Client efficiency | Initial JS < 150 KB gzipped; one request per screen; 304s on revisit | R0 | Lighthouse |
| NFR-14 | Maintainability | New data rule or flag = 1 class + 1 test; typed code (mypy, TypeScript strict); lint clean | R0 | CI |
| NFR-15 | Observability | OpenTelemetry traces and metrics, JSON logs with trace id | R0 console exporter · R1 collector | trace in demo |
| NFR-16 | Portability | Runs locally with `docker compose up`; no paid service | R0 | README |
| NFR-17 | AI quality | Eval pass rate on golden set ≥ 90% before a prompt version ships | R0 small set, R1 CI gate | eval report |
| NFR-18 | Ethics | ICF AI Coaching Standards: transparency, consent, coaching vs therapy boundary | R0 controls, R1 consent capture | review |

---

## 7. Data classification

| Class | Examples | Who can read | Storage control |
|---|---|---|---|
| Public | Sector pack text | all | — |
| Internal | Coach capacity, data issues, aggregates | coach, partner | RLS by tenant |
| Confidential | Coachee profile, goals, levels, ratings, commitments | coachee (self), coach (own), sponsor (own), partner | RLS by tenant + subject |
| **Restricted** | Private coach note, escalation flag | **owning coach only** | Separate table, RLS + column encryption, never sent to AI, never in shared caches |

---

## 8. Domain rules (source of truth)

`AS_OF = 2026-12-10`, stored on the ingest batch, never taken from the clock. Only **valid** session rows count.

| Term | Rule |
|---|---|
| Latest rating | Rating of the valid session with the latest `session_date` for that goal. No valid session → baseline, marked "no sessions yet" |
| Coachee GAS | `mean(latest ratings of the coachee's goals)`, equal weights, 2 dp. Always in −2..+2 (property test) |
| Share at target | `count(GAS ≥ 0) / count(coachees with a score)`, shown as `x / n = p%` |
| F1 No recent session | `AS_OF − last session date (any goal) > 28 days` |
| F2 Stalled | any goal whose last 3 valid ratings are equal |
| F3 Commitments low | `Σkept / Σmade < 0.50` over valid sessions; not raised if `Σmade = 0` |
| F4 Escalation | any valid session with the escalation flag set → coach-only banner |
| F5 Over capacity | coach's active coachees (`start ≤ AS_OF ≤ end`, or no end) `> max_active_coachees` |
| Severity | `4·F4 + 3·F1 + 2·F3 + 1·F2`. Caseload order: escalation first, then severity (desc), then days since last session (desc). Escalation is a separate first key because `3+2+1 = 6 > 4`, so the weights alone would not keep it on top (FR-10) |

Boundary choices are listed in the README so assessors can see each decision.

---

## 9. Data architecture

### 9.1 Pipeline

```mermaid
flowchart LR
  A[/"CSV files"/] --> B["Land<br/>raw tables, sha256, row_no"]
  B --> C["Contract check<br/>columns, types, enums"]
  C -->|fail| X["Batch rejected<br/>last snapshot kept"]
  C --> D["Rule registry<br/>row and cross-file rules"]
  D --> E["Quarantine<br/>data_issue"]
  D --> F["Publish<br/>one transaction, snapshot_version + 1"]
  F --> G["Refresh materialized views<br/>CONCURRENTLY"]
  G --> H["NOTIFY snapshot_published"]
  H --> I["API replicas drop stale cache entries"]
```

### 9.2 Schema (PostgreSQL 16)

Schemas: `raw` (landing), `core` (clean, RLS), `restricted` (Restricted data), `calc` (materialized views), `api` (read views the app queries), `ops` (batches, issues, audit, AI logs).

```sql
-- tenancy
CREATE TABLE core.tenant (
  tenant_id   uuid PRIMARY KEY,
  name        text NOT NULL,
  region      text NOT NULL CHECK (region IN ('UAE','KSA')),
  ai_policy   text NOT NULL CHECK (ai_policy IN ('enabled','disabled')),
  llm_route   text                                  -- provider key for residency routing
);

CREATE TABLE ops.ingest_batch (
  batch_id          bigserial PRIMARY KEY,
  tenant_id         uuid NOT NULL REFERENCES core.tenant,
  as_of             date NOT NULL,
  files_hash        bytea NOT NULL,                 -- sha256 over the sorted file hashes
  files             jsonb NOT NULL,                 -- [{name, sha256, rows}]
  status            text NOT NULL CHECK (status IN ('landed','rejected','published')),
  snapshot_version  int,
  loaded_at         timestamptz NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, files_hash)                    -- same files twice = no-op
);

CREATE TABLE core.coach (
  tenant_id uuid NOT NULL REFERENCES core.tenant,
  coach_id  text NOT NULL,
  display_name text NOT NULL,                         -- from coach_name
  languages text[] NOT NULL,                          -- split on ';', trimmed
  max_active_coachees int CHECK (max_active_coachees > 0),  -- null when flagged by R13
  batch_id bigint NOT NULL, source_row_no int NOT NULL,
  PRIMARY KEY (tenant_id, coach_id)
);

CREATE TABLE core.coachee (
  tenant_id uuid NOT NULL,
  coachee_id text NOT NULL,
  display_name text NOT NULL,
  bank text NOT NULL, sub_sector text, location text NOT NULL, function text NOT NULL,
  role_type text NOT NULL CHECK (role_type IN ('finance','non-finance')),  -- lower-cased from 'Finance' / 'Non-finance'
  nat_track text NOT NULL CHECK (nat_track IN ('Emiratisation','Saudisation','None')),
  coach_id text NOT NULL,
  sponsor_id text NOT NULL,                          -- synthetic: one sponsor identity per coachee
  sponsor_role text,
  engagement_start date NOT NULL,
  engagement_end date CHECK (engagement_end IS NULL OR engagement_end >= engagement_start),
  batch_id bigint NOT NULL, source_row_no int NOT NULL,
  PRIMARY KEY (tenant_id, coachee_id),
  FOREIGN KEY (tenant_id, coach_id) REFERENCES core.coach
);
CREATE INDEX ON core.coachee (tenant_id, coach_id);
CREATE INDEX ON core.coachee (tenant_id, sponsor_id);

CREATE TABLE core.goal (
  tenant_id uuid NOT NULL,
  goal_id text NOT NULL,
  coachee_id text NOT NULL,
  statement text NOT NULL, competency text NOT NULL,
  baseline smallint CHECK (baseline BETWEEN -2 AND 2),   -- null only when flagged by R4b
  batch_id bigint NOT NULL, source_row_no int NOT NULL,
  PRIMARY KEY (tenant_id, goal_id),
  FOREIGN KEY (tenant_id, coachee_id) REFERENCES core.coachee
);

-- levels normalised and versioned: approved AI levels replace CSV levels, history kept
CREATE TABLE core.goal_level (
  tenant_id uuid NOT NULL,
  goal_id text NOT NULL,
  level smallint NOT NULL CHECK (level BETWEEN -2 AND 2),
  description text NOT NULL CHECK (length(trim(description)) > 0),
  source text NOT NULL CHECK (source IN ('csv','ai_draft_approved','coach_edit')),
  valid_from timestamptz NOT NULL DEFAULT now(),
  valid_to timestamptz,                              -- null = current
  PRIMARY KEY (tenant_id, goal_id, level, valid_from),
  FOREIGN KEY (tenant_id, goal_id) REFERENCES core.goal
);
CREATE UNIQUE INDEX goal_level_current ON core.goal_level (tenant_id, goal_id, level) WHERE valid_to IS NULL;

CREATE TABLE core.session (
  tenant_id uuid NOT NULL,
  session_id text NOT NULL,                          -- source id, e.g. S0001
  goal_id text NOT NULL,
  session_date date NOT NULL,
  gas_rating smallint NOT NULL CHECK (gas_rating BETWEEN -2 AND 2),
  commitments_made smallint NOT NULL CHECK (commitments_made >= 0),
  commitments_kept smallint NOT NULL CHECK (commitments_kept BETWEEN 0 AND commitments_made),
  sponsor_checkin boolean NOT NULL,
  batch_id bigint NOT NULL, source_row_no int NOT NULL,
  PRIMARY KEY (tenant_id, session_id),
  UNIQUE (tenant_id, goal_id, session_date),
  FOREIGN KEY (tenant_id, goal_id) REFERENCES core.goal
);
CREATE INDEX ON core.session (tenant_id, goal_id, session_date DESC) INCLUDE (gas_rating);

-- Restricted data, split out by classification
CREATE TABLE restricted.session_private (
  tenant_id uuid NOT NULL,
  session_id text NOT NULL,
  coach_id text NOT NULL,                            -- denormalised so the RLS check is one comparison
  private_note_enc bytea,                            -- pgp_sym_encrypt; key from the secret store, not the DB
  escalation boolean NOT NULL,
  PRIMARY KEY (tenant_id, session_id),
  FOREIGN KEY (tenant_id, session_id) REFERENCES core.session
);

CREATE TABLE ops.data_issue (
  issue_id bigserial PRIMARY KEY,
  batch_id bigint NOT NULL REFERENCES ops.ingest_batch,
  file text NOT NULL, row_no int NOT NULL, row_key text, column_name text, bad_value text,
  rule_id text NOT NULL,
  action text NOT NULL CHECK (action IN ('block','flag','correct')),
  note text NOT NULL
);

CREATE TABLE ops.ai_draft (
  draft_id bigserial PRIMARY KEY,
  tenant_id uuid NOT NULL, goal_id text NOT NULL,
  levels jsonb NOT NULL,
  prompt_version text NOT NULL, model text NOT NULL,
  status text NOT NULL CHECK (status IN ('draft','approved','rejected')),
  created_by text NOT NULL, created_at timestamptz NOT NULL DEFAULT now(),
  decided_by text, decided_at timestamptz,
  CHECK ((status = 'draft') = (decided_by IS NULL))
);

CREATE TABLE ops.ai_invocation (
  id bigserial PRIMARY KEY, tenant_id uuid NOT NULL,
  use_case text NOT NULL, prompt_version text NOT NULL, model text NOT NULL, region text NOT NULL,
  input_tokens int, output_tokens int, latency_ms int,
  outcome text NOT NULL CHECK (outcome IN ('ok','schema_fail','timeout','error','blocked')),
  at timestamptz NOT NULL DEFAULT now()
);

-- append-only, tamper-evident
CREATE TABLE ops.audit_log (
  seq bigserial PRIMARY KEY,
  at timestamptz NOT NULL DEFAULT now(),
  tenant_id uuid NOT NULL, actor text NOT NULL, action text NOT NULL, target text NOT NULL,
  prev_hash bytea, row_hash bytea NOT NULL           -- sha256(prev_hash || row)
);
REVOKE UPDATE, DELETE ON ops.audit_log FROM PUBLIC;
```

### 9.3 Rule registry (data contract + quality rules)

| Rule | Scope | Action |
|---|---|---|
| R1 duplicate primary key | each file | identical → correct (keep first, drop the copy with a note); different → block both |
| R2 duplicate session (goal, date) | sessions | identical → correct (drop with note); conflicting → block both, flag goal |
| R3 orphan reference | sessions→goals, goals→coachees, coachees→coaches | block (cross-file) |
| R4a rating not an integer in −2..+2, or empty | sessions | block |
| R4b baseline empty | goals | flag: goal kept, baseline null, shown as "baseline missing"; latest rating still comes from sessions |
| R4c baseline not an integer in −2..+2 | goals | block |
| R5 kept > made, negative counts | sessions | block |
| R6 date not ISO | all dates | `DD/MM/YYYY` with day > 12 → correct to ISO with note; ambiguous or unparseable → block |
| R7 session after `AS_OF` | sessions | block |
| R8 session outside engagement window | sessions × coachees | flag (cross-file); session still counts |
| R9 engagement end before start | coachees | block coachee, cascade via R16 |
| R10 missing or duplicate level text | goals | flag; goal excluded from AI drafting |
| R11 coachee with fewer than 2 or more than 3 goals | goals × coachees | flag (cross-file) |
| R12 enum variants, case, whitespace (`Y`, `yes`, `1`) | all | correct with note |
| R13 coach capacity missing or ≤ 0 | coaches | flag; F5 skipped for that coach |
| R14 escalation set but coach not assigned | sessions × coachees | block from Restricted, raise ops alert |
| R15 session `coachee_id` ≠ the goal's `coachee_id` | sessions × goals | block |
| R16 row whose parent was blocked | goals, sessions | block, note names the parent issue (so one root cause is not logged as many orphans) |

Rules are classes registered in one list. Each has an id, a scope (row or cross-file), an action and a unit test. **Adding a rule = 1 class + 1 test.**

### 9.3.1 Data contract (confirmed against the files)

All files: UTF-8, comma separated, CRLF line endings, header row. Row numbers below are **file line numbers** (header = line 1).

| File | Rows | Columns (source → core) | Transforms |
|---|---|---|---|
| `coaches.csv` | 4 | `coach_id`, `coach_name` → `display_name`, `languages`, `max_active_coachees` | `languages` split on `;` |
| `coachees.csv` | 22 (21 unique) | `coachee_id`, `display_name`, `bank`, `sub_sector`, `location`, `function`, `role_type`, `nationalisation_track` → `nat_track`, `coach_id`, `sponsor_role`, `engagement_start`, `engagement_end` | `role_type` lower-cased; `sponsor_id = SP-<coachee_id>` (synthetic) |
| `goals.csv` | 50 | `goal_id`, `coachee_id`, `goal_statement` → `statement`, `competency`, `level_minus2` … `level_plus2` → 5 `goal_level` rows, `baseline_rating` → `baseline` | levels unpivoted |
| `sessions.csv` | 245 | `session_id`, `goal_id`, `coachee_id`, `session_date`, `gas_rating`, `commitments_made`, `commitments_kept`, `sponsor_checkin`, `private_note`, `escalation_flag` | `coachee_id` only checked (R15), not stored; `private_note` → `restricted.session_private` (encrypted); `escalation_flag` → `restricted.session_private.escalation`; `Y`/`N` → boolean |

Enums seen: `role_type` {Finance, Non-finance}; `nationalisation_track` {None, Emiratisation, Saudisation}; `sponsor_checkin` {Y, N}; `escalation_flag` {Y, N, yes}.

### 9.3.2 Planted errors found (expected `data_issue` rows)

| # | File : line | Key | Problem | Rule | Action |
|---|---|---|---|---|---|
| 1 | coachees : 23 | CE07 | Exact duplicate of line 8 | R1 | correct: drop line 23 |
| 2 | coachees : 22 | CE21 | `coach_id` C05 not in coaches.csv | R3 | block coachee |
| 3 | goals (3 rows), sessions (15 rows) | CE21 goals and sessions | Parent CE21 blocked | R16 | block, note points to #2 |
| 4 | goals : 51 | G050 | `coachee_id` CE99 does not exist (levels are also one-word placeholders) | R3 | block |
| 5 | goals : 6 | G005 | `baseline_rating` empty | R4b | flag: baseline missing, goal kept |
| 6 | sessions : 24 | S0023 | `gas_rating` = 3 | R4a | block |
| 7 | sessions : 59 | S0058 | `gas_rating` empty | R4a | block |
| 8 | sessions : 93 | S0092 | kept 5 > made 3 | R5 | block |
| 9 | sessions : 126 | S0125 | date 2026-12-18 is after `AS_OF` | R7 | block |
| 10 | sessions : 213 | S0212 | date `22/09/2026` | R6 | correct to 2026-09-22 |
| 11 | sessions : 15 | S0014 | `escalation_flag` = `yes` | R12 | correct to `Y` (escalation counts) |
| 12 | sessions : 162 | S0161 | 2026-06-26 is before CE15's start 2026-07-06 | R8 | flag; session counts |
| 13 | coachees.csv | — | 22 rows but 21 coachees (brief says 22) | R1 | covered by #1; noted in README |

Not errors (real signals the tool must surface): S0190 (CE17) escalation `Y` with note "wellbeing concern raised"; C04 has 6 active coachees vs max 4; CE14 kept 5 of 35 commitments.

### 9.3.3 Expected figures after cleaning (golden test)

20 coachees score (CE21 blocked). Share at GAS ≥ 0 = **20 / 20 = 100%**. The headline metric does not separate anyone in this sample, so the memo leads with the flags and the data issues.

| Coachee | GAS | Latest ratings | Flags | Severity |
|---|---|---|---|---|
| CE02 (C01) | 1.00 | 2, 0 | F4 (S0014) | 4 |
| CE17 (C04) | 1.50 | 1, 2 | F4 (S0190) | 4 |
| CE05 (C01) | 1.50 | 1, 2 | F1 (40 days) | 3 |
| CE12 (C03) | 1.00 | 1, 2, 0 | F1 (40 days) | 3 |
| CE14 (C03) | 1.00 | 2, 0 | F3 (5 / 35) | 2 |
| CE08 (C02) | 0.00 | 0, 0 | F2 | 1 |
| CE03 (C01) | 1.67 | 2, 1, 2 | none (G005 baseline missing, S0023 blocked) | 0 |
| C04 | — | — | F5 (6 > 4) | coach-level |

All other coachees: no flags. The three hand-checked coachees for FR-7 are CE03, CE08 and CE14.

### 9.4 Row-level security

Each request opens a transaction and sets its identity, so Postgres filters rows itself:

```sql
-- set per request by the API, from the verified token (transaction-local)
SELECT set_config('app.tenant',  $1, true),
       set_config('app.role',    $2, true),
       set_config('app.subject', $3, true);

ALTER TABLE core.coachee ENABLE ROW LEVEL SECURITY;
CREATE POLICY coachee_scope ON core.coachee USING (
  tenant_id = current_setting('app.tenant')::uuid AND (
       current_setting('app.role') = 'partner'
    OR (current_setting('app.role') = 'coach'   AND coach_id   = current_setting('app.subject'))
    OR (current_setting('app.role') = 'sponsor' AND sponsor_id = current_setting('app.subject'))
    OR (current_setting('app.role') = 'coachee' AND coachee_id = current_setting('app.subject'))
  ));

ALTER TABLE restricted.session_private ENABLE ROW LEVEL SECURITY;
CREATE POLICY private_owner ON restricted.session_private USING (
  tenant_id = current_setting('app.tenant')::uuid
  AND current_setting('app.role') = 'coach'
  AND coach_id = current_setting('app.subject'));
```

`goal`, `goal_level` and `session` get policies of the form `EXISTS (SELECT 1 FROM core.coachee c WHERE …)`, so they inherit the coachee scope.

**Known Postgres trap (handled):** row-level security does **not** apply to materialized views. So `calc.*` materialized views are never granted to the app role. The app reads `api.*` views created `WITH (security_invoker = true)` that join back to `core.coachee`, so RLS still filters every row.

The app connects as `app_user` (no `BYPASSRLS`, no DDL). Ingest runs as `ingest_user`; migrations run as `owner`.

### 9.5 Retention

Restricted data is purged 12 months after the engagement ends (configurable per tenant, R1 job). Aggregates and audit are kept.

---

## 10. System architecture

### 10.1 System context (C4 level 1)

```mermaid
flowchart TB
  coachee["Coachee"] --> sys
  coach["Coach"] --> sys
  sponsor["Sponsor"] --> sys
  partner["Partner"] --> sys
  sys["GAS Coaching Pathway Platform"]
  sys --> idp["Identity provider<br/>dev token in R0, OIDC in R1"]
  sys --> llm["In-country LLM provider<br/>optional, per-tenant policy"]
  files[/"Client CSV exports"/] --> sys
```

### 10.2 Containers (C4 level 2)

```mermaid
flowchart TB
  subgraph Browser
    SPA["Web app<br/>React + TypeScript + Vite<br/>TanStack Query cache, ETag aware"]
  end
  subgraph Edge
    GW["Caddy reverse proxy<br/>TLS, compression, static cache,<br/>rate limit, security headers"]
  end
  subgraph App["API service, stateless, N replicas"]
    API["FastAPI<br/>auth middleware, policy check,<br/>response cache, OpenTelemetry"]
  end
  subgraph AI["ai-gateway service, no DB credentials"]
    LLMGW["LLM gateway<br/>input guard, provider adapters,<br/>output guard, prompt registry, evals"]
  end
  subgraph Jobs
    ING["Ingest worker<br/>contract, rules, publish, refresh"]
  end
  subgraph Data
    POOL["PgBouncer<br/>transaction pooling, R1"]
    PG[("PostgreSQL 16<br/>RLS, pgcrypto, WAL")]
  end
  SPA --> GW --> API
  API --> POOL --> PG
  API --> LLMGW --> EXT["LLM provider<br/>UAE or KSA hosted"]
  ING --> PG
  PG -. "NOTIFY snapshot_published" .-> API
```

| Container | Tech | Why this choice |
|---|---|---|
| Web app | React 18, TypeScript strict, Vite, TanStack Query | Industry standard; typed API client generated from OpenAPI; query cache deduplicates requests |
| Edge | Caddy | TLS, compression, static caching in one small binary |
| API | Python 3.12, FastAPI, Pydantic v2, psycopg 3 async pool | Typed contracts and auto OpenAPI; async I/O for high concurrency |
| Ingest | Same codebase, CLI entry point | One domain model, no duplicated rules |
| AI gateway | Separate FastAPI service, own image | Holds no database credentials and accepts only `GoalDraftInput` over HTTP, so Restricted data cannot reach the model even through an API bug; can be deployed in-country or switched off per client on its own |
| Database | PostgreSQL 16 | RLS, materialized views, JSONB, point-in-time recovery; offered as a managed service in Gulf cloud regions |
| Pooling | PgBouncer (R1) | Thousands of client connections over a small pool; `set_config(..., true)` is transaction-local, so it is safe with transaction pooling |
| Observability | OpenTelemetry SDK → console (R0) → OTel Collector → Grafana / Tempo / Loki (R1) | Vendor-neutral |

### 10.3 API components

```
app/
  api/            routes (v1), schemas, problem+json errors, OpenAPI
  auth/           TokenVerifier (DevTokenVerifier R0 | OidcVerifier R1), RoleContext
  policy/         field allow-lists per role, scope checks (layer 1 of 3)
  domain/         GAS, flags, severity — pure functions, no I/O
  repo/           SQL against api.* views only, parameterised
  cache/          ResponseCache (in-process LRU R0 | Redis R2), single-flight, ETag
  ai/             gateway, providers/, prompts/ (versioned YAML), guards, evals/
  ingest/         contracts, rules/, publisher
  obs/            OpenTelemetry setup, metrics, structured logging
migrations/       numbered SQL migrations (schemas, tables, RLS, views)
web/              React app
tests/            unit, property, rls, api, ai_eval, load (k6)
```

Dependency rule: `api → policy → domain ← repo`. `domain` imports nothing from the framework, so business rules are tested in milliseconds.

### 10.4 Read request flow

```mermaid
sequenceDiagram
  participant B as Browser
  participant E as Caddy
  participant A as API
  participant C as ResponseCache
  participant P as Postgres
  B->>E: GET /v1/coaches/K02/caseload + Bearer token + If-None-Match
  E->>A: forward, rate limit passed
  A->>A: verify token, build RoleContext, policy check
  A->>C: get key = tenant, role, subject, route, snapshot_version
  alt cache hit and ETag matches
    A-->>B: 304 Not Modified
  else cache hit
    A-->>B: 200 cached gzip bytes + ETag
  else miss, single-flight
    A->>P: BEGIN, set_config identity, SELECT from api views, COMMIT
    P-->>A: rows already filtered by RLS
    A->>A: domain calc, serialise, gzip, hash ETag
    A->>C: put
    A-->>B: 200 + ETag
  end
```

### 10.5 AI draft flow

```mermaid
sequenceDiagram
  participant U as Coach UI
  participant A as API
  participant G as LLM gateway
  participant M as Model in tenant region
  participant P as Postgres
  U->>A: POST /v1/goals/G11/level-drafts
  A->>A: AI_ENABLED and tenant ai_policy, scope, rate limit
  A->>G: GoalDraftInput statement, competency, role_type, sector
  G->>G: input guard, PII scan, therapy-topic check
  G->>G: cache, single-flight, semaphore, circuit breaker
  G->>M: prompt gas_levels v1, JSON schema output, timeout 15 s
  M-->>G: JSON
  G->>G: schema and rubric validation
  G->>P: INSERT ai_invocation
  G-->>A: levels
  A->>P: INSERT ai_draft status draft
  A-->>U: 201 levels labelled Draft
  U->>A: POST /v1/level-drafts/7/approve with edits
  A->>P: close old goal_level rows, insert new, update draft, audit_log hash-chained
  A->>A: invalidate cache for this coachee
  A-->>U: 200 Approved by K02 at time T
```

### 10.6 Deployment

| | R0 — laptop | R1 — pilot (per region) |
|---|---|---|
| Runtime | `docker compose up`: db, ingest (one-shot), api, ai-gateway, web (Caddy serving the built SPA) | Containers on a managed container platform in a UAE or KSA region |
| Database | Postgres container with a volume | Managed Postgres, PITR, private network only |
| Secrets | `.env` (from `.env.example`) | Cloud key vault, rotated |
| Edge | Caddy on localhost | WAF + load balancer, TLS |
| LLM | Groq or any OpenAI-compatible endpoint, or off | In-country hosted model per tenant region; defence tenants: off |
| Tenancy | One tenant | Shared database with RLS per tenant; dedicated database for defence clients |

---

## 11. Security and privacy

### 11.1 Defence in depth for Restricted data

| Layer | Control |
|---|---|
| 1. API policy | Role allow-list per response schema; Restricted fields only in coach schemas |
| 2. Database | RLS on all core tables; Restricted data in its own table with an owner-only policy |
| 3. Storage | Private notes encrypted per column (pgcrypto); key never stored in the database |
| 4. Cache | Restricted responses are never shared-cached: `Cache-Control: private, no-store` |
| 5. AI | Separate `ai-gateway` service with no database credentials; accepts only `GoalDraftInput` (`extra=forbid`, so a note or flag is rejected with 422); a test proves it |
| 6. Audit | Access denials and approvals in the hash-chained audit log |

### 11.2 Threat model (STRIDE, top items)

| Threat | Example | Mitigation |
|---|---|---|
| Spoofing | Forged role in a request | Signed token (HS256 dev, RS256 OIDC); role never taken from the query string |
| Tampering | Edit an approval after the fact | Append-only, hash-chained audit; no UPDATE grant |
| Repudiation | "I never approved that" | Approver, time, prompt version and model stored |
| Information disclosure | Sponsor reads a private note via an API bug | RLS + separate table + encryption (3 independent layers) |
| Information disclosure | Prompt injection in a goal statement tries to pull other data | Gateway has no data access; it only sees one input object |
| Denial of service | Flood of AI calls | Per-user rate limits, semaphore, circuit breaker, budget cap per tenant |
| Elevation of privilege | App role reads `calc.*` materialized views directly | No grant on `calc`; only `security_invoker` views exposed |

### 11.3 Secure engineering
Parameterised SQL only · input validated by Pydantic at the edge · problem+json errors (RFC 9457) with no stack traces · security headers (CSP, HSTS, frame-ancestors) · `pip-audit`, `npm audit`, Trivy image scan and an SBOM in CI · secrets never in git.

---

## 12. AI design

| Area | Design |
|---|---|
| Use cases | R0: draft GAS levels. R1: pre-session brief whose numbers are inserted from computed values, never written by the model |
| Policy | `AI_ENABLED` globally + `tenant.ai_policy`; defence tenants default to disabled |
| Routing | `tenant.llm_route` → provider adapter; adapters for an OpenAI-compatible API, Azure OpenAI and a local model; region checked before every call |
| Prompt registry | `ai/prompts/gas_levels/v1.yaml`: system prompt, few-shot examples from the BFSI sector pack, JSON schema; version saved on every draft |
| Input guard | Typed input only; PII pattern scan; wellbeing / therapy topics blocked with "outside coaching scope" (ICF boundary) |
| Output guard | JSON schema; exactly 5 levels; ordered; distinct; each level observable (has a measurable noun or number) |
| Evals | `ai/evals/gas_levels.jsonl`: 20 golden goal statements (finance, non-finance, nationalisation). Rubric checks + schema pass rate. Run in CI; a prompt version ships only at ≥ 90% |
| Human in the loop | Draft → edit → approve / reject. Only approved levels become current `goal_level` rows |
| Transparency | Coachee view shows "AI-assisted, approved by your coach" |
| Cost and resilience | Cache by input hash, single-flight, 4 in flight, 15 s timeout, 1 retry, breaker after 3 failures for 60 s, monthly token budget per tenant |

---

## 13. Performance, concurrency and load handling

### 13.1 Caching layers

| Layer | What | Invalidation |
|---|---|---|
| Browser | TanStack Query cache + HTTP ETag | 304 on revisit; refetch on focus |
| Edge | Static assets with hashed names, `immutable`, 1 year | new build = new names |
| API response cache | gzip bytes + ETag keyed by tenant, role, subject, route, snapshot_version | `snapshot_published` notify, or targeted key drop after an approval |
| Database | Materialized views for latest rating, GAS and flags | `REFRESH MATERIALIZED VIEW CONCURRENTLY` on publish (needs a unique index; readers never blocked) |

### 13.2 Concurrency model
- **Stateless API replicas**: any replica can serve any request.
- **Async I/O end to end** (uvicorn + psycopg async pool): a request waiting on the DB holds no thread.
- **Single-flight on cache miss**: 500 simultaneous requests for the same cold key make one DB query.
- **Postgres MVCC**: readers never block writers. Publish and refresh run without locking readers out.
- **Cross-replica invalidation** with Postgres `LISTEN/NOTIFY`; no message broker needed until R2.
- **Connection budget**: pool of 10 per replica (R0); PgBouncer in R1 so thousands of clients share about 50 server connections.

### 13.3 Load protection

| Control | Setting |
|---|---|
| Edge rate limit | 100 req/s per IP, burst 200 |
| App rate limit (token bucket per subject) | reads 50/s, AI 5/min |
| Concurrency cap | 503 + `Retry-After` beyond the limit (load shedding instead of collapse) |
| Timeouts | request 5 s, DB statement 2 s, AI 15 s |
| Payload | max body 16 KB; list endpoints paginated with cursors (R1) |
| Degradation | AI down → drafting hidden, reads unaffected; DB down → cached reads keep serving until TTL |

### 13.4 Algorithms and complexity

N = all rows, C = coachees, G = goals, S = sessions, k = coachees per coach.

| Step | Method | Time | Space |
|---|---|---|---|
| Land files | streaming `COPY` into `raw.*` | O(N) | O(1) memory per row |
| Duplicate / orphan checks | hash sets of keys built in one pass, O(1) lookups | O(N) | O(N) |
| Latest rating per goal | index `(goal_id, session_date DESC)` → `DISTINCT ON` reads 1 row per goal | O(G log S) | O(G) |
| Stall check (last 3) | window `ROW_NUMBER() ≤ 3` over the same index | O(G log S) | O(G) |
| Commitments, last date per coachee | one grouped aggregate | O(S) | O(C) |
| GAS per coachee, share, splits | grouped aggregates over goals | O(G) | O(C) |
| Coach load | count active per coach | O(C) | O(coaches) |
| Caseload ranking | sort k coachees by severity | O(k log k) | O(k) |
| Full refresh on publish | all of the above | **O(N log N)** | O(N) |
| Cached read | hash lookup + ETag compare | **O(1)** | O(1) |
| Cache-miss read | index scans scoped by RLS | O(log N + result) | O(result) |
| Approval | update ≤ 5 level rows + drop the coachee's cache keys | O(1) | O(1) |

### 13.5 Capacity (planning figures, to be confirmed by k6)

| Scale | Coachees | Sessions | Approach |
|---|---|---|---|
| R0 sample | 22 (21 unique) | 245 | single replica, in-process cache |
| R1 pilot | 500 | about 20k | 2 replicas, PgBouncer, managed Postgres |
| R2 platform | 20k across tenants | about 1M | Redis response cache, read replica, incremental view refresh per tenant, partition `session` by tenant |

---

## 14. API (v1, OpenAPI generated)

| Method | Path | Roles | Notes |
|---|---|---|---|
| POST | `/v1/dev/token` | dev only (R0) | role switcher; disabled when `ENV=prod` |
| GET | `/v1/me` | all | role, subject, tenant, AI flags |
| GET | `/v1/coachees/{id}/pathway` | coachee self, coach, sponsor, partner | fields projected per role |
| GET | `/v1/coaches/{id}/caseload` | coach self, partner (no Restricted) | ranked, with flag reasons |
| GET | `/v1/portfolio` | partner | aggregates, splits, coach load, formula objects |
| GET | `/v1/data-issues?batch=` | coach, partner | paginated |
| POST | `/v1/goals/{id}/level-drafts` | coach | 404 if AI off |
| POST | `/v1/level-drafts/{id}/approve` · `/reject` | coach | idempotent via `Idempotency-Key` header |
| GET | `/healthz`, `/readyz`, `/metrics` | ops | readiness checks DB and snapshot |

Errors use `application/problem+json`: 400, 401, 403, 404, 409 (stale draft), 422, 429, 503.

---

## 15. Observability and operations

| Signal | What |
|---|---|
| Traces | Every request and AI call spans API → DB → provider, tagged with tenant and role (never content) |
| Metrics | RED per route (rate, errors, duration), cache hit ratio, DB pool wait, AI tokens / latency / outcome, issues per rule |
| Logs | JSON with trace id, no Restricted content (log scrubber test) |
| SLOs (R1) | 99.5% availability in business hours · p95 read < 200 ms · publish to visible < 5 min |
| Alerts (R1) | SLO burn rate, ingest batch rejected, AI breaker open, audit chain mismatch |
| Runbooks (R1) | rejected batch, AI provider outage, key rotation, restore from PITR |

---

## 16. Quality and delivery

### 16.1 Test strategy

| Level | Tool | Covers |
|---|---|---|
| Unit | pytest | domain rules, each data rule, severity |
| Property | Hypothesis | GAS always in −2..+2; share in 0..1; flags monotonic at boundaries |
| Golden | pytest | hand-computed GAS for 3 coachees; every planted error → expected action |
| Database / RLS | pytest + real Postgres | query as each role: Restricted rows = 0 for non-owners; `calc` not readable |
| API contract | Schemathesis on OpenAPI | no 500s, schema-valid responses |
| Leak test | pytest | sponsor and coachee payloads scanned for any Restricted key or value |
| AI | eval runner | schema pass rate, rubric pass rate, guard blocks |
| End to end | Playwright | role switch, caseload, approve flow |
| Load | k6 | NFR-1, NFR-2 |
| Security | bandit, pip-audit, npm audit, Trivy | CI gate |

### 16.2 CI/CD (GitHub Actions)
`lint (ruff, eslint) → typecheck (mypy, tsc) → unit + property → Postgres service → migrations → RLS + API tests → AI eval (mock provider; real provider on main) → build images → Trivy + SBOM → publish artifacts`. R1 adds deploy to staging, smoke tests and a manual promote to prod.

### 16.3 Engineering conventions
Trunk-based development with short-lived branches, conventional commits, forward-only reviewed migrations, full suite on every PR, ADRs in `docs/adr/` for key decisions (RLS over app-only checks, materialized views, LLM gateway).

---

## 17. Release plan

### R0 — interview MVP (built now, about 3 h with AI assistance)

| # | Block | Time |
|---|---|---|
| 1 | Inspect CSVs, fix the contract, list planted errors (**done**, 9.3.1–9.3.3) | 20 min |
| 2 | Compose stack, migrations (schemas, tables, RLS, views) | 30 min |
| 3 | Ingest: contract, rule registry, publish, refresh + tests | 35 min |
| 4 | API: dev token, policy, cached reads, ETag + RLS and leak tests | 35 min |
| 5 | Web: role switcher, pathway with sparkline, caseload, portfolio, issues | 35 min |
| 6 | LLM gateway: one provider + null provider, prompt v1, guards, draft/approve, 10-item eval | 25 min |
| 7 | k6 run, README, memo, AI log, data-issues log, demo | rest |

**Cut line, in order, if time runs out:** Playwright e2e → k6 → column encryption (keep the table split) → hash chain on audit (keep plain audit) → splits (FR-11). **Never cut:** must-have FRs, data rules, RLS and leak tests, the AI off-switch.

**Run (R0):**
```
cp .env.example .env
docker compose up --build        # http://localhost:8080
```

### 17.1 R0 as built (2026-12-16)

| Area | Built | Simplified or cut, and why |
|---|---|---|
| Services | db, ingest (one-shot), api, ai-gateway, web | PgBouncer (R1) |
| Ingest | Contract check, rules R1–R16, raw landing, lineage, one-transaction publish, same-files no-op | — |
| Scoring | GAS, share, F1–F5, severity as pure Python functions in `domain.py`, read through RLS | `calc` materialized views and `api` views not built: at 245 sessions the Python calculation is sub-millisecond, and pure functions are easier to test and to explain. RLS still filters every row because the app reads `core` tables as `app_user` |
| Cache | Per-identity response cache keyed by `snapshot_version`, ETag + 304 | `LISTEN/NOTIFY` replaced by reading `snapshot_version` per request (one indexed row) |
| Access | Dev token, API policy, RLS on every table, Restricted table with pgcrypto, leak tests | — |
| AI | ai-gateway service, null + OpenAI-compatible providers, input and output guards, 10-item eval, Draft → approve/reject with who and when, hash-chained audit. In-flight limit 4, single-flight + 256-entry cache, 1 retry, breaker (3 failures → 60 s open, 503), 5 drafts per coach per minute | Residency routing, token budget (R1). Approval is idempotent by draft state rather than an `Idempotency-Key` header |
| Ops | k6 load test, `/health` readiness, `/metrics`, JSON logs with an `access_denied` line per 403, 8 KB body cap, non-root containers with healthchecks, `DEV_LOGIN` switch, HTTP end-to-end check `e2e/smoke.py` | OpenTelemetry, read rate limits (the per-identity limit would throttle the load test's single tokens), Playwright browser e2e |

### R1 — pilot (one client, one region)
OIDC, PgBouncer, admin upload with dry run, residency routing, coachee AI disclosure, Arabic RTL, OTel collector + dashboards, SLOs and alerts, retention job, pen test.

### R2 — platform
Multi-region, Redis cache, read replicas, tenant partitioning, pre-session brief, GAS T-score, cohort analytics, HR-system import.

---

## 18. Risks, assumptions, open questions

| Type | Item | Response |
|---|---|---|
| Risk | Column names or formats differ from the brief | Resolved: contract fixed in 9.3.1; the contract check still rejects a changed file |
| Risk | Share at GAS ≥ 0 is 100% in the sample, so it shows no spread | Show the GAS distribution and flags next to it; say so in the memo |
| Risk | Production scope eats the 3-hour box | Release tags + cut line; R1/R2 are documented, not built |
| Risk | AI produces vague or unsafe levels | Schema + rubric guards, evals, human approval; logged as the AI-error entry |
| Risk | RLS misconfiguration | Dedicated RLS test suite run as each role in CI |
| Assumption | Sponsor identity is not in the data | One synthetic sponsor id per coachee (`SP-<coachee_id>`), noted in the README |
| Assumption | Session dates after `AS_OF` are errors | Rule R7 blocks them |
| Assumption | `22/09/2026` is DD/MM/YYYY | Day 22 > 12, so unambiguous; R6 corrects it |
| Assumption | A coachee with an unknown coach is blocked, not kept as unassigned | CE21 and its 18 rows are blocked via R3 + R16; confirm with White Spaces |
| Assumption | Coachee consent to AI-assisted goal drafting is covered by the coaching agreement | R1 adds explicit consent capture |
| Open | Should F1 count from the last session of any goal, or per goal? | Chosen: any goal (one session covers all goals); confirm with White Spaces |
| Open | Retention period for private notes per client contract | Default 12 months after the engagement ends |

---

## 19. Appendix

### 19.1 Glossary
**GAS** Goal Attainment Scaling · **RLS** row-level security · **CQRS** separate read and write models · **ETag** content fingerprint for HTTP caching · **PITR** point-in-time recovery · **OIDC** OpenID Connect · **PDPL** Personal Data Protection Law (UAE, KSA) · **ICF** International Coaching Federation · **SLO** service level objective.

### 19.2 Traceability to the brief

| Brief must-have | FR | Test |
|---|---|---|
| Load 4 CSVs, no hand edits | FR-1, FR-2 | contract test |
| Pathway view | FR-14 | e2e |
| GAS score + share + formula on screen | FR-7, FR-8 | golden + property |
| Caseload flags (5) | FR-9, FR-10 | boundary tests |
| Role switch, sponsor never sees private note | FR-13, FR-15 | RLS + leak tests |
| Escalation coach-only, AI never reads it | FR-16, FR-23 | leak + AI guard tests |
| Data checks list bad rows | FR-3, FR-4 | planted-error test |
| One AI switch, AI in one place, Draft + approver | FR-19, FR-20, FR-22 | AI-off test, audit test |
