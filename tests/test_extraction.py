"""evals/extraction.py: labels against Analyst runs, scored offline (no AI, no tokens)."""

import copy
import json
import shutil
import sys
from types import SimpleNamespace

import pytest

from conftest import REPO

sys.path.insert(0, str(REPO / "evals"))
import extraction as EX  # noqa: E402

EXAMPLES = REPO / "examples" / "extraction"


@pytest.fixture
def examples(tmp_path):
    dest = tmp_path / "set"
    shutil.copytree(EXAMPLES, dest)
    return dest


def first_run(folder):
    return EX.load_runs(folder)[0]["analysis"]


# ---- small helpers

def test_wilson_matches_the_design_numbers():
    lo, hi = EX.wilson(22, 25)            # about 90% of 25
    assert round(lo, 2) == 0.70 and round(hi, 2) == 0.96
    lo, hi = EX.wilson(0, 25)             # no errors in 25 means at most about 13%
    assert lo == 0 and 0.12 < hi < 0.14


@pytest.mark.parametrize("label, analyst, expected", [
    ("Strong SQL, including window functions.", "Strong SQL, including window functions.", True),
    ("Strong SQL, including window functions.", "Strong SQL", True),              # one inside the other
    ("Solid SQL and data modelling for our warehouse.", "SQL and data modelling for reports", True),
    ("Python for data pipelines.", "Experience with Git and code review.", False),
])
def test_quotes_match(label, analyst, expected):
    assert EX.quotes_match(label, analyst) is expected


@pytest.mark.parametrize("want, got, equal, expected", [
    ("unclear", "unclear", True, "correct"),
    ("hybrid", "hybrid", True, "correct"),
    ("hybrid", "unclear", False, "missed"),
    (None, "UK", False, "invented"),
    ([], ["Leeds"], False, "invented"),
    ("hybrid", "onsite", False, "wrong"),
])
def test_direction(want, got, equal, expected):
    assert EX.direction(want, got, equal) == expected


@pytest.mark.parametrize("want, got, expected", [
    (["Bristol"], ["Bristol, UK"], True),
    (["Bristol"], ["Keynsham"], False),
    (["Bristol"], ["Bristol", "Leeds"], False),     # an extra office town is an error
    ([], [], True),
])
def test_same_towns(want, got, expected):
    assert EX.same_towns(want, got) is expected


def test_towns_drop_remote_and_countries():
    assert EX.towns(["Bristol", "Remote", "United Kingdom"], ("UK", None)) == ["Bristol"]


# ---- labels

def test_label_template_loads_and_is_not_done(tmp_path):
    folder = tmp_path / "a"
    folder.mkdir()
    (folder / "vacancy.md").write_text("# T\n\n## Advert\n\nText.\n")
    (folder / "label.toml").write_text(EX.LABEL_TEMPLATE)
    assert EX.load_label(folder)["done"] is False


def test_label_quote_must_be_in_the_advert(examples):
    folder = examples / "ex-copperleaf"
    text = (folder / "label.toml").read_text().replace("Python for data pipelines.", "Python everywhere.")
    (folder / "label.toml").write_text(text)
    with pytest.raises(EX.Failed) as e:
        EX.load_label(folder)
    assert "quote not found" in e.value.args[0][0]


def test_label_enums_are_checked(examples):
    folder = examples / "ex-copperleaf"
    (folder / "label.toml").write_text((folder / "label.toml").read_text().replace('"hybrid"', '"office"'))
    with pytest.raises(EX.Failed) as e:
        EX.load_label(folder)
    assert "work_mode" in e.value.args[0][0]


def test_reference_fills_what_the_label_leaves_out(examples):
    ref = EX.reference(EX.load_label(examples / "ex-harrowgate"))
    assert ref["logistics"]["country"] is None
    assert ref["logistics"]["salary"] == {"min": None, "max": None, "currency": None, "period": None}


# ---- fields and decisions

def test_a_correct_run_has_no_field_or_decision_errors(examples):
    folder = examples / "ex-copperleaf"
    lab = EX.load_label(folder)
    ref, a = EX.reference(lab), first_run(folder)
    assert all(v[2] for v in EX.field_values(ref, a, lab).values())
    assert EX.decision_diffs(ref, a, EX.presets("Bristol")) == []


def test_a_wrong_town_is_a_decision_changing_error(examples):
    folder = examples / "ex-harrowgate"
    lab = EX.load_label(folder)
    diffs = EX.decision_diffs(EX.reference(lab), first_run(folder), EX.presets("Bristol"))
    assert ("strict", "gate location", "fires", "passes") in diffs


def test_role_titles_compare_without_hyphens_or_developer_vs_engineer(examples):
    folder = examples / "ex-copperleaf"
    lab = copy.deepcopy(EX.load_label(folder))
    lab["role"]["accepted"] = ["full-stack developer"]
    a = copy.deepcopy(first_run(folder))
    for text, ok in (("Full Stack Engineer", True), ("Python full-stack engineer", True),
                     ("Data Engineer", False)):
        a["role"]["text"] = text
        assert EX.field_values(EX.reference(lab), a, lab)["role"][2] is ok


