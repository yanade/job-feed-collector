# Getting started

From nothing to your first decision on a real vacancy, step by step. Each step links to the part of
the README or the other guides that holds the details.

```
1. what you need ──> 2. your copy ──> 3. keys ──> 4. your search ──> 5. first collection
                                                                          │
              8. keep going <── 7. first vacancy <── 6. your profile <────┘
```

## 1. What you need

| What | Why | Where |
|---|---|---|
| A GitHub account | your copy of the repository and the collection runs (GitHub Actions) | github.com |
| Python 3.12 | the scripts; standard library only (on Windows: `pip install -r requirements.txt`) | python.org |
| Claude Code (CLI or desktop app) | the agents: profile interview, vacancy analysis, matching | claude.com/claude-code |
| The GitHub CLI `gh` (optional) | downloading run results and setting variables from the terminal | cli.github.com |
| A Reed API key (free) | the Reed job board | reed.co.uk/developers/jobseeker |
| An Adzuna app ID and key (free) | the Adzuna job board | developer.adzuna.com |

The keys are optional: without one, that source is skipped and the run summary says so. Employer
feeds (Greenhouse, Lever, Ashby and others) need no key.

## 2. Your copy

1. On the repository page click **Use this template**, then **Create a new repository**.
2. Make it **private** if you will keep your profile or your search in it. The profile itself never
   goes into git (`profile/` is ignored), but a private copy protects you from a slip.
3. Clone it and open the folder in Claude Code:

```bash
git clone https://github.com/<you>/<your-copy>.git
```

The examples in the repository are invented (the demo candidate Alex and five adverts), so
everything runs before you add anything of your own.

## 3. Keys

For GitHub Actions: Settings > Secrets and variables > Actions > **Secrets** > New repository
secret, one each: `REED_API_KEY`, `ADZUNA_APP_ID`, `ADZUNA_APP_KEY`.

For local runs: a file `.env` in the folder (ignored by git):

```
REED_API_KEY=...
ADZUNA_APP_ID=...
ADZUNA_APP_KEY=...
```

Keys go only into secrets or `.env`, never into variables or settings files: variables are not
secret.

## 4. Your search

