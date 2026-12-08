"""Agent pipeline: the mechanical steps around the Vacancy Analyst, the Match Scorer and the judge.

The agents judge narrow questions; this script prepares their input, checks their JSON, runs the
gates, computes the score, the verdict and how certain it is, writes the report and records
decisions. See docs/spec_v1.md.

Usage:
  python3 scripts/pipeline.py prepare --run-date 2026-12-01 --n 3     # a vacancy from a collector run
  python3 scripts/pipeline.py prepare --file advert.md [--id NAME]    # an advert saved as text
  python3 scripts/pipeline.py check-profile
  python3 scripts/pipeline.py profile-status                          # entries, open questions, audits
  python3 scripts/pipeline.py check-audit PREFIX                      # the profile-auditor's audit.json
  python3 scripts/pipeline.py check-analysis WORK_ID
  python3 scripts/pipeline.py gate WORK_ID [--override]               # stage 0: clear-cut skips
  python3 scripts/pipeline.py check-match WORK_ID                     # stage 2: score, verdict, report
  python3 scripts/pipeline.py check-judge WORK_ID                     # stage 3, only when uncertain
  python3 scripts/pipeline.py decide WORK_ID apply|skip [--note TEXT] [--auto]
  python3 scripts/pipeline.py eval                                    # demo runs against examples/golden/

Options for every command: --profile DIR (default: profile/, else examples/alex/), --work DIR (default
work/), --data DIR (collector output, default data/), --repo DIR (where settings/ is, default this
checkout). Exit code 1 when a check fails.

Files per vacancy, in work/<work_id>/:
  vacancy.md     prepare          the advert: header lines, then the text
  meta.json      prepare          where it came from
  analysis.json  Vacancy Analyst  checked by check-analysis
  gate.json      gate             which gates fired, and whether the person overrode them
  match.json     Match Scorer     checked by check-match
  judge.json     verdict-judge    checked by check-judge
  result.json    gate, check-match, check-judge: verdict, score, certainty, features
  report.md      the same three: for the person at CP1
work/decisions.jsonl: one line per decision, with the features. A skip also adds the link to
settings/exclude.txt, so the collector stops listing the vacancy.
"""

import argparse
import hashlib
import itertools
import json
import re
import sys
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import profile_store as P  # noqa: E402
import schema_check as V  # noqa: E402

REPO = HERE.parent
SCHEMAS = REPO / "pipeline" / "schemas"
WORK_ID = re.compile(r"^[a-z0-9][a-z0-9-]*$")
HEADER_KEYS = ("Company", "Location", "Link", "Source")
RESULT_VERSION = 5
AGENTS = REPO / ".claude" / "agents"
# Categories never scored as skills. Code checks them against the profile (logistics()); the Scorer
# gives conflicts only for role and hard_no.
LOGISTICS = ("location", "work_mode", "salary", "right_to_work")
FORCED_HARD = ("right_to_work", "hard_no")                       # conflicts always hard
STATUS_SHARE = {"met": 1, "missing": 0, "unknown": 0}             # partial: weights.partial_factor
IMPORTANCE_RANK = {"minor": 0, "standard": 1, "core": 2}
UNKNOWN_LIMIT = 0.2                                               # unknown weight share that is uncertain
# Salary periods compared with search.min_salary (yearly): month x 12. A day or hour rate is not
# turned into a year: the number of working days is a guess, so it stays unknown.
YEARLY = {"year": 1, "month": 12}
CURRENCY_ALIASES = {"£": "gbp", "pound": "gbp", "pounds": "gbp", "€": "eur", "euro": "eur", "euros": "eur",
                    "$": "usd", "us$": "usd"}
COUNTRY_ALIASES = {"united kingdom": "uk", "great britain": "uk", "britain": "uk", "england": "uk",
                   "scotland": "uk", "wales": "uk", "northern ireland": "uk", "gb": "uk",
                   "united states": "us", "united states of america": "us", "usa": "us"}


class Failed(Exception):
    """A check failed; args[0] is the list of errors."""


# ---- prepare

def slug(text, limit=40):
    s = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return s[:limit].rstrip("-") or "vacancy"


def vacancy_md(title, fields, text):
    head = [f"# {title}"] + [f"{k}: {fields[k.lower()]}" for k in HEADER_KEYS if fields.get(k.lower())]
    return "\n".join(head) + "\n\n## Advert\n\n" + text.strip() + "\n"


def parse_advert_file(text):
    """Title and header fields from a file in vacancy.md format; plain text gives no header."""
    lines = text.splitlines()
    title, fields, start = "", {}, 0
    if lines and lines[0].startswith("# "):
        title, start = lines[0][2:].strip(), 1
        while start < len(lines):
            m = re.match(r"^(\w+):\s*(.*)$", lines[start])
            if not (m and m.group(1) in HEADER_KEYS):
                break
            fields[m.group(1).lower()] = m.group(2).strip()
            start += 1
    body = "\n".join(lines[start:]).strip()
    body = re.sub(r"^## Advert\s*", "", body).strip()
    return title, fields, body


def new_work(work, work_id, md, meta, force):
    if not WORK_ID.match(work_id):
        raise Failed([f"work id {work_id!r}: lower-case letters, digits and - only"])
    folder = Path(work) / work_id
    if folder.exists() and not force:
        raise Failed([f"{folder} already exists: one vacancy, one folder (--force starts it again)"])
    folder.mkdir(parents=True, exist_ok=True)
    for old in ("analysis.json", "gate.json", "match.json", "evidence.json", "judge.json", "result.json",
                "report.md"):
        (folder / old).unlink(missing_ok=True)
    (folder / "vacancy.md").write_text(md)
    (folder / "meta.json").write_text(json.dumps(meta, indent=1, ensure_ascii=False) + "\n")
    return folder


def prepare_from_run(work, data, run_date, n, force=False):
    path = Path(data) / f"candidates_{run_date}.jsonl"
    if not path.exists():
        raise Failed([f"{path} not found: use the date of a collection"])
    rows = [json.loads(l) for l in path.read_text().splitlines() if l.strip()]
    row = next((r for r in rows if r.get("n") == n), None)
    if row is None:
        raise Failed([f"no candidate {n} in {path.name} ({len(rows)} candidates)"])
    text = ""
    desc = Path(data) / f"descriptions_{run_date}.jsonl"
    if desc.exists():
        for line in desc.read_text().splitlines():
            if line.strip() and json.loads(line).get("key") == row.get("key"):
                text = json.loads(line)["description"]
    if not text:
        text = row.get("snippet", "")
    if not text.strip():
        raise Failed([f"candidate {n} has no description or snippet"])
    fields = {"company": row.get("company", ""), "location": row.get("location", ""),
              "link": row.get("link", ""), "source": row.get("source", "")}
    work_id = f"{run_date}-n{n}"
    meta = {"work_id": work_id, "from": "collector", "run_date": run_date, "n": n,
            "key": row.get("key", ""), "title": row.get("title", ""), **fields,
            "full_description": text != row.get("snippet", ""), "prepared": date.today().isoformat()}
    return new_work(work, work_id, vacancy_md(row.get("title", ""), fields, text), meta, force)


def prepare_from_file(work, path, work_id=None, force=False):
    path = Path(path)
    title, fields, body = parse_advert_file(path.read_text())
    if not body:
        raise Failed([f"{path}: no advert text"])
    work_id = work_id or slug(path.stem)
    meta = {"work_id": work_id, "from": "file", "file": str(path), "title": title or path.stem,
            **{k.lower(): fields.get(k.lower(), "") for k in HEADER_KEYS},
            "prepared": date.today().isoformat()}
    return new_work(work, work_id, vacancy_md(title or path.stem, fields, body), meta, force)


# ---- checks