def test_a_remote_role_with_zero_office_days_matches_a_blank(examples):
    folder = examples / "ex-copperleaf"
    lab = EX.load_label(folder)
    ref, a = copy.deepcopy(EX.reference(lab)), copy.deepcopy(first_run(folder))
    for side, days in ((ref, None), (a, 0)):
        side["logistics"].update(work_mode="remote", office_days_per_week=days)
    assert EX.field_values(ref, a, lab)["office_days"][2]
    a["logistics"].update(work_mode="hybrid", office_days_per_week=2)
    assert not EX.field_values(ref, a, lab)["office_days"][2]


def test_currency_symbols_and_codes_agree(examples):
    folder = examples / "ex-copperleaf"
    lab = EX.load_label(folder)
    a = copy.deepcopy(first_run(folder))
    a["logistics"]["salary"]["currency"] = "£"
    assert EX.field_values(EX.reference(lab), a, lab)["salary_currency"][2]


def test_an_invented_onsite_fires_the_location_gate(examples):
    folder = examples / "ex-copperleaf"
    lab = EX.load_label(folder)
    a = copy.deepcopy(first_run(folder))
    a["logistics"].update(work_mode="onsite", office_days_per_week=None, locations=["London"])
    diffs = EX.decision_diffs(EX.reference(lab), a, EX.presets("Bristol"))
    assert ("strict", "gate location", "passes", "fires") in diffs


# ---- requirements

def test_a_split_requirement_is_found_not_extra(examples):
    folder = examples / "ex-harrowgate"
    q = EX.compare_requirements(EX.load_label(folder), first_run(folder))
    assert len(q["found"]) == 3 and q["extra"] == []
    assert q["analyst_essential"] == 5 and q["label_essential"] == 3
    assert q["core_lost"] == ["Three years of experience in a data role."]


def test_missing_and_extra_requirements(examples):
    folder = examples / "ex-copperleaf"
    lab = EX.load_label(folder)
    a = copy.deepcopy(first_run(folder))
    a["requirements"][2].update(quote="Some exposure to dbt.", importance="core")   # E3 now off-label
    q = EX.compare_requirements(lab, a)
    assert q["not_found"] == ["Experience with Git and code review."]
    assert [r["id"] for r in q["extra"]] == ["E3"]
    assert q["core_extra"] == ["Some exposure to dbt."]


def test_a_link_joins_what_the_quotes_miss(examples):
    folder = examples / "ex-copperleaf"
    lab = EX.load_label(folder)
    a = copy.deepcopy(first_run(folder))
    a["requirements"][2]["quote"] = "Some exposure to dbt."
    (folder / "links.toml").write_text('[[link]]\nlabel = 3\nquote = "Some exposure to dbt."\n')
    q = EX.compare_requirements(lab, a, EX.links(folder))
    assert q["not_found"] == [] and q["extra"] == []


def test_logistics_requirements_are_not_compared(examples):
    folder = examples / "ex-copperleaf"
    a = copy.deepcopy(first_run(folder))
    a["requirements"].append({**a["requirements"][0], "id": "E4", "category": "location",
                              "quote": "This is a hybrid role: two days a week in our Bristol office."})
    assert EX.compare_requirements(EX.load_label(folder), a)["extra"] == []


def test_a_demoted_requirement_is_found_and_counted(examples):
    folder = examples / "ex-copperleaf"
    a = copy.deepcopy(first_run(folder))
    a["requirements"][2]["kind"] = "desirable"
    q = EX.compare_requirements(EX.load_label(folder), a)
    assert q["demoted"] == ["Experience with Git and code review."]


# ---- the report

def test_score_the_examples(examples):
    text, rows = EX.score(examples)
    by = {r["id"]: r for r in rows}
    assert by["ex-copperleaf"]["decisions"] == []
    assert by["ex-harrowgate"]["decisions"]
    assert by["ex-millbrook"]["fields"]["salary_period"][3] == "missed"
    assert "## Decision-changing errors" in text and "| hard |" in text


def test_a_label_edited_after_its_run_is_flagged(examples):
    label = examples / "ex-millbrook" / "label.toml"
    label.write_text(label.read_text() + "\n# changed after looking\n")
    text, rows = EX.score(examples)
    assert "Labels changed after a run" in text and "ex-millbrook" in text


def test_two_runs_that_disagree_are_unstable(examples):
    folder = examples / "ex-copperleaf"
    rec = json.loads((folder / "runs" / "1.json").read_text())
    rec["analysis"]["logistics"]["work_mode"] = "onsite"
    (folder / "runs" / "2.json").write_text(json.dumps(rec))
    _, rows = EX.score(examples)
    assert {r["id"]: r.get("stable") for r in rows}["ex-copperleaf"] is False


# ---- picking adverts

