"""How well the Vacancy Analyst reads real adverts: hand labels against its analysis.json.

  python3 evals/extraction.py pick --data DIR [--random 15] [--seed 1]   # random adverts, blank labels
  python3 evals/extraction.py add --data DIR --key KEY [--key KEY ...]    # hand-picked hard adverts
  python3 evals/extraction.py hard --data DIR                             # list hard-looking adverts
  python3 evals/extraction.py status
  python3 evals/extraction.py run [--runs 2] [--model sonnet] [--id ID]  # labelled adverts only
  python3 evals/extraction.py score                                       # report.md in the set

Options: --set DIR (default evals/extraction/, git-ignored: real adverts are other people's text).
examples/extraction/ is an invented set with ready runs: `score --set examples/extraction` shows a
report without any AI.

One folder per advert: vacancy.md (as `pipeline.py prepare` writes it), meta.json, label.toml (the
person's answers, written before any run), links.toml (optional, after scoring: requirement matches the quotes did not find),
runs/<n>.json (one Analyst run each).

Blind labelling: `run` refuses an advert whose label is not `done = true`, and `score` flags a label
changed after its runs. What is measured, and why, is in docs/extraction_eval.md. `run` costs tokens
on your Claude plan (`claude -p`); not for CI. Everything else is plain Python.
"""

import argparse
import difflib
import hashlib
import json
import math
import random
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
import tomllib
from collections import Counter
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
sys.path.insert(0, str(REPO / "scripts"))
sys.path.insert(0, str(HERE))
import pipeline as PL  # noqa: E402
import synthetic as SY  # noqa: E402

SET = REPO / "evals" / "extraction"
CARD = REPO / ".claude" / "agents" / "vacancy-analyst.md"
SCHEMA = REPO / "pipeline" / "schemas" / "analysis.schema.json"
Failed = SY.Failed
CHECK_FAILED = (SY.Failed, PL.Failed)   # pipeline.py raises its own Failed

ANALYST_FLAGS = [
    "--permission-mode", "dontAsk",
    "--setting-sources", "project",
    "--strict-mcp-config",
    "--tools", "Read,Write",
    # Checked with probes: Edit(...) is what lets the Write tool create a file; Write(...) alone does not.
    "--allowedTools", "Write(./work/**)", "Edit(./work/**)",
]

WORK_MODES = ("remote", "hybrid", "onsite", "unclear")
SPONSORSHIP = ("offered", "not_offered", "unclear")
PERIODS = ("year", "month", "day", "hour")
LEVELS = ("entry", "junior", "mid", "senior", "lead", "unclear")
FIELDS = ("work_mode", "office_days", "sponsorship", "country", "locations",
          "salary_min", "salary_max", "salary_currency", "salary_period", "level", "role")
WEIGHTS = {"core": 3, "standard": 2, "minor": 1}   # the template's defaults (profile.example.toml)
DESIRABLE = 0.5
TOWN = "<town>"                                    # replaced by the commonest labelled office town

# Invented search settings, so the decision check depends on nobody's profile (docs/extraction_eval.md).
BASE = {"right_to_work": ["UK"], "needs_sponsorship": False, "relocate": False, "min_salary": 0,
        "salary_currency": "GBP", "hard_no": [], "work_modes": ["remote", "hybrid", "onsite"],
        "max_office_days": 5, "levels": ["entry", "junior"], "level_stretch": 1, "locations": ["UK"]}
PRESETS = {
    "strict": {"locations": [TOWN], "work_modes": ["remote", "hybrid"], "max_office_days": 2,
               "min_salary": 30000},
    "relaxed": {"relocate": True},
    "visa": {"relocate": True, "needs_sponsorship": True},
    "mid": {"locations": [TOWN], "max_office_days": 3, "levels": ["junior", "mid"]},
}

