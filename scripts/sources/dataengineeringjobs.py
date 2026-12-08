"""dataengineeringjobs.co.uk: its public JSON feed (jobs.json, CC BY 4.0, the latest 50 active jobs,
regenerated hourly). No key.
"""

from datetime import datetime, timezone

import collect as C
from sources.common import full_text, get_json, iso_day, vacancy

DEJ_FEED = "https://dataengineeringjobs.co.uk/jobs.json"   # documented at /feeds; poll at most once an hour
DEJ_FEED_SIZE = 50                      # the feed holds the latest 50 active jobs
DEJ_JUNIOR = {"junior"}                 # its level tags: junior, mid, senior, lead, director
DEJ_LOWER = {"senior", "lead", "director"}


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
