"""Checks for pipeline.py: no LLM and no keys; agent output is written here by hand.
Usage: python3 scripts/test_pipeline.py"""

import copy
import io
import json
import shutil
import sys
import tempfile
from contextlib import redirect_stderr, redirect_stdout
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
sys.path.insert(0, str(HERE))
import pipeline as PL  # noqa: E402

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
    try:
        f(*args)
    except PL.Failed as e:
        assert any(part in err for err in e.args[0]), (part, e.args[0])
        return
    raise AssertionError(f"no failure, expected {part!r}")


def run(argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = PL.main(argv)
    return code, out.getvalue() + err.getvalue()


def write(folder, name, value):
    (folder / name).write_text(json.dumps(value, ensure_ascii=False))


def main():
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        work, data, repo = tmp / "work", tmp / "data", tmp / "repo"

        # ---- prepare from a file in vacancy.md format: header kept, text kept
        folder = PL.prepare_from_file(work, REPO / "examples" / "vacancies" / "kestrel.md", WID)
        md = (folder / "vacancy.md").read_text()
        assert md.startswith("# Junior Data Engineer\nCompany: Kestrel Energy Data\n"), md[:80]
        assert "\n## Advert\n\nKestrel Energy Data helps" in md and md.count("## Advert") == 1
        meta = json.loads((folder / "meta.json").read_text())
        assert meta["link"] == "https://example.com/jobs/kestrel-junior-data-engineer"
        assert meta["title"] == "Junior Data Engineer" and meta["from"] == "file"
        fails(PL.prepare_from_file, work, REPO / "examples" / "vacancies" / "kestrel.md", WID,
              part="already exists")
        fails(PL.prepare_from_file, work, REPO / "examples" / "vacancies" / "kestrel.md", "Bad_ID",
              part="lower-case")
        plain = tmp / "My Advert.txt"
        plain.write_text("We need SQL.\n")
        f2 = PL.prepare_from_file(work, plain)
        assert f2.name == "my-advert" and "We need SQL." in (f2 / "vacancy.md").read_text()

        # ---- prepare from a collector run: description by key, snippet when there is none
        data.mkdir()
        rows = [{"n": 1, "key": "reed:1", "title": "Data Engineer", "company": "Fabrikam", "location": "Leeds",
                 "link": "https://example.com/1", "source": "reed", "snippet": "short"},
                {"n": 2, "key": "reed:2", "title": "BI Developer", "company": "Contoso", "location": "Bath",
                 "link": "https://example.com/2", "source": "reed", "snippet": "only a snippet"}]
        (data / "candidates_2026-12-01.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
        (data / "descriptions_2026-12-01.jsonl").write_text(
            json.dumps({"key": "reed:1", "description": "Full text with SQL."}) + "\n")
        f3 = PL.prepare_from_run(work, data, "2026-12-01", 1)
        assert f3.name == "2026-12-01-n1" and "Full text with SQL." in (f3 / "vacancy.md").read_text()
        assert json.loads((f3 / "meta.json").read_text())["full_description"] is True
        f4 = PL.prepare_from_run(work, data, "2026-12-01", 2)
        assert "only a snippet" in (f4 / "vacancy.md").read_text()
        fails(PL.prepare_from_run, work, data, "2026-12-01", 9, part="no candidate 9")
        fails(PL.prepare_from_run, work, data, "2026-11-30", 1, part="use the date of a collection")

        # ---- check-analysis
        fails(PL.check_analysis, work, WID, part="analysis.json not found")
        write(folder, "analysis.json", ANALYSIS)
        assert PL.check_analysis(work, WID)["work_id"] == WID

        def bad_analysis(change, part):
            a = copy.deepcopy(ANALYSIS)
            change(a)
            write(folder, "analysis.json", a)
            fails(PL.check_analysis, work, WID, part=part)

        bad_analysis(lambda a: a["requirements"][0].update(quote="Expert SQL and Snowflake"),
                     "E1: quote not found")
        bad_analysis(lambda a: a["level"]["quotes"].append("5 years"), "level: quote not found")
        bad_analysis(lambda a: a["requirements"][1].update(id="E3"), "duplicate IDs")
        bad_analysis(lambda a: a["requirements"][3].update(id="E5"), "E IDs must run")
        bad_analysis(lambda a: a["requirements"][4].update(kind="essential"), "does not fit the ID")
        bad_analysis(lambda a: a["keywords"].append({"term": "x", "req_ids": ["D7"]}), "D7 is not a requirement")
        bad_analysis(lambda a: a.update(work_id="other"), "expected 'demo-kestrel'")
        bad_analysis(lambda a: a.pop("summary"), "missing 'summary'")
        bad_analysis(lambda a: a.update(verdict="apply"), "unexpected key 'verdict'")
        bad_analysis(lambda a: a["red_flags"].append({"id": "RF2", "type": "vague", "quote": "dbt.", "note": ""}),
                     "RF IDs must run")
        bad_analysis(lambda a: a.update(requirements=[dict(a["requirements"][4], id="D1")]),
                     "at least one essential")
        bad_analysis(lambda a: a["logistics"]["quotes"].append("Fully remote."), "logistics: quote not found")
        bad_analysis(lambda a: a["logistics"]["salary"].update(min=40000), "min is above max")
        bad_analysis(lambda a: a["requirements"][0].pop("importance"), "missing 'importance'")
        bad_analysis(lambda a: a["requirements"][0].update(importance="key"), "is not one of")
        bad_analysis(lambda a: a.update(work_mode="hybrid"), "unexpected key 'work_mode'")
        bad_analysis(lambda a: a.update(schema_version=2), "must be 3")
        bad_analysis(lambda a: a.pop("role"), "missing 'role'")
        bad_analysis(lambda a: a["role"].update(quote="Senior Platform Engineer"), "role: quote not found")
        bad_analysis(lambda a: a.update(requirements=[a["requirements"][3]]), "at least one must be a skill")
        (folder / "analysis.json").write_text("{not json")
        fails(PL.check_analysis, work, WID, part="not valid JSON")
        # quotes survive curly quotes, dashes, case, line breaks and markdown emphasis
        a = copy.deepcopy(ANALYSIS)
        a["requirements"][0]["quote"] = "GOOD SQL:   joins,\naggregations"
        a["red_flags"] = [{"id": "RF1", "type": "salary", "quote": "£32,000 – £36,000", "note": ""}]
        write(folder, "analysis.json", a)
        PL.check_analysis(work, WID)
        write(folder, "analysis.json", ANALYSIS)

        # ---- gate: Kestrel passes for the demo profile
        fails(PL.check_match, work, WID, ALEX, part="run gate first")
        state = PL.run_gate(work, WID, ALEX)
        assert state == {"work_id": WID, "fired": [], "override": False}, state
        assert json.loads((folder / "gate.json").read_text())["fired"] == []
        assert not (folder / "result.json").exists()

        # ---- check-match: good output scores, writes result and report
        write(folder, "match.json", MATCH)
        result = PL.check_match(work, WID, ALEX)
        # weights: E1 3, E2 3, E3 2, D1 1, D2 0.5 (E4 is right to work: not scored); D2 partial: 9.25 of 9.5
        assert (result["verdict"], result["score"], result["certain"]) == ("apply", 97, True), result
        assert result["stage"] == "formula" and result["features"]["fit"] == 97.4
        assert json.loads((folder / "result.json").read_text())["verdict"] == "apply"
        rep = (folder / "report.md").read_text()
        assert "## Verdict: APPLY (97/100)" in rep and "The formula is certain." in rep, rep
        assert "HF-F4: Wrote the SQL views" in rep and "| D2 | Cloud (AWS) | minor | partial |" in rep
        assert "| E4 | Right to work in the UK | not scored | met |" in rep
        assert "Kestrel Energy Data · Bristol · hybrid, 2 office days a week · GBP 32,000–36,000 a year" in rep
        assert "alex.morgan@example.com" not in rep   # contacts never reach the report
        assert 'Role: data engineer ("Junior Data Engineer")' in rep, rep

        def bad_match(change, part):
            m = copy.deepcopy(MATCH)
            change(m)
            write(folder, "match.json", m)
            fails(PL.check_match, work, WID, ALEX, part=part)

        bad_match(lambda m: m["assessments"][0].update(evidence=["HF-F99"]), "HF-F99 does not exist")
        bad_match(lambda m: m["assessments"].pop(), "D2: assessed 0 times")
        bad_match(lambda m: m["assessments"].append(dict(m["assessments"][0])), "E1: assessed 2 times")
        bad_match(lambda m: m["assessments"].append({"req_id": "E9", "status": "missing", "evidence": [],
                                                     "note": ""}), "E9: not a requirement")
        bad_match(lambda m: m["assessments"][2].update(evidence=[]), "E3: met needs at least one")
        bad_match(lambda m: m["assessments"][2].update(evidence=["HF-X2"]), "E3: met needs at least one")
        bad_match(lambda m: m["assessments"][2].update(evidence=["HF-F7", "HF-X2"]),
                  "HF-X2 is a 'Do not say' item")
        bad_match(lambda m: m["strengths"][0].update(evidence=["HF-X1"]), "does not match")
        bad_match(lambda m: m["strengths"][0].update(evidence=["ZZ-F1"]), "ZZ-F1 does not exist")
        bad_match(lambda m: m["gaps"][0].update(req_ids=["D9"]), "D9 is not a requirement")
        conflict = {"field": "hard_no", "severity": "hard", "note": "x"}
        bad_match(lambda m: m["conflicts"].extend([conflict, conflict]), "hard_no appears more")
        # logistics are code's: the Scorer may not give them as conflicts
        for field in ("location", "work_mode", "salary", "right_to_work"):
            errs = PL.match_errors(dict(MATCH, conflicts=[{"field": field, "severity": "soft", "note": "x"}]),
                                   ANALYSIS, {}, ["data engineer"])
            assert errs[0] == f"conflicts: {field} is checked by code from analysis.json; leave it out", errs
        bad_match(lambda m: m["conflicts"].append(dict(conflict, field="level")), "is not one of")
        bad_match(lambda m: m.update(preferences=[]), "unexpected key 'preferences'")
        bad_match(lambda m: m.update(score=90), "unexpected key 'score'")
        # a role conflict only when the advert's role is not one of the target roles
        bad_match(lambda m: m["conflicts"].append({"field": "role", "severity": "soft", "note": "x"}),
                  "'data engineer' is one of your target roles")
        no_targets = PL.match_errors(dict(MATCH, conflicts=[{"field": "role", "severity": "soft", "note": "x"}]),
                                     ANALYSIS, {}, [])
        assert any("needs search.target_roles" in e for e in no_targets), no_targets
        # missing with a Do-not-say ID is fine: it explains why
        m = copy.deepcopy(MATCH)
        m["assessments"][4] = {"req_id": "D1", "status": "missing", "evidence": ["HF-X2"], "note": ""}
        write(folder, "match.json", m)
        assert PL.check_match(work, WID, ALEX)["score"] == 87   # 8.25 of 9.5
        write(folder, "match.json", MATCH)
        PL.check_match(work, WID, ALEX)

        # ---- gates, one by one
        gate_a = copy.deepcopy(ANALYSIS)
        advert = (folder / "vacancy.md").read_text()

        def gated(change=None, search_change=None, text=advert):
            a, s = copy.deepcopy(gate_a), copy.deepcopy(SEARCH)
            if change:
                change(a)
            if search_change:
                search_change(s)
            return [g["gate"] for g in PL.gates(a, s, text)]

        lg = lambda **kw: (lambda a: a["logistics"].update(kw))   # noqa: E731
        lv = lambda real: (lambda a: a["level"].update(real=real))   # noqa: E731
        assert gated() == []
        assert gated(search_change=lambda s: s.update(needs_sponsorship=True)) == ["right_to_work"]
        assert gated(lg(country="United States")) == ["right_to_work"]
        assert gated(lg(country="United Kingdom")) == []                      # same country as UK
        assert gated(lg(country="United States", sponsorship="unclear")) == []   # unclear passes
        assert gated(lg(country="United States", sponsorship="offered")) == []
        assert gated(text=advert + "\nThis is an unpaid placement.") == ["hard_no"]
        assert gated(text=advert + "\nCommission-only bonus scheme.") == []    # whole words only
        assert gated(text=advert + "\nPaid weekly, COMMISSION  ONLY.") == ["hard_no"]
        # level: the profile decides, not the code
        assert gated(lv("mid")) == []                                          # 1 step up, stretch 1
        assert gated(lv("senior")) == ["level"]                                # 2 steps up
        assert gated(lv("mid"), lambda s: s.update(level_stretch=0)) == ["level"]
        assert gated(lv("lead"), lambda s: s.update(levels=["senior", "lead"])) == []   # a senior candidate
        assert gated(lv("entry"), lambda s: s.update(levels=["senior"])) == []          # below: never a gate
        assert gated(lv("unclear")) == []
        # location: only when the office is needed and clearly elsewhere
        london = lg(locations=["London"], work_mode="onsite", office_days_per_week=5)
        assert gated(london) == ["location"]
        assert gated(london, lambda s: s.update(relocate=True)) == []
        assert gated(lg(locations=["London"], work_mode="remote", office_days_per_week=None)) == []
        assert gated(lg(locations=["London"], work_mode="hybrid", office_days_per_week=None)) == []
        assert gated(lg(locations=["London"], work_mode="hybrid", office_days_per_week=1)) == ["location"]
        assert gated(lg(locations=[], work_mode="onsite")) == []
        assert gated(lg(locations=["Bath, Somerset"], work_mode="onsite")) == []
        assert gated(lg(locations=["Remote"], work_mode="onsite"), lambda s: s.update(locations=["remote"])) \
            == ["location"]

        # ---- logistics checked by code: compatible, conflict (with severity) or unknown, never assumed
        def lgx(change=None, search_change=None, overridden=()):
            a, s = copy.deepcopy(ANALYSIS), copy.deepcopy(SEARCH)
            if change:
                change(a)
            if search_change:
                search_change(s)
            return {c["field"]: (c["status"], c.get("severity")) for c in PL.logistics(a, s, overridden)}

        ok = ("compatible", None)
        unknown = ("unknown", None)
        assert lgx() == {"right_to_work": ok, "location": ok, "work_mode": ok, "salary": ok}
        # right to work
        assert lgx(lg(sponsorship="offered", country="United States"))["right_to_work"] == ok
        assert lgx(lg(country="United Kingdom"))["right_to_work"] == ok
        assert lgx(lg(country="United States"))["right_to_work"] == ("conflict", "hard")
        assert lgx(lg(country="United States", sponsorship="unclear"))["right_to_work"] == unknown
        assert lgx(lg(country=None, sponsorship="unclear"))["right_to_work"] == unknown   # not "no conflict"
        need = lambda s: s.update(needs_sponsorship=True)   # noqa: E731
        assert lgx(search_change=need)["right_to_work"] == ("conflict", "hard")
        assert lgx(lg(sponsorship="unclear"), need)["right_to_work"] == unknown
        # location
        assert lgx(lg(work_mode="remote", office_days_per_week=None, locations=[]))["location"] == ok
        assert lgx(lg(work_mode="unclear", office_days_per_week=None))["location"] == unknown
        assert lgx(lg(work_mode="onsite", locations=[]))["location"] == unknown
        assert lgx(lg(work_mode="onsite", locations=["Bath, Somerset"]))["location"] == ok
        assert lgx(lg(work_mode="onsite", locations=["London"]))["location"] == ("conflict", "hard")
        assert lgx(lg(work_mode="onsite", locations=["London"]),
                   lambda s: s.update(relocate=True))["location"] == ("conflict", "soft")
        assert lgx(lg(locations=["London"], office_days_per_week=None))["location"] == ("conflict", "soft")
        # a country among the places covers every office in it
        uk = lambda s: s.update(locations=["United Kingdom"])   # noqa: E731
        assert lgx(lg(work_mode="onsite", locations=["London"]), uk)["location"] == ok
        assert lgx(lg(work_mode="onsite", locations=["Dublin"], country="Ireland"), uk)["location"] == ("conflict", "hard")
        assert gated(lg(locations=["London"], work_mode="onsite"), uk) == []
        # work mode and office days
        assert lgx(lg(work_mode="unclear", office_days_per_week=None))["work_mode"] == unknown
        assert lgx(lg(work_mode="onsite"))["work_mode"] == ("conflict", "soft")
        assert lgx(lg(office_days_per_week=3))["work_mode"] == ("conflict", "soft")
        assert lgx(lg(office_days_per_week=None))["work_mode"] == unknown
        assert lgx(lg(office_days_per_week=None), lambda s: s.update(max_office_days=5))["work_mode"] == ok
        assert lgx(lg(work_mode="remote", office_days_per_week=None))["work_mode"] == ok
        assert lgx(lg(work_mode="remote"), lambda s: s.update(work_modes=["onsite"]))["work_mode"] == \
            ("conflict", "soft")
        # salary: yearly, in the profile's currency; a day rate or another currency is not converted
        sal = lambda **kw: lg(salary={"min": None, "max": None, "currency": "GBP", "period": "year", **kw})  # noqa: E731
        assert lgx(sal())["salary"] == unknown
        assert lgx(sal(min=25000, max=28000))["salary"] == ("conflict", "soft")
        assert lgx(sal(min=28000, max=32000))["salary"] == ok                 # the top reaches the minimum
        assert lgx(sal(min=29000))["salary"] == ("conflict", "soft")
        assert lgx(sal(max=2500, period="month"))["salary"] == ok             # 30,000 a year
        assert lgx(sal(max=2400, period="month"))["salary"] == ("conflict", "soft")
        assert lgx(sal(min=300, max=350, period="day"))["salary"] == unknown
        assert lgx(sal(min=20, period="hour"))["salary"] == unknown
        assert lgx(sal(min=25000, max=28000, currency="EUR"))["salary"] == unknown
        assert lgx(sal(min=25000, max=28000, currency="£"))["salary"] == ("conflict", "soft")
        assert lgx(sal(min=25000, max=28000, currency=None))["salary"] == ("conflict", "soft")
        assert lgx(sal(min=25000), lambda s: s.update(min_salary=0))["salary"] == ok
        # a gate the person overrode: its conflict is soft, and the note says why
        onsite_london = lg(work_mode="onsite", locations=["London"])
        assert lgx(onsite_london, overridden={"location"})["location"] == ("conflict", "soft")
        a = copy.deepcopy(ANALYSIS)
        onsite_london(a)
        assert "gate overridden" in next(c for c in PL.logistics(a, SEARCH, {"location"}) if c["field"] == "location")["note"]
        # in the score: code conflicts cost points like any soft conflict; unknowns are shown, not counted
        manifest = {"search": SEARCH, "scoring": SCORING}
        base = PL.aggregate(ANALYSIS, MATCH, manifest)
        assert base["features"]["logistics_unknown"] == 0 and not any("not checked" in r for r in base["reasons"])
        a = copy.deepcopy(ANALYSIS)
        sal(min=25000, max=28000)(a)
        r = PL.aggregate(a, MATCH, manifest)
        assert r["score"] == base["score"] - 10, (r["score"], base["score"])
        assert {"field": "salary", "severity": "soft", "by": "code",
                "note": "up to GBP 28,000 a year, below your minimum GBP 30,000"} in r["conflicts"], r["conflicts"]
        a = copy.deepcopy(ANALYSIS)
        sal()(a)
        lg(office_days_per_week=None)(a)
        r = PL.aggregate(a, MATCH, manifest)
        assert r["score"] == base["score"] and r["features"]["logistics_unknown"] == 2, r
        assert "not checked, the advert does not say enough: work_mode (hybrid, office days not stated; you " \
               "accept up to 2); salary (no salary in the advert)" in r["reasons"], r["reasons"]

        # ---- gate flow: stopped, shown at CP1, overridden by the person
        a = copy.deepcopy(ANALYSIS)
        a["logistics"].update(locations=["London"], work_mode="onsite", office_days_per_week=5,
                              quotes=["Salary £32,000 - £36,000."])
        write(folder, "analysis.json", a)
        state = PL.run_gate(work, WID, ALEX)
        assert [g["gate"] for g in state["fired"]] == ["location"] and not state["override"]
        res = json.loads((folder / "result.json").read_text())
        assert (res["stage"], res["verdict"], res["score"], res["certain"]) == ("gate", "skip", None, True)
        assert res["features"]["level_gap"] == 0 and res["features"]["fit"] is None
        # the logistics are shown even when the gate stops the vacancy
        assert {c["field"]: c["status"] for c in res["logistics"]} == {
            "right_to_work": "compatible", "location": "conflict", "work_mode": "conflict", "salary": "compatible"}
        assert res["features"]["logistics_unknown"] == 0
        rep = (folder / "report.md").read_text()
        assert "## Verdict: SKIP (stopped at the gate)" in rep and "gate demo-kestrel --override" in rep, rep
        assert "| E1 | SQL | core |" in rep
        fails(PL.check_match, work, WID, ALEX, part="stopped at the gate (location)")
        state = PL.run_gate(work, WID, ALEX, override=True)
        assert state["override"] and not (folder / "result.json").exists()
        res = PL.check_match(work, WID, ALEX)
        assert res["gate_overridden"] and res["verdict"] == "apply"
        assert "Gate overridden by the person: location:" in (folder / "report.md").read_text()
        rep = (folder / "report.md").read_text()
        assert "## Logistics (checked by code)" in rep and "| location | conflict (soft) | office in London" in rep, rep
        assert {"field": "location", "severity": "soft", "by": "code"}.items() <= next(
            c for c in res["conflicts"] if c["field"] == "location").items(), res["conflicts"]
        write(folder, "analysis.json", ANALYSIS)
        PL.run_gate(work, WID, ALEX)
        PL.check_match(work, WID, ALEX)

        # ---- aggregation: weights, caps, conflicts, certainty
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

        ten = ["E standard"] * 10

        def tens(met, partial=0, unknown=0):
            return ["met"] * met + ["partial"] * partial + ["unknown"] * unknown + \
                ["missing"] * (10 - met - partial - unknown)

        def vsc(r):
            return r["verdict"], r["score"], r["certain"]

        assert vsc(agg(ten, tens(10))) == ("apply", 100, True)
        assert vsc(agg(ten, tens(8))) == ("apply", 80, True)
        assert vsc(agg(ten, tens(7))) == ("apply", 70, False)       # on the threshold
        assert vsc(agg(ten, tens(6))) == ("stretch", 60, True)
        assert vsc(agg(ten, tens(5))) == ("stretch", 50, False)     # 5 from stretch_min
        assert vsc(agg(ten, tens(3))) == ("skip", 30, True)
        assert vsc(agg(ten, tens(7, partial=1))) == ("apply", 75, False)
        r = agg(ten, tens(7))
        assert r["uncertain_reasons"] == ["score 70 is within 7 of apply_min 70"], r
        # importance and desirable factor: core 3, desirable core 1.5
        assert agg(["E core", "D core"], ["met", "missing"])["score"] == 67
        assert agg(["E core", "E minor"], ["met", "missing"])["score"] == 75
        # a core essential missing caps apply at stretch, and that is uncertain
        r = agg(["E core"] + ["E core"] * 4, ["missing"] + ["met"] * 4)
        assert (r["verdict"], r["score"], r["core_missing"]) == ("stretch", 80, ["E1"]), r
        assert not r["certain"] and "core essential E1 is missing" in r["uncertain_reasons"][0]
        r = agg(["E standard"] + ["E core"] * 4, ["missing"] + ["met"] * 4)
        assert (r["verdict"], r["score"], r["certain"]) == ("apply", 86, True)   # standard: no cap
        r = agg(["D core"] + ["E core"] * 4, ["missing"] + ["met"] * 4)
        assert r["core_missing"] == [] and r["verdict"] == "apply"                 # desirable: no cap
        # unknown carrying over 20% of the weight is uncertain
        r = agg(["E core"] * 5 + ["E standard"] * 2, ["met"] * 5 + ["unknown"] * 2)
        assert (r["verdict"], r["score"]) == ("apply", 79) and r["features"]["unknown_share"] == 0.211
        assert r["uncertain_reasons"] == ["requirements with status unknown carry 21% of the weight"], r
        # logistics requirements are never scored
        assert agg(ten + ["E core location", "E core salary"], tens(10) + ["missing", "missing"])["score"] == 100
        # conflicts: soft costs points, hard skips; right_to_work and hard_no are always hard
        r = agg(ten, tens(10), [("work_mode", "soft"), ("salary", "soft")])
        assert (r["score"], r["verdict"], r["features"]["soft_conflicts"]) == (80, "apply", 2), r
        assert r["reasons"][0].startswith("score 80 of 100: fit 100 minus 10 × 2 soft conflicts")
        r = agg(ten, tens(10), [("location", "hard")])
        assert vsc(r) == ("skip", 100, True) and r["hard_conflicts"] == ["location: x"]
        for field in ("right_to_work", "hard_no"):
            r = agg(ten, tens(10), [(field, "soft")])
            assert r["verdict"] == "skip" and r["conflicts"][0]["severity"] == "hard", r
            assert not r["auto_skip_allowed"]
        r = agg(ten, tens(7), [("location", "hard")])
        assert r["certain"], "a hard conflict is never sent to the judge"
        auto = dict(SCORING, auto_skip_hard_conflicts=True)
        assert agg(ten, tens(10), [("location", "hard")], scoring=auto)["auto_skip_allowed"]
        assert not agg(ten, tens(0), scoring=auto)["auto_skip_allowed"]   # a low score is not a hard conflict
        assert vsc(agg(ten, tens(0))) == ("skip", 0, True)
        # level conflicts come from the profile's levels, computed by code
        r = agg(ten, tens(10), level="mid")
        assert r["score"] == 90 and r["features"]["level_gap"] == 1
        assert r["conflicts"] == [{"field": "level", "severity": "soft", "by": "code",
                                   "note": "real level mid is 1 step above your highest level junior"}], r
        senior = dict(SEARCH, levels=["senior", "lead"])
        assert agg(ten, tens(10), level="lead", search=senior)["score"] == 100
        r = agg(ten, tens(10), level="junior", search=senior)
        assert r["score"] == 90 and "below your levels" in r["conflicts"][0]["note"]
        assert agg(ten, tens(10), level="unclear")["features"]["level_gap"] is None
        # weights come from the profile
        heavy = dict(SCORING, weights=dict(WEIGHTS, core=8, soft_conflict_penalty=0))
        assert agg(["E core", "E minor"], ["met", "missing"], scoring=heavy)["score"] == 89
        assert agg(ten, tens(10), [("salary", "soft")], scoring=heavy)["score"] == 100
        # features
        r = agg(["E core", "E standard", "D minor", "D standard"], ["met", "partial", "unknown", "met"],
                [("salary", "soft")], level="mid")
        assert r["features"] == {"fit": 76.9, "score": 57, "core_missing": 0, "essential_met_share": 0.8,
                                 "desirable_met_share": 0.667, "unknown_share": 0.077, "soft_conflicts": 2,
                                 "hard_conflicts": 0, "level_gap": 1, "role_conflict": 0,
                                 "steps_to_change": 1, "logistics_unknown": 0}, r["features"]
        # stability: how many status steps (one per requirement) change the verdict
        steps1 = dict(SCORING, weights=dict(WEIGHTS, uncertainty_steps=1))
        r = agg(ten, tens(8), scoring=steps1)       # 80: two steps down are 70, still apply
        assert r["certain"] and r["features"]["steps_to_change"] is None, r
        r = agg(ten, tens(7, partial=1), scoring=steps1)   # 75: one partial -> missing is 70, one more 65
        assert r["features"]["steps_to_change"] == 2 and r["uncertain_reasons"] == \
            ["score 75 is within 7 of apply_min 70"], r
        assert "stability: the verdict becomes stretch with 2 status steps" in r["reasons"][-1], r
        r = agg(["E core", "E minor"], ["met", "met"], scoring=steps1)
        assert r["verdict"] == "apply" and not r["certain"], r       # few requirements: one step is a lot
        assert r["uncertain_reasons"] == ["the verdict becomes stretch if E1 met -> partial (1 step; another "
                                          "Scorer run can differ this much)"], r
        r = agg(ten, tens(10), scoring=steps1)
        assert r["features"]["steps_to_change"] is None and r["certain"], r
        assert r["reasons"][-1] == "stability: the verdict holds for any 2 status steps", r
        r = agg(ten, tens(7), [("location", "hard")], scoring=steps1)
        assert r["certain"] and r["features"]["steps_to_change"] is None, "a hard conflict skips regardless"
        # a missing core essential that becomes partial lifts the cap
        r = agg(["E core"] + ["E core"] * 4, ["missing"] + ["met"] * 4, scoring=steps1)
        assert r["verdict"] == "stretch" and "E1 missing -> partial" in " ".join(r["uncertain_reasons"]), r
        assert agg(ten, tens(7), scoring=steps1)["features"]["steps_to_change"] == 1
        # compare: two Scorer runs on the same analysis
        ca = {"requirements": [{"id": f"E{i}", "kind": "essential", "importance": "standard", "category": "skill"}
                               for i in range(1, 11)] + [{"id": "E11", "kind": "essential", "importance": "core",
                                                          "category": "location"}],
              "level": {"real": "junior"}, "role": {"text": "web developer", "quote": "x"},
              "logistics": LOGISTICS}
        def scorer_run(statuses, conflicts=()):
            return {"assessments": [{"req_id": f"E{i}", "status": s, "evidence": ["HF-F1"] if s in ("met", "partial") else [],
                                     "note": "x"} for i, s in enumerate(statuses, 1)],
                    "conflicts": [{"field": f, "severity": s, "note": "x"} for f, s in conflicts]}
        lines = PL.compare_matches(ca, scorer_run(tens(7) + ["met"]), scorer_run(tens(6, partial=1) + ["unknown"], [("salary", "soft")]),
                                   {"search": SEARCH, "scoring": SCORING})
        assert lines == ["run 1: apply 70; run 2: stretch 55",
                         "E7 (standard): met -> partial, -5 points; evidence ['HF-F1'] -> ['HF-F1']",
                         "E11 (core logistics): met -> unknown, +0 points; evidence ['HF-F1'] -> []",
                         "same status: 9 of 11",
                         "conflicts: [] -> [('salary', 'soft')]"], lines
        # role: a neighbouring role is soft (points off, never a plain apply); another line of work is hard
        r = agg(ten, tens(10), [("role", "soft")])
        assert (r["verdict"], r["score"], r["certain"]) == ("stretch", 90, False), r
        assert "the role 'web developer' is not one of your target roles" in r["uncertain_reasons"][0], r
        assert any("neighbour of your target roles" in x for x in r["reasons"]) and r["features"]["role_conflict"] == 1
        r = agg(ten, tens(5), [("role", "soft")])
        assert r["verdict"] == "skip" and r["score"] == 40, r          # below stretch: no cap needed
        r = agg(ten, tens(10), [("role", "hard")])
        assert vsc(r) == ("skip", 100, True) and r["features"]["role_conflict"] == 2, r

        # ---- judge: only when the formula is uncertain
        fails(PL.check_judge, work, WID, ALEX, part="the formula is certain")
        m = copy.deepcopy(MATCH)
        m["assessments"][0] = {"req_id": "E1", "status": "missing", "evidence": [], "note": ""}
        write(folder, "match.json", m)
        res = PL.check_match(work, WID, ALEX)   # 6.25 of 9.5
        assert (res["verdict"], res["score"], res["certain"]) == ("stretch", 66, False), res
        assert "Next: the verdict-judge." in (folder / "report.md").read_text()
        fails(PL.check_judge, work, WID, ALEX, part="judge.json not found")
        write(folder, "judge.json", JUDGE)
        res = PL.check_judge(work, WID, ALEX)
        assert (res["stage"], res["verdict"], res["formula_verdict"]) == ("judge", "stretch", "stretch")
        rep = (folder / "report.md").read_text()
        assert "## Recommended: STRETCH (judge, medium confidence)" in rep, rep
        assert "Formula: STRETCH 66/100, uncertain: score 66 is within 7 of apply_min 70" in rep
        assert "- SQL is core and not shown; Python and Git are. (E1, HF-F1)" in rep

        def bad_judge(change, part):
            j = copy.deepcopy(JUDGE)
            change(j)
            write(folder, "judge.json", j)
            fails(PL.check_judge, work, WID, ALEX, part=part)

        bad_judge(lambda j: j["reasons"][0].update(refs=["E9"]), "E9 is not a requirement")
        bad_judge(lambda j: j["reasons"][0].update(refs=["HF-F99"]), "HF-F99 is not")
        bad_judge(lambda j: j.update(verdict="apply"), "agrees_with_formula must be false")
        bad_judge(lambda j: j.update(reasons=[]), "needs at least 1 items")
        bad_judge(lambda j: j.update(reasons=j["reasons"] * 4), "more than 3 items")
        bad_judge(lambda j: j.update(score=70), "unexpected key 'score'")
        assert PL.judge_errors(dict(JUDGE, verdict="apply", agrees_with_formula=False), ANALYSIS,
                               {"hard_conflicts": ["location: x"], "formula_verdict": "skip"}, {"HF-F1": {}}) == \
            ["verdict apply with a hard conflict is not allowed"]
        write(folder, "judge.json", dict(JUDGE, verdict="apply", agrees_with_formula=False))
        res = PL.check_judge(work, WID, ALEX)
        assert (res["verdict"], res["formula_verdict"], res["judge"]["agrees_with_formula"]) == \
            ("apply", "stretch", False)

        # ---- decide: the features go into the log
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
        log = [json.loads(l) for l in (work / "decisions.jsonl").read_text().splitlines()]
        assert [e["decision"] for e in log] == ["apply", "skip", "skip"]
        assert log[1] == {"work_id": WID, "decision": "skip", "by": "person", "verdict": "apply", "stage": "judge",
                          "formula_verdict": "stretch", "judge_verdict": "apply", "certain": False, "score": 66,
                          "features": res["features"], "title": "Junior Data Engineer",
                          "company": "Kestrel Energy Data",
                          "link": "https://example.com/jobs/kestrel-junior-data-engineer", "note": "",
                          "date": "2026-12-03"}, log[1]
        # auto-skip only with a hard conflict and the profile's permission
        res = json.loads((folder / "result.json").read_text())
        write(folder, "result.json", dict(res, auto_skip_allowed=True))
        assert PL.decide(work, repo, WID, "skip", "", True)[0].startswith("skip recorded")
        assert json.loads((work / "decisions.jsonl").read_text().splitlines()[-1])["by"] == "auto"
        fails(PL.decide, work, repo, WID, "apply", "", True, part="needs the person")
        write(folder, "match.json", MATCH)
        PL.check_match(work, WID, ALEX)
        assert not (folder / "judge.json").exists()   # a new match makes the old judgement stale

        # ---- eval against a golden file
        gold = repo / "examples" / "golden"
        gold.mkdir(parents=True)
        (gold / "k.json").write_text(json.dumps({
            "work_id": WID, "advert": "x", "essential_any": [["sql"], ["kafka"]], "level_real": ["junior"],
            "verdict": ["apply", "stretch"], "stage": "formula", "certain": False,
            "importance": {"sql": ["core"], "git": ["core"], "spark": ["core"]}, "not_met": ["dbt"],
            "missing": ["cloud", "sql", "kafka"], "role_conflict": ["hard"]}))
        (gold / "n.json").write_text(json.dumps({
            "work_id": "not-run", "advert": "x", "essential_any": [], "level_real": [], "verdict": "skip"}))
        lines = PL.eval_golden(work, gold)
        assert "ok   demo-kestrel: an essential mentions one of ['sql']" in lines, lines
        assert "FAIL demo-kestrel: an essential mentions one of ['kafka']" in lines
        assert "ok   demo-kestrel: verdict apply, expected ['apply', 'stretch']" in lines
        assert "ok   demo-kestrel: stage formula, expected formula" in lines
        assert "FAIL demo-kestrel: role conflict none, expected ['hard']" in lines, lines
        assert "FAIL demo-kestrel: formula certain True, expected False" in lines
        assert "ok   demo-kestrel: importance of 'sql' in ['core']: E1 core" in lines
        assert "FAIL demo-kestrel: importance of 'git' in ['core']: E3 standard" in lines
        assert "FAIL demo-kestrel: importance of 'spark' in ['core']: no requirement" in lines
        assert "FAIL demo-kestrel: no requirement about 'dbt' is met" in lines
        assert "FAIL demo-kestrel: a requirement about 'cloud' is missing: ['D2 partial']" in lines, lines
        assert "FAIL demo-kestrel: a requirement about 'kafka' is missing: no requirement" in lines
        assert any(l.startswith("NOT RUN not-run") for l in lines)

        # ---- profile: audit and status
        prof = tmp / "alex"
        shutil.copytree(ALEX, prof)
        fails(PL.check_audit, prof, "HF", part="audit.json not found")
        fails(PL.check_audit, prof, "ZZ", part="no experience entry 'ZZ'")
        audit = {"schema_version": 1, "entry": "HF", "summary": "Two findings.", "findings": [
            {"id": "A1", "target": "HF-B3", "kind": "bullet_exceeds_facts", "note": "Says more than HF-F5.",
             "suggestion": {"action": "edit", "text": "Shorter."}},
            {"id": "A2", "target": "HF-F2", "kind": "vague", "note": "About 2 hours: measured?",
             "suggestion": {"action": "ask", "text": "How was it measured?"}, "decision": "rejected"}]}
        hf = prof / "experience" / "harbourline"

        def bad_audit(change, part):
            x = copy.deepcopy(audit)
            change(x)
            write(hf, "audit.json", x)
            fails(PL.check_audit, prof, "HF", part=part)

        write(hf, "audit.json", audit)
        assert len(PL.check_audit(prof, "HF")["findings"]) == 2
        bad_audit(lambda x: x["findings"][0].update(target="HF-F99"), "HF-F99 is not an ID")
        bad_audit(lambda x: x["findings"][0].update(target="BS-F1"), "belongs to entry BS, not HF")
        bad_audit(lambda x: x["findings"][1].update(id="A3"), "A IDs must run")
        bad_audit(lambda x: x["findings"][0].update(kind="typo"), "is not one of")
        bad_audit(lambda x: x["findings"][0].update(decision="maybe"), "is not one of")
        bad_audit(lambda x: x.update(entry="BS"), "expected 'HF'")
        write(hf, "audit.json", audit)
        lines, ok = PL.profile_status(prof)
        assert ok and "  HF   Operations Data Analyst: 7 facts, 3 bullets, 3 do-not-say; interview: 0 open questions, 0 to ask later; " \
            "audit: 2 findings, 1 undecided" in lines, lines
        (hf / "knowledge.md").write_text((hf / "knowledge.md").read_text().replace("[HF-F7]", "[HF-F2]"))
        lines, ok = PL.profile_status(prof)
        assert not ok and any("HF-F2 is used twice" in l for l in lines), lines

        # ---- command line
        base = ["--work", str(work), "--data", str(data), "--repo", str(repo), "--profile", str(ALEX)]
        code, text = run(base + ["check-profile"])
        assert code == 0 and "5 entries" in text, text
        code, text = run(base + ["profile-status"])
        assert code == 0 and "errors: 0, warnings: 0" in text, text
        code, text = run(base[:-1] + [str(prof), "check-audit", "HF"])
        assert code == 1 and "used twice" in text, text
        code, text = run(base + ["check-analysis", WID])
        assert code == 0 and "2 core" in text and f"next: gate {WID}" in text, text
        code, text = run(base + ["gate", WID])
        assert code == 0 and "gate passed" in text, text
        code, text = run(base + ["check-match", WID])
        assert code == 0 and "match ok: apply 97/100, certain" in text, text
        code, text = run(base + ["compare", WID, str(work / WID / "match.json")])
        assert code == 0 and "run 1: apply 97; run 2: apply 97" in text and "same status: " in text, text
        code, text = run(base + ["compare", WID, str(work / "nothing.json")])
        assert code == 1, text
        code, text = run(base + ["check-judge", WID])
        assert code == 1 and "the formula is certain" in text, text
        code, text = run(base + ["check-analysis", "nothing"])
        assert code == 1 and "check-analysis failed" in text and "not found" in text, text
        code, text = run(base + ["prepare", "--file", str(plain), "--run-date", "2026-12-01"])
        assert code == 1 and "either" in text, text
        code, text = run(base + ["eval"])
        assert code == 1 and "NOT RUN" in text
    print("pipeline checks passed")


if __name__ == "__main__":
    main()