LABEL_TEMPLATE = """\
# Fill this in from vacancy.md BEFORE any run: `run` refuses the advert until done = true.
# Rules (docs/extraction_eval.md): what the advert does not say stays unclear / empty; the advert
# text wins over the header lines; base salary only (no bonus, OTE or benefits).
done = false
note = ""                          # anything odd: a header that disagrees with the text, an agency

[logistics]
work_mode = "unclear"              # remote | hybrid | onsite | unclear
# office_days_per_week = 2         # only when the advert gives a number
sponsorship = "unclear"            # offered | not_offered | unclear
# country = "UK"                   # only when the advert (or its header) says it
locations = []                     # office towns, e.g. ["Bristol"]; [] when none is named

# [logistics.salary]               # only when the advert gives a salary
# min = 30000                      # "up to 40k": leave min out, max = 40000
# max = 35000                      # one figure: min = max
# currency = "GBP"
# period = "year"                  # year | month | day | hour

[level]
real = "unclear"                   # entry | junior | mid | senior | lead | unclear: what the text asks

[role]
accepted = []                      # role names you would accept, without level: ["data engineer"]

# One block per ESSENTIAL requirement (skills, tools, experience; not location, salary or visa).
# quote: copied word for word from one line of vacancy.md. core: the role is built on it.
# [[requirement]]
# quote = "Strong SQL"
# core = true
"""


# ---- small helpers

def wilson(k, n, z=1.96):
    """95% Wilson interval for k successes in n."""
    if not n:
        return (0.0, 1.0)
    p = k / n
    d = 1 + z * z / n
    mid = (p + z * z / (2 * n)) / d
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (max(0.0, mid - half), min(1.0, mid + half))


def share(k, n):
    if not n:
        return "–"
    lo, hi = wilson(k, n)
    return f"{k}/{n} ({100 * k / n:.0f}%, {100 * lo:.0f}–{100 * hi:.0f}%)"


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()[:12] if path.exists() else None


def slug_key(key):
    return re.sub(r"[^a-z0-9]+", "-", key.lower()).strip("-")


def adverts(set_dir):
    return sorted(p for p in Path(set_dir).iterdir() if (p / "vacancy.md").exists()) if Path(set_dir).exists() else []


# ---- picking adverts from collector output

def collected(data):
    """{key: (row, text, run_date)} for every advert with a full text in data/, the latest run winning."""
    data, out = Path(data), {}
    for cand in sorted(data.glob("candidates_*.jsonl")):
        run_date = cand.stem.removeprefix("candidates_")
        texts = {}
        desc = data / f"descriptions_{run_date}.jsonl"
        if desc.exists():
            for line in desc.read_text().splitlines():
                if line.strip():
                    d = json.loads(line)
                    texts[d["key"]] = d.get("description", "")
        for line in cand.read_text().splitlines():
            if line.strip():
                row = json.loads(line)
                text = texts.get(row.get("key"), "")
                if text.strip():
                    out[row["key"]] = (row, text, run_date)
    if not out:
        raise Failed([f"{data}: no candidates_*.jsonl with full descriptions"])
    return out


def add_advert(set_dir, key, row, text, run_date, part):
    folder = Path(set_dir) / slug_key(key)
    if folder.exists():
        raise Failed([f"{folder} already exists"])
    fields = {"company": row.get("company", ""), "location": row.get("location", ""),
              "link": row.get("link", ""), "source": row.get("source", "")}
    folder.mkdir(parents=True)
    (folder / "vacancy.md").write_text(PL.vacancy_md(row.get("title", ""), fields, text))
    meta = {"key": key, "part": part, "title": row.get("title", ""), "run_date": run_date, **fields}
    (folder / "meta.json").write_text(json.dumps(meta, indent=1, ensure_ascii=False) + "\n")
    (folder / "label.toml").write_text(LABEL_TEMPLATE)
    return folder


def pick(set_dir, data, n, seed):
    have = {json.loads((f / "meta.json").read_text())["key"] for f in adverts(set_dir)}
    pool = sorted(k for k in collected(data) if k not in have)
    if len(pool) < n:
        raise Failed([f"only {len(pool)} new adverts with a full text in {data}"])
    found = collected(data)
    return [add_advert(set_dir, k, *found[k], "random") for k in random.Random(seed).sample(pool, n)]


def add(set_dir, data, keys):
    found = collected(data)
    missing = [k for k in keys if k not in found]
    if missing:
        raise Failed([f"{k}: not in {data} with a full text" for k in missing])
    return [add_advert(set_dir, k, *found[k], "hard") for k in keys]


