# Job Feed Collector

[![Tests](https://github.com/yanade/job-feed-collector/actions/workflows/tests.yml/badge.svg)](https://github.com/yanade/job-feed-collector/actions/workflows/tests.yml)

A template for a job search you run yourself: collect open vacancies every day, build a full candidate
profile with an AI interviewer that starts from your old CV and asks about everything the CV leaves
out, and let AI agents check each vacancy against that profile, with code, not the AI, deciding the
score and the verdict. You make the final call on every vacancy.

The repository holds nobody's search and nobody's profile. Your roles, queries and employers go into
repository variables or ignored settings files; your profile stays in an ignored folder on your
machine. An invented demo candidate and five invented adverts make it run out of the box.

**New here?** [docs/getting_started.md](docs/getting_started.md) walks you from your own copy to a
decision on your first real vacancy.

This is the public, cleaned version of a private project from my own job search. I designed it end to
end: the requirements, the sources, the architecture, the rules for the agents and the way their
output is tested. Why I started it, what went wrong in the first version and how I worked:
[BACKGROUND.md](BACKGROUND.md).

## Quick start (5 minutes, no keys, no AI)

You need Python 3.12 and git. Nothing here calls an API or an AI model.

```bash
git clone https://github.com/yanade/job-feed-collector.git
cd job-feed-collector
pip install -r requirements-dev.txt
python3 -m pytest
```

All tests pass in about a second: made-up data and a fake network. Then check the demo candidate and
take one demo advert through the code steps of the pipeline:

```bash
python3 scripts/pipeline.py check-profile
python3 scripts/pipeline.py prepare --file examples/vacancies/kestrel.md --id demo-kestrel
cp examples/sample-output/demo-kestrel/*.json work/demo-kestrel/
python3 scripts/pipeline.py check-analysis demo-kestrel
python3 scripts/pipeline.py gate demo-kestrel
python3 scripts/pipeline.py check-match demo-kestrel
```

Without a `profile/` folder the pipeline uses the invented demo candidate in `examples/alex/`. The `cp`
line stands in for the two agents: `examples/sample-output/` holds a hand-written version of what the
Vacancy Analyst and the Match Scorer write. Code checks every quote and cited ID, runs the gates and the
logistics, and computes the score and the verdict: `match ok: apply 97/100, certain`. Read the result in
`work/demo-kestrel/report.md`.

Next: run the agents themselves on the demo (`/vacancy` in Claude Code, [below](#try-it-on-the-demo-candidate)),
or set up your own search and keys ([Running it](#running-it)), or follow
[docs/getting_started.md](docs/getting_started.md) from your own copy to your first real decision.

## How it works

```
                 your search (variables or settings/)          your CV + interview
                              │                                        │
Job-board APIs ─┐             ▼                                        ▼
ATS feeds       ├─> 1. Collector (GitHub Actions or local)     2. Profile (/profile, local)
Employer list  ─┘      clean, filter, deduplicate, remember       facts, bullets, "Do not say",
                              │                                    sources, audit
                              ▼                                        │
                     data/candidates_<date>.jsonl                      │
                              │                                        │
                              └──────────────┬─────────────────────────┘
                                             ▼
                          3. Vacancy pipeline (/vacancy, local)
                 Analyst ──> gates ──> Scorer ──> score and verdict ──> Judge if uncertain
                                             │
                                             ▼
                                report.md ──> you decide ──> decisions log
```

| Part | What it does | Runs | Details |
|---|---|---|---|
| **1. Collector** | Requests vacancies from job boards and employers' ATS feeds, keeps only open ones at your level and in your roles, removes duplicates, remembers what it has seen | GitHub Actions or locally; no AI | [Collector](#1-collector) |
| **2. Profile** | An agent interviews you, job by job, starting from your CV: what the product was, your own part, scale and numbers, tools and how often, results, proof, what is not true. From your answers it builds checkable facts, CV bullets built only from facts and a "Do not say" list; a second agent audits them | Claude Code, locally | [Profile](#2-profile), [docs/profile_guide.md](docs/profile_guide.md) |
| **3. Vacancy pipeline** | Agents read the advert and match it against the profile, citing the profile line behind every claim; code checks their output, stops clear mismatches, computes the score, the verdict and how certain it is | Claude Code, locally | [Vacancy pipeline](#3-vacancy-pipeline) |

The design behind parts 2 and 3: [docs/spec_v1.md](docs/spec_v1.md).

## 1. Collector

### Sources

| Source | How | Key needed |
|---|---|---|
| Reed | Official API | `REED_API_KEY` |
| Adzuna | Official API; each query is an exact phrase, so name the role without a level word (`full stack developer`, not `junior full stack developer`) | `ADZUNA_APP_ID`, `ADZUNA_APP_KEY` |
| [dataengineeringjobs.co.uk](https://dataengineeringjobs.co.uk) | Public JSON feed of the latest data engineering vacancies; off unless you switch it on | No |
| Greenhouse, Lever (UK and EU), Ashby, Pinpoint, Workable, SmartRecruiters, Teamtailor | Public ATS job feeds of the employers in your employer list | No |

A vacancy counts as open only if it is in today's feed from the source itself: no page scraping. A
missing key skips that source and the summary says so. Workable has no documented jobs API; the
collector uses its public widget endpoint and warns when it returns nothing. Adzuna answers a phrase
that matches nothing with a normal empty reply, so the summary warns about that too. Vacancy data from
dataengineeringjobs.co.uk is published under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).

### Check a title before collecting

When a query returns nothing, compare a shorter title with the original phrase.
The [Jobs API](https://thejobsapi.com/) preview makes one request and prints up to ten
postings. It skips the daily collection and writes no files.

- **Try with free sample jobs** using
  `python3 scripts/collect_api.py . --preview-thejobsapi sample intern`.
  This searches 500 US jobs refreshed daily at midnight UTC. It sends no key.
- **Connect your account** for a UK search. Set `THEJOBSAPI_KEY` in your environment
  or local `.env`, then run
  `python3 scripts/collect_api.py . --preview-thejobsapi account "data engineer"`.
  This requires UK access and uses your account allowance.

### What a run does

1. **Checks the setup.** With no role words, a running job-board row without a query, or nothing to
   search at all, it stops before any request and lists what is missing.
2. **Collects** from every source that runs today and from the feeds of your employers.
3. **Cleans and filters**: titles above your level, roles that are not yours, places outside yours,
   adverts older than the configured age, a stated yearly salary wholly outside your optional range
   (no salary, a day rate or an estimate is kept), training courses posing as jobs, sites you never use,
   vacancies you excluded, and duplicates of one vacancy on several sites.
4. **Remembers** the vacancies seen before and the last check of each employer feed, so a vacancy still
   in its feed is carried over, not shown as new.
5. **Writes** `data/candidates_<date>.jsonl` (your level first), `summary_<date>.txt` and
   `descriptions_<date>.jsonl`. On GitHub `data/` is uploaded as the run's artifact.
6. **Checks its own output** before saving what it remembers (`scripts/output_check.py`): every line
   against `pipeline/schemas/candidate.schema.json` and `description.schema.json`, numbers 1..N, no
   vacancy key twice, real dates and none after the day, a description for exactly the candidates marked
   `has_description`. A failed check stops the run and the state is not saved, so the next run collects
   the day again. By hand: `python3 scripts/output_check.py data 2026-12-04`.

### Your search

What to look for is yours and is never in the repository. Each personal settings file has an example
next to it with the format and empty values. Your version lives in a **repository variable** (GitHub
Actions) or in the **file without `.example`** (local runs, ignored by git); the workflow writes each
variable to its file before the run.

| Repository variable | Local file | Example | What it sets |
|---|---|---|---|
| `COLLECTOR_SETTINGS` (required) | `settings/collector_settings.yaml` | `settings/collector_settings.example.yaml` | Role words (`role_words` required), places and radius, level words to drop and to read first, posting age, an optional salary range (`salary_min`, `salary_max`; empty keeps every salary), agencies, duplicate thresholds, limits. One `key: value` per line, lists separated by commas, `*` matches any letters; a key you leave out comes from the example |
| `SEARCH_SOURCES` | `settings/search_sources.md` | `settings/search_sources.example.md` | Which job boards run, daily or weekly, with which queries; sites never to use |
| `EMPLOYERS_CSV` | `settings/employers.csv` | `settings/employers.example.csv` | Employers and their ATS feeds: `active` every run, `inactive` on the weekly day, `manual` never automatically |
| `CHECK_LINKS` | `settings/check_links.txt` | `settings/check_links.example.txt` | Single vacancy links to check on every run |
| `EXCLUDE` | `settings/exclude.txt` | none | Vacancy links or IDs to skip, one per line |

Variables are not secrets: keys go only into repository secrets or `.env`. An unknown settings key or a
word where a number is expected stops the run. Samples for two kinds of search:
[getting_started.md, step 4](docs/getting_started.md#4-your-search).

### Running it

**On GitHub**: add the secrets `REED_API_KEY`, `ADZUNA_APP_ID`, `ADZUNA_APP_KEY` and your variables
(Settings > Secrets and variables > Actions), then Actions > **Collect vacancies** > Run workflow. The
workflow runs the tests, writes your variables to the settings files and collects. It never commits.
Results are in the run's artifact.

**Locally**, with the keys in `.env` or the environment:

```bash
python3 scripts/collect_api.py .
```

| Option | What it does |
|---|---|
| `--today YYYY-MM-DD` | Run as if it were that date |
| `--data FOLDER` | Write results and state to another folder (default `data/`) |
| `--describe RUN_DATE --n 3 7` | Print the full descriptions of candidates 3 and 7 from that day's run |
| `--record FOLDER` | Also write every raw API response (without keys) to FOLDER, to make test fixtures |

Python 3.12, standard library only. On Windows `zoneinfo` needs `tzdata`: `pip install -r requirements.txt`.

## 2. Profile

The vacancy pipeline can only cite what your profile says, line by line. A CV is too thin for that: it
claims without numbers, hides your part behind "contributed to", lists skills with no job behind them.
So the profile holds three kinds of lines per job or project:

| Kind | ID | Example (the demo candidate) |
|---|---|---|
| Fact | `HF-F1` | Wrote a Python script that loads the daily CSV exports of 12 depots into PostgreSQL. |
| Bullet | `HF-B1` | Automated the daily load of 12 depot CSV exports ... saving about 2 hours a day. Relies on: HF-F1, HF-F2, HF-F3 |
| Do not say | `HF-X2` | Do not say Airflow or any orchestrator: the job runs on cron. |

### The interview

The profile is built by an agent that interviews you, not by filling in a form. It works like a
careful recruiter who has read your CV:

1. **Starts from your CV.** It reads it, removes your contacts, and splits it into entries: each job,
   project, course and degree, plus a general one for skills with no single home.
2. **Lets you tell the story.** For each entry you describe in your own words what it was and what
   you did. You can type or dictate, in your own language; the profile is written in English.
3. **Drafts first, asks only what it must.** It writes what your story and CV already support, then
   asks only what decides whether a line is true: work or a personal project, your part or the
   team's, a contradiction. It does not ask for numbers or links just to make a line stronger: the
   line is written without them, and the detail goes on a "could ask later" list.
4. **Traces every CV line.** Each claim becomes a fact, a "Do not say" item or a question. A skill in
   the skills list with no job behind it is asked about; a contradiction is settled before anything is
   written.
5. **Never invents and never leads.** It asks "how many users?", never "about 100 users?". What you do
   not know is left out, never guessed.
6. **Shows the draft, then writes.** Facts, bullets and "Do not say" items are written only after you
   confirm them, and every fact records its source: the CV or your answer.
7. **Gets a second opinion.** A separate auditor agent, which did not hear your story, reads the entry
   for overclaims, vague facts and bullets that say more than their facts. You accept or reject each
   finding.

It also asks what no CV says and the gates depend on: the roles and levels you want, places and office
days, relocation, salary, right to work and sponsorship, and phrases that rule a job out.

The result is a profile far richer than the CV: on the real CV it was tried on, one job went from five
CV bullets to 18 sourced facts, four bullets and eight "Do not say" items.

### Commands

In Claude Code, in your private copy:

| Command | What it does |
|---|---|
| `/profile import` | Reads your CV (contacts removed), proposes the entries: jobs, projects, courses, degree, a general one |
| `/profile search` | Asks what a CV never says: roles, levels, places, office days, salary, right to work, phrases that rule a job out |
| `/profile entry <PREFIX>` | Interviews you about one entry: your story first, a draft, then only the questions a line cannot be true without. Shows the draft before writing; every fact has a source (the CV or you) |
| `/profile audit <PREFIX>` | A separate agent reads the entry sceptically; you accept or reject each finding |
| `/profile status` | What is done, what is still open |

Nothing is invented: a missing detail is left out, not guessed or asked about. Everything is written to `profile/`, which git
ignores. `python3 scripts/pipeline.py check-profile` checks the format, the IDs, the sources and that
contacts stay in one place. The full walk-through and the traps it catches:
[docs/profile_guide.md](docs/profile_guide.md). You can also write the files by hand from
`templates/profile/`; `examples/alex/` is a finished profile with the old CV it came from and the
interview logs.

## 3. Vacancy pipeline

```
vacancy (collector run or a text file)
  └─ pipeline.py prepare ──> work/<id>/vacancy.md
       └─ Vacancy Analyst (sees only the advert) ──> analysis.json ── check-analysis
            └─ gate (code): clear-cut skips stop here ─────────────────────────┐
                 └─ Match Scorer (analysis + profile) ──> match.json ── check-match
                      └─ score, verdict, certain or not                        │
                           └─ only when uncertain: Verdict Judge ──> judge.json ── check-judge
                                └─ report.md ──> you decide ──> pipeline.py decide
```

| Step | Who | What |
|---|---|---|
| Vacancy Analyst | agent (sonnet) | The role the advert is for; requirements with IDs (`E1` essential, `D1` desirable), each with a word-for-word quote and an importance (`core`, `standard`, `minor`); stated and real level; logistics; red flags |
| Gate | code | Stops a vacancy only when it clearly cannot work: no right to work, a `hard_no` phrase, a level too far above yours, an office outside your places. You still see it and can send it on with `gate --override` |
| Match Scorer | agent (opus) | Each requirement `met`, `partial`, `missing` or `unknown`, citing profile IDs; a role that is not one of your target roles. No number |
| Logistics | code | Work mode and office days, salary (as a year, same currency), place and right to work against your profile: each `compatible`, `conflict` or `unknown`; an advert that does not say is shown as unknown, never as fine |
| Score and verdict | code | Checks every JSON, quote and cited ID; weighs requirements by importance; gives `apply`, `stretch` or `skip` and says whether it is certain: near a threshold, or one status step away from another verdict. Requirements the profile says nothing about count as 0, but the report shows them apart: how much of the advert the profile answers, the fit on that part, and which unknowns are worth asking about because they could change the verdict. A neighbouring role is at most `stretch`, another line of work is `skip` |
| Verdict Judge | agent (opus), only when uncertain | Reads the whole case and the text of the facts the Scorer cited (`evidence.json`, built by code), so it can question a status its fact does not carry; recommends a verdict with up to three reasons citing IDs |
| You | | Decide. `skip` also adds the link to `settings/exclude.txt`. Every decision is logged with the numbers behind it, so the weights can be tuned to your choices later |

In Claude Code: `/vacancy --run-date 2026-12-03 --n 3` for candidate 3 of a collector run (its `data/`
must be on your machine), or `/vacancy --file advert.md --id my-first` for a saved advert. Levels,
places, salary, right to work and the weights live in your profile (`[search]`, `[scoring]`), never in
the code. Who does what, step by step: [pipeline/roles.md](pipeline/roles.md).

### Try it on the demo candidate

`examples/alex/` is an invented candidate; `examples/vacancies/` holds five invented adverts. Without a
`profile/` folder the pipeline uses the demo:

```
/vacancy --file examples/vacancies/kestrel.md --id demo-kestrel
```

After the five demo adverts (`demo-kestrel`, `demo-brightwater`, `demo-orrery`, `demo-fernhollow`, `demo-larkspur`),
`python3 scripts/pipeline.py eval` compares the results with `examples/golden/`: requirements and their
importance, real level, where the run ended (Orrery stops at the gate, Fernhollow must reach the judge),
the role check (Larkspur is a front-end role, another line of work for Alex),
the verdict, and traps the Scorer must not fall for (claiming Airflow when the profile says cron).
Once you have `profile/`, `--profile examples/alex` runs the demo again.

## Privacy

- **This repository is public. Never put real personal data in it.** For your own search use **Use this
  template** and make the new repository **private**. Do not fork: a fork of a public repository is
  public.
- `profile/`, `work/`, `data/` and your settings files are ignored by git. Keep them that way, also in
  your private copy.
- **Run the agents locally** (Claude Code on your machine). Your profile never goes to GitHub Actions.
- The collector may run in Actions. In a public repository its logs and artifacts are public, and they
  show the vacancies found for your search: another reason for a private copy.
- Everything in `examples/` is invented: the person, the employers, the projects and the adverts.

## Tests

```bash
pip install -r requirements-dev.txt
python3 -m pytest
```

The tests live in `tests/` and use pytest. pytest is only for the tests: the scripts themselves still need
nothing beyond the standard library. One file: `python3 -m pytest tests/test_pipeline.py`; one test:
`python3 -m pytest -k same_day_rerun`.

Made-up data and a fake network: no keys and no AI. They include a same-day rerun: collecting twice on one
day writes the same vacancies, descriptions and state, with no duplicates. Agent output is written by hand in the tests. They
run on every push and pull request (`.github/workflows/tests.yml`) and before every collection. The golden set (`pipeline.py eval`) is separate, because it
runs the agents and costs tokens.

**Real API responses.** Hand-made fakes test the rules, but not whether the parsers still read what the
APIs really send. `tests/fixtures/api/` holds real responses, anonymised, and `tests/test_real_fixtures.py`
runs each parser on them and replays a whole collection from them through the output check. To refresh
them after an API changes:

```bash
python3 scripts/collect_api.py . --data /tmp/rec-data --record /tmp/rec
python3 tools/make_api_fixtures.py /tmp/rec tests/fixtures/api
```

The first command is one real collection into a separate folder, so your state is not touched. The
second keeps a few jobs per reply, chosen to cover the shapes that differ. It keeps field names, types,
dates, titles, places, salaries and HTML markup, and replaces company names, board slugs, job IDs,
search words, emails, phone numbers and the words of every description. Read the result before
committing it.

## Testing the interview with synthetic candidates

Does `/profile` turn a CV into a truthful profile, or does it keep the CV's overclaims? To see, an AI plays
an invented candidate whose truth you know, and you read what the interview produced.

```bash
python3 evals/synthetic.py run c1 --entry WH,PJ
```

- **The case** (`examples/synthetic/c1/`): `traps.md`, written by you: CV phrases larger than the truth
  and what the profile should end up with. `truth.md` and `cv.md` are written by an LLM from it and read by you
  before any run. Everything there is invented. See [examples/synthetic/README.md](examples/synthetic/README.md).
- **The run.** Two headless Claude Code sessions (`claude -p`) talk through the script. The interviewer
  runs the real `/profile import` once, then `entry` and `audit` for each entry given, in a throwaway copy of the last commit that holds
  only `.claude`, `docs`, `pipeline`, `scripts` and `templates`. It cannot read the truth, and its tools
  are limited so that it reads only that copy and writes only the copy's `profile/` and `work/`. Your own
  `profile/`, `work/`, `data/` and `settings/` are never read or written. The candidate has no tools: it
  answers questions from its truth and, like a busy person, confirms drafts without checking them, so
  what the profile catches is caught by the interviewer and the auditor.
- **The result** (`evals/runs/<run>/`, ignored by git): the transcript, the profile and `meta.json`
  (commit, models, turns, cost). Nothing is checked by code: read the profile next to `truth.md`, mark each
  trap caught, dropped or leaked, and note it in `examples/synthetic/RESULTS.md`.
- **Audit cases** test the auditor on its own. A case with a `profile/` folder (`c2`) starts from a profile
  with planted flaws that code cannot see, and only `/profile audit` runs.

It needs `claude` logged in and costs tokens on your Claude plan. A run of case c1 on two entries, with sonnet
as interviewer and candidate, came to about $6.50 by the cost `claude -p` reports; choose the interviewer
with `--model`. It is not part of CI. Its own code is
tested in `tests/test_synthetic.py`, with a fake `claude`. A few candidates give findings, not statistics,
and an AI playing a candidate is more coherent than a real person.

## Measuring the Vacancy Analyst on real adverts

The golden set uses invented adverts. How often does the Analyst read a real advert wrongly, and how often
does that change what the gates and the logistics checks decide? You label real adverts by hand, then the
Analyst runs on them and code compares.

```bash
python3 evals/extraction.py pick --data data --random 15     # random adverts, each with a blank label.toml
python3 evals/extraction.py hard --data data                 # adverts that look hard; add some with add --key
python3 evals/extraction.py run --runs 2                     # only adverts whose label says done = true
python3 evals/extraction.py score                            # report.md
```

- **Blind labels.** You fill `label.toml` (work mode, office days, sponsorship, country, towns, salary, real
  level, accepted role names, the essential requirements with a quote and whether each is core) before any run
  exists; `run` refuses an unlabelled advert, and `score` flags a label changed after its runs.
- **What is counted:** each field right, missed, invented or wrong; decision-changing errors, found by running
  `gates()` and `logistics()` on your label and on the Analyst's output under four invented search settings;
  requirements found, extra, core lost, and how the Analyst's split moves the fit; whether two runs agree.
  Every share comes with a 95% interval, because 25 adverts give findings with wide error bars.
- **Where things live:** the set is in `evals/extraction/`, ignored by git, because real adverts are other
  people's text. `examples/extraction/` is an invented set with ready runs:
  `python3 evals/extraction.py --set examples/extraction score` shows a report with no AI.

The design and the labelling rules are in [docs/extraction_eval.md](docs/extraction_eval.md). `run` uses
`claude -p` with the vacancy-analyst card, in a throwaway folder that holds only the advert and the schema,
and costs tokens on your Claude plan; it is not part of CI. The scoring code is tested in
`tests/test_extraction.py` with a fake `claude`.

## Repository layout

| Path | What |
|---|---|
| `scripts/` | Collector (`collect_api.py` runs a collection; `sources/` one module per kind of source: Reed, Adzuna, employer ATS feeds, dataengineeringjobs; `search_setup.py`, `vacancy_rules.py`, `collect.py`, `employers.py`, `state_store.py`, `collector_settings.py`, `output_check.py`), pipeline (`pipeline.py`, `profile_store.py`, `schema_check.py`) |
| `tests/` | The tests (pytest), one file per script; `tests/fixtures/api/` real API responses, anonymised |
| `tools/` | `make_api_fixtures.py`: test fixtures from a `--record` run |
| `evals/` | `synthetic.py` and `candidate.md`: the interview test with a synthetic candidate; `runs/` its output, ignored by git; `extraction.py`: the Analyst measured on hand-labelled real adverts, its set in `extraction/`, ignored by git |
| `settings/` | Examples of your search settings; your own versions, ignored by git |
| `.github/workflows/` | `collect.yml`, the collection run; `tests.yml`, the tests on every push and pull request |
| `.claude/agents/`, `.claude/commands/` | The agents (vacancy-analyst, match-scorer, verdict-judge, profile-auditor) and the `/vacancy` and `/profile` commands |
| `pipeline/` | `roles.md` (who does what) and the JSON schemas the agents' output and the collector's output are checked against |
| `templates/profile/` | The profile template |
| `examples/` | The invented demo candidate, adverts, golden expectations and hand-written sample agent output for the quick start; `synthetic/`, invented candidates for the interview test; `extraction/`, invented labelled adverts for the extraction eval |
| `docs/` | [getting_started.md](docs/getting_started.md), [profile_guide.md](docs/profile_guide.md), [spec_v1.md](docs/spec_v1.md), [extraction_eval.md](docs/extraction_eval.md) |

## Limitations

- **Collector state lives in the GitHub Actions cache.** GitHub removes a cache unused for 7 days, so
  after a long pause the next run starts with empty state.
- **Employers the collector adds on GitHub are not kept by themselves.** They are in the run's artifact
  (`settings/employers.csv`); paste that file into `EMPLOYERS_CSV` to keep them.
- **`decide skip` writes `settings/exclude.txt` on your machine.** For GitHub runs copy it into
  `EXCLUDE`.
- **Full Reed descriptions of carried vacancies** come from the file of their first day. On GitHub that
  file is not cached, so carried Reed vacancies keep only the snippet. Locally this works fully.
- **Some ATS feeds are undocumented** and may change without notice.
- **Agents are not fully repeatable.** The same vacancy scored twice can give a requirement a different
  status (about 4–5 points for a standard one). A verdict that one such step would change goes to the
  judge, the report says how many steps the verdict holds for, and `pipeline.py compare <work_id>
  <other match.json>` shows what differs between two runs.
- **Calibration of the weights from your decisions** is designed (spec §11) but not built yet.

## Next steps

- Calibrate the weights from about 20 logged decisions.
- Store collector state in Amazon S3 instead of the Actions cache.
- Read job alert emails (LinkedIn, Civil Service Jobs, NHS Jobs) through the Gmail API.

Details in [BACKGROUND.md](BACKGROUND.md#next-steps).

## Licence

MIT, see [LICENSE](LICENSE).
