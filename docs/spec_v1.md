# Spec v1: vacancy analysis and match scoring

Status: **agreed and implemented** (decisions in §15). Includes the staged scoring agreed as v1.1:
gates, weighted aggregation, uncertainty and the judge (§8–§11), and the profile interview with its
auditor, agreed as v3 (§16). The guide for people is [profile_guide.md](profile_guide.md).

## 1. Goal

Turn `job-feed-collector` into a public template that anyone can fill with their own data. v1 adds three AI agents on top of the existing collector:

1. **Vacancy Analyst**: vacancy text → structured requirements with IDs and importance, real level, logistics, red flags, keywords.
2. **Match Scorer**: analysed vacancy + candidate profile → per-requirement assessment, every claim citing the profile line it rests on, and the real conflicts with the person's preferences.
3. **Verdict Judge**: reads the whole case, only when the formula is unsure.

Code does everything in between: gates that stop clear mismatches before the Scorer, a weighted score, the verdict (`apply` / `stretch` / `skip`) and whether it is certain. Each part does what it is best at:

| Part | Does | Why there |
|---|---|---|
| LLM | Answers narrow questions with evidence: how important a requirement is, whether the profile covers it, how strong a conflict is | Judgement on text; narrow questions are stable and testable |
| Code | Clear-cut gates, aggregation, uncertainty, all checks | Reproducible, explainable, free |
| LLM judge | Reads the whole case, only when the code is unsure | Judgement where the formula is weakest; cost only there |
| Person | Decides at CP1; the decisions later tune the weights | Weights fit the person, not the author |

Handing the whole verdict to an LLM was rejected: the number would change between runs, the golden set could not catch regressions, and the advert's tone would sway the result.

A fictional demo candidate (`examples/alex/`) makes the whole pipeline run out of the box.

### Not in v1

