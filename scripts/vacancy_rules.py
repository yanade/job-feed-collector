"""Rules applied to every vacancy record after collection: why a vacancy is removed (salary, level,
age, exclude list...), whether two records are one vacancy, and which link is kept.
"""

import re
from datetime import date

import collect as C
import collector_settings as CS
import employers as E

POSTCODE = r"^[a-z]{1,2}\d[a-z\d]?\s*\d[a-z]{2}$"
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
