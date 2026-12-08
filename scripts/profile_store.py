"""Candidate profile: the manifest (profile.toml) and the experience files it lists.

The one place that reads a profile; other code calls only these functions.

  find_profile(repo, given=None) -> Path      # --profile, else profile/, else examples/alex/
  load_profile(folder) -> (profile, errors)   # errors: list of strings, empty when all is well

profile = {"dir": Path, "manifest": dict, "items": {ID: item}, "interviews": {prefix: interview},
           "warnings": [strings]}
item    = {"id", "kind": "fact" | "bullet" | "dont", "text", "entry", "file", "relies_on": [fact IDs]}
interview = {"file", "rows": [{"n", "topic", "answer", "sources", "ids"}], "open": [(n, text)],
             "later": [(n, text)]}

Optional settings (search.max_office_days, search.relocate, search.level_stretch,
[scoring.weights]) get their defaults here, so callers always find them (docs/spec_v1.md, section 5.2).

Formats (docs/spec_v1.md, section 5):
  knowledge.md  "## Facts"      lines "- [EX-F1] text"
  bullets.md    "## Bullets"    "### EX-B1", text lines, "Relies on: EX-F1, EX-F2"
                "## Do not say" lines "- [EX-X1] text"
  interview.md  optional, next to knowledge.md (docs/spec_v1.md, section 16.5): a table
                "| Topic | Answer | Source | Facts |", "## Open questions" and "## Could ask later",
                each with lines "- question". When it exists, every fact and Do not say ID of the
                entry needs a row with source CV and/or P. Open questions block a claim (it cannot be
                worded truthfully without the answer) and are warnings, not errors; questions to ask
                later would only strengthen a claim and are neither.
HTML comments (<!-- -->) are ignored. Story text is never an item. The email and phone from [person]
may appear in no experience file and no file in source/.
"""

import re
import tomllib
from pathlib import Path

MANIFEST = "profile.toml"
PREFIX = re.compile(r"^[A-Z]{2,4}$")
ITEM_ID = re.compile(r"^([A-Z]{2,4})-([FBX])([1-9][0-9]*)$")
LIST_ITEM = re.compile(r"^-\s*\[([^\]]*)\]\s*(.*)$")
KIND = {"F": "fact", "B": "bullet", "X": "dont"}
INTERVIEW = "interview.md"
SOURCES = {"CV", "P"}            # the source CV; the person in the interview. Nothing else counts.
TABLE_HEAD = ["topic", "answer", "source", "facts"]
LADDER = ("entry", "junior", "mid", "senior", "lead")   # shared vocabulary, lowest first; the person's
LEVELS = set(LADDER)                                      # own levels are in search.levels
ENTRY_TYPES = {"job", "project", "education", "course", "general"}
WORK_MODES = {"remote", "hybrid", "onsite"}
# Optional settings and their defaults, filled in by load_profile (docs/spec_v1.md, section 5.2).
SEARCH_DEFAULTS = {"max_office_days": 5, "relocate": False, "level_stretch": 1}
WEIGHT_DEFAULTS = {"core": 3, "standard": 2, "minor": 1, "desirable_factor": 0.5, "partial_factor": 0.5,
                   "soft_conflict_penalty": 10, "uncertainty_margin": 7, "uncertainty_steps": 1}


# The template's placeholders (templates/profile/profile.example.toml), lower case. A search setting that
# still holds one is an error: the gate and the role check would act on a value the person never chose.
# "your city" is the placeholder of templates before 2026-12; "data engineer" was one too, but it is
# also a real choice, so it is not flagged (issue #8).
SEARCH_PLACEHOLDERS = {"target_roles": {"your target role"}, "locations": {"your town", "your city"},
                       "right_to_work": {"your country"}}
# Placeholders that change no verdict: warnings, shown by profile-status.
PERSON_PLACEHOLDERS = {"name": {"your name"}, "email": {"you@example.com"},
                       "location": {"your town, your country", "city, country"}}
EXAMPLE_ENTRY = {"id": "EX", "title": "your role", "org": "organisation or project name"}


