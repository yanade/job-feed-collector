"""Collector: vacancies from job APIs and employer ATS feeds.

Usage:
  python3 scripts/collect_api.py <checkout> [--today YYYY-MM-DD] [--data DIR]
  python3 scripts/collect_api.py <checkout> --describe RUN_DATE --n 3 7 [--data DIR]
      no collection: print the full descriptions of candidates 3 and 7 of that day

Runs in GitHub Actions (.github/workflows/collect.yml, started by hand) or
locally with the keys in .env.

Sources:
  - Reed Jobseeker API and Adzuna: the rows of section A in
    settings/search_sources.md (Set daily or weekly; weekly on weekly_day).
    Keys from the environment: REED_API_KEY, ADZUNA_APP_ID, ADZUNA_APP_KEY.
    A missing key skips that source and says so.
  - ATS feeds of the employers in settings/employers.csv (scripts/employers.py):
    greenhouse, lever, lever-eu, ashby, pinpoint, workable, smartrecruiters,
    teamtailor. Status active: every run; inactive: on the weekly day; manual:
    never.
  - dataengineeringjobs.co.uk: its public JSON feed (jobs.json, CC BY 4.0, the latest 50 active
    jobs, regenerated hourly), when section A has a daily row for it. No key.
  - Lever links in settings/check_links.txt: checked one by one every run.

Filters (shared with collect.py): your role in the title (role_* settings), no level word in the
title, posting age (job boards only; not for ATS feeds), sites under "Not used",
paid courses, vacancies listed in settings/exclude.txt, duplicates within the
day and across sources. Every new Lever posting, and every Lever posting that
left its board's list, is checked on its own (single-posting endpoint).

Settings: settings/collector_settings.yaml (scripts/collector_settings.py);
search_sources.md, employers.csv and check_links.txt fall back to their .example
files. The examples hold no roles, queries or employers: the person sets them in
their own files, or in GitHub Actions through repository variables (README). The
collection stops with a list of what is missing.

Employers: added to employers.csv from the collector's own candidates (Reed's
employer link) by the rule in employers.py; status active/inactive updated from
the last non-senior posting of your work (employers_state).

State: seen, one entry per vacancy key (source:id) with first_seen, last_seen
and status. last_seen equal to today and status "in feed" or "listed" means the
vacancy is in today's feed; "unlisted, check" and "closed" do not. Both states
are read and written only through scripts/state_store.py.
Output: data/candidates_<date>.jsonl (vacancies in today's feed first seen
today, and those carried from earlier days while they stay in the feed, within
the posting age), data/descriptions_<date>.jsonl and data/summary_<date>.txt
(one line per source: returned, kept; employers added or changed today).
The day's files are checked by output_check.py before the state is saved.
Tests in tests/test_collect_api.py.
"""

import argparse
import base64
import html
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import date, datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent))
import collect as C  # noqa: E402  (shared rules of the clean step)
import collector_settings as CS  # noqa: E402  (settings/collector_settings.yaml)
import employers as E  # noqa: E402  (the employer watch list)
import output_check as O  # noqa: E402  (data-quality check of the day's files)
import state_store as S  # noqa: E402  (seen and employers_state)

USER_AGENT = "job-collector/1.0"
TIMEOUT = 30
REED_PAGE = 100          # Reed's largest page
ADZUNA_PAGE = 50         # Adzuna's largest page
SMART_PAGE = 100
DEJ_FEED = "https://dataengineeringjobs.co.uk/jobs.json"   # documented at /feeds; poll at most once an hour
DEJ_FEED_SIZE = 50                      # the feed holds the latest 50 active jobs
DEJ_JUNIOR = {"junior"}                 # its level tags: junior, mid, senior, lead, director
DEJ_LOWER = {"senior", "lead", "director"}
POSTCODE = r"^[a-z]{1,2}\d[a-z\d]?\s*\d[a-z]{2}$"


# --------------------------------------------------------------------------
# network (replaced by a fake in the tests)

def http_get(url, headers=None):
    """(status, final url, body text). Never raises on an HTTP error status."""
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, **(headers or {})})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            return r.status, r.geturl(), r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, url, ""


class HTTPStatus(RuntimeError):
    def __init__(self, status):
        super().__init__(f"HTTP {status}")
        self.status = status


def get_text(fetch, url, headers=None):
    status, _, body = fetch(url, headers)
    if status != 200:
        raise HTTPStatus(status)
    return body


def get_json(fetch, url, headers=None):
    return json.loads(get_text(fetch, url, headers))


# --------------------------------------------------------------------------
# settings

def table_rows(text, heading):
    """Rows (dicts) of the first table under a markdown heading."""
    m = re.search(r"^#+ " + re.escape(heading) + r"[^\n]*$(.*?)(?=^#+ |\Z)", text, re.M | re.S)
    if not m:
        return []
    header, rows = None, []
    for line in m.group(1).splitlines():
        if not line.strip().startswith("|"):
            if header:
                break
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if header is None:
            header = cells
        elif not all(set(c) <= set("-: ") for c in cells):
            rows.append(dict(zip(header, cells)))
    return rows


def is_weekly_day(today):
    return today.strftime("%A").lower() == CS.current().weekly_day.strip().lower()


QUERY_SOURCES = {"reed", "adzuna"}   # sources that need a query in their row


def sources_text(checkout):
    """settings/search_sources.md, or its example; "" when neither exists."""
    path = CS.settings_file(checkout, "search_sources.md")
    return path.read_text() if path else ""


