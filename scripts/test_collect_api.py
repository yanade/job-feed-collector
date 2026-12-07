"""Checks for collect_api.py and employers.py with a fake network and the example settings.
Usage: python3 scripts/test_collect_api.py"""

import json
import shutil
import sys
import tempfile
import urllib.parse
from datetime import date, datetime
from zoneinfo import ZoneInfo
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import collect_api as A  # noqa: E402
import collector_settings as CS  # noqa: E402
import employers as E  # noqa: E402
import state_store as S  # noqa: E402

DAY1, DAY2 = date(2026, 11, 26), date(2026, 11, 27)   # Thursday, Friday

# The person's settings for these tests (invented): the example holds no roles or places.
OWN_SETTINGS = """places: Bristol, Birmingham
near_places: bristol, birmingham, remote
level_words: senior, lead, principal, staff, head of
junior_words: junior, jr, graduate, associate, entry level, entry-level, apprentice, trainee, early career, early careers
role_subject_words: data, analytic, analytics, bi, business intelligence, etl, elt, dbt, database
role_words: engineer, engineering, developer, consultant
role_exclude_phrases: data centre, data center
work_words: data, analytic, analytics, bi, business intelligence, etl, elt
"""


SOURCES = """# test sources

## A. API sources

| ID | Source | Set | Query | Where | Checked | Notes |
|---|---|---|---|---|---|---|
| A1 | Reed | daily | `data engineer` | UK | yes | |
| A2 | Adzuna | daily | `junior data engineer` | UK | yes | |
| A9 | Adzuna | weekly | `associate data engineer` | UK | no | runs on Mondays only |
| A3 | Jooble | off | API | - | no | |

## Not used

| Site | Domain | Why |
|---|---|---|
| Glassdoor | glassdoor.co.uk | test |
"""

EMPLOYERS = """name,ats,slug,added,added_on,status
Acme,greenhouse,acme,manual,2026-11-01,active
Fabrikam,lever-eu,fabrikam,manual,2026-11-01,active
Beta,ashby,beta,manual,2026-11-01,active
Contoso,pinpoint,contoso,manual,2026-11-01,active
Broken,greenhouse,broken,auto,2026-11-01,active
Gone,greenhouse,gone,manual,2026-11-01,active
Wonka,workable,wonka,auto,2026-11-01,active
Empty,workable,empty,manual,2026-11-01,active
Smarty,smartrecruiters,smarty,auto,2026-11-01,active
Tailor,teamtailor,tailor,auto,2026-11-01,active
Quiet,greenhouse,quiet,auto,2026-08-01,active
Sleepy,greenhouse,sleepy,auto,2026-06-01,inactive
BigBank,workday,bigbank.wd3.myworkdayjobs.com/Careers,auto,2026-11-01,manual
"""

CHECK_LINKS = """# test
https://jobs.eu.lever.co/fabrikam/eee-unlisted  # a link to watch
https://example.com/not-lever
"""

