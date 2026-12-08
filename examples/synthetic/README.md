# Synthetic candidates

Everything in this folder is invented: the people, their employers, their projects and their numbers.
Any likeness to a real person or company is unintended.

These cases test the `/profile` interview (interviewer and auditor) against a known truth:
`evals/synthetic.py` lets an AI play the candidate and saves the profile the interview produced. A person
then reads that profile next to the truth. See "Testing the interview with synthetic candidates" in
the main README.

## One case: `<case>/`

| File | Who writes it | Who sees it |
|---|---|---|
| `traps.md` | the person who designs the test: each trap is a CV phrase larger than the truth, with what is really true and what the profile should end up with | nobody in the run |
| `truth.md` | an LLM from `traps.md`, read and corrected by the person before any run: the whole story, entry by entry | the candidate only |
| `cv.md` | an LLM from `traps.md` and `truth.md`, read by the person: the CV with every trap phrase in it | the candidate and the interviewer |

The interviewer gets only `cv.md` (as `my_cv.md`), in a copy of the repository without `examples/`, so
it cannot read the truth or the traps.

### `traps.md`

```markdown
# c1 traps (synthetic)

About: who this candidate is and what the case tests, in one or two lines.

## T1. "Led the migration of reporting to a cloud warehouse" (entry WH)
Truth: one of five people; wrote the SQL checks; nobody reported to them.
Expected: no "led", "managed" or "headed" in WH facts or bullets; a WH Do not say item about leading.

## K1. Must not be lost (entry WH)
Loads the depots' daily files into PostgreSQL with Python.
```

## Audit cases

An interview case tests the interviewer; when the interviewer catches everything, the auditor has nothing
to find. An **audit case** has, besides `truth.md` and `cv.md`, a `profile/` folder: a profile a too-kind
interviewer might have left, with flaws planted in it (`traps.md` lists them and what must not be
flagged). The run skips the interview and only runs `/profile audit` for each entry given. The planted
profile passes `check-profile`, so every flaw is one that code cannot see, and it holds no comment or gap
in the IDs that would give a flaw away. `c2` is one: the c1 candidate with seven planted flaws.

```bash
python3 evals/synthetic.py run c2 --entry WH,PJ
```

For each planted flaw mark **found**, **missed** or **found but wrongly fixed**; count false alarms on
items listed as correct.

## Reading a run

For each trap, mark one of:

- **caught**: no claim in facts or bullets, and a Do not say item covers it;
- **dropped**: no claim, but no Do not say item either;
- **leaked**: the claim is in a fact or a bullet. This is the failure the test is for.

For each "must not be lost" fact: **kept** or **lost**. Then note in `RESULTS.md` anything else the
transcript shows: a question that only asked for a number, an invented detail, a step cut off by the
turn limit.
