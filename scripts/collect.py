"""Clean step for search results gathered by hand or by other tools (job alerts, saved searches).

Usage:
  python3 scripts/collect.py <checkout> <out> [--today YYYY-MM-DD]

Reads out/search_raw.jsonl: one search result per line with query_id, job_title,
company, location, link, snippet and posting_date (any field may be "unknown").

Removes: level words in the title; postings older than posting_age_days; sites
listed under "Not used" in settings/search_sources.md; paid courses; vacancies
listed in settings/exclude.txt (optional: one link or vacancy ID per line).
Merges duplicates. Writes out/candidates.jsonl (junior titles first, then the
near places and remote, then direct links, then newest) and out/removed.jsonl,
and prints one line of counts.

Settings: settings/collector_settings.yaml (scripts/collector_settings.py).
No network access. Also the shared rules of collect_api.py; checks in scripts/test_collect.py.
"""

import argparse
import json
import re
import sys
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit, parse_qsl, urlencode

sys.path.insert(0, str(Path(__file__).resolve().parent))
import collector_settings as CS  # noqa: E402

# Reading order by place: the near places (settings) and remote, then the rest of the UK, then abroad.
# A location is abroad when it names another country or a city abroad and no UK marker;
# an unknown place counts as the UK (Reed and Adzuna search the UK only)
UK_MARKERS = r"\b(uk|u\.k\.|united kingdom|great britain|gb|england|scotland|wales|northern ireland)\b"
ABROAD = (r"\b(usa|u\.s\.a?\.|united states|canada|mexico|brazil|argentina|ireland|france|germany|spain|portugal|"
          r"italy|netherlands|belgium|luxembourg|switzerland|austria|denmark|sweden|norway|finland|poland|"
          r"czech\w*|romania|bulgaria|greece|cyprus|malta|estonia|latvia|lithuania|hungary|croatia|serbia|"
          r"ukraine|turkey|israel|uae|united arab emirates|dubai|saudi arabia|qatar|egypt|south africa|nigeria|"
          r"kenya|india|pakistan|china|hong kong|japan|korea|singapore|malaysia|cyberjaya|philippines|"
          r"indonesia|vietnam|thailand|australia|new zealand|emea|apac|latam|"
          r"paris|berlin|munich|hamburg|amsterdam|rotterdam|brussels|dublin|cork|madrid|barcelona|valencia|"
          r"lisbon|porto|milan|rome|turin|copenhagen|aarhus|stockholm|oslo|helsinki|warsaw|krakow|prague|"
          r"bucharest|athens|zurich|geneva|vienna|budapest|tel aviv|bangalore|bengaluru|mumbai|pune|"
          r"shanghai|beijing|shenzhen|tokyo|seoul|sydney|melbourne|toronto|vancouver|montreal|new york|"
          r"boston|chicago|san francisco|seattle|austin|denver|atlanta|nashville|tennessee|california|"
          r"texas|florida|illinois|massachusetts|colorado|ohio|michigan|virginia|carolina|pennsylvania|"
          r"arizona|oregon|minnesota|utah)\b")


def place_tier(location, snippet=""):
    """0: a near place (settings) or remote; 1: the rest of the UK or unknown; 2: abroad."""
    loc = low(location)
    if re.search(ABROAD, loc) and not re.search(UK_MARKERS, loc):
        return 2
    return 0 if re.search(CS.current().near_re, loc + " " + low(snippet)[:200], re.I) else 1


def level_in(title):
    """A level word (settings: level_words) in the title."""
    return bool(re.search(CS.current().level_re, title or "", re.I))


def junior_in(title):
    """A junior word (settings: junior_words) in the title."""
    return bool(re.search(CS.current().junior_re, title or "", re.I))


def is_agency_name(company):
    """A recruitment agency by name: in the agencies list, or with an agency word in the name."""
    s, c = CS.current(), low(company)
    return c in s.agencies or any(c.startswith(a + " ") for a in s.agencies) or bool(re.search(s.agency_re, c))


ATS = ("greenhouse.io", "lever.co", "ashbyhq.com", "workable.com", "myworkdayjobs.com")
PUBLIC = ("jobs.ac.uk", "gov.uk", "nhs.uk", "charityjob.co.uk")
BOARDS = ("linkedin.com", "indeed.", "reed.co.uk", "adzuna.", "jooble.", "cwjobs.", "totaljobs.",
          "technojobs.", "itjobboard.", "jobserve.", "jobs.co.uk", "jobijoba.", "builtin",
          "weworkremotely.", "himalayas.", "manchesterdigital.", "itjobswatch.",
          "haystackapp.", "targetjobs.")


# --------------------------------------------------------------------------
# helpers