def api_rows(checkout):
    """Every row of section A, whatever its Set."""
    return [{"id": r["ID"], "source": r["Source"].lower(), "set": r.get("Set", "").lower(),
             "query": r.get("Query", "").strip("` "), "where": r.get("Where", "UK").strip()}
            for r in table_rows(sources_text(checkout), "A. API sources")]


def api_queries(checkout, today):
    """Section A rows of search_sources.md that run today."""
    weekly = is_weekly_day(today)
    return [{k: r[k] for k in ("id", "source", "query", "where")} for r in api_rows(checkout)
            if r["set"] == "daily" or (r["set"] == "weekly" and weekly)]


def setup_problems(checkout, cfg, employers):
    """What the person must still set before a collection; [] when ready."""
    out = list(CS.missing(cfg))
    rows = [r for r in api_rows(checkout) if r["set"] in ("daily", "weekly")]
    for r in rows:
        if r["source"] in QUERY_SOURCES and r["query"] in ("", "-"):
            out.append(f"search_sources.md row {r['id']} ({r['source']}) runs but has no query")
    if not rows and not employers and not check_links(checkout):
        out.append("nothing to search: no row of search_sources.md runs (Set daily or weekly), "
                   "and there are no employers or check links")
    return out


def places():
    """Named places for rows with Where = places (settings: places)."""
    return [p.title() for p in CS.current().places]


def polled_today(rows, today):
    weekly = is_weekly_day(today)
    return [r for r in rows if r["ats"] in E.FEED_ATS
            and (r["status"] == "active" or (r["status"] == "inactive" and weekly))]


def check_links(checkout):
    """settings/check_links.txt (or its example): Lever posting links, one per line, "#" for comments."""
    path = CS.settings_file(checkout, "check_links.txt")
    if path is None:
        return []
    lines = (re.split(r"(?:^|\s)#", l, maxsplit=1)[0].strip() for l in path.read_text().splitlines())
    return [l for l in lines if l]


# --------------------------------------------------------------------------
# sources: each returns a list of vacancy records

def text_of(s, limit=None):
    s = re.sub(r"<[^>]+>", " ", html.unescape(html.unescape(str(s or ""))))
    return C.norm(s)[:limit or CS.current().snippet_max]


def full_text(s):
    """The whole description as plain text, for judging the vacancy without opening its page."""
    return text_of(s, CS.current().description_max)


def iso_day(value):
    """'2026-11-25T10:00:00Z', '25/11/2026', an RFC 822 date or milliseconds -> 'YYYY-MM-DD'; else 'unknown'."""
    if value in (None, ""):
        return "unknown"
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(value / 1000, tz=timezone.utc).date().isoformat()
    v = str(value)
    m = re.match(r"(\d{4}-\d{2}-\d{2})", v)
    if m:
        return m.group(1)
    m = re.match(r"(\d{1,2})/(\d{1,2})/(\d{4})", v)
    if m:
        return date(int(m.group(3)), int(m.group(2)), int(m.group(1))).isoformat()
    try:
        return parsedate_to_datetime(v).date().isoformat()
    except (TypeError, ValueError):
        return "unknown"


def vacancy(source, vid, title, company, location, link, posted, snippet, query, **extra):
    return {"key": f"{source}:{vid}", "source": source, "title": C.clean_title(title),
            "company": C.norm(company) or "unknown", "location": C.norm(location) or "unknown",
            "link": C.norm(link), "posted": posted, "snippet": text_of(snippet),
            "query": query, **extra}


def reed_auth(key):
    return {"Authorization": "Basic " + base64.b64encode((key + ":").encode()).decode()}


def reed(fetch, q, key, max_age):
    wheres = [None] if q["where"].lower() == "uk" else q["places"]
    out = []
    for where in wheres:
        for page in range(CS.current().reed_max_pages):
            params = {"keywords": q["query"], "resultsToTake": REED_PAGE, "resultsToSkip": page * REED_PAGE}
            if where:
                params.update(locationName=where, distanceFromLocation=CS.current().place_radius_miles)
            d = get_json(fetch, "https://www.reed.co.uk/api/1.0/search?" + urllib.parse.urlencode(params),
                         reed_auth(key))
            rows = d.get("results") or []
            for j in rows:
                salary = "-".join(str(int(x)) for x in (j.get("minimumSalary"), j.get("maximumSalary")) if x)
                out.append(vacancy("reed", j["jobId"], j.get("jobTitle"), j.get("employerName"),
                                   j.get("locationName"), j.get("jobUrl"), iso_day(j.get("date")),
                                   j.get("jobDescription"), q["id"],
                                   expires=iso_day(j.get("expirationDate")), salary=salary))
            if len(rows) < REED_PAGE or (page + 1) * REED_PAGE >= (d.get("totalResults") or 0):
                break
    return out


def adzuna(fetch, q, app_id, app_key, max_age):
    wheres = [None] if q["where"].lower() == "uk" else q["places"]
    out = []
    for where in wheres:
        for page in range(1, CS.current().adzuna_max_pages + 1):
            params = {"app_id": app_id, "app_key": app_key, "what_phrase": q["query"],
                      "results_per_page": ADZUNA_PAGE, "max_days_old": max_age, "sort_by": "date",
                      "content-type": "application/json"}
            if where:
                params.update(where=where, distance=round(CS.current().place_radius_miles * 1.6))
            d = get_json(fetch, f"https://api.adzuna.com/v1/api/jobs/gb/search/{page}?"
                         + urllib.parse.urlencode(params))
            rows = d.get("results") or []
            for j in rows:
                salary = "-".join(str(int(x)) for x in (j.get("salary_min"), j.get("salary_max")) if x)
                if j.get("salary_is_predicted") in (1, "1") and salary:
                    salary += " (estimated by Adzuna)"
                out.append(vacancy("adzuna", j["id"], j.get("title"), (j.get("company") or {}).get("display_name"),
                                   (j.get("location") or {}).get("display_name"),
                                   # redirect_url carries the app_id (utm_source): never written to data/
                                   f"https://www.adzuna.co.uk/jobs/details/{j['id']}",
                                   iso_day(j.get("created")), j.get("description"), q["id"],
                                   salary=salary, contract=j.get("contract_type") or ""))
            if len(rows) < ADZUNA_PAGE:
                break
    return out


