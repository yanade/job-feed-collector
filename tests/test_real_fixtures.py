"""The collector on real API responses, anonymised (tests/fixtures/api/, made by tools/make_api_fixtures.py).

The hand-made fakes in test_collect_api.py test the rules; these test that the parsers still read what
the APIs really send: field names, nesting, nulls, date formats, escaped HTML.
"""

import json
import re
import sys
import urllib.parse
from datetime import date

import pytest

import collect_api as A
import output_check as O
from conftest import REPO
from sources import adzuna, ats, dataengineeringjobs as DEJOBS, reed
from sources.common import get_json

FIXTURES = REPO / "tests" / "fixtures" / "api"
sys.path.insert(0, str(REPO / "tools"))
import make_api_fixtures as MF  # noqa: E402

DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def fixture(name):
    return json.loads((FIXTURES / f"{name}.json").read_text())


def replay(*names):
    """A fetch that answers each fixture's URL with its recorded body; anything else is a 404."""
    by_place = {}
    for name in names:
        f = fixture(name)
        u = urllib.parse.urlsplit(f["url"])
        body = f["body"] if isinstance(f["body"], str) else json.dumps(f["body"])
        by_place[(u.netloc, u.path)] = (f["status"], body)
    calls = []

    def fetch(url, headers=None):
        calls.append(url)
        u = urllib.parse.urlsplit(url)
        status, body = by_place.get((u.netloc, u.path), (404, ""))
        return status, url, body
    fetch.calls = calls
    return fetch


def board(name):
    """The employer row a board fixture was recorded for: its slug is in the fixture's URL."""
    f = fixture(name)
    slug = MF.board_slug(f["url"])
    return {"name": slug.title(), "ats": name.split("_")[0], "slug": slug}


def check_records(records, source):
    assert records, "the parser read nothing"
    for v in records:
        assert v["key"].startswith(source + ":") and v["title"] and v["company"]
        assert v["link"].startswith("https://"), v["link"]
        assert DATE.match(v["posted"]) or v["posted"] == "unknown", v["posted"]
        assert "<" not in v["snippet"] and "&lt;" not in v["snippet"], v["snippet"][:80]


ALL = sorted(p.stem for p in FIXTURES.glob("*.json"))


# ---------------------------------------------------------------- the fixtures themselves

@pytest.mark.parametrize("name", ALL)
def test_fixture_format(name):
    f = fixture(name)
    assert set(f) == {"source", "recorded", "url", "status", "body"}, set(f)
    assert DATE.match(f["recorded"]) and f["status"] == 200 and f["url"].startswith("https://")


@pytest.mark.parametrize("name", ALL)
def test_fixtures_hold_no_keys_contacts_or_real_ids(name):
    text = (FIXTURES / f"{name}.json").read_text()
    assert "app_id" not in text and "app_key" not in text and "utm_" not in text
    assert "Authorization" not in text
    emails = set(re.findall(r"[\w.+-]+@[\w-]+\.[\w.-]+", text))
    assert emails <= {"person@example.com"}, emails
    body = fixture(name)["body"]
    for key in ("id", "jobId", "internal_job_id"):
        for value in re.findall(rf'"{key}": "?([^",}}]+)', json.dumps(body)):
            assert re.fullmatch(r"\d0*\d+|00000000-0000-4000-8000-\d{12}|https://\S+/job-\d+|example-job-\d+", value), \
                (key, value)


# ---------------------------------------------------------------- each parser on its real reply

@pytest.mark.skipif(not (FIXTURES / "greenhouse_board.json").exists(), reason="no fixture recorded")
def test_greenhouse_board():
    emp = board("greenhouse_board")
    out = ats.ats_board(replay("greenhouse_board"), emp)
    check_records(out, f"greenhouse:{emp['slug']}")
    assert len(out) == len(fixture("greenhouse_board")["body"]["jobs"])
    # the content is HTML escaped twice: the description is plain text
    assert all(v["description"] and "&lt;" not in v["description"] and "<" not in v["description"] for v in out)
    assert all(v["location"] != "unknown" and v["link_type"] == "ATS" for v in out)
    assert all(DATE.match(v["posted"]) for v in out), "first_published is always set"


