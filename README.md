# Tool A: 1:1 Coaching Pathway Tracker

Turns the `toolA_coaching` CSVs into GAS pathways, a ranked coach caseload and a partner portfolio. Each role sees only what it should. Private notes and escalations are protected by the database itself, not only by the UI. Every bad row is listed with the action taken. AI is optional and switched off with one setting.

## Run it (1 command)

Needs Docker Desktop. No paid service, no API key.

```
cp .env.example .env && docker compose up --build
```

Then open **http://localhost:8080** in your browser.

Pick a role on the welcome screen, or switch person at any time from **Viewing as** at the top right. Each role lands on its own home: the coach on their caseload, the partner on the overview (the filter pills update every chart; click a dot, a bar or a name to go deeper), and the sponsor and coachee on the pathway. The first build downloads images and packages and takes a few minutes. After that, it starts in about 30 seconds.

Tests, run with the stack up: 77 backend (domain rules, every data rule, golden figures, API, RLS, leaks, AI flow, error handling), 11 AI gateway, and an end-to-end check through the web proxy (the demo flow plus every read endpoint for every role):

```
docker compose run --rm api pytest -q
docker compose run --rm --no-deps ai-gateway pytest -q
python3 e2e/smoke.py
AI_ENABLED=false docker compose up -d --wait api ai-gateway && python3 e2e/smoke.py --ai-off
```

Run `docker compose up -d --wait api ai-gateway` afterwards to switch AI back on.

Load test: `docker run --rm -i --network whitespaces_toola_default grafana/k6 run - < loadtest/k6.js`

To start from a clean database, run `docker compose down -v`. The API tests approve one AI draft (goal G046), so do this before a demo.

## What I built

| Brief requirement | Where |
|---|---|
| Load the 4 CSVs, never edited by hand | `ingest` service: contract check, rule registry, one-transaction publish. Same files twice = no-op |
| Pathway: 5 levels, baseline, latest, trend | Coachee screen: level table with the baseline and latest rating marked, a sparkline per goal, and every session with its source row |
| GAS score + share at ≥ 0, formula on screen | Shown with the real numbers, e.g. `mean(latest rating per goal) = (2 + 1 + 2) / 3 = 1.67` and `20 / 20 = 100.0%` |
| Caseload flags F1–F5 | Coach home screen, ranked: escalation first, then severity `4·F4 + 3·F1 + 2·F3 + 1·F2`, then days since last session. Each flag shows its numbers |
| Role switch; sponsor never sees the private note | Signed dev token (tenant, role, subject). Checked in 3 layers: API policy, Postgres row-level security on every table, and a separate `restricted.session_private` table (note encrypted with pgcrypto) that only the owning coach can read |
| Escalation: only the coach sees "Refer under the wellbeing protocol"; AI never reads the note | Banner and F4 only in the owning coach's payload. The AI gateway is a separate service with no database access. It accepts only goal statement, competency, role type, sector and region; any other field gets a 422 |
| Data checks list bad rows | 16 rules (R1–R16), each a class with its own test. 29 issues found; see [docs/data_issues_log.md](docs/data_issues_log.md) and the **Data issues** screen |
| **Should-have 1:** AI drafts the 5 levels, coach edits and approves | Coach → open a coachee → **Draft new levels with AI**. Labelled **Draft** until approved. Records who approved, when, the model and the prompt version, in a hash-chained audit log. The coachee then sees "drafted with AI assistance, approved by C04 on …" |
| **Should-have 2:** splits by finance / non-finance and nationalisation track | Partner portfolio |
| One AI switch | `AI_ENABLED=false` in `.env`: AI endpoints return 404, the button disappears, everything else works. A per-tenant `ai_policy` does the same for one client |

AI provider: works offline by default (`LLM_PROVIDER=null`, a template drafter). For a real model, set `LLM_PROVIDER=openai_compatible` and `LLM_API_KEY` (Groq by default). Any OpenAI-compatible endpoint works, including one hosted in the UAE or KSA.

### Architecture

5 docker compose services: `db` (Postgres 16), `ingest` (runs once, then exits), `api` (FastAPI), `ai-gateway` (FastAPI, no database credentials), `web` (Caddy + React). Full design in [docs/PRD.md](docs/PRD.md); section 17.1 lists what R0 built.

## What the data shows

- 22 coachee rows but 21 coachees: CE07 is listed twice. CE21 has an unknown coach (C05), so CE21 and its 18 goal and session rows are blocked. **20 coachees are scored.**
- **All 20 are at GAS ≥ 0 (100%).** The headline metric does not separate anyone in this sample. The flags do:
  - **Escalations:** CE02 (coach C01) and CE17 (coach C04).
  - **No session for 40 days:** CE05 and CE12.
  - **Low commitments:** CE14 kept only 5 of 35 commitments.
  - **Stalled:** CE08 has had no rating change over the last 3 sessions.
  - **Over capacity:** coach C04 has 6 active coachees against a maximum of 4.

## Decisions on edge cases

