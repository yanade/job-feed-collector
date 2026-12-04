"""Checks for collect.py on a small invented run, with the example settings.
Usage: python3 scripts/test_collect.py"""

import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
TODAY = "2026-11-23"

RAW = [
    # 1 kept: ATS, permanent
    {"query_id": "Q1", "job_title": "Data Engineer", "company": "Acme Data", "location": "Bristol",
     "link": "https://apply.workable.com/acme-data/j/AB12CD34EF/", "posting_date": "2026-11-20",
     "snippet": "Hybrid. Permanent. Help our clients deploy and maintain data pipelines in a production-safe manner."},
    # 2 kept: same employer, a different vacancy (other title, contract)
    {"query_id": "Q1", "job_title": "Data Engineer (Contract)", "company": "Acme Data", "location": "Bristol",
     "link": "https://apply.workable.com/acme-data/j/CD34EF56AB/", "posting_date": "2026-11-21",
     "snippet": "Data Engineer, 3 months, Bristol/Hybrid. Contract role on a client data platform."},
    # 3 removed: level in the title
    {"query_id": "Q1", "job_title": "Senior Data Engineer", "company": "Hollow Digital", "location": "Bristol",
     "link": "https://www.jobs.service.gov.uk/jobs/0000aaaa1111bbbb2222cccc", "posting_date": "unknown",
     "snippet": "Lead the production of user-centred data software."},
    # 4 kept: "senior" only in the snippet; tracking parameter in the link
    {"query_id": "Q4", "job_title": "Junior Data Engineer", "company": "University of Riverton",
     "location": "Bristol", "link": "https://www.jobs.ac.uk/job/ABC123/junior-data-engineer?utm_source=x",
     "posting_date": "3 days ago",
     "snippet": "Hybrid. Working alongside senior engineers to build research data assets. Job Ref: 3126"},
    # 5 duplicate of 4 by link
    {"query_id": "Q10", "job_title": "Junior Data Engineer", "company": "University of Riverton",
     "location": "Bristol", "link": "https://jobs.ac.uk/job/ABC123/junior-data-engineer/",
     "posting_date": "unknown", "snippet": "Junior Data Engineer, School of Medicine."},
    # 6 removed: too old
    {"query_id": "Q11", "job_title": "Data Engineer", "company": "Riverton Charity", "location": "London",
     "link": "https://www.charityjob.co.uk/jobs/riverton-charity/data-engineer/1000001",
     "posting_date": "08 June 2026", "snippet": "London hybrid, permanent."},
    # 7 removed: paid course
    {"query_id": "Q7", "job_title": "Trainee Data Engineer", "company": "Some Academy", "location": "Remote",
     "link": "https://www.reed.co.uk/jobs/trainee-data-engineer/55500001",
     "posting_date": "today", "snippet": "No experience needed. Job guarantee after our course fee is paid."},
    # 8 duplicate of 1: agency copy with a near-identical text, ATS link kept
    {"query_id": "Q18", "job_title": "Data Engineer", "company": "unknown", "location": "Bristol, UK",
     "link": "https://www.northwindrecruitment.co.uk/jobs/data-engineer-bristol-123", "posting_date": "unknown",
     "snippet": "Hybrid. Permanent. Help our clients deploy and maintain data pipelines in a production safe way."},
    # 9 removed: its link is in exclude.txt
    {"query_id": "Q1", "job_title": "Junior Analytics Engineer", "company": "Initrode", "location": "Reading",
     "link": "https://careers.initrode.example/vacancy/221/Junior-Analytics-Engineer/",
     "posting_date": "unknown", "snippet": "Remote, once a month on site."},
    # 10 removed: its LinkedIn job ID is in exclude.txt
    {"query_id": "Q4", "job_title": "Associate Data Engineer", "company": "Globex Gaming",
     "location": "Bristol", "link": "https://uk.linkedin.com/jobs/view/associate-data-engineer-at-globex-4100000001",
     "posting_date": "1 week ago", "snippet": "Bristol, hybrid."},
    # 11 removed: a statistics page of a site under "Not used" (its /jv/ advert pages are kept)
    {"query_id": "OPEN", "job_title": "Junior Data Engineer - Bristol Based", "company": "Northwind Recruitment",
     "location": "Bristol, England",
     "link": "https://www.itjobswatch.co.uk/find/Junior-Data-Engineer-jobs-in-Bristol",
     "posting_date": "unknown", "snippet": ""},
    # 12 and 13: one agency advert, two spellings of one city -> one candidate
    {"query_id": "Q5", "job_title": "Data Engineer", "company": "Northwind Recruitment", "location": "Birmingham, UK",
     "link": "https://www.cwjobs.co.uk/job/data-engineer/northwind-recruitment-job105", "posting_date": "unknown",
     "snippet": "Our client in Birmingham is looking for a Data Engineer to join a growing team working with Azure and SQL."},
    {"query_id": "Q7", "job_title": "Data Engineer", "company": "Northwind Recruitment",
     "location": "Birmingham, England, UK",
     "link": "https://www.reed.co.uk/jobs/data-engineer/56000002", "posting_date": "unknown",
     "snippet": "Our client in Birmingham is looking for a Data Engineer to join a growing team working with Azure and SQL."},
    # 14 kept: a code from the link in the title is removed
    {"query_id": "OPEN", "job_title": "junior data engineer 1234abcd 0000 4000 8000 00000000abcd",
     "company": "unknown", "location": "unknown",
     "link": "https://www.flexjobs.com/publicjobs/junior-data-engineer-1234abcd-0000-4000-8000-00000000abcd",
     "posting_date": "unknown", "snippet": ""},
    # 15 kept: an IT Jobs Watch advert page (/jv/)
    {"query_id": "Q13", "job_title": "Jr Data Engineer", "company": "Orchard Insurance", "location": "Birmingham, UK",
     "link": "https://www.itjobswatch.co.uk/jv/Orchard-Insurance/Jr-Data-Engineer-Job-Birmingham-UK-0abc12",
     "posting_date": "unknown", "snippet": "Insurance company in Birmingham. 5 days on site. 30,000 per year."},
    # 16 kept: junior, London, ATS: read after the near-place juniors, before the unknown place
    {"query_id": "Q2", "job_title": "Junior Data Engineer", "company": "Vandelay", "location": "London",
     "link": "https://jobs.lever.co/vandelay/00000000-0000-4000-8000-000000000016", "posting_date": "2026-11-22",
     "snippet": "Hybrid. SQL, Python, GitHub."},
    # 17 removed: a "Not used" list page whose link carries a port
    {"query_id": "Q1", "job_title": "Data Engineer jobs in the West", "company": "IT Jobs Watch", "location": "UK",
     "link": "https://www.itjobswatch.co.uk:443/find/Data-Engineer-jobs-in-the-West",
     "posting_date": "unknown", "snippet": ""},
    # 18 removed: an Indeed list page (path entry in "Not used")
    {"query_id": "L1", "job_title": "Junior Data Engineer jobs", "company": "Indeed", "location": "UK",
     "link": "https://uk.indeed.com/q-junior-data-engineer-jobs.html", "posting_date": "unknown", "snippet": ""},
    # 19 and 20: one LinkedIn vacancy in two link forms (/comm/ from an alert email, plain) -> one candidate
    {"query_id": "M1", "job_title": "Data Engineer (FTC)", "company": "Initech", "location": "Bristol",
     "link": "https://www.linkedin.com/comm/jobs/view/4000000123/?trackingId=abc%3D%3D&refId=xyz&lipi=urn",
     "posting_date": "unknown", "snippet": "Fixed-term contract, Azure."},
    {"query_id": "M1", "job_title": "Data Engineer (FTC)", "company": "Initech", "location": "Bristol, UK",
     "link": "https://uk.linkedin.com/jobs/view/data-engineer-ftc-at-initech-4000000123",
     "posting_date": "unknown", "snippet": "Another alert text."},
    # 21 removed: the excluded LinkedIn ID again, in the alert link form
    {"query_id": "M1", "job_title": "Associate Data Engineer", "company": "Globex Gaming", "location": "Bristol",
     "link": "https://www.linkedin.com/comm/jobs/view/4100000001/?trackingId=q", "posting_date": "unknown",
     "snippet": "Bristol, hybrid."},
]

