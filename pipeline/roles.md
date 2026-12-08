# Roles

Who does what. Each agent's rules live in one place only, its file in `.claude/agents/`; this page
gives the overview and the coordinator's steps. The design is in [docs/spec_v1.md](../docs/spec_v1.md).

Placeholders: `<work>` is `work/<work_id>`, `<profile>` is the profile folder that `pipeline.py` reports
(`profile/` when it exists, else `examples/alex/`).

| Role | Model | Reads | Writes | Answers | Card |
|---|---|---|---|---|---|
| Coordinator | main session | script output, `report.md` | nothing of the agents' | runs the steps, shows CP1 | below |
| Vacancy Analyst | sonnet | `vacancy.md` | `analysis.json` | what the advert asks, how important each part is, level, logistics | [vacancy-analyst.md](../.claude/agents/vacancy-analyst.md) |
| Match Scorer | opus | `analysis.json`, profile | `match.json` | how far the profile covers each requirement; a role conflict | [match-scorer.md](../.claude/agents/match-scorer.md) |
| Verdict Judge | opus, only when uncertain | the whole case, the cited facts (`evidence.json`), `search` | `judge.json` | what to do with a borderline case, and why | [verdict-judge.md](../.claude/agents/verdict-judge.md) |
| Code (`pipeline.py`) | none | all of the above | `gate.json`, `result.json`, `evidence.json`, `report.md`, decisions | gates, logistics, all checks, score, verdict, certainty | [scripts/pipeline.py](../scripts/pipeline.py) |
| Person | | `report.md` | the decision | apply or skip at CP1 | |

## Coordinator (the main Claude Code session)

Runs one vacancy from start to CP1 (`/vacancy` does the same):

1. `python3 scripts/pipeline.py check-profile`. Stop on errors.
2. `python3 scripts/pipeline.py prepare ...` (from a collector run or a file).
3. Start **vacancy-analyst** with `<work>/vacancy.md` and `<work>/analysis.json`, then
   `check-analysis <work_id>`.
4. `gate <work_id>`. "gate stopped": go to step 7; the Scorer does not run.
5. Start **match-scorer** with `<work>/analysis.json`, `<profile>` and `<work>/match.json`, then
   `check-match <work_id>`.
6. Only if check-match says "uncertain": start **verdict-judge** with `<work>/vacancy.md`,
   `<work>/analysis.json`, `<work>/match.json`, `<work>/result.json`, `<work>/evidence.json`,
   `<profile>/profile.toml` and
   `<work>/judge.json`, then `check-judge <work_id>`.
7. **CP1**: show `<work>/report.md` and wait for the person's decision, then
   `decide <work_id> apply|skip`. Use `--auto` only when the script said "auto-skip allowed". If the
   person wants a gated vacancy scored after all: `gate <work_id> --override`, then steps 5–7.

**Rules**: one vacancy per session. On check errors, send the list to the agent once; a second failure
stops the run and shows the errors. Never write or change an agent's JSON, and never change the
profile. Do not pass the profile to the analyst.