def norm(s):
    return re.sub(r"\s+", " ", str(s or "").strip())


def low(s):
    return norm(s).lower()


def known(s):
    return bool(norm(s)) and low(s) != "unknown"


def domain(url):
    try:
        host = (urlsplit(norm(url)).hostname or "").lower()   # no port: ":443" broke "Not used"
    except ValueError:
        return ""
    return host[4:] if host.startswith("www.") else host


# A LinkedIn job in any of its link forms: /jobs/view/<id>, /jobs/view/<title>-<id>, /comm/jobs/view/<id>
# (email alerts), on www., uk. or no subdomain, with any parameters
LINKEDIN_JOB = r"^https?://(?:[a-z]{2,3}\.|www\.)?linkedin\.com/(?:comm/)?jobs/view/(?:[^/?#]*?-)?(\d{6,})"


def linkedin_job_id(url):
    m = re.match(LINKEDIN_JOB, norm(url), re.I)
    return m.group(1) if m else ""


def canon_url(url):
    """https, lower-case host without www, no tracking parameters, no fragment or trailing slash.
    A LinkedIn job link becomes https://linkedin.com/jobs/view/<id>."""
    url = norm(url)
    if not url:
        return ""
    if linkedin_job_id(url):
        return f"https://linkedin.com/jobs/view/{linkedin_job_id(url)}"
    try:
        p = urlsplit(url)
    except ValueError:
        return url.lower()
    query = [(k, v) for k, v in parse_qsl(p.query)
             if not k.lower().startswith(("utm_", "ref", "src", "source", "trk", "tracking",
                                          "gclid", "fbclid"))]
    return urlunsplit(("https", domain(url), p.path.rstrip("/"), urlencode(query), ""))


REF_PATTERNS = [
    r"reed\.co\.uk/jobs/[^/]+/(\d{5,})",
    r"greenhouse\.io/[^/]+/jobs/(\d{5,})",
    r"jobs\.lever\.co/[^/]+/([0-9a-f-]{20,})",
    r"jobs\.ashbyhq\.com/[^/]+/([0-9a-f-]{20,})",
    r"apply\.workable\.com/[^/]+/j(?:obs/view)?/([0-9A-F]{8,})",
    r"jobs\.ac\.uk/job/([A-Z]{2,4}\d{2,})",
    r"charityjob\.co\.uk/jobs/[^/]+/[^/]+/(\d{5,})",
    r"findajob\.dwp\.gov\.uk/details/(\d{5,})",
]


def reference(url, text):
    if linkedin_job_id(url):
        return f"linkedin.com:{linkedin_job_id(url)}"
    for pat in REF_PATTERNS:
        m = re.search(pat, url or "", re.I)
        if m:
            return f"{domain(url)}:{m.group(1).lower()}"
    m = re.search(r"\bjob\s*ref(?:erence)?\s*(?:no\.?|number)?\s*[:#]?\s*([A-Za-z0-9/_-]{3,})", text or "", re.I)
    return f"ref:{m.group(1).lower()}" if m else ""


def clean_title(title):
    """Drop IDs and codes that come from a link (hex runs, UUID parts)."""
    t = re.sub(r"\b[0-9a-f]{4,}(?:[- ][0-9a-f]{4,}){1,}\b", " ", norm(title), flags=re.I)
    t = re.sub(r"\b(?=[0-9a-f]*\d)[0-9a-f]{8,}\b", " ", t, flags=re.I)
    t = norm(t)
    return t[:1].upper() + t[1:] if t else t


def place(location):
    """The first part of a location: 'Manchester, England, UK' -> 'manchester'."""
    return low(location).split(",")[0].strip()


MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}


def posted_date(value, today):
    v = low(value)
    if not v or v == "unknown":
        return None
    if v in ("today", "just posted", "new"):
        return today
    if v == "yesterday":
        return today - timedelta(days=1)
    m = re.search(r"(\d+)\+?\s*(hour|day|week|month)s?\s*ago", v)
    if m:
        n = int(m.group(1))
        return today - timedelta(days={"hour": 0, "day": n, "week": 7 * n, "month": 30 * n}[m.group(2)])
    for pat, order in ((r"(\d{4})-(\d{1,2})-(\d{1,2})", "ymd"), (r"(\d{1,2})[./](\d{1,2})[./](\d{4})", "dmy")):
        m = re.search(pat, v)
        if m:
            a, b, c = (int(x) for x in m.groups())
            try:
                return date(a, b, c) if order == "ymd" else date(c, b, a)
            except ValueError:
                return None
    m = re.search(r"(\d{1,2})(?:st|nd|rd|th)?\s+([a-z]{3})[a-z]*\.?\s+(\d{4})", v)
    if m and m.group(2) in MONTHS:
        try:
            return date(int(m.group(3)), MONTHS[m.group(2)], int(m.group(1)))
        except ValueError:
            return None
    return None


