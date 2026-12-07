"""Collector settings: settings/collector_settings.yaml over the example next to it.

  use(checkout)        load the settings of a checkout and make them current; returns them
  current()            the current settings (those of this repository until use() is called)
  load(checkout)       the settings, without making them current
  settings_file(checkout, name)
                       settings/<name> if it exists, else settings/<name with .example>, else None
                       (employers.csv -> employers.example.csv)

The file is flat YAML: one "key: value" per line, "#" comments, lists comma-separated on one
line. The example file defines every key and its type; the real file may set any of them, and a key
it leaves out comes from the example. An unknown key in the real file is an error, so a typo is
not ignored. The example holds no roles, places or levels: those are the person's, from their own
file (locally) or the repository variable COLLECTOR_SETTINGS (GitHub Actions). missing(s) lists
what must still be set before a collection. Optional numbers (salary_min, salary_max) may stay
empty: then they are None and their filter is off.
"""

import re
from pathlib import Path
from types import SimpleNamespace

REPO = Path(__file__).resolve().parent.parent
NAME = "collector_settings.yaml"

LISTS = {"places", "near_places", "level_words", "junior_words", "role_subject_words", "role_words",
         "role_exclude_phrases", "work_words", "agencies", "agency_words", "course_providers"}
# Whole numbers that may be left empty (None: not used). "30,000" and "30 000" read as 30000.
OPTIONAL_NUMBERS = {"salary_min", "salary_max"}


def example_name(name):
    """employers.csv -> employers.example.csv"""
    stem, dot, ext = name.rpartition(".")
    return f"{stem}.example.{ext}" if dot else f"{name}.example"


def settings_file(checkout, name):
    folder = Path(checkout) / "settings"
    for candidate in (folder / name, folder / example_name(name)):
        if candidate.exists():
            return candidate
    return None


def read_flat_yaml(path):
    values = {}
    for i, line in enumerate(Path(path).read_text().splitlines(), 1):
        text = re.split(r"(?:^|\s)#", line, maxsplit=1)[0].strip()
        if not text:
            continue
        key, sep, value = text.partition(":")
        key = key.strip()
        if not sep or not re.fullmatch(r"[a-z][a-z0-9_]*", key):
            raise ValueError(f"{path}:{i}: expected 'key: value', got {line.strip()!r}")
        if key in values:
            raise ValueError(f"{path}:{i}: {key} set twice")
        values[key] = value.strip().strip("'\"")
    return values


def words(value):
    return [w.strip().lower() for w in value.split(",") if w.strip()]


def word_regex(items):
    """A whole-word regex for a list: spaces match any whitespace, '*' any letters. Never matches if empty."""
    if not items:
        return r"(?!x)x"
    parts = [re.escape(w).replace(r"\ ", r"\s+").replace(r"\*", r"\w*") for w in items]
    return r"\b(" + "|".join(parts) + r")\b"


def typed(key, value, like):
    if key in LISTS:
        return words(value)
    if key in OPTIONAL_NUMBERS:
        number = re.sub(r"[,\s]", "", value)
        if not number:
            return None
        if not re.fullmatch(r"\d+", number):
            raise ValueError(f"{key}: {value!r} is not a whole number (leave it empty to switch it off)")
        return int(number)
    try:
        if re.fullmatch(r"-?\d+", like):
            return int(value)
        if re.fullmatch(r"-?\d*\.\d+", like):
            return float(value)
    except ValueError:
        raise ValueError(f"{key}: {value!r} is not a number") from None
    return value


def load(checkout):
    folder = Path(checkout) / "settings"
    example_path = folder / example_name(NAME)
    if not example_path.exists():
        raise FileNotFoundError(f"{example_path} is missing: it defines every setting")
    example = read_flat_yaml(example_path)
    own = read_flat_yaml(folder / NAME) if (folder / NAME).exists() else {}
    unknown = sorted(set(own) - set(example))
    if unknown:
        raise ValueError(f"{folder / NAME}: unknown settings {', '.join(unknown)}")
    raw = {**example, **own}
    s = SimpleNamespace(**{k: typed(k, v, example[k]) for k, v in raw.items()})
    s.source = str(folder / NAME) if own else str(example_path)
    if s.salary_min is not None and s.salary_max is not None and s.salary_min > s.salary_max:
        raise ValueError(f"salary_min {s.salary_min} is above salary_max {s.salary_max}")
    # compiled forms used by the scripts
    s.near_re = word_regex(s.near_places)
    s.level_re = word_regex(s.level_words)
    s.junior_re = word_regex(s.junior_words)
    s.role_re = (r"^(?!.*" + word_regex(s.role_exclude_phrases) + r").*"
                 + (word_regex(s.role_subject_words) + r".*" if s.role_subject_words else "")
                 + word_regex(s.role_words))
    s.work_re = word_regex(s.work_words or s.role_subject_words or s.role_words)
    s.agency_re = word_regex(s.agency_words)
    s.agencies = set(s.agencies)
    s.course_providers = set(s.course_providers)
    return s


def missing(s):
    """What a collection needs and the settings do not have yet: [] when ready."""
    out = []
    if not s.role_words:
        out.append("role_words (the role words of the titles you want, e.g. developer, engineer)")
    return out


_current = None


def use(checkout):
    global _current
    _current = load(checkout)
    return _current


def current():
    return _current if _current is not None else use(REPO)