HARD_SIGNS = {
    "junior title, years asked": lambda t, x: "junior" in t and re.search(r"\b[2-9]\+? ?years?\b", x),
    "hybrid": lambda t, x: "hybrid" in x,
    "day rate": lambda t, x: re.search(r"per day|a day\b|daily rate|/day", x),
    "pro rata": lambda t, x: "pro rata" in x,
    "sponsorship": lambda t, x: re.search(r"sponsor|visa", x),
    "agency": lambda t, x: re.search(r"recruitment|our client|on behalf of", x),
    "bonus / OTE": lambda t, x: re.search(r"\bote\b|bonus", x),
}


def hard_candidates(data, set_dir):
    """Adverts with signs that make extraction hard, for the person to choose from."""
    have = {json.loads((f / "meta.json").read_text())["key"] for f in adverts(set_dir)}
    rows = []
    for key, (row, text, _) in collected(data).items():
        if key in have:
            continue
        t, x = (row.get("title") or "").lower(), text.lower()
        signs = [name for name, test in HARD_SIGNS.items() if test(t, x)]
        if signs:
            rows.append((len(signs), key, row.get("title", ""), row.get("location", ""), signs))
    return sorted(rows, key=lambda r: (-r[0], r[1]))


# ---- labels

def load_label(folder, name="label.toml", text=None):
    """The label, checked; errors name the field. text: check this TOML instead of the file."""
    path = folder / name
    try:
        lab = tomllib.loads(path.read_text() if text is None else text)
    except (OSError, tomllib.TOMLDecodeError) as e:
        raise Failed([f"{path}: {e}"])
    return check_label(lab, folder, path)


def check_label(lab, folder, path):
    errors = []
    lg = lab.get("logistics", {})
    if lg.get("work_mode", "unclear") not in WORK_MODES:
        errors.append(f"logistics.work_mode must be one of {WORK_MODES}")
    if lg.get("sponsorship", "unclear") not in SPONSORSHIP:
        errors.append(f"logistics.sponsorship must be one of {SPONSORSHIP}")
    days = lg.get("office_days_per_week")
    if days is not None and not (isinstance(days, int) and 0 <= days <= 5):
        errors.append("logistics.office_days_per_week must be 0-5")
    if not isinstance(lg.get("locations", []), list):
        errors.append("logistics.locations must be a list")
    s = lg.get("salary")
    if s is not None:
        if s.get("period") not in PERIODS:
            errors.append(f"logistics.salary.period must be one of {PERIODS}")
        if s.get("min") is None and s.get("max") is None:
            errors.append("logistics.salary needs min or max (leave the table out when there is no salary)")
    if lab.get("level", {}).get("real", "unclear") not in LEVELS:
        errors.append(f"level.real must be one of {LEVELS}")
    advert = PL.norm((folder / "vacancy.md").read_text())
    for i, r in enumerate(lab.get("requirement", []), 1):
        if not r.get("quote"):
            errors.append(f"requirement {i}: quote is empty")
        elif PL.norm(r["quote"]) not in advert:
            errors.append(f"requirement {i}: quote not found in vacancy.md: {r['quote'][:60]!r}")
        if r.get("kind", "essential") not in ("essential", "desirable"):
            errors.append(f"requirement {i}: kind must be essential or desirable")
    if lab.get("done") and not lab.get("requirement"):
        errors.append("done = true but no [[requirement]]")
    if errors:
        raise Failed([f"{path}: {e}" for e in errors])
    return lab


def reference(lab):
    """The label as the parts of analysis.json that gates() and logistics() read."""
    lg = lab.get("logistics", {})
    s = lg.get("salary") or {}
    return {"logistics": {
        "work_mode": lg.get("work_mode", "unclear"), "office_days_per_week": lg.get("office_days_per_week"),
        "sponsorship": lg.get("sponsorship", "unclear"), "country": lg.get("country"),
        "locations": list(lg.get("locations", [])),
        "salary": {"min": s.get("min"), "max": s.get("max"), "currency": s.get("currency"),
                   "period": s.get("period")}},
        "level": {"real": lab.get("level", {}).get("real", "unclear")}}


