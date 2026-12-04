"""Employer watch list: settings/employers.csv (or settings/employers.example.csv when it is missing).

Columns: name, ats, slug, added (manual|auto), added_on, status (active|manual|inactive).
  active    the collector reads the employer's ATS feed on every run
  manual    no public feed (Workday, iCIMS and other ATS without one): not polled;
            check the careers page by hand
  inactive  no non-senior posting of your work (work_words) for inactive_days (settings): kept, polled
            only on the weekly day; such a posting makes it active again

Changes are always written to settings/employers.csv, never to the example.

Usage (no network):
  python3 scripts/employers.py <checkout> --add-from out/candidates.jsonl [--today D]
      candidates that passed collect.py's clean step; also lists the vacancies of your work
      whose links show no ATS, to look up by hand
  python3 scripts/employers.py <checkout> --add "Company" <careers or posting link> [--title T] [--today D]
      one employer from its careers page; an ATS that is not recognised is kept as
      ats "other", status manual

Both print the employers added. The collector (collect_api.py) adds employers
the same way from its own candidates.
"""

import argparse
import csv
import json
import re
import sys
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))
import collect as C  # noqa: E402
import collector_settings as CS  # noqa: E402

FILE = "employers.csv"
COLUMNS = ["name", "ats", "slug", "added", "added_on", "status"]
FEED_ATS = ("greenhouse", "lever", "lever-eu", "ashby", "pinpoint", "workable", "smartrecruiters", "teamtailor")

# (pattern on host + path, ats, how to build the slug). Order matters.
ATS_PATTERNS = [
    (r"^(?:job-boards|boards)(?:\.[a-z]{2,3})?\.greenhouse\.io/(?:embed/job_board\?for=)?([\w-]+)", "greenhouse"),
    (r"^jobs\.eu\.lever\.co/([\w.-]+)", "lever-eu"),
    (r"^jobs\.lever\.co/([\w.-]+)", "lever"),
    (r"^jobs\.ashbyhq\.com/([\w.%-]+)", "ashby"),
    (r"^([\w-]+)\.pinpointhq\.com", "pinpoint"),
    (r"^apply\.workable\.com/(?!j/|api/)([\w-]+)", "workable"),
    (r"^(?:jobs|careers)\.smartrecruiters\.com/([\w-]+)", "smartrecruiters"),
    (r"^([\w-]+)\.teamtailor\.com", "teamtailor"),
    # no public feed: kept as manual, slug = host and first path part, for a check by hand
    (r"^([\w.-]+\.myworkdayjobs\.com/(?:[a-z]{2}-[A-Z]{2}/)?[\w-]+)", "workday"),
    (r"^([\w.-]+\.myworkdaysite\.com/(?:[a-z]{2}-[A-Z]{2}/)?recruiting/[\w-]+/[\w-]+)", "workday"),
    (r"^([\w.-]+\.icims\.com)", "icims"),
    (r"^([\w-]+\.recruitee\.com)", "recruitee"),
    (r"^([\w-]+\.bamboohr\.com)", "bamboohr"),
    (r"^([\w-]+\.applytojob\.com)", "jazzhr"),
    (r"^([\w-]+\.current-vacancies\.com)", "current-vacancies"),
    (r"^([\w.-]*brassring\.com)", "brassring"),
]
# Teamtailor career sites on the employer's own domain: /jobs/<number>-<title>
TEAMTAILOR_CUSTOM = r"^((?:careers|jobs|career)\.[\w.-]+)/jobs/\d{6,}-"


def detect_ats(url):
    """(ats, slug) for a link on a known ATS, else None."""
    url = C.norm(url)
    if not url.startswith("http"):
        return None
    try:
        p = urlsplit(url)
    except ValueError:
        return None
    host = (p.hostname or "").lower()
    host = host[4:] if host.startswith("www.") else host
    where = host + p.path + ("?" + p.query if p.query else "")
    for pat, ats in ATS_PATTERNS:
        m = re.match(pat, where, re.I)
        if m:
            slug = m.group(1)
            return (ats, slug if ats in ("workday",) else slug.lower())
    m = re.match(TEAMTAILOR_CUSTOM, where, re.I)
    if m:
        return ("teamtailor", m.group(1).lower())   # the feed is <host>/jobs.rss; checked on the first poll
    return None


def status_for(ats):
    return "active" if ats in FEED_ATS else "manual"


def is_course_provider(company):
    return C.low(company) in CS.current().course_providers


def is_agency(company):
    """An agency or a course provider: never added to the list."""
    return C.is_agency_name(company) or is_course_provider(company)


def is_role_work(title):
    return bool(re.search(CS.current().work_re, title or "", re.I)) and not C.level_in(title)


def path_of(checkout):
    """Where the list is written: always the real file."""
    return Path(checkout) / "settings" / FILE


def load(checkout):
    """The real list, or the example when there is none yet; [] when neither exists."""
    path = CS.settings_file(checkout, FILE)
    if path is None:
        return []
    with open(path, newline="") as f:
        rows = []
        for r in csv.DictReader(f):
            row = {k: (r.get(k) or "").strip() for k in COLUMNS}
            row["ats"] = row["ats"].lower()
            row["added"] = row["added"] or "manual"
            row["status"] = (row["status"] or status_for(row["ats"])).lower()
            if row["name"] and row["ats"] and row["slug"]:
                rows.append(row)
        return rows


