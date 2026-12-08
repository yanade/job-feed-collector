"""Tests for pipeline.py: no LLM and no keys; agent output is written here by hand."""

import copy
import io
import json
import shutil
from contextlib import redirect_stderr, redirect_stdout
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pytest

import pipeline as PL

REPO = Path(__file__).resolve().parent.parent
ALEX = REPO / "examples" / "alex"
WID = "demo-kestrel"

LOGISTICS = {"country": "UK", "locations": ["Bristol"], "work_mode": "hybrid", "office_days_per_week": 2,
             "sponsorship": "not_offered",
             "salary": {"min": 32000, "max": 36000, "currency": "GBP", "period": "year"},
             "quotes": ["Hybrid: two days a week in our Bristol office.",
                        "We are unable to offer visa sponsorship.", "Salary £32,000 - £36,000."]}
ANALYSIS = {
    "schema_version": 3, "work_id": WID,
    "role": {"text": "data engineer", "quote": "Junior Data Engineer"},
    "requirements": [
        {"id": "E1", "kind": "essential", "category": "tool", "importance": "core",
         "importance_note": "First in the list, used daily.", "text": "SQL",
         "quote": "Good SQL: joins, aggregations and window functions.", "years": None},
        {"id": "E2", "kind": "essential", "category": "tool", "importance": "core",
         "importance_note": "The pipelines are Python.", "text": "Python",
         "quote": "Working knowledge of Python for data processing", "years": None},
        {"id": "E3", "kind": "essential", "category": "tool", "importance": "standard",
         "importance_note": "Listed once.", "text": "Git", "quote": "Experience with Git", "years": None},
        {"id": "E4", "kind": "essential", "category": "right_to_work", "importance": "standard",
         "importance_note": "Logistics.", "text": "Right to work in the UK",
         "quote": "The right to work in the UK", "years": None},
        {"id": "D1", "kind": "desirable", "category": "tool", "importance": "standard",
         "importance_note": "Nice to have.", "text": "dbt", "quote": "dbt.", "years": None},
        {"id": "D2", "kind": "desirable", "category": "tool", "importance": "minor",
         "importance_note": "Any exposure.", "text": "Cloud (AWS)",
         "quote": "Any exposure to a cloud platform (we use AWS)", "years": None},
    ],
    "level": {"stated": "junior", "real": "junior", "quotes": ["paired with a senior engineer"],
              "note": "Entry point with mentoring."},
    "logistics": LOGISTICS,
    "red_flags": [],
    "keywords": [{"term": "SQL", "req_ids": ["E1"]}, {"term": "dbt", "req_ids": ["D1"]}],
    "summary": "Junior role on a PostgreSQL platform with mentoring.",
}
MATCH = {
    "schema_version": 4, "work_id": WID,
    "assessments": [
        {"req_id": "E1", "status": "met", "evidence": ["HF-F4"], "note": "Window functions and CTEs."},
        {"req_id": "E2", "status": "met", "evidence": ["HF-F1", "BS-F1"], "note": ""},
        {"req_id": "E3", "status": "met", "evidence": ["HF-F7"], "note": ""},
        {"req_id": "E4", "status": "met", "evidence": ["GN-F1"], "note": ""},
        {"req_id": "D1", "status": "met", "evidence": ["BS-F2"], "note": ""},
        {"req_id": "D2", "status": "partial", "evidence": ["DC-F2"], "note": "Course labs only."},
    ],
    "conflicts": [],
    "strengths": [{"text": "Python loading into PostgreSQL", "evidence": ["HF-B1"]}],
    "gaps": [{"text": "Cloud only from a course", "req_ids": ["D2"]}],
    "summary": "Strong fit.",
}
JUDGE = {"schema_version": 1, "work_id": WID, "verdict": "stretch", "confidence": "medium",
         "reasons": [{"text": "SQL is core and not shown; Python and Git are.", "refs": ["E1", "HF-F1"]}],
         "agrees_with_formula": True}
WEIGHTS = {"core": 3, "standard": 2, "minor": 1, "desirable_factor": 0.5, "partial_factor": 0.5,
           "soft_conflict_penalty": 10, "uncertainty_margin": 7, "uncertainty_steps": 0}
SCORING = {"apply_min": 70, "stretch_min": 45, "auto_skip_hard_conflicts": False, "weights": WEIGHTS}
SEARCH = {"target_roles": ["data engineer", "analytics engineer"], "levels": ["entry", "junior"], "level_stretch": 1, "locations": ["Bristol", "Bath", "remote"],
          "relocate": False, "right_to_work": ["UK"], "needs_sponsorship": False,
          "work_modes": ["remote", "hybrid"], "max_office_days": 2, "min_salary": 30000, "salary_currency": "GBP",
          "hard_no": ["unpaid", "commission only"]}



def fails(f, *args, part):
    with pytest.raises(PL.Failed) as e:
        f(*args)
    assert any(part in err for err in e.value.args[0]), (part, e.value.args[0])


