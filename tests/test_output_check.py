"""output_check.py: the data-quality check of one day's collector output."""

import copy
import json

import pytest

import output_check as O

DAY = "2026-12-04"
GOOD = [
    {"n": 1, "key": "reed:101", "keys": ["reed:101", "adzuna:9001"], "source": "reed",
     "title": "Junior Data Engineer", "company": "Fabrikam", "location": "Bristol",
     "link": "https://www.reed.co.uk/jobs/junior-data-engineer/101",
     "also": ["https://www.adzuna.co.uk/jobs/details/9001"], "employer_link": "https://fabrikam.example/jobs/1",
     "link_type": "job board", "posted": "2026-12-03", "expires": "2027-01-03", "salary": "£32,000 - £36,000",
     "contract": "Permanent, full time", "experience": "", "status": "in feed", "carried_from": "",
     "has_description": True, "snippet": "We need SQL.", "query": "A1", "queries": ["A1", "A2"]},
    {"n": 2, "key": "greenhouse:contoso:7", "keys": ["greenhouse:contoso:7"], "source": "greenhouse:contoso",
     "title": "Data Analyst", "company": "Contoso", "location": "unknown",
     "link": "https://job-boards.greenhouse.io/contoso/jobs/7", "also": [], "employer_link": "",
     "link_type": "ATS", "posted": "unknown", "expires": "unknown", "salary": "", "contract": "",
     "experience": "", "status": "listed", "carried_from": "2026-12-01",
     "has_description": False, "snippet": "", "query": "employers", "queries": ["employers"]},
]
DESCS = [{"key": "reed:101", "description": "Full text with SQL."}]


def write_day(folder, cands, descs, day=DAY):
    (folder / f"candidates_{day}.jsonl").write_text("".join(json.dumps(c) + "\n" for c in cands))
    (folder / f"descriptions_{day}.jsonl").write_text("".join(json.dumps(d) + "\n" for d in descs))


def errors_after(tmp_path, change=None, change_descs=None):
    cands, descs = copy.deepcopy(GOOD), copy.deepcopy(DESCS)
    if change:
        change(cands)
    if change_descs:
        change_descs(descs)
    write_day(tmp_path, cands, descs)
    return O.errors(tmp_path, DAY)


def test_a_sound_day_has_no_errors(tmp_path):
    assert errors_after(tmp_path) == []


def test_an_empty_day_is_sound(tmp_path):
    write_day(tmp_path, [], [])
    assert O.errors(tmp_path, DAY) == []


def test_missing_files(tmp_path):
    assert O.errors(tmp_path, DAY) == [f"candidates_{DAY}.jsonl not found", f"descriptions_{DAY}.jsonl not found"]


@pytest.mark.parametrize("change, message", [
    # one line against the schema
    (lambda c: c[0].pop("link"), "missing 'link'"),
    (lambda c: c[0].update(score=90), "unexpected key 'score'"),
    (lambda c: c[0].update(title=""), "$.title"),
    (lambda c: c[0].update(link="www.reed.co.uk/jobs/1"), "$.link"),
    (lambda c: c[0].update(also=["not a link"]), "$.also[0]"),
    (lambda c: c[0].update(posted="03/12/2026"), "$.posted"),
    (lambda c: c[0].update(status="closed"), "$.status"),        # closed vacancies are never listed
    (lambda c: c[0].update(link_type="agency"), "$.link_type"),
    (lambda c: c[0].update(has_description="yes"), "$.has_description"),
    (lambda c: c[0].update(keys=[]), "$.keys"),
    (lambda c: c[0].update(n=0), "$.n"),
    # what one line cannot show
    (lambda c: c[1].update(n=3), "n should be 2"),
    (lambda c: c.reverse(), "n should be 1"),
    (lambda c: c[1].update(keys=["greenhouse:contoso:7", "adzuna:9001"]), "key adzuna:9001 is also in n 1"),
    (lambda c: c.append(dict(c[1], n=3)), "key greenhouse:contoso:7 is also in n 2"),
    (lambda c: c[0].update(keys=["adzuna:9001"]), "key is not among keys"),
    (lambda c: c[0].update(source="adzuna"), "key does not start with source 'adzuna'"),
    (lambda c: c[0].update(query="A9"), "query 'A9' is not among queries"),
    (lambda c: c[0].update(posted="2026-02-30"), "posted 2026-02-30 is not a real date"),
    (lambda c: c[0].update(posted="2026-12-05"), "posted 2026-12-05 is after the day"),
    (lambda c: c[1].update(carried_from="2026-12-05"), "carried_from 2026-12-05 is after the day"),
    (lambda c: c[0].update(expires="2026-13-01"), "expires 2026-13-01 is not a real date"),
    (lambda c: c[0].update(has_description=False), "reed:101 has a description and has_description false"),
    (lambda c: c[1].update(has_description=True),
     "greenhouse:contoso:7 has has_description true and no description"),
])
def test_bad_candidates_are_reported(tmp_path, change, message):
    errs = errors_after(tmp_path, change)
    assert any(message in e for e in errs), errs


@pytest.mark.parametrize("change_descs, message", [
    (lambda d: d.append(dict(d[0])), "reed:101 has a description already"),
    (lambda d: d.append({"key": "reed:999", "description": "x"}), "reed:999 is not a candidate"),
    (lambda d: d[0].update(description=""), "$.description"),
    (lambda d: d[0].update(text="x"), "unexpected key 'text'"),
])
def test_bad_descriptions_are_reported(tmp_path, change_descs, message):
    errs = errors_after(tmp_path, change_descs=change_descs)
    assert any(message in e for e in errs), errs


def test_an_expiry_in_the_past_is_not_an_output_error(tmp_path):
    """Removing expired vacancies is the collector's rule, tested there; here only the date must be real."""
    assert errors_after(tmp_path, lambda c: c[0].update(expires="2026-01-01")) == []


def test_a_line_that_is_not_json(tmp_path):
    write_day(tmp_path, GOOD, DESCS)
    with open(tmp_path / f"candidates_{DAY}.jsonl", "a") as f:
        f.write("{not json\n")
    assert O.errors(tmp_path, DAY) == [f"candidates_{DAY}.jsonl line 3: not valid JSON (Expecting property name "
                                       "enclosed in double quotes)"]


def test_a_line_failing_the_schema_does_not_also_orphan_its_description(tmp_path):
    errs = errors_after(tmp_path, lambda c: c[0].pop("title"))
    assert len(errs) == 1 and "missing 'title'" in errs[0], errs


def test_command_line(tmp_path, capsys):
    write_day(tmp_path, GOOD, DESCS)
    assert O.main([str(tmp_path), DAY]) == 0
    assert capsys.readouterr().out == f"output check {DAY}: ok\n"
    assert O.main([str(tmp_path), "2026-12-05"]) == 1
    assert "not found" in capsys.readouterr().out
    assert O.main([]) == 2