def save(checkout, rows):
    path = path_of(checkout)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS, lineterminator="\n")
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in COLUMNS})


def known(rows, ats, slug):
    return any(r["ats"] == ats and r["slug"].lower() == slug.lower() for r in rows)


def name_from_slug(slug):
    s = re.sub(r"\.(teamtailor|recruitee|bamboohr|applytojob|icims|current-vacancies)\.com$", "", slug)
    s = re.split(r"[./]", s)[0]
    return re.sub(r"[-_]+", " ", s).strip().title()


def add(rows, company, title, links, today):
    """Add the employer behind one vacancy if the rule allows it: not an agency or course provider,
    your work in the title (work_words), a link on a known ATS. Returns the new row or None. Links are tried in
    order; the first on a known ATS wins."""
    if is_agency(company):
        return None
    if not is_role_work(title):
        return None
    for link in links:
        found = detect_ats(link)
        if not found:
            continue
        ats, slug = found
        if known(rows, ats, slug):
            return None
        name = company if C.known(company) else name_from_slug(slug)
        row = {"name": re.sub(r"[\s.,;:]+$", "", C.norm(name)), "ats": ats, "slug": slug, "added": "auto",
               "added_on": today.isoformat(), "status": status_for(ats)}
        rows.append(row)
        return row
    return None


def same_name(a, b):
    def key(s):
        s = re.sub(r"\(.*?\)", " ", C.low(s))
        s = re.sub(r"\b(ltd|limited|plc|llp|inc|group|uk|careers|the)\b", " ", s)
        return re.sub(r"[^a-z0-9]+", "", s)
    return bool(key(a)) and key(a) == key(b)


def known_company(rows, company):
    return any(same_name(r["name"], company) for r in rows)


def add_by_link(rows, company, link, today, title=""):
    """One employer from its careers page. Returns (row, reason it was not added)."""
    if not C.known(company):
        return None, "no company name"
    if is_agency(company):
        return None, "agency or course provider"
    if title and not is_role_work(title):
        return None, "not your work"
    found = detect_ats(link)
    if found and known(rows, *found):
        return None, "already in the list"
    if not found:
        host = C.domain(link)
        if not host:
            return None, "no link"
        path = urlsplit(C.norm(link)).path.rstrip("/")
        found = ("other", (host + path).lower())
        if known(rows, *found):
            return None, "already in the list"
    row = {"name": re.sub(r"[\s.,;:]+$", "", C.norm(company)), "ats": found[0], "slug": found[1], "added": "auto",
           "added_on": today.isoformat(), "status": status_for(found[0])}
    rows.append(row)
    return row, ""


def without_ats(rows, candidates):
    """Vacancies of your work at non-agency employers not in the list whose links show no ATS: look these up."""
    out, names = [], []
    for c in candidates:
        company, title = c.get("company", ""), c.get("title", "")
        links = [c.get("link", "")] + (c.get("also") or [])
        if (not C.known(company) or is_agency(company) or not is_role_work(title)
                or any(detect_ats(l) for l in links) or known_company(rows, company) or any(same_name(company, n) for n in names)):
            continue
        names.append(company)
        out.append(f"{company}: {title}")
    return out


def update_status(row, last_data_posting, today):
    """active <-> inactive from the date of the employer's last non-senior posting of your work."""
    if row["status"] not in ("active", "inactive"):
        return False
    base = max([d for d in (last_data_posting, row.get("added_on")) if d], default="")
    if not base:
        return False
    idle = (today - date.fromisoformat(base)).days
    new = "inactive" if idle > CS.current().inactive_days else "active"
    if new != row["status"]:
        row["status"] = new
        return True
    return False


def describe(row):
    return f"{row['name']} ({row['ats']}, {row['slug']}, {row['status']}; added {row.get('added_on') or 'manual'})"


def main(argv=None):
    ap = argparse.ArgumentParser(description="Employer watch list: add employers (no network).")
    ap.add_argument("checkout")
    ap.add_argument("--add-from", help="candidates.jsonl that passed collect.py")
    ap.add_argument("--add", nargs=2, metavar=("COMPANY", "LINK"), help="one employer from its careers page")
    ap.add_argument("--title", default="", help="with --add: the vacancy title, for the data-work rule")
    ap.add_argument("--today")
    args = ap.parse_args(argv)
    today = date.fromisoformat(args.today) if args.today else date.today()
    CS.use(args.checkout)
    rows = load(args.checkout)
    added, notes = [], []
    if args.add:
        row, why = add_by_link(rows, args.add[0], args.add[1], today, args.title)
        if row:
            added.append(row)
        else:
            notes.append(f"not added: {args.add[0]}: {why}")
    if args.add_from:
        cands = [json.loads(l) for l in Path(args.add_from).read_text().splitlines() if l.strip()]
        for c in cands:
            new = add(rows, c.get("company", ""), c.get("title", ""), [c.get("link", "")] + (c.get("also") or []),
                      today)
            if new:
                added.append(new)
        look_up = without_ats(rows, cands)
        if look_up:
            notes.append(f"no ATS link, look up the careers page ({len(look_up)}):"
                         + "".join(f"\n  {x}" for x in look_up))
    save(args.checkout, rows)
    print(f"employers added: {len(added)}" + "".join(f"\n  {describe(r)}" for r in added)
          + "".join(f"\n{n}" for n in notes))


if __name__ == "__main__":
    main()