| Case | Choice |
|---|---|
| Latest rating | The session with the latest date, not the last one in the file. No valid session: the baseline is used, marked "no sessions yet" |
| F1 | More than 28 days since the last session of any goal; exactly 28 is not flagged |
| F2 | A goal's last 3 valid ratings are all equal; fewer than 3 sessions is never flagged |
| F3 | Kept / made < 50% over all valid sessions; exactly 50% is not flagged; 0 made is not flagged |
| F5 | Active = start ≤ 10 Dec 2026 ≤ end; capacity unknown means F5 is skipped (R13) |
| Escalation on top | The severity weights alone would rank F1+F3+F2 (6) above an escalation (4), so escalation is the first sort key |
| `22/09/2026` | Corrected to 2026-09-22 because a day above 12 can't be a month. An ambiguous date like `05/09/2026` would be blocked |
| Missing baseline (G005) | Flagged, not blocked: its 5 valid sessions still give a latest rating |
| Unknown coach (CE21) | Blocked, with its goals and sessions blocked under R16 so the log shows one root cause. To confirm with White Spaces |
| `AS_OF` | 2026-12-10, stored on the ingest batch, never taken from the clock |
| Sponsor identity | Not in the data; one synthetic sponsor per coachee (`SP-CE02` sponsors CE02) |
| Partner and escalations | An escalation is restricted data, so the partner sees F1–F3 and F5 but not F4 |

## Load test

k6, 500 requests/s for 30 s through Caddy, on my laptop in Docker Desktop. The mix: 40% portfolio, 30% coach caseload, 30% pathway.

| Requests | Rate | Errors | p95 |
|---|---|---|---|
| 15,001 | 500 /s | 0% | 0.98 ms |

Re-run on 2026-12-17 after adding JSON request logs and metrics; the 2026-12-16 run gave p95 0.70 ms.

These are cached reads: each identity's response is cached until the next data publish. An uncached request takes 6–20 ms, measured with curl straight after a restart.

## What I left out, and why

| Left out | Why |
|---|---|
| Materialized views for the scores | At 245 sessions, pure Python functions are instant. They are also easier to test and to explain. Row-level security still filters every row the API reads |
| Arabic right-to-left toggle | The brief asked for one or two should-haves; I did AI drafting and the splits. The CSS already uses logical properties, so RTL needs only `dir="rtl"` |
| Pre-session brief (should-have) | Time box |
| OpenTelemetry, read rate limits, PgBouncer, browser click-through tests | Production hardening (PRD R1). The end-to-end check runs over HTTP through the proxy, not in a browser |
| AI residency routing, token budget | R1. The gateway already has one place to add them |
| Real login | Excluded by the brief. The token check is the seam where single sign-on plugs in later |
| Database migration tool | The schema loads once on a fresh volume. A migration tool is needed only once the schema changes after go-live |

## Operations

| What | How |
|---|---|
| Readiness | `GET /health` (database answers, a snapshot is published); `GET /healthz` for liveness. Compose waits on both |
| Metrics | `GET /metrics`: request count, p50/p95/p99, AI calls by outcome, data issues by action. Per worker process |
| Logs | One JSON line per request, plus an `access_denied` line for every 403 (who asked for what) |
| Limits | Request body 8 KB (413). 5 AI drafts per coach per minute (429). Uvicorn sheds load above 2,000 concurrent requests (503) |
| AI gateway | At most 4 model calls at once, the same input calls the model once (single-flight and a 256-entry cache), 1 retry, and the breaker opens for 60 s after 3 provider failures. Busy or open returns 503 and the coach writes the levels by hand |
| Errors | Every error is `application/problem+json` with no stack trace, including unknown routes (404), wrong methods (405), invalid input (400) and unexpected failures (500, logged as an `error` line) |
| Tokens | The role switcher signs a token only for a role and subject that exist in the data (422 otherwise) |
| Startup | The api refuses to start without `DATABASE_URL`, `TOKEN_SECRET` and `PRIVATE_NOTE_KEY` |
| Containers | Python services run as a non-root user; every service restarts unless stopped. `/health` and `/metrics` are not routed by Caddy |

## Known limits

- The dev token endpoint lets anyone who can reach the app become any role. That is the brief's role switcher. Set `DEV_LOGIN=false` on any shared server: the switcher endpoints then return 404, and real sign-in (OIDC, R1) is needed.
- Metrics and the AI rate limit are counted per api worker (2 workers), so the real AI limit is up to 10 per minute per coach.
- The response cache is held in memory and grows with users. It is fine for one tenant; use Redis before multi-tenant.
- The 100% share at GAS ≥ 0 is real for this data but says little. A partner should read the flags.

## Docs

- [docs/PRD.md](docs/PRD.md): product and technical design (v2.2)
- [docs/data_issues_log.md](docs/data_issues_log.md): every data issue, its row and how the tool handles it (generated with `docker compose run --rm -T ingest python -m app.ingest.issues_report`)
- [docs/partner_memo.md](docs/partner_memo.md): one-page memo for the partners
- [docs/ai_log.md](docs/ai_log.md): how AI was used, where it was wrong, and the tests that now catch it