@pytest.mark.skipif(not (FIXTURES / "ashby_board.json").exists(), reason="no fixture recorded")
def test_ashby_board():
    emp = board("ashby_board")
    jobs = fixture("ashby_board")["body"]["jobs"]
    out = ats.ats_board(replay("ashby_board"), emp)
    check_records(out, f"ashby:{emp['slug']}")
    assert len(out) == sum(1 for j in jobs if j.get("isListed") is not False)
    shown = [j for j in jobs if (j.get("compensation") or {}).get("compensationTierSummary")
             and j.get("shouldDisplayCompensationOnJobPostings", True)]
    assert shown, "the fixture keeps one job with a salary"
    by_id = {v["key"].rsplit(":", 1)[1]: v for v in out}
    for j in shown:
        assert by_id[j["id"]]["salary"] == j["compensation"]["compensationTierSummary"]
    for j in jobs:
        if j["id"] in by_id and j.get("workplaceType"):
            assert f"({j['workplaceType'].lower()})" in by_id[j["id"]]["location"]
    assert all(v["contract"] for v in out), "employmentType is always given"


@pytest.mark.skipif(not (FIXTURES / "dataengineeringjobs_feed.json").exists(), reason="no fixture recorded")
def test_dataengineeringjobs_feed():
    items = fixture("dataengineeringjobs_feed")["body"]["items"]
    out, oldest, n = DEJOBS.dataengineeringjobs(replay("dataengineeringjobs_feed"), {"id": "A10"})
    check_records(out, "dataengineeringjobs")
    assert n == len(items) == len(out)
    assert oldest == min(it["date_published"] for it in items)
    with_salary = [v for v, it in zip(out, items) if (it.get("_jobposting") or {}).get("baseSalary")]
    assert with_salary and all(re.match(r"^£[\d,]+( - £[\d,]+)? per (year|month|week|day|hour)$", v["salary"])
                               for v in with_salary), [v["salary"] for v in with_salary]
    assert all(DATE.match(v["expires"]) for v in out), "validThrough is always given"
    assert all(v["contract"] for v in out) and all(v["description"] for v in out)


def test_reed_search():
    rows = fixture("reed_search")["body"]["results"]
    q = {"id": "A1", "query": "data engineer", "where": "UK", "places": []}
    out = reed.reed(replay("reed_search"), q, "KEY", 14)
    check_records(out, "reed")
    assert len(out) == len(rows), "one page under 100 rows: no second request"
    for v, j in zip(out, rows):
        assert v["posted"] == "-".join(reversed(j["date"].split("/"))), (v["posted"], j["date"])   # 27/11/2026
        assert v["expires"] == "-".join(reversed(j["expirationDate"].split("/")))
        lo, hi = j.get("minimumSalary"), j.get("maximumSalary")   # floats: 35000.0
        assert v["salary"] == ("-".join(str(int(x)) for x in (lo, hi) if x)), (v["salary"], lo, hi)
        assert v["link"] == j["jobUrl"] and v["location"]
    assert any(v["salary"] for v in out) and any(not v["salary"] for v in out), "both shapes kept"


def test_reed_details():
    body = fixture("reed_details")["body"]
    key = "reed:" + fixture("reed_details")["url"].rsplit("/", 1)[1]
    d = reed.reed_details(replay("reed_details"), key, "KEY")
    assert d["description"] and "<" not in d["description"], d["description"][:80]
    assert d["location"] == body["locationName"] and d["salary"] == body["salary"]
    assert d["expires"] == "-".join(reversed(body["expirationDate"].split("/")))
    assert d["contract"] == "Permanent, full time", d["contract"]
    # the employer's own link only when it is not Reed's: this one is Reed's, as in all 70 recorded
    assert ("employer_link" in d) == ("reed.co.uk" not in (body.get("externalUrl") or "reed.co.uk")), d


def test_reed_details_salary_passes_the_salary_rule():
    """The salary text Reed's details give is one salary_range reads."""
    import vacancy_rules as RULES
    salary = fixture("reed_details")["body"]["salary"]
    assert RULES.salary_range(salary) is not None, salary


