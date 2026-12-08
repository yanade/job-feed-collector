"""The search as the collector reads it: settings/search_sources.md (which source runs today, with
which queries and places), check_links.txt, and what is missing before a run can start.
"""

import re

import collector_settings as CS
import employers as E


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