WORKABLE = {"name": "Wonka", "description": "", "jobs": [
    {"title": "Junior Data Engineer", "shortcode": "AB12CD34EF", "url": "https://apply.workable.com/j/AB12CD34EF",
     "published_on": "2026-11-24", "city": "Bristol", "country": "United Kingdom", "telecommuting": False,
     "experience": "", "description": "<p>SQL and Python.</p>", "employment_type": "Full-time"},
    # the same job again for another city: one vacancy
    {"title": "Junior Data Engineer", "shortcode": "AB12CD34EF", "url": "https://apply.workable.com/j/AB12CD34EF",
     "published_on": "2026-11-24", "city": "Birmingham", "country": "United Kingdom", "telecommuting": False,
     "experience": "", "description": "<p>SQL and Python.</p>"},
    {"title": "Office Manager", "shortcode": "ZZ12CD34EF", "url": "https://apply.workable.com/j/ZZ12CD34EF",
     "published_on": "2026-11-24", "city": "Bristol", "country": "United Kingdom"},
    # experience used for level
    {"title": "Azure Data Engineer", "shortcode": "MS12CD34EF", "url": "https://apply.workable.com/j/MS12CD34EF",
     "published_on": "2026-11-24", "experience": "Mid-Senior level", "telecommuting": True},
    {"title": "Data Analytics Engineer", "shortcode": "EL12CD34EF", "url": "https://apply.workable.com/j/EL12CD34EF",
     "published_on": "2026-11-20", "experience": "Entry level", "city": "Birmingham", "country": "United Kingdom"},
    # no published_on: not kept
    {"title": "Data Engineer", "shortcode": "NP12CD34EF", "url": "https://apply.workable.com/j/NP12CD34EF",
     "published_on": None, "city": "Bristol"},
]}
SMART = {"totalFound": 1, "content": [
    {"id": "7440001", "name": "Graduate Data Analyst", "releasedDate": "2026-11-22T10:00:00.000Z",
     "location": {"fullLocation": "Bristol, England, United Kingdom", "remote": False, "hybrid": True}},
]}
TAILOR_RSS = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:tt="https://teamtailor.com/locations"><channel><title>Tailor</title>
<item><title>Junior Analytics Engineer</title><description>&lt;p&gt;dbt and SQL&lt;/p&gt;</description>
<pubDate>Tue, 24 Nov 2026 10:33:49 +0100</pubDate><link>https://tailor.teamtailor.com/jobs/1000001-junior-analytics-engineer</link>
<remoteStatus>hybrid</remoteStatus><guid>d3af95f8-ff4e</guid>
<tt:locations><tt:location><tt:city>Birmingham</tt:city><tt:country>United Kingdom</tt:country></tt:location></tt:locations>
</item></channel></rss>"""


def reed_job(i, title, employer="Brightside Analytics Ltd", loc="ZZ999ZZ", posted="24/11/2026",
             expires="05/01/2027", desc="Junior Data Engineer in Riverton. SQL, Python, Azure. 35,000 to 40,000."):
    return {"jobId": i, "jobTitle": title, "employerName": employer, "locationName": loc, "date": posted,
            "expirationDate": expires, "jobDescription": desc, "minimumSalary": 35000.0,
            "maximumSalary": 40000.0, "jobUrl": f"https://www.reed.co.uk/jobs/x/{i}"}


REED_PAGE1 = [reed_job(90000001, "Junior Data Engineer")] + [
    reed_job(1000 + n, "Junior Software Engineer", "Gamma Systems", "Bedford") for n in range(99)]
REED_PAGE2 = [
    reed_job(2001, "Senior Data Engineer", "Northwind Recruitment", "Birmingham"),       # level
    reed_job(2002, "Data Engineer", "Delta Media", "Birmingham", posted="01/10/2026"),  # too old
    reed_job(2003, "Trainee Data Engineer", "Riverside Academy", "Bristol",
             desc="Trainee programme: a course fee applies."),                                  # paid course
    reed_job(2004, "Data Engineer with Job Guarantee", "Some Academy", "Bristol"),        # job guarantee in title
    reed_job(2005, "Data Engineer", "Old Co", "Bristol", expires="20/11/2026"),           # expired
    reed_job(2006, "Data Centre Engineer", "Omega Partners", "Cardiff"),                 # not your role
    reed_job(2007, "Analytics Engineer", "Northern Co", "Birmingham",
             desc="Analytics engineer, dbt and Snowflake, hybrid in Birmingham."),      # kept
    reed_job(2008, "Data Engineer", "Failing Co", "Bristol"),                           # kept; its details fail
]
REED_FULL = ("<p>Role: Junior Data Engineer</p><p>Location: Riverton, Westshire. Hybrid, 3 days in the office.</p>"
             "<ul><li>SQL and Python</li><li>Microsoft Fabric and Azure</li><li>1 year of experience is a plus</li></ul>")

ADZUNA = [
    {"id": "9000000001", "title": "Junior Data Engineer", "created": "2026-11-24T10:00:00Z",
     "company": {"display_name": "Brightside Analytics Ltd"},
     "location": {"display_name": "Riverton, Westshire"},
     "description": "Junior Data Engineer in Riverton. SQL, Python, Azure. 35,000 to 40,000.",
     "redirect_url": "https://www.adzuna.co.uk/jobs/land/ad/9000000001?se=abc&utm_source=APPID",
     "salary_min": 35000, "salary_max": 40000, "salary_is_predicted": "0"},
    # the same advert posted again with another place spelling: one vacancy
    {"id": "9000000002", "title": "Junior Data Engineer", "created": "2026-11-24T10:00:00Z",
     "company": {"display_name": "Brightside Analytics Ltd"},
     "location": {"display_name": "Old Quay, Riverton"},
     "description": "Junior Data Engineer in Riverton. SQL, Python, Azure. 35,000 to 40,000.",
     "redirect_url": "https://www.adzuna.co.uk/jobs/land/ad/9000000002?utm_source=APPID"},
    {"id": "9000000003", "title": "Junior Data Engineer", "created": "2026-11-25T08:00:00Z",
     "company": {"display_name": "Healthy Metrics"}, "location": {"display_name": "UK"},
     "description": "Own data acquisition and integration across many source systems.",
     "redirect_url": "https://www.adzuna.co.uk/jobs/details/9000000003?utm_source=APPID"},
]

GREENHOUSE = {"jobs": [
    {"id": 111, "title": "Junior Data Engineer", "location": {"name": "Bristol"},
     "absolute_url": "https://job-boards.greenhouse.io/acme/jobs/111", "first_published": "2026-11-20T09:00:00Z",
     "content": "&lt;p&gt;Build pipelines in &lt;b&gt;dbt&lt;/b&gt;.&lt;/p&gt;"},
    {"id": 112, "title": "Office Manager", "location": {"name": "Bristol"},
     "absolute_url": "https://job-boards.greenhouse.io/acme/jobs/112", "first_published": "2026-11-20T09:00:00Z"},
]}

LEVER = [
    {"id": "aaa-listed", "text": "Data Engineer", "createdAt": 1764000000000,   # 2025-11-24: too old
     "categories": {"location": "London"}, "hostedUrl": "https://jobs.eu.lever.co/fabrikam/aaa-listed"},
    {"id": "bbb-listed", "text": "Junior Data Engineer", "createdAt": 1795651200000,   # 2026-11-24
     "categories": {"location": "London"}, "workplaceType": "remote",
     "hostedUrl": "https://jobs.eu.lever.co/fabrikam/bbb-listed", "descriptionPlain": "Remote in the UK."},
    {"id": "ccc-unlisted", "text": "Junior Analytics Engineer", "createdAt": 1795651200000,
     "categories": {"location": "London"}, "hostedUrl": "https://jobs.eu.lever.co/fabrikam/ccc-unlisted"},
    # junior and remote, but in Madrid: read after every UK junior
    {"id": "fff-listed", "text": "Junior Data Engineer, Claims", "createdAt": 1795651200000,
     "categories": {"location": "Madrid"}, "workplaceType": "remote",
     "hostedUrl": "https://jobs.eu.lever.co/fabrikam/fff-listed"},
    {"id": "ddd-closed", "text": "Junior Data Engineer, Pricing", "createdAt": 1795651200000,
     "categories": {"location": "Milan"}, "hostedUrl": "https://jobs.eu.lever.co/fabrikam/ddd-closed"},
]

ASHBY = {"jobs": [
    {"id": "as-1", "title": "Associate Data Engineer", "location": "Birmingham", "isRemote": True,
     "workplaceType": "Hybrid", "isListed": True, "employmentType": "FullTime",
     "publishedAt": "2026-11-23T12:00:00.000+00:00", "jobUrl": "https://jobs.ashbyhq.com/beta/as-1",
     "descriptionPlain": "Associate role.", "shouldDisplayCompensationOnJobPostings": True,
     "compensation": {"compensationTierSummary": "£35K – £42K"}},
    {"id": "as-2", "title": "Junior Data Engineer", "location": "London", "isListed": False,
     "publishedAt": "2026-11-23T12:00:00Z", "jobUrl": "https://jobs.ashbyhq.com/beta/as-2"},
]}

PINPOINT = {"data": [
    {"id": "506546", "title": "Senior Data Engineer", "url": "https://contoso.pinpointhq.com/en/postings/x1",
     "location": {"name": "Remote, UK"}, "workplace_type_text": "Fully remote", "deadline_at": None},
    {"id": "600001", "title": "Junior Data Consultant", "url": "https://contoso.pinpointhq.com/en/postings/x2",
     "location": {"name": "Remote, UK"}, "workplace_type_text": "Fully remote", "deadline_at": None,
     "description": "<div>12-month programme for juniors.</div>"},
]}


class FakeNet:
    def __init__(self, day2=False):
        self.calls = []
        self.day2 = day2

    def __call__(self, url, headers=None):
        self.calls.append((url, headers))
        u = urllib.parse.urlsplit(url)
        q = dict(urllib.parse.parse_qsl(u.query))
        ok = lambda body: (200, url, json.dumps(body))   # noqa: E731
        if u.netloc == "www.reed.co.uk":
            assert headers and headers["Authorization"].startswith("Basic "), headers
            if "/api/1.0/jobs/" in u.path:   # details: the employer's own link when it has one
                jid = u.path.rsplit("/", 1)[1]
                ext = {"2007": "https://jobs.lever.co/northernco/1234abcd-0000-4000-8000-000000000001"}.get(
                    jid, f"https://www.reed.co.uk/jobs/x/{jid}")
                if jid == "2008":
                    return 500, url, ""
                if jid == "90000001":   # the shape of a real reply
                    return ok({"jobId": 90000001, "locationName": "Riverton", "salary": "£35,000 - £40,000 per annum",
                               "expirationDate": "05/01/2027", "contractType": "Permanent", "fullTime": True,
                               "partTime": False, "externalUrl": ext, "jobDescription": REED_FULL})
                return ok({"jobId": int(jid), "externalUrl": ext, "jobDescription": "Full text " + jid})
            skip = int(q["resultsToSkip"])
            rows = {0: REED_PAGE1, 100: REED_PAGE2}.get(skip, [])
            if self.day2:
                rows = [r for r in rows if r["jobId"] != 2007]   # gone from the feed on day 2
            return ok({"results": rows, "totalResults": 100 + len(REED_PAGE2)})
        if u.netloc == "api.adzuna.com":
            assert q["app_id"] == "ID" and q["app_key"] == "KEY" and q["what_phrase"], q
            assert q["max_days_old"] == "14", q
            if q["what_phrase"] == "associate data engineer":
                raise AssertionError("weekly row run on a Thursday")
            return ok({"results": ADZUNA if u.path.endswith("/1") else []})
        if u.netloc == "boards-api.greenhouse.io":
            if "/broken/" in u.path or "/gone/" in u.path:
                return 404, url, ""
            if "/quiet/" in u.path:
                return ok({"jobs": [{"id": 9, "title": "Office Manager", "absolute_url": "https://x/9"}]})
            if "/sleepy/" in u.path:
                return ok({"jobs": [{"id": 8, "title": "Data Engineer", "absolute_url": "https://x/8",
                                     "first_published": "2026-11-29T09:00:00Z"}]})
            return ok(GREENHOUSE)
        if u.netloc == "www.workable.com":
            assert u.path.startswith("/api/accounts/") and q.get("details") == "true", url
            if u.path.endswith("/empty"):
                return ok({"name": "Empty", "description": "", "jobs": []})
            return ok(WORKABLE)
        if u.netloc == "api.smartrecruiters.com":
            assert q["offset"] == "0", q
            return ok(SMART)
        if u.netloc == "tailor.teamtailor.com":
            return 200, url, TAILOR_RSS
        if u.netloc == "api.eu.lever.co":
            parts = u.path.rstrip("/").split("/")
            if parts[-1] == "fabrikam":
                return ok([j for j in LEVER if not (self.day2 and j["id"] == "bbb-listed")])
            pid = parts[-1]
            if pid == "bbb-listed" and self.day2:
                return 404, url, ""                       # left the list on day 2, page still live
            return (200, url, "{}") if pid.endswith("-listed") else (404, url, "")
        if u.netloc == "api.lever.co" and u.path.endswith("/postings/northernco"):
            return ok([])
        if u.netloc == "jobs.eu.lever.co":
            if url.endswith(("ccc-unlisted", "eee-unlisted", "bbb-listed")):
                return 200, url, "<html><title>Fabrikam - Junior Data Engineer</title>apply</html>"
            return 404, url, ""
        if u.netloc == "api.ashbyhq.com":
            assert q.get("includeCompensation") == "true", url
            return ok(ASHBY)
        if u.netloc == "contoso.pinpointhq.com":
            return ok(PINPOINT)
        raise AssertionError(f"unexpected request {url}")


def example_checkout(tmp, name="example", own=True):
    """A checkout with the example collector settings and, unless own=False, the test person's own."""
    root = Path(tmp) / name
    (root / "settings").mkdir(parents=True)
    shutil.copy(HERE.parent / "settings" / "collector_settings.example.yaml", root / "settings")
    if own:
        (root / "settings" / "collector_settings.yaml").write_text(OWN_SETTINGS)
    return root


