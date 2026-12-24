"""Collector: vacancies from job APIs and employer ATS feeds.

Usage:
  python3 scripts/collect_api.py <checkout> [--today YYYY-MM-DD] [--data DIR] [--record DIR]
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

Modules:
  collect_api.py          this file: one collection run (collect), the command line
  search_setup.py         which sources and queries run today; what is missing before a run
  sources/common.py       the network (a fake in the tests) and the vacancy record
  sources/reed.py         Reed            sources/adzuna.py   Adzuna
  sources/ats.py          employer ATS feeds and the Lever single-posting check
  sources/dataengineeringjobs.py   the dataengineeringjobs.co.uk feed
  vacancy_rules.py        removal reasons (salary, level, age, exclude), duplicates, which link is kept
Tests in tests/test_collect_api.py.
"""

import argparse
import json
import os
import re
import sys
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent))
import collect as C  # noqa: E402  (shared rules of the clean step)
import collector_settings as CS  # noqa: E402  (settings/collector_settings.yaml)
import employers as E  # noqa: E402  (the employer watch list)
import output_check as O  # noqa: E402  (data-quality check of the day's files)
import state_store as S  # noqa: E402  (seen and employers_state)
from search_setup import api_queries, check_links, places, polled_today, setup_problems  # noqa: E402
from sources.adzuna import adzuna, empty_warning as adzuna_empty_warning  # noqa: E402
from sources.ats import ats_board, lever_api_url, lever_status, page_title  # noqa: E402
from sources.common import HTTPStatus, http_get, recorder  # noqa: E402
from sources.dataengineeringjobs import DEJ_JUNIOR, DEJ_LOWER, dataengineeringjobs, feed_gap  # noqa: E402
from sources.reed import reed, reed_details  # noqa: E402
from sources.thejobsapi import PreviewError, preview  # noqa: E402
from vacancy_rules import WORKABLE_JUNIOR, WORKABLE_LOWER, rank, removal_reason, same_vacancy  # noqa: E402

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
                if not got:
                    gap = adzuna_empty_warning(spec["query"])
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
            v.update(reed_details(fetch, v["key"], env["REED_API_KEY"]))
        except Exception as e:   # one failed detail never stops the collection: the snippet stays
            failed.append(f"{v['key']} ({type(e).__name__}: {str(e)[:60]})")
            continue
        kept_details = {f: v.get(f, "") for f in ("location", "salary", "expires", "contract", "employer_link")}
        for k in v["keys"]:
            if k in seen:
                seen[k]["details"] = kept_details
        if v.get("employer_link"):   # the employer's own link, never Reed's
            if not E.is_agency(v["company"]) and E.is_role_work(v["title"]):
                row = E.add(rows, v["company"], v["title"], [v["employer_link"]], today)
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
    ap.add_argument("--record", metavar="FOLDER",
                    help="also write every raw response (without keys) to FOLDER, to make test fixtures")
    ap.add_argument("--preview-thejobsapi", nargs=2, metavar=("MODE", "TITLE"),
                    help="check one title against the US sample or UK account, without collecting")
    args = ap.parse_args(argv)
    checkout = Path(args.checkout)
    data_dir = Path(args.data) if args.data else checkout / "data"
    if args.preview_thejobsapi:
        if args.describe or args.record:
            ap.error("preview cannot be combined with --describe or --record")
        mode, title = args.preview_thejobsapi
        key = ""
        if mode == "account":
            key = os.getenv("THEJOBSAPI_KEY") or load_env_file(checkout / ".env").get("THEJOBSAPI_KEY", "")
        try:
            label, jobs = preview(http_get, mode, title, key)
        except (HTTPStatus, PreviewError) as e:
            ap.error(f"The Jobs API: {e}")
        except (OSError, KeyError, TypeError, AttributeError, ValueError):
            ap.error("Could not read The Jobs API reply")
        print(f"{label}, showing {len(jobs)}")
        for job in jobs:
            print(f"{job['title']} | {job['company']} | {job['location']} | {job['link']}")
        return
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
    fetch = recorder(http_get, args.record) if args.record else http_get
    for line in collect(checkout, today, data_dir, env, fetch=fetch):
        print(line)


if __name__ == "__main__":
    main()
