# Extraction eval: how well the Vacancy Analyst reads real adverts

Status: agreed on 8 December 2026 and built (`evals/extraction.py`, tests in
`tests/test_extraction.py`, an invented set in `examples/extraction/`). No real set has been labelled yet.

## Why

The golden set (`examples/golden/`, 57/57 checks) uses 5 invented adverts written for one demo
candidate, and it does not check logistics at all. It shows the pipeline works on those cases, not how
often the Analyst reads a real advert wrongly. The Analyst's output feeds the gates and the logistics
checks directly, so one wrong field can stop a fitting vacancy or hide a conflict. This eval measures
that on real, hand-labelled adverts.

Only the Analyst is measured. The Match Scorer needs a profile and gets its own eval later (on the
demo profile `examples/alex`).

## What is measured

1. **Single-answer fields**, each against the human label:
   - logistics: `work_mode`, `office_days_per_week`, `sponsorship`, `country`, `locations`,
     `salary.min`, `salary.max`, `salary.currency`, `salary.period`;
   - `level.real` (primary: on the same side of the level gate's line; secondary: exact value);
   - `role.text` (the same line of work, judged with the label's list of accepted names).
2. **Errors by direction**, for every field:
   - *missed*: the advert says it, the Analyst wrote `unclear` / null;
   - *invented*: the advert does not say it, the Analyst gave a value;
   - *wrong*: both have a value and they differ.
   Invented values matter most: `unclear` passes every gate, an invented `onsite`, town or
   `not_offered` can stop a vacancy.
3. **Decision-changing errors, counted by code.** The label is turned into a reference
   `analysis.json`. `gates()` and `logistics()` from `scripts/pipeline.py` run on the reference and on
   the Analyst's output, under a few fixed search settings (below). Every difference in a gate firing
   or in a conflict's presence or severity is one decision-changing error. No LLM, no private profile.
4. **Requirements** (essential ones, and which of them are core):
   - found: label items the Analyst also has; extra: Analyst items with no label item;
   - core agreement: of the label's core items, how many the Analyst marked core, and the reverse;
   - granularity: the Analyst's item count against the label's, and how far that alone would move
     the fit (same statuses, different split).
5. **Stability**: each advert is analysed twice. What is reported is how often the two runs disagree
   on a gate or a conflict, not on raw fields.

## The set

- About 25 adverts, two parts reported separately:
  - **random** (~15): drawn with a fixed seed from adverts with a full text in a collector run;
  - **hard** (~10): picked by the person: "junior" in the title over a mid-level text, hybrid with
    the days only in the body, salary per day or pro rata, a header town that differs from the text,
    sponsorship stated, agency adverts.
- Numbers come with a 95% Wilson interval: on 25 adverts, 23 right (92%) means roughly 75–98%, and
  "no decision-changing errors" means at most about 13%.
- Real adverts are other people's text: the adverts, the labels and the runs stay in a git-ignored
  folder (`evals/extraction/`). The repository gets the script, this design, the label format, 3
  invented example adverts with labels (`examples/extraction/`) and offline tests of the scoring
  code. [`examples/extraction/RESULTS.md`](../examples/extraction/RESULTS.md) gets numbers and short
  descriptions of errors, never advert text.

## Blind labelling

The person labels an advert before any Analyst output for it exists. The script enforces it: `run`
refuses an advert whose label is not marked `done = true`, and `score` refuses runs made before the
label was finished. Optional self-agreement check: label 5 adverts again a few days later without
looking, and report how often the person agrees with themself.

## Label format (`label.toml`, one per advert)

```toml
done = true

[logistics]
work_mode = "hybrid"            # remote | hybrid | onsite | unclear
office_days_per_week = 2        # omit when not stated
sponsorship = "unclear"         # offered | not_offered | unclear
country = "UK"                  # omit when not stated
locations = ["Bristol"]         # office towns; [] when none is named

[logistics.salary]              # omit the table when there is no salary
min = 32000
max = 38000
currency = "GBP"
period = "year"                 # year | month | day | hour

[level]
real = "junior"                 # entry | junior | mid | senior | lead | unclear

[role]
accepted = ["data engineer", "analytics engineer"]

[[requirement]]
quote = "Strong SQL, including window functions"   # word for word from the advert: the anchor
core = true
kind = "essential"              # essential | desirable
```

Labelling rules, fixed before the first run:

- `unclear` / omitted is a valid label: if the advert does not say, the right answer is "not said".
- Salary: the base pay only (no bonus, OTE or benefits); "£35k" is 35000; "up to £40k" is max 40000
  with no min; a single figure is both min and max; "pro rata" keeps the stated figure and period.
- Header against text: `vacancy.md` has header lines from the feed (Location, Salary). When the
  header and the advert text disagree, the label follows the advert text, and the conflict is noted
  in a `note` line; these adverts go into the hard part.
- `years` is not labelled: the code does not use it today (a separate task decides whether to use it
  or drop it from the schema).

## Matching requirements

Both the label and the Analyst quote the advert word for word, so items are matched by their quotes:
an Analyst item matches a label item when one quote contains the other or they share a run of words.
Several Analyst items on one label item ("Python and SQL" split in two) count as found, not as
extra. What is left unmatched after that is shown to the person, who confirms each leftover once.

## Search settings for decision-changing errors

Fixed, invented settings, so the result does not depend on anyone's profile:

| Name | locations | relocate | work_modes | max_office_days | levels | needs_sponsorship | min_salary |
|---|---|---|---|---|---|---|---|
| strict | one town (the commonest labelled office town) | false | remote, hybrid | 2 | entry, junior | false | 30000 GBP |
| relaxed | UK | true | all | 5 | entry, junior | false | 0 |
| visa | UK | true | all | 5 | entry, junior | true | 0 |
| mid | one town | false | all | 3 | junior, mid | false | 0 |

All four: right to work in the UK, `level_stretch = 1`, no `hard_no`.

## Running

```bash
python3 evals/extraction.py pick --data DATA_DIR --random 15 --seed 1     # copies adverts, blank labels
python3 evals/extraction.py hard --data DATA_DIR                          # adverts that look hard
python3 evals/extraction.py add  --data DATA_DIR --key reed:12345           # one hard advert
python3 evals/extraction.py status                                         # what is labelled and run
python3 evals/extraction.py run  --runs 2 [--model sonnet]                 # labelled adverts only
python3 evals/extraction.py score                                          # report.md in the set
```

`python3 evals/extraction.py --set examples/extraction score` shows the report on the invented set,
with no AI. After scoring, a requirement the quotes did not match can be linked by hand in the
advert's `links.toml` (`[[link]] label = 3`, `quote = "the Analyst's quote"`); the label itself is
not touched, so it stays blind.

`run` uses `claude -p` with the `vacancy-analyst` agent, one advert at a time, in a throwaway folder
holding only that `vacancy.md`, the agent card and the schema. As in `/vacancy`, the output goes
through `check-analysis` and the Analyst gets one retry with the errors; an output that still fails
is reported as a failed run, not scored. Not in CI. The scoring code is tested
offline in CI on the invented examples.

## Out of scope (separate tasks, after the numbers)

- A second Analyst run or "two runs disagree → unclear" for the level gate.
- `hard_no` phrases inside a negation ("this is not a sales role").
- The Scorer and the judge evals; a verdict-against-decision table instead of a regression on ~20
  decisions.
- Changing weights or penalties: not before there is data.