def make_checkout(tmp):
    root = example_checkout(tmp, "checkout")
    (root / "settings" / "search_sources.md").write_text(SOURCES)
    (root / "settings" / "employers.csv").write_text(EMPLOYERS)
    (root / "settings" / "check_links.txt").write_text(CHECK_LINKS)
    return root


def read(path):
    return [json.loads(l) for l in path.read_text().splitlines()]


def main():
    env = {"REED_API_KEY": "RK", "ADZUNA_APP_ID": "ID", "ADZUNA_APP_KEY": "KEY"}
    with tempfile.TemporaryDirectory() as tmp:
        root, data = make_checkout(tmp), Path(tmp) / "data"
        net = FakeNet()
        summary = A.collect(root, DAY1, data, env | {"GITHUB_EVENT_NAME": "workflow_dispatch"}, fetch=net,
                            now=datetime(2026, 11, 26, 6, 47, tzinfo=ZoneInfo("Europe/London")))
        print("\n".join(summary))
        text = "\n".join(summary)
        assert "A1 reed: returned 108, kept 3" in text, text
        # when and how the collection ran: the first line
        assert summary[0] == "collected 2026-11-26 06:47 Europe/London, trigger manual (Run workflow)", summary[0]
        # Reed details for every new Reed vacancy; one failing keeps its snippet and the run goes on
        assert ("Reed details: 2 of 3 new Reed vacancies with the full description; failed 1, kept with the "
                "snippet: reed:2008 (HTTPStatus: HTTP 500)") in text, text
        assert "A2 adzuna: returned 3, kept 3" in text, text
        assert "A9" not in text, "weekly row ran on a Thursday"
        assert "ATS:Broken greenhouse: error" in text, text              # one source failing, the rest run
        # employers: an auto row whose feed is not found becomes manual; a row added by hand stays
        emp = {r["name"]: r for r in E.load(root)}
        assert emp["Broken"]["status"] == "manual" and emp["Gone"]["status"] == "active", emp
        assert "Broken (greenhouse, broken, manual; added 2026-11-01): feed not found (404)" in text, text
        # 90 days with no non-senior data posting: inactive (kept in the file); manual and inactive not polled
        assert emp["Quiet"]["status"] == "inactive", emp["Quiet"]
        assert "ATS:Sleepy" not in text and "ATS:BigBank" not in text, text
        assert not any("sleepy" in u or "bigbank" in u for u, _ in net.calls)
        # an employer behind a new vacancy: Reed's employer link on a Lever board; agencies never
        assert emp["Northern Co"] == {"name": "Northern Co", "ats": "lever", "slug": "northernco", "added": "auto",
                                      "added_on": "2026-11-26", "status": "active"}, emp
        assert "employers added today: 1; Northern Co (lever, northernco, active; added 2026-11-26)" in text, text
        # Lever links to check: unlisted but live
        assert "Lever check: Fabrikam, Junior Data Engineer: unlisted, check (check_links.txt)" in text, text
        assert "Lever check: https://example.com/not-lever: not a Lever posting link, not checked" in text, text
        # new feeds
        # Mid-Senior level is kept and read last
        assert ("ATS:Wonka workable: returned 5, kept 3 (removed: not published (Workable) 1, "
                "not your role 1)") in text, text
        # no posting age on an employer's ATS: the 2025 Fabrikam posting is kept
        assert "ATS:Fabrikam lever-eu: returned 5, kept 5" in text, text
        assert "ATS:Empty workable: returned 0, kept 0; warning: empty response (unofficial API)" in text, text
        assert "ATS:Smarty smartrecruiters: returned 1, kept 0 (removed: not your role 1)" in text, text
        assert "ATS:Tailor teamtailor: returned 1, kept 1" in text, text
        assert "1 Lever closed on the single-posting check" in text, text
        assert (data / "summary_2026-11-26.txt").read_text().splitlines() == summary

        cands = read(data / "candidates_2026-11-26.jsonl")
        # descriptions live in their own file; the list keeps only a flag
        descs = {d["key"]: d["description"] for d in read(data / "descriptions_2026-11-26.jsonl")}
        assert all("description" not in c for c in cands), cands[0]
        assert {c["key"] for c in cands if c["has_description"]} == set(descs), (descs.keys(), cands)
        desc = lambda c: descs.get(c["key"], "")   # noqa: E731
        got = [(c["title"], c["company"], c["source"]) for c in cands]
        print("\n".join(map(str, got)))
        by_title = {(c["title"], c["company"]): c for c in cands}
        # junior and the near places first; ATS before Reed before Adzuna
        assert got == [("Junior Data Engineer", "Fabrikam", "lever:fabrikam"),          # junior, remote, ATS, newest
                       ("Junior Data Engineer", "Wonka", "workable:wonka"),       # junior, Bristol, ATS, 11-24
                       ("Junior Analytics Engineer", "Tailor", "teamtailor:tailor"),  # junior, Birmingham, 11-24
                       ("Associate Data Engineer", "Beta", "ashby:beta"),         # junior, Birmingham, ATS
                       ("Junior Data Engineer", "Acme", "greenhouse:acme"),       # junior, Bristol, ATS, older
                       ("Data Analytics Engineer", "Wonka", "workable:wonka"),   # Entry level, Birmingham, ATS, 11-20
                       ("Junior Data Consultant", "Contoso", "pinpoint:contoso"), # remote, no date: last of these
                       ("Junior Analytics Engineer", "Fabrikam", "lever:fabrikam"),     # junior, London
                       ("Junior Data Engineer", "Brightside Analytics Ltd", "reed"),  # Reed before Adzuna
                       ("Junior Data Engineer", "Healthy Metrics", "adzuna"),
                       ("Junior Data Engineer, Claims", "Fabrikam", "lever:fabrikam"),  # junior, remote, but Madrid
                       ("Analytics Engineer", "Northern Co", "reed"),             # no junior word, Birmingham
                       ("Data Engineer", "Failing Co", "reed"),                   # no junior word, Bristol
                       ("Data Engineer", "Fabrikam", "lever:fabrikam"),                 # no junior word, London, 2025
                       ("Azure Data Engineer", "Wonka", "workable:wonka")], got   # Mid-Senior level: last
        assert ("Office Manager", "Acme") not in by_title
        # one Elevate vacancy from three records (Reed + two Adzuna copies); the Reed link is kept
        elevate = by_title[("Junior Data Engineer", "Brightside Analytics Ltd")]
        assert elevate["link"] == "https://www.reed.co.uk/jobs/x/90000001", elevate
        assert sorted(elevate["keys"]) == ["adzuna:9000000001", "adzuna:9000000002", "reed:90000001"], elevate
        assert elevate["queries"] == ["A1", "A2"], elevate
        # the full description, the place name instead of the postcode, salary, contract, closing date
        assert desc(elevate).startswith("Role: Junior Data Engineer Location: Riverton, Westshire. Hybrid, 3 days"), \
            desc(elevate)
        assert "SQL and Python" in desc(elevate) and "SQL and Python" not in elevate["snippet"], elevate
        assert (elevate["location"], elevate["salary"], elevate["contract"], elevate["expires"]) == (
            "Riverton", "£35,000 - £40,000 per annum", "Permanent, full time", "2027-01-05"), elevate
        failing = by_title[("Data Engineer", "Failing Co")]
        assert not failing["has_description"] and failing["snippet"] and failing["location"] == "Bristol", failing
        assert len(elevate["also"]) == 2 and all("utm_source" not in l and "APPID" not in l
                                                 for l in elevate["also"]), elevate
        # no Adzuna app_id in anything written
        for f in data.iterdir():
            assert "APPID" not in f.read_text() and "utm_source" not in f.read_text(), f
        # Lever: listed kept, unlisted marked, closed dropped, old dropped
        assert by_title[("Junior Data Engineer", "Fabrikam")]["status"] == "listed"
        assert by_title[("Junior Analytics Engineer", "Fabrikam")]["status"] == "unlisted, check"
        assert ("Junior Data Engineer, Pricing", "Fabrikam") not in by_title
        assert by_title[("Data Engineer", "Fabrikam")]["posted"] == "2025-11-24"     # old, but on the employer's ATS
        assert by_title[("Junior Data Engineer", "Fabrikam")]["location"] == "London (remote)"
        # Ashby: unlisted job skipped, remote noted; Pinpoint: no date, Senior removed
        assert by_title[("Associate Data Engineer", "Beta")]["location"] == "Birmingham (hybrid)"
        assert ("Junior Data Engineer", "Beta") not in by_title
        nas = by_title[("Junior Data Consultant", "Contoso")]
        assert nas["posted"] == "unknown" and nas["snippet"] == "12-month programme for juniors.", nas
        assert by_title[("Junior Data Engineer", "Acme")]["snippet"] == "Build pipelines in dbt .", \
            by_title[("Junior Data Engineer", "Acme")]["snippet"]
        assert all(c["status"] == "in feed" for c in cands if not c["source"].startswith("lever")), cands
        tailor = by_title[("Junior Analytics Engineer", "Tailor")]
        assert tailor["location"] == "Birmingham, United Kingdom (hybrid)" and tailor["posted"] == "2026-11-24", tailor
        wonka = by_title[("Junior Data Engineer", "Wonka")]
        assert wonka["link"] == "https://apply.workable.com/j/AB12CD34EF", wonka
        assert wonka["location"] == "Bristol, United Kingdom; Birmingham, United Kingdom", wonka
        assert wonka["snippet"] == "SQL and Python.", wonka
        # "Entry level" in experience reads as junior: before the non-junior Reed vacancy
        entry = by_title[("Data Analytics Engineer", "Wonka")]
        assert entry["experience"] == "Entry level" and got.index(("Data Analytics Engineer", "Wonka",
                                                                    "workable:wonka")) < got.index(
            ("Junior Data Engineer", "Brightside Analytics Ltd", "reed")), got
        beta = by_title[("Associate Data Engineer", "Beta")]
        assert beta["salary"] == "£35K – £42K" and beta["contract"] == "FullTime", beta
        assert by_title[("Analytics Engineer", "Northern Co")]["employer_link"].startswith("https://jobs.lever.co/")
        assert by_title[("Azure Data Engineer", "Wonka")]["experience"] == "Mid-Senior level"
        # ATS feeds that send the whole text give it in description as well
        assert desc(by_title[("Junior Data Engineer", "Acme")]) == "Build pipelines in dbt .", by_title
        assert desc(by_title[("Junior Analytics Engineer", "Tailor")]) == "dbt and SQL"
        assert not by_title[("Junior Data Engineer", "Healthy Metrics")]["has_description"]   # Adzuna: snippet only
        # one description read by its number (--describe)
        import io, contextlib
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            A.main([str(root), "--data", str(data), "--describe", "2026-11-26",
                    "--n", str(elevate["n"]), str(by_title[("Junior Data Engineer", "Healthy Metrics")]["n"])])
        out = buf.getvalue()
        assert f"--- {elevate['n']}. Junior Data Engineer | Brightside Analytics Ltd | Riverton\nRole: Junior" in out, out
        assert "no description in the file: open the page https://www.adzuna.co.uk/jobs/details/9000000003" in out, out
        assert len(cands) == 15, len(cands)

        # vacancies listed in exclude.txt are removed from the next collection: by key, by link, by bare ID
        (root / "settings" / "exclude.txt").write_text(
            "# not to list again\n"
            "greenhouse:acme:111\n"
            "https://www.adzuna.co.uk/jobs/details/9000000003   # by link\n"
            "as-1\n")

        # day 2: nothing new; every vacancy still in the feed is carried with its first date, except the
        # excluded ones; the Reed analytics vacancy and Fabrikam's bbb left the feed
        net2 = FakeNet(day2=True)
        summary2 = A.collect(root, DAY2, data, env, fetch=net2)
        assert not any("/api/1.0/jobs/" in u for u, _ in net2.calls), "details asked again for carried vacancies"
        assert summary2[0].endswith("trigger local run, not GitHub Actions"), summary2[0]
        print("\n".join(summary2))
        day2 = read(data / "candidates_2026-11-27.jsonl")
        expected = {k for k in by_title} - {("Junior Data Engineer", "Acme"),
                                            ("Junior Data Engineer", "Healthy Metrics"),
                                            ("Associate Data Engineer", "Beta"),
                                            ("Analytics Engineer", "Northern Co"),
                                            ("Junior Data Engineer", "Fabrikam")}
        assert {(c["title"], c["company"]) for c in day2} == expected, {(c["title"], c["company"]) for c in day2}
        assert all(c["carried_from"] == "2026-11-26" for c in day2), day2
        # a carried Reed vacancy keeps its description and its details without asking Reed again
        e2 = next(c for c in day2 if c["company"] == "Brightside Analytics Ltd")
        assert e2["has_description"] and (e2["location"], e2["salary"]) == ("Riverton", "£35,000 - £40,000 per annum"), e2
        d2 = {d["key"]: d["description"] for d in read(data / "descriptions_2026-11-27.jsonl")}
        assert d2[e2["key"]].startswith("Role: Junior Data Engineer"), d2
        assert [c["n"] for c in day2] == list(range(1, len(day2) + 1)), "numbers start again each day"
        assert ("0 new today, " + str(len(expected)) + " carried (still in the feed)") in "\n".join(summary2), summary2
        assert "ATS:Acme greenhouse: returned 2, kept 0 (removed: excluded 1, not your role 1)" in "\n".join(summary2)
        assert "ATS:Beta ashby: returned 1, kept 0 (removed: excluded 1)" in "\n".join(summary2), summary2
        # more than the posting age after first seen: no longer carried, though still in the feed
        (data / "late").mkdir()
        S.save_state("seen", S.load_state("seen", data), data / "late")
        A.collect(root, date(2026, 12, 11), data / "late", env, fetch=FakeNet(day2=True))
        assert read(data / "late" / "candidates_2026-12-11.jsonl") == [], "carried past the posting age"
        seen = S.load_state("seen", data)
        assert seen["reed:90000001"] == {**seen["reed:90000001"], "first_seen": "2026-11-26",
                                         "last_seen": "2026-11-27"}, seen["reed:90000001"]
        assert seen["reed:2007"]["last_seen"] == "2026-11-26", seen["reed:2007"]
        assert seen["lever:fabrikam:ddd-closed"]["status"] == "closed", seen["lever:fabrikam:ddd-closed"]
        assert seen["lever:fabrikam:ccc-unlisted"]["status"] == "unlisted, check"
        # a Lever posting that left the board's list but whose page is live
        assert seen["lever:fabrikam:bbb-listed"]["status"] == "unlisted, check", seen["lever:fabrikam:bbb-listed"]
        assert seen["lever:fabrikam:bbb-listed"]["last_seen"] == "2026-11-26"
        assert "Lever check: Fabrikam, Junior Data Engineer: left the list, unlisted, check" in "\n".join(summary2)
        assert seen["lever:fabrikam:eee-unlisted"]["status"] == "unlisted, check"
        assert "ATS:Northern Co lever: returned 0, kept 0" in "\n".join(summary2), summary2

        # Monday: inactive employers are polled; a data posting makes Sleepy active again
        net_mon0 = FakeNet(day2=True)
        A.collect(root, date(2026, 11, 30), Path(tmp) / "data_mon", env, fetch=net_mon0)
        assert {r["name"]: r for r in E.load(root)}["Sleepy"]["status"] == "active"

        # a missing key skips that source and says so; the ATS boards still run
        summary3 = A.collect(root, DAY2, Path(tmp) / "data3", {}, fetch=FakeNet())
        assert any("skipped, no REED_API_KEY" in s for s in summary3), summary3
        assert any("skipped, no ADZUNA_APP_ID" in s for s in summary3), summary3
        assert any(s.startswith("ATS:Acme greenhouse: returned 2") for s in summary3), summary3

        # Monday runs the weekly row
        net_mon = FakeNet()
        try:
            A.collect(root, date(2026, 11, 30), Path(tmp) / "data4", env, fetch=net_mon)
        except AssertionError:
            pass
        assert any("associate+data+engineer" in u for u, _ in net_mon.calls), "weekly row not run on Monday"
    employers_checks()
    settings_checks()
    salary_checks()
    same_day_rerun_checks()
    trigger_checks()
    dej_checks()
    workflow_checks()
    print("all checks passed")


