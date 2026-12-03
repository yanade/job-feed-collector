# Job Feed Collector

Collects junior data engineering vacancies in the UK from job-board APIs and employers' applicant tracking systems (ATS), cleans and filters them, removes duplicates and remembers what has already been seen between runs.

This is the public, cleaned version of a private project from my own job search. Why I built it, what went wrong in the first version and how I worked with AI: [BACKGROUND.md](BACKGROUND.md).

## How it works

```
Job-board APIs  ─┐
ATS feeds        ├─> collect_api.py ──> collect.py ──> data/ (artifact)
Employer list   ─┘        │              (clean, filter,
                          │               deduplicate)
                          └──> state_store.py: seen, employers_state
```

1. **Collect.** `scripts/collect_api.py` requests vacancies from each source and from the job feeds of the employers in the employer list (see [Configuration](#configuration)).
2. **Clean and filter.** `scripts/collect.py` drops senior titles, non-data roles, vacancies outside the configured places, adverts older than the configured age, training courses posing as jobs, and duplicates of the same vacancy posted on several sites.
3. **Remember.** `scripts/state_store.py` keeps the vacancies seen in earlier runs and the last check of each employer feed, so a vacancy that is still in the feed is carried over rather than shown as new.
4. **Output.** Each run writes a dated list of candidates and a summary to `data/`. On GitHub this folder is uploaded as the run's artifact.

## Sources

| Source | How | Key needed |
|---|---|---|
| Reed | Official API | Yes: `REED_API_KEY` |
| Adzuna | Official API | Yes: `ADZUNA_APP_ID`, `ADZUNA_APP_KEY` |
| [dataengineeringjobs.co.uk](https://dataengineeringjobs.co.uk) | Public JSON feed of the latest active vacancies, polled at most once an hour | No |
| Greenhouse, Lever (UK and EU), Ashby, Pinpoint, Workable, SmartRecruiters, Teamtailor | Public ATS job feeds of the employers in the employer list (see [Configuration](#configuration)) | No |

If a key is missing, that source is skipped and the summary says so, so the collector also runs with no keys at all, on the free feeds only.

Workable has no officially documented jobs API; the collector uses its public widget endpoint and warns in the summary when it returns nothing.

The full list of queries is in `settings/search_sources.md`.

Vacancy data from dataengineeringjobs.co.uk is published under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).

## Requirements

Python 3.12. No third-party packages are needed on Linux or macOS: everything runs on the standard library. On Windows, `zoneinfo` needs the `tzdata` package:

```bash
pip install -r requirements.txt
```

## Running it

### On GitHub

1. Fork the repository.
2. Add repository secrets (Settings > Secrets and variables > Actions): `REED_API_KEY`, `ADZUNA_APP_ID`, `ADZUNA_APP_KEY`.
3. Actions > Collect vacancies > Run workflow.
4. Read the summary on the run page and download the results from the run's artifacts.

The workflow runs the tests first, then the collection. It never commits to the repository.

### Locally

```bash
export REED_API_KEY=... ADZUNA_APP_ID=... ADZUNA_APP_KEY=...
python3 scripts/collect_api.py .
```

Results and state are written to `data/`, which is ignored by git.

Options:

| Option | What it does |
|---|---|
| `--today YYYY-MM-DD` | Run as if it were that date |
| `--data FOLDER` | Write results and state to another folder |
| `--describe RUN_DATE --n 3 7` | Print the full descriptions of candidates 3 and 7 from that day's run |

## Configuration

The repository ships example settings files. To use your own settings, copy an example and remove `.example` from the name. Your copy is ignored by git, and for any file you have not copied the collector reads the example.

| Your file | Example in the repository | What it sets |
|---|---|---|
| `settings/collector_settings.yaml` | `settings/collector_settings.example.yaml` | Posting age, places and radius, level and role words, agencies, duplicate thresholds and limits. One `key: value` per line, lists separated by commas, `*` matches any letters |
| `settings/employers.csv` | `settings/employers.example.csv` | Employers and their ATS feeds. Status `active`: checked on every run; `inactive`: once a week, on the weekly day; `manual`: never checked automatically |
| `settings/check_links.txt` | `settings/check_links.example.txt` | Single vacancy links to check on every run |
| `settings/exclude.txt` | none | Optional. One vacancy link or ID per line; these vacancies are skipped. `#` starts a comment |

An unknown key or a word where a number is expected stops the run with an error.

## Tests

```bash
python3 scripts/test_collect.py
python3 scripts/test_collect_api.py
python3 scripts/test_state_store.py
```

Tests use made-up data and a fake network, so they need no keys.

## Limitations

- **State lives in the GitHub Actions cache.** GitHub removes a cache that has not been used for 7 days, so after a long pause the next run starts with empty state.
- **On GitHub, the collector runs with the example settings**, because real settings files are not committed.
- **Employers added during a run are not kept on GitHub.** They are written to `employers.csv` on the runner and appear only in the artifact; the next run starts from the example list again.
- **Full Reed descriptions of carried vacancies** come from the file of their first day. On GitHub that file is not cached, so carried Reed vacancies keep only the snippet. Locally this works fully.
- **Some ATS feeds are undocumented** and may change without notice.
- The filters are tuned for junior data engineering roles in the UK.

## Next steps

- Store run state in Amazon S3 instead of the Actions cache.
- Read job alert emails (LinkedIn, Civil Service Jobs, NHS Jobs) through the Gmail API.

Details in [BACKGROUND.md](BACKGROUND.md#next-steps).

## Licence

MIT, see [LICENSE](LICENSE).