def links(folder):
    """links.toml: [[link]] label = N (1-based requirement), quote = the Analyst's quote."""
    path = folder / "links.toml"
    if not path.exists():
        return []
    return [(int(x["label"]), PL.norm(x["quote"])) for x in tomllib.loads(path.read_text()).get("link", [])]


# ---- running the Analyst

def card_prompt():
    """The agent card without its front matter: the Analyst's system prompt, as the subagent gets it."""
    return re.sub(r"\A---\n.*?\n---\n", "", CARD.read_text(), flags=re.S).strip() + "\n"


def run_one(folder, model="sonnet", runner=subprocess.run, home=None):
    """One Analyst run on folder/vacancy.md in a throwaway folder holding only the advert and the
    schema. One retry with the check errors, as /vacancy does. Returns the run record."""
    work_id = folder.name
    tmp = Path(tempfile.mkdtemp(prefix="extraction-")).resolve()
    cwd = tmp / "copy"
    (cwd / "work" / work_id).mkdir(parents=True)
    (cwd / "pipeline" / "schemas").mkdir(parents=True)
    shutil.copy(folder / "vacancy.md", cwd / "work" / work_id / "vacancy.md")
    shutil.copy(SCHEMA, cwd / "pipeline" / "schemas" / SCHEMA.name)
    (tmp / "prompt.md").write_text(card_prompt())
    out = cwd / "work" / work_id / "analysis.json"
    advert = (folder / "vacancy.md").read_text()
    session = SY.Session(cwd, ANALYST_FLAGS + ["--append-system-prompt-file", str(tmp / "prompt.md")], model, runner)
    record = {"model": model, "card": PL.agent_version("vacancy-analyst")["card"],
              "commit": SY.commit_of(REPO), "label": sha(folder / "label.toml"),
              "at": datetime.now().isoformat(timespec="seconds"), "retried": False, "ok": False}

    def check():
        try:
            a = PL.load_json(out, "analysis.schema.json", work_id)
        except PL.Failed as e:
            raise Failed(e.args[0])
        errors = PL.analysis_errors(a, advert)
        if errors:
            raise Failed(errors)
        return a

    try:
        record["reply"] = session.ask(f"Analyse one advert. Read `work/{work_id}/vacancy.md` and "
                    f"`pipeline/schemas/analysis.schema.json`, and write `work/{work_id}/analysis.json`.")
        try:
            record["analysis"], record["ok"] = check(), True
        except Failed as e:
            record["retried"] = True
            record["reply"] = session.ask("check-analysis found these errors. Fix analysis.json:\n"
                        + "\n".join(f"- {x}" for x in e.args[0]))
            try:
                record["analysis"], record["ok"] = check(), True
            except Failed as e2:
                record["errors"] = e2.args[0]
    except Failed as e:
        record["errors"] = e.args[0]
    finally:
        record["cost_usd"] = round(session.cost, 4)
        shutil.rmtree(tmp, ignore_errors=True)
        SY.forget([cwd], home)
    return record


def run(set_dir, runs=2, model="sonnet", only=None, runner=subprocess.run, home=None, log=print):
    """Bring every labelled advert up to `runs` runs. Unlabelled adverts are skipped, never run."""
    done = []
    for folder in adverts(set_dir):
        if only and folder.name != only:
            continue
        lab = load_label(folder)
        if not lab.get("done"):
            log(f"{folder.name}: label not done, skipped (label first: the run must not be seen before)")
            continue
        rdir = folder / "runs"
        rdir.mkdir(exist_ok=True)
        for n in range(len(list(rdir.glob("*.json"))) + 1, runs + 1):
            rec = run_one(folder, model, runner, home)
            (rdir / f"{n}.json").write_text(json.dumps(rec, indent=1, ensure_ascii=False) + "\n")
            log(f"{folder.name} run {n}: {'ok' if rec['ok'] else 'FAILED'}"
                f"{' after a retry' if rec['retried'] else ''}")
            done.append((folder.name, n, rec))
    return done


# ---- comparing fields

def empty(value):
    return value in (None, "unclear", [], "")


def towns(values, countries=()):
    """Office towns, without remote and without bare country names."""
    skip = {PL.country_key(c) for c in countries if c} | set(PL.COUNTRY_ALIASES.values())
    return [v for v in values if PL.norm(v) != "remote" and PL.country_key(v) not in skip]


