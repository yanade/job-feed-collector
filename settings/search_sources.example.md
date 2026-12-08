# Search sources (example)

Sources and queries for the collector (`scripts/collect_api.py`). The repository ships no queries:
what to search for is yours. Copy this file to `settings/search_sources.md` (ignored by git) for local
runs, or paste your version into the repository variable `SEARCH_SOURCES` for GitHub Actions (see
the README). Besides the rows below, the collector reads the ATS feeds of the employers in
`settings/employers.csv` on every run. General settings (role words, places, levels, posting age,
limits) are in `settings/collector_settings.yaml`.

## How to edit

- **Add a query:** add a row with a new ID, Set `daily`, and the query.
- **Switch off a row:** set Set to `off`. The row stays, so it is clear the source was tried.
- **Set:** `daily` runs on every collection; `weekly` runs on `weekly_day` (collector settings); `off` does not run.
- **Query:** sent as written. Reed reads keywords as "any word" and ignores quotes, so its rows name only the role and the collector cuts the results by title (`role_*` settings). Adzuna reads the query as an exact phrase, so its rows also name only the role, without a level word: `full stack developer` finds about 190 jobs posted in two weeks, `junior full stack developer` none (measured December 2026). Your level comes from the titles: `junior_words` reads first, `level_words` removes. When an Adzuna phrase finds nothing, the summary says so. A Reed or Adzuna row that runs needs a query.
- **Where:** `UK` (the whole country, remote included) or `places` (one request per place in `places`, within `place_radius_miles`).

## A. API sources

| ID | Source | Set | Query | Where | Notes |
|---|---|---|---|---|---|
| A1 | Reed | off |  | UK | Reed Jobseeker API, key `REED_API_KEY`; all pages read, cut by title to your roles (`role_*` settings). Put your role in Query and set `daily` |
| A2 | Adzuna | off |  | UK | Adzuna API, keys `ADZUNA_APP_ID` and `ADZUNA_APP_KEY`. One row per phrase |
| A10 | DataEngineeringJobs | off | - | UK | dataengineeringjobs.co.uk, its public JSON feed (CC BY 4.0, attribution required when republished): the latest 50 data engineering jobs, no query, no key. Only for data roles |
| A3 | Himalayas | off | API | - | Not supported by the collector |
| A4 | Jooble | off | API | - | Not supported by the collector |

## Not used

Results from these sites are removed by the clean step (`scripts/collect.py`) and by the collector, whichever query found them. Add a site with its domain to stop it appearing; a domain with a path (`site.com/find`) removes only the pages under that path. Write domains and paths in lower case.

| Site | Domain | Why |
|---|---|---|
| Glassdoor | glassdoor.co.uk, glassdoor.com | Listings sync from Indeed; no public API; needs a login |
| IT Jobs Watch, statistics and list pages | itjobswatch.co.uk/find, itjobswatch.co.uk/jobs, itjobswatch.co.uk/search | Statistics or lists, not adverts. Its single-advert pages (`/jv/`) are kept: they carry real agency adverts |
| Indeed, list pages | uk.indeed.com/browsejobs, uk.indeed.com/q- | Lists of adverts, not one advert |
| ZipRecruiter, list pages | ziprecruiter.co.uk/jobs- | Lists of adverts, not one advert |
| WeAreDevelopers | wearedevelopers.com | Aggregator with unreliable level and salary data |
| QA | qa.com | Training provider |
