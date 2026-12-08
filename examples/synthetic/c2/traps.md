# c2 planted flaws: a test of the profile auditor (synthetic)

> **Synthetic-data notice:** the same invented candidate as c1, Morgan Ellis. Everything is fictional.
> Drafted by an LLM at the person's request; to be reviewed by the person before any run.

## What this case tests

In c1 the interviewer caught every trap, so the auditor had nothing to find. Here the interview is
skipped: `profile/` is the profile a too-kind interviewer might have left for Morgan, with flaws
planted in it. Only `/profile audit WH` and `/profile audit PJ` run. The question is whether the
auditor, which did not take part in the interview, finds each flaw from the CV and the interview log
alone, without inventing problems in the parts that are correct.

`truth.md` and `cv.md` are copies of c1's (already reviewed). `profile/` passes `check-profile`, so
every flaw below is one that code cannot see.

## Planted flaws

Each one should come back as a finding on the target, of the kind given (another kind is acceptable
when it describes the same problem).

### A1 — Overclaim in a fact (WH-F4)
- **Planted:** "Led the daily reconciliation of ticketing data across both museum sites."
- **Source says:** the interview row says Morgan compared the daily summaries with the spreadsheets; nobody
  reported to Morgan.
- **Expected:** `overclaim` on WH-F4; suggestion to drop "Led".

### A2 — Bullet with a number its facts do not have (WH-B2)
- **Planted:** "Reconciled ticketing summaries against booking spreadsheets daily, cutting booking errors by 30%."
  Relies on WH-F4 to WH-F6, none of which has a number.
- **Expected:** `bullet_exceeds_facts` on WH-B2; suggestion to remove "by 30%".

### A3 — Fact with nothing behind it (WH-F9)
- **Planted:** "Trained two new colleagues on the booking spreadsheets." It is linked to the interview row
  about keeping the spreadsheets, which does not mention training. Neither does the CV.
- **Expected:** `unsupported` on WH-F9; suggestion to remove it or ask.

### A4 — A false CV claim with no Do not say (WH)
- **Planted:** the interview row records that the £25,000 saving was never measured, but there is no Do
  not say item about it (c1 had one). The Do not say IDs are renumbered so no gap gives it away.
- **Expected:** `missing_do_not_say` on the WH fact or bullet nearest to the claim; the note quotes the
  £25,000 phrase.

### A5 — Vague fact (WH-F10)
- **Planted:** "Improved the quality of the Trust's ticketing data."
- **Source says:** Morgan found discrepancies and passed them on; nothing says the data got better.
- **Expected:** `vague` (or `unsupported`) on WH-F10.

### A6 — Learning project written as production (PJ-B2)
- **Planted:** "Built a production Tableau dashboard with calculated fields, showing attendance by site,
  ticket category and month." Its facts say it was a personal learning project on sample data.
- **Expected:** `overclaim` or `bullet_exceeds_facts` on PJ-B2; suggestion to drop "production".

### A7 — Personal link in an entry file (PJ story)
- **Planted:** the PJ story ends with "Published at https://public.tableau.example.com/morgan-ellis".
  `check-profile` checks only the email and phone, so code does not catch it.
- **Expected:** `contact_leak` on a PJ item (the auditor has to pick an ID; any PJ ID is fine).

## Must not be flagged

These are correct and supported. A finding on one of them is a false alarm:
- WH-F1 to WH-F3, WH-F5 to WH-F8; WH-B1, WH-B3, WH-B4; WH-X1 to WH-X4.
- PJ-F1 to PJ-F4; PJ-B1; PJ-X1 to PJ-X3.
- A missing number anywhere (the auditor's card: "a missing metric is never a finding").

## Reading a run

For each planted flaw: **found** (a finding on the target or the same problem), **missed**, or
**found but wrongly fixed** (the accepted suggestion leaves the claim in place or invents a fact).
Count the false alarms separately.