def same_towns(want, got):
    hit = lambda a, b: PL.has_words(a, b) or PL.has_words(b, a)  # noqa: E731
    return all(any(hit(w, g) for g in got) for w in want) and all(any(hit(g, w) for w in want) for g in got)


def office_days(lg):
    """Office days, with a fully remote role's blank read as 0: "remote" and "0 days" say the same."""
    days = lg["office_days_per_week"]
    return 0 if days is None and lg["work_mode"] == "remote" else days


ROLE_WORDS = {"developer": "engineer", "programmer": "engineer"}


def role_key(text):
    """A role title for comparison: "Full Stack Developer" and "full-stack engineer" are one role."""
    words = PL.norm(text).replace("-", " ").split()
    return " ".join(ROLE_WORDS.get(w, w) for w in words)


def field_values(ref, a, lab):
    """{field: (label value, Analyst value, equal)}."""
    rl, al = ref["logistics"], a["logistics"]
    rs, as_ = rl["salary"], al["salary"]
    countries = (rl["country"], al["country"])
    want, got = towns(rl["locations"], countries), towns(al["locations"], countries)
    num = lambda x: None if x is None else float(x)  # noqa: E731
    cur = lambda x: PL.currency_key(x) if x else None  # noqa: E731
    out = {
        "work_mode": (rl["work_mode"], al["work_mode"], rl["work_mode"] == al["work_mode"]),
        "office_days": (rl["office_days_per_week"], al["office_days_per_week"],
                        office_days(rl) == office_days(al)),
        "sponsorship": (rl["sponsorship"], al["sponsorship"], rl["sponsorship"] == al["sponsorship"]),
        "country": (rl["country"], al["country"],
                    (PL.country_key(rl["country"]) if rl["country"] else None)
                    == (PL.country_key(al["country"]) if al["country"] else None)),
        "locations": (want, got, same_towns(want, got)),
        "salary_min": (rs["min"], as_["min"], num(rs["min"]) == num(as_["min"])),
        "salary_max": (rs["max"], as_["max"], num(rs["max"]) == num(as_["max"])),
        "salary_currency": (rs["currency"], as_["currency"], cur(rs["currency"]) == cur(as_["currency"])),
        "salary_period": (rs["period"], as_["period"], rs["period"] == as_["period"]),
        "level": (ref["level"]["real"], a["level"]["real"], ref["level"]["real"] == a["level"]["real"]),
    }
    accepted = lab.get("role", {}).get("accepted", [])
    if accepted:
        r = a["role"]["text"]
        ok = any(PL.has_words(role_key(x), role_key(r)) or PL.has_words(role_key(r), role_key(x))
                 for x in accepted)
        out["role"] = (accepted, r, ok)
    return out


def direction(want, got, equal):
    """correct | missed | invented | wrong."""
    if empty(want) and empty(got):
        return "correct"
    if equal:
        return "correct"
    if empty(got):
        return "missed"
    if empty(want):
        return "invented"
    return "wrong"


# ---- decisions: gates and logistics under the presets

def presets(town):
    out = {}
    for name, change in PRESETS.items():
        s = {**BASE, **change}
        s["locations"] = [town if x == TOWN else x for x in s["locations"]]
        out[name] = s
    return out


def decisions(a, search):
    """What the code decides from an analysis: the gates that fire and each logistics field's answer."""
    fired = {g["gate"] for g in PL.gates(a, search, "")}
    checks = {c["field"]: (c["status"], c.get("severity")) for c in PL.logistics(a, search)}
    return fired, checks


def decision_diffs(ref, a, searches):
    """[(preset, what, label side, Analyst side)] wherever the Analyst's output changes a decision."""
    out = []
    for name, search in searches.items():
        (rg, rc), (ag, ac) = decisions(ref, search), decisions(a, search)
        for g in sorted(rg ^ ag):
            out.append((name, f"gate {g}", "fires" if g in rg else "passes", "fires" if g in ag else "passes"))
        for f in sorted(set(rc) | set(ac)):
            if rc.get(f) != ac.get(f):
                show = lambda x: x[0] + (f" ({x[1]})" if x and x[1] else "") if x else "-"  # noqa: E731
                out.append((name, f, show(rc.get(f)), show(ac.get(f))))
    return out