- v2: tailored CV (evidence selector, writer, isolated hiring-manager reader, independent fact auditor, optional docx/pdf build).
- v3: interviewer agent that fills the profile templates from an old CV.
- `calibrate`: weights fitted to the person's decisions (§11).
- Running agents in GitHub Actions. Ever: see [Privacy](#13-privacy).

## 2. Principles

| Principle | What it means here |
|---|---|
| One vacancy per session | Each vacancy gets its own work folder and is processed alone; no batch prompts |
| Separate contexts | Each agent runs as its own subagent with only the files it needs. The Analyst never sees the profile, so it cannot bend requirements toward the candidate |
| JSON contracts | Agents write JSON that matches a schema in `pipeline/schemas/`. No prose is parsed by regex |
| Code checks, LLM judges | Everything mechanical (schema, IDs exist, quotes are verbatim, coverage, gates, score, verdict, certainty) is done by `scripts/pipeline.py`, not by an agent. Agents answer narrow questions |
| Every claim has a source | A "met" or "partial" requirement, and every strength, cites profile IDs. A citation to an ID that does not exist fails the check |
| Nothing personal in code | Everything about the person lives in the profile folder, read through one manifest: levels, places, salary, weights. Scripts, role cards and agent files contain only placeholders and shared vocabulary (the level ladder, categories) |
| Humans decide | Agents propose; the person decides at control points. State-changing steps are scripts |
| Short replies | Agents reply to the coordinator in ≤5 lines: output path, check result, one-line summary |

## 3. Flow

```
collector ──> data/candidates_<date>.jsonl + descriptions_<date>.jsonl   (checked by output_check.py)
                │
   pipeline.py prepare --run-date D --n 3      (or --file my_jd.txt)
                ▼
work/<work_id>/vacancy.md + meta.json
                │
   [Vacancy Analyst]  reads vacancy.md only
                ▼
analysis.json ── check-analysis
                │
   [0] pipeline.py gate (code) ── fired ─────────────────> result: skip (stage gate)
                │ passed (or --override)                         │
   [1] [Match Scorer]  reads analysis.json + profile             │
                ▼                                                │
match.json ── check-match                                        │
   [2] aggregate (code) → score, verdict, certain | uncertain    │
                │ certain ───────────────────────────────────────┤
                │ uncertain                                      │
   [3] [Verdict Judge] → judge.json ── check-judge               │
                ▼                                                ▼
   report.md ──> CP1: the person decides ──> pipeline.py decide <work_id> apply|skip
                                              (decisions.jsonl + features)
   [4] later: calibrate (code) proposes weights from the decisions
```

The coordinator is the main Claude Code session. It runs the scripts, starts the subagents with the paths they need and stops at CP1. If a check fails, the coordinator sends the agent the check's error list once; a second failure stops and is shown to the person.

## 4. Control points

| CP | When | v1 | Auto rule |
|---|---|---|---|
| CP1 Shortlist | After a fired `gate`, `check-match` or `check-judge` | Yes | Never auto-apply. Auto-skip only when `scoring.auto_skip_hard_conflicts = true` in the manifest **and** the verdict is `skip` because of a fired gate or a hard conflict (§8, §9). Auto-skips are listed in the run summary |
| CP2 Strategy | Before writing a CV | v2 | — |
| CP3 Audit stop | Auditor finds a false fact | v2 | — |
| Final | Before sending | v2 | — |

A gated vacancy is shown at CP1 too: the person can still `decide apply`, or run `gate --override` to send it on to the Scorer.

`decide` appends to `work/decisions.jsonl` and, for `skip`, adds the vacancy link to `settings/exclude.txt`, so the collector stops showing it.

## 5. Profile

### 5.1 Layout

```
profile/                         # your real data; ignored by git
  profile.toml                   # the manifest: the only file scripts read first
  experience/
    <entry>/knowledge.md         # story + facts (source of truth)
    <entry>/bullets.md           # CV bullets with IDs + "Do not say"
```

Templates to copy from: `templates/profile/profile.example.toml`, `templates/profile/experience/_template/`. The demo candidate has the same layout in `examples/alex/`.

Which profile is used: `--profile DIR`, else `profile/` if it exists, else `examples/alex/`. The report always names the profile it used.

### 5.2 Manifest (`profile.toml`)

TOML, read with the standard library's `tomllib`.

```toml
schema_version = 1

[person]
name = "Alex Example"
email = "alex@example.com"
phone = "+44 7700 900000"
location = "Bristol, UK"
links = ["https://github.com/example"]

[search]
target_roles = ["data engineer", "analytics engineer"]
levels = ["entry", "junior"]        # the levels you apply for
level_stretch = 1                   # steps above your highest level that still reach the Scorer
locations = ["Bristol", "remote"]
work_modes = ["remote", "hybrid"]
max_office_days = 2
relocate = false
min_salary = 30000
salary_currency = "GBP"
right_to_work = ["UK"]              # where the person may work without sponsorship
needs_sponsorship = false
hard_no = ["on-call only", "unpaid"]  # phrases that make a vacancy a hard conflict

[scoring]
apply_min = 70
stretch_min = 45
auto_skip_hard_conflicts = false

[scoring.weights]                   # how requirements weigh (§9)
core = 3
standard = 2
minor = 1
desirable_factor = 0.5
partial_factor = 0.5
soft_conflict_penalty = 10
uncertainty_margin = 7
uncertainty_steps = 1               # 0 off, 1 or 2

[[experience]]
id = "HF"                           # ID prefix: 2-4 capital letters, unique
title = "Operations Data Analyst"
org = "Harbourline Freight"
type = "job"                        # job | project | education | course | general
start = "2022-03"
end = "present"
knowledge = "experience/harbourline/knowledge.md"
bullets = "experience/harbourline/bullets.md"
```

Only `person` holds contacts; v1 agents do not need them and are not given them. The Scorer reads `person.location` alone, to judge "based in or near" requirements. `level_stretch` (default 1), `max_office_days` (5), `relocate` (false) and `[scoring.weights]` (the values above) are optional: `profile_store.py` fills in the defaults, so code always finds them.

**Template placeholders.** The template (`templates/profile/profile.example.toml`) holds placeholders in
capitals where a value is the person's own choice: `target_roles = ["YOUR TARGET ROLE"]`,
`locations = ["YOUR TOWN", "remote"]`, `right_to_work = ["YOUR COUNTRY"]`. A search setting still holding
one (or the older template's "Your City") is an error, so `/vacancy` stops at `check-profile` rather
than gate on a value nobody chose. Placeholders that change no verdict (`[person]` name, email and
location, the example entry `EX`) are warnings. Neutral defaults ("no restriction": `max_office_days = 5`,
`min_salary = 0`, `hard_no = []`) are not placeholders. A real value that equals an example, such as
"data engineer", is never flagged (issue #8).

### 5.3 `knowledge.md`

```markdown
# Operations Data Analyst, Harbourline Freight

## Story
Free text: context, what you did, how, what came of it. Not citable; it is for you
and for writing facts.

## Facts
- [HF-F1] Built a daily Python job that loads 12 depot CSV exports into PostgreSQL.
- [HF-F2] The job replaced a manual copy-paste that took about 2 hours a day.
```

A fact is one checkable statement. IDs: `<PREFIX>-F<n>`.

### 5.4 `bullets.md`

```markdown
## Bullets

### HF-B1
Automated daily loading of 12 depot exports into PostgreSQL with Python, saving ~2 hours of manual work a day.
Relies on: HF-F1, HF-F2

## Do not say
- [HF-X1] Do not say "led": I built it alone but did not manage anyone.
- [HF-X2] Do not say Airflow: the job ran on cron.
```

Bullet IDs `<PREFIX>-B<n>`, each with `Relies on:` listing fact IDs of the same profile. Do-not-say IDs `<PREFIX>-X<n>`.

### 5.5 Authority order

When sources disagree, the higher one wins:

1. **Do not say** (a ban beats anything)
2. **Facts** in `knowledge.md`
3. **Bullets** in `bullets.md` (wording derived from facts)
4. **Manifest** `search` and `scoring` (preferences, not experience)
5. Story text (context only, never cited)

The vacancy text is the only source about the vacancy.

`pipeline.py check-profile` checks: unique prefixes, unique IDs, every `Relies on` ID exists, every file in the manifest exists, every bullet has at least one fact; types and ranges of the settings (levels from the ladder and at least one, `0 ≤ stretch_min ≤ apply_min ≤ 100`, office days 0–5, importance weights above 0, factors 0–1, no unknown weight names).

## 6. Vacancy Analyst

**Input**: `work/<id>/vacancy.md` (title, company, location, link, full text). Nothing else.
**Output**: `work/<id>/analysis.json`, schema `pipeline/schemas/analysis.schema.json` (version 3).

```json
{
  "schema_version": 3,
  "work_id": "2026-12-01-n3",
  "role": {"text": "data engineer", "quote": "Junior Data Engineer"},
  "requirements": [
    {"id": "E1", "kind": "essential", "category": "tool", "importance": "core",
     "importance_note": "In the title and the main duties.", "text": "SQL",
     "quote": "Strong SQL skills", "years": null},
    {"id": "D1", "kind": "desirable", "category": "tool", "importance": "minor",
     "importance_note": "Named once, as a plus.", "text": "dbt",
     "quote": "Experience with dbt is a plus", "years": null}
  ],
  "level": {"stated": "junior", "real": "mid",
            "quotes": ["3+ years building production pipelines"],
            "note": "Title says junior; years and ownership say mid."},
  "logistics": {
    "country": "UK",
    "locations": ["London"],
    "work_mode": "onsite",
    "office_days_per_week": 5,
    "sponsorship": "offered",
    "salary": {"min": null, "max": null, "currency": null, "period": null},
    "quotes": ["Able to work on site in our London office five days a week."]
  },
  "red_flags": [
    {"id": "RF1", "type": "level_mismatch", "quote": "3+ years", "note": "..."}
  ],
  "keywords": [{"term": "dbt", "req_ids": ["D1"]}],
  "summary": "One to three sentences."
}
```

- IDs: essentials `E1..`, desirables `D1..`, red flags `RF1..`.
- `category`: `skill | tool | experience | education | other` for what the person must know or have done; `location | work_mode | salary | right_to_work` for logistics. Logistics requirements are **not scored** as skills: gates and conflicts cover them, so nothing is counted twice.
- `importance`: `core` (the role is built on it: in the title or the main duties, said with "strong" or "expert", or repeated), `minor` (named in passing, one tool among many, a general trait), `standard` (the rest); `importance_note` says why, from the advert.
- `role`: the role the advert is for, in plain words and without the level (`data engineer`, `full-stack developer`), with a quote, usually the title. The Scorer compares it with `search.target_roles` (§7).
- `level.real` and `stated`: `entry | junior | mid | senior | lead | unclear`. This ladder is shared vocabulary; where the person stands on it is in their profile.
- `logistics.sponsorship`: `offered | not_offered | unclear`; salary as numbers with `period` `year | month | day | hour`.
- `red_flags[].type`: `level_mismatch | sponsorship | location | salary | agency | vague | other`.
- If the advert does not split essential and desirable, the Analyst decides and says so in `summary`.

**Checks by code** (`check-analysis`): schema; IDs unique and sequential; every quote (requirements, role, level, logistics, red flags) is found verbatim in `vacancy.md` (whitespace, case, curly quotes and dashes normalised); every `req_ids` entry exists; at least one essential; at least one requirement that is scored; salary min not above max.

## 7. Match Scorer

**Input**: `analysis.json`, the manifest (`search`, `scoring`, `experience`, and `person.location` only) and the knowledge/bullets files it lists.
**Output**: `work/<id>/match.json`, schema `pipeline/schemas/match.schema.json` (version 3).

```json
{
  "schema_version": 4,
  "work_id": "2026-12-01-n3",
  "assessments": [
    {"req_id": "E1", "status": "met", "evidence": ["HF-F1", "PB-F3"],
     "note": "SQL used daily in both."},
    {"req_id": "D1", "status": "missing", "evidence": ["HF-X2"],
     "note": "No dbt; scheduling was cron."}
  ],
  "conflicts": [
    {"field": "role", "severity": "soft", "note": "Back-end developer; target roles: full-stack developer."}
  ],
  "strengths": [{"text": "Hands-on PostgreSQL loading", "evidence": ["HF-B1"]}],
  "gaps": [{"text": "No orchestration tool", "req_ids": ["D1"]}],
  "summary": "One to three sentences."
}
```

- `status`: `met | partial | missing | unknown`. `met` and `partial` need ≥1 evidence ID (fact or bullet). `missing` may cite Do-not-say IDs.
- `partial` is the same thing at a smaller scale (a course or personal project for a work requirement, fewer years). A neighbouring tool is `missing` (PostgreSQL is not Snowflake), unless the advert itself allows alternatives ("or similar", "such as"). Without this, a missing core requirement could slip past the cap in §9 as `partial`. Base web technologies are the one exception the other way: work in a framework is evidence for what it is built on (TypeScript for JavaScript, React components for HTML, Tailwind for CSS), never the reverse, and a framework running on Node.js is not Node.js back-end work.
- `conflicts`: only what code cannot check, at most one per field. `field`: `role | hard_no`; `severity`: `hard` (rules the job out) or `soft` (a cost the person may accept). Location, work mode and office days, salary and right to work are checked by code (§8a); `hard_no` here is the advert saying a `search.hard_no` phrase in other words (code finds the exact phrase). `role`: the advert's role is not one of `search.target_roles` (the same role under another name is not a conflict); `soft` for a neighbouring role the person could do (back-end for a full-stack developer), `hard` for another line of work (front-end for a data engineer). Level is not the Scorer's: code compares it with `search.levels` (§9).
- The Scorer does **not** give a number or a verdict, and does not change the Analyst's importance.

**Checks by code** (`check-match`): schema; every requirement assessed exactly once; every evidence ID exists in the profile; Do-not-say IDs never used as evidence for `met`/`partial` or strengths; no field twice in `conflicts`; no logistics field in `conflicts` (code checks those); a `role` conflict only when the profile has `target_roles` and the advert's role is not one of them.

## 8. Stage 0: gates (code)

`pipeline.py gate <work_id>` runs after `check-analysis` and before the Scorer. A gate fires only when the case is clear from structured fields; anything unclear passes on.

| Gate | Fires when |
|---|---|
| `right_to_work` | the advert says sponsorship is `not_offered`, and the person `needs_sponsorship` or the job's country is not in `right_to_work` (UK and United Kingdom count as the same) |
| `hard_no` | a `search.hard_no` phrase appears in the advert as whole words, any case |
| `level` | `level.real` is more than `search.level_stretch` steps above the highest level in `search.levels` |
| `location` | the job needs office presence (`onsite`, or `office_days_per_week` ≥ 1), it names locations, none matches `search.locations` (plain word matching), and `relocate` is false |

Levels come from the profile only. With `levels = ["junior", "mid"]` and `level_stretch = 1`, a `lead` role (2 steps up) stops at the gate and a `senior` one goes on with a soft level conflict. A senior candidate writes `levels = ["senior", "lead"]`; nothing in code changes. A level below the person's lowest is a soft conflict, never a gate; `unclear` is neither.

`gate` writes `gate.json` (`fired`, `override`). When a gate fires, it also writes `result.json` (verdict `skip`, stage `gate`) and a short `report.md`, and the Scorer does not run. `gate --override` records the person's choice and sends the vacancy on; the report then says the gate was overridden. `check-match` refuses to run without `gate.json` or on a gated vacancy that was not overridden.

## 8a. Logistics (code)

`logistics()` in `pipeline.py` checks each logistics field of `analysis.json` against `search` and gives it a status:
`compatible`, `conflict` (with a severity) or `unknown`. Unknown is its own answer: when the advert does not say,
nothing is assumed either way, and the report shows it.

| Field | Compatible | Conflict | Unknown |
|---|---|---|---|
| `right_to_work` | sponsorship offered, or the job's country is in `right_to_work` and no sponsorship is needed | hard: sponsorship not offered, and the person needs it or the country is outside `right_to_work` | no country, or sponsorship not stated when it matters |
| `location` | fully remote, or the office is in `search.locations` (a town named in the advert, or the job's country, such as `UK`) | hard: office outside the places and `relocate` false; soft: `relocate` true, or hybrid with office days not stated | office needed but no town named; no word on office or remote |
| `work_mode` | the mode is in `work_modes` and office days are within `max_office_days` | soft: a mode not in `work_modes`, or more office days than `max_office_days` | `unclear`; hybrid with office days not stated (unless `max_office_days` is 5) |
| `salary` | the top of the range, as a year, is at least `min_salary`; or `min_salary` is 0 | soft: the top is below `min_salary` | no salary; a rate per day or hour (not turned into a year); another currency (not converted) |

A month is ×12; the currency is compared as a code (`£` is GBP) and a missing currency is taken as the profile's.
The gates (§8) use the same fields for the clear-cut cases; after `gate --override` the overridden field's
conflict is soft, since the person accepted it. Code conflicts cost points like the Scorer's (§9); unknown fields
cost nothing and are listed in the reasons and in the feature `logistics_unknown`.

## 9. Stage 2: aggregation (code)

Weights live in the profile (`[scoring.weights]`, §5.2):

```
weight(r)  = weights[r.importance] × (desirable_factor if r is desirable else 1)
got(r)     = weight(r) × {met: 1, partial: partial_factor, missing: 0, unknown: 0}
fit        = 100 × Σ got / Σ weight              (scored requirements only)
score      = max(0, round(fit − soft_conflict_penalty × soft conflicts))
```

Conflicts are the Scorer's (`role`, `hard_no`; `hard_no` always `hard`), the logistics conflicts from code (§8a), plus a soft `level` conflict from code when the real level is above the person's highest level or below their lowest.

**Verdict**:

1. Any hard conflict → `skip`.
2. A core essential `missing`, or a soft `role` conflict (a neighbouring role) → at most `stretch`.
3. `score ≥ apply_min` → `apply`; `≥ stretch_min` → `stretch`; else `skip`.

**Uncertain** (never with a hard conflict) when any of these holds:

- `score` is less than `uncertainty_margin` away from `apply_min` or `stretch_min`;
- requirements with status `unknown` carry over 20% of the total weight;
- rule 2 capped an `apply` at `stretch` (the reason says which: a core essential or the role);
- the verdict changes when at most `uncertainty_steps` scored requirements (default 1) each move one status step (`met` ↔ `partial` ↔ `missing`, `unknown` → `partial`). Two Scorer runs on the same vacancy can differ by about that much, so a verdict that one step would flip is not trusted.

**Fit and evidence are kept apart.** `unknown` counts as 0 in the score, so the score stays cautious: the profile does not show it. But "the profile says nothing" is not "the candidate lacks it", so when any requirement is `unknown` the reasons add an evidence line: the share of the requirement weight the profile answers (`1 − unknown_share`), the fit on that part (`fit_known`), and how many points of fit the unknowns could add if met (`fit_ceiling − fit`). When the unknowns alone could change the verdict (all of them `met` gives another verdict, with the same conflicts and caps), a further line names them as **worth asking the candidate about**, and the feature `unknown_can_change` is true. Otherwise asking would not change the decision, which is the interview's own rule (§16.6). This is shown, not scored: it never moves the score, the verdict or `certain`.

```
fit_known   = 100 × Σ got (requirements not unknown) / Σ weight (requirements not unknown)   (null if none)
fit_ceiling = fit + 100 × Σ weight (unknown) / Σ weight
```

**Stability**: code also tries up to two such steps and adds a line to the reasons: "the verdict holds for any 2 status steps", or which steps change it. One step on a standard requirement is worth about 4–5 points in a typical advert, more in a short one.

`result.json` holds the verdict, the formula verdict, the score, `certain` with the reasons when it is not, the conflicts, and the **features**: `fit`, `fit_known`, `fit_ceiling`, `score`, `core_missing` (count), `essential_met_share`, `desirable_met_share` (null without desirables), `unknown_share`, `unknown_can_change`, `soft_conflicts`, `hard_conflicts`, `level_gap` (real level minus the highest level in `search.levels`; null when unclear), `role_conflict` (0 none, 1 soft, 2 hard), `steps_to_change` (1 or 2; null when two steps do not change the verdict), `logistics_unknown` (logistics fields the advert does not say enough about). It also holds `logistics`, the status of each field (§8a), and `versions` (§11).

`report.md` (written by code): title, company, place, work mode and salary, link, verdict and score with the reasons, certainty, a requirements table with importance (or "not scored"), status and cited evidence (ID + text from the profile), a logistics table (status of each field, §8a), conflicts with their source, red flags, strengths, gaps.

## 10. Stage 3: Verdict Judge (LLM, only when uncertain)

Agent **verdict-judge** (`opus`, Read and Write). Input: `vacancy.md`, `analysis.json`, `match.json`, `result.json`, `evidence.json` and the profile's `search` and `scoring` tables; not the experience files. Output: `judge.json`, schema `pipeline/schemas/judge.schema.json`:

```json
{
  "schema_version": 1,
  "work_id": "...",
  "verdict": "stretch",
  "confidence": "medium",
  "reasons": [
    {"text": "Airflow is core, but the cron and GitHub Actions scheduling is close.", "refs": ["E3", "HF-F3", "BS-F4"]}
  ],
  "agrees_with_formula": false
}
```

**Evidence bundle.** When `check-match` finds the formula uncertain, code writes `evidence.json`: the text of every profile item the Scorer cited (assessments and strengths), in that order, then the facts a cited bullet relies on (`cited: false`). Each item carries its `kind`, `entry`, `sources` from the interview (`CV`, `P`), `relies_on` and `cited_for` (requirement IDs); `entries` gives each entry's title, org, `type` (job, project, course, ...) and dates. The judge can then see whether a fact really carries its status, for example a course lab cited as `met` for work experience, without reading the whole profile and re-interpreting it. A certain result writes no bundle; a new `check-match` or `gate` removes an old one.

**Checks by code** (`check-judge`): runs only when `result.json` is uncertain; schema (1–3 reasons, each citing at least one ID); every ref is a requirement, a red flag or a profile ID the Scorer cited in `match.json`; never `apply` with a hard conflict; `agrees_with_formula` matches the two verdicts.

The report then **recommends the judge's verdict**, with the formula's verdict, score and uncertainty next to it, and the judge's reasons. The person decides either way. A new `check-match` removes an old `judge.json`.

## 11. Stage 4: decisions and calibration

Each line of `work/decisions.jsonl` holds the decision, who made it, the recommended verdict, the stage (`gate | formula | judge`), the formula and judge verdicts, `certain`, the score, the features and `versions`. Labelled data is collected from the first decision.

`versions` says what produced the result, so decisions made before and after a change are not mixed by mistake:

- `result`: the `result.json` format;
- `schemas`: the `schema_version` of each agent output that was used (`analysis`, `match`, `judge`);
- `agents`: for each agent that ran, the `model` from its card and `card`, a short hash of the card (a changed prompt gets a new hash);
- `code`: a short hash of `scripts/pipeline.py`, which holds the gates, logistics and score formula;
- `settings`: a short hash of the profile's `search` and `scoring` tables.

A vacancy stopped at the gate lists only the Analyst. Older lines without `versions` hold `null`.

`calibrate` comes later, once there are about 20 decisions:

- fits a logistic regression (standard library, a few features, regularised towards the current weights) of "the person applied" on the features;
- prints how often each verdict matched the person's decision, and suggested weights;
- changes nothing by itself: the person copies the weights into `[scoring.weights]`.

Known bias: the person only labels what the pipeline showed. Gated vacancies are shown at CP1 too, so they get labels.

## 12. Files

```
pipeline/roles.md                      # overview of the roles and the coordinator's steps
pipeline/schemas/analysis.schema.json
pipeline/schemas/match.schema.json
pipeline/schemas/judge.schema.json
pipeline/schemas/candidate.schema.json, description.schema.json   # collector output, one line each
.claude/agents/vacancy-analyst.md      # model, tools, card; paths are placeholders
.claude/agents/match-scorer.md
.claude/agents/verdict-judge.md
.claude/commands/vacancy.md            # /vacancy: the coordinator steps for one vacancy
scripts/pipeline.py                    # prepare, check-profile, check-analysis, gate, check-match,
                                       # check-judge, decide, eval
scripts/profile_store.py               # reads manifest + markdown IDs
scripts/schema_check.py                # stdlib validator for the JSON Schema subset we use
scripts/output_check.py                # data-quality check of the collector's day files
tests/test_pipeline.py, test_profile_store.py, test_schema_check.py   # pytest
templates/profile/profile.example.toml
templates/profile/experience/_template/{knowledge.md,bullets.md}
examples/alex/                         # fictional demo candidate, complete
examples/vacancies/                    # invented demo adverts (not copied from real ones)
examples/golden/                       # expected results for eval
docs/spec_v1.md
work/                                  # per-vacancy output; ignored by git
  <work_id>/ vacancy.md meta.json analysis.json gate.json match.json evidence.json judge.json
             result.json report.md
  decisions.jsonl
profile/                               # real profile; ignored by git
```

Roles:

| Role | Model | Tools | Sees |
|---|---|---|---|
| Coordinator | session model | all | everything; runs scripts, starts subagents |
| Vacancy Analyst | `sonnet` | Read, Write | `vacancy.md`; writes `analysis.json` |
| Match Scorer | `opus` | Read, Write | `analysis.json`, profile minus contacts; writes `match.json` |
| Verdict Judge | `opus` | Read, Write | the work folder, `search` and `scoring`; writes `judge.json`; only when uncertain |

Each agent's rules live in its file in `.claude/agents/` only; `pipeline/roles.md` gives the overview and links to them. Cards say what the role does, its input, output, rules and the reply format. No change history.

Still stdlib-only Python 3.12; no new packages.

## 13. Privacy

README gets a section:

- This repository is public. **Never put real data here.** For your own search, click **Use this template** and make a **private** repository. A fork of a public repository is public, and so are its Actions logs and artifacts.
- `profile/` and `work/` are ignored by git; keep them that way.
- Run the agent stages **locally** (Claude Code on your machine). Never in GitHub Actions on a public repository: logs and artifacts are public there.
- The collector may run in Actions; it reads no personal data.
- Demo data in `examples/` is invented: the person, employers, projects and adverts.

The repository owner has to tick "Template repository" in Settings for the button to appear.

## 14. Tests and golden set

**Unit tests** (run in CI with the collector tests; no LLM, no keys):

- profile: good demo profile passes; broken fixtures fail with clear errors (duplicate ID, dangling `Relies on`, missing file).
- schema validator: required fields, enums, types, patterns.
- `check-analysis`: a quote not in the advert, a duplicate ID, a keyword pointing to a missing requirement.
- `check-analysis` also: a logistics quote not in the advert, a missing importance, only logistics requirements.
- `check-match`: an invented evidence ID, an unassessed requirement, a Do-not-say ID cited as proof, a conflict field twice, a logistics conflict from the Scorer.
- logistics: each field compatible, conflict or unknown (§8a), including day rates, other currencies, monthly salaries, hybrid with no office days, no country, an overridden gate.
- gates one by one, including levels set by the profile (a senior candidate is not stopped by a lead role), the override flow.
- aggregation: thresholds, the uncertainty margin and the status-step check, importance and desirable weights, the core cap, unknown share, logistics not scored, soft and forced-hard conflicts, level conflicts, weights from the profile, the features.
- `check-judge`: only when uncertain, refs exist, no `apply` with a hard conflict, `agrees_with_formula`.
- `decide`: writes decisions with the features, and the exclude line once.
- `compare`: two Scorer runs on the same analysis, the differing statuses and what each costs.

**Golden set** (`examples/golden/`, run by hand with `pipeline.py eval`, costs tokens):

- 5 invented adverts for Alex: a clear `apply` (Kestrel), a `stretch` (Brightwater), a "junior" title that is really mid with a London office five days a week, which must stop at the location gate (Orrery), a borderline one that must come out uncertain and reach the judge (Fernhollow), and a junior front-end role that fits on level, place and right to work but is another line of work, so the role check must make it `skip` (Larkspur).
- `role_conflict`: the allowed role conflict (`none`, `soft`, `hard`), so a role outside `target_roles` is caught and one inside is not.
- For each: expected essential requirements (matched by keywords), expected importance of key requirements, expected `level.real`, the stage the run ends at, certainty, expected verdict (one or a list), and requirements that must come back `missing` (Snowflake for Fernhollow, Airflow for Brightwater).
- Traps for the Scorer: a requirement Alex only has close to (Airflow vs cron, banned by `HF-X2`) must not come back `met`.
- `eval` prints `ok` or `FAIL` per check, `NOT RUN` for an advert with no run and `STALE` for a run made by older code (its `result.json` has another `schema_version`), which it does not check; the other adverts are still checked. Any `FAIL`, `NOT RUN` or `STALE` makes it exit 1.

**Scorer spread**: to see how far two runs differ, copy `match.json` aside, run the Scorer again and `pipeline.py compare <work_id> <copy>`. Each status that flips on the same evidence points at a card rule that reads two ways; fix the rule and add the case to the golden set.

Seeded false facts in a CV are for the profile auditor: see the golden interview in §16.9.

## 15. Decisions

1. **Manifest format: TOML** (`profile.toml`, standard-library `tomllib`): no parser of our own, no dependency.
2. **Score and verdict: by code** from the agents' narrow answers (§9). The Scorer never gives a number or a verdict. The whole verdict is not handed to an LLM (§1); an LLM judge looks only at uncertain cases.
3. **Agents run as Claude Code subagents** (`.claude/agents/`), coordinated by the main session. No API key or package needed.
4. **`decide skip`** writes `work/decisions.jsonl` and adds the link to `settings/exclude.txt`.
5. **Judge at CP1**: the report recommends the judge's verdict and shows the formula's verdict and score next to it, with the judge's reasons.
6. **Location gate** uses plain text matching. Nearby towns go into `search.locations` by hand. A gated vacancy is still shown at CP1.
7. **Levels live in the profile**: `search.levels` and `search.level_stretch` decide the level gate and conflicts; code keeps only the shared ladder.
8. **Languages**: the interview is in the person's language; the profile (facts, bullets, Do not say)
   is written in English, the language of the CVs and adverts. The interviewer translates and shows
   the English draft for confirmation.
9. **interview.md is optional**. With it, `check-profile` checks the source of every fact; a profile
   written by hand is checked as now.
10. **profile-auditor runs on `opus`**: overclaims are subtle, and it runs once per entry.
11. **Demo**: an invented CV and invented interview logs for Alex (`examples/alex/source/`, an
   `interview.md` per entry), so `/profile` can be tried without real data and the golden interview
   has a reference.
12. **Roles are checked against `target_roles`**: the Analyst names the advert's role, the Scorer says
   whether it is one of the person's target roles, a neighbour (soft: at most `stretch`) or another
   line of work (hard: `skip`); code checks the conflict against the profile and caps the verdict.
   Found in the rehearsal: a data engineering vacancy scored `apply` for a full-stack candidate.
13. **Agent spread is handled, not hidden**: the Scorer is not repeatable, so code checks whether one
   status step would change the verdict and sends such cases to the judge; `compare` shows what
   differs between two runs; each status that flips on the same evidence becomes a sharper card rule.
14. **Logistics are checked by code, not by the Scorer**: work mode, office days, salary, place and
   right to work are compared with `search` by `logistics()` (§8a), each field `compatible`, `conflict`
   or `unknown`. An LLM does not do what code can compute, and an advert that says nothing is shown as
   unknown, not as compatible.
15. **The interview drafts first and asks only blocking questions** (§16.6): a missing detail is
   written around, not asked about; only what decides whether a claim is true is asked. Truth is
   protected by the drafting rules, Do not say and the auditor, not by the number of questions.
16. **The judge reads the cited facts, not the whole profile** (§10): code gives it `evidence.json`,
   the text, entry type, dates and sources of every item the Scorer cited. It can then question a
   status its fact does not carry, which `match.json` alone (IDs only) did not allow, without the
   tokens and the room for re-interpretation that the whole profile would bring. It may cite only
   profile IDs the Scorer cited.
17. **Fit and evidence coverage are shown apart** (§9): the score counts `unknown` as 0 and stays
   cautious, but the report shows how much of the advert the profile answers, the fit on that part
   and the most the unknowns could add, and names the unknowns only when they could change the
   verdict. A low score from missing evidence is then not read as a poor fit, and questions to the
   candidate are asked only where the answer matters. Coverage is not scored: a new lever on the
   verdict would need calibration first (§11).

## 16. Profile interview

How a person gets from an old CV to a profile that passes `check-profile` (§5). The guide for people
is [profile_guide.md](profile_guide.md).

### 16.1 Goal

Get a person from "I have an old CV" to a profile that passes `check-profile` and that the pipeline
can trust. That means facts with scope and numbers, bullets built only from facts, and a Do not say
list that stops overclaims.

A CV alone is too thin for this. It makes claims without numbers, hides the person's own part behind
"contributed to", lists skills with no job behind them, and sometimes contradicts itself. The step
between a CV and a profile is an **interview**: the person tells what they did, and the interviewer
asks only about what is missing.

### 16.2 Principles

| Principle | What it means here |
|---|---|
| Draft first, ask only when necessary, never invent | Every fact comes from the CV or from the person's own words. A missing detail is not a guess and not a question: the claim is written in its weaker true form. Only a question without which a claim cannot be worded truthfully is asked (§16.6) |
| The person confirms | Drafts are shown before anything is written. A fact the person did not confirm is not written |
| One entry at a time | One job, project or course per interview round. It can stop and resume another day |
| Every fact has a source | A sources table per entry records where each fact came from (§16.5) |
| A fresh reader checks | An auditor that did not take part in the interview reads the drafts for overclaims (§16.8) |
| Contacts stay in one place | Name, email and phone go only to `[person]`; never into source notes, facts or bullets |
| Local only | Everything is in `profile/`, which git ignores |

### 16.3 Flow

```
/profile
  1. import:     the person pastes a CV (or gives a file) ──> profile/source/cv_original.md
                 (contacts removed) ──> proposed entries: prefix, title, org, type, dates
                 ──> the person confirms the list ──> profile.toml [[experience]] blocks
  2. search:     questions for [search]: roles, levels, level_stretch, places, office days,
                 relocate, salary, right to work, sponsorship, hard_no ──> profile.toml
  3. per entry:  free story ──> draft ──> blocking questions only (§16.6) ──> interview.md
                 ──> draft facts, bullets, Do not say ──> the person confirms or edits
                 ──> knowledge.md, bullets.md
  4. audit:      [profile-auditor] reads source, interview.md and drafts ──> audit.json
                 ──> check-audit ──> the person accepts or rejects each finding
  5. check:      pipeline.py check-profile (with sources) ──> done, or back to step 3
```

The person can run any step on its own: `/profile import`, `/profile search`, `/profile entry HF`,
`/profile audit HF`, `/profile status` (which entries are done, which questions are open).

### 16.4 Who does what

| Part | Kind | Why there |
|---|---|---|
| `/profile` | the main session, following a command card | An interview is a conversation of many turns. A subagent runs once and returns, so it cannot hold one |
| profile-auditor | subagent (`opus`, Read and Write) | It needs a fresh context: the interviewer has heard the person's story and reads the drafts kindly |
| `pipeline.py` | code | Format, IDs, `Relies on`, the source of every fact, the auditor's references |
| The person | | Tells, answers, confirms. Nothing is written without them |

The person may type or dictate (the system dictation turns speech into text in the chat); the
interviewer treats both the same.

### 16.5 Files

```
profile/
  profile.toml
  source/cv_original.md          # the CV as pasted, contacts removed
  experience/<entry>/
    interview.md                 # sources table, open (blocking) questions, questions for later
    knowledge.md                 # story + facts (format unchanged)
    bullets.md                   # bullets + Do not say (format unchanged)
    audit.json                   # the auditor's findings and the person's answers
```

`interview.md`:

```markdown
# Interview log: Operations Data Analyst, Harbourline Freight (HF)

| Topic | Answer | Source | Facts |
|---|---|---|---|
| Daily load | Python script loads the CSV exports of 12 depots into PostgreSQL | CV, P | HF-F1 |
| Time saved | Replaced about 2 hours of copy-paste each working day | P | HF-F2 |
| Scheduling | cron on an on-premises server; never Airflow | P | HF-F3, HF-X2 |

## Open questions

- Did the alerting run for the depots in production, or only in a trial?

## Could ask later

- Who uses the weekly reports, and how often?
```

- `Source`: `CV` (the source CV), `P` (the person said it in the interview), or both.
- `Facts`: the fact and Do not say IDs the row backs.
- An open question is a line under `## Open questions`: a blocking question (§16.6). The claim it
  blocks stays out, or in its weaker true form, until it is answered; answering moves it into the
  table. Open questions are warnings.
- A line under `## Could ask later` is a detail that would only strengthen a claim (a number, team
  size, a link). It is never a warning and never holds the profile up.

### 16.6 Interview

The person first tells the story of the entry in their own words. The interviewer drafts from the
story and the CV, then asks only **blocking** questions: those without which a claim cannot be
worded truthfully. At most three at a time, usually one or two rounds per entry.

| Blocking: asked now | Not blocking: not asked, the claim is written without it |
|---|---|
| The kind of experience (work, personal project, course) when the wording depends on it ("production", "commercial") | Numbers and scale, team size, users |
| Their own part when the CV says "led", "owned", "managed", "designed", or a team result reads as theirs | Exact frequency, when a neutral word fits |
| A contradiction between the CV and the story, or within the CV | Proof links, tool versions |
| A CV claim with nothing behind it that the person wants to keep (skills-list items grouped into one question) | The result, when the action stands on its own |
| A missing title or dates | |

Non-blocking details go under `## Could ask later` only when they would clearly strengthen a bullet
the person is likely to use; if the person volunteers them, they are used. The reason: on real CVs an
interviewer that asked about every gap turned the profile into a questionnaire the person could not
finish. A finished, truthful profile is worth more than a complete one.

What a good story covers (a guide for the interviewer, not a checklist of questions):

1. Title, organisation, dates (YYYY-MM), place and work mode; contract or permanent.
2. Context: what the product or team did, for whom, how big (users, data, traffic, team size).
3. Their own part, as opposed to the team's.
4. Scale and numbers: how many, how often, how fast, how much saved or improved.
5. Result: what changed because of the work; who uses it; is it still in use.
6. Tools: which they used themselves, and how much (daily, now and then, once).
7. Responsibility: did they lead, mentor, review, own on-call, talk to users or clients? The real scope.
8. Proof: a link, a repository, a talk, a certificate; can it be shown (NDA)?
9. Limits: what a reader might assume but is not true.

Also:

- **Every CV line about this entry** is traced. Each claim becomes a fact, a Do not say item, a
  blocking question, or nothing (the person does not want to keep it). Skills-list claims with no
  entry behind them are asked about together, in one question ("where did you use Docker,
  Kubernetes and Go?"). If there is no answer, they stay out.
- **Contradictions** in the CV are asked about before any fact is written.
- **No leading questions with numbers in them.** Ask "how many users?", never "about 100 users?".
- The interview is held in the person's language. Profile text is written in English (§15,
  decision 8); the person confirms the English draft.

### 16.7 Drafting rules

- One fact = one checkable statement: what the person did, with a number, a name or a result when
  there is one. A fact without a number is fine. Vague words that a reader would take as more
  ("high traffic", "various organisations") go to the story, or the fact keeps only what is known.
- Facts say what the person did; team work is written as "the team ...".
- Daily and occasional use are kept apart ("used C# now and then").
- A bullet says no more than its `Relies on` facts. Numbers in a bullet must be in a fact. Wording
  is free: stronger verbs, several facts merged into one line, a general name for what the facts show
  ("ETL pipelines" for facts about loading and transforming data). Adding a number, a scope, a
  responsibility ("led"), an environment ("production") or a tool the facts do not have is not.
- Do not say comes from the interview: a CV phrase that turned out larger than the truth, a tool they
  only read about, "led" without reports, "production" for a learning project, any number nobody
  measured. Each item says what is true instead.
- A CV bullet often splits into a true fact and a Do not say item. Both are written.

### 16.8 profile-auditor

**Input**: `profile/source/cv_original.md`, the entry's `interview.md`, `knowledge.md` and `bullets.md`.
Not `[person]`, not other entries. **Output**: `<entry>/audit.json`:

```json
{
  "schema_version": 1,
  "entry": "HF",
  "findings": [
    {"id": "A1", "target": "HF-B3", "kind": "bullet_exceeds_facts",
     "note": "Says 'before reports run'; HF-F5 says only that the checks email the team.",
     "suggestion": {"action": "edit", "text": "Added data checks that email the team when a depot file is missing or short."}}
  ],
  "summary": "One to three sentences."
}
```

- `kind`: `unsupported` (no source row backs it), `overclaim`, `vague`, `contradiction`,
  `bullet_exceeds_facts`, `missing_do_not_say` (a CV phrase the interview showed to be overstated that
  has no Do not say item), `contact_leak`.
- `suggestion.action`: `edit`, `move_to_story`, `add_do_not_say`, `ask`, `remove`. The auditor
  prefers a fix the person can accept with one word (`edit` to the weaker true wording); `ask` only
  for a blocking question (§16.6). A missing metric is never a finding. The person answers the
  findings together, not one at a time.
- The auditor changes no file but `audit.json`. The person accepts or rejects each finding; `/profile`
  applies the accepted ones and writes the answer into `audit.json` (`"decision": "accepted" |
  "rejected"`).

**Checks by code** (`check-audit <entry>`): schema; every `target` is an existing ID of this entry;
finding IDs run `A1, A2, ...`.

### 16.9 Tests and golden set

- **Unit tests** (no LLM): interview-log parsing, sources, contact leaks, `check-audit` and `profile-status`, on fixtures.
- **Golden interview** (by hand, costs tokens): an invented CV with planted traps (a skill with no
  job, a "led" with no reports, a contradiction, a number nobody measured) and a script of the
  person's answers. Expected: each trap ends as a question, a Do not say item or a corrected fact; no
  fact without a source; the auditor finds a planted bullet that exceeds its facts; and no question
  is asked that only adds a number or a detail (a missing metric is written without it).