def norm(text):
    text = text.lower()
    for a, b in (("\u2018", "'"), ("\u2019", "'"), ("\u201c", '"'), ("\u201d", '"'),
                 ("\u2013", "-"), ("\u2014", "-"), ("\u00a0", " ")):
        text = text.replace(a, b)
    text = re.sub(r"[*_`]", "", text)
    return re.sub(r"\s+", " ", text).strip()


def load_json(path, schema_name, work_id, key="work_id"):
    if not path.exists():
        raise Failed([f"{path} not found"])
    try:
        value = json.loads(path.read_text())
    except json.JSONDecodeError as e:
        raise Failed([f"{path.name}: not valid JSON: {e}"])
    errors = V.errors(value, json.loads((SCHEMAS / schema_name).read_text()))
    if not errors and value[key] != work_id:
        errors.append(f"$.{key} is {value[key]!r}, expected {work_id!r}")
    if errors:
        raise Failed([f"{path.name} {e}" for e in errors])
    return value


def sequential(ids, prefix, where):
    nums = [int(i[len(prefix):]) for i in ids if i.startswith(prefix)]
    if nums != list(range(1, len(nums) + 1)):
        return [f"{where}: {prefix} IDs must run {prefix}1, {prefix}2, ... in order, got "
                f"{[prefix + str(n) for n in nums]}"]
    return []


def analysis_errors(a, advert):
    errors = []
    reqs = a["requirements"]
    ids = [r["id"] for r in reqs]
    if len(set(ids)) < len(ids):
        errors.append("requirements: duplicate IDs")
    errors += sequential(ids, "E", "requirements") + sequential(ids, "D", "requirements")
    for r in reqs:
        if (r["id"][0] == "E") != (r["kind"] == "essential"):
            errors.append(f"{r['id']}: kind {r['kind']} does not fit the ID (E = essential, D = desirable)")
    if not any(r["kind"] == "essential" for r in reqs):
        errors.append("requirements: at least one essential (E1) is needed")
    if all(r["category"] in LOGISTICS for r in reqs):
        errors.append(f"requirements: at least one must be a skill, tool, experience, education or other "
                      f"({', '.join(LOGISTICS)} are not scored)")
    errors += sequential([f["id"] for f in a["red_flags"]], "RF", "red_flags")
    text = norm(advert)
    quotes = [(r["id"], r["quote"]) for r in reqs] + [("role", a["role"]["quote"])]
    quotes += [("level", q) for q in a["level"]["quotes"]]
    quotes += [("logistics", q) for q in a["logistics"]["quotes"]]
    quotes += [(f["id"], f["quote"]) for f in a["red_flags"]]
    for where, q in quotes:
        if norm(q) not in text:
            errors.append(f"{where}: quote not found in vacancy.md (copy words exactly, one line): {q[:80]!r}")
    for k in a["keywords"]:
        for rid in k["req_ids"]:
            if rid not in ids:
                errors.append(f"keyword {k['term']!r}: {rid} is not a requirement")
    salary = a["logistics"]["salary"]
    if None not in (salary["min"], salary["max"]) and salary["min"] > salary["max"]:
        errors.append("logistics.salary: min is above max")
    return errors


def check_analysis(work, work_id):
    folder = Path(work) / work_id
    a = load_json(folder / "analysis.json", "analysis.schema.json", work_id)
    errors = analysis_errors(a, (folder / "vacancy.md").read_text())
    if errors:
        raise Failed([f"analysis.json {e}" for e in errors])
    return a


def match_errors(m, a, items, target_roles=None):
    errors = []
    targets = [norm(r) for r in (target_roles or [])]
    for c in m["conflicts"]:
        if c["field"] in LOGISTICS:
            errors.append(f"conflicts: {c['field']} is checked by code from analysis.json; leave it out")
        elif c["field"] == "role" and not targets:
            errors.append("conflicts: role needs search.target_roles in the profile; there are none")
        elif c["field"] == "role" and norm(a["role"]["text"]) in targets:
            errors.append(f"conflicts: role {a['role']['text']!r} is one of your target roles, not a conflict")
    kinds = {r["id"]: r["kind"] for r in a["requirements"]}
    seen = [x["req_id"] for x in m["assessments"]]
    for rid in kinds:
        if seen.count(rid) != 1:
            errors.append(f"{rid}: assessed {seen.count(rid)} times, must be exactly once")
    for rid in set(seen) - set(kinds):
        errors.append(f"{rid}: not a requirement in analysis.json")
    for x in m["assessments"]:
        for ref in x["evidence"]:
            if ref not in items:
                errors.append(f"{x['req_id']}: evidence {ref} does not exist in the profile")
        if x["status"] in ("met", "partial"):
            proof = [r for r in x["evidence"] if items.get(r, {}).get("kind") in ("fact", "bullet")]
            if not proof:
                errors.append(f"{x['req_id']}: {x['status']} needs at least one fact or bullet ID as evidence")
            banned = [r for r in x["evidence"] if items.get(r, {}).get("kind") == "dont"]
            if banned:
                errors.append(f"{x['req_id']}: {', '.join(banned)} is a 'Do not say' item and cannot "
                              f"support {x['status']}")
    for s in m["strengths"]:
        for ref in s["evidence"]:
            if ref not in items:
                errors.append(f"strength {s['text'][:40]!r}: evidence {ref} does not exist in the profile")
    for g in m["gaps"]:
        for rid in g["req_ids"]:
            if rid not in kinds:
                errors.append(f"gap {g['text'][:40]!r}: {rid} is not a requirement")
    fields = [c["field"] for c in m["conflicts"]]
    for f in sorted({f for f in fields if fields.count(f) > 1}):
        errors.append(f"conflicts: {f} appears more than once")
    return errors


def load_checked_profile(profile_dir):
    profile, errors = P.load_profile(profile_dir)
    if errors:
        raise Failed([f"profile {profile_dir}: {e}" for e in errors])
    return profile


def short_hash(data):
    return hashlib.sha256(data).hexdigest()[:10]


def agent_version(name):
    """The model named in the agent card and a hash of the card: a changed prompt gets a new hash."""
    card = AGENTS / f"{name}.md"
    if not card.exists():
        return None
    model = re.search(r"^model:\s*(\S+)", card.read_text(), re.M)
    return {"model": model.group(1) if model else None, "card": short_hash(card.read_bytes())}


def versions(manifest, a, m=None, j=None):
    """What produced a result, so decisions can be compared across changes: the schema of each agent's
    output, the agent cards and models, the code that computes gates and score, and the profile's
    search and scoring settings (a hash: the settings stay in the profile)."""
    ran = [("analysis", "vacancy-analyst", a), ("match", "match-scorer", m), ("judge", "verdict-judge", j)]
    settings = json.dumps({k: manifest[k] for k in ("search", "scoring")}, sort_keys=True).encode()
    return {"result": RESULT_VERSION,
            "schemas": {stage: out["schema_version"] for stage, _, out in ran if out},
            "agents": {agent: agent_version(agent) for _, agent, out in ran if out},
            "code": short_hash(Path(__file__).read_bytes()),
            "settings": short_hash(settings)}


def shown_profile(profile_dir):
    shown = Path(profile_dir).resolve()
    return str(shown.relative_to(REPO) if shown.is_relative_to(REPO) else shown)


# ---- logistics: checked by code, never by an agent

def currency_key(text):
    t = norm(text or "")
    return CURRENCY_ALIASES.get(t, t)


