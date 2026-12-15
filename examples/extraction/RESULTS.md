# Results of the extraction eval

One section per run, newest first. Numbers and short descriptions only: the adverts, labels and runs
are real people's text and stay in the git-ignored `evals/extraction/`. Intervals are 95% Wilson.

## 2026-12-15, duties are not requirements, same 25 adverts, branch `requirement-split`

Two changes to the Analyst card are measured together: duties are no longer copied in as requirements
(new), and a required right to work, nationality or clearance reads as sponsorship `not_offered`
(added on `analyst-level`, first measured here). Same set, same blind labels, 50 new runs (10 on
11 December, 40 on 15 December), failed checks: 0. The same caveat applies: these adverts are the
ones the problem was found on.

**The split improved; decisions got worse.**

| | Before | After |
|---|---|---|
| Essential requirements found | 155/159 | 156/159 |
| Items: Analyst / label | 312 / 159 | 272 / 159 |
| Extra items matching no label | 54 | 10 |
| Core extra | 66 | 17 |
| Core lost | 5/62 | 9/62 |
| Demoted to desirable | 0 | 2 |
| Worst share shift | 39 points | 24 points |
| Adverts with a decision-changing error | 2/25 (8%, 2–25%) | 6/25 (24%, 11–43%) |
| level correct | 21/25 | 20/25 |
| sponsorship correct | 24/25 | 22/25 |
| Stability | 25/25 | 23/25 |

The six adverts with a decision-changing error:
- Three ask for security clearance and are labelled `unclear`; the Analyst now answers `not_offered`,
  so the right-to-work gate fires under `visa`. The "sole UK nationality" advert the rule was written
  for is now right.
- Two senior roles now read as `unclear`, so the level gate no longer fires. Both were right in the
  two earlier evals. Likely cause, not proven: the Analyst stops using duties as evidence of level too.
- The borderline office-days advert from the first run.

**Changed after this run, not rerun:** the card now says that duties still count as evidence for the
level and for `core`, and that security clearance alone, or a nationality limit on only some posts,
is `unclear`. The numbers above are for the card before these two fixes; their effect is not measured.

## 2026-12-09, level rules in the Analyst card, same 25 adverts, branch `analyst-level`

Change: `level.real` in `.claude/agents/vacancy-analyst.md` now spells out the ladder the labels use
(years, mentoring, ownership, managing people) and says when to answer `unclear` instead of falling
back to `mid`. Nothing else in the card changed. Same set, same blind labels, 50 new runs, failed
checks: 0. The first runs are kept locally as `runs-v1/`.

**Caveat:** the problem was found on these 25 adverts, so the gain measured on them is optimistic.
A clean number needs adverts the card was not written against.

| | Before | After |
|---|---|---|
| Adverts with a decision-changing error | 4/25 (16%, 6–35%) | 2/25 (8%, 2–25%) |
| of them from level | 3 | 0 |
| level correct | 18/25 (72%, 52–86%) | 21/25 (84%, 65–94%) |
| level errors | 4 invented `mid`, 3 one step too low | 3 missed (`unclear` for a labelled `mid`), 1 invented `mid` |
| Essential requirements found | 155/159 | 155/159 |
| Items: Analyst / label; core extra | 327 / 159; 58 | 312 / 159; 66 |
| Stability | 25/25 | 25/25 |

- Every level error now points to `unclear`, which passes the gates, so none changes a decision.
- The two decision-changing errors left: the borderline office-days advert from the first run, and a
  new one: on the advert asking for "sole UK nationality" both new runs answered sponsorship
  `unclear` where the first run said `not_offered`, so under `visa` the right-to-work gate no longer
  fires. The card's sponsorship rule did not change; this is run-to-run variation the old runs
  happened to get right.
- Other new single-field misses, none changing a decision: a district added to the office town, a
  `day` period with no figure ("competitive day rate").

## 2026-12-09, 25 real adverts, 2 runs each, branch `extraction-eval`