def test_adzuna_search():
    rows = fixture("adzuna_search")["body"]["results"]
    q = {"id": "A2", "query": "data engineer", "where": "UK", "places": []}
    fetch = replay("adzuna_search")
    out = adzuna.adzuna(fetch, q, "ID", "KEY", 14)
    check_records(out, "adzuna")
    assert len(out) == len(rows) and len(fetch.calls) == 1, "one page under 50 rows: no second request"
    for v, j in zip(out, rows):
        # our own link, never redirect_url: that one carries the app_id
        assert v["link"] == f"https://www.adzuna.co.uk/jobs/details/{j['id']}"
        assert v["posted"] == j["created"][:10] and v["company"] == j["company"]["display_name"]
        estimated = j.get("salary_is_predicted") in (1, "1")
        assert v["salary"].endswith("(estimated by Adzuna)") == (estimated and bool(v["salary"])), v["salary"]
        assert v["contract"] == (j.get("contract_type") or "")
    assert any(j.get("salary_is_predicted") == "1" for j in rows), "the fixture keeps an estimated salary"


def test_adzuna_empty_reply():
    """What Adzuna sends when an exact phrase finds nothing: no error, no vacancies."""
    q = {"id": "A2", "query": "junior data engineer", "where": "UK", "places": []}
    assert adzuna.adzuna(replay("adzuna_search_empty"), q, "ID", "KEY", 14) == []


# ---------------------------------------------------------------- a whole collection, replayed

SOURCES = """## A. API sources

| ID | Source | Set | Query | Where | Notes |
|---|---|---|---|---|---|
| A10 | DataEngineeringJobs | daily | - | UK | |
"""
SETTINGS = """role_words: engineer, developer, manager, executive, analyst, lead
posting_age_days: 60
"""


def test_a_collection_replayed_from_the_fixtures_passes_the_output_check(tmp_path):
    names = [n for n in ("greenhouse_board", "ashby_board", "dataengineeringjobs_feed") if n in ALL]
    root = tmp_path / "checkout"
    (root / "settings").mkdir(parents=True)
    for f in ("collector_settings.example.yaml",):
        (root / "settings" / f).write_text((REPO / "settings" / f).read_text())
    (root / "settings" / "collector_settings.yaml").write_text(SETTINGS)
    (root / "settings" / "search_sources.md").write_text(SOURCES)
    rows = [board(n) for n in names if n.endswith("_board")]
    (root / "settings" / "employers.csv").write_text(
        "name,ats,slug,added,added_on,status\n"
        + "".join(f"{r['name']},{r['ats']},{r['slug']},manual,2026-11-01,active\n" for r in rows))
    recorded = date.fromisoformat(fixture(names[0])["recorded"])
    data = tmp_path / "data"
    summary = A.collect(root, recorded, data, {}, fetch=replay(*names))
    text = "\n".join(summary)
    for r in rows:
        assert f"ATS:{r['name']} {r['ats']}: returned " in text, text
    assert "error" not in text, text
    assert O.errors(data, recorded.isoformat()) == []
    cands = [json.loads(l) for l in (data / f"candidates_{recorded}.jsonl").read_text().splitlines()]
    assert cands, text


def test_an_adzuna_phrase_that_finds_nothing_says_why(tmp_path):
    """The bug this catches: phrases like 'junior full stack developer' found nothing for weeks, and the
    summary only said 'returned 0'. Replayed on Adzuna's real empty reply."""
    root = tmp_path / "checkout"
    (root / "settings").mkdir(parents=True)
    (root / "settings" / "collector_settings.example.yaml").write_text(
        (REPO / "settings" / "collector_settings.example.yaml").read_text())
    (root / "settings" / "collector_settings.yaml").write_text(
        SETTINGS + "junior_words: junior, graduate\nlevel_words: senior, lead\n")
    (root / "settings" / "search_sources.md").write_text(SOURCES.replace(
        "| A10 | DataEngineeringJobs | daily | - | UK | |",
        "| A2 | Adzuna | daily | `junior full stack developer` | UK | |\n"
        "| A7 | Adzuna | daily | `full stack developer` | UK | |"))
    (root / "settings" / "employers.csv").write_text("name,ats,slug,added,added_on,status\n")
    day = date.fromisoformat(fixture("adzuna_search_empty")["recorded"])
    summary = A.collect(root, day, tmp_path / "data", {"ADZUNA_APP_ID": "ID", "ADZUNA_APP_KEY": "KEY"},
                        fetch=replay("adzuna_search_empty"))
    lines = {line.split(":")[0]: line for line in summary if " adzuna:" in line}
    assert lines["A2 adzuna"] == (
        "A2 adzuna: returned 0, kept 0; warning: no jobs for the exact phrase 'junior full stack developer', "
        "a level word in the phrase (junior, graduate, ...) often finds nothing: name only the role, your level "
        "is read from the titles (junior_words, level_words)"), lines
    assert lines["A7 adzuna"].endswith("try a shorter phrase"), lines


