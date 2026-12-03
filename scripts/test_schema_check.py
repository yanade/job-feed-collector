"""Checks for schema_check.py and the schemas in pipeline/schemas/. Usage: python3 scripts/test_schema_check.py"""

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import schema_check as V  # noqa: E402

SCHEMAS = HERE.parent / "pipeline" / "schemas"


def one(value, schema, part):
    errs = V.errors(value, schema)
    assert any(part in e for e in errs), (value, part, errs)


def main():
    s = {"type": "object", "additionalProperties": False, "required": ["a", "b"],
         "properties": {"a": {"type": "integer", "minimum": 1, "maximum": 3},
                        "b": {"type": "array", "minItems": 1, "maxItems": 2, "uniqueItems": True,
                              "items": {"type": "string", "pattern": "^E[0-9]$", "maxLength": 2}},
                        "c": {"enum": ["x", "y"]}, "d": {"type": ["string", "null"], "minLength": 2},
                        "v": {"const": 1}}}
    assert V.errors({"a": 2, "b": ["E1"], "c": "x", "d": None, "v": 1}, s) == []
    one([], s, "expected object")
    one({"a": 2}, s, "missing 'b'")
    one({"a": 2, "b": ["E1"], "z": 1}, s, "unexpected key 'z'")
    one({"a": 0, "b": ["E1"]}, s, "$.a: below 1")
    one({"a": 4, "b": ["E1"]}, s, "$.a: above 3")
    one({"a": True, "b": ["E1"]}, s, "expected integer")
    one({"a": 1.5, "b": ["E1"]}, s, "expected integer")
    one({"a": 1, "b": []}, s, "at least 1 items")
    one({"a": 1, "b": ["E1", "E2", "E3"]}, s, "more than 2 items")
    one({"a": 1, "b": ["E1", "E1"]}, s, "must be unique")
    one({"a": 1, "b": ["X1"]}, s, "$.b[0]: 'X1' does not match")
    one({"a": 1, "b": ["E1"], "c": "z"}, s, "is not one of")
    one({"a": 1, "b": ["E1"], "d": "a"}, s, "shorter than 2")
    one({"a": 1, "b": ["E1"], "v": True}, s, "must be 1")
    one({"a": 1, "b": ["E1"], "v": 2}, s, "must be 1")
    extra = {"type": "object", "additionalProperties": {"type": "integer"}}
    assert V.errors({"x": 1}, extra) == []
    one({"x": "1"}, extra, "$.x: expected integer")
    try:
        V.errors({}, {"type": "object", "oneOf": []})
        raise AssertionError("unknown keyword accepted")
    except ValueError:
        pass

    # the real schemas use only supported keywords: every node is passed to the validator once
    for path in sorted(SCHEMAS.glob("*.schema.json")):
        schema = json.loads(path.read_text())
        assert V.errors({}, schema), path   # an empty object is never valid
        stack = [schema]
        while stack:
            node = stack.pop()
            V.errors(None, node)            # raises on an unsupported keyword
            stack += [node[k] for k in ("items", "additionalProperties") if isinstance(node.get(k), dict)]
            stack += list(node.get("properties", {}).values())
    print("schema_check checks passed")


if __name__ == "__main__":
    main()
