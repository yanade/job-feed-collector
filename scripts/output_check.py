"""Data-quality check of one day's collector output (standard library only).

  errors(data_dir, day) -> list of strings, empty when the output is sound

Each line of candidates_<day>.jsonl and descriptions_<day>.jsonl against its schema in
pipeline/schemas/ (candidate.schema.json, description.schema.json), then what one line cannot show:
  - n runs 1, 2, ... N in file order;
  - no key in two candidates, and each candidate's key is among its keys and starts with its source;
  - query is among queries;
  - dates are real dates; posted and carried_from are not after the day;
  - has_description is true exactly for the candidates with a line in descriptions_<day>.jsonl,
    and that file has one line per key, none for a key that is not a candidate.

collect_api.py runs it after writing the day's files and before saving the state: bad output stops
the collection, and the state is not moved on. By hand: python3 scripts/output_check.py data 2026-12-04
Tests in tests/test_output_check.py.
"""

import json
import sys
from datetime import date
from pathlib import Path

import schema_check as V

SCHEMAS = Path(__file__).resolve().parent.parent / "pipeline" / "schemas"


def schema(name):
    return json.loads((SCHEMAS / f"{name}.schema.json").read_text())


def read_lines(path, errs):
    """(line number, value) for each non-empty line; a line that is not JSON is an error."""
    out = []
    for i, line in enumerate(path.read_text().splitlines(), 1):
        if not line.strip():
            continue
        try:
            out.append((i, json.loads(line)))
        except json.JSONDecodeError as e:
            errs.append(f"{path.name} line {i}: not valid JSON ({e.msg})")
    return out


def real_date(text):
    try:
        return date.fromisoformat(text)
    except (TypeError, ValueError):
        return None


def errors(data_dir, day):
    data_dir = Path(data_dir)
    errs = []
    cands_path = data_dir / f"candidates_{day}.jsonl"
    descs_path = data_dir / f"descriptions_{day}.jsonl"
    for path in (cands_path, descs_path):
        if not path.exists():
            errs.append(f"{path.name} not found")
    if errs:
        return errs
    today = real_date(day)
    if today is None:
        return [f"{day!r} is not a date"]

    cand_schema, desc_schema = schema("candidate"), schema("description")
    owner = {}          # key -> n of the candidate that lists it
    described = set()   # keys of candidates with has_description true
    unreadable = set()  # keys of candidates that failed the schema
    expected_n = 1
    for i, c in read_lines(cands_path, errs):
        where = f"{cands_path.name} line {i}"
        bad = V.errors(c, cand_schema)
        if bad:
            errs.extend(f"{where}: {e}" for e in bad)
            if isinstance(c, dict) and isinstance(c.get("key"), str):
                unreadable.add(c["key"])   # its description is not a second error
            n = c.get("n") if isinstance(c, dict) else None
            expected_n = n + 1 if isinstance(n, int) and not isinstance(n, bool) else expected_n + 1
            continue
        where += f" (n {c['n']}, {c['key']})"
        if c["n"] != expected_n:
            errs.append(f"{where}: n should be {expected_n}")
        expected_n = c["n"] + 1
        if c["key"] not in c["keys"]:
            errs.append(f"{where}: key is not among keys")
        if not c["key"].startswith(c["source"] + ":"):
            errs.append(f"{where}: key does not start with source {c['source']!r}")
        if c["query"] not in c["queries"]:
            errs.append(f"{where}: query {c['query']!r} is not among queries")
        for k in c["keys"]:
            if k in owner:
                errs.append(f"{where}: key {k} is also in n {owner[k]}")
            else:
                owner[k] = c["n"]
        for field in ("posted", "expires", "carried_from"):
            value = c[field]
            if value in ("", "unknown"):
                continue
            d = real_date(value)
            if d is None:
                errs.append(f"{where}: {field} {value} is not a real date")
            elif field != "expires" and d > today:
                errs.append(f"{where}: {field} {value} is after the day {day}")
        if c["has_description"]:
            described.add(c["key"])

    with_text = set()
    for i, d in read_lines(descs_path, errs):
        where = f"{descs_path.name} line {i}"
        bad = V.errors(d, desc_schema)
        if bad:
            errs.extend(f"{where}: {e}" for e in bad)
            continue
        if d["key"] in with_text:
            errs.append(f"{where}: {d['key']} has a description already")
        elif d["key"] not in owner and d["key"] not in unreadable:
            errs.append(f"{where}: {d['key']} is not a candidate")
        with_text.add(d["key"])
    for k in sorted(described - with_text):
        errs.append(f"{cands_path.name}: {k} has has_description true and no description")
    for k in sorted(with_text & (set(owner) - described)):
        errs.append(f"{cands_path.name}: {k} has a description and has_description false")
    return errs


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 2:
        print("usage: python3 scripts/output_check.py DATA_DIR DATE", file=sys.stderr)
        return 2
    errs = errors(args[0], args[1])
    for e in errs:
        print(e)
    print(f"output check {args[1]}: " + (f"{len(errs)} errors" if errs else "ok"))
    return 1 if errs else 0


if __name__ == "__main__":
    sys.exit(main())
