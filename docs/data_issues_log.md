# Data issues log

Generated from `ops.data_issue` for batch 1 (as of 2026-12-10, loaded 2026-12-15 18:35 UTC).
Row = file line number (header = line 1). Source files are never edited.

- **block** (not used anywhere): 24
- **flag** (used, and marked in the views): 2
- **correct** (fixed, with the note below): 3

| # | File : row | Key | Column | Bad value | Rule | Action | How the tool handles it |
|---|---|---|---|---|---|---|---|
| 1 | coachees.csv : 22 | CE21 | coach_id | `C05` | R3 | block | C05 not found in coaches.csv |
| 2 | coachees.csv : 23 | CE07 | coachee_id | `CE07` | R1 | correct | exact duplicate of line 8; copy dropped |
| 3 | goals.csv : 6 | G005 | baseline_rating | (empty) | R4b | flag | baseline missing; goal kept, latest rating comes from sessions |
| 4 | goals.csv : 51 | G050 | coachee_id | `CE99` | R3 | block | CE99 not found in coachees.csv |
| 5 | sessions.csv : 15 | S0014 | escalation_flag | `yes` | R12 | correct | 'yes' read as Y |
| 6 | sessions.csv : 24 | S0023 | gas_rating | `3` | R4a | block | rating must be an integer in -2..+2 |
| 7 | sessions.csv : 59 | S0058 | gas_rating | (empty) | R4a | block | rating must be an integer in -2..+2 |
| 8 | sessions.csv : 93 | S0092 | commitments_kept | `5` | R5 | block | kept 5 > made 3 |
| 9 | sessions.csv : 126 | S0125 | session_date | `2026-12-18` | R7 | block | after AS_OF 2026-12-10 |
| 10 | sessions.csv : 162 | S0161 | session_date | `2026-06-26` | R8 | flag | outside engagement 2026-07-06 to 2027-04-02 |
| 11 | sessions.csv : 213 | S0212 | session_date | `22/09/2026` | R6 | correct | DD/MM/YYYY corrected to 2026-09-22 |
| 12 | goals.csv : 48 | G047 | coachee_id | `CE21` | R16 | block | parent CE21 is blocked (see its own issue) |
| 13 | goals.csv : 49 | G048 | coachee_id | `CE21` | R16 | block | parent CE21 is blocked (see its own issue) |
| 14 | goals.csv : 50 | G049 | coachee_id | `CE21` | R16 | block | parent CE21 is blocked (see its own issue) |
| 15 | sessions.csv : 232 | S0231 | goal_id | `G047` | R16 | block | parent G047 is blocked (see its own issue) |
| 16 | sessions.csv : 233 | S0232 | goal_id | `G047` | R16 | block | parent G047 is blocked (see its own issue) |
| 17 | sessions.csv : 234 | S0233 | goal_id | `G047` | R16 | block | parent G047 is blocked (see its own issue) |
| 18 | sessions.csv : 235 | S0234 | goal_id | `G047` | R16 | block | parent G047 is blocked (see its own issue) |
| 19 | sessions.csv : 236 | S0235 | goal_id | `G047` | R16 | block | parent G047 is blocked (see its own issue) |
| 20 | sessions.csv : 237 | S0236 | goal_id | `G048` | R16 | block | parent G048 is blocked (see its own issue) |
| 21 | sessions.csv : 238 | S0237 | goal_id | `G048` | R16 | block | parent G048 is blocked (see its own issue) |
| 22 | sessions.csv : 239 | S0238 | goal_id | `G048` | R16 | block | parent G048 is blocked (see its own issue) |
| 23 | sessions.csv : 240 | S0239 | goal_id | `G048` | R16 | block | parent G048 is blocked (see its own issue) |
| 24 | sessions.csv : 241 | S0240 | goal_id | `G048` | R16 | block | parent G048 is blocked (see its own issue) |
| 25 | sessions.csv : 242 | S0241 | goal_id | `G049` | R16 | block | parent G049 is blocked (see its own issue) |
| 26 | sessions.csv : 243 | S0242 | goal_id | `G049` | R16 | block | parent G049 is blocked (see its own issue) |
| 27 | sessions.csv : 244 | S0243 | goal_id | `G049` | R16 | block | parent G049 is blocked (see its own issue) |
| 28 | sessions.csv : 245 | S0244 | goal_id | `G049` | R16 | block | parent G049 is blocked (see its own issue) |
| 29 | sessions.csv : 246 | S0245 | goal_id | `G049` | R16 | block | parent G049 is blocked (see its own issue) |