def logistics(a, search, overridden=()):
    """Each logistics field of the advert against the profile's search settings:
    [{field, status, severity (conflicts only), note}], status compatible | conflict | unknown.
    Unknown is its own answer: when the advert does not say, nothing is assumed either way.
    A conflict on a field whose gate the person overrode is soft: they accepted it."""
    lg = a["logistics"]
    out = []

    def add(field, status, note, severity=None):
        item = {"field": field, "status": status, "note": note}
        if status == "conflict":
            item["severity"] = "soft" if field in overridden else severity
            if field in overridden:
                item["note"] += " (gate overridden by the person)"
        out.append(item)

    # right to work
    allowed = {country_key(c) for c in search["right_to_work"]}
    country, sponsor = lg["country"], lg["sponsorship"]
    inside = bool(country) and country_key(country) in allowed
    if sponsor == "offered":
        add("right_to_work", "compatible", "the advert offers sponsorship")
    elif sponsor == "not_offered" and (search["needs_sponsorship"] or (country and not inside)):
        why = "you need sponsorship" if search["needs_sponsorship"] else f"the job is in {country}, outside {search['right_to_work']}"
        add("right_to_work", "conflict", f"{why}, and the advert says sponsorship is not offered", "hard")
    elif inside and not search["needs_sponsorship"]:
        add("right_to_work", "compatible", f"the job is in {country}, in your right_to_work")
    elif not country:
        add("right_to_work", "unknown", "the advert does not say the country")
    else:
        add("right_to_work", "unknown", f"the job is in {country}; the advert does not say whether it sponsors"
            + (" and you need sponsorship" if search["needs_sponsorship"] else f", and {country} is outside "
               f"{search['right_to_work']}"))

    # location: only an office has one
    mode, days = lg["work_mode"], lg["office_days_per_week"]
    office = mode in ("onsite", "hybrid") or (days or 0) >= 1
    places = [p for p in search["locations"] if norm(p) != "remote"]
    if mode == "remote" and not (days or 0):
        add("location", "compatible", "fully remote")
    elif not office:
        add("location", "unknown", "the advert does not say whether there is an office to attend")
    elif not lg["locations"]:
        add("location", "unknown", f"{mode} work, but the advert names no office town")
    elif in_places(lg, places):
        add("location", "compatible", f"office in {', '.join(lg['locations'])}, in your locations {places}")
    elif search["relocate"]:
        add("location", "conflict", f"office in {', '.join(lg['locations'])}, outside your locations {places}; "
            "you would relocate", "soft")
    elif mode == "hybrid" and days is None:
        # the gate lets this pass: how often the office is needed is not said
        add("location", "conflict", f"hybrid with an office in {', '.join(lg['locations'])}, outside your "
            f"locations {places}; office days not stated", "soft")
    else:
        add("location", "conflict", f"office in {', '.join(lg['locations'])}, outside your locations {places}, "
            "and relocate is false", "hard")

    # work mode and office days, one field
    accepted, most = search["work_modes"], search["max_office_days"]
    if mode == "unclear":
        add("work_mode", "unknown", "the advert does not say remote, hybrid or on site")
    elif mode not in accepted:
        add("work_mode", "conflict", f"{mode}; your work modes are {accepted}", "soft")
    elif days is not None and days > most:
        add("work_mode", "conflict", f"{days} office days a week; you accept up to {most}", "soft")
    elif mode == "hybrid" and days is None and most < 5:
        add("work_mode", "unknown", f"hybrid, office days not stated; you accept up to {most}")
    else:
        add("work_mode", "compatible", mode + (f", {days} office days a week" if days else ""))

    # salary against search.min_salary (yearly, in search.salary_currency)
    s, floor, cur = lg["salary"], search["min_salary"], search["salary_currency"]
    top = s["max"] if s["max"] is not None else s["min"]
    if floor <= 0:
        add("salary", "compatible", "no minimum salary in your profile")
    elif top is None:
        add("salary", "unknown", "no salary in the advert")
    elif s["period"] not in YEARLY:
        add("salary", "unknown", f"a rate per {s['period'] or 'unstated period'}; not compared with your "
            f"yearly minimum {cur} {floor:,}")
    elif s["currency"] and currency_key(s["currency"]) != currency_key(cur):
        add("salary", "unknown", f"in {s['currency']}; your minimum is in {cur}, not converted")
    else:
        yearly = top * YEARLY[s["period"]]
        shown = f"up to {cur} {yearly:,.0f} a year" + ("" if s["period"] == "year" else f" ({s['period']} x 12)")
        if yearly < floor:
            add("salary", "conflict", f"{shown}, below your minimum {cur} {floor:,}", "soft")
        else:
            add("salary", "compatible", f"{shown}, at or above your minimum {cur} {floor:,}")
    return out


# ---- stage 0: gates

def level_gap(real, levels):
    """Steps from the highest level in levels up to real; None when real is unclear."""
    if real not in P.LADDER:
        return None
    return P.LADDER.index(real) - max(P.LADDER.index(lv) for lv in levels)


def below_levels(real, levels):
    return real in P.LADDER and P.LADDER.index(real) < min(P.LADDER.index(lv) for lv in levels)


def country_key(text):
    t = norm(text).rstrip(".")
    return COUNTRY_ALIASES.get(t, t)


def in_places(lg, places):
    """The advert's office is in one of the places: a town named in it, or a country (UK) that is the
    job's country."""
    if lg["country"] and any(country_key(p) == country_key(lg["country"]) for p in places):
        return True
    return any(has_words(p, loc) or has_words(loc, p) for p in places for loc in lg["locations"])


def has_words(phrase, text):
    """phrase appears in text as whole words; both compared after norm()."""
    return re.search(r"(?<!\w)" + re.escape(norm(phrase)) + r"(?!\w)", norm(text)) is not None


def gates(a, search, advert):
    """The gates that fire: [{gate, reason}]. Only clear cases; anything unclear passes."""
    fired = []
    lg = a["logistics"]
    if lg["sponsorship"] == "not_offered":
        allowed = {country_key(c) for c in search["right_to_work"]}
        if search["needs_sponsorship"]:
            fired.append({"gate": "right_to_work",
                          "reason": "you need sponsorship and the advert says it is not offered"})
        elif lg["country"] and country_key(lg["country"]) not in allowed:
            fired.append({"gate": "right_to_work",
                          "reason": f"the job is in {lg['country']}, outside your right_to_work "
                                    f"{search['right_to_work']}, and sponsorship is not offered"})
    for phrase in search["hard_no"]:
        if phrase.strip() and has_words(phrase, advert):
            fired.append({"gate": "hard_no", "reason": f"the advert says \"{phrase}\" (in your hard_no)"})
    real = a["level"]["real"]
    gap = level_gap(real, search["levels"])
    if gap is not None and gap > search["level_stretch"]:
        top = max(search["levels"], key=P.LADDER.index)
        fired.append({"gate": "level",
                      "reason": f"real level {real} is {gap} steps above your highest level {top} "
                                f"(level_stretch {search['level_stretch']})"})
    office = lg["work_mode"] == "onsite" or (lg["office_days_per_week"] or 0) >= 1
    places = [p for p in search["locations"] if norm(p) != "remote"]
    if office and lg["locations"] and not search["relocate"]:
        if not in_places(lg, places):
            fired.append({"gate": "location",
                          "reason": f"office presence in {', '.join(lg['locations'])}, not in your "
                                    f"locations {places}, and relocate is false"})
    return fired