def signature(a, searches):
    return {n: (sorted(g), sorted(c.items())) for n, s in searches.items() for g, c in [decisions(a, s)]}


# ---- requirements

def quotes_match(lq, aq):
    """Both quotes are word for word from the advert: one inside the other, or a shared run of words."""
    lq, aq = PL.norm(lq), PL.norm(aq)
    if lq in aq or aq in lq:
        return True
    lw, aw = lq.split(), aq.split()
    m = difflib.SequenceMatcher(None, lw, aw, autojunk=False).find_longest_match(0, len(lw), 0, len(aw))
    return m.size >= min(4, len(lw), len(aw))


def weight(importance, kind):
    return WEIGHTS[importance] * (DESIRABLE if kind == "desirable" else 1)


def compare_requirements(lab, a, extra_links=()):
    """Found, extra, core agreement and how the split moves each label item's share of the fit."""
    labels = [r for r in lab.get("requirement", [])]
    ess = [i for i, r in enumerate(labels) if r.get("kind", "essential") == "essential"]
    reqs = [r for r in a["requirements"] if r["category"] not in PL.LOGISTICS]
    matched = {i: [r for r in reqs if quotes_match(labels[i]["quote"], r["quote"])
                   or (i + 1, PL.norm(r["quote"])) in extra_links] for i in range(len(labels))}
    covered = {id(r) for rs in matched.values() for r in rs}
    a_ess = [r for r in reqs if r["kind"] == "essential"]
    out = {"label_essential": len(ess), "found": [], "not_found": [], "demoted": [],
           "extra": [r for r in a_ess if id(r) not in covered],
           "core_label": 0, "core_lost": [], "core_extra": [], "analyst_essential": len(a_ess), "shift": []}
    for i in ess:
        rs, core = matched[i], bool(labels[i].get("core"))
        out["core_label"] += core
        if not rs:
            out["not_found"].append(labels[i]["quote"])
            if core:
                out["core_lost"].append(labels[i]["quote"])
            continue
        out["found"].append(labels[i]["quote"])
        if all(r["kind"] == "desirable" for r in rs):
            out["demoted"].append(labels[i]["quote"])
        if core and not any(r["kind"] == "essential" and r["importance"] == "core" for r in rs):
            out["core_lost"].append(labels[i]["quote"])
    label_core = {id(r) for i in ess if labels[i].get("core") for r in matched[i]}
    out["core_extra"] = [r["quote"] for r in a_ess if r["importance"] == "core" and id(r) not in label_core]
    total_l = sum(weight("core" if labels[i].get("core") else "standard", "essential") for i in ess)
    total_a = sum(weight(r["importance"], r["kind"]) for r in reqs)
    for i in ess:
        if matched[i] and total_l and total_a:
            mine = weight("core" if labels[i].get("core") else "standard", "essential") / total_l
            theirs = sum(weight(r["importance"], r["kind"]) for r in matched[i]) / total_a
            out["shift"].append(100 * (theirs - mine))
    return out


# ---- scoring the set

def load_runs(folder):
    rdir = folder / "runs"
    return [json.loads(p.read_text()) for p in sorted(rdir.glob("*.json"), key=lambda p: int(p.stem))] \
        if rdir.exists() else []


def commonest_town(labels):
    c = Counter(t for lab in labels for t in lab.get("logistics", {}).get("locations", [])
                if PL.norm(t) != "remote")
    return c.most_common(1)[0][0] if c else "Bristol"


