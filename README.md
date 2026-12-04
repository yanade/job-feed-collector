# Job Feed Collector

Collects UK vacancies for the roles you choose from job-board APIs and employers' applicant tracking systems (ATS), cleans and filters them, removes duplicates and remembers what has already been seen between runs. The repository holds no roles, queries or employers of anyone's: you set them in repository variables or in your own ignored settings files (see [Your search](#your-search)).

This is the public, cleaned version of a private project from my own job search. Why I built it, what went wrong in the first version and how I worked with AI: [BACKGROUND.md](BACKGROUND.md).

On top of the collector sits an AI agent pipeline: a **Vacancy Analyst** turns an advert into requirements with IDs and importance, a **Match Scorer** checks them against a candidate profile, citing the profile line behind every claim, and a **Verdict Judge** looks at the borderline cases. Code, not the AI, checks their output, stops clear mismatches early and computes the score, the verdict and how certain it is. The repository is a template: anyone can fill in their own profile, levels and weights. It ships with an invented demo candidate, so it runs out of the box. Spec: [docs/spec_v1.md](docs/spec_v1.md).

**New here?** [docs/getting_started.md](docs/getting_started.md) walks you from your own copy to a decision on your first real vacancy.

## How it works

```
Job-board APIs  ─┐
ATS feeds        ├─> collect_api.py ──> collect.py ──> data/ (artifact)
Employer list   ─┘        │              (clean, filter,
                          │               deduplicate)
                          └──> state_store.py: seen, employers_state
```

1. **Collect.** `scripts/collect_api.py` requests vacancies from each source and from the job feeds of the employers in the employer list (see [Configuration](#configuration)).
2. **Clean and filter.** `scripts/collect.py` drops titles above your level, roles that are not yours, vacancies outside the configured places, adverts older than the configured age, training courses posing as jobs, and duplicates of the same vacancy posted on several sites.
3. **Remember.** `scripts/state_store.py` keeps the vacancies seen in earlier runs and the last check of each employer feed, so a vacancy that is still in the feed is carried over rather than shown as new.
4. **Output.** Each run writes a dated list of candidates and a summary to `data/`. On GitHub this folder is uploaded as the run's artifact.

## Sources

| Source | How | Key needed |
|---|---|---|
| Reed | Official API | Yes: `REED_API_KEY` |
| Adzuna | Official API | Yes: `ADZUNA_APP_ID`, `ADZUNA_APP_KEY` |
| [dataengineeringjobs.co.uk](https://dataengineeringjobs.co.uk) | Public JSON feed of the latest active data engineering vacancies, polled at most once an hour; off unless you switch it on | No |
| Greenhouse, Lever (UK and EU), Ashby, Pinpoint, Workable, SmartRecruiters, Teamtailor | Public ATS job feeds of the employers in the employer list (see [Configuration](#configuration)) | No |

If a key is missing, that source is skipped and the summary says so, so the collector also runs with no keys at all, on the free feeds only.

Workable has no officially documented jobs API; the collector uses its public widget endpoint and warns in the summary when it returns nothing.

Which sources run and with which queries is yours to set: see [Your search](#your-search).

Vacancy data from dataengineeringjobs.co.uk is published under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).

## Requirements

Python 3.12. No third-party packages are needed on Linux or macOS: everything runs on the standard library. On Windows, `zoneinfo` needs the `tzdata` package:

```bash
pip install -r requirements.txt
```

## Running it

### On GitHub

1. Click **Use this template** to make your own copy (private if you will add your profile, see [Privacy](#privacy)).
2. Add repository secrets (Settings > Secrets and variables > Actions > Secrets): `REED_API_KEY`, `ADZUNA_APP_ID`, `ADZUNA_APP_KEY`.
3. Add your search as repository variables (same page, tab Variables): at least `COLLECTOR_SETTINGS`, usually `SEARCH_SOURCES` too. See [Your search](#your-search).
4. Actions > Collect vacancies > Run workflow.
5. Read the summary on the run page and download the results from the run's artifacts.

The workflow runs the tests first, writes your variables to the ignored settings files, then collects. It never commits to the repository. Without `COLLECTOR_SETTINGS` it stops with an error that says what to set.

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

### Your search

What to look for is yours and is never in the repository. Each personal settings file has an example next to it with the format and empty values; your version lives either in a **repository variable** (for GitHub Actions) or in the **file without `.example`** (for local runs, ignored by git). The workflow writes each variable to its file before the run.

| Repository variable | Local file | Example in the repository | What it sets |
|---|---|---|---|
| `COLLECTOR_SETTINGS` (required) | `settings/collector_settings.yaml` | `settings/collector_settings.example.yaml` | Your role words (`role_words` is required), places and radius, the level words to drop and to read first, plus posting age, agencies, duplicate thresholds and limits. One `key: value` per line, lists separated by commas, `*` matches any letters. A key you leave out is taken from the example |
| `SEARCH_SOURCES` | `settings/search_sources.md` | `settings/search_sources.example.md` | Which job boards run, daily or weekly, with which queries; sites never to use |
| `EMPLOYERS_CSV` | `settings/employers.csv` | `settings/employers.example.csv` | Employers and their ATS feeds. Status `active`: checked on every run; `inactive`: once a week, on the weekly day; `manual`: never checked automatically |
| `CHECK_LINKS` | `settings/check_links.txt` | `settings/check_links.example.txt` | Single vacancy links to check on every run |
| `EXCLUDE` | `settings/exclude.txt` | none | One vacancy link or ID per line; these vacancies are skipped. `#` starts a comment |

To start: copy the examples, fill in your roles, places and queries, and either keep the files (local) or paste each file's content into its variable (Settings > Secrets and variables > Actions > Variables). Variables are not secrets: put no keys in them.

The collector checks the setup before it requests anything: with no `role_words`, a running Reed or Adzuna row without a query, or nothing to search at all, it stops and lists what is missing. An unknown key or a word where a number is expected also stops the run.

Keep `settings/` in step with your profile's `search` table: the collector finds the vacancies, the profile decides which ones fit.

## Agent pipeline

```
vacancy (collector run or a text file)
  └─ pipeline.py prepare ──> work/<id>/vacancy.md
       └─ Vacancy Analyst (sees only the advert) ──> analysis.json ── check-analysis
            └─ gate (code): clear-cut skips stop here ─────────────────────────┐
                 └─ Match Scorer (analysis + profile) ──> match.json ── check-match
                      └─ score, verdict, certain or not                        │
                           └─ only when uncertain: Verdict Judge ──> judge.json ── check-judge
                                └─ report.md ──> CP1: you decide ──> pipeline.py decide
```

- **Vacancy Analyst**: requirements with IDs (`E1` essential, `D1` desirable), each with a word-for-word quote from the advert and an importance (`core`, `standard`, `minor`); the stated and the real level; logistics (country, office, work mode, sponsorship, salary); red flags; keywords.
- **Gate** (code): stops a vacancy before the Scorer only when it clearly cannot work for you: no right to work, a `hard_no` phrase, a level too far above yours, or an office outside your locations. You still see it at CP1 and can send it on with `gate --override`.
- **Match Scorer**: for each requirement `met`, `partial`, `missing` or `unknown`, citing profile IDs (`HF-F1` fact, `HF-B1` bullet, `HF-X1` "Do not say"), and the real conflicts with your preferences, `hard` or `soft`. It gives no number.
- **Code** (`scripts/pipeline.py`) checks every JSON against `pipeline/schemas/`, every quote against the advert and every cited ID against the profile. It then weighs the requirements by importance, takes points off for soft conflicts and gives the verdict, `apply`, `stretch` or `skip`, and says whether it is certain.
- **Verdict Judge**: runs only when the formula is uncertain (near a threshold, much unknown, or a core requirement missing). It reads the whole case and recommends a verdict with up to three reasons that cite IDs. The report shows its verdict next to the formula's.
- **You** decide at CP1. `decide ... skip` also adds the link to `settings/exclude.txt`, so the collector stops listing the vacancy. Each decision is logged with the numbers behind the verdict, so the weights can later be tuned to your choices.

Everything personal is in your profile, not in the code: the levels you apply for and how far above them to look (`search.levels`, `search.level_stretch`), places, office days, salary, phrases that rule a job out, and the weights (`[scoring.weights]`).

The agents run as Claude Code subagents (`.claude/agents/`), on your machine. Overview: [pipeline/roles.md](pipeline/roles.md). Design: [docs/spec_v1.md](docs/spec_v1.md).

### Try it on the demo candidate

`examples/alex/` is an invented candidate and `examples/vacancies/` holds four invented adverts. In Claude Code, in this folder:

```
/vacancy --file examples/vacancies/kestrel.md --id demo-kestrel
```

Or step by step:

```bash
python3 scripts/pipeline.py check-profile
python3 scripts/pipeline.py prepare --file examples/vacancies/kestrel.md --id demo-kestrel
# ask Claude Code: "run the vacancy-analyst agent on work/demo-kestrel"
python3 scripts/pipeline.py check-analysis demo-kestrel
python3 scripts/pipeline.py gate demo-kestrel
# ask Claude Code: "run the match-scorer agent on work/demo-kestrel"
python3 scripts/pipeline.py check-match demo-kestrel
# only if check-match says "uncertain": "run the verdict-judge agent on work/demo-kestrel", then
# python3 scripts/pipeline.py check-judge demo-kestrel
python3 scripts/pipeline.py decide demo-kestrel apply
```

After running the four demo adverts (`demo-kestrel`, `demo-brightwater`, `demo-orrery`, `demo-fernhollow`), `python3 scripts/pipeline.py eval` compares the results with `examples/golden/`: expected requirements and their importance, real level, the stage the run ended at (Orrery stops at the gate, Fernhollow must reach the judge), the verdict, and traps the Scorer must not fall for (claiming Airflow when the profile says cron).

For a vacancy from a collector run: `prepare --run-date 2026-12-01 --n 3`.

### Your own profile

1. Make a private copy of the repository first (see [Privacy](#privacy)).
2. In Claude Code, in that copy, run `/profile`. It copies the template to `profile/` (ignored by git), asks for your old CV, splits it into entries, asks what a CV never says (levels, places, salary, right to work), then interviews you about one job or project at a time: you tell it what you did, it asks only about what is missing. It never invents anything, shows every draft before writing it, and turns overstatements into "Do not say" items.
3. `/profile audit PREFIX` has a separate agent read an entry sceptically; you accept or reject each finding.
4. `python3 scripts/pipeline.py profile-status` shows what is done and what is still open; `check-profile` must pass.

The full walk-through, with what each step asks and the traps it catches, is in [docs/profile_guide.md](docs/profile_guide.md).

You can also write the files by hand: copy `templates/profile/` to `profile/`, rename `profile.example.toml` to `profile.toml`, and for each job, project, course or degree copy `experience/_template/` and fill in `knowledge.md` (story and facts), `bullets.md` (CV bullets and "Do not say") and, optionally, `interview.md` (where each fact comes from). `examples/alex/` shows a finished profile, the old CV it started from (`source/`) and the interview logs.

When `profile/` exists, the pipeline uses it instead of the demo. `--profile examples/alex` runs the demo again.

## Privacy

- **This repository is public. Never put real personal data in it.** For your own search, click **Use this template** and create a **private** repository. Do not fork it: a fork of a public repository is public, and so are its Actions logs and artifacts.
- `profile/` and `work/` are ignored by git. Keep them that way, also in your private copy.
- **Run the agent stages locally** (Claude Code on your machine). Never in GitHub Actions on a public repository: logs and artifacts there are public.
- The collector can run in Actions: it reads no personal data.
- Everything in `examples/` is invented: the person, the employers, the projects and the adverts.

## Tests

```bash
python3 scripts/test_collect.py
python3 scripts/test_collect_api.py
python3 scripts/test_state_store.py
python3 scripts/test_profile_store.py
python3 scripts/test_schema_check.py
python3 scripts/test_pipeline.py
```

Tests use made-up data and a fake network, so they need no keys and no AI: agent output is written by hand in the tests. The golden set (`pipeline.py eval`) is separate, because it runs the agents and costs tokens.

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