def test_an_adzuna_reply_with_jobs_has_no_warning(tmp_path):
    root = tmp_path / "checkout"
    (root / "settings").mkdir(parents=True)
    (root / "settings" / "collector_settings.example.yaml").write_text(
        (REPO / "settings" / "collector_settings.example.yaml").read_text())
    (root / "settings" / "collector_settings.yaml").write_text(SETTINGS)
    (root / "settings" / "search_sources.md").write_text(SOURCES.replace(
        "| A10 | DataEngineeringJobs | daily | - | UK | |", "| A2 | Adzuna | daily | `data engineer` | UK | |"))
    (root / "settings" / "employers.csv").write_text("name,ats,slug,added,added_on,status\n")
    day = date.fromisoformat(fixture("adzuna_search")["recorded"])
    summary = A.collect(root, day, tmp_path / "data", {"ADZUNA_APP_ID": "ID", "ADZUNA_APP_KEY": "KEY"},
                        fetch=replay("adzuna_search"))
    line = next(line for line in summary if line.startswith("A2 adzuna"))
    assert line.startswith("A2 adzuna: returned 4") and "warning" not in line, line


# ---------------------------------------------------------------- the anonymiser

def test_scramble_keeps_markup_entities_numbers_and_domain_words():
    an = MF.Anonymiser()
    s = '&lt;p class=&quot;x&quot;&gt;Join Initech as a Junior Data Engineer, £35,000 per annum.&lt;/p&gt; ' \
        '<a href="https://initech.example/apply">Apply</a> jane.doe@initech.example +44 117 496 0000'
    out = an.scramble(s)
    assert out.startswith('&lt;p class=&quot;x&quot;&gt;') and "&lt;/p&gt;" in out
    assert "Junior Data Engineer" in out and "£35,000 per annum" in out
    assert "Initech" not in out and "Join" not in out
    assert "jane.doe" not in out and "person@example.com" in out
    assert '<a href="https://example.com/">' in out and "+00 000 000 0000" in out


def test_names_ids_and_queries_are_replaced_everywhere():
    an = MF.Anonymiser()
    an.company("Initech Data Ltd")
    an.fake_id(4567890)
    an.fake_id("2f0c8a1e-1111-4222-8333-444455556666")
    s = an.replace_known("https://boards.example/initech-data-ltd/jobs/4567890 at INITECH DATA LTD "
                         "2f0c8a1e-1111-4222-8333-444455556666")
    assert s == ("https://boards.example/contoso/jobs/1000001 at CONTOSO "
                 "00000000-0000-4000-8000-000000000002"), s
    assert MF.url("https://api.adzuna.com/v1/api/jobs/gb/search/1?app_id=X&app_key=Y&what_phrase=secret+search") \
        == "https://api.adzuna.com/v1/api/jobs/gb/search/1?what_phrase=junior+data+engineer"


def test_pick_covers_each_shape_then_fills_in_reply_order():
    items = [{"jobTitle": "Developer"}, {"jobTitle": "Analyst"}, {"jobTitle": "Junior Engineer"},
             {"jobTitle": "Tester", "minimumSalary": 30000}, {"jobTitle": "Other"}, {"jobTitle": "Last"}]
    got = [j["jobTitle"] for j in MF.pick("reed_search", items)]
    assert got == ["Developer", "Analyst", "Junior Engineer", "Tester"], got