def run_gate(work, work_id, profile_dir, override=False):
    """Stage 0. Writes gate.json; when a gate fires (and no override), also result.json and report.md."""
    folder = Path(work) / work_id
    profile = load_checked_profile(profile_dir)
    a = check_analysis(work, work_id)
    search, scoring = profile["manifest"]["search"], profile["manifest"]["scoring"]
    fired = gates(a, search, (folder / "vacancy.md").read_text())
    for old in ("result.json", "report.md", "evidence.json", "judge.json"):
        (folder / old).unlink(missing_ok=True)
    state = {"work_id": work_id, "fired": fired, "override": bool(fired) and override}
    (folder / "gate.json").write_text(json.dumps(state, indent=1, ensure_ascii=False) + "\n")
    if fired and not override:
        features = dict.fromkeys(FEATURES)
        features["level_gap"] = level_gap(a["level"]["real"], search["levels"])
        checks = logistics(a, search)
        features["logistics_unknown"] = sum(c["status"] == "unknown" for c in checks)
        hard = [f"{g['gate']}: {g['reason']}" for g in fired]
        result = {"schema_version": RESULT_VERSION, "work_id": work_id, "profile": shown_profile(profile_dir),
                  "stage": "gate", "verdict": "skip", "formula_verdict": "skip", "score": None,
                  "certain": True, "uncertain_reasons": [], "gates": fired, "gate_overridden": False,
                  "conflicts": [{"field": g["gate"], "severity": "hard", "note": g["reason"], "by": "gate"}
                                for g in fired],
                  "logistics": checks,
                  "hard_conflicts": hard, "core_missing": [], "reasons": [f"stopped at the gate: {h}" for h in hard],
                  "features": features, "auto_skip_allowed": bool(scoring["auto_skip_hard_conflicts"]),
                  "judge": None, "versions": versions(profile["manifest"], a)}
        write_result(folder, a, None, result, profile["items"])
    return state


# ---- stage 2: aggregation

FEATURES = ("fit", "fit_known", "fit_ceiling", "score", "core_missing", "essential_met_share",
            "desirable_met_share", "unknown_share", "unknown_can_change", "soft_conflicts", "hard_conflicts", "level_gap", "role_conflict", "steps_to_change",
            "logistics_unknown")
ROLE_CONFLICT = {None: 0, "soft": 1, "hard": 2}                    # the feature: none, a neighbour, another line
# One step of a status: what a second Scorer run could plausibly say instead.
STEPS_SHOWN = 2                                                    # steps tried for the report and the feature
NEXT_STATUS = {"met": ("partial",), "partial": ("met", "missing"), "missing": ("partial",), "unknown": ("partial",)}


def steps_to_change(a, m, manifest, verdict, limit, overridden=()):
    """The fewest status steps (on different requirements, at most limit) that change the formula
    verdict, as (count, [(req_id, from, to)], new verdict); None when the verdict holds."""
    scored = {r["id"] for r in a["requirements"] if r["category"] not in LOGISTICS}
    steps = [(x["req_id"], x["status"], s) for x in m["assessments"] if x["req_id"] in scored
             for s in NEXT_STATUS[x["status"]]]
    for k in range(1, limit + 1):
        for combo in itertools.combinations(steps, k):
            if len({s[0] for s in combo}) < k:
                continue
            new = {s[0]: s[2] for s in combo}
            m2 = {"assessments": [{**x, "status": new.get(x["req_id"], x["status"])} for x in m["assessments"]],
                  "conflicts": m["conflicts"]}
            v = aggregate(a, m2, manifest, robust=False, overridden=overridden)["verdict"]
            if v != verdict:
                return k, list(combo), v
    return None


def aggregate(a, m, manifest, robust=True, overridden=()):
    """Score, formula verdict, certainty and features from the analysis, the match and the profile.
    overridden: the gates the person overrode; their logistics conflicts count as soft."""
    search, scoring = manifest["search"], manifest["scoring"]
    w = scoring["weights"]
    status = {x["req_id"]: x["status"] for x in m["assessments"]}
    scored = [r for r in a["requirements"] if r["category"] not in LOGISTICS]

    def weight(r):
        return w[r["importance"]] * (w["desirable_factor"] if r["kind"] == "desirable" else 1)

    def got(r):
        st = status[r["id"]]
        return weight(r) * (w["partial_factor"] if st == "partial" else STATUS_SHARE[st])

    def share(rs):
        total = sum(weight(r) for r in rs)
        return round(sum(got(r) for r in rs) / total, 3) if total else None

    total = sum(weight(r) for r in scored)
    fit = 100 * sum(got(r) for r in scored) / total if total else 0.0
    unknown = [r for r in scored if status[r["id"]] == "unknown"]
    unknown_weight = sum(weight(r) for r in unknown)
    unknown_share = unknown_weight / total if total else 0.0
    # Fit and evidence are two things: unknown counts as 0 in the score (it is not shown), but "the
    # profile says nothing" is not "the candidate lacks it". fit_known: the fit on what the profile
    # answers; fit_ceiling: the fit if every unknown were met.
    known = total - unknown_weight
    fit_known = 100 * sum(got(r) for r in scored if r not in unknown) / known if known else None
    fit_ceiling = fit + (100 * unknown_weight / total if total else 0.0)

    conflicts = [{"field": c["field"], "severity": "hard" if c["field"] in FORCED_HARD else c["severity"],
                  "note": c["note"], "by": "scorer"} for c in m["conflicts"]]
    checks = logistics(a, search, overridden)
    conflicts += [{"field": c["field"], "severity": c["severity"], "note": c["note"], "by": "code"}
                  for c in checks if c["status"] == "conflict"]
    unknown_logistics = [c for c in checks if c["status"] == "unknown"]
    real = a["level"]["real"]
    gap = level_gap(real, search["levels"])
    if gap is not None and gap > 0:
        top = max(search["levels"], key=P.LADDER.index)
        conflicts.append({"field": "level", "severity": "soft", "by": "code",
                          "note": f"real level {real} is {gap} step{'s' if gap > 1 else ''} above your "
                                  f"highest level {top}"})
    elif below_levels(real, search["levels"]):
        conflicts.append({"field": "level", "severity": "soft", "by": "code",
                          "note": f"real level {real} is below your levels {search['levels']}"})
    hard = [c for c in conflicts if c["severity"] == "hard"]
    soft = [c for c in conflicts if c["severity"] == "soft"]

    core_missing = [r["id"] for r in scored if r["kind"] == "essential" and r["importance"] == "core"
                    and status[r["id"]] == "missing"]
    role = next((c["severity"] for c in conflicts if c["field"] == "role"), None)
    apply_min, stretch_min = scoring["apply_min"], scoring["stretch_min"]

    def judge_score(f):
        s = max(0, round(f - w["soft_conflict_penalty"] * len(soft)))
        v = "apply" if s >= apply_min else "stretch" if s >= stretch_min else "skip"
        # a missing core essential, or a role that is only a neighbour of yours, is never a plain apply
        cap = v == "apply" and (bool(core_missing) or role == "soft") and not hard
        return s, ("skip" if hard else "stretch" if cap else v), cap

    score, verdict, capped = judge_score(fit)
    ceiling_verdict = judge_score(fit_ceiling)[1]
    unknown_can_change = bool(unknown) and ceiling_verdict != verdict

    uncertain = []
    if not hard:
        for name, t in (("apply_min", apply_min), ("stretch_min", stretch_min)):
            if abs(score - t) < w["uncertainty_margin"]:
                uncertain.append(f"score {score} is within {w['uncertainty_margin']} of {name} {t}")
        if unknown_share > UNKNOWN_LIMIT:
            uncertain.append(f"requirements with status unknown carry {round(100 * unknown_share)}% of the weight")
        if capped and core_missing:
            uncertain.append(f"score {score} is apply, but core essential {', '.join(core_missing)} is missing")
        if capped and role == "soft":
            uncertain.append(f"score {score} is apply, but the role {a['role']['text']!r} is not one of "
                             f"your target roles {search['target_roles']}")
    change = None
    if robust and not hard:
        change = steps_to_change(a, m, manifest, verdict, STEPS_SHOWN, overridden)
        if change and change[0] <= w["uncertainty_steps"]:
            k, combo, other = change
            what = ", ".join(f"{i} {s} -> {n}" for i, s, n in combo)
            uncertain.append(f"the verdict becomes {other} if {what} ({k} step{'s' if k > 1 else ''}; "
                             "another Scorer run can differ this much)")

    line = f"score {score} of 100: fit {round(fit)}"
    if soft:
        line += f" minus {w['soft_conflict_penalty']} × {len(soft)} soft conflict{'s' if len(soft) > 1 else ''}"
    reasons = [line + f" (apply from {apply_min}, stretch from {stretch_min})"]
    reasons += [f"hard conflict: {c['field']}: {c['note']}" for c in hard]
    if core_missing:
        reasons.append(f"core essential missing: {', '.join(core_missing)} (verdict at most stretch)")
    if role == "soft":
        reasons.append(f"role {a['role']['text']!r} is a neighbour of your target roles, not one of them "
                       "(verdict at most stretch)")
    reasons += [f"soft conflict: {c['field']}: {c['note']}" for c in soft]
    if unknown:
        ids = ", ".join(r["id"] for r in unknown)
        line = (f"evidence: the profile answers {round(100 * (1 - unknown_share))}% of the requirement weight"
                + (f", and on that part the fit is {round(fit_known)}" if fit_known is not None else "")
                + f"; unknown: {ids} (counted as 0, up to {round(fit_ceiling - fit)} more points of fit "
                  "if met)")
        reasons.append(line)
        if unknown_can_change:
            reasons.append(f"worth asking the candidate about {ids}: if met, the verdict becomes "
                           f"{ceiling_verdict}")
    if unknown_logistics:
        reasons.append("not checked, the advert does not say enough: "
                       + "; ".join(f"{c['field']} ({c['note']})" for c in unknown_logistics))
    if robust and not hard:
        if change:
            k, combo, other = change
            what = ", ".join(f"{i} {s} -> {n}" for i, s, n in combo)
            reasons.append(f"stability: the verdict becomes {other} with {k} status step{'s' if k > 1 else ''} "
                           f"({what})")
        else:
            reasons.append(f"stability: the verdict holds for any {STEPS_SHOWN} status steps")

    features = {"fit": round(fit, 1), "fit_known": None if fit_known is None else round(fit_known, 1),
                "fit_ceiling": round(fit_ceiling, 1), "score": score, "core_missing": len(core_missing),
                "essential_met_share": share([r for r in scored if r["kind"] == "essential"]),
                "desirable_met_share": share([r for r in scored if r["kind"] == "desirable"]),
                "unknown_share": round(unknown_share, 3), "unknown_can_change": unknown_can_change,
                "soft_conflicts": len(soft),
                "hard_conflicts": len(hard), "level_gap": gap, "role_conflict": ROLE_CONFLICT[role],
                "steps_to_change": change[0] if change else None,
                "logistics_unknown": len(unknown_logistics)}
    return {"verdict": verdict, "formula_verdict": verdict, "score": score, "certain": not uncertain,
            "uncertain_reasons": uncertain, "conflicts": conflicts, "logistics": checks,
            "hard_conflicts": [f"{c['field']}: {c['note']}" for c in hard], "core_missing": core_missing,
            "reasons": reasons, "features": features,
            "auto_skip_allowed": bool(hard) and bool(scoring["auto_skip_hard_conflicts"])}


