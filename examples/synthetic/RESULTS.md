# Results of synthetic interview runs

One section per run, newest first. Everything here is about invented candidates.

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