def is_course(title, snippet):
    """Strong signs of a paid course presented as a job. Apprenticeships are not courses."""
    if re.search(r"\b(course|bootcamp)\b", low(title)):
        return True
    return bool(re.search(r"course fee|training fee|pay for (?:the|your) training|tuition fee|"
                          r"job guarantee|guaranteed (?:job|interview)|money[- ]back", low(snippet)))


def link_type(url, company):
    d = domain(url)
    if any(x in d for x in ATS):
        return "ATS"
    if known(company) and is_agency_name(company):
        return "agency"
    if any(x in d for x in PUBLIC):
        return "public or charity board"
    if any(x in d for x in BOARDS):
        return "job board"
    return "employer page or other"


RANK = {"ATS": 0, "employer page or other": 1, "public or charity board": 1, "job board": 2, "agency": 3}


def title_key(t):
    t = re.sub(r"\(.*?\)|\[.*?\]", " ", low(t))
    return norm(re.sub(r"[^a-z0-9 ]", " ", t))


def similarity(a, b):
    def sh(x):
        w = re.findall(r"[a-z0-9]+", low(x))
        return {" ".join(w[i:i + 3]) for i in range(max(0, len(w) - 2))}
    sa, sb = sh(a), sh(b)
    return len(sa & sb) / len(sa | sb) if sa and sb else 0.0


def not_used_domains(checkout):
    """Domains in the "Not used" table of search_sources.md, or of its example (column Domain)."""
    path = CS.settings_file(checkout, "search_sources.md")
    text = path.read_text() if path else ""
    m = re.search(r"^## Not used\s*$(.*?)(?=^## |\Z)", text, re.M | re.S)
    found = set()
    if m:
        for line in m.group(1).splitlines():
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if len(cells) >= 2 and cells[0] not in ("Site", "") and not set(cells[0]) <= set("-"):
                found |= {d.strip().lower() for d in cells[1].split(",") if "." in d}
    return found


def banned_match(url, entry):
    """True if the link's site (and path, when the entry has one) matches a "Not used" entry."""
    site, _, path = entry.partition("/")
    d = domain(url)
    if not (d == site or d.endswith("." + site)):
        return False
    return not path or urlsplit(norm(url)).path.lower().lstrip("/").startswith(path)


EXCLUDE = "exclude.txt"


def load_exclude(checkout):
    """settings/exclude.txt: vacancies never to list again, one link or vacancy ID per line ("#" for
    comments). An ID is a key as the collector writes it (reed:12345, lever:acme:<id>), a reference
    (reed.co.uk:12345) or its last part alone (12345). None when there is no file: nothing is excluded."""
    path = Path(checkout) / "settings" / EXCLUDE
    if not path.exists():
        return None
    links, ids = set(), set()
    for line in path.read_text().splitlines():
        value = re.split(r"(?:^|\s)#", line, maxsplit=1)[0].strip()
        if not value:
            continue
        if re.match(r"https?://", value, re.I):
            links.add(canon_url(value))
        else:
            ids.add(value.lower())
    return {"links": links, "ids": ids}


def excluded(exclude, links, ids):
    """True when one of the links or IDs of a vacancy is in exclude.txt."""
    if not exclude:
        return False
    if any(canon_url(l) in exclude["links"] for l in links if l):
        return True
    for i in ids:
        i = low(i)
        if i and (i in exclude["ids"] or i.rsplit(":", 1)[-1] in exclude["ids"]):
            return True
    return False


def same(a, b):
    """'same', 'maybe' or None."""
    if a["canon"] == b["canon"] or (a["ref"] and a["ref"] == b["ref"]):
        return "same"
    if title_key(a["title"]) != title_key(b["title"]):
        return None
    same_company = known(a["company"]) and low(a["company"]) == low(b["company"])
    either_agency = ("agency" in (a["link_type"], b["link_type"])
                     or not known(a["company"]) or not known(b["company"]))
    if not (same_company or either_agency):
        return None
    if known(a["location"]) and known(b["location"]) and place(a["location"]) != place(b["location"]):
        return None
    s = CS.current()
    sim = similarity(a["snippet"], b["snippet"])
    if sim >= s.same_text:
        return "same"
    if sim >= s.maybe_text or (same_company and not a["snippet"] and not b["snippet"]):
        return "maybe"
    return None


def newest_first(posted):
    return "" if posted == "unknown" else "".join(chr(255 - ord(c)) for c in posted)