def gate_state(folder, work_id):
    path = folder / "gate.json"
    if not path.exists():
        raise Failed([f"{work_id}: no gate.json, run gate first"])
    g = json.loads(path.read_text())
    if g["fired"] and not g["override"]:
        names = ", ".join(x["gate"] for x in g["fired"])
        raise Failed([f"{work_id}: stopped at the gate ({names}); `gate {work_id} --override` sends it "
                      "on to the Match Scorer"])
    return g


def check_match(work, work_id, profile_dir):
    folder = Path(work) / work_id
    profile = load_checked_profile(profile_dir)
    a = check_analysis(work, work_id)
    g = gate_state(folder, work_id)
    m = load_json(folder / "match.json", "match.schema.json", work_id)
    errors = match_errors(m, a, profile["items"], profile["manifest"]["search"]["target_roles"])
    if errors:
        raise Failed([f"match.json {e}" for e in errors])
    for old in ("evidence.json", "judge.json"):
        (folder / old).unlink(missing_ok=True)
    result = {"schema_version": RESULT_VERSION, "work_id": work_id, "profile": shown_profile(profile_dir),
              "stage": "formula", "gates": g["fired"], "gate_overridden": bool(g["fired"]),
              **aggregate(a, m, profile["manifest"],
                          overridden={x["gate"] for x in g["fired"]} if g["override"] else ()),
              "judge": None, "versions": versions(profile["manifest"], a, m)}
    write_result(folder, a, m, result, profile["items"])
    if not result["certain"]:
        bundle = evidence_bundle(work_id, m, profile)
        (folder / "evidence.json").write_text(json.dumps(bundle, indent=1, ensure_ascii=False) + "\n")
    return result


def compare_matches(a, m1, m2, manifest):
    """What differs between two Scorer runs on the same analysis, and what each difference costs."""
    r1, r2 = aggregate(a, m1, manifest, robust=False), aggregate(a, m2, manifest, robust=False)
    imp = {r["id"]: r["importance"] + (" logistics" if r["category"] in LOGISTICS else "") for r in a["requirements"]}
    s1 = {x["req_id"]: x for x in m1["assessments"]}
    lines = [f"run 1: {r1['verdict']} {r1['score']}; run 2: {r2['verdict']} {r2['score']}"]
    same = 0
    for x in m2["assessments"]:
        i, old = x["req_id"], s1[x["req_id"]]
        if old["status"] == x["status"]:
            same += 1
            continue
        alone = {"assessments": [{**y, "status": x["status"]} if y["req_id"] == i else y for y in m1["assessments"]],
                 "conflicts": m1["conflicts"]}
        cost = aggregate(a, alone, manifest, robust=False)["score"] - r1["score"]
        lines.append(f"{i} ({imp[i]}): {old['status']} -> {x['status']}, {cost:+d} points; "
                     f"evidence {sorted(old['evidence'])} -> {sorted(x['evidence'])}")
    lines.append(f"same status: {same} of {len(m2['assessments'])}")
    c1 = {(c["field"], c["severity"]) for c in m1["conflicts"]}
    c2 = {(c["field"], c["severity"]) for c in m2["conflicts"]}
    if c1 != c2:
        lines.append(f"conflicts: {sorted(c1)} -> {sorted(c2)}")
    return lines


# ---- stage 3: judge

def cited_ids(m):
    """Every profile ID the Scorer cited, in order: assessments first, then strengths."""
    found = [ref for x in m["assessments"] for ref in x["evidence"]]
    found += [ref for s in m.get("strengths", []) for ref in s["evidence"]]
    return list(dict.fromkeys(found))


def evidence_bundle(work_id, m, profile):
    """The text of every profile item the Scorer cited, with the entry it comes from (job, project,
    course; dates) and its sources in the interview (CV, P). A cited bullet brings the facts it relies
    on. The judge reads this instead of the experience files: enough to see whether a fact really
    carries the status the Scorer gave, without re-reading the whole profile."""
    items, entries = profile["items"], {e["id"]: e for e in profile["manifest"]["experience"]}
    cited = cited_ids(m)
    used_by = {}
    for x in m["assessments"]:
        for ref in x["evidence"]:
            used_by.setdefault(ref, []).append(x["req_id"])
    order = list(cited)
    for ref in cited:
        order += [f for f in items[ref].get("relies_on", []) if f in items and f not in order]
    sources = {}
    for interview in profile["interviews"].values():
        for row in interview["rows"]:
            for ref in row["ids"]:
                sources.setdefault(ref, set()).update(row["sources"])
    out = [{"id": ref, "kind": items[ref]["kind"], "text": items[ref]["text"], "entry": items[ref]["entry"],
            "sources": sorted(sources.get(ref, ())), "relies_on": items[ref].get("relies_on", []),
            "cited_for": used_by.get(ref, []), "cited": ref in cited} for ref in order]
    shown = dict.fromkeys(x["entry"] for x in out)
    return {"schema_version": 1, "work_id": work_id,
            "entries": {e: {k: entries.get(e, {}).get(k, "") for k in ("title", "org", "type", "start", "end")}
                        for e in shown},
            "items": out}