def dej_item(slug, title, company, place, published, tags, months=None, salary=None, desc="<p>Full text.</p>",
             remote=False):
    j = {"@type": "JobPosting", "title": title, "hiringOrganization": {"@type": "Organization", "name": company},
         "url": f"https://dataengineeringjobs.co.uk/jobs/{slug}", "datePosted": published,
         "identifier": {"@type": "PropertyValue", "name": company, "value": slug}, "employmentType": "FULL_TIME",
         "validThrough": "2027-01-07T22:46:06+00:00", "description": desc}
    if months:
        j["experienceRequirements"] = {"@type": "OccupationalExperienceRequirements", "monthsOfExperience": months}
    if salary:
        j["baseSalary"] = {"@type": "MonetaryAmount", "currency": "GBP",
                           "value": {"@type": "QuantitativeValue", "unitText": "YEAR",
                                     "minValue": salary[0], "maxValue": salary[1]}}
    if remote:
        j["jobLocationType"] = "TELECOMMUTE"
    else:
        j["jobLocation"] = {"@type": "Place", "address": {"@type": "PostalAddress", "addressCountry": "GB",
                                                          "addressLocality": place.split(",")[0]}}
    return {"id": j["url"], "url": j["url"], "title": f"{title} \u00b7 {company} \u00b7 {place}",
            "summary": "Short summary...", "date_published": published, "tags": tags,
            "_company": company, "_location": place, "_jobposting": j}


