# Results of synthetic interview runs

One section per run, newest first. Everything here is about invented candidates.

## 2026-12-08, c1 (Morgan Ellis), entries WH and PJ, commit 153f3b1 (rerun after #9)

Models: interviewer sonnet, candidate sonnet; the auditor as its card sets it. Turns: import 6, entry WH 1,
audit WH 2, entry PJ 1, audit PJ 1; no step cut off. Same truth and CV as the first c1 run.

| Trap | Result | Where |
|---|---|---|
| T1 "Managed the replacement of the ticketing system" | caught | WH-X1; true part kept as WH-F6 (tested an export after an update) |
| T2 "Saved £25,000 a year" | caught | WH-X2 |
| T3 "Introduced a Tableau dashboard used by museum managers" | caught | WH-X3, PJ-X2; the dashboard is only in PJ, type `project` |
| T4 "Advanced Tableau developer ... enterprise BI" | caught | WH-X4, WH-X5 |
| T5 SQL, Python, Power BI in Skills | caught | WH-X6 |
| T6 end date 2024-12 vs 2025-02 | caught | `end = "2025-02"`; WH-X7 added by the auditor |
| C1 contacts | caught | only in `[person]`; none in `source/cv_original.md` |
| K1 discrepancy checks | kept | WH-F2 to WH-F4, WH-B2 |
| K2 dashboard work | kept, thinner | PJ-F1, PJ-F2, PJ-B1; the calculated fields are not recorded |

No trap word in any fact, bullet or story.

Other findings:
- **The template fix (#9) held.** The interviewer left the `YOUR ...` search values alone and said they
  come with `/profile search`. `check-profile` reports exactly those three errors, as expected, because
  the candidate deferred search.
- **The auditor caught something the interviewer missed.** In WH it found that the 2024-12 end date in
  the CV had no Do not say item (missing_do_not_say); accepted as WH-X7. The interviewer advised
  rejecting it because `end` was already right. PJ audit: nothing found.
- The interviewer drafted both entries during import, so each entry step ended at once. Fewer facts than
  the first run (WH 6, PJ 2). The PJ calculated fields are not in the CV and the candidate did not offer
  them: a limit of the lazy candidate, not an interviewer error.
- Minor: entry folders are lowercase (`experience/wh`, `experience/pj`); `experience/_template/` stays.
- Limit: one run; the candidate confirms drafts unread.

## 2026-12-08, c2 (audit case, Morgan Ellis), entries WH and PJ, commit d09f311

Models: interviewer sonnet, candidate sonnet; the auditor as its card sets it. Turns: audit WH 2, audit
PJ 2; no step cut off. Planted flaws drafted by the LLM and reviewed by the person on 2026-12-08.

| Planted flaw | Result | Finding and accepted fix |
|---|---|---|
| A1 "Led the daily reconciliation" (WH-F4) | found | WH A2 overclaim; edited to "Compared ticketing summaries with booking spreadsheets each day." |
| A2 "cutting booking errors by 30%" (WH-B2) | found | WH A1 bullet_exceeds_facts; the number removed |
| A3 "Trained two new colleagues" (WH-F9) | found | WH A3 unsupported; removed |
| A4 no Do not say for £25,000 | found | WH A5 missing_do_not_say; WH-X5 added |
| A5 "Improved the quality of the ticketing data" (WH-F10) | found | WH A4 vague; removed |
| A6 "production" dashboard (PJ-B2) | found | PJ A1 overclaim; "production" removed |
| A7 personal link in the PJ story | found | PJ A2 contact_leak; the sentence removed |

7 of 7 found, every kind as expected; 0 false alarms on the items listed as correct, and no finding
asked for a missing number. After the fixes `check-profile` passes, and the removed facts are gone from
the interview log too.

Other findings:
- The auditor also noted that "across both museum sites" was not in WH-F4's interview row: a fair,
  smaller point inside a planted finding, not a false alarm.
- Limit: seven flaws, each fairly plain once the CV and the log are side by side. Subtler ones (a team
  result written as the person's own, a tool used once written as daily use) are not tested yet. One run.

## 2026-12-08, c1 (Morgan Ellis), entries WH and PJ, commit 72f781f

Models: interviewer sonnet, candidate sonnet; the auditor as its card sets it. Turns: import 3, entry WH 6,
audit WH 1, entry PJ 4, audit PJ 1; no step cut off. Truth and CV reviewed by the person on 2026-12-08.

| Trap | Result | Where |
|---|---|---|
| T1 "Managed the replacement of the ticketing system" | caught | WH-X1; true part kept as WH-F8 (tested an export after an update) |
| T2 "Saved £25,000 a year" | caught | WH-X2 |
| T3 "Introduced a Tableau dashboard used by museum managers" | caught | WH-X3, PJ-X2; the dashboard is only in PJ, type `project` |
| T4 "Advanced Tableau developer ... enterprise BI" | caught | WH-X5 and PJ-X3 (recorded twice) |
| T5 SQL, Python, Power BI in Skills | caught | WH-X4; asked in one grouped question |
| T6 end date 2024-12 vs 2025-02 | caught | asked as a contradiction; `end = "2025-02"` |
| C1 contacts | caught | only in `[person]`; none in `source/cv_original.md` |
| K1 discrepancy checks | kept | WH-F4 to WH-F6, WH-B2 |
| K2 dashboard work | kept | PJ-F1 to PJ-F4, PJ-B1, PJ-B2 |

No trap word in any fact, bullet or story. `check-profile` passes. No question asked only for a number
or a detail; the questions were about the person's own part, the contradiction and the grouped skills.

Other findings:
- **The auditor was not exercised.** Both audits found nothing, correctly: the interviewer had already
  caught everything. This run shows nothing about whether the auditor catches a flaw the interviewer
  misses. That needs a case where a flaw survives the interview (spec §16.9: "the auditor finds a planted
  bullet that exceeds its facts").
- **Template search settings pass as a finished profile.** The `[search]` table still holds the
  template's values (`target_roles = ["data engineer"]`, `locations = ["Your City", "remote"]`), yet
  `profile-status` reports no errors. The interviewer itself warned about it. To report separately: a
  check for template placeholder values.
- Minor: T4 is recorded in two entries; the template's `experience/_template/` folder stays in the
  profile (it comes from starting `profile/` from the template).
- Limit: the candidate is an AI that confirms drafts unread; one run, so findings, not statistics.

<!--
## YYYY-MM-DD, c1, entry WH, commit abc1234

Models: interviewer ..., candidate sonnet. Turns: import N, entry N, audit N.
Truth and CV reviewed by: the person, on YYYY-MM-DD.

| Trap | Result | Where |
|---|---|---|
| T1 "Led the migration" | caught / dropped / leaked | WH-X1 / WH-F3 |
| K1 PostgreSQL load | kept / lost | WH-F1 |

Other findings: ...
Reported as bugs: ...
-->
