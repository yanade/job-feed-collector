# Search sources (search_sources.md)

Sources and queries for the collector (`scripts/collect_api.py`). Edit this file to add, change or switch off a source; nothing else needs to change. Besides the rows below, the collector reads the ATS feeds of the employers in `settings/employers.csv` (or `settings/employers.example.csv`) on every run. General settings (posting age, weekly day, places, limits) are in `settings/collector_settings.yaml` (or its example).

## How to edit

- **Add a source:** add a row with a new ID.
- **Switch off a source:** set Set to `off`. The row stays, so it is clear the source was tried.
- **Set:** `daily` runs on every collection; `weekly` runs on `weekly_day` (collector settings); `off` does not run.
- **Query:** sent as written. Reed reads keywords as "any word" and ignores quotes, so its rows name only the role and the collector cuts the results by title (`role_*` settings). Adzuna reads the query as a phrase, so its rows can carry the level ("junior data engineer").
- **Where:** `UK` (the whole country, remote included) or `places` (one request per place in `places`, within `place_radius_miles`).

## A. API sources

| ID | Source | Set | Query | Where | Notes |
|---|---|---|---|---|---|
| A1 | Reed | daily | `data engineer` | UK | Reed Jobseeker API, key `REED_API_KEY`; all pages read, cut to data roles by title |
| A5 | Reed | daily | `analytics engineer` | UK | |
| A2 | Adzuna | daily | `junior data engineer` | UK | Adzuna API, keys `ADZUNA_APP_ID` and `ADZUNA_APP_KEY` |
| A6 | Adzuna | daily | `associate data engineer` | UK | |
| A7 | Adzuna | daily | `junior analytics engineer` | UK | |
| A8 | Adzuna | daily | `junior data consultant` | UK | |
| A10 | DataEngineeringJobs | daily | - | UK | dataengineeringjobs.co.uk, its public JSON feed (CC BY 4.0, attribution required when republished): the latest 50 jobs, no query, no key |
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