def placeholder_problems(m):
    """(errors, warnings) for values still equal to the template's placeholders."""
    errors, warnings = [], []
    for key, holders in SEARCH_PLACEHOLDERS.items():
        left = [v for v in m.get("search", {}).get(key, []) if isinstance(v, str) and v.strip().lower() in holders]
        if left:
            errors.append(f"{MANIFEST}: search.{key} still has the template's {left}: "
                          "set your own (/profile search)")
    for key, holders in PERSON_PLACEHOLDERS.items():
        value = m.get("person", {}).get(key)
        if isinstance(value, str) and value.strip().lower() in holders:
            warnings.append(f"{MANIFEST}: person.{key} is still the template's {value!r}")
    for e in m.get("experience", []):
        if not isinstance(e, dict):
            continue
        same = [k for k, v in EXAMPLE_ENTRY.items() if str(e.get(k, "")).strip().lower() == v.lower()]
        if same or "_template/" in str(e.get("knowledge", "")):
            warnings.append(f"{MANIFEST}: experience {e.get('id')!r} is still the template's example entry; "
                            "replace or remove it")
    return errors, warnings


def find_profile(repo, given=None):
    """The profile folder to use: the one given, else profile/ when it exists, else the demo."""
    repo = Path(repo)
    if given:
        return Path(given)
    own = repo / "profile"
    return own if (own / MANIFEST).exists() else repo / "examples" / "alex"


def _sections(text):
    """{heading of a "## " section (lower case): [(line number, line)]}, HTML comments removed."""
    text = _strip_comments(text)
    sections, current = {}, None
    for n, line in enumerate(text.splitlines(), 1):
        if line.startswith("## "):
            current = line[3:].strip().lower()
            sections.setdefault(current, [])
        elif current is not None:
            sections[current].append((n, line.rstrip()))
    return sections


def _strip_comments(text):
    return re.sub(r"<!--.*?-->", lambda m: "\n" * m.group(0).count("\n"), text, flags=re.S)


def parse_interview(text, where):
    """(interview, errors) from interview.md text; where names the file in messages."""
    errors, rows = [], []
    questions = {"open questions": [], "could ask later": []}
    header, in_list = False, None
    for n, line in enumerate(_strip_comments(text).splitlines(), 1):
        if line.startswith("## "):
            heading = line[3:].strip()
            in_list = heading.lower() if heading.lower() in questions else None
            continue
        stripped = line.strip()
        if in_list:
            if stripped.startswith("- "):
                questions[in_list].append((n, stripped[2:].strip()))
            elif stripped:
                errors.append(f"{where}:{n}: under '## {in_list.capitalize()}' expected '- question'")
            continue
        if not stripped.startswith("|"):
            continue
        cells = [c.strip().replace("\\|", "|") for c in re.split(r"(?<!\\)\|", stripped.strip("|"))]
        if not header:
            if [c.lower() for c in cells] != TABLE_HEAD:
                errors.append(f"{where}:{n}: the table must start with | Topic | Answer | Source | Facts |")
                return {"file": where, "rows": [], "open": questions["open questions"],
                        "later": questions["could ask later"]}, errors
            header = True
            continue
        if all(re.fullmatch(r":?-+:?", c) for c in cells):
            continue
        if len(cells) != 4:
            errors.append(f"{where}:{n}: expected 4 columns (Topic, Answer, Source, Facts), got {len(cells)}")
            continue
        topic, answer, source, facts = cells
        sources = [x.strip() for x in source.split(",") if x.strip()]
        bad = [x for x in sources if x not in SOURCES]
        if not sources:
            errors.append(f"{where}:{n}: {topic!r} has no source (CV or P)")
        elif bad:
            errors.append(f"{where}:{n}: {topic!r} has source {', '.join(bad)}; only CV (the source CV) "
                          "and P (the person said it) count, nothing invented")
        ids = [x for x in re.split(r"[,\s]+", facts) if x]
        rows.append({"n": n, "topic": topic, "answer": answer, "sources": sources if not bad else [],
                     "ids": ids})
    if not header:
        errors.append(f"{where}: no table | Topic | Answer | Source | Facts |")
    return {"file": where, "rows": rows, "open": questions["open questions"],
            "later": questions["could ask later"]}, errors