def judge_errors(j, a, result, items, cited=None):
    """cited: the profile IDs in match.json; when given, the judge may cite no other profile ID."""
    errors = []
    case = {r["id"] for r in a["requirements"]} | {f["id"] for f in a["red_flags"]}
    known = case | set(items)
    for i, r in enumerate(j["reasons"], 1):
        for ref in r["refs"]:
            if ref not in known:
                errors.append(f"reason {i}: {ref} is not a requirement, red flag or profile ID")
            elif cited is not None and ref not in case and ref not in cited:
                errors.append(f"reason {i}: {ref} is not among the profile IDs the Scorer cited "
                              "(evidence.json)")
    if j["verdict"] == "apply" and result["hard_conflicts"]:
        errors.append("verdict apply with a hard conflict is not allowed")
    agrees = j["verdict"] == result["formula_verdict"]
    if j["agrees_with_formula"] != agrees:
        errors.append(f"agrees_with_formula must be {str(agrees).lower()}: the formula says "
                      f"{result['formula_verdict']}, the judge {j['verdict']}")
    return errors


def check_judge(work, work_id, profile_dir):
    folder = Path(work) / work_id
    profile = load_checked_profile(profile_dir)
    a = check_analysis(work, work_id)
    if not (folder / "result.json").exists():
        raise Failed([f"{work_id}: no result.json, run check-match first"])
    result = json.loads((folder / "result.json").read_text())
    if result["stage"] == "gate":
        raise Failed([f"{work_id}: stopped at the gate; the judge needs a match"])
    if result["certain"]:
        raise Failed([f"{work_id}: the formula is certain; the judge runs only when it is not"])
    m = load_json(folder / "match.json", "match.schema.json", work_id)
    j = load_json(folder / "judge.json", "judge.schema.json", work_id)
    errors = judge_errors(j, a, result, profile["items"], set(cited_ids(m)))
    if errors:
        raise Failed([f"judge.json {e}" for e in errors])
    result.update(stage="judge", verdict=j["verdict"],
                  judge={k: j[k] for k in ("verdict", "confidence", "reasons", "agrees_with_formula")},
                  versions=versions(profile["manifest"], a, m, j))
    write_result(folder, a, m, result, profile["items"])
    return result


# ---- report

def cell(text):
    return str(text).replace("|", "\\|").replace("\n", " ")


def salary_text(s):
    if s["min"] is None and s["max"] is None:
        return ""
    amount = "–".join(f"{v:,.0f}" for v in (s["min"], s["max"]) if v is not None)
    return " ".join(x for x in (s["currency"] or "", amount, f"a {s['period']}" if s["period"] else "") if x)


def report(meta, a, m, result, items):
    lg = a["logistics"]
    mode = lg["work_mode"]
    if lg["office_days_per_week"] is not None and mode != "remote":
        mode += f", {lg['office_days_per_week']} office days a week"
    where = ", ".join(lg["locations"]) or meta.get("location", "")
    head = [x for x in (meta.get("company", ""), where, mode, salary_text(lg["salary"])) if x]
    lines = [f"# {meta.get('title', meta['work_id'])}", "", " · ".join(head), ""]
    if meta.get("link"):
        lines += [f"Link: {meta['link']}", ""]
    wid = meta["work_id"]
    if result["stage"] == "gate":
        lines += ["## Verdict: SKIP (stopped at the gate)", ""]
        lines += [f"- {g['gate']}: {g['reason']}" for g in result["gates"]] + [""]
        lines += ["The Match Scorer did not run. To score it anyway: "
                  f"`python3 scripts/pipeline.py gate {wid} --override`, then the Match Scorer.", ""]
    elif result["stage"] == "judge":
        j = result["judge"]
        lines += [f"## Recommended: {j['verdict'].upper()} (judge, {j['confidence']} confidence)", ""]
        lines += [f"- {r['text']} ({', '.join(r['refs'])})" for r in j["reasons"]] + [""]
        lines += [f"Formula: {result['formula_verdict'].upper()} {result['score']}/100, uncertain: "
                  + "; ".join(result["uncertain_reasons"]) + ".", ""]
        lines += [f"- {r}" for r in result["reasons"]] + [""]
    else:
        lines += [f"## Verdict: {result['verdict'].upper()} ({result['score']}/100)", ""]
        lines += [f"- {r}" for r in result["reasons"]] + [""]
        if result["certain"]:
            lines += ["The formula is certain.", ""]
        else:
            lines += ["Uncertain: " + "; ".join(result["uncertain_reasons"])
                      + ". Next: the verdict-judge.", ""]
    if result["gate_overridden"]:
        lines += ["Gate overridden by the person: "
                  + "; ".join(f"{g['gate']}: {g['reason']}" for g in result["gates"]), ""]
    if result["auto_skip_allowed"]:
        lines += ["Auto-skip is allowed by the profile (hard conflict).", ""]
    lines += [f"Role: {a['role']['text']} (\"{a['role']['quote']}\")", "",
              f"Level: stated {a['level']['stated']}, real {a['level']['real']}. {a['level']['note']}", "",
              f"Vacancy: {a['summary']}", ""]
    if m:
        lines += [f"Match: {m['summary']}", "", "## Requirements", "",
                  "| ID | Requirement | Weight | Status | Evidence | Note |", "|---|---|---|---|---|---|"]
        by_req = {x["req_id"]: x for x in m["assessments"]}
        for r in a["requirements"]:
            x = by_req[r["id"]]
            ev = "<br>".join(f"{i}: {items[i]['text'][:120]}" for i in x["evidence"])
            weight = "not scored" if r["category"] in LOGISTICS else r["importance"]
            lines.append(f"| {r['id']} | {cell(r['text'])} | {weight} | {x['status']} | {cell(ev)} | "
                         f"{cell(x['note'])} |")
    else:
        lines += ["## Requirements", "", "| ID | Requirement | Weight |", "|---|---|---|"]
        lines += [f"| {r['id']} | {cell(r['text'])} | "
                  f"{'not scored' if r['category'] in LOGISTICS else r['importance']} |" for r in a["requirements"]]
    if result.get("logistics"):
        lines += ["", "## Logistics (checked by code)", "", "| Field | Status | Note |", "|---|---|---|"]
        lines += [f"| {c['field']} | {c['status'] + (' (' + c['severity'] + ')' if c['status'] == 'conflict' else '')}"
                  f" | {cell(c['note'])} |" for c in result["logistics"]]
    if m and result["conflicts"]:
        lines += ["", "## Conflicts", "", "| Field | Severity | From | Note |", "|---|---|---|---|"]
        lines += [f"| {c['field']} | {c['severity']} | {c['by']} | {cell(c['note'])} |" for c in result["conflicts"]]
    if a["red_flags"]:
        lines += ["", "## Red flags", ""]
        lines += [f"- {f['id']} {f['type']}: \"{f['quote']}\". {f['note']}" for f in a["red_flags"]]
    if m and m["strengths"]:
        lines += ["", "## Strengths", ""]
        lines += [f"- {s['text']} ({', '.join(s['evidence'])})" for s in m["strengths"]]
    if m and m["gaps"]:
        lines += ["", "## Gaps", ""]
        lines += [f"- {g['text']} ({', '.join(g['req_ids'])})" for g in m["gaps"]]
    lines += ["", "---", f"Profile: {result['profile']}. Decide: "
              f"`python3 scripts/pipeline.py decide {wid} apply|skip`", ""]
    return "\n".join(lines)