@pytest.fixture
def data(tmp_path):
    d = tmp_path / "data"
    d.mkdir()
    rows = [{"n": i, "key": f"reed:{i}", "title": f"Junior Data Engineer {i}", "company": "X", "location": "Bristol",
             "link": f"https://example.com/{i}", "source": "reed"} for i in range(1, 6)]
    (d / "candidates_2026-12-04.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n")
    descs = [{"key": f"reed:{i}", "description": "Hybrid, 3 years of Python. Visa sponsorship available."
              if i == 1 else "Remote role. SQL."} for i in range(1, 5)]   # reed:5 has no text
    (d / "descriptions_2026-12-04.jsonl").write_text("\n".join(json.dumps(x) for x in descs) + "\n")
    return d


def test_pick_is_seeded_and_skips_adverts_without_text(tmp_path, data):
    a = [f.name for f in EX.pick(tmp_path / "s1", data, 3, seed=1)]
    b = [f.name for f in EX.pick(tmp_path / "s2", data, 3, seed=1)]
    assert a == b and "reed-5" not in a
    folder = tmp_path / "s1" / a[0]
    assert (folder / "label.toml").read_text() == EX.LABEL_TEMPLATE
    assert json.loads((folder / "meta.json").read_text())["part"] == "random"


def test_pick_never_takes_an_advert_twice(tmp_path, data):
    EX.pick(tmp_path / "s", data, 3, seed=1)
    with pytest.raises(EX.Failed):
        EX.pick(tmp_path / "s", data, 2, seed=2)        # only one new advert with a text is left


def test_hard_candidates_and_add(tmp_path, data):
    rows = EX.hard_candidates(data, tmp_path / "s")
    assert rows[0][1] == "reed:1" and "junior title, years asked" in rows[0][4]
    EX.add(tmp_path / "s", data, ["reed:1"])
    assert json.loads((tmp_path / "s" / "reed-1" / "meta.json").read_text())["part"] == "hard"
    assert all(r[1] != "reed:1" for r in EX.hard_candidates(data, tmp_path / "s"))


# ---- running, with a fake claude -p

class FakeAnalyst:
    """Stands in for subprocess.run: writes the given analyses, one per call, where the Analyst would."""

    def __init__(self, outputs):
        self.outputs, self.calls = list(outputs), []

    def __call__(self, cmd, input, cwd, **kw):
        self.calls.append((cmd, input, cwd))
        assert sorted(p.name for p in cwd.iterdir()) == ["pipeline", "work"]   # nothing else to read
        out = next(cwd.glob("work/*/")) / "analysis.json"
        out.write_text(json.dumps(self.outputs.pop(0)))
        reply = {"result": "done", "session_id": "s", "total_cost_usd": 0.01, "is_error": False}
        return SimpleNamespace(stdout=json.dumps(reply), stderr="", returncode=0)


def test_run_skips_unlabelled_adverts(examples, tmp_path):
    label = examples / "ex-millbrook" / "label.toml"
    label.write_text(label.read_text().replace("done = true", "done = false"))
    shutil.rmtree(examples / "ex-millbrook" / "runs")
    logged = []
    fake = FakeAnalyst([])
    EX.run(examples, runs=1, only="ex-millbrook", runner=fake, home=tmp_path, log=logged.append)
    assert fake.calls == [] and "label not done" in logged[0]


def test_run_retries_once_then_records(examples, tmp_path):
    folder = examples / "ex-copperleaf"
    good = first_run(folder)
    bad = copy.deepcopy(good)
    bad["requirements"][0]["quote"] = "A quote that is not in the advert"
    fake = FakeAnalyst([bad, good])
    done = EX.run(examples, runs=2, only="ex-copperleaf", runner=fake, home=tmp_path, log=lambda *_: None)
    (name, n, rec), = done
    assert n == 2 and rec["ok"] and rec["retried"]
    assert "check-analysis found these errors" in fake.calls[1][1]
    assert "--append-system-prompt-file" in fake.calls[0][0] and "--resume" in fake.calls[1][0]
    assert json.loads((folder / "runs" / "2.json").read_text())["label"] == EX.sha(folder / "label.toml")


def test_a_run_that_still_fails_is_recorded_not_scored(examples, tmp_path):
    folder = examples / "ex-copperleaf"
    bad = copy.deepcopy(first_run(folder))
    bad["requirements"][0]["quote"] = "Not in the advert"
    EX.run(examples, runs=2, only="ex-copperleaf", runner=FakeAnalyst([bad, bad]), home=tmp_path,
           log=lambda *_: None)
    rec = json.loads((folder / "runs" / "2.json").read_text())
    assert rec["ok"] is False and rec["errors"]
    _, rows = EX.score(examples)
    assert {r["id"]: r["failed_runs"] for r in rows}["ex-copperleaf"] == 1


def test_card_prompt_has_no_front_matter():
    text = EX.card_prompt()
    assert not text.startswith("---") and "You are the Vacancy Analyst" in text
