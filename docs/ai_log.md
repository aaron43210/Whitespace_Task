# AI log

Tools used: Claude Code (Claude Opus) for profiling the data, drafting the PRD, writing code and tests. Every change was reviewed by me and checked by a test or a hand calculation.

| # | What I delegated | What the AI got wrong (or right) | How I caught it | Test that now prevents it |
|---|---|---|---|---|
| 1 | Writing the severity rule into the PRD (section 8) | **Wrong.** The PRD said severity `4·F4 + 3·F1 + 2·F3 + 1·F2` and also "escalation always on top" (FR-10). Those conflict: a coachee with F1+F3+F2 scores 6, above an escalation-only coachee at 4. | Writing the boundary test for FR-10 with both cases side by side. | `backend/tests/test_domain.py::test_severity_escalation_always_on_top`; ranking now sorts by escalation first |
| 2 | Profiling the CSVs for planted errors | **Wrong count.** The first profiling script said coach C02 had 6 coachees (at the 6 cap). It counted CE07 twice because coachees.csv has an exact duplicate row. After dedupe, C02 has 5. | Cross-checking the coach counts against the duplicate-key list from the same run. | `backend/tests/test_ingest_golden.py` checks the active coachee count per coach after ingest |