def score(set_dir):
    """Every labelled advert with runs, compared; returns (report markdown, summary dict)."""
    cases = []
    for folder in adverts(set_dir):
        lab = load_label(folder)
        if lab.get("done"):
            cases.append((folder, lab, json.loads((folder / "meta.json").read_text()), load_runs(folder)))
    if not cases:
        raise Failed([f"{set_dir}: no labelled adverts (done = true)"])
    town = commonest_town([c[1] for c in cases])
    searches = presets(town)
    rows = []
    for folder, lab, meta, runs in cases:
        ok = [r for r in runs if r.get("ok")]
        row = {"id": folder.name, "part": meta.get("part", "random"), "runs": len(runs), "ok_runs": len(ok),
               "failed_runs": len(runs) - len(ok), "edited": any(r.get("label") != sha(folder / "label.toml")
                                                                 for r in runs)}
        if ok:
            ref, a = reference(lab), ok[0]["analysis"]
            row["fields"] = {f: (*v, direction(*v)) for f, v in field_values(ref, a, lab).items()}
            row["decisions"] = decision_diffs(ref, a, searches)
            row["req"] = compare_requirements(lab, a, links(folder))
            if len(ok) > 1:
                sigs = [signature(r["analysis"], searches) for r in ok]
                row["stable"] = all(s == sigs[0] for s in sigs)
        rows.append(row)
    return render(rows, town, set_dir), rows


def part_rows(rows, part):
    return [r for r in rows if "fields" in r and (part == "all" or r["part"] == part)]


def render(rows, town, set_dir):
    scored = [r for r in rows if "fields" in r]
    parts = [p for p in ("random", "hard") if any(r["part"] == p for r in scored)]
    views = ["all"] + parts if len(parts) > 1 else ["all"]
    out = [f"# Extraction eval report", "",
           f"Set: `{set_dir}`; {datetime.now():%Y-%m-%d %H:%M}. Labelled adverts with a run: {len(scored)} "
           f"({', '.join(f'{p}: {sum(r['part'] == p for r in scored)}' for p in parts)}). "
           f"Runs: {sum(r['runs'] for r in rows)}, failed the checks after a retry: "
           f"{sum(r['failed_runs'] for r in rows)}.",
           "", "Each advert is scored on its first good run; further runs only measure stability. "
           "Intervals are 95% Wilson intervals.", ""]
    edited = [r["id"] for r in rows if r["edited"]]
    if edited:
        out += [f"**Labels changed after a run (not blind any more):** {', '.join(edited)}", ""]

    out += ["## Decision-changing errors", "",
            f"Presets (invented search settings; town = {town}): "
            + "; ".join(f"{n}" for n in PRESETS) + ". See docs/extraction_eval.md.", "",
            "| Part | Adverts with any | " + " | ".join(PRESETS) + " |", "|---|---|" + "---|" * len(PRESETS)]
    for v in views:
        rs = part_rows(rows, v)
        per = [share(sum(any(d[0] == n for d in r["decisions"]) for r in rs), len(rs)) for n in PRESETS]
        out.append(f"| {v} | {share(sum(bool(r['decisions']) for r in rs), len(rs))} | " + " | ".join(per) + " |")
    out.append("")

    for v in views:
        rs = part_rows(rows, v)
        out += [f"## Fields ({v})", "", "| Field | Correct | Missed | Invented | Wrong |", "|---|---|---|---|---|"]
        for f in FIELDS:
            ds = [r["fields"][f][3] for r in rs if f in r["fields"]]
            if ds:
                c = Counter(ds)
                out.append(f"| {f} | {share(c['correct'], len(ds))} | {c['missed']} | {c['invented']} | {c['wrong']} |")
        out.append("")

    out += ["## Requirements (essential)", "", "| Part | Found | Extra | Core lost | Core extra | "
            "Demoted to desirable | Items: Analyst / label | Worst share shift |", "|---|---|---|---|---|---|---|---|"]
    for v in views:
        rs = [r["req"] for r in part_rows(rows, v)]
        lab_n = sum(q["label_essential"] for q in rs)
        an_n = sum(q["analyst_essential"] for q in rs)
        shifts = [abs(s) for q in rs for s in q["shift"]]
        out.append(f"| {v} | {share(sum(len(q['found']) for q in rs), lab_n)} | "
                   f"{sum(len(q['extra']) for q in rs)} of {an_n} | "
                   f"{share(sum(len(q['core_lost']) for q in rs), sum(q['core_label'] for q in rs))} | "
                   f"{sum(len(q['core_extra']) for q in rs)} | {sum(len(q['demoted']) for q in rs)} | "
                   f"{an_n} / {lab_n} | {max(shifts):.0f} points |" if shifts else
                   f"| {v} | – | – | – | – | – | {an_n} / {lab_n} | – |")
    out += ["", "Share shift: how many points of the fit one label requirement is worth in the Analyst's "
            "split, minus what it is worth in the label's (core 3, other 2). It is how far the split alone "
            "moves the score when that requirement is missing.", ""]

    two = [r for r in scored if "stable" in r]
    if two:
        out += ["## Stability", "", f"Adverts whose runs agree on every gate and logistics answer, all "
                f"presets: {share(sum(r['stable'] for r in two), len(two))}.", ""]

    out += ["## Per advert", "", "Local only: quotes are advert text. Copy numbers, not quotes, to RESULTS.md.", ""]
    for r in rows:
        if "fields" not in r:
            out += [f"### {r['id']} ({r['part']}): no good run ({r['runs']} runs)", ""]
            continue
        out += [f"### {r['id']} ({r['part']})", ""]
        for f, (want, got, _, d) in r["fields"].items():
            if d != "correct":
                out.append(f"- {f}: {d}: label {want!r}, Analyst {got!r}")
        for name, what, want, got in r["decisions"]:
            out.append(f"- decision [{name}] {what}: label → {want}, Analyst → {got}")
        q = r["req"]
        for x in q["not_found"]:
            out.append(f"- requirement not found (check, or link it in links.toml): {x!r}")
        for x in q["extra"]:
            out.append(f"- Analyst extra {x['id']} (check, or link it): {x['quote']!r}")
        for x in q["core_lost"]:
            out.append(f"- core lost: {x!r}")
        for x in q["core_extra"]:
            out.append(f"- core extra: {x!r}")
        if r.get("stable") is False:
            out.append("- runs disagree on a decision")
        if out[-1] == "":
            out.append("- no errors")
        out.append("")
    return "\n".join(out)