def lever_api_url(link):
    """The single-posting endpoint for a hosted Lever link, or None."""
    m = re.match(r"https?://jobs\.(eu\.)?lever\.co/([\w.-]+)/([\w-]{8,})", C.norm(link), re.I)
    if not m:
        return None
    host = "api.eu.lever.co" if m.group(1) else "api.lever.co"
    return f"https://{host}/v0/postings/{m.group(2)}/{m.group(3)}?mode=json"


def ats_board(fetch, emp):
    ats, slug, name = emp["ats"], emp["slug"], emp["name"]
    qid = f"ATS:{name}"
    out = []
    if ats == "greenhouse":
        d = get_json(fetch, f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true")
        for j in d.get("jobs", []):
            out.append(vacancy(f"greenhouse:{slug}", j["id"], j.get("title"), name,
                               (j.get("location") or {}).get("name"), j.get("absolute_url"),
                               iso_day(j.get("first_published") or j.get("updated_at")), j.get("content"), qid,
                               description=full_text(j.get("content"))))
    elif ats in ("lever", "lever-eu"):
        host = "api.eu.lever.co" if ats == "lever-eu" else "api.lever.co"
        for j in get_json(fetch, f"https://{host}/v0/postings/{slug}?mode=json"):
            cat = j.get("categories") or {}
            loc = cat.get("location") or ", ".join(cat.get("allLocations") or [])
            if j.get("workplaceType"):
                loc = f"{loc} ({j['workplaceType']})" if loc else j["workplaceType"]
            out.append(vacancy(f"lever:{slug}", j["id"], j.get("text"), name, loc, j.get("hostedUrl"),
                               iso_day(j.get("createdAt")), j.get("descriptionPlain") or j.get("description"),
                               qid, lever_api=f"https://{host}/v0/postings/{slug}/{j['id']}?mode=json",
                               description=full_text(" ".join(str(j.get(k) or "") for k in
                                                              ("descriptionPlain", "additionalPlain")))))
    elif ats == "ashby":
        d = get_json(fetch, f"https://api.ashbyhq.com/posting-api/job-board/{slug}?includeCompensation=true")
        for j in d.get("jobs", []):
            if j.get("isListed") is False:
                continue
            loc = j.get("location") or ""
            pattern = j.get("workplaceType") or ("Remote" if j.get("isRemote") else "")
            if pattern:
                loc = f"{loc} ({pattern.lower()})" if loc else pattern
            comp = j.get("compensation") or {}
            shown = j.get("shouldDisplayCompensationOnJobPostings", True)
            salary = (comp.get("compensationTierSummary") or "") if shown else ""
            out.append(vacancy(f"ashby:{slug}", j["id"], j.get("title"), name, loc, j.get("jobUrl"),
                               iso_day(j.get("publishedAt")), j.get("descriptionPlain") or j.get("descriptionHtml"),
                               qid, salary=salary, contract=j.get("employmentType") or "",
                               description=full_text(j.get("descriptionPlain") or j.get("descriptionHtml"))))
    elif ats == "pinpoint":
        d = get_json(fetch, f"https://{slug}.pinpointhq.com/postings.json")
        for j in d.get("data", []):
            loc = (j.get("location") or {}).get("name") or ""
            if j.get("workplace_type_text"):
                loc = f"{loc} ({j['workplace_type_text']})"
            # Pinpoint gives no posting date
            body = " ".join(str(j.get(k) or "") for k in
                            ("description", "key_responsibilities", "skills_knowledge_expertise", "benefits"))
            out.append(vacancy(f"pinpoint:{slug}", j["id"], j.get("title"), name, loc, j.get("url"),
                               "unknown", body, qid, expires=iso_day(j.get("deadline_at")),
                               description=full_text(body)))
    elif ats == "workable":
        # Not an officially documented API; redirects to apply.workable.com/api/v1/widget/accounts/<slug>.
        # One row per city: merged by shortcode.
        d = get_json(fetch, f"https://www.workable.com/api/accounts/{slug}?details=true")
        if not isinstance(d.get("jobs"), list):
            raise RuntimeError("unexpected response: no jobs list")
        by_code = {}
        for j in d["jobs"]:
            code = j.get("shortcode") or j.get("code")
            city = ", ".join(x for x in (j.get("city"), j.get("country")) if x)
            if code in by_code:
                if city and city not in by_code[code]["cities"]:
                    by_code[code]["cities"].append(city)
                continue
            by_code[code] = {"job": j, "cities": [city] if city else []}
        for code, x in by_code.items():
            j = x["job"]
            loc = "; ".join(x["cities"])
            if j.get("telecommuting"):
                loc = f"{loc} (remote)" if loc else "Remote"
            v = vacancy(f"workable:{slug}", code, j.get("title"), name, loc, j.get("url") or j.get("shortlink"),
                        iso_day(j.get("published_on")), j.get("description"), qid,
                        experience=C.norm(j.get("experience")), contract=j.get("employment_type") or "",
                        description=full_text(j.get("description")))
            v["unpublished"] = not j.get("published_on")   # kept only when published_on is set
            out.append(v)
    elif ats == "smartrecruiters":
        for page in range(CS.current().smartrecruiters_max_pages):
            d = get_json(fetch, f"https://api.smartrecruiters.com/v1/companies/{slug}/postings?"
                         + urllib.parse.urlencode({"limit": SMART_PAGE, "offset": page * SMART_PAGE}))
            rows = d.get("content") or []
            for j in rows:
                l = j.get("location") or {}
                loc = l.get("fullLocation") or ", ".join(x for x in (l.get("city"), l.get("country")) if x)
                if l.get("remote"):
                    loc = f"{loc} (remote)"
                elif l.get("hybrid"):
                    loc = f"{loc} (hybrid)"
                out.append(vacancy(f"smartrecruiters:{slug}", j["id"], j.get("name"), name, loc,
                                   f"https://jobs.smartrecruiters.com/{slug}/{j['id']}",
                                   iso_day(j.get("releasedDate")), "", qid))
            if len(rows) < SMART_PAGE or (page + 1) * SMART_PAGE >= (d.get("totalFound") or 0):
                break
    elif ats == "teamtailor":
        host = slug if "." in slug else f"{slug}.teamtailor.com"
        root = ET.fromstring(get_text(fetch, f"https://{host}/jobs.rss"))
        for it in root.iter("item"):
            def tx(tag):
                el = it.find(tag)
                return el.text.strip() if el is not None and el.text else ""
            city = next((e.text for e in it.iter() if e.tag.endswith("}city") and e.text), "")
            country = next((e.text for e in it.iter() if e.tag.endswith("}country") and e.text), "")
            loc = ", ".join(x.strip() for x in (city, country) if x and x.strip())
            if tx("remoteStatus") and tx("remoteStatus") != "none":
                loc = f"{loc} ({tx('remoteStatus')})" if loc else tx("remoteStatus")
            out.append(vacancy(f"teamtailor:{slug}", tx("guid") or tx("link"), tx("title"), name, loc, tx("link"),
                               iso_day(tx("pubDate")), tx("description"), qid, description=full_text(tx("description"))))
    for v in out:
        v["link_type"] = "ATS"
    return out


def lever_status(fetch, api_url, link):
    """'listed', 'unlisted, check' (hosted page live, API 404) or 'closed'."""
    status, _, _ = fetch(api_url, None)
    if status == 200:
        return "listed"
    if status != 404:
        return f"not checked (API {status})"
    page, final, _ = fetch(link, None)
    live = page == 200 and C.canon_url(final) == C.canon_url(link)
    return "unlisted, check" if live else "closed"


def page_title(fetch, link):
    """('Junior Data Engineer', 'Example Co') from '<title>Example Co - Junior Data Engineer</title>'."""
    status, _, body = fetch(link, None)
    m = re.search(r"<title>([^<]*)</title>", body or "", re.I)
    if status != 200 or not m:
        return "", ""
    company, _, title = html.unescape(m.group(1)).partition(" - ")
    return (C.norm(title), C.norm(company)) if title else (C.norm(company), "")


# --------------------------------------------------------------------------
# filters and duplicates

def dej_salary(base):
    v = (base or {}).get("value") or {}
    lo, hi = v.get("minValue"), v.get("maxValue")
    if not lo and not hi:
        return ""
    sign = {"GBP": "£", "EUR": "€", "USD": "$"}.get(base.get("currency"), (base.get("currency") or "") + " ")
    amount = " - ".join(f"{sign}{int(x):,}" for x in dict.fromkeys(x for x in (lo, hi) if x))
    unit = {"YEAR": "per year", "MONTH": "per month", "WEEK": "per week", "DAY": "per day", "HOUR": "per hour"}
    return f"{amount} {unit.get(v.get('unitText'), '')}".strip()


def dataengineeringjobs(fetch, q):
    """The public JSON feed of dataengineeringjobs.co.uk: (vacancies, oldest date_published, items).
    Each item carries a Schema.org JobPosting with the full description, so no page is opened."""
    d = get_json(fetch, DEJ_FEED)
    out, oldest = [], ""
    for it in d.get("items") or []:
        j = it.get("_jobposting") or {}
        tags = [C.low(t) for t in it.get("tags") or []]
        level = next((t for t in tags if t in DEJ_JUNIOR | {"mid"} | DEJ_LOWER), "")
        addr = ((j.get("jobLocation") or {}).get("address") or {}) if isinstance(j.get("jobLocation"), dict) else {}
        loc = C.norm(it.get("_location")) or ", ".join(x for x in (addr.get("addressLocality"),
                                                                     addr.get("addressRegion")) if x)
        if not loc and j.get("jobLocationType") == "TELECOMMUTE":
            loc = "Remote"
        for mode in ("remote", "hybrid"):
            if mode in tags and mode not in loc.lower():
                loc = f"{loc} ({mode})" if loc else mode.title()
                break
        months = (j.get("experienceRequirements") or {}).get("monthsOfExperience") \
            if isinstance(j.get("experienceRequirements"), dict) else None
        dur = j.get("jobDuration") or {}
        contract = ", ".join(x for x in (
            C.norm(str(j.get("employmentType") or "").replace("_", " ").lower()),
            "permanent" if "permanent" in tags else "",
            f"{dur['value']} months" if dur.get("value") and dur.get("unitCode") == "MON" else "") if x)
        slug = (j.get("identifier") or {}).get("value") or str(it.get("id") or "").rstrip("/").rsplit("/", 1)[-1]
        published = it.get("date_published") or j.get("datePosted") or ""
        if published and (not oldest or published < oldest):
            oldest = published
        out.append(vacancy("dataengineeringjobs", slug, j.get("title") or str(it.get("title", "")).split(" · ")[0],
                           (j.get("hiringOrganization") or {}).get("name") or it.get("_company"), loc,
                           it.get("url") or j.get("url"), iso_day(published), it.get("summary"), q["id"],
                           expires=iso_day(j.get("validThrough")), salary=dej_salary(j.get("baseSalary")),
                           contract=contract, level=level,
                           experience=", ".join(x for x in (level, f"{months} months" if months else "") if x),
                           description=full_text(j.get("description"))))
    return out, oldest, len(d.get("items") or [])


def feed_gap(oldest, last_read, items):
    """The feed holds the latest 50 jobs only: when it is full and its oldest is newer than the previous read,
    jobs posted between may have been pushed out unseen (weekends: the collection runs on weekdays)."""
    if not oldest or not last_read or items < DEJ_FEED_SIZE:
        return ""
    try:
        o = datetime.fromisoformat(oldest.replace("Z", "+00:00"))
        r = datetime.fromisoformat(last_read)
    except ValueError:
        return ""
    if o.tzinfo is None:
        o = o.replace(tzinfo=timezone.utc)
    if r.tzinfo is None:
        r = r.replace(tzinfo=timezone.utc)
    return (f"; warning: the feed holds the latest {DEJ_FEED_SIZE} only, its oldest is {o.strftime('%Y-%m-%d %H:%M')} UTC and "
            f"the last read was {r.astimezone(timezone.utc).strftime('%Y-%m-%d %H:%M')} UTC: jobs posted between "
            f"may be missed") if o > r else ""


# Workable's experience field: Director and Executive are removed like a level word in the title;
# Mid-Senior level (every level above Associate) is kept and read last; the junior ones read first
WORKABLE_REMOVED = {"director", "executive"}
WORKABLE_LOWER = {"mid-senior level"}
WORKABLE_JUNIOR = {"internship", "entry level", "associate"}


def salary_range(text):
    """The yearly salary an advert states, as (low, high); None when there is none to compare.

    Reads "35000-40000", "£35,000 - £40,000 per annum", "£35K – £42K". Not compared, so None: no
    salary, an estimate ("estimated by Adzuna"), a rate per hour, day, week or month, and figures under
    1,000 (a day or hour rate written as a bare number). "Up to £50,000" has no low end, "from £40,000"
    no high end."""
    t = (text or "").lower()
    if not t or "estimated" in t or re.search(r"\b(per|an?|/)\s*(hour|hr|day|week|month)\b|hourly|daily|weekly|monthly", t):
        return None
    t = re.sub(r"(\d+)\s*[-–]\s*£?\s*(\d+)\s*k\b", r"\1k - \2k", t)   # "30-35k": both in thousands
    amounts = []
    for num, k, pct in re.findall(r"(\d[\d,]*(?:\.\d+)?)\s*(k\b)?\s*(%)?", t):
        if pct:
            continue
        value = float(num.replace(",", "")) * (1000 if k else 1)
        if value >= 1000:
            amounts.append(int(value))
    if not amounts:
        return None
    low, high = min(amounts), max(amounts)
    if len(amounts) == 1 and re.search(r"\bup to\b", t):
        low = None
    if len(amounts) == 1 and re.search(r"\bfrom\b", t):
        high = None
    return low, high


def salary_reason(salary):
    """Why the salary removes a vacancy under salary_min / salary_max, or ""."""
    cfg = CS.current()
    stated = salary_range(salary)
    if stated is None:
        return ""
    low, high = stated
    if cfg.salary_min is not None and high is not None and high < cfg.salary_min:
        return "salary below salary_min"
    if cfg.salary_max is not None and low is not None and low > cfg.salary_max:
        return "salary above salary_max"
    return ""


def removal_reason(v, today, max_age, banned, exclude=None):
    title = v["title"]
    if not v["link"] or not title:
        return "no link or no title"
    if v.get("unpublished"):
        return "not published (Workable)"
    if not re.search(CS.current().role_re, title, re.I):
        return "not your role"
    if C.level_in(title):
        return "level in title"
    if C.low(v.get("experience")) in WORKABLE_REMOVED:
        return "level in experience (Workable)"
    if any(C.banned_match(v["link"], d) for d in banned):
        return "site not used"
    # posting age is for job boards, whose pages go stale; a vacancy listed on the employer's own ATS
    # is open whatever its date
    if (v.get("link_type") != "ATS" and v["posted"] != "unknown"
            and (today - date.fromisoformat(v["posted"])).days > max_age):
        return f"older than {max_age} days"
    if v.get("expires", "unknown") not in ("unknown", "") and date.fromisoformat(v["expires"]) < today:
        return "expired"
    if (E.is_course_provider(v["company"]) or re.search(r"job guarantee", title, re.I)
            or C.is_course(title, v["snippet"])):
        return "paid course"
    if salary_reason(v.get("salary")):
        return salary_reason(v.get("salary"))
    if C.excluded(exclude, [v["link"]], [v["key"]]):
        return "excluded"
    return ""


def place_of(location):
    p = C.place(location)
    p = re.sub(r"\s*\(.*\)$", "", p)
    return "" if (not C.known(p) or p in ("uk", "united kingdom", "remote") or re.match(POSTCODE, p)) else p


def same_vacancy(a, b):
    """One vacancy in two feeds (or posted twice): same title and company, and the text or the place agrees."""
    if C.title_key(a["title"]) != C.title_key(b["title"]):
        return False
    if not (C.known(a["company"]) and C.low(a["company"]) == C.low(b["company"])):
        return False
    if C.similarity(a["snippet"], b["snippet"]) >= CS.current().maybe_text:
        return True
    pa, pb = place_of(a["location"]), place_of(b["location"])
    return not pa or not pb or pa == pb


# dataengineeringjobs before Adzuna: its record has the full description, Adzuna's a snippet
SOURCE_RANK = {"ATS": 0, "reed": 1, "dataengineeringjobs": 2, "adzuna": 3}


def rank(v):
    return SOURCE_RANK["ATS"] if v.get("link_type") == "ATS" else SOURCE_RANK.get(v["source"], 4)


# --------------------------------------------------------------------------

TRIGGERS = {"workflow_dispatch": "manual (Run workflow)", "schedule": "schedule"}


def collection_line(env, now):
    """First line of the summary: when and how the collection ran."""
    event = env.get("GITHUB_EVENT_NAME", "")
    how = TRIGGERS.get(event, f"other ({event})" if event else "local run, not GitHub Actions")
    return f"collected {now.strftime('%Y-%m-%d %H:%M')} Europe/London, trigger {how}"


def collect(checkout, today, data_dir, env, fetch=http_get, now=None):
    now = now or datetime.now(ZoneInfo("Europe/London"))
    day = today.isoformat()
    cfg = CS.use(checkout)
    problems = setup_problems(checkout, cfg, E.load(checkout))
    if problems:
        raise SystemExit("the search is not set up yet:\n  - " + "\n  - ".join(problems)
                         + "\nSet these in settings/collector_settings.yaml and settings/search_sources.md "
                         "(local runs), or in the repository variables COLLECTOR_SETTINGS and SEARCH_SOURCES "
                         "(GitHub Actions); see the README.")
    max_age = cfg.posting_age_days
    banned = C.not_used_domains(checkout)
    exclude = C.load_exclude(checkout)
    named_places = places()
    seen = S.load_state("seen", data_dir)
    state = S.load_state("employers_state", data_dir)
    rows = E.load(checkout)
    summary, feed, employer_notes = [collection_line(env, now)], [], []
    polled_ok = set()   # sources whose feed was read today

    jobs = []
    for q in api_queries(checkout, today):
        q["places"] = named_places
        jobs.append((q["id"], q["source"], q))
    for emp in polled_today(rows, today):
        jobs.append((f"ATS:{emp['name']}", emp["ats"], emp))

    for label, source, spec in jobs:
        gap = ""
        try:
            if source == "reed":
                if not env.get("REED_API_KEY"):
                    summary.append(f"{label} reed: skipped, no REED_API_KEY")
                    continue
                got = reed(fetch, spec, env["REED_API_KEY"], max_age)
            elif source == "adzuna":
                if not (env.get("ADZUNA_APP_ID") and env.get("ADZUNA_APP_KEY")):
                    summary.append(f"{label} adzuna: skipped, no ADZUNA_APP_ID or ADZUNA_APP_KEY")
                    continue
                got = adzuna(fetch, spec, env["ADZUNA_APP_ID"], env["ADZUNA_APP_KEY"], max_age)
            elif source == "dataengineeringjobs":
                got, oldest, items = dataengineeringjobs(fetch, spec)
                fkey = "feed:dataengineeringjobs"
                gap = feed_gap(oldest, state.get(fkey, {}).get("last_read", ""), items)
                state[fkey] = {"last_read": now.isoformat(timespec="minutes"), "oldest_in_feed": oldest}
            elif source in E.FEED_ATS:
                got = ats_board(fetch, spec)
            else:
                summary.append(f"{label} {source}: skipped, source not supported")
                continue
        except Exception as e:  # one source failing does not stop the others
            summary.append(f"{label} {source}: error, {type(e).__name__}: {str(e)[:120]}")
            if source in E.FEED_ATS and isinstance(e, HTTPStatus) and e.status == 404 and spec["added"] == "auto":
                spec["status"] = "manual"   # no public feed at this slug: checked by hand
                employer_notes.append(f"{E.describe(spec)}: feed not found (404), status set to manual")
            continue
        if source in E.FEED_ATS:
            polled_ok.add(f"{'lever' if source.startswith('lever') else source}:{spec['slug']}")
            ekey = f"{spec['ats']}:{spec['slug']}"
            if any(E.is_role_work(v["title"]) for v in got):
                state.setdefault(ekey, {})["last_data_posting"] = day
            state.setdefault(ekey, {})["last_polled"] = day
            if E.update_status(spec, state[ekey].get("last_data_posting", ""), today):
                employer_notes.append(f"{E.describe(spec)}: status now {spec['status']}")
        for v in got:
            v.setdefault("link_type", "job board")
            v["reason"] = removal_reason(v, today, max_age, banned, exclude)
        kept = [v for v in got if not v["reason"]]
        reasons = {}
        for v in got:
            if v["reason"]:
                reasons[v["reason"]] = reasons.get(v["reason"], 0) + 1
        summary.append(f"{label} {source}: returned {len(got)}, kept {len(kept)}"
                       + (" (removed: " + ", ".join(f"{k} {n}" for k, n in sorted(reasons.items())) + ")"
                          if reasons else "")
                       # an undocumented API can go quiet without an error: say so
                       + ("; warning: empty response (unofficial API)" if source == "workable" and not got else "")
                       + gap)
        feed.extend(kept)

    # one record per vacancy: the same key, or the same vacancy in two feeds
    merged = []
    for v in feed:
        v.setdefault("keys", [v["key"]])
        v.setdefault("also", [])
        v.setdefault("queries", [v["query"]])
        for i, m in enumerate(merged):
            if v["key"] in m["keys"] or same_vacancy(m, v):
                best, other = (v, m) if rank(v) < rank(m) else (m, v)   # the more direct link is kept
                best["keys"] = m["keys"] + [k for k in v["keys"] if k not in m["keys"]]
                best["queries"] = m["queries"] + [q for q in v["queries"] if q not in m["queries"]]
                best["also"] = [l for l in dict.fromkeys(m["also"] + v["also"] + [other["link"]])
                                if l != best["link"]]
                if not best.get("description") and other.get("description"):
                    best["description"] = other["description"]   # a snippet-only record keeps the full text
                merged[i] = best
                break
        else:
            merged.append(v)

    new, carried = [], []
    for v in merged:
        earlier = [seen[k] for k in v["keys"] if k in seen]
        v["first_seen"] = min([e["first_seen"] for e in earlier] or [day])
        if v["first_seen"] == day:
            # Lever: the board list is not enough, each new posting is checked on its own
            v["status"] = lever_status(fetch, v["lever_api"], v["link"]) if v.get("lever_api") else "in feed"
            new.append(v)
        else:
            v["status"] = next((e.get("status") for e in earlier if e.get("status")), "in feed")
            # still in the feed, not closed, first seen within the posting age: listed again
            # (list a vacancy in settings/exclude.txt to stop it)
            if v["status"] != "closed" and (today - date.fromisoformat(v["first_seen"])).days <= max_age:
                v["carried_from"] = v["first_seen"]
                # Reed details are asked once, on the first day: their fields come back from seen.json
                for e in earlier:
                    for f, val in (e.get("details") or {}).items():
                        if val:
                            v[f] = val
                carried.append(v)
        for k in v["keys"]:
            seen[k] = {"first_seen": v["first_seen"], "last_seen": day, "status": v["status"],
                       "title": v["title"], "company": v["company"], "link": v["link"]}
    closed = [v for v in new if v["status"] == "closed"]
    new = [v for v in new if v["status"] != "closed"]

    # Lever postings that left their board's list (the board was read today) and links to check
    in_today = {k for v in merged for k in v["keys"]}
    lever_checks = []
    for k, s in list(seen.items()):
        if (k.startswith("lever:") and k not in in_today and s.get("status") in ("listed", "in feed")
                and ":".join(k.split(":")[:2]) in polled_ok
                and (today - date.fromisoformat(s["last_seen"])).days <= cfg.lever_recheck_days
                and lever_api_url(s.get("link"))):
            s["status"] = lever_status(fetch, lever_api_url(s["link"]), s["link"])
            s["checked"] = day
            lever_checks.append(f"{s['company']}, {s['title']}: left the list, {s['status']}")
    for link in check_links(checkout):
        api = lever_api_url(link)
        if not api:
            lever_checks.append(f"{link}: not a Lever posting link, not checked")
            continue
        m = re.match(r"https?://jobs\.(?:eu\.)?lever\.co/([\w.-]+)/([\w-]{8,})", link, re.I)
        key = f"lever:{m.group(1).lower()}:{m.group(2).lower()}"
        status = lever_status(fetch, api, link)
        title, company = page_title(fetch, link) if status != "closed" else ("", "")
        prev = seen.get(key, {})
        seen[key] = {"first_seen": prev.get("first_seen", day), "last_seen": day if status != "closed" else
                     prev.get("last_seen", day), "status": status, "title": title or prev.get("title", ""),
                     "company": company or prev.get("company", ""), "link": link, "checked": day}
        lever_checks.append(f"{company or m.group(1)}, {title or m.group(2)}: {status} (check_links.txt)")

    # Reed details for every new Reed vacancy (carried ones were done on their first day):
    # the full description, so a vacancy can be judged from the file without opening the page; the place
    # name instead of a postcode; salary, contract and closing date; and the employer's own link
    added = []
    asked, failed, over = 0, [], 0
    for v in new:
        if v["source"] != "reed":
            continue
        if not env.get("REED_API_KEY"):
            break
        if asked >= cfg.reed_details_max:
            over += 1
            continue
        asked += 1
        try:
            d = get_json(fetch, f"https://www.reed.co.uk/api/1.0/jobs/{v['key'].split(':', 1)[1]}",
                         reed_auth(env["REED_API_KEY"]))
        except Exception as e:   # one failed detail never stops the collection: the snippet stays
            failed.append(f"{v['key']} ({type(e).__name__}: {str(e)[:60]})")
            continue
        v["description"] = full_text(d.get("jobDescription"))
        if C.norm(d.get("locationName")):
            v["location"] = C.norm(d["locationName"])
        if C.norm(d.get("salary")):
            v["salary"] = C.norm(d["salary"])
        if iso_day(d.get("expirationDate")) != "unknown":
            v["expires"] = iso_day(d["expirationDate"])
        v["contract"] = ", ".join(x for x in (C.norm(d.get("contractType")),
                                              "full time" if d.get("fullTime") else "",
                                              "part time" if d.get("partTime") else "") if x)
        ext = C.norm(d.get("externalUrl"))
        if ext and "reed.co.uk" not in C.domain(ext):
            v["employer_link"] = ext
        kept_details = {f: v.get(f, "") for f in ("location", "salary", "expires", "contract", "employer_link")}
        for k in v["keys"]:
            if k in seen:
                seen[k]["details"] = kept_details
        if ext and "reed.co.uk" not in C.domain(ext):
            if not E.is_agency(v["company"]) and E.is_role_work(v["title"]):
                row = E.add(rows, v["company"], v["title"], [ext], today)
                if row:
                    added.append(row)
    if asked or over:
        summary.append(f"Reed details: {asked - len(failed)} of {asked + over} new Reed vacancies with the full "
                       f"description" + (f"; failed {len(failed)}, kept with the snippet: " + "; ".join(failed)
                                         if failed else "")
                       + (f"; {over} over the limit of {cfg.reed_details_max}, kept with the snippet" if over else ""))

    def level_tier(r):
        # a level from the source lowers, never removes: Workable's experience, dataengineeringjobs' tag
        if (C.junior_in(r["title"]) or C.low(r.get("experience")) in WORKABLE_JUNIOR
                or r.get("level") in DEJ_JUNIOR):
            return 0
        return 2 if C.low(r.get("experience")) in WORKABLE_LOWER or r.get("level") in DEJ_LOWER else 1

    listed = new + carried
    listed.sort(key=lambda r: (level_tier(r),
                            C.place_tier(r["location"], r["snippet"]),
                            rank(r), r["posted"] == "unknown", C.newest_first(r["posted"])))

    data_dir.mkdir(parents=True, exist_ok=True)
    # descriptions in a file of their own: the list stays small enough to read whole, and a description
    # is read only for the vacancy being judged (--describe)
    for r in listed:
        if not r.get("description") and r.get("carried_from"):
            r["description"] = earlier_description(data_dir, r["carried_from"], r["keys"])
        r["has_description"] = bool(r.get("description"))
    with open(data_dir / f"candidates_{day}.jsonl", "w") as f:
        for n, r in enumerate(listed, 1):
            f.write(json.dumps({"n": n, **{k: r.get(k, "") for k in (
                "key", "keys", "source", "title", "company", "location", "link", "also", "employer_link",
                "link_type", "posted", "expires", "salary", "contract", "experience", "status", "carried_from",
                "has_description", "snippet", "query", "queries")}}) + "\n")
    with open(data_dir / f"descriptions_{day}.jsonl", "w") as f:
        for r in listed:
            if r["has_description"]:
                f.write(json.dumps({"key": r["key"], "description": r["description"]}, ensure_ascii=False) + "\n")
    in_feed = sum(1 for s in seen.values() if s["last_seen"] == day and s["status"] in ("in feed", "listed"))
    summary.extend(f"Lever check: {c}" for c in lever_checks)
    summary.append(f"employers added today: {len(added)}" + "".join(f"; {E.describe(r)}" for r in added))
    summary.extend(f"employer: {n}" for n in employer_notes)
    counts = {s: sum(1 for r in rows if r["status"] == s) for s in ("active", "inactive", "manual")}
    summary.append(f"total: {len(feed)} kept from all sources, {len(merged)} after duplicates, "
                   f"{len(new)} new today, {len(carried)} carried (still in the feed), "
                   f"{len(merged) - len(new) - len(closed) - len(carried)} seen on an earlier day and too old or closed"
                   + (f", {len(closed)} Lever closed on the single-posting check" if closed else "")
                   + f"; {in_feed} keys in today's feed; employers "
                   + ", ".join(f"{n} {s}" for s, n in counts.items()))
    (data_dir / f"summary_{day}.txt").write_text("\n".join(summary) + "\n")
    # bad output stops the run before the state moves on: the next run collects the day again
    bad = O.errors(data_dir, day)
    if bad:
        raise SystemExit(f"output check failed, state not saved ({len(bad)} errors):\n" + "\n".join(bad[:20]))
    S.save_state("seen", seen, data_dir)
    S.save_state("employers_state", state, data_dir)
    E.save(checkout, rows)
    return summary


def earlier_description(data_dir, run_date, keys):
    """The description written on an earlier day, by any key of the vacancy."""
    path = Path(data_dir) / f"descriptions_{run_date}.jsonl"
    if not path.exists():
        return ""
    for line in path.read_text().splitlines():
        if line.strip():
            d = json.loads(line)
            if d.get("key") in keys:
                return d.get("description", "")
    return ""


def description_of(data_dir, run_date, key):
    """The description of one candidate, by its key, from descriptions_<run_date>.jsonl."""
    return earlier_description(data_dir, run_date, [key])


def load_env_file(path):
    env = {}
    if path.exists():
        for line in path.read_text().splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                k, v = line.split("=", 1)
                env[k.strip()] = v.strip().strip("'\"")
    return env


def main(argv=None):
    ap = argparse.ArgumentParser(description="Collect vacancies from job APIs and ATS feeds.")
    ap.add_argument("checkout")
    ap.add_argument("--today")
    ap.add_argument("--data", help="output folder (default: <checkout>/data)")
    ap.add_argument("--describe", metavar="RUN_DATE",
                    help="no collection: print the descriptions of candidates --n from descriptions_<RUN_DATE>.jsonl")
    ap.add_argument("--n", type=int, nargs="+", default=[], help="with --describe: the candidate numbers")
    args = ap.parse_args(argv)
    checkout = Path(args.checkout)
    data_dir = Path(args.data) if args.data else checkout / "data"
    if args.describe:
        path = data_dir / f"candidates_{args.describe}.jsonl"
        if not path.exists():
            raise SystemExit(f"no candidates_{args.describe}.jsonl: use the date of a collection")
        cands = {c["n"]: c for c in (json.loads(l) for l in path.read_text().splitlines() if l.strip())}
        for n in args.n:
            c = cands.get(n)
            if not c:
                print(f"{n}: no such candidate")
                continue
            text = description_of(data_dir, args.describe, c["key"]) if c.get("has_description") else ""
            print(f"--- {n}. {c['title']} | {c['company']} | {c['location']}\n"
                  + (text or "no description in the file: open the page " + c["link"]))
        return
    today = date.fromisoformat(args.today) if args.today else datetime.now(ZoneInfo("Europe/London")).date()
    env = {**load_env_file(checkout / ".env"), **{k: v for k, v in os.environ.items() if v}}
    for line in collect(checkout, today, data_dir, env):
        print(line)


if __name__ == "__main__":
    main()
