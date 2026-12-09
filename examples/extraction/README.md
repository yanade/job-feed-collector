# Invented adverts for the extraction eval

Everything in this folder is invented: the companies, the adverts and the runs. The runs were written by
hand, with planted mistakes, so that `python3 evals/extraction.py --set examples/extraction score`
shows a full report with no AI, and the tests in `tests/test_extraction.py` have something to score.

| Advert | Part | What it shows |
|---|---|---|
| `ex-copperleaf` | random | everything right |
| `ex-harrowgate` | hard | the header town (Bristol) differs from the text (Leeds); the run takes the header, calls a 3-day hybrid onsite, splits requirements and drops a core one: the location gate passes when it should fire |
| `ex-millbrook` | random | a day rate the run misses; a core requirement marked standard |

The real set lives in `evals/extraction/`, ignored by git. See [docs/extraction_eval.md](../../docs/extraction_eval.md).