Set: 25 UK and abroad adverts from a collector run of 3–4 December 2026 (dataengineeringjobs, reed,
greenhouse), 15 drawn at random with seed 1 and 10 picked as hard. Labelled blind by one person
before any run. Analyst: the `vacancy-analyst` card with its own model, through `claude -p`. Runs: 50,
failed checks: 0. Presets as in [docs/extraction_eval.md](../../docs/extraction_eval.md), town London.

### Decision-changing errors

| Part | Adverts with any | strict | relaxed | visa | mid |
|---|---|---|---|---|---|
| all | 4/25 (16%, 6–35%) | 3/25 | 2/25 | 2/25 | 2/25 |
| random | 2/15 (13%, 4–38%) | 2/15 | 1/15 | 1/15 | 1/15 |
| hard | 2/10 (20%, 6–51%) | 1/10 | 1/10 | 1/10 | 1/10 |

The four adverts:
- Two senior roles read as **mid** (one random, one hard). The level gate fires on the label and
  passes on the Analyst's answer under strict, relaxed and visa, so a junior/mid searcher would see a
  senior role.
- A role that manages team members, labelled **lead**, read as **senior** (hard). Under `mid` the
  gate fires on the label (two steps up) and passes on the Analyst's answer (one step, inside
  `level_stretch`).
- A hybrid role whose office days are "about 2–3, later 1–2", labelled with no number; the Analyst
  wrote 2 (random). With a number the location gate fires for a London searcher; with none it passes
  as a soft conflict. The Analyst's reading is defensible: this is where the label rule ("a number
  only when stated") and the gate's leniency meet.

### Fields

| Field | All | Random | Hard | Errors |
|---|---|---|---|---|
| work_mode | 25/25 (87–100%) | 15/15 | 10/10 | |
| office_days | 24/25 (80–99%) | 14/15 | 10/10 | 1 invented (the hybrid role above) |
| sponsorship | 25/25 (87–100%) | 15/15 | 10/10 | |
| country | 24/25 (80–99%) | 14/15 | 10/10 | 1 invented: UK for a role offered in three countries |
| locations | 24/25 (80–99%) | 15/15 | 9/10 | 1 wrong: header town added to the three towns in the text |
| salary min, max, currency, period | 25/25 each | 15/15 | 10/10 | |
| level | **18/25 (72%, 52–86%)** | 10/15 | 8/10 | 4 invented (`mid` where the label says `unclear`), 3 one step too low |
| role | 25/25 (87–100%) | 15/15 | 10/10 | |

`level` is the weak field. The Analyst never answers `unclear` and leans one step low on senior
roles; every level error points the same way.

### Requirements (essential)

| Part | Found | Core lost | Items: Analyst / label | Core extra | Worst share shift |
|---|---|---|---|---|---|
| all | 155/159 (97%, 94–99%) | 4/62 (6%, 3–15%) | 327 / 159 | 58 | 34 points |
| random | 88/90 (98%, 92–99%) | 4/36 (11%, 4–25%) | 201 / 90 | 38 | 34 points |
| hard | 67/69 (97%, 90–99%) | 0/26 (0%, 0–13%) | 126 / 69 | 20 | 30 points |

- Not found: security clearance in three adverts (the label lists it as a requirement; the Analyst
  leaves it out of requirements), and one keyword list that the Analyst split into duties.
- The Analyst lists about twice as many essential items as the label: it turns duties from the role
  description into requirements and marks `core` far more often. Nothing was demoted to desirable.
  The cost is the split: one label requirement can be worth up to 34 points of the fit more or less
  than in the label's split.

### Stability

Both runs agree on every gate and logistics answer under all presets: 25/25 (87–100%).

### Scoring fixes made before these numbers

Two comparison artefacts were fixed in `evals/extraction.py` and covered by tests: role titles now
compare without hyphens and with developer = engineer (was 22/25), and a blank office-days count on
a fully remote role equals 0 (was 23/25). Decisions did not change.

### What to look at next

1. Level: tell the Analyst when to answer `unclear` and what makes a role senior; this is the only
   source of decision-changing errors besides one borderline label.
2. Requirement split: duties counted as requirements and liberal `core` move the score more than any
   missed requirement does.