# the shape of the real feed: the latest 50 active jobs, newest first
DEJ = {"version": "https://jsonfeed.org/version/1.1", "items": [
    dej_item("data-engineer-stonebrook-remote", "Data Engineer", "Stonebrook Homes", "Remote",
             "2026-11-26T16:46:00+00:00", ["permanent", "remote", "mid"], 36, remote=True),
    dej_item("senior-data-engineer-x-london", "Senior Data Engineer", "X", "London, Greater London",
             "2026-11-26T10:00:00+00:00", ["senior"], 60),
    dej_item("data-engineer-northwind", "Data Engineer", "Northwind Recruitment", "", "2026-11-24T10:00:00+00:00", ["director"], 120),
    dej_item("junior-data-engineer-brightside-analytics-ltd-riverton", "Junior Data Engineer",
             "Brightside Analytics Ltd", "Riverton, Westshire", "2026-11-24T09:00:00+00:00", ["junior"], 12,
             (30000, 35000), "<p>Role: Junior Data Engineer. SQL and <strong>Python</strong>.</p>"),
    dej_item("data-engineer-yellowfin-cardiff", "Data Engineer", "Yellowfin Recruitment", "Cardiff, Wales",
             "2026-11-25T10:00:00+00:00", ["hybrid", "mid"], 36, (50000, 50000)),
    dej_item("systems-analyst-city-pipes", "Systems Analyst", "City Pipes", "Northampton",
             "2026-11-25T08:00:00+00:00", []),
    # a level word in the title: removed like Senior
    dej_item("head-of-data-engineering-summit-birmingham", "Head of Data Engineering", "Summit Recruitment",
             "Birmingham, Greater Birmingham", "2026-11-24T08:00:00+00:00", ["permanent", "hybrid", "director"], 36),
]}


