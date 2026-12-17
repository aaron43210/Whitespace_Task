# Memo: Tool A, the 1:1 coaching pathway tracker

To: White Spaces partners · From: Aaron R · Data as of 10 Dec 2026

## The answer

All 20 scored coachees are at or above their expected GAS outcome (20 / 20 = 100%). That figure does not tell coaches where to act. The tool also flags 6 coachees and 1 coach who need attention this week. Two of the 6 flags are wellbeing escalations.

## What the tool does

- Reads the four coaching CSVs as they are. Every bad row is listed with the action taken, and no bad row is used without a note.
- Shows each coachee their goals, the five GAS levels, their baseline, their latest rating and their trend.
- Ranks each coach's caseload. Escalations come first, followed by missed sessions, low follow-through and stalled goals. Each flag shows the numbers behind it.
- Sponsors see goals and progress only. The database itself withholds private coach notes and escalations from them, so a bug in the screens cannot show them. Tests check this.
- AI is optional and can be switched off. When it is on, it suggests the five GAS levels for a goal. A coach must approve the levels, and the tool records who approved them and when. The AI never sees notes or escalations.

## What the data shows

| Who | Why they need attention |
|---|---|
| CE02 (coach C01), CE17 (coach C04) | Escalation: refer under the wellbeing protocol |
| CE05, CE12 | No session in 40 days |
| CE14 | Kept 5 of 35 commitments (14%) |
| CE08 | No rating change over the last 3 sessions |
| Coach C04 | 6 active coachees against a maximum of 4 |

The files contained 29 data issues. The tool excluded 24 rows, fixed 3 and kept 2 with a warning. The largest is coachee CE21, whose coach (C05) does not exist, so CE21's goals and sessions are excluded until that is confirmed.

## Top 3 risks

1. **The headline metric does not distinguish between coachees.** At 100%, the share at GAS ≥ 0 cannot show who is doing better or worse. Read the flags and the GAS distribution alongside it.
2. **Sign-in is a demo role switcher.** Anyone who can reach the tool can choose any role. Turn it off and connect company sign-in before real client data is loaded.
3. **The data quality depends on the source sheets.** 29 issues in 4 small files suggests the spreadsheets need an owner and a template.

## Next build

1. Company sign-in (OIDC) for one pilot client, with data hosted in-country (UAE or KSA).
2. A pre-session brief for coaches, built from the flags.
3. An Arabic right-to-left view.