def write_result(folder, a, m, result, items):
    (folder / "result.json").write_text(json.dumps(result, indent=1, ensure_ascii=False) + "\n")
    meta = json.loads((folder / "meta.json").read_text())
    (folder / "report.md").write_text(report(meta, a, m, result, items))


# ---- decide

def decide(work, repo, work_id, choice, note="", auto=False, today=None):
    folder = Path(work) / work_id
    if not (folder / "result.json").exists():
        raise Failed([f"{work_id}: no result.json, run gate and check-match first"])
    result = json.loads((folder / "result.json").read_text())
    meta = json.loads((folder / "meta.json").read_text())
    if auto and not (choice == "skip" and result["auto_skip_allowed"]):
        raise Failed([f"{work_id}: auto is only for a skip with a hard conflict and "
                      "auto_skip_hard_conflicts = true; this one needs the person"])
    log = Path(work) / "decisions.jsonl"
    judge = result.get("judge") or {}
    entry = {"work_id": work_id, "decision": choice, "by": "auto" if auto else "person",
             "verdict": result["verdict"], "stage": result["stage"], "formula_verdict": result["formula_verdict"],
             "judge_verdict": judge.get("verdict"), "certain": result["certain"], "score": result["score"],
             "features": result["features"], "title": meta.get("title", ""), "company": meta.get("company", ""),
             "link": meta.get("link", ""), "note": note, "date": (today or date.today()).isoformat(),
             "versions": result.get("versions")}
    with open(log, "a") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    done = [f"{choice} recorded in {log}"]
    if choice == "skip":
        link = meta.get("link", "")
        exclude = Path(repo) / "settings" / "exclude.txt"
        if not link:
            done.append("no link, nothing added to settings/exclude.txt")
        else:
            text = exclude.read_text() if exclude.exists() else ""
            if any(line.split("#", 1)[0].strip() == link for line in text.splitlines()):
                done.append(f"already in {exclude}")
            else:
                exclude.parent.mkdir(parents=True, exist_ok=True)
                sep = "" if not text or text.endswith("\n") else "\n"
                comment = f"{meta.get('title', '')}, {meta.get('company', '')}".strip(", ")
                with open(exclude, "a") as f:
                    f.write(f"{sep}{link}  # {work_id}: {comment}\n")
                done.append(f"link added to {exclude}")
    return done


# ---- eval

def eval_golden(work, golden_dir):
    """Compare the demo runs with examples/golden/*.json. Returns lines; a line starting FAIL, NOT RUN or STALE fails.

    Golden keys: work_id, advert, essential_any (lists of words, one must appear in an essential),
    level_real (allowed), verdict (one or a list), and optionally stage (gate | formula | judge, or a list),
    certain (true | false), role_conflict (allowed: none | soft | hard; not checked when the gate stopped it),
    importance ({word: allowed importances of the most important requirement whose text has it}),
    not_met (words no met requirement may mention) and missing (words whose requirements must all be
    missing: a neighbouring tool is not partial).

    A run made by older code (result.json of another format) is reported STALE and not checked: its
    fields may be missing or mean something else. The other golden files are still checked."""
    out = []
    for g_path in sorted(Path(golden_dir).glob("*.json")):
        g = json.loads(g_path.read_text())
        folder = Path(work) / g["work_id"]
        if not (folder / "result.json").exists():
            out.append(f"NOT RUN {g['work_id']}: no result.json (prepare --file {g['advert']} "
                       f"--id {g['work_id']}, then the steps in /vacancy)")
            continue
        result = json.loads((folder / "result.json").read_text())
        made = result.get("schema_version")
        if made != RESULT_VERSION or not (folder / "analysis.json").exists():
            why = (f"result.json is format {made}, the code writes {RESULT_VERSION}" if made != RESULT_VERSION
                   else "no analysis.json")
            out.append(f"STALE {g['work_id']}: {why}; run it again (prepare --file {g['advert']} "
                       f"--id {g['work_id']}, then the steps in /vacancy)")
            continue
        a = json.loads((folder / "analysis.json").read_text())
        match_path = folder / "match.json"
        m = json.loads(match_path.read_text()) if result["stage"] != "gate" and match_path.exists() else None
        ess = " | ".join(norm(r["text"] + " " + r["quote"]) for r in a["requirements"]
                         if r["kind"] == "essential")
        checks = []
        for words in g["essential_any"]:
            checks.append((any(w in ess for w in words), f"an essential mentions one of {words}"))
        checks.append((a["level"]["real"] in g["level_real"], f"real level {a['level']['real']} in {g['level_real']}"))
        allowed = g["verdict"] if isinstance(g["verdict"], list) else [g["verdict"]]
        checks.append((result["verdict"] in allowed, f"verdict {result['verdict']}, expected {g['verdict']}"))
        if "stage" in g:
            stages = g["stage"] if isinstance(g["stage"], list) else [g["stage"]]
            checks.append((result["stage"] in stages, f"stage {result['stage']}, expected {g['stage']}"))
        if "certain" in g:
            checks.append((result["certain"] == g["certain"],
                           f"formula certain {result['certain']}, expected {g['certain']}"))
        if "role_conflict" in g and result["stage"] != "gate":
            got = {0: "none", 1: "soft", 2: "hard"}[result["features"]["role_conflict"]]
            checks.append((got in g["role_conflict"], f"role conflict {got}, expected {g['role_conflict']}"))
        for word, levels in g.get("importance", {}).items():
            # the main requirement about the word: the most important one that mentions it
            found = [r for r in a["requirements"] if word in norm(r["text"])]
            top = max(found, key=lambda r: IMPORTANCE_RANK[r["importance"]]) if found else None
            got = f"{top['id']} {top['importance']}" if top else "no requirement"
            checks.append((bool(top) and top["importance"] in levels, f"importance of {word!r} in {levels}: {got}"))
        reqs = {r["id"]: norm(r["text"] + " " + r["quote"]) for r in a["requirements"]}
        by_id = {r["id"]: r for r in a["requirements"]}
        for trap in g.get("not_met", []):
            if m is None:
                continue
            hits = [x for x in m["assessments"] if trap in reqs[x["req_id"]] and x["status"] == "met"]
            checks.append((not hits, f"no requirement about {trap!r} is met"))
        for word in g.get("missing", []):
            if m is None:
                continue
            found = [x for x in m["assessments"] if word in norm(by_id[x["req_id"]]["text"])]
            got = [f"{x['req_id']} {x['status']}" for x in found] or "no requirement"
            checks.append((bool(found) and all(x["status"] == "missing" for x in found),
                           f"a requirement about {word!r} is missing: {got}"))
        for ok, what in checks:
            out.append(f"{'ok  ' if ok else 'FAIL'} {g['work_id']}: {what}")
    return out


# ---- profile: audit and status (docs/spec_v1.md, section 16)

def entry_dir(profile, prefix):
    for e in profile["manifest"].get("experience", []):
        if e.get("id") == prefix:
            return (Path(profile["dir"]) / e["knowledge"]).parent
    raise Failed([f"no experience entry {prefix!r} in the profile"])


def check_audit(profile_dir, prefix):
    profile = load_checked_profile(profile_dir)
    path = entry_dir(profile, prefix) / "audit.json"
    audit = load_json(path, "audit.schema.json", prefix, key="entry")
    errors = sequential([f["id"] for f in audit["findings"]], "A", "findings")
    for f in audit["findings"]:
        item = profile["items"].get(f["target"])
        if item is None:
            errors.append(f"{f['id']}: {f['target']} is not an ID in the profile")
        elif item["entry"] != prefix:
            errors.append(f"{f['id']}: {f['target']} belongs to entry {item['entry']}, not {prefix}")
    if errors:
        raise Failed([f"audit.json {e}" for e in errors])
    return audit