The repository holds no roles, queries or employers. You write them once, in the format of the
examples, and keep them in repository variables (for Actions) or in ignored files (for local runs).
Full reference: README, [Your search](../README.md#your-search).

| Variable | Local file | Start from |
|---|---|---|
| `COLLECTOR_SETTINGS` (required) | `settings/collector_settings.yaml` | `settings/collector_settings.example.yaml` |
| `SEARCH_SOURCES` | `settings/search_sources.md` | `settings/search_sources.example.md` |
| `EMPLOYERS_CSV` (optional) | `settings/employers.csv` | `settings/employers.example.csv` |
| `CHECK_LINKS`, `EXCLUDE` (optional) | `settings/check_links.txt`, `settings/exclude.txt` | `settings/check_links.example.txt` |

### 4.1 Collector settings

Only the keys you change are needed; the rest come from the example. Two invented samples:

A junior data engineer in Leeds:

```yaml
places: Leeds, York
near_places: leeds, york, remote
level_words: senior, lead, principal, staff, head of
junior_words: junior, graduate, associate, entry level, trainee
role_subject_words: data, analytics, etl, dbt, database
role_words: engineer, developer
role_exclude_phrases: data centre, data center
```

A junior or mid full-stack developer anywhere in the UK:

```yaml
near_places: manchester, remote
level_words: lead, principal, staff, head of
junior_words: junior, graduate, associate, entry level
role_subject_words: full stack, full-stack, fullstack, front end, frontend, back end, backend, software, web
role_words: developer, engineer
role_exclude_phrases: data engineer
```

How the title filter works: a title is yours when it has a subject word followed, anywhere later, by a
role word ("Junior **Full Stack** **Developer**"), and none of the excluded phrases. Leave
`role_subject_words` empty and a role word alone is enough. Titles with a `level_words` word are
dropped; titles with a `junior_words` word are listed first. Leave "senior" out of `level_words` if
you want to see senior roles.

### 4.2 Search sources

Copy `settings/search_sources.example.md`, then for each query set a row to `daily` and fill in
Query. Reed reads the query as "any word", so give it only the role; Adzuna reads a phrase, so it can
carry the level:

```markdown
| ID | Source | Set | Query | Where | Notes |
|---|---|---|---|---|---|
| A1 | Reed | daily | `full stack developer` | UK | |
| A2 | Adzuna | daily | `junior full stack developer` | UK | |
| A3 | Adzuna | weekly | `graduate software developer` | UK | Mondays only |
```

`Where` is `UK` (the whole country, remote included) or `places` (one request per place in your
`places`, within `place_radius_miles`). Keep the `## Not used` section: it lists sites the collector
removes. The DataEngineeringJobs row is for data roles only.

### 4.3 Put them in place

For Actions: Settings > Secrets and variables > Actions > **Variables** > New repository variable,
name `COLLECTOR_SETTINGS`, value: the whole content of your settings file. The same for
`SEARCH_SOURCES` and the others you use. Or with `gh`:

```bash
gh variable set COLLECTOR_SETTINGS < settings/collector_settings.yaml
```

```bash
gh variable set SEARCH_SOURCES < settings/search_sources.md
```

For local runs the files in `settings/` are enough.

## 5. First collection

On GitHub: Actions > **Collect vacancies** > Run workflow. Locally:

```bash
python3 scripts/collect_api.py .
```

The run checks the setup before it requests anything. If something is missing it stops and lists it,
for example:

```
the search is not set up yet:
  - role_words (the role words of the titles you want, e.g. developer, engineer)
```

Fix the variable or the file and run again. On GitHub an empty `COLLECTOR_SETTINGS` stops the run at
the step "Your search settings".

**Read the summary** (the run page, or the terminal). Each source has one line:

```
A1 reed: returned 1050, kept 52 (removed: level in title 102, not your role 831, older than 14 days 65)
```

Many "not your role" removals are normal for Reed, which matches any word. Few results overall
usually means queries that are too narrow or role words that miss common titles: read a few removed
titles on the job board and add the words they use.

**Get the results.** A GitHub run uploads them as an artifact (`collection-<run id>`). Download it
into `data/` (ignored by git):

```bash
gh run download <run id> -n collection-<run id> -D data/run
```

```bash
cp data/run/data/* data/
```

`data/candidates_<date>.jsonl` holds the list, your level first; `summary_<date>.txt` the summary;
`descriptions_<date>.jsonl` the full texts where a source gives them. The artifact also holds
`settings/employers.csv` with the employers the collector added on its own: paste it into
`EMPLOYERS_CSV` to keep them for the next runs. Local runs write straight to `data/` and
`settings/employers.csv`.

## 6. Your profile

The pipeline matches vacancies against a profile: facts about what you did, bullets built from them,
and a "Do not say" list. In Claude Code:

```
/profile
```

It imports your CV (contacts removed), proposes the entries, asks the search questions a CV never
answers (levels, places, salary, right to work), then interviews you one job or project at a time and
shows every draft before writing it. Then `/profile audit <PREFIX>` for each entry. When
`python3 scripts/pipeline.py profile-status` shows no errors and no open questions, it is ready.

Plan an hour or two; you can stop after any entry. Everything is in `profile/`, which git ignores.
What each step asks and why: [profile_guide.md](profile_guide.md).

Make the profile's `search` table and the collector's settings agree: the same roles, levels and
places. The collector finds vacancies; the profile decides which fit.

## 7. First vacancy

Pick a candidate number from `data/candidates_<date>.jsonl` (the field `n`), then in Claude Code:

```
/vacancy --run-date 2026-12-03 --n 3
```

Or an advert saved as text: `/vacancy --file advert.md --id my-first`.

Claude runs the Vacancy Analyst, the gates, the Match Scorer and, only when the verdict is borderline
(near a threshold, or one status step from another verdict), the Verdict Judge, then shows `work/<id>/report.md`:

- **Verdict and score**: `apply` from 70, `stretch` from 45, else `skip` (your `[scoring]` thresholds),
  and whether the formula is certain.
- **Requirements table**: each requirement with its importance, status and the profile lines behind
  it. Read the notes: they say what is missing and why.
- **Red flags, strengths, gaps.**

You decide, and Claude records it:

```bash
python3 scripts/pipeline.py decide <id> apply
```

`skip` also adds the link to `settings/exclude.txt` so the collector stops listing it (for Actions,
copy the file into `EXCLUDE`). A vacancy stopped at a gate (right to work, a `hard_no` phrase, a level
too far up, an office outside your places) is shown too; `gate <id> --override` sends it on.

The agents run on your machine in Claude Code and use your Claude plan; nothing personal goes into
GitHub Actions.

## 8. Keep going

- **Collect** as often as you like; vacancies already seen are carried, not shown as new.
- **One vacancy per session** in Claude Code keeps the agents' context clean.
- **Profile gaps** show up in the reports ("no Python outside tests"): if you have the experience,
  add it with `/profile entry <PREFIX>`; if not, it stays a gap.
- **Weights**: every decision is logged with the numbers behind it in `work/decisions.jsonl`. After
  about 20, compare the verdicts with your choices and adjust `[scoring.weights]` if they keep
  disagreeing.
- **Exclude and employers**: keep `EXCLUDE` and `EMPLOYERS_CSV` up to date from your local files and
  the run artifacts.

## 9. When something looks wrong

| You see | Likely cause | What to do |
|---|---|---|
| The run stops: "the search is not set up yet" | a required setting or a query is missing | the message lists what; fix the variable or file |
| The run stops at "Your search settings" | `COLLECTOR_SETTINGS` is empty | add the variable (step 4.3) |
| `A1 reed: skipped, no REED_API_KEY` | no key | add the secret or `.env` (step 3), or leave Reed off |
| Almost everything "not your role" | role words miss your titles | read the job board's titles, add their words |
| Right roles but "level in title" | `level_words` too wide | remove the level you do want to see |
| Nothing near you first | `near_places` empty or misspelt | add your towns and `remote` |
| A good vacancy stopped at the gate | profile `search`: `right_to_work`, `locations`, `levels` or `hard_no` | fix the profile, or `gate --override` for this one |
| `apply` capped at `stretch`, or `skip`, with "role" in the reasons | the advert's role is not in your profile's `target_roles` | if it is a role you want, add it to `target_roles` |
| A requirement you meet comes back `missing` | the profile has no fact for it | add it with `/profile entry`, with a source |
| The same vacancy gets a different status on a rerun | the Scorer is not fully repeatable | copy `match.json` aside first, then `pipeline.py compare <id> <copy>`; if a fact you have is missing, add it to the profile |
| `check-profile` fails | a format or source error | the message names the file and line |
