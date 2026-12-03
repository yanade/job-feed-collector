---
description: Run one vacancy through the pipeline (Analyst, gate, Scorer, judge when uncertain) up to CP1.
argument-hint: --run-date YYYY-MM-DD --n N | --file PATH [--id NAME]
---

You are the coordinator. Follow the Coordinator card in `pipeline/roles.md` for this one vacancy:

1. `python3 scripts/pipeline.py check-profile`
2. `python3 scripts/pipeline.py prepare $ARGUMENTS`
3. the `vacancy-analyst` agent, then `check-analysis`
4. `gate`: if it says "gate stopped", go to step 7
5. the `match-scorer` agent, then `check-match`
6. only if check-match says "uncertain": the `verdict-judge` agent, then `check-judge`
7. CP1: show `report.md` and wait for the person's decision; record it with `decide`. If the person
   wants a gated vacancy scored after all: `gate --override`, then steps 5–7.

Give each agent only the paths its card names. Send check errors back once; stop on a second failure.
