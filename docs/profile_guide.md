# Profile guide

How to turn your old CV into a profile the pipeline can trust. The short version: run `/profile` in
Claude Code and answer its questions. This page explains what it does, why, and how to write the
files by hand if you prefer.

The format is in [spec_v1.md](spec_v1.md) §5 and the interview method in §16 of the same spec.
`examples/alex/` is a finished demo profile: an invented old CV (`source/`), the interview logs and
the facts and bullets they produced.

## Why a profile and not just a CV

The Match Scorer can only cite what your profile says, line by line. A CV is too thin for that:

- it makes claims without numbers ("improved reporting", "high traffic");
- it hides your own part behind "contributed to" or "worked on";
- its skills list is longer than the evidence: tools with no job behind them;
- its summary makes claims that live nowhere else ("led", "Scrum leadership", "business analysis");
- it sometimes contradicts itself.

A profile fixes this with three kinds of lines per job or project:

| Kind | ID | What it is | Example (Alex) |
|---|---|---|---|
| Fact | `HF-F1` | One checkable statement: a number, a name or a result. What you did, or "the team ..." | Wrote a Python script that loads the daily CSV exports of 12 depots into PostgreSQL. |
| Bullet | `HF-B1` | CV wording built only from facts, with `Relies on:` | Automated the daily load of 12 depot CSV exports ... saving about 2 hours a day. Relies on: HF-F1, HF-F2, HF-F3 |
| Do not say | `HF-X1` | What a reader might assume but is not true, and what is true instead | Do not say Airflow or any orchestrator: the job runs on cron. |

Do not say items matter as much as facts. The Scorer never counts a requirement as met when a Do not
say item rules it out, so you are not sent to jobs your profile only seems to fit.

## Before you start

1. **Make a private copy of the repository** (see Privacy in the README). Your profile lives in
   `profile/`, which git ignores, but a private copy keeps you safe from mistakes.
2. **Have your CV as text**: paste it, or give a file path. `/profile` removes your name, email,
   phone and links before saving it to `profile/source/cv_original.md`.
3. **Plan an hour or two.** A job with a good interview takes 20–40 minutes. You can stop after
   any entry and come back another day.

You can type or dictate. Dictation makes mistakes with tool names (it once heard "C++" for "C#"):
read the drafts.

## The steps

```
/profile import      CV ──> entries (jobs, projects, courses, degree, general) ──> profile.toml
/profile search      what a CV never says: roles, levels, places, salary, right to work
/profile entry HF    one interview per entry ──> knowledge.md, bullets.md, interview.md
/profile audit HF    a separate agent reads the entry sceptically ──> you accept or reject
/profile status      what is done, what is still open
```

### 1. Import

`/profile import` reads the CV and proposes a table of entries: a prefix of 2–4 capitals, title,
organisation, type, start and end. Check it:

- **A project with its own role and tools gets its own entry**, even when the CV hides it inside a
  degree or under "Awards". Otherwise its role ("Scrum master") cannot be cited.
- **Skills with no single home go to a `general` entry.** The interview asks where each was used.
- **Missing dates or titles** are not guessed. They become open questions for that entry.
- **Contacts go only into `[person]`** in `profile.toml`. CVs often repeat them after a page break;
  they must not appear in any other file, and `check-profile` checks this.

If the CV itself has a mistake (a wrong town in the headline, say), the CV text stays as you pasted
it; a correction note goes at the top of `source/cv_original.md` and the right value into the
profile.

### 2. Search settings

A CV never says these, and the gates depend on them:

| Setting | Asks | Used by |
|---|---|---|
| `target_roles` | which roles you apply for | you and the collector (see below) |
| `levels`, `level_stretch` | the levels you apply for, and how far above your highest you still want to see | level gate, soft level conflict |
| `locations`, `work_modes`, `max_office_days`, `relocate` | where and how you can work | location gate; location and work mode checked by code |
| `min_salary`, `salary_currency` | your yearly floor, or 0 | salary checked by code (a day rate or another currency is shown as unknown) |
| `right_to_work`, `needs_sponsorship` | countries where you may work without a visa | right-to-work gate |
| `hard_no` | phrases that rule a job out | hard-no gate |

Things to know:

- **`right_to_work` is matched by country name.** For a group of countries (the EU, say) list each
  one; "EU" does not match "Germany".
- **`relocate = true` turns the location gate off completely**, abroad included.
- **`hard_no` matches anywhere in the advert**, so "security clearance" also stops an advert that
  says "no security clearance needed". Use phrases that only appear in jobs you really do not want.
- **The collector's search is set separately**: repository variables for GitHub Actions, or your own
  files in `settings/` (README, Your search). Make sure its role words and queries match
  `target_roles`, or the pipeline will score jobs you do not want.

### 3. The interview, one entry at a time

First you tell the story of the job or project in your own words. The interviewer drafts from your
story and the CV, then asks only what it cannot word truthfully without: was it work, a personal
project or a course; was it your part or the team's ("led", "owned"); a contradiction; a CV claim
with nothing behind it that you want to keep. At most three questions at a time, usually one or two
rounds per entry. It does **not** ask for numbers, team sizes or links just to make a line
stronger: the line is written without them. Such details go under "Could ask later", and you can
add them whenever you like.