def _interview_errors(entry, interview, items, warnings):
    errors, backed = [], set()
    for row in interview["rows"]:
        for ref in row["ids"]:
            item = items.get(ref)
            where = f"{interview['file']}:{row['n']}"
            if item is None:
                errors.append(f"{where}: {ref} is not an ID in this profile")
            elif item["entry"] != entry:
                errors.append(f"{where}: {ref} belongs to entry {item['entry']}, not {entry}")
            elif item["kind"] == "bullet":
                errors.append(f"{where}: {ref} is a bullet; bullets get their sources through 'Relies on'")
            elif row["sources"]:
                backed.add(ref)
    for ref, item in items.items():
        if item["entry"] == entry and item["kind"] in ("fact", "dont") and ref not in backed:
            errors.append(f"{interview['file']}: {ref} has no row with a source (CV or P)")
    for n, q in interview["open"]:
        warnings.append(f"{interview['file']}:{n}: open question: {q}")
    return errors


def _contact_errors(folder, m, files):
    """The email and phone from [person] must not appear in experience or source files."""
    person = m.get("person", {})
    email = str(person.get("email", "")).strip().lower()
    digits = re.sub(r"\D", "", str(person.get("phone", "")))
    phone = re.compile(r"[\s\-().]*".join(map(re.escape, digits))) if len(digits) >= 6 else None
    errors = []
    for path in files:
        text = path.read_text(errors="replace")
        name = path.relative_to(folder)
        if "@" in email and email in text.lower():
            errors.append(f"{name}: contains the email from [person]; contacts belong only in {MANIFEST}")
        if phone and phone.search(text):
            errors.append(f"{name}: contains the phone from [person]; contacts belong only in {MANIFEST}")
    return errors


def _list_items(lines, where, errors):
    """[(n, id, text)] from "- [ID] text" lines; an indented line continues the item before it."""
    items = []
    for n, line in lines:
        if not line.strip():
            continue
        m = LIST_ITEM.match(line.strip())
        if m:
            items.append([n, m.group(1).strip(), m.group(2).strip()])
        elif line.startswith((" ", "\t")) and items:
            items[-1][2] += " " + line.strip()
        else:
            errors.append(f"{where}:{n}: expected '- [ID] text', got {line.strip()!r}")
    return items