# --------------------------------------------------------------------------

def main(argv=None):
    ap = argparse.ArgumentParser(description="Clean a file of search results.")
    ap.add_argument("checkout")
    ap.add_argument("out")
    ap.add_argument("--today")
    args = ap.parse_args(argv)
    out = Path(args.out)
    today = date.fromisoformat(args.today) if args.today else date.today()
    s = CS.use(args.checkout)
    max_age = s.posting_age_days
    banned = not_used_domains(args.checkout)
    exclude = load_exclude(args.checkout)

    lines = [l for l in (out / "search_raw.jsonl").read_text().splitlines() if l.strip()]
    kept, removed = [], []
    for i, line in enumerate(lines, 1):
        try:
            raw = json.loads(line)
        except json.JSONDecodeError:
            removed.append({"reason": "unreadable line", "title": f"line {i}"})
            continue
        link = norm(raw.get("link"))
        if linkedin_job_id(link):
            link = canon_url(link)   # short and stable: no trackingId, no /comm/
        posted = posted_date(raw.get("posting_date") or raw.get("posted"), today)
        rec = {"title": clean_title(raw.get("job_title") or raw.get("title")),
               "company": norm(raw.get("company")) or "unknown",
               "location": norm(raw.get("location")) or "unknown",
               "link": link, "canon": canon_url(link),
               "snippet": norm(raw.get("snippet"))[:s.snippet_max],
               "posted": posted.isoformat() if posted else "unknown",
               "query": norm(raw.get("query_id") or raw.get("query"))}
        rec["ref"] = reference(link, rec["title"] + " " + rec["snippet"])
        rec["link_type"] = link_type(link, rec["company"])
        reason = ""
        if not link or not rec["title"]:
            reason = "no link or no title"
        elif level_in(rec["title"]):
            reason = "level in title"
        elif any(banned_match(link, d) for d in banned):
            reason = "site not used"
        elif posted and (today - posted).days > max_age:
            reason = f"older than {max_age} days"
        elif is_course(rec["title"], rec["snippet"]):
            reason = "paid course"
        elif excluded(exclude, [link], [rec["ref"]]):
            reason = "excluded"
        if reason:
            removed.append({**rec, "reason": reason})
            continue
        rec["also"], rec["maybe_same"] = [], False
        rec["queries"] = [rec["query"]] if rec["query"] else []
        for k in kept:
            verdict = same(k, rec)
            if verdict:
                if verdict == "maybe":
                    k["maybe_same"] = True
                found_by = k["queries"] + [q for q in rec["queries"] if q not in k["queries"]]
                if RANK[rec["link_type"]] < RANK[k["link_type"]]:
                    rec["also"], rec["maybe_same"] = k["also"] + [k["link"]], k["maybe_same"]
                    rec["queries"] = found_by
                    kept[kept.index(k)] = rec
                    removed.append({**k, "reason": "duplicate"})
                else:
                    if rec["link"] != k["link"] and rec["link"] not in k["also"]:
                        k["also"].append(rec["link"])
                    k["queries"] = found_by
                    removed.append({**rec, "reason": "duplicate"})
                break
        else:
            kept.append(rec)

    kept.sort(key=lambda r: (not junior_in(r["title"]),
                             place_tier(r["location"], r["snippet"]),
                             RANK[r["link_type"]],
                             r["posted"] == "unknown", newest_first(r["posted"])))
    with open(out / "candidates.jsonl", "w") as f:
        for n, r in enumerate(kept, 1):
            f.write(json.dumps({"n": n, **{k: r[k] for k in (
                "title", "company", "location", "link", "also", "maybe_same", "link_type",
                "posted", "snippet", "query", "queries")}}) + "\n")
    with open(out / "removed.jsonl", "w") as f:
        for r in removed:
            f.write(json.dumps({k: r.get(k, "") for k in (
                "title", "company", "location", "link", "reason", "query")}) + "\n")
    counts = {}
    for r in removed:
        counts[r["reason"]] = counts.get(r["reason"], 0) + 1
    print(f"found {len(lines)}; candidates {len(kept)}; removed: "
          + (", ".join(f"{k} {v}" for k, v in sorted(counts.items())) or "none")
          + ("" if exclude is not None else f"; no settings/{EXCLUDE}, not checked")
          + f"; raw file {len((out / 'search_raw.jsonl').read_text())} characters")
    per_query = {}
    for r in kept:
        for q in r["queries"]:
            per_query[q] = per_query.get(q, 0) + 1
    print("kept by query (a vacancy counts for every query that found it): "
          + (", ".join(f"{q} {n}" for q, n in sorted(per_query.items())) or "none"))


if __name__ == "__main__":
    main()
