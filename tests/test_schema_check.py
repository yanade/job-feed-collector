"""schema_check.py (the JSON Schema subset) and the schemas in pipeline/schemas/."""

import json

import pytest

import schema_check as V
from conftest import REPO

SCHEMAS = sorted((REPO / "pipeline" / "schemas").glob("*.schema.json"))

S = {"type": "object", "additionalProperties": False, "required": ["a", "b"],
     "properties": {"a": {"type": "integer", "minimum": 1, "maximum": 3},
                    "b": {"type": "array", "minItems": 1, "maxItems": 2, "uniqueItems": True,
                          "items": {"type": "string", "pattern": "^E[0-9]$", "maxLength": 2}},
                    "c": {"enum": ["x", "y"]}, "d": {"type": ["string", "null"], "minLength": 2},
                    "v": {"const": 1}}}


def test_a_valid_value_has_no_errors():
    assert V.errors({"a": 2, "b": ["E1"], "c": "x", "d": None, "v": 1}, S) == []


@pytest.mark.parametrize("value, message", [
    ([], "expected object"),
    ({"a": 2}, "missing 'b'"),
    ({"a": 2, "b": ["E1"], "z": 1}, "unexpected key 'z'"),
    ({"a": 0, "b": ["E1"]}, "$.a: below 1"),
    ({"a": 4, "b": ["E1"]}, "$.a: above 3"),
    ({"a": True, "b": ["E1"]}, "expected integer"),
    ({"a": 1.5, "b": ["E1"]}, "expected integer"),
    ({"a": 1, "b": []}, "at least 1 items"),
    ({"a": 1, "b": ["E1", "E2", "E3"]}, "more than 2 items"),
    ({"a": 1, "b": ["E1", "E1"]}, "must be unique"),
    ({"a": 1, "b": ["X1"]}, "$.b[0]: 'X1' does not match"),
    ({"a": 1, "b": ["E1"], "c": "z"}, "is not one of"),
    ({"a": 1, "b": ["E1"], "d": "a"}, "shorter than 2"),
    ({"a": 1, "b": ["E1"], "v": True}, "must be 1"),
    ({"a": 1, "b": ["E1"], "v": 2}, "must be 1"),
])
def test_each_keyword_reports_its_error(value, message):
    errs = V.errors(value, S)
    assert any(message in e for e in errs), errs


def test_additional_properties_as_a_schema():
    extra = {"type": "object", "additionalProperties": {"type": "integer"}}
    assert V.errors({"x": 1}, extra) == []
    assert any("$.x: expected integer" in e for e in V.errors({"x": "1"}, extra))


def test_an_unsupported_keyword_is_an_error_not_ignored():
    with pytest.raises(ValueError):
        V.errors({}, {"type": "object", "oneOf": []})


@pytest.mark.parametrize("path", SCHEMAS, ids=lambda p: p.name)
def test_real_schemas_use_only_supported_keywords(path):
    schema = json.loads(path.read_text())
    assert V.errors({}, schema), "an empty object is never valid"
    stack = [schema]
    while stack:
        node = stack.pop()
        V.errors(None, node)            # raises on an unsupported keyword
        stack += [node[k] for k in ("items", "additionalProperties") if isinstance(node.get(k), dict)]
        stack += list(node.get("properties", {}).values())