def _manifest_errors(m):
    errors = []

    def need(table, key, kind, where):
        value = table.get(key) if isinstance(table, dict) else None
        if not isinstance(value, kind) or isinstance(value, bool) and kind is not bool:
            names = kind.__name__ if isinstance(kind, type) else "/".join(k.__name__ for k in kind)
            errors.append(f"{MANIFEST}: {where}{key} must be {names}")
            return None
        return value

    if m.get("schema_version") != 1:
        errors.append(f"{MANIFEST}: schema_version must be 1")
    for table in ("person", "search", "scoring"):
        if not isinstance(m.get(table), dict):
            errors.append(f"{MANIFEST}: [{table}] table is missing")
    s = m.get("search", {})
    for key in ("target_roles", "levels", "locations", "work_modes", "right_to_work", "hard_no"):
        value = need(s, key, list, "search.")
        if value is not None and not all(isinstance(v, str) for v in value):
            errors.append(f"{MANIFEST}: search.{key} must be a list of strings")
    for key, allowed in (("levels", LEVELS), ("work_modes", WORK_MODES)):
        bad = [v for v in s.get(key, []) if isinstance(v, str) and v not in allowed]
        if bad and isinstance(s.get(key), list):
            errors.append(f"{MANIFEST}: search.{key} has {bad}; allowed: {sorted(allowed)}")
    if isinstance(s.get("levels"), list) and not s["levels"]:
        errors.append(f"{MANIFEST}: search.levels needs at least one level")
    need(s, "min_salary", int, "search.")
    need(s, "salary_currency", str, "search.")
    need(s, "needs_sponsorship", bool, "search.")
    for key, default in SEARCH_DEFAULTS.items():
        if key in s:
            need(s, key, type(default), "search.")
    if isinstance(s.get("max_office_days"), int) and not 0 <= s["max_office_days"] <= 5:
        errors.append(f"{MANIFEST}: search.max_office_days must be 0 to 5")
    if isinstance(s.get("level_stretch"), int) and not 0 <= s["level_stretch"] < len(LADDER):
        errors.append(f"{MANIFEST}: search.level_stretch must be 0 to {len(LADDER) - 1}")
    sc = m.get("scoring", {})
    apply_min = need(sc, "apply_min", (int, float), "scoring.")
    stretch_min = need(sc, "stretch_min", (int, float), "scoring.")
    need(sc, "auto_skip_hard_conflicts", bool, "scoring.")
    if apply_min is not None and stretch_min is not None and not 0 <= stretch_min <= apply_min <= 100:
        errors.append(f"{MANIFEST}: scoring needs 0 <= stretch_min <= apply_min <= 100")
    w = sc.get("weights", {}) if isinstance(sc, dict) else {}
    if not isinstance(w, dict):
        errors.append(f"{MANIFEST}: [scoring.weights] must be a table")
        w = {}
    for key in sorted(set(w) - set(WEIGHT_DEFAULTS)):
        errors.append(f"{MANIFEST}: scoring.weights.{key} is unknown; allowed: {sorted(WEIGHT_DEFAULTS)}")
    for key in set(w) & set(WEIGHT_DEFAULTS):
        value = need(w, key, (int, float), "scoring.weights.")
        if value is None:
            continue
        if key == "uncertainty_steps" and value not in (0, 1, 2):
            errors.append(f"{MANIFEST}: scoring.weights.uncertainty_steps must be 0, 1 or 2")
        elif key in ("core", "standard", "minor") and value <= 0:
            errors.append(f"{MANIFEST}: scoring.weights.{key} must be above 0")
        elif key.endswith("_factor") and not 0 <= value <= 1:
            errors.append(f"{MANIFEST}: scoring.weights.{key} must be 0 to 1")
        elif value < 0:
            errors.append(f"{MANIFEST}: scoring.weights.{key} must not be negative")
    entries = m.get("experience")
    if not isinstance(entries, list) or not entries:
        errors.append(f"{MANIFEST}: at least one [[experience]] block is needed")
        entries = []
    seen = set()
    for i, e in enumerate(entries, 1):
        where = f"experience #{i}."
        if not isinstance(e, dict):
            errors.append(f"{MANIFEST}: experience #{i} must be a table")
            continue
        for key in ("id", "title", "type", "knowledge", "bullets"):
            need(e, key, str, where)
        prefix = e.get("id")
        if isinstance(prefix, str):
            if not PREFIX.match(prefix):
                errors.append(f"{MANIFEST}: {where}id {prefix!r} must be 2-4 capital letters")
            elif prefix in seen:
                errors.append(f"{MANIFEST}: {where}id {prefix!r} is used twice")
            seen.add(prefix)
        if isinstance(e.get("type"), str) and e["type"] not in ENTRY_TYPES:
            errors.append(f"{MANIFEST}: {where}type {e['type']!r}; allowed: {sorted(ENTRY_TYPES)}")
    return errors