def profile_status(profile_dir):
    """Lines: one per entry, then the problems. Works on a profile that does not pass yet."""
    profile, errors = P.load_profile(profile_dir)
    lines = [f"profile {profile_dir}"]
    items = profile["items"].values()
    for e in profile["manifest"].get("experience", []):
        prefix = e.get("id", "?")
        mine = [i["kind"] for i in items if i["entry"] == prefix]
        parts = [f"{mine.count('fact')} facts, {mine.count('bullet')} bullets, {mine.count('dont')} do-not-say"]
        interview = profile["interviews"].get(prefix)
        parts.append(f"interview: {len(interview['open'])} open questions, {len(interview['later'])} to ask later"
                     if interview else "no interview")
        try:
            audit_path = entry_dir(profile, prefix) / "audit.json"
        except Failed:
            audit_path = None
        if audit_path and audit_path.exists():
            try:
                findings = json.loads(audit_path.read_text()).get("findings", [])
                undecided = sum("decision" not in f for f in findings)
                parts.append(f"audit: {len(findings)} findings, {undecided} undecided")
            except json.JSONDecodeError:
                parts.append("audit: not valid JSON")
        else:
            parts.append("no audit")
        lines.append(f"  {prefix:<4} {e.get('title', '')}: " + "; ".join(parts))
    lines.append(f"errors: {len(errors)}, warnings: {len(profile['warnings'])}")
    lines += [f"  error: {x}" for x in errors] + [f"  warning: {x}" for x in profile["warnings"]]
    return lines, not errors


# ---- command line

def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--profile")
    ap.add_argument("--work", default=str(REPO / "work"))
    ap.add_argument("--data", default=str(REPO / "data"))
    ap.add_argument("--repo", default=str(REPO))
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("prepare")
    p.add_argument("--run-date")
    p.add_argument("--n", type=int)
    p.add_argument("--file")
    p.add_argument("--id")
    p.add_argument("--force", action="store_true")
    sub.add_parser("check-profile")
    sub.add_parser("profile-status")
    sub.add_parser("check-audit").add_argument("entry")
    for name in ("check-analysis", "check-match", "check-judge"):
        sub.add_parser(name).add_argument("work_id")
    gp = sub.add_parser("gate")
    gp.add_argument("work_id")
    gp.add_argument("--override", action="store_true")
    d = sub.add_parser("decide")
    d.add_argument("work_id")
    d.add_argument("choice", choices=["apply", "skip"])
    d.add_argument("--note", default="")
    d.add_argument("--auto", action="store_true")
    sub.add_parser("eval")
    c = sub.add_parser("compare")
    c.add_argument("work_id")
    c.add_argument("other", help="another match.json for the same analysis, e.g. a copy of an earlier run")
    args = ap.parse_args(argv)
    profile_dir = P.find_profile(args.repo, args.profile)
    report_path = Path(args.work) / getattr(args, "work_id", "") / "report.md"
    try:
        if args.cmd == "prepare":
            if args.file and not (args.run_date or args.n):
                folder = prepare_from_file(args.work, args.file, args.id, args.force)
            elif args.run_date and args.n and not args.file:
                folder = prepare_from_run(args.work, args.data, args.run_date, args.n, args.force)
            else:
                raise Failed(["prepare needs either --run-date and --n, or --file"])
            print(f"prepared {folder / 'vacancy.md'}")
            print(f"next: Vacancy Analyst on {folder / 'vacancy.md'} -> {folder / 'analysis.json'}")
        elif args.cmd == "check-profile":
            profile = load_checked_profile(profile_dir)
            kinds = [i["kind"] for i in profile["items"].values()]
            print(f"profile {profile_dir} ok: {len(profile['manifest']['experience'])} entries, "
                  f"{kinds.count('fact')} facts, {kinds.count('bullet')} bullets, {kinds.count('dont')} do-not-say")
            for w in profile["warnings"]:
                print(f"  warning: {w}")
        elif args.cmd == "profile-status":
            lines, ok = profile_status(profile_dir)
            print("\n".join(lines))
            if not ok:
                return 1
        elif args.cmd == "check-audit":
            audit = check_audit(profile_dir, args.entry)
            undecided = sum("decision" not in f for f in audit["findings"])
            print(f"audit {args.entry} ok: {len(audit['findings'])} findings, {undecided} waiting for the person")
        elif args.cmd == "check-analysis":
            a = check_analysis(args.work, args.work_id)
            ess = sum(r["kind"] == "essential" for r in a["requirements"])
            core = sum(r["importance"] == "core" for r in a["requirements"] if r["category"] not in LOGISTICS)
            print(f"analysis ok: {ess} essential, {len(a['requirements']) - ess} desirable, {core} core, "
                  f"{len(a['red_flags'])} red flags, real level {a['level']['real']}")
            print(f"next: gate {args.work_id}")
        elif args.cmd == "gate":
            state = run_gate(args.work, args.work_id, profile_dir, args.override)
            if not state["fired"]:
                print(f"gate passed. next: Match Scorer with profile {profile_dir}")
            elif state["override"]:
                print("gate overridden (" + ", ".join(g["gate"] for g in state["fired"])
                      + f"). next: Match Scorer with profile {profile_dir}")
            else:
                print("gate stopped: " + "; ".join(f"{g['gate']}: {g['reason']}" for g in state["fired"]))
                print(f"report: {report_path} (CP1: the person decides)")
        elif args.cmd == "check-match":
            r = check_match(args.work, args.work_id, profile_dir)
            print(f"match ok: {r['verdict']} {r['score']}/100, "
                  + ("certain" if r["certain"] else "uncertain: " + "; ".join(r["uncertain_reasons"]))
                  + (f"; hard conflicts: {'; '.join(r['hard_conflicts'])}" if r["hard_conflicts"] else "")
                  + ("; auto-skip allowed" if r["auto_skip_allowed"] else ""))
            if not r["certain"]:
                print(f"next: verdict-judge on {args.work_id}")
            print(f"report: {report_path} (CP1: the person decides)")
        elif args.cmd == "check-judge":
            r = check_judge(args.work, args.work_id, profile_dir)
            print(f"judge ok: recommends {r['verdict']} ({r['judge']['confidence']} confidence); "
                  f"formula {r['formula_verdict']} {r['score']}/100")
            print(f"report: {report_path} (CP1: the person decides)")
        elif args.cmd == "decide":
            for line in decide(args.work, args.repo, args.work_id, args.choice, args.note, args.auto):
                print(line)
        elif args.cmd == "compare":
            folder = Path(args.work) / args.work_id
            profile = load_checked_profile(profile_dir)
            a = check_analysis(args.work, args.work_id)
            runs = []
            for path in (Path(args.other), folder / "match.json"):
                m = load_json(path, "match.schema.json", args.work_id)
                errors = match_errors(m, a, profile["items"], profile["manifest"]["search"]["target_roles"])
                if errors:
                    raise Failed([f"{path} {e}" for e in errors])
                runs.append(m)
            print(f"run 1: {args.other}; run 2: {folder / 'match.json'}")
            print("\n".join(compare_matches(a, runs[0], runs[1], profile["manifest"])))
        elif args.cmd == "eval":
            lines = eval_golden(args.work, Path(args.repo) / "examples" / "golden")
            print("\n".join(lines) or "no golden files")
            if any(l.startswith(("FAIL", "NOT RUN", "STALE")) for l in lines):
                return 1
    except Failed as e:
        print(f"{args.cmd} failed:", file=sys.stderr)
        for err in e.args[0]:
            print(f"  - {err}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