What a good story covers (you do not have to answer all of it):

1. Title, organisation, dates (YYYY-MM), place and work mode; contract or permanent.
2. Context: what the product or team did, for whom, how big (users, data, traffic, team size).
3. Your own part, as opposed to the team's.
4. Scale and numbers: how many, how often, how fast, how much saved.
5. Result: what changed; who uses it; is it still in use.
6. Tools: which you used yourself, and how much (daily, now and then, once).
7. Responsibility: did you lead, mentor, review, talk to users? The real scope.
8. Proof: a link, a repository, a talk; can it be shown?
9. Limits: what a reader might assume that is not true.

The rules it keeps, and that you should keep if you write by hand:

- **Nothing invented.** Every fact comes from the CV or from you. "I don't know" or "nothing was
  measured" is a good answer: the line is written without the number, or becomes a Do not say
  item, never a guess.
- **No leading numbers.** It asks "how many users?", never "about 100 users?".
- **Your part, not the team's.** "Contributed to" becomes either what you did yourself or "the
  team ...".
- **Daily and occasional use are kept apart.** "Used C# now and then" is a fact; "C# developer" is
  not.
- **A CV bullet often splits in two.** "Translated requirements into features, collaborating with
  users" may turn out to be: the project manager wrote the specifications (Do not say: requirements
  gathering), and you changed your screens from users' feedback at demos (fact).
- **Every summary and skills claim is traced to an entry.** A skill with no entry behind it is not a
  fact. If it came only from a university project, the fact says so.
- **The profile is in English**, the language of CVs and adverts; the interview can be in yours.
  You confirm the English draft before anything is written.

You see the facts, bullets and Do not say items as a draft first. Nothing is written until you say so.

**`interview.md`** records where each fact came from: one row per answer, with the source `CV`, `P`
(you said it) or both, and the fact IDs it backs. When this file exists, `check-profile` refuses a
fact or Do not say item that no row backs. A blocking question still unanswered stays under
`## Open questions` and shows as a warning; details for later go under `## Could ask later` and never
hold anything up.

### 4. Audit

`/profile audit HF` starts the profile-auditor, an agent that did not hear your story and reads the
drafts sceptically. It finds what the interviewer let slip, for example:

- **a frequency word that moved**: "used PostgreSQL every day" became "wrote queries every day";
- **a property of the product claimed as your work**: "the screens were used on tablets" is not
  "I made them tablet-ready" until you say you did;
- **a bullet wider than its facts**: "tests for key endpoints" when the fact names two endpoints;
- **something vague**: "some CI steps" — which ones?

Each finding comes with a suggestion, usually a narrower wording you can accept with one word, and
a question only when a claim cannot stand without the answer. A missing number is never a finding.
You see the findings together and answer them in one go ("accept all but A3"); the answers are
written into `audit.json`.

### 5. Check

```bash
python3 scripts/pipeline.py check-profile
python3 scripts/pipeline.py profile-status
```

The profile is ready when there are no errors, no open (blocking) questions and no undecided
findings. Questions to ask later never hold it up. Then
try one vacancy with `/vacancy`.

## Writing the files by hand

Copy `templates/profile/` to `profile/` and rename `profile.example.toml` to `profile.toml`. For each
job, project, course or degree copy `experience/_template/`, add an `[[experience]]` block, and fill in:

- `knowledge.md`: `## Story` (context, not cited) and `## Facts` (`- [HF-F1] ...`);
- `bullets.md`: `## Bullets` (`### HF-B1`, the text, `Relies on: HF-F1, HF-F2`) and `## Do not say`
  (`- [HF-X1] ...`);
- `interview.md` (optional): the sources table and open questions.

Replace every value in capitals (`YOUR TARGET ROLE`, `YOUR TOWN`, `YOUR COUNTRY`) and remove the example
entry `EX`. `examples/alex/` shows all of them. `check-profile` checks the format, the IDs, every
`Relies on`, the sources (when `interview.md` exists) and that contacts stay in `[person]`. It stops on a
search placeholder left in place, so the gate never acts on a town or a role you did not choose;
`profile-status` warns about the other placeholders.

When `profile/` exists, the pipeline uses it instead of the demo; `--profile examples/alex` runs the
demo again.

## What we learnt from trying it

The workflow was tried on real CVs before it was written down. Some lessons:

- **An honest profile is smaller.** Turning guesses into open questions cut one entry from 15 facts
  to 12. The open questions then show exactly what the next round needs.
- **Empty entries cost points.** A Scrum role inside a university project could not count until
  that entry had facts. Interview every entry you want the Scorer to use.
- **One run is not proof.** Scoring the same vacancy twice gave the same verdict and score, but two
  low-weight requirements changed status. The golden set (`examples/golden/`) is the real check.
- **The audit is worth it.** On a careful interview it still found 6 issues in one entry and 2 in
  the next.