def load_profile(folder):
    """Read and check the profile in folder. Returns (profile, errors)."""
    folder = Path(folder)
    profile = {"dir": folder, "manifest": {}, "items": {}, "interviews": {}, "warnings": []}
    path = folder / MANIFEST
    if not path.exists():
        return profile, [f"{path}: not found"]
    try:
        m = tomllib.loads(path.read_text())
    except tomllib.TOMLDecodeError as e:
        return profile, [f"{path}: {e}"]
    profile["manifest"] = m
    errors = _manifest_errors(m)
    if errors:
        return profile, errors
    for key, value in SEARCH_DEFAULTS.items():
        m["search"].setdefault(key, value)
    m["scoring"]["weights"] = {**WEIGHT_DEFAULTS, **m["scoring"].get("weights", {})}
    held, profile["warnings"] = placeholder_problems(m)
    errors += held
    items = profile["items"]

    def add(item_id, kind_letter, text, entry, where):
        m_id = ITEM_ID.match(item_id)
        if not m_id or m_id.group(2) != kind_letter:
            errors.append(f"{where}: ID {item_id!r} must look like {entry}-{kind_letter}1")
            return None
        if m_id.group(1) != entry:
            errors.append(f"{where}: ID {item_id} must start with this entry's prefix {entry}")
            return None
        if item_id in items:
            errors.append(f"{where}: ID {item_id} is used twice")
            return None
        if not text and kind_letter != "B":   # a bullet's text comes on the lines after its heading
            errors.append(f"{where}: {item_id} has no text")
        items[item_id] = {"id": item_id, "kind": KIND[kind_letter], "text": text, "entry": entry,
                          "file": where.rsplit(":", 1)[0], "relies_on": []}
        return items[item_id]

    bullets_found, scanned = [], []
    for e in m["experience"]:
        files = {}
        for key in ("knowledge", "bullets"):
            p = (folder / e[key]).resolve()
            if not p.is_relative_to(folder.resolve()):
                errors.append(f"{MANIFEST}: experience {e['id']}: {key} must be inside the profile folder")
            elif not p.exists():
                errors.append(f"{MANIFEST}: experience {e['id']}: {key} file {e[key]} not found")
            else:
                files[key] = (e[key], _sections(p.read_text()))
                scanned.append(p)
        if "knowledge" in files:
            name, sec = files["knowledge"]
            if "facts" not in sec:
                errors.append(f"{name}: no '## Facts' section")
            for n, item_id, text in _list_items(sec.get("facts", []), name, errors):
                add(item_id, "F", text, e["id"], f"{name}:{n}")
        if "bullets" in files:
            name, sec = files["bullets"]
            if "bullets" not in sec:
                errors.append(f"{name}: no '## Bullets' section")
            bullet = None
            for n, line in sec.get("bullets", []):
                if line.startswith("### "):
                    bullet = add(line[4:].strip(), "B", "", e["id"], f"{name}:{n}")
                    if bullet is not None:
                        bullets_found.append((bullet, f"{name}:{n}"))
                    else:
                        bullet = {"relies_on": [], "text": "", "dummy": True}
                elif bullet is None:
                    if line.strip():
                        errors.append(f"{name}:{n}: text before the first '### ID' heading")
                elif line.lower().startswith("relies on:"):
                    bullet["relies_on"] += [x.strip() for x in line.split(":", 1)[1].split(",") if x.strip()]
                elif line.strip():
                    bullet["text"] = (bullet["text"] + " " + line.strip()).strip()
            for n, item_id, text in _list_items(sec.get("do not say", []), name, errors):
                add(item_id, "X", text, e["id"], f"{name}:{n}")
    for e in m["experience"]:
        p = (folder / e["knowledge"]).resolve().parent / INTERVIEW
        if p.is_relative_to(folder.resolve()) and p.exists():
            name = str(p.relative_to(folder.resolve()))
            interview, ierrors = parse_interview(p.read_text(), name)
            errors += ierrors
            profile["interviews"][e["id"]] = interview
            errors += _interview_errors(e["id"], interview, items, profile["warnings"])
            scanned.append(p)
    source = folder / "source"
    if source.is_dir():
        scanned += sorted(x for x in source.rglob("*") if x.is_file() and x.suffix in (".md", ".txt"))
    errors += _contact_errors(folder.resolve(), m, [x.resolve() for x in scanned])
    for bullet, where in bullets_found:
        if not bullet["text"]:
            errors.append(f"{where}: {bullet['id']} has no text")
        if not bullet["relies_on"]:
            errors.append(f"{where}: {bullet['id']} has no 'Relies on:' facts")
        for ref in bullet["relies_on"]:
            if items.get(ref, {}).get("kind") != "fact":
                errors.append(f"{where}: {bullet['id']} relies on {ref}, which is not a fact in this profile")
    return profile, errors