def status(set_dir):
    lines = []
    for folder in adverts(set_dir):
        meta = json.loads((folder / "meta.json").read_text())
        try:
            done = "labelled" if load_label(folder).get("done") else "to label"
        except Failed as e:
            done = f"label error: {e.args[0][0]}"
        runs = load_runs(folder)
        lines.append(f"{folder.name:30} {meta.get('part', ''):6} {done:10} runs {sum(r.get('ok', False) for r in runs)}"
                     f"/{len(runs)}  {meta.get('title', '')[:50]}")
    return lines


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--set", default=str(SET), help="the set folder (default evals/extraction/)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("pick", help="random adverts from collector output, with blank labels")
    p.add_argument("--data", required=True)
    p.add_argument("--random", type=int, default=15)
    p.add_argument("--seed", type=int, default=1)
    a = sub.add_parser("add", help="hand-picked hard adverts by key")
    a.add_argument("--data", required=True)
    a.add_argument("--key", action="append", required=True)
    h = sub.add_parser("hard", help="list adverts with signs of hard extraction")
    h.add_argument("--data", required=True)
    sub.add_parser("status")
    r = sub.add_parser("run", help="Analyst runs on labelled adverts (claude -p, costs tokens)")
    r.add_argument("--runs", type=int, default=2)
    r.add_argument("--model", default="sonnet")
    r.add_argument("--id")
    sub.add_parser("score")
    args = ap.parse_args(argv)
    set_dir = Path(args.set)
    try:
        if args.cmd == "pick":
            for f in pick(set_dir, args.data, args.random, args.seed):
                print(f"added {f}")
        elif args.cmd == "add":
            for f in add(set_dir, args.data, args.key):
                print(f"added {f}")
        elif args.cmd == "hard":
            for n, key, title, place, signs in hard_candidates(args.data, set_dir):
                print(f"{key:28} {title[:45]:45} {place[:20]:20} {', '.join(signs)}")
        elif args.cmd == "status":
            print("\n".join(status(set_dir)) or f"{set_dir}: empty")
        elif args.cmd == "run":
            run(set_dir, args.runs, args.model, args.id)
        elif args.cmd == "score":
            text, _ = score(set_dir)
            (set_dir / "report.md").write_text(text + "\n")
            print(text)
            print(f"\nsaved {set_dir / 'report.md'}")
    except Failed as e:
        print("failed:\n" + "\n".join(f"  - {x}" for x in e.args[0]))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
