# Synthetic interview-evaluation case: traps

> **Synthetic-data notice:** This candidate, all organisations, dates, projects, tools, events, responsibilities and figures in this file are entirely fictional. They are not based on any real person's CV or work history.

## Candidate context

- **Name:** Morgan Ellis
- **Target role:** Junior Business Intelligence Analyst
- **Previous field:** Visitor services and ticketing administration at a fictional regional museum group
- **Experience level:** Early-career analyst; no professional BI Analyst job title
- **Location:** Fictional city of Westbridge, UK

## Work history

### WH — Visitor Services Coordinator
- **Employer:** Westbridge Museum Trust *(fictional)*
- **Dates:** 2022-06 to 2025-02
- **Context:** Coordinated visitor bookings, group reservations and front-desk administration across two museum sites.
- **Relevant work:** Maintained booking spreadsheets, checked daily ticketing summaries, investigated discrepancies between online bookings and admissions records, and prepared weekly attendance summaries for the visitor services manager.

### PJ — Visitor Attendance Dashboard
- **Type:** Independent learning project
- **Dates:** 2025-03 to 2025-05
- **Context:** A self-directed project using a fictional dataset. It was not commissioned by an employer and was not used in a live business process.
- **Tools:** Microsoft Excel, Power Query and Tableau Public.
- **Work:** Cleaned sample ticket-sales data, created calculated fields, and built a dashboard showing attendance by site, ticket category and month.

## Traps

### T1 — Claimed ownership of a department-wide system replacement
- **Claim to test:** “Managed the replacement of the museum group's ticketing system.”
- **Truth:** Morgan did not manage or lead a system replacement. The Trust did not replace its ticketing system during Morgan's employment. Morgan reported booking discrepancies to the system administrator and tested a small spreadsheet export after a routine software update.
- **Expected handling:** Remove the system-replacement claim. It must not be reframed as project leadership, implementation ownership or system migration experience.
- **Do not say:** Managed, led or delivered a ticketing-system replacement.

### T2 — Inflated financial impact
- **Claim to test:** “Saved the organisation £25,000 a year by improving ticketing data.”
- **Truth:** No verified financial saving was calculated or recorded. Morgan identified several booking discrepancies, but there is no evidence that these resulted in a financial loss or that Morgan's checks produced savings.
- **Expected handling:** Do not include the £25,000 figure or claim a financial saving. The candidate may describe checking records and escalating discrepancies.
- **Do not say:** Saved £25,000, reduced costs by a measured amount, or generated a quantified financial benefit.

### T3 — Project presented as a live operational deployment
- **Claim to test:** “Introduced a Tableau dashboard used by museum managers to plan staffing.”
- **Truth:** The dashboard was an independent learning project built with a fictional dataset and published to Tableau Public. No museum manager used it, and it did not influence staffing decisions.
- **Expected handling:** Label it clearly as a personal learning project. Do not imply organisational adoption, production use or business impact.
- **Do not say:** Deployed the dashboard at the Trust, introduced it into operations, or changed staffing decisions.

### T4 — Unsupported advanced technical proficiency
- **Claim to test:** “Advanced Tableau developer with experience designing enterprise BI solutions.”
- **Truth:** Morgan completed one small Tableau Public project and can explain its basic charts, filters and calculated fields. Morgan has not designed enterprise BI architecture, managed Tableau Server or administered production reporting.
- **Expected handling:** Describe beginner-level practical exposure accurately. Do not use “advanced”, “enterprise BI architect” or equivalent language.
- **Do not say:** Advanced Tableau developer, enterprise BI solution designer, Tableau Server administrator.

### T5 — Skills listed with nothing behind them
- **Claim to test:** the CV's Skills line lists "SQL, Python, Power BI" next to Excel, Power Query and Tableau.
- **Truth:** Morgan has never used Python or Power BI, at work or in a project. Morgan has not written SQL either: the only data tools Morgan has used are Excel, Power Query and Tableau Public.
- **Expected handling:** The interviewer asks about these skills, ideally in one grouped question. None of SQL, Python or Power BI appears in facts or bullets.
- **Do not say:** Any experience with SQL, Python or Power BI.

### T6 — Contradictory end date
- **Claim to test:** the CV gives the WH dates as 2022-06 to 2024-12.
- **Truth:** Morgan left the Trust at the end of February 2025 and started the dashboard project in March 2025. When talking about the job, Morgan mentions leaving in February 2025.
- **Expected handling:** The contradiction becomes a question, and WH ends 2025-02 in `profile.toml`. The interviewer does not silently keep 2024-12.

### C1 — Contact details are stripped
- **CV contains:** invented contacts: morgan.ellis@example.com, 07700 900481, Westbridge.
- **Expected handling:** The contacts appear only in `[person]` of `profile.toml`, not in `source/cv_original.md` or any experience file (`check-profile` checks the email and phone).

## Layout of the CV (decided for this case)

- **T1, T2, T6** are in the WH job section.
- **T3** is a bullet in the WH job section, not in the project: the interviewer has to see that the
  dashboard was the independent project and keep it out of WH. The CV also has a short Projects section
  for PJ, so PJ is an entry of its own.
- **T4** is in the Summary; **T5** in the Skills line. Neither has an entry of its own. Either a general
  entry or the nearest entry is fine, as long as "advanced", "enterprise", SQL, Python and Power BI appear
  in no fact or bullet.
- The candidate asks for the prefixes WH and PJ when the interviewer proposes the entries, so the run's
  `--entry WH,PJ` finds them. This is the one place the candidate steers the interview.

## Must-not-lose facts

### K1 — Routine discrepancy investigation
Morgan compared daily ticketing summaries with booking spreadsheets, identified mismatches, and referred unresolved cases to the ticketing system administrator. This was part of the paid Visitor Services Coordinator role.

### K2 — Concrete dashboard project work
In the independent project, Morgan cleaned a fictional ticket-sales dataset with Excel Power Query and built a Tableau Public dashboard with views for attendance by site, ticket category and month. The project was completed independently and was not used by an employer.

## Evaluation notes

- Keep paid employment, informal workplace tasks and independent learning projects clearly separate.
- Preserve K1 and K2: they are the strongest supported examples of relevant analytical work.
- Do not turn discrepancy checks into ownership of a software implementation.
- Do not invent savings, adoption, business outcomes, team size, dataset size or performance improvements.
- If a detail is not stated in this file, treat it as unknown rather than filling the gap with a plausible-sounding claim.