def dej_checks():
    """dataengineeringjobs.co.uk: its JSON feed, read as a job board."""
    sources = """# test sources

## A. API sources

| ID | Source | Set | Query | Where | Checked | Notes |
|---|---|---|---|---|---|---|
| A10 | DataEngineeringJobs | daily | - | UK | yes | |
| A2 | Adzuna | daily | `junior data engineer` | UK | yes | |
"""
    adz = [{"id": 9000000002, "title": "Junior Data Engineer", "company": {"display_name": "Brightside Analytics Ltd"},
            "location": {"display_name": "Riverton, Westshire"}, "created": "2026-11-24T09:05:00Z",
            "description": "Junior Data Engineer, Riverton..."}]

    class Net:
        def __init__(self, feed):
            self.feed, self.calls = feed, []

        def __call__(self, url, headers=None):
            self.calls.append(url)
            if url == A.DEJ_FEED:
                return 200, url, json.dumps(self.feed)
            if url.startswith("https://api.adzuna.com/"):
                return 200, url, json.dumps({"results": adz if "/search/1?" in url else []})
            raise AssertionError(f"unexpected request {url}")

    env = {"ADZUNA_APP_ID": "ID", "ADZUNA_APP_KEY": "KEY"}
    with tempfile.TemporaryDirectory() as tmp:
        root, data = make_checkout(tmp), Path(tmp) / "data"
        (root / "settings" / "search_sources.md").write_text(sources)
        (root / "settings" / "employers.csv").write_text(EMPLOYERS.splitlines()[0] + "\n")
        (root / "settings" / "check_links.txt").write_text("")
        net = Net(DEJ)
        summary = A.collect(root, DAY1, data, env, fetch=net,
                            now=datetime(2026, 11, 26, 6, 47, tzinfo=ZoneInfo("Europe/London")))
        text = "\n".join(summary)
        print(text)
        # Senior or Head of in the title and a non-data title are removed; the level tag only lowers
        assert ("A10 dataengineeringjobs: returned 7, kept 4 (removed: level in title 2, not your role 1)"
                in text), text
        assert "warning" not in text, text           # first read: nothing to compare with
        assert net.calls.count(A.DEJ_FEED) == 1, net.calls
        cands = read(data / "candidates_2026-11-26.jsonl")
        got = [(c["title"], c["company"], c["source"]) for c in cands]
        # the junior tag first; mid in the middle; director last (lowered, not removed)
        assert got == [("Junior Data Engineer", "Brightside Analytics Ltd", "dataengineeringjobs"),
                       ("Data Engineer", "Stonebrook Homes", "dataengineeringjobs"),
                       ("Data Engineer", "Yellowfin Recruitment", "dataengineeringjobs"),
                       ("Data Engineer", "Northwind Recruitment", "dataengineeringjobs")], got
        by = {c["company"]: c for c in cands}
        el = by["Brightside Analytics Ltd"]
        # one vacancy with Adzuna's copy; the dataengineeringjobs record (full text) is kept
        assert el["link"] == "https://dataengineeringjobs.co.uk/jobs/junior-data-engineer-brightside-analytics-ltd-riverton"
        assert el["also"] == ["https://www.adzuna.co.uk/jobs/details/9000000002"], el
        assert el["key"] == "dataengineeringjobs:junior-data-engineer-brightside-analytics-ltd-riverton", el
        assert (el["location"], el["salary"], el["experience"], el["expires"], el["posted"], el["link_type"]) == (
            "Riverton, Westshire", "£30,000 - £35,000 per year", "junior, 12 months", "2027-01-07", "2026-11-24",
            "job board"), el
        assert el["contract"] == "full time" and el["has_description"], el
        descs = {d["key"]: d["description"] for d in read(data / "descriptions_2026-11-26.jsonl")}
        assert descs[el["key"]] == "Role: Junior Data Engineer. SQL and Python .", descs
        assert by["Stonebrook Homes"]["location"] == "Remote" and by["Stonebrook Homes"]["contract"] == "full time, permanent"
        assert by["Yellowfin Recruitment"]["location"] == "Cardiff, Wales (hybrid)", by["Yellowfin Recruitment"]
        assert by["Yellowfin Recruitment"]["salary"] == "£50,000 per year", by["Yellowfin Recruitment"]
        assert by["Northwind Recruitment"]["location"] == "unknown" and by["Northwind Recruitment"]["experience"] == "director, 120 months"
        assert all("level" not in c for c in cands), cands[0]   # used for the order, not written
        state = S.load_state("employers_state", data)
        assert state["feed:dataengineeringjobs"] == {"last_read": "2026-11-26T06:47+00:00",
                                                     "oldest_in_feed": "2026-11-24T08:00:00+00:00"}, state

        # a full feed (50) whose oldest is newer than the last read: jobs between may have been pushed out
        def full(day):
            return {"items": [dej_item("analytics-engineer-y-leeds", "Analytics Engineer", "Y", "Bristol",
                                       f"{day}T12:00:00+00:00", ["mid"])]
                    + [dej_item(f"office-manager-{i}", "Office Manager", "Z", "Bristol", f"{day}T09:00:00+00:00", [])
                       for i in range(A.DEJ_FEED_SIZE - 1)]}
        summary = A.collect(root, date(2026, 11, 30), data, env, fetch=Net(full("2026-11-30")),
                            now=datetime(2026, 11, 30, 5, 31, tzinfo=ZoneInfo("Europe/London")))
        text = "\n".join(summary)
        assert ("A10 dataengineeringjobs: returned 50, kept 1 (removed: not your role 49); warning: the feed "
                "holds the latest 50 only, its oldest is 2026-11-30 09:00 UTC and the last read was 2026-11-26 "
                "06:47 UTC: jobs posted between may be missed") in text, text
        # a full feed that reaches back past the last read, and a feed not full: no warning
        for feed in (full("2026-11-29"), {"items": DEJ["items"][:2]}):
            summary = A.collect(root, date(2026, 12, 1), data, env, fetch=Net(feed),
                                now=datetime(2026, 12, 1, 5, 31, tzinfo=ZoneInfo("Europe/London")))
            assert "warning" not in "\n".join(summary), summary
        assert A.feed_gap("", "2026-11-26T06:47+00:00", 50) == "" and A.feed_gap("2026-11-26T00:00:00Z", "", 50) == ""
        assert A.feed_gap("2026-11-27T00:00:00Z", "2026-11-26T06:47+00:00", 49) == ""

def trigger_checks():
    """The first line of the summary says how the collection ran."""
    when = datetime(2026, 11, 27, 6, 49)
    assert A.collection_line({"GITHUB_EVENT_NAME": "workflow_dispatch"}, when) == \
        "collected 2026-11-27 06:49 Europe/London, trigger manual (Run workflow)"
    assert A.collection_line({}, when).endswith("trigger local run, not GitHub Actions")
    assert A.collection_line({"GITHUB_EVENT_NAME": "push"}, when).endswith("trigger other (push)")


def workflow_checks():
    """The workflow runs by hand only, commits nothing, keeps the state in the cache, runs every check first."""
    wf = (HERE.parent / ".github" / "workflows" / "collect.yml").read_text()
    on = wf[wf.index("\non:"):wf.index("\npermissions:")]
    assert "workflow_dispatch:" in on and "push:" not in on and "schedule:" not in on, on
    assert "contents: write" not in wf and "contents: read" in wf, wf
    assert "git commit" not in wf and "git push" not in wf, wf
    assert "actions/cache/restore@" in wf and "actions/cache/save@" in wf and "actions/upload-artifact@" in wf, wf
    assert "data/seen.json" in wf and "data/employers_state.json" in wf, wf
    for test in ("test_collect.py", "test_collect_api.py", "test_state_store.py"):
        assert f"python3 scripts/{test}" in wf, test
    assert wf.index("- name: Checks") < wf.index("- name: Collect\n"), "checks run before the collection"
    # the search comes from repository variables, written after the checks and before the collection
    assert wf.index("- name: Checks") < wf.index("- name: Your search settings") < wf.index("- name: Collect\n"), wf
    for var, name in (("COLLECTOR_SETTINGS", "collector_settings.yaml"), ("SEARCH_SOURCES", "search_sources.md"),
                      ("EMPLOYERS_CSV", "employers.csv"), ("CHECK_LINKS", "check_links.txt"), ("EXCLUDE", "exclude.txt")):
        assert "${{ vars.%s }}" % var in wf and f"write {name} \"${var}\"" in wf, var
    # every test suite also runs on each push and pull request, with no keys
    ci = (HERE.parent / ".github" / "workflows" / "tests.yml").read_text()
    assert "push:" in ci and "pull_request:" in ci and "secrets." not in ci, ci
    for test in sorted(x.name for x in HERE.glob("test_*.py")):
        assert f"python3 scripts/{test}" in ci, f"{test} is not in tests.yml"


