"""Employer ATS feeds (greenhouse, lever, lever-eu, ashby, pinpoint, workable, smartrecruiters,
teamtailor) for the employers in settings/employers.csv, and the Lever single-posting check.
"""

import html
import re
import urllib.parse
import xml.etree.ElementTree as ET

import collect as C
import collector_settings as CS
from sources.common import full_text, get_json, get_text, iso_day, vacancy

SMART_PAGE = 100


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
