"""Candidate profile: the manifest (profile.toml) and the experience files it lists.

The one place that reads a profile; other code calls only these functions.

  find_profile(repo, given=None) -> Path      # --profile, else profile/, else examples/alex/
  load_profile(folder) -> (profile, errors)   # errors: list of strings, empty when all is well

profile = {"dir": Path, "manifest": dict, "items": {ID: item}}
item    = {"id", "kind": "fact" | "bullet" | "dont", "text", "entry", "file", "relies_on": [fact IDs]}

Optional settings (search.max_office_days, search.relocate, search.level_stretch,
[scoring.weights]) get their defaults here, so callers always find them (docs/spec_v1.md, section 5.2).

Formats (docs/spec_v1.md, section 5):
  knowledge.md  "## Facts"      lines "- [EX-F1] text"
  bullets.md    "## Bullets"    "### EX-B1", text lines, "Relies on: EX-F1, EX-F2"
                "## Do not say" lines "- [EX-X1] text"
HTML comments (<!-- -->) are ignored. Story text is never an item.
"""

import re
import tomllib
from pathlib import Path

MANIFEST = "profile.toml"
PREFIX = re.compile(r"^[A-Z]{2,4}$")
ITEM_ID = re.compile(r"^([A-Z]{2,4})-([FBX])([1-9][0-9]*)$")
LIST_ITEM = re.compile(r"^-\s*\[([^\]]*)\]\s*(.*)$")
KIND = {"F": "fact", "B": "bullet", "X": "dont"}
LADDER = ("entry", "junior", "mid", "senior", "lead")   # shared vocabulary, lowest first; the person's
LEVELS = set(LADDER)                                      # own levels are in search.levels
ENTRY_TYPES = {"job", "project", "education", "course", "general"}
WORK_MODES = {"remote", "hybrid", "onsite"}
# Optional settings and their defaults, filled in by load_profile (docs/spec_v1.md, section 5.2).
SEARCH_DEFAULTS = {"max_office_days": 5, "relocate": False, "level_stretch": 1}
WEIGHT_DEFAULTS = {"core": 3, "standard": 2, "minor": 1, "desirable_factor": 0.5, "partial_factor": 0.5,
                   "soft_conflict_penalty": 10, "uncertainty_margin": 7}


def find_profile(repo, given=None):
    """The profile folder to use: the one given, else profile/ when it exists, else the demo."""
    repo = Path(repo)
    if given:
        return Path(given)
    own = repo / "profile"
    return own if (own / MANIFEST).exists() else repo / "examples" / "alex"


def _sections(text):
    """{heading of a "## " section (lower case): [(line number, line)]}, HTML comments removed."""
    text = re.sub(r"<!--.*?-->", lambda m: "\n" * m.group(0).count("\n"), text, flags=re.S)
    sections, current = {}, None
    for n, line in enumerate(text.splitlines(), 1):
        if line.startswith("## "):
            current = line[3:].strip().lower()
            sections.setdefault(current, [])
        elif current is not None:
            sections[current].append((n, line.rstrip()))
    return sections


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
        if key in ("core", "standard", "minor") and value <= 0:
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
    profile = {"dir": folder, "manifest": {}, "items": {}}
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

    bullets_found = []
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
    for bullet, where in bullets_found:
        if not bullet["text"]:
            errors.append(f"{where}: {bullet['id']} has no text")
        if not bullet["relies_on"]:
            errors.append(f"{where}: {bullet['id']} has no 'Relies on:' facts")
        for ref in bullet["relies_on"]:
            if items.get(ref, {}).get("kind") != "fact":
                errors.append(f"{where}: {bullet['id']} relies on {ref}, which is not a fact in this profile")
    return profile, errors