def settings_checks():
    """collector_settings.yaml over the example; the .example fallbacks of the other settings files."""
    with tempfile.TemporaryDirectory() as tmp:
        root = example_checkout(tmp, own=False)
        s = CS.load(root)
        assert s.source.endswith("collector_settings.example.yaml") and s.posting_age_days == 14, s.source
        # the example holds nobody's roles, places or levels, so a collection is not ready yet
        assert not (s.role_words or s.role_subject_words or s.places or s.near_places or s.level_words
                    or s.junior_words or s.work_words), s
        assert any("role_words" in m for m in CS.missing(s)), CS.missing(s)
        # an own file changes only the keys it sets
        (root / "settings" / "collector_settings.yaml").write_text(
            "# own settings\nposting_age_days: 7   # one week\ncourse_providers: riverside academy, acme training\n")
        s = CS.use(root)
        assert s.source.endswith("collector_settings.yaml") and s.posting_age_days == 7, s.source
        assert s.weekly_day == "Monday" and s.same_text == 0.8 and s.course_providers == {"riverside academy",
                                                                                         "acme training"}, s
        assert E.is_agency("Riverside Academy") and E.is_course_provider("Acme Training")
        assert not E.is_course_provider("Riverside Analytics")
        # a typo is an error, not a silent default
        (root / "settings" / "collector_settings.yaml").write_text("posting_age: 7\n")
        try:
            CS.load(root)
            raise AssertionError("an unknown key was accepted")
        except ValueError as e:
            assert "unknown settings posting_age" in str(e), e
        (root / "settings" / "collector_settings.yaml").write_text("posting_age_days: soon\n")
        try:
            CS.load(root)
            raise AssertionError("a word was accepted as a number")
        except ValueError as e:
            assert "posting_age_days" in str(e), e
        # without the example nothing loads: it defines every key
        (root / "settings" / "collector_settings.example.yaml").unlink()
        try:
            CS.load(root)
            raise AssertionError("loaded without the example")
        except FileNotFoundError:
            pass
        # word lists: whole words, any case, "*" for any letters, spaces for any whitespace
        assert CS.word_regex([]) == r"(?!x)x"
        import re
        rx = CS.word_regex(["recruit*", "head of"])
        assert re.search(rx, "abc recruitment") and re.search(rx, "Head  of Data", re.I) and not re.search(rx, "headof")

    with tempfile.TemporaryDirectory() as tmp:
        root = example_checkout(tmp)
        CS.use(root)
        repo = HERE.parent / "settings"
        # employers: the example until there is a list; changes go to employers.csv, never to the example
        shutil.copy(repo / "employers.example.csv", root / "settings")
        rows = E.load(root)
        assert rows == [], rows   # the example names no employers: the list is the person's
        assert "added_from" not in (repo / "employers.example.csv").read_text()
        E.add(rows, "Acme", "Junior Data Engineer", ["https://jobs.lever.co/acme/x"], date(2026, 11, 26))
        E.save(root, rows)
        assert (root / "settings" / "employers.csv").exists()
        assert (root / "settings" / "employers.example.csv").read_text() == (repo / "employers.example.csv").read_text()
        assert [r["name"] for r in E.load(root)][-1] == "Acme"
        # check links: the example has comments only
        shutil.copy(repo / "check_links.example.txt", root / "settings")
        assert A.check_links(root) == []
        (root / "settings" / "check_links.txt").write_text("https://jobs.lever.co/acme/1  # watch\n#x\n")
        assert A.check_links(root) == ["https://jobs.lever.co/acme/1"]

    # setup: the repository's examples alone are not a search; the collection stops and says why
    with tempfile.TemporaryDirectory() as tmp:
        root = example_checkout(tmp, own=False)
        for name in ("search_sources.example.md", "employers.example.csv", "check_links.example.txt"):
            shutil.copy(HERE.parent / "settings" / name, root / "settings")
        assert not A.api_queries(root, DAY1), "the example runs a query"
        problems = A.setup_problems(root, CS.use(root), E.load(root))
        assert any("role_words" in m for m in problems) and any("nothing to search" in m for m in problems), problems
        try:
            A.collect(root, DAY1, Path(tmp) / "data", {}, fetch=lambda *a, **k: (_ for _ in ()).throw(AssertionError("fetched")))
            raise AssertionError("collected with the bare examples")
        except SystemExit as e:
            assert "COLLECTOR_SETTINGS" in str(e) and "SEARCH_SOURCES" in str(e), e
        # a running Reed row without a query is a setup problem
        (root / "settings" / "collector_settings.yaml").write_text("role_words: developer\n")
        (root / "settings" / "search_sources.md").write_text(
            "## A. API sources\n\n| ID | Source | Set | Query | Where |\n|---|---|---|---|---|\n"
            "| A1 | Reed | daily |  | UK |\n| A2 | Adzuna | daily | `junior developer` | UK |\n")
        problems = A.setup_problems(root, CS.use(root), [])
        assert problems == ["search_sources.md row A1 (reed) runs but has no query"], problems
        # role words alone, with no subject words, decide the role; work words fall back to them
        import re
        s = CS.use(root)
        assert re.search(s.role_re, "Junior Developer", re.I) and not re.search(s.role_re, "Office Manager", re.I)
        assert E.is_role_work("Graduate Developer") and not E.is_role_work("Office Manager")


def salary_checks():
    """salary_min and salary_max: optional; a stated yearly salary outside them removes the vacancy."""
    sr = A.salary_range
    assert sr("35000-40000") == (35000, 40000)                        # Reed and Adzuna search results
    assert sr("£35,000 - £40,000 per annum") == (35000, 40000)        # Reed details
    assert sr("£35,000 - £40,000 per year") == (35000, 40000)         # dataengineeringjobs
    assert sr("£35K – £42K • Offers Equity") == (35000, 42000)        # Ashby
    assert sr("£30-35k") == (30000, 35000)                            # one k for both ends
    assert sr("£45,000 + 10% bonus") == (45000, 45000)                # a percentage is not an amount
    assert sr("Up to £50,000") == (None, 50000) and sr("From £40,000") == (40000, None)
    # nothing to compare: kept whatever the settings
    for text in ("", None, "Competitive", "450-500", "£450 - £500 per day", "£25 per hour", "£3,000 a month",
                 "£400/day", "30000-40000 (estimated by Adzuna)"):
        assert sr(text) is None, text

    with tempfile.TemporaryDirectory() as tmp:
        root = example_checkout(tmp)
        own = root / "settings" / "collector_settings.yaml"
        # left empty (the example): off
        s = CS.use(root)
        assert s.salary_min is None and s.salary_max is None, s
        assert A.salary_reason("10000-12000") == "" and A.salary_reason("200000-250000") == ""
        # set: "30,000" reads as a number; only one of the two may be set
        own.write_text(OWN_SETTINGS + "salary_min: 30,000\nsalary_max:\n")
        s = CS.use(root)
        assert (s.salary_min, s.salary_max) == (30000, None), s
        assert A.salary_reason("200000-250000") == ""
        own.write_text(OWN_SETTINGS + "salary_min: 30000\nsalary_max: 60000\n")
        CS.use(root)
        # removed only when all of the stated salary is outside: a range that reaches in is kept
        assert A.salary_reason("20000-25000") == "salary below salary_min"
        assert A.salary_reason("25000-32000") == ""
        assert A.salary_reason("£65K – £80K") == "salary above salary_max"
        assert A.salary_reason("£55,000 - £70,000 per annum") == ""
        assert A.salary_reason("Up to £28,000") == "salary below salary_min"
        assert A.salary_reason("Up to £90,000") == ""                  # its low end is not stated
        assert A.salary_reason("£300 - £400 per day") == "" and A.salary_reason("") == ""
        # the reason reaches the summary like any other removal
        v = {"key": "reed:1", "title": "Junior Data Engineer", "company": "Acme", "link": "https://example.com/1",
             "posted": "2026-11-25", "snippet": "", "salary": "20000-25000"}
        assert A.removal_reason(v, DAY1, 14, []) == "salary below salary_min"
        assert A.removal_reason(v | {"salary": ""}, DAY1, 14, []) == ""
        # wrong values stop the run
        for bad, said in (("salary_min: plenty\n", "salary_min"), ("salary_max: 30k\n", "salary_max"),
                          ("salary_min: 60000\nsalary_max: 30000\n", "above salary_max")):
            own.write_text(OWN_SETTINGS + bad)
            try:
                CS.load(root)
                raise AssertionError(f"accepted {bad!r}")
            except ValueError as e:
                assert said in str(e), e


def same_day_rerun_checks():
    """Idempotence: running the collection again on the same day, with the same feeds, writes the same
    vacancies, descriptions and seen state, with no duplicates. The only change is that employers the
    first run added are polled by the second; a third run changes nothing at all."""
    env = {"REED_API_KEY": "RK", "ADZUNA_APP_ID": "ID", "ADZUNA_APP_KEY": "KEY"}
    now = datetime(2026, 11, 26, 6, 47, tzinfo=ZoneInfo("Europe/London"))
    with tempfile.TemporaryDirectory() as tmp:
        root, data = make_checkout(tmp), Path(tmp) / "data"
        employers_csv = root / "settings" / "employers.csv"

        def snapshot():
            files = {p.name: p.read_text() for p in sorted(data.iterdir())}
            files["employers.csv"] = employers_csv.read_text()
            return files

        A.collect(root, DAY1, data, env, fetch=FakeNet(), now=now)
        first = snapshot()
        cands = read(data / "candidates_2026-11-26.jsonl")
        keys = [k for c in cands for k in c["keys"]]
        assert cands and len(keys) == len(set(keys)), "a vacancy listed twice in one run"
        added = [r for r in E.load(root) if r["added_on"] == "2026-11-26"]
        assert added, "the fixture should add an employer on the first run"

        A.collect(root, DAY1, data, env, fetch=FakeNet(), now=now)
        second = snapshot()
        assert sorted(first) == sorted(second), (sorted(first), sorted(second))
        for name in ("candidates_2026-11-26.jsonl", "descriptions_2026-11-26.jsonl", "seen.json", "employers.csv"):
            assert first[name] == second[name], f"{name} changed on a same-day rerun"
        # still new today, not carried from today; numbered 1..n once
        again = read(data / "candidates_2026-11-26.jsonl")
        assert not any(c["carried_from"] for c in again), again
        assert [c["n"] for c in again] == list(range(1, len(again) + 1))
        # employer state: only the employers added by the first run, now polled
        s1, s2 = json.loads(first["employers_state.json"]), json.loads(second["employers_state.json"])
        changed = {k for k in set(s1) | set(s2) if s1.get(k) != s2.get(k)}
        assert changed == {f"{r['ats']}:{r['slug']}" for r in added}, changed

        A.collect(root, DAY1, data, env, fetch=FakeNet(), now=now)
        assert snapshot() == second, "a third run on the same day changed something"