EXCLUDE = """# vacancies not to list again: a link or a vacancy ID per line
https://careers.initrode.example/vacancy/221/Junior-Analytics-Engineer   # by link, any form of it
4100000001
"""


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

def make_checkout(tmp, exclude=True):
    """A checkout with the example settings, the example search sources and the test person's settings."""
    root = Path(tmp) / "checkout"
    (root / "settings").mkdir(parents=True)
    for name in ("collector_settings.example.yaml", "search_sources.example.md"):
        shutil.copy(REPO / "settings" / name, root / "settings")
    (root / "settings" / "collector_settings.yaml").write_text(OWN_SETTINGS)
    if exclude:
        (root / "settings" / "exclude.txt").write_text(EXCLUDE)
    return root


def run(root, out):
    r = subprocess.run([sys.executable, str(HERE / "collect.py"), str(root), str(out), "--today", TODAY],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    return r.stdout


def main():
    with tempfile.TemporaryDirectory() as tmp:
        root, out = make_checkout(tmp), Path(tmp) / "out"
        out.mkdir()
        (out / "search_raw.jsonl").write_text("\n".join(json.dumps(x) for x in RAW) + "\n")
        stdout = run(root, out)
        print(stdout.strip())

        removed = [json.loads(l) for l in (out / "removed.jsonl").read_text().splitlines()]
        reasons = sorted(x["reason"] for x in removed)
        assert reasons == ["duplicate", "duplicate", "duplicate", "duplicate", "excluded", "excluded", "excluded",
                           "level in title", "older than 14 days", "paid course",
                           "site not used", "site not used", "site not used"], reasons
        cands = [json.loads(l) for l in (out / "candidates.jsonl").read_text().splitlines()]
        got = [(c["title"], c["company"]) for c in cands]
        assert got == [("Junior Data Engineer", "University of Riverton"),  # junior, a near place
                       ("Jr Data Engineer", "Orchard Insurance"),            # junior ("Jr"), Birmingham, job board
                       ("Junior Data Engineer", "Vandelay"),                  # junior, London, ATS
                       ("Junior data engineer", "unknown"),                  # junior, place unknown; code removed
                       ("Data Engineer (Contract)", "Acme Data"),            # then ATS, newest first
                       ("Data Engineer", "Acme Data"),
                       ("Data Engineer (FTC)", "Initech"),                   # job board, unknown date
                       ("Data Engineer", "Northwind Recruitment")], got      # agency last
        acme = next(c for c in cands if c["link"].endswith("AB12CD34EF/"))
        assert acme["also"] == ["https://www.northwindrecruitment.co.uk/jobs/data-engineer-bristol-123"], acme
        # every query that found a vacancy is kept, whichever copy was kept
        assert acme["queries"] == ["Q1", "Q18"], acme
        assert cands[0]["queries"] == ["Q4", "Q10"], cands[0]
        assert "raw file" in stdout and "kept by query" in stdout and "exclude.txt" not in stdout, stdout
        agency = cands[-1]
        assert len(agency["also"]) == 1 and agency["link_type"] == "agency", agency   # an agency by its name
        assert agency["queries"] == ["Q5", "Q7"], agency
        assert cands[3]["link_type"] == "employer page or other", cands[3]
        # LinkedIn: two link forms of one vacancy merged; the link written in its short form
        initech = next(c for c in cands if c["company"] == "Initech")
        assert initech["link"] == "https://linkedin.com/jobs/view/4000000123", initech
        assert initech["also"] == [] and initech["queries"] == ["M1"], initech
        assert all("note" not in c for c in cands), cands[0]

    # without exclude.txt nothing is excluded, and the counts say the check did not run
    with tempfile.TemporaryDirectory() as tmp:
        root, out = make_checkout(tmp, exclude=False), Path(tmp) / "out"
        out.mkdir()
        (out / "search_raw.jsonl").write_text("\n".join(json.dumps(x) for x in RAW) + "\n")
        stdout = run(root, out)
        assert "no settings/exclude.txt, not checked" in stdout and "excluded" not in stdout, stdout
        assert len((out / "candidates.jsonl").read_text().splitlines()) == 10

    sys.path.insert(0, str(HERE))
    import collect as C
    import collector_settings as CS
    with tempfile.TemporaryDirectory() as tmp:
        CS.use(make_checkout(tmp, exclude=False))   # the test settings, whatever is in settings/
    # place tiers: the near places of the test settings (Bristol, Birmingham) and remote, the rest of the UK, abroad
    tiers = {"Madrid (remote)": 2, "London (remote)": 0, "Remote, UK": 0, "Remote": 0, "New York": 2,
             "Bristol, England, United Kingdom (hybrid)": 0, "Belfast, Northern Ireland": 1, "Dublin, Ireland": 2,
             "USA": 2, "ZZ999ZZ": 1, "London": 1, "unknown": 1, "Tennessee - Nashville (remote)": 2}
    for loc, tier in tiers.items():
        assert C.place_tier(loc) == tier, (loc, C.place_tier(loc))
    # exclude.txt matching: a full key, a reference, the last part of either, or any form of a link
    ex = {"links": {C.canon_url("https://www.example.com/job/1/?utm_source=x")}, "ids": {"reed:123", "abc-9"}}
    assert C.excluded(ex, [], ["reed:123"]) and C.excluded(ex, [], ["lever:acme:ABC-9"])
    assert C.excluded(ex, ["http://example.com/job/1"], [])
    assert not C.excluded(ex, ["https://example.com/job/2"], ["reed:124"]) and not C.excluded(None, ["x"], ["reed:123"])
    print("all checks passed")


if __name__ == "__main__":
    main()