def run(argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = PL.main(argv)
    return code, out.getvalue() + err.getvalue()


def write(folder, name, value):
    (folder / name).write_text(json.dumps(value, ensure_ascii=False))


def change(f):
    """A copy of ANALYSIS changed by f."""
    a = copy.deepcopy(ANALYSIS)
    f(a)
    return a


lg = lambda **kw: (lambda a: a["logistics"].update(kw))   # noqa: E731
lv = lambda real: (lambda a: a["level"].update(real=real))   # noqa: E731
sal = lambda **kw: lg(salary={"min": None, "max": None, "currency": "GBP", "period": "year", **kw})  # noqa: E731
need = lambda s: s.update(needs_sponsorship=True)   # noqa: E731
uk = lambda s: s.update(locations=["United Kingdom"])   # noqa: E731
ADVERT = (REPO / "examples" / "vacancies" / "kestrel.md").read_text()
MANIFEST = {"search": SEARCH, "scoring": SCORING}


# ---------------------------------------------------------------- a vacancy on disk

@pytest.fixture
def case(tmp_path):
    """Kestrel prepared in a work folder, with a good analysis.json."""
    work = tmp_path / "work"
    folder = PL.prepare_from_file(work, REPO / "examples" / "vacancies" / "kestrel.md", WID)
    write(folder, "analysis.json", ANALYSIS)
    return SimpleNamespace(tmp=tmp_path, work=work, folder=folder, repo=tmp_path / "repo")


@pytest.fixture
def scored(case):
    """Gate passed and a good match.json checked: apply 97, certain."""
    PL.run_gate(case.work, WID, ALEX)
    write(case.folder, "match.json", MATCH)
    PL.check_match(case.work, WID, ALEX)
    return case


@pytest.fixture
def uncertain(scored):
    """SQL missing: stretch 66, uncertain, so the judge is next."""
    m = copy.deepcopy(MATCH)
    m["assessments"][0] = {"req_id": "E1", "status": "missing", "evidence": [], "note": ""}
    write(scored.folder, "match.json", m)
    scored.result = PL.check_match(scored.work, WID, ALEX)
    return scored


# ---------------------------------------------------------------- prepare

def test_prepare_from_a_file_keeps_the_header_and_text(tmp_path):
    work = tmp_path / "work"
    kestrel = REPO / "examples" / "vacancies" / "kestrel.md"
    folder = PL.prepare_from_file(work, kestrel, WID)
    md = (folder / "vacancy.md").read_text()
    assert md.startswith("# Junior Data Engineer\nCompany: Kestrel Energy Data\n"), md[:80]
    assert "\n## Advert\n\nKestrel Energy Data helps" in md and md.count("## Advert") == 1
    meta = json.loads((folder / "meta.json").read_text())
    assert meta["link"] == "https://example.com/jobs/kestrel-junior-data-engineer"
    assert meta["title"] == "Junior Data Engineer" and meta["from"] == "file"
    fails(PL.prepare_from_file, work, kestrel, WID, part="already exists")
    fails(PL.prepare_from_file, work, kestrel, "Bad_ID", part="lower-case")


def test_prepare_from_a_plain_text_file(tmp_path):
    plain = tmp_path / "My Advert.txt"
    plain.write_text("We need SQL.\n")
    folder = PL.prepare_from_file(tmp_path / "work", plain)
    assert folder.name == "my-advert" and "We need SQL." in (folder / "vacancy.md").read_text()


def test_prepare_from_a_collector_run(tmp_path):
    """The description by key; the snippet when there is none."""
    work, data = tmp_path / "work", tmp_path / "data"
    data.mkdir()
    rows = [{"n": 1, "key": "reed:1", "title": "Data Engineer", "company": "Fabrikam", "location": "Leeds",
             "link": "https://example.com/1", "source": "reed", "snippet": "short"},
            {"n": 2, "key": "reed:2", "title": "BI Developer", "company": "Contoso", "location": "Bath",
             "link": "https://example.com/2", "source": "reed", "snippet": "only a snippet"}]
    (data / "candidates_2026-12-01.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    (data / "descriptions_2026-12-01.jsonl").write_text(
        json.dumps({"key": "reed:1", "description": "Full text with SQL."}) + "\n")
    f1 = PL.prepare_from_run(work, data, "2026-12-01", 1)
    assert f1.name == "2026-12-01-n1" and "Full text with SQL." in (f1 / "vacancy.md").read_text()
    assert json.loads((f1 / "meta.json").read_text())["full_description"] is True
    f2 = PL.prepare_from_run(work, data, "2026-12-01", 2)
    assert "only a snippet" in (f2 / "vacancy.md").read_text()
    fails(PL.prepare_from_run, work, data, "2026-12-01", 9, part="no candidate 9")
    fails(PL.prepare_from_run, work, data, "2026-11-30", 1, part="use the date of a collection")


# ---------------------------------------------------------------- check-analysis

def test_check_analysis_accepts_good_output(case):
    assert PL.check_analysis(case.work, WID)["work_id"] == WID
    (case.folder / "analysis.json").unlink()
    fails(PL.check_analysis, case.work, WID, part="analysis.json not found")


BAD_ANALYSIS = [
    (lambda a: a["requirements"][0].update(quote="Expert SQL and Snowflake"), "E1: quote not found"),
    (lambda a: a["level"]["quotes"].append("5 years"), "level: quote not found"),
    (lambda a: a["requirements"][1].update(id="E3"), "duplicate IDs"),
    (lambda a: a["requirements"][3].update(id="E5"), "E IDs must run"),
    (lambda a: a["requirements"][4].update(kind="essential"), "does not fit the ID"),
    (lambda a: a["keywords"].append({"term": "x", "req_ids": ["D7"]}), "D7 is not a requirement"),
    (lambda a: a.update(work_id="other"), "expected 'demo-kestrel'"),
    (lambda a: a.pop("summary"), "missing 'summary'"),
    (lambda a: a.update(verdict="apply"), "unexpected key 'verdict'"),
    (lambda a: a["red_flags"].append({"id": "RF2", "type": "vague", "quote": "dbt.", "note": ""}),
     "RF IDs must run"),
    (lambda a: a.update(requirements=[dict(a["requirements"][4], id="D1")]), "at least one essential"),
    (lambda a: a["logistics"]["quotes"].append("Fully remote."), "logistics: quote not found"),
    (lambda a: a["logistics"]["salary"].update(min=40000), "min is above max"),
    (lambda a: a["requirements"][0].pop("importance"), "missing 'importance'"),
    (lambda a: a["requirements"][0].update(importance="key"), "is not one of"),
    (lambda a: a.update(work_mode="hybrid"), "unexpected key 'work_mode'"),
    (lambda a: a.update(schema_version=2), "must be 3"),
    (lambda a: a.pop("role"), "missing 'role'"),
    (lambda a: a["role"].update(quote="Senior Platform Engineer"), "role: quote not found"),
    (lambda a: a.update(requirements=[a["requirements"][3]]), "at least one must be a skill"),
]


@pytest.mark.parametrize("f, part", BAD_ANALYSIS, ids=[p for _, p in BAD_ANALYSIS])
def test_a_bad_analysis_is_rejected(case, f, part):
    write(case.folder, "analysis.json", change(f))
    fails(PL.check_analysis, case.work, WID, part=part)


def test_an_analysis_that_is_not_json_is_rejected(case):
    (case.folder / "analysis.json").write_text("{not json")
    fails(PL.check_analysis, case.work, WID, part="not valid JSON")


def test_quotes_survive_typography(case):
    """Curly quotes, dashes, case, line breaks and markdown emphasis."""
    a = copy.deepcopy(ANALYSIS)
    a["requirements"][0]["quote"] = "GOOD SQL:   joins,\naggregations"
    a["red_flags"] = [{"id": "RF1", "type": "salary", "quote": "£32,000 – £36,000", "note": ""}]
    write(case.folder, "analysis.json", a)
    PL.check_analysis(case.work, WID)


# ---------------------------------------------------------------- gate and check-match

def test_gate_passes_and_check_match_writes_result_and_report(case):
    fails(PL.check_match, case.work, WID, ALEX, part="run gate first")
    state = PL.run_gate(case.work, WID, ALEX)
    assert state == {"work_id": WID, "fired": [], "override": False}, state
    assert json.loads((case.folder / "gate.json").read_text())["fired"] == []
    assert not (case.folder / "result.json").exists()
    write(case.folder, "match.json", MATCH)
    result = PL.check_match(case.work, WID, ALEX)
    # weights: E1 3, E2 3, E3 2, D1 1, D2 0.5 (E4 is right to work: not scored); D2 partial: 9.25 of 9.5
    assert (result["verdict"], result["score"], result["certain"]) == ("apply", 97, True), result
    assert result["stage"] == "formula" and result["features"]["fit"] == 97.4
    assert json.loads((case.folder / "result.json").read_text())["verdict"] == "apply"
    rep = (case.folder / "report.md").read_text()
    assert "## Verdict: APPLY (97/100)" in rep and "The formula is certain." in rep, rep
    assert "HF-F4: Wrote the SQL views" in rep and "| D2 | Cloud (AWS) | minor | partial |" in rep
    assert "| E4 | Right to work in the UK | not scored | met |" in rep
    assert "Kestrel Energy Data · Bristol · hybrid, 2 office days a week · GBP 32,000–36,000 a year" in rep
    assert "alex.morgan@example.com" not in rep   # contacts never reach the report
    assert 'Role: data engineer ("Junior Data Engineer")' in rep, rep


CONFLICT = {"field": "hard_no", "severity": "hard", "note": "x"}
BAD_MATCH = [
    (lambda m: m["assessments"][0].update(evidence=["HF-F99"]), "HF-F99 does not exist"),
    (lambda m: m["assessments"].pop(), "D2: assessed 0 times"),
    (lambda m: m["assessments"].append(dict(m["assessments"][0])), "E1: assessed 2 times"),
    (lambda m: m["assessments"].append({"req_id": "E9", "status": "missing", "evidence": [], "note": ""}),
     "E9: not a requirement"),
    (lambda m: m["assessments"][2].update(evidence=[]), "E3: met needs at least one"),
    (lambda m: m["assessments"][2].update(evidence=["HF-X2"]), "E3: met needs at least one"),
    (lambda m: m["assessments"][2].update(evidence=["HF-F7", "HF-X2"]), "HF-X2 is a 'Do not say' item"),
    (lambda m: m["strengths"][0].update(evidence=["HF-X1"]), "does not match"),
    (lambda m: m["strengths"][0].update(evidence=["ZZ-F1"]), "ZZ-F1 does not exist"),
    (lambda m: m["gaps"][0].update(req_ids=["D9"]), "D9 is not a requirement"),
    (lambda m: m["conflicts"].extend([CONFLICT, CONFLICT]), "hard_no appears more"),
    (lambda m: m["conflicts"].append(dict(CONFLICT, field="level")), "is not one of"),
    (lambda m: m.update(preferences=[]), "unexpected key 'preferences'"),
    (lambda m: m.update(score=90), "unexpected key 'score'"),
    # a role conflict only when the advert's role is not one of the target roles
    (lambda m: m["conflicts"].append({"field": "role", "severity": "soft", "note": "x"}),
     "'data engineer' is one of your target roles"),
]


@pytest.mark.parametrize("f, part", BAD_MATCH, ids=[p for _, p in BAD_MATCH])
def test_a_bad_match_is_rejected(scored, f, part):
    m = copy.deepcopy(MATCH)
    f(m)
    write(scored.folder, "match.json", m)
    fails(PL.check_match, scored.work, WID, ALEX, part=part)


@pytest.mark.parametrize("field", ["location", "work_mode", "salary", "right_to_work"])
def test_the_scorer_may_not_give_logistics_conflicts(field):
    errs = PL.match_errors(dict(MATCH, conflicts=[{"field": field, "severity": "soft", "note": "x"}]),
                           ANALYSIS, {}, ["data engineer"])
    assert errs[0] == f"conflicts: {field} is checked by code from analysis.json; leave it out", errs


def test_a_role_conflict_needs_target_roles():
    errs = PL.match_errors(dict(MATCH, conflicts=[{"field": "role", "severity": "soft", "note": "x"}]),
                           ANALYSIS, {}, [])
    assert any("needs search.target_roles" in e for e in errs), errs


def test_missing_with_a_do_not_say_id_explains_why(scored):
    m = copy.deepcopy(MATCH)
    m["assessments"][4] = {"req_id": "D1", "status": "missing", "evidence": ["HF-X2"], "note": ""}
    write(scored.folder, "match.json", m)
    assert PL.check_match(scored.work, WID, ALEX)["score"] == 87   # 8.25 of 9.5


# ---------------------------------------------------------------- gates, one by one

def gated(f=None, search_change=None, text=ADVERT):
    a, s = copy.deepcopy(ANALYSIS), copy.deepcopy(SEARCH)
    if f:
        f(a)
    if search_change:
        search_change(s)
    return [g["gate"] for g in PL.gates(a, s, text)]


LONDON = lg(locations=["London"], work_mode="onsite", office_days_per_week=5)


@pytest.mark.parametrize("f, search_change, text, expected", [
    (None, None, ADVERT, []),
    (None, need, ADVERT, ["right_to_work"]),
    (lg(country="United States"), None, ADVERT, ["right_to_work"]),
    (lg(country="United Kingdom"), None, ADVERT, []),                       # same country as UK
    (lg(country="United States", sponsorship="unclear"), None, ADVERT, []),  # unclear passes
    (lg(country="United States", sponsorship="offered"), None, ADVERT, []),
    (None, None, ADVERT + "\nThis is an unpaid placement.", ["hard_no"]),
    (None, None, ADVERT + "\nCommission-only bonus scheme.", []),           # whole words only
    (None, None, ADVERT + "\nPaid weekly, COMMISSION  ONLY.", ["hard_no"]),
    # level: the profile decides, not the code
    (lv("mid"), None, ADVERT, []),                                          # 1 step up, stretch 1
    (lv("senior"), None, ADVERT, ["level"]),                                # 2 steps up
    (lv("mid"), lambda s: s.update(level_stretch=0), ADVERT, ["level"]),
    (lv("lead"), lambda s: s.update(levels=["senior", "lead"]), ADVERT, []),   # a senior candidate
    (lv("entry"), lambda s: s.update(levels=["senior"]), ADVERT, []),          # below: never a gate
    (lv("unclear"), None, ADVERT, []),
    # location: only when the office is needed and clearly elsewhere
    (LONDON, None, ADVERT, ["location"]),
    (LONDON, lambda s: s.update(relocate=True), ADVERT, []),
    (lg(locations=["London"], work_mode="remote", office_days_per_week=None), None, ADVERT, []),
    (lg(locations=["London"], work_mode="hybrid", office_days_per_week=None), None, ADVERT, []),
    (lg(locations=["London"], work_mode="hybrid", office_days_per_week=1), None, ADVERT, ["location"]),
    (lg(locations=[], work_mode="onsite"), None, ADVERT, []),
    (lg(locations=["Bath, Somerset"], work_mode="onsite"), None, ADVERT, []),
    (lg(locations=["Remote"], work_mode="onsite"), lambda s: s.update(locations=["remote"]), ADVERT,
     ["location"]),
    (lg(locations=["London"], work_mode="onsite"), uk, ADVERT, []),            # a country covers its offices
])
def test_gates(f, search_change, text, expected):
    assert gated(f, search_change, text) == expected


# ---------------------------------------------------------------- logistics checked by code

def lgx(f=None, search_change=None, overridden=()):
    a, s = copy.deepcopy(ANALYSIS), copy.deepcopy(SEARCH)
    if f:
        f(a)
    if search_change:
        search_change(s)
    return {c["field"]: (c["status"], c.get("severity")) for c in PL.logistics(a, s, overridden)}


OK, UNKNOWN, HARD, SOFT = ("compatible", None), ("unknown", None), ("conflict", "hard"), ("conflict", "soft")


def test_logistics_of_the_demo_vacancy_are_all_compatible():
    assert lgx() == {"right_to_work": OK, "location": OK, "work_mode": OK, "salary": OK}


@pytest.mark.parametrize("f, search_change, field, expected", [
    # right to work
    (lg(sponsorship="offered", country="United States"), None, "right_to_work", OK),
    (lg(country="United Kingdom"), None, "right_to_work", OK),
    (lg(country="United States"), None, "right_to_work", HARD),
    (lg(country="United States", sponsorship="unclear"), None, "right_to_work", UNKNOWN),
    (lg(country=None, sponsorship="unclear"), None, "right_to_work", UNKNOWN),   # not "no conflict"
    (None, need, "right_to_work", HARD),
    (lg(sponsorship="unclear"), need, "right_to_work", UNKNOWN),
    # location
    (lg(work_mode="remote", office_days_per_week=None, locations=[]), None, "location", OK),
    (lg(work_mode="unclear", office_days_per_week=None), None, "location", UNKNOWN),
    (lg(work_mode="onsite", locations=[]), None, "location", UNKNOWN),
    (lg(work_mode="onsite", locations=["Bath, Somerset"]), None, "location", OK),
    (lg(work_mode="onsite", locations=["London"]), None, "location", HARD),
    (lg(work_mode="onsite", locations=["London"]), lambda s: s.update(relocate=True), "location", SOFT),
    (lg(locations=["London"], office_days_per_week=None), None, "location", SOFT),
    # a country among the places covers every office in it
    (lg(work_mode="onsite", locations=["London"]), uk, "location", OK),
    (lg(work_mode="onsite", locations=["Dublin"], country="Ireland"), uk, "location", HARD),
    # work mode and office days
    (lg(work_mode="unclear", office_days_per_week=None), None, "work_mode", UNKNOWN),
    (lg(work_mode="onsite"), None, "work_mode", SOFT),
    (lg(office_days_per_week=3), None, "work_mode", SOFT),
    (lg(office_days_per_week=None), None, "work_mode", UNKNOWN),
    (lg(office_days_per_week=None), lambda s: s.update(max_office_days=5), "work_mode", OK),
    (lg(work_mode="remote", office_days_per_week=None), None, "work_mode", OK),
    (lg(work_mode="remote"), lambda s: s.update(work_modes=["onsite"]), "work_mode", SOFT),
    # salary: yearly, in the profile's currency; a day rate or another currency is not converted
    (sal(), None, "salary", UNKNOWN),
    (sal(min=25000, max=28000), None, "salary", SOFT),
    (sal(min=28000, max=32000), None, "salary", OK),                  # the top reaches the minimum
    (sal(min=29000), None, "salary", SOFT),
    (sal(max=2500, period="month"), None, "salary", OK),              # 30,000 a year
    (sal(max=2400, period="month"), None, "salary", SOFT),
    (sal(min=300, max=350, period="day"), None, "salary", UNKNOWN),
    (sal(min=20, period="hour"), None, "salary", UNKNOWN),
    (sal(min=25000, max=28000, currency="EUR"), None, "salary", UNKNOWN),
    (sal(min=25000, max=28000, currency="£"), None, "salary", SOFT),
    (sal(min=25000, max=28000, currency=None), None, "salary", SOFT),
    (sal(min=25000), lambda s: s.update(min_salary=0), "salary", OK),
])
def test_logistics(f, search_change, field, expected):
    assert lgx(f, search_change)[field] == expected


def test_an_overridden_gate_is_a_soft_conflict_that_says_why():
    onsite_london = lg(work_mode="onsite", locations=["London"])
    assert lgx(onsite_london, overridden={"location"})["location"] == SOFT
    checks = PL.logistics(change(onsite_london), SEARCH, {"location"})
    assert "gate overridden" in next(c for c in checks if c["field"] == "location")["note"]


def test_a_logistics_conflict_costs_points_like_a_soft_conflict():
    base = PL.aggregate(ANALYSIS, MATCH, MANIFEST)
    assert base["features"]["logistics_unknown"] == 0 and not any("not checked" in r for r in base["reasons"])
    r = PL.aggregate(change(sal(min=25000, max=28000)), MATCH, MANIFEST)
    assert r["score"] == base["score"] - 10, (r["score"], base["score"])
    assert {"field": "salary", "severity": "soft", "by": "code",
            "note": "up to GBP 28,000 a year, below your minimum GBP 30,000"} in r["conflicts"], r["conflicts"]


def test_unknown_logistics_are_shown_not_counted():
    a = change(sal())
    lg(office_days_per_week=None)(a)
    base = PL.aggregate(ANALYSIS, MATCH, MANIFEST)
    r = PL.aggregate(a, MATCH, MANIFEST)
    assert r["score"] == base["score"] and r["features"]["logistics_unknown"] == 2, r
    assert "not checked, the advert does not say enough: work_mode (hybrid, office days not stated; you " \
        "accept up to 2); salary (no salary in the advert)" in r["reasons"], r["reasons"]


# ---------------------------------------------------------------- gate flow

def test_a_gate_stops_the_vacancy_and_the_person_can_override_it(case):
    a = copy.deepcopy(ANALYSIS)
    a["logistics"].update(locations=["London"], work_mode="onsite", office_days_per_week=5,
                          quotes=["Salary £32,000 - £36,000."])
    write(case.folder, "analysis.json", a)
    write(case.folder, "match.json", MATCH)
    state = PL.run_gate(case.work, WID, ALEX)
    assert [g["gate"] for g in state["fired"]] == ["location"] and not state["override"]
    res = json.loads((case.folder / "result.json").read_text())
    assert (res["stage"], res["verdict"], res["score"], res["certain"]) == ("gate", "skip", None, True)
    assert res["features"]["level_gap"] == 0 and res["features"]["fit"] is None
    # the logistics are shown even when the gate stops the vacancy
    assert {c["field"]: c["status"] for c in res["logistics"]} == {
        "right_to_work": "compatible", "location": "conflict", "work_mode": "conflict", "salary": "compatible"}
    assert res["features"]["logistics_unknown"] == 0
    assert set(res["versions"]["agents"]) == {"vacancy-analyst"}   # the Scorer never ran
    rep = (case.folder / "report.md").read_text()
    assert "## Verdict: SKIP (stopped at the gate)" in rep and "gate demo-kestrel --override" in rep, rep
    assert "| E1 | SQL | core |" in rep
    fails(PL.check_match, case.work, WID, ALEX, part="stopped at the gate (location)")

    state = PL.run_gate(case.work, WID, ALEX, override=True)
    assert state["override"] and not (case.folder / "result.json").exists()
    res = PL.check_match(case.work, WID, ALEX)
    assert res["gate_overridden"] and res["verdict"] == "apply"
    rep = (case.folder / "report.md").read_text()
    assert "Gate overridden by the person: location:" in rep
    assert "## Logistics (checked by code)" in rep and "| location | conflict (soft) | office in London" in rep, rep
    assert {"field": "location", "severity": "soft", "by": "code"}.items() <= next(
        c for c in res["conflicts"] if c["field"] == "location").items(), res["conflicts"]


# ---------------------------------------------------------------- aggregation: weights, caps, conflicts, certainty

def agg(spec, statuses, conflicts=(), level="junior", search=SEARCH, scoring=SCORING, role="web developer"):
    """spec: "E core", "D minor", "E standard location", ...; statuses in the same order."""
    reqs, count = [], {"E": 0, "D": 0}
    for item in spec:
        kind, importance, *category = item.split()
        count[kind] += 1
        reqs.append({"id": f"{kind}{count[kind]}", "kind": "essential" if kind == "E" else "desirable",
                     "importance": importance, "category": (category or ["skill"])[0]})
    a = {"requirements": reqs, "level": {"real": level}, "role": {"text": role, "quote": role},
         "logistics": LOGISTICS}   # all compatible with SEARCH
    m = {"assessments": [{"req_id": r["id"], "status": s} for r, s in zip(reqs, statuses)],
         "conflicts": [{"field": f, "severity": sev, "note": "x"} for f, sev in conflicts]}
    return PL.aggregate(a, m, {"search": search, "scoring": scoring})


TEN = ["E standard"] * 10
STEPS1 = dict(SCORING, weights=dict(WEIGHTS, uncertainty_steps=1))


def tens(met, partial=0, unknown=0):
    return ["met"] * met + ["partial"] * partial + ["unknown"] * unknown + \
        ["missing"] * (10 - met - partial - unknown)


def vsc(r):
    return r["verdict"], r["score"], r["certain"]


@pytest.mark.parametrize("statuses, expected", [
    (tens(10), ("apply", 100, True)),
    (tens(8), ("apply", 80, True)),
    (tens(7), ("apply", 70, False)),          # on the threshold
    (tens(6), ("stretch", 60, True)),
    (tens(5), ("stretch", 50, False)),        # 5 from stretch_min
    (tens(3), ("skip", 30, True)),
    (tens(0), ("skip", 0, True)),
    (tens(7, partial=1), ("apply", 75, False)),
])
def test_verdict_and_certainty_from_the_score(statuses, expected):
    assert vsc(agg(TEN, statuses)) == expected


def test_a_score_near_a_threshold_says_why_it_is_uncertain():
    assert agg(TEN, tens(7))["uncertain_reasons"] == ["score 70 is within 7 of apply_min 70"]


def test_importance_and_the_desirable_factor():
    """core 3, minor 1, desirable core 1.5"""
    assert agg(["E core", "D core"], ["met", "missing"])["score"] == 67
    assert agg(["E core", "E minor"], ["met", "missing"])["score"] == 75


def test_a_missing_core_essential_caps_apply_at_stretch():
    r = agg(["E core"] * 5, ["missing"] + ["met"] * 4)
    assert (r["verdict"], r["score"], r["core_missing"]) == ("stretch", 80, ["E1"]), r
    assert not r["certain"] and "core essential E1 is missing" in r["uncertain_reasons"][0]
    r = agg(["E standard"] + ["E core"] * 4, ["missing"] + ["met"] * 4)
    assert vsc(r) == ("apply", 86, True)                                    # standard: no cap
    r = agg(["D core"] + ["E core"] * 4, ["missing"] + ["met"] * 4)
    assert r["core_missing"] == [] and r["verdict"] == "apply"              # desirable: no cap


def test_unknown_over_a_fifth_of_the_weight_is_uncertain():
    r = agg(["E core"] * 5 + ["E standard"] * 2, ["met"] * 5 + ["unknown"] * 2)
    assert (r["verdict"], r["score"]) == ("apply", 79) and r["features"]["unknown_share"] == 0.211
    assert r["uncertain_reasons"] == ["requirements with status unknown carry 21% of the weight"], r


# ---------------------------------------------------------------- fit and evidence coverage

def test_unknown_is_shown_apart_from_the_fit():
    # 7 met, 3 unknown of 10 standard: score 70 counts unknown as 0, but the known part fits fully
    r = agg(TEN, tens(7, unknown=3))
    f = r["features"]
    assert (r["score"], f["fit"], f["fit_known"], f["fit_ceiling"]) == (70, 70.0, 100.0, 100.0)
    assert "evidence: the profile answers 70% of the requirement weight, and on that part the fit is 100; " \
        "unknown: E8, E9, E10 (counted as 0, up to 30 more points of fit if met)" in r["reasons"], r["reasons"]


def test_no_unknown_no_evidence_line():
    r = agg(TEN, tens(6, partial=2))
    assert r["features"]["fit_known"] == r["features"]["fit"] == r["features"]["fit_ceiling"] == 70.0
    assert r["features"]["unknown_can_change"] is False
    assert not any(x.startswith(("evidence:", "worth asking")) for x in r["reasons"])


def test_all_unknown_has_no_known_fit():
    f = agg(TEN, tens(0, unknown=10))["features"]
    assert (f["fit"], f["fit_known"], f["fit_ceiling"]) == (0.0, None, 100.0)


@pytest.mark.parametrize("statuses, asks, verdict", [
    (tens(5, unknown=2), True, "apply"),        # stretch 50; if E6, E7 are met: 70, apply
    (tens(3, unknown=1), False, None),          # skip 30; 40 if met is still skip
    (tens(4, unknown=1), True, "stretch"),      # skip 40; 50 if met: stretch
])
def test_worth_asking_only_when_the_unknowns_can_change_the_verdict(statuses, asks, verdict):
    r = agg(TEN, statuses)
    assert r["features"]["unknown_can_change"] is asks
    ask = [x for x in r["reasons"] if x.startswith("worth asking")]
    assert bool(ask) is asks and (not asks or ask[0].endswith(f"the verdict becomes {verdict}")), ask


def test_unknowns_cannot_lift_past_a_cap_or_a_hard_conflict():
    capped = agg(["E core"] * 4 + ["E standard"] * 6, ["missing"] + ["met"] * 3 + ["met"] * 4 + ["unknown"] * 2)
    assert capped["verdict"] == "stretch" and capped["features"]["unknown_can_change"] is False
    hard = agg(TEN, tens(5, unknown=5), [("hard_no", "hard")])
    assert hard["verdict"] == "skip" and hard["features"]["unknown_can_change"] is False


def test_logistics_requirements_are_never_scored():
    assert agg(TEN + ["E core location", "E core salary"], tens(10) + ["missing", "missing"])["score"] == 100


def test_soft_conflicts_cost_points():
    r = agg(TEN, tens(10), [("work_mode", "soft"), ("salary", "soft")])
    assert (r["score"], r["verdict"], r["features"]["soft_conflicts"]) == (80, "apply", 2), r
    assert r["reasons"][0].startswith("score 80 of 100: fit 100 minus 10 × 2 soft conflicts")


def test_a_hard_conflict_skips_and_is_never_sent_to_the_judge():
    r = agg(TEN, tens(10), [("location", "hard")])
    assert vsc(r) == ("skip", 100, True) and r["hard_conflicts"] == ["location: x"]
    assert agg(TEN, tens(7), [("location", "hard")])["certain"]


@pytest.mark.parametrize("field", ["right_to_work", "hard_no"])
def test_some_conflicts_are_always_hard(field):
    r = agg(TEN, tens(10), [(field, "soft")])
    assert r["verdict"] == "skip" and r["conflicts"][0]["severity"] == "hard", r
    assert not r["auto_skip_allowed"]


def test_auto_skip_needs_a_hard_conflict_and_the_profiles_permission():
    auto = dict(SCORING, auto_skip_hard_conflicts=True)
    assert agg(TEN, tens(10), [("location", "hard")], scoring=auto)["auto_skip_allowed"]
    assert not agg(TEN, tens(0), scoring=auto)["auto_skip_allowed"]   # a low score is not a hard conflict


def test_level_conflicts_come_from_the_profiles_levels():
    r = agg(TEN, tens(10), level="mid")
    assert r["score"] == 90 and r["features"]["level_gap"] == 1
    assert r["conflicts"] == [{"field": "level", "severity": "soft", "by": "code",
                               "note": "real level mid is 1 step above your highest level junior"}], r
    senior = dict(SEARCH, levels=["senior", "lead"])
    assert agg(TEN, tens(10), level="lead", search=senior)["score"] == 100
    r = agg(TEN, tens(10), level="junior", search=senior)
    assert r["score"] == 90 and "below your levels" in r["conflicts"][0]["note"]
    assert agg(TEN, tens(10), level="unclear")["features"]["level_gap"] is None


def test_weights_come_from_the_profile():
    heavy = dict(SCORING, weights=dict(WEIGHTS, core=8, soft_conflict_penalty=0))
    assert agg(["E core", "E minor"], ["met", "missing"], scoring=heavy)["score"] == 89
    assert agg(TEN, tens(10), [("salary", "soft")], scoring=heavy)["score"] == 100


def test_features():
    r = agg(["E core", "E standard", "D minor", "D standard"], ["met", "partial", "unknown", "met"],
            [("salary", "soft")], level="mid")
    assert r["features"] == {"fit": 76.9, "fit_known": 83.3, "fit_ceiling": 84.6, "score": 57,
                             "core_missing": 0, "essential_met_share": 0.8, "desirable_met_share": 0.667,
                             "unknown_share": 0.077, "unknown_can_change": False, "soft_conflicts": 2,
                             "hard_conflicts": 0, "level_gap": 1, "role_conflict": 0,
                             "steps_to_change": 1, "logistics_unknown": 0}, r["features"]


def test_stability_counts_the_status_steps_that_change_the_verdict():
    r = agg(TEN, tens(8), scoring=STEPS1)       # 80: two steps down are 70, still apply
    assert r["certain"] and r["features"]["steps_to_change"] is None, r
    r = agg(TEN, tens(7, partial=1), scoring=STEPS1)   # 75: one partial -> missing is 70, one more 65
    assert r["features"]["steps_to_change"] == 2
    assert r["uncertain_reasons"] == ["score 75 is within 7 of apply_min 70"], r
    assert "stability: the verdict becomes stretch with 2 status steps" in r["reasons"][-1], r
    r = agg(TEN, tens(10), scoring=STEPS1)
    assert r["features"]["steps_to_change"] is None and r["certain"], r
    assert r["reasons"][-1] == "stability: the verdict holds for any 2 status steps", r
    assert agg(TEN, tens(7), scoring=STEPS1)["features"]["steps_to_change"] == 1


def test_with_few_requirements_one_step_is_a_lot():
    r = agg(["E core", "E minor"], ["met", "met"], scoring=STEPS1)
    assert r["verdict"] == "apply" and not r["certain"], r
    assert r["uncertain_reasons"] == ["the verdict becomes stretch if E1 met -> partial (1 step; another "
                                      "Scorer run can differ this much)"], r


def test_stability_under_a_hard_conflict_or_a_core_cap():
    r = agg(TEN, tens(7), [("location", "hard")], scoring=STEPS1)
    assert r["certain"] and r["features"]["steps_to_change"] is None, "a hard conflict skips regardless"
    # a missing core essential that becomes partial lifts the cap
    r = agg(["E core"] * 5, ["missing"] + ["met"] * 4, scoring=STEPS1)
    assert r["verdict"] == "stretch" and "E1 missing -> partial" in " ".join(r["uncertain_reasons"]), r


def test_compare_two_scorer_runs():
    ca = {"requirements": [{"id": f"E{i}", "kind": "essential", "importance": "standard", "category": "skill"}
                           for i in range(1, 11)] + [{"id": "E11", "kind": "essential", "importance": "core",
                                                      "category": "location"}],
          "level": {"real": "junior"}, "role": {"text": "web developer", "quote": "x"},
          "logistics": LOGISTICS}

    def scorer_run(statuses, conflicts=()):
        return {"assessments": [{"req_id": f"E{i}", "status": s,
                                 "evidence": ["HF-F1"] if s in ("met", "partial") else [], "note": "x"}
                                for i, s in enumerate(statuses, 1)],
                "conflicts": [{"field": f, "severity": s, "note": "x"} for f, s in conflicts]}

    lines = PL.compare_matches(ca, scorer_run(tens(7) + ["met"]),
                               scorer_run(tens(6, partial=1) + ["unknown"], [("salary", "soft")]), MANIFEST)
    assert lines == ["run 1: apply 70; run 2: stretch 55",
                     "E7 (standard): met -> partial, -5 points; evidence ['HF-F1'] -> ['HF-F1']",
                     "E11 (core logistics): met -> unknown, +0 points; evidence ['HF-F1'] -> []",
                     "same status: 9 of 11",
                     "conflicts: [] -> [('salary', 'soft')]"], lines


def test_a_neighbouring_role_is_soft_and_never_a_plain_apply():
    r = agg(TEN, tens(10), [("role", "soft")])
    assert vsc(r) == ("stretch", 90, False), r
    assert "the role 'web developer' is not one of your target roles" in r["uncertain_reasons"][0], r
    assert any("neighbour of your target roles" in x for x in r["reasons"]) and r["features"]["role_conflict"] == 1
    r = agg(TEN, tens(5), [("role", "soft")])
    assert r["verdict"] == "skip" and r["score"] == 40, r          # below stretch: no cap needed


def test_another_line_of_work_is_a_hard_role_conflict():
    r = agg(TEN, tens(10), [("role", "hard")])
    assert vsc(r) == ("skip", 100, True) and r["features"]["role_conflict"] == 2, r


# ---------------------------------------------------------------- judge: only when the formula is uncertain

def test_no_judge_when_the_formula_is_certain(scored):
    fails(PL.check_judge, scored.work, WID, ALEX, part="the formula is certain")


def test_the_judge_writes_the_recommendation(uncertain):
    res = uncertain.result   # 6.25 of 9.5
    assert vsc(res) == ("stretch", 66, False), res
    assert "Next: the verdict-judge." in (uncertain.folder / "report.md").read_text()
    fails(PL.check_judge, uncertain.work, WID, ALEX, part="judge.json not found")
    write(uncertain.folder, "judge.json", JUDGE)
    res = PL.check_judge(uncertain.work, WID, ALEX)
    assert (res["stage"], res["verdict"], res["formula_verdict"]) == ("judge", "stretch", "stretch")
    rep = (uncertain.folder / "report.md").read_text()
    assert "## Recommended: STRETCH (judge, medium confidence)" in rep, rep
    assert "Formula: STRETCH 66/100, uncertain: score 66 is within 7 of apply_min 70" in rep
    assert "- SQL is core and not shown; Python and Git are. (E1, HF-F1)" in rep


def test_the_judge_may_disagree_with_the_formula(uncertain):
    write(uncertain.folder, "judge.json", dict(JUDGE, verdict="apply", agrees_with_formula=False))
    res = PL.check_judge(uncertain.work, WID, ALEX)
    assert (res["verdict"], res["formula_verdict"], res["judge"]["agrees_with_formula"]) == \
        ("apply", "stretch", False)


BAD_JUDGE = [
    (lambda j: j["reasons"][0].update(refs=["E9"]), "E9 is not a requirement"),
    (lambda j: j["reasons"][0].update(refs=["HF-F99"]), "HF-F99 is not"),
    (lambda j: j.update(verdict="apply"), "agrees_with_formula must be false"),
    (lambda j: j.update(reasons=[]), "needs at least 1 items"),
    (lambda j: j.update(reasons=j["reasons"] * 4), "more than 3 items"),
    (lambda j: j.update(score=70), "unexpected key 'score'"),
]


@pytest.mark.parametrize("f, part", BAD_JUDGE, ids=[p for _, p in BAD_JUDGE])
def test_a_bad_judgement_is_rejected(uncertain, f, part):
    j = copy.deepcopy(JUDGE)
    f(j)
    write(uncertain.folder, "judge.json", j)
    fails(PL.check_judge, uncertain.work, WID, ALEX, part=part)


def test_the_judge_may_not_apply_over_a_hard_conflict():
    assert PL.judge_errors(dict(JUDGE, verdict="apply", agrees_with_formula=False), ANALYSIS,
                           {"hard_conflicts": ["location: x"], "formula_verdict": "skip"}, {"HF-F1": {}}) == \
        ["verdict apply with a hard conflict is not allowed"]


# ---------------------------------------------------------------- decide: the features go into the log

def test_decide_logs_the_features_and_excludes_skipped_links(uncertain):
    work, repo, folder = uncertain.work, uncertain.repo, uncertain.folder
    plain = uncertain.tmp / "My Advert.txt"
    plain.write_text("We need SQL.\n")
    PL.prepare_from_file(work, plain)
    write(folder, "judge.json", dict(JUDGE, verdict="apply", agrees_with_formula=False))
    res = PL.check_judge(work, WID, ALEX)

    fails(PL.decide, work, repo, "my-advert", "skip", part="run gate and check-match first")
    fails(PL.decide, work, repo, WID, "skip", "", True, part="needs the person")
    assert PL.decide(work, repo, WID, "apply", "good fit")[0].startswith("apply recorded")
    exclude = repo / "settings" / "exclude.txt"
    assert not exclude.exists()
    out = PL.decide(work, repo, WID, "skip", "", False, date(2026, 12, 3))
    assert "link added" in out[1], out
    assert exclude.read_text() == ("https://example.com/jobs/kestrel-junior-data-engineer"
                                   "  # demo-kestrel: Junior Data Engineer, Kestrel Energy Data\n")
    assert "already in" in PL.decide(work, repo, WID, "skip")[1]
    assert exclude.read_text().count("kestrel") == 2   # one line: link and comment
    log = [json.loads(line) for line in (work / "decisions.jsonl").read_text().splitlines()]
    assert [e["decision"] for e in log] == ["apply", "skip", "skip"]
    assert log[1] == {"work_id": WID, "decision": "skip", "by": "person", "verdict": "apply", "stage": "judge",
                      "formula_verdict": "stretch", "judge_verdict": "apply", "certain": False, "score": 66,
                      "features": res["features"], "title": "Junior Data Engineer",
                      "company": "Kestrel Energy Data",
                      "link": "https://example.com/jobs/kestrel-junior-data-engineer", "note": "",
                      "date": "2026-12-03", "versions": res["versions"]}, log[1]


# ---------------------------------------------------------------- versions: what produced each result

def test_the_result_says_which_schemas_agents_code_and_settings_produced_it(uncertain):
    work, folder = uncertain.work, uncertain.folder
    v = json.loads((folder / "result.json").read_text())["versions"]
    assert v["result"] == PL.RESULT_VERSION
    assert v["schemas"] == {"analysis": ANALYSIS["schema_version"], "match": MATCH["schema_version"]}
    assert set(v["agents"]) == {"vacancy-analyst", "match-scorer"}
    assert v["agents"]["vacancy-analyst"]["model"] == "sonnet" and v["agents"]["match-scorer"]["model"] == "opus"
    assert all(len(x["card"]) == 10 for x in v["agents"].values())
    assert len(v["code"]) == 10 and len(v["settings"]) == 10

    write(folder, "judge.json", JUDGE)
    judged = PL.check_judge(work, WID, ALEX)["versions"]
    assert judged["schemas"]["judge"] == JUDGE["schema_version"]
    assert judged["agents"]["verdict-judge"]["model"] == "opus"
    assert {k: judged[k] for k in ("code", "settings")} == {k: v[k] for k in ("code", "settings")}


def test_a_changed_setting_or_agent_card_gets_a_new_version(tmp_path, monkeypatch):
    profile, errors = PL.P.load_profile(ALEX)
    assert not errors
    manifest = profile["manifest"]
    before = PL.versions(manifest, ANALYSIS)
    assert set(before["schemas"]) == {"analysis"} and set(before["agents"]) == {"vacancy-analyst"}
    changed = copy.deepcopy(manifest)
    changed["scoring"]["weights"]["core"] = changed["scoring"]["weights"].get("core", 1) + 1
    assert PL.versions(changed, ANALYSIS)["settings"] != before["settings"]

    cards = tmp_path / "agents"
    cards.mkdir()
    card = (PL.AGENTS / "vacancy-analyst.md").read_text()
    (cards / "vacancy-analyst.md").write_text(card + "\nOne more rule.\n")
    monkeypatch.setattr(PL, "AGENTS", cards)
    after = PL.versions(manifest, ANALYSIS)["agents"]["vacancy-analyst"]
    assert after["model"] == "sonnet" and after["card"] != before["agents"]["vacancy-analyst"]["card"]
    (cards / "vacancy-analyst.md").unlink()
    assert PL.versions(manifest, ANALYSIS)["agents"]["vacancy-analyst"] is None


def test_auto_skip_only_with_the_profiles_permission(uncertain):
    work, repo, folder = uncertain.work, uncertain.repo, uncertain.folder
    res = json.loads((folder / "result.json").read_text())
    write(folder, "result.json", dict(res, auto_skip_allowed=True))
    assert PL.decide(work, repo, WID, "skip", "", True)[0].startswith("skip recorded")
    assert json.loads((work / "decisions.jsonl").read_text().splitlines()[-1])["by"] == "auto"
    fails(PL.decide, work, repo, WID, "apply", "", True, part="needs the person")


# ---------------------------------------------------------------- evidence bundle: the cited facts' text

def test_an_uncertain_match_writes_the_cited_facts_for_the_judge(uncertain):
    b = json.loads((uncertain.folder / "evidence.json").read_text())
    assert b["schema_version"] == 1 and b["work_id"] == WID
    items = {x["id"]: x for x in b["items"]}
    # every ID the Scorer cited, in order, then the facts a cited bullet relies on
    assert list(items) == ["HF-F1", "BS-F1", "HF-F7", "GN-F1", "BS-F2", "DC-F2", "HF-B1", "HF-F2", "HF-F3"]
    assert items["DC-F2"]["text"].startswith("Course labs used AWS S3")
    assert items["DC-F2"]["cited_for"] == ["D2"] and items["DC-F2"]["entry"] == "DC"
    assert b["entries"]["DC"]["type"] == "course" and b["entries"]["BS"]["type"] == "project"
    assert items["HF-F7"]["sources"] == ["P"] and items["HF-F1"]["sources"] == ["CV", "P"]
    assert items["BS-F1"]["cited_for"] == ["E2"]
    assert items["HF-B1"]["kind"] == "bullet" and items["HF-B1"]["relies_on"] == ["HF-F1", "HF-F2", "HF-F3"]
    assert items["HF-F2"]["cited"] is False and items["HF-F1"]["cited"] is True
    assert not any(x["kind"] == "dont" for x in b["items"])


def test_a_certain_match_writes_no_bundle_and_a_new_run_removes_the_old_one(scored):
    assert not (scored.folder / "evidence.json").exists()          # certain: no judge, no bundle
    m = copy.deepcopy(MATCH)
    m["assessments"][0] = {"req_id": "E1", "status": "missing", "evidence": [], "note": ""}
    write(scored.folder, "match.json", m)
    PL.check_match(scored.work, WID, ALEX)
    assert (scored.folder / "evidence.json").exists()
    write(scored.folder, "match.json", MATCH)
    PL.check_match(scored.work, WID, ALEX)
    assert not (scored.folder / "evidence.json").exists()          # stale bundle gone
    PL.run_gate(scored.work, WID, ALEX)
    assert not (scored.folder / "evidence.json").exists()


def test_the_judge_may_cite_only_profile_ids_the_scorer_cited(uncertain):
    write(uncertain.folder, "judge.json",
          dict(JUDGE, reasons=[{"text": "The public repo shows the design.", "refs": ["E2", "BS-F6"]}]))
    fails(PL.check_judge, uncertain.work, WID, ALEX, part="BS-F6 is not among the profile IDs the Scorer cited")
    write(uncertain.folder, "judge.json",
          dict(JUDGE, reasons=[{"text": "The course labs are close to the cloud need.", "refs": ["D2", "DC-F2"]}]))
    assert PL.check_judge(uncertain.work, WID, ALEX)["stage"] == "judge"


def test_a_new_match_makes_the_old_judgement_stale(uncertain):
    write(uncertain.folder, "judge.json", JUDGE)
    PL.check_judge(uncertain.work, WID, ALEX)
    write(uncertain.folder, "match.json", MATCH)
    PL.check_match(uncertain.work, WID, ALEX)
    assert not (uncertain.folder / "judge.json").exists()


# ---------------------------------------------------------------- eval against a golden file

def test_eval_against_golden_files(scored):
    gold = scored.repo / "examples" / "golden"
    gold.mkdir(parents=True)
    (gold / "k.json").write_text(json.dumps({
        "work_id": WID, "advert": "x", "essential_any": [["sql"], ["kafka"]], "level_real": ["junior"],
        "verdict": ["apply", "stretch"], "stage": "formula", "certain": False,
        "importance": {"sql": ["core"], "git": ["core"], "spark": ["core"]}, "not_met": ["dbt"],
        "missing": ["cloud", "sql", "kafka"], "role_conflict": ["hard"]}))
    (gold / "n.json").write_text(json.dumps({
        "work_id": "not-run", "advert": "x", "essential_any": [], "level_real": [], "verdict": "skip"}))
    lines = PL.eval_golden(scored.work, gold)
    for line in ["ok   demo-kestrel: an essential mentions one of ['sql']",
                 "FAIL demo-kestrel: an essential mentions one of ['kafka']",
                 "ok   demo-kestrel: verdict apply, expected ['apply', 'stretch']",
                 "ok   demo-kestrel: stage formula, expected formula",
                 "FAIL demo-kestrel: role conflict none, expected ['hard']",
                 "FAIL demo-kestrel: formula certain True, expected False",
                 "ok   demo-kestrel: importance of 'sql' in ['core']: E1 core",
                 "FAIL demo-kestrel: importance of 'git' in ['core']: E3 standard",
                 "FAIL demo-kestrel: importance of 'spark' in ['core']: no requirement",
                 "FAIL demo-kestrel: no requirement about 'dbt' is met",
                 "FAIL demo-kestrel: a requirement about 'cloud' is missing: ['D2 partial']",
                 "FAIL demo-kestrel: a requirement about 'kafka' is missing: no requirement"]:
        assert line in lines, (line, lines)
    assert any(line.startswith("NOT RUN not-run") for line in lines)


def test_eval_reports_a_stale_run_and_checks_the_rest(scored):
    """A run made by older code is reported, not crashed on; the next golden file is still checked."""
    gold = scored.repo / "examples" / "golden"
    gold.mkdir(parents=True)
    old = scored.work / "demo-old"
    old.mkdir()
    (old / "result.json").write_text(json.dumps({"schema_version": 2, "stage": "formula", "verdict": "apply",
                                                 "certain": True, "features": {"score": 70}}))
    (gold / "a.json").write_text(json.dumps({
        "work_id": "demo-old", "advert": "x", "essential_any": [], "level_real": ["junior"],
        "verdict": "apply", "role_conflict": ["none"]}))
    (gold / "b.json").write_text(json.dumps({
        "work_id": WID, "advert": "x", "essential_any": [], "level_real": ["junior"], "verdict": "apply"}))
    lines = PL.eval_golden(scored.work, gold)
    assert lines[0].startswith(f"STALE demo-old: result.json is format 2, the code writes {PL.RESULT_VERSION}")
    assert "ok   demo-kestrel: verdict apply, expected apply" in lines
    code, out = run(["--work", str(scored.work), "--repo", str(scored.repo), "eval"])
    assert code == 1 and "STALE demo-old" in out


# ---------------------------------------------------------------- profile: audit and status

AUDIT = {"schema_version": 1, "entry": "HF", "summary": "Two findings.", "findings": [
    {"id": "A1", "target": "HF-B3", "kind": "bullet_exceeds_facts", "note": "Says more than HF-F5.",
     "suggestion": {"action": "edit", "text": "Shorter."}},
    {"id": "A2", "target": "HF-F2", "kind": "vague", "note": "About 2 hours: measured?",
     "suggestion": {"action": "ask", "text": "How was it measured?"}, "decision": "rejected"}]}


@pytest.fixture
def prof(tmp_path):
    """A copy of the demo profile with an audit of entry HF."""
    prof = tmp_path / "alex"
    shutil.copytree(ALEX, prof)
    write(prof / "experience" / "harbourline", "audit.json", AUDIT)
    return prof


def test_check_audit(prof):
    assert len(PL.check_audit(prof, "HF")["findings"]) == 2
    fails(PL.check_audit, prof, "ZZ", part="no experience entry 'ZZ'")
    (prof / "experience" / "harbourline" / "audit.json").unlink()
    fails(PL.check_audit, prof, "HF", part="audit.json not found")


BAD_AUDIT = [
    (lambda x: x["findings"][0].update(target="HF-F99"), "HF-F99 is not an ID"),
    (lambda x: x["findings"][0].update(target="BS-F1"), "belongs to entry BS, not HF"),
    (lambda x: x["findings"][1].update(id="A3"), "A IDs must run"),
    (lambda x: x["findings"][0].update(kind="typo"), "is not one of"),
    (lambda x: x["findings"][0].update(decision="maybe"), "is not one of"),
    (lambda x: x.update(entry="BS"), "expected 'HF'"),
]


@pytest.mark.parametrize("f, part", BAD_AUDIT, ids=[p for _, p in BAD_AUDIT])
def test_a_bad_audit_is_rejected(prof, f, part):
    x = copy.deepcopy(AUDIT)
    f(x)
    write(prof / "experience" / "harbourline", "audit.json", x)
    fails(PL.check_audit, prof, "HF", part=part)


def test_profile_status(prof):
    lines, ok = PL.profile_status(prof)
    assert ok and "  HF   Operations Data Analyst: 7 facts, 3 bullets, 3 do-not-say; interview: 0 open questions, " \
        "0 to ask later; audit: 2 findings, 1 undecided" in lines, lines
    knowledge = prof / "experience" / "harbourline" / "knowledge.md"
    knowledge.write_text(knowledge.read_text().replace("[HF-F7]", "[HF-F2]"))
    lines, ok = PL.profile_status(prof)
    assert not ok and any("HF-F2 is used twice" in line for line in lines), lines


# ---------------------------------------------------------------- command line

def test_command_line(case, prof):
    work, repo = case.work, case.repo
    (repo / "examples" / "golden").mkdir(parents=True)
    (repo / "examples" / "golden" / "n.json").write_text(json.dumps({
        "work_id": "not-run", "advert": "x", "essential_any": [], "level_real": [], "verdict": "skip"}))
    write(case.folder, "match.json", MATCH)
    knowledge = prof / "experience" / "harbourline" / "knowledge.md"
    knowledge.write_text(knowledge.read_text().replace("[HF-F7]", "[HF-F2]"))
    plain = case.tmp / "advert.txt"
    plain.write_text("We need SQL.\n")
    base = ["--work", str(work), "--data", str(case.tmp / "data"), "--repo", str(repo), "--profile", str(ALEX)]
    for argv, want_code, wanted in [
        (["check-profile"], 0, ["5 entries"]),
        (["profile-status"], 0, ["errors: 0, warnings: 0"]),
        (["check-analysis", WID], 0, ["2 core", f"next: gate {WID}"]),
        (["gate", WID], 0, ["gate passed"]),
        (["check-match", WID], 0, ["match ok: apply 97/100, certain"]),
        (["compare", WID, str(work / WID / "match.json")], 0, ["run 1: apply 97; run 2: apply 97", "same status: "]),
        (["compare", WID, str(work / "nothing.json")], 1, []),
        (["check-judge", WID], 1, ["the formula is certain"]),
        (["check-analysis", "nothing"], 1, ["check-analysis failed", "not found"]),
        (["prepare", "--file", str(plain), "--run-date", "2026-12-01"], 1, ["either"]),
        (["eval"], 1, ["NOT RUN"]),
    ]:
        code, text = run(base + argv)
        assert code == want_code and all(w in text for w in wanted), (argv, text)
    code, text = run(base[:-1] + [str(prof), "check-audit", "HF"])
    assert code == 1 and "used twice" in text, text


def test_the_quick_start_in_the_readme_works(tmp_path):
    """README quick start: the demo advert and the hand-written sample agent output, no AI."""
    readme = (REPO / "README.md").read_text()
    sample = REPO / "examples" / "sample-output" / "demo-kestrel"
    for step in ("prepare --file examples/vacancies/kestrel.md --id demo-kestrel",
                 "cp examples/sample-output/demo-kestrel/*.json work/demo-kestrel/",
                 "check-analysis demo-kestrel", "gate demo-kestrel", "check-match demo-kestrel",
                 "match ok: apply 97/100, certain"):
        assert step in readme, step
    base = ["--work", str(tmp_path / "work"), "--profile", str(ALEX)]
    assert run(base + ["prepare", "--file", str(REPO / "examples" / "vacancies" / "kestrel.md"),
                       "--id", WID])[0] == 0
    for name in ("analysis.json", "match.json"):
        shutil.copy(sample / name, tmp_path / "work" / WID / name)
    for step in ("check-analysis", "gate"):
        code, text = run(base + [step, WID])
        assert code == 0, text
    code, text = run(base + ["check-match", WID])
    assert code == 0 and "match ok: apply 97/100, certain" in text, text