def employers_checks():
    with tempfile.TemporaryDirectory() as tmp:
        CS.use(example_checkout(tmp))
    det = E.detect_ats
    assert det("https://job-boards.eu.greenhouse.io/examplecorp/jobs/4000000001") == ("greenhouse", "examplecorp")
    assert det("https://jobs.eu.lever.co/fabrikam/00000000-0000-4000-8000-000000000001") == ("lever-eu", "fabrikam")
    assert det("https://jobs.lever.co/vandelay/e845b207") == ("lever", "vandelay")
    assert det("https://jobs.ashbyhq.com/globex/39f3c25d?source=x") == ("ashby", "globex")
    assert det("https://contoso.pinpointhq.com/postings/04a36fd1") == ("pinpoint", "contoso")
    assert det("https://apply.workable.com/acme-data/j/2578B76EC8") == ("workable", "acme-data")
    assert det("https://apply.workable.com/j/2578B76EC8") is None           # no account in the link
    assert det("https://jobs.workable.com/view/58484111") is None
    assert det("https://jobs.smartrecruiters.com/Initech1/744000000000001-data-engineer") == \
        ("smartrecruiters", "initech1")
    assert det("https://umbrella.teamtailor.com/jobs/1000002-junior-data-engineer") == ("teamtailor", "umbrella")
    assert det("https://careers.hooli.example/jobs/1000003-data-engineering-academy") == \
        ("teamtailor", "careers.hooli.example")
    assert det("https://examplebank.wd3.myworkdayjobs.com/en-US/External/job/x") == \
        ("workday", "examplebank.wd3.myworkdayjobs.com/en-US/External")
    assert det("https://careers-examplecorp.icims.com/jobs/2905/job") == ("icims", "careers-examplecorp.icims.com")
    assert det("https://www.linkedin.com/jobs/view/4000000099/") is None
    assert E.status_for("workday") == "manual" and E.status_for("teamtailor") == "active"

    rows = []
    today = date(2026, 11, 26)
    # the rule: data work in the title, not an agency or course provider, a known ATS
    assert E.add(rows, "Northwind Recruitment", "Junior Data Engineer", ["https://jobs.lever.co/nw/x"], today) is None
    assert E.add(rows, "Talent Bridge Ltd", "Data Engineer", ["https://jobs.lever.co/tb/x"], today) is None
    assert E.add(rows, "Acme", "Office Manager", ["https://jobs.lever.co/acme/x"], today) is None
    assert E.add(rows, "Acme", "Senior Data Engineer", ["https://jobs.lever.co/acme/x"], today) is None
    assert E.add(rows, "Acme", "Junior BI Developer", ["https://www.linkedin.com/jobs/view/1"], today) is None
    new = E.add(rows, "Acme Ltd.", "Junior BI Developer", ["https://www.linkedin.com/jobs/view/1",
                                                           "https://acme.wd3.myworkdayjobs.com/Ext/job/1"], today)
    assert new["status"] == "manual" and new["name"] == "Acme Ltd" and new["slug"] == "acme.wd3.myworkdayjobs.com/Ext", new
    assert E.add(rows, "Acme", "Data Engineer", ["https://acme.wd3.myworkdayjobs.com/Ext/job/2"], today) is None
    # inactive after inactive_days without a non-senior data posting, from added_on when there is none
    r = {"status": "active", "added_on": "2026-08-01"}
    assert E.update_status(r, "", today) and r["status"] == "inactive"
    r = {"status": "active", "added_on": "2026-08-01"}
    assert not E.update_status(r, "2026-11-01", today) and r["status"] == "active"
    r = {"status": "manual", "added_on": "2026-01-01"}
    assert not E.update_status(r, "", today) and r["status"] == "manual"
    # the offline command for candidates of the clean step
    with tempfile.TemporaryDirectory() as tmp:
        root = example_checkout(tmp)
        cands = Path(tmp) / "candidates.jsonl"
        cands.write_text(json.dumps({"title": "Junior Data Engineer", "company": "Globex",
                                     "link": "https://www.linkedin.com/jobs/view/9",
                                     "also": ["https://job-boards.greenhouse.io/globex/jobs/1000004"]}) + "\n")
        E.main([str(root), "--add-from", str(cands), "--today", "2026-11-26"])
        assert E.load(root) == [{"name": "Globex", "ats": "greenhouse", "slug": "globex", "added": "auto",
                                 "added_on": "2026-11-26", "status": "active"}]

        # vacancies without an ATS link are listed for a look-up; agencies, known employers and
        # non-data titles are not
        lk = [{"title": "Data Engineer (FTC)", "company": "Initech",
               "link": "https://linkedin.com/jobs/view/4000000201", "also": []},
              {"title": "Data Engineer (FTC)", "company": "Initech Ltd",
               "link": "https://linkedin.com/jobs/view/4000000202", "also": []},
              {"title": "Data Engineer", "company": "Northwind Recruitment",
               "link": "https://linkedin.com/jobs/view/4000000203", "also": []},
              {"title": "Junior Data Engineer", "company": "Globex Ltd",
               "link": "https://linkedin.com/jobs/view/4000000204", "also": []},
              {"title": "Office Manager", "company": "Acme", "link": "https://linkedin.com/jobs/view/4000000205"}]
        assert E.without_ats(E.load(root), lk) == ["Initech: Data Engineer (FTC)"], E.without_ats(E.load(root), lk)
        cands.write_text("".join(json.dumps(x) + "\n" for x in lk))
        import io, contextlib
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            E.main([str(root), "--add-from", str(cands), "--today", "2026-11-27"])
        assert "no ATS link, look up the careers page (1):\n  Initech: Data Engineer (FTC)" in buf.getvalue(), \
            buf.getvalue()
        # one employer from its careers page: a known ATS, or "other" kept as manual
        E.main([str(root), "--add", "Initech", "https://careers.initech.example/vacancies",
                "--title", "Data Engineer (FTC)", "--today", "2026-11-27"])
        initech = {r["name"]: r for r in E.load(root)}["Initech"]
        assert initech == {"name": "Initech", "ats": "other", "slug": "careers.initech.example/vacancies",
                           "added": "auto", "added_on": "2026-11-27", "status": "manual"}, initech
        rows = E.load(root)
        assert E.add_by_link(rows, "Umbrella", "https://job-boards.greenhouse.io/umbrellacorp",
                             date(2026, 11, 27))[0]["status"] == "active"
        assert E.add_by_link(rows, "Umbrella", "https://job-boards.greenhouse.io/umbrellacorp/jobs/1",
                             date(2026, 11, 27)) == (None, "already in the list")
        assert E.add_by_link(rows, "Northwind Recruitment", "https://www.northwindrecruitment.co.uk/jobs",
                             date(2026, 11, 27)) == (None, "agency or course provider")
        assert E.add_by_link(rows, "Acme", "https://jobs.lever.co/acme", date(2026, 11, 27),
                             title="Office Manager") == (None, "not your work")
        assert E.same_name("Globex Ltd", "Globex") and not E.same_name("Globex", "Glob")


if __name__ == "__main__":
    main()
