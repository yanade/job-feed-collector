"""state_store.py: run state as JSON files, written atomically."""

import json

import pytest

import state_store as S
from conftest import REPO


@pytest.fixture
def data(tmp_path):
    return tmp_path / "data"


def test_no_state_yet_reads_empty_and_creates_nothing(data):
    assert S.load_state("seen", data) == {}
    assert not data.exists()


def test_round_trip_sorted_utf8_and_no_temp_file(data):
    seen = {"reed:2": {"title": "Data Engineer", "company": "Café Ltd"},
            "ashby:krakentech:1": {"status": "in feed", "last_seen": "2026-11-26"}}
    S.save_state("seen", seen, data)
    assert S.load_state("seen", data) == seen
    text = (data / "seen.json").read_text()
    assert text.endswith("}\n") and "Café" in text
    assert list(json.loads(text)) == ["ashby:krakentech:1", "reed:2"]
    assert not list(data.glob("*.tmp")), "temporary file left behind"


def test_states_are_separate_and_a_save_replaces_the_whole_state(data):
    S.save_state("seen", {"reed:2": {}}, data)
    S.save_state("employers_state", {"ATS:Fabrikam lever-eu": {"last_read": "2026-11-26"}}, data)
    S.save_state("seen", {"reed:3": {}}, data)
    assert S.load_state("seen", data) == {"reed:3": {}}
    assert S.load_state("employers_state", data) == {"ATS:Fabrikam lever-eu": {"last_read": "2026-11-26"}}
    assert sorted(p.name for p in data.iterdir()) == ["employers_state.json", "seen.json"]


def test_empty_state_round_trips(data):
    S.save_state("seen", {}, data)
    assert S.load_state("seen", data) == {}


@pytest.mark.parametrize("bad", ["", "seen.json", "../seen", "Seen", "a/b"])
def test_bad_names_never_reach_the_file_system(data, bad):
    with pytest.raises(ValueError):
        S.load_state(bad, data)
    with pytest.raises(ValueError):
        S.save_state(bad, {}, data)


def test_state_must_be_a_dict(data):
    with pytest.raises(TypeError):
        S.save_state("seen", [1, 2], data)


def test_a_file_that_is_not_a_json_object_is_refused(data):
    data.mkdir()
    (data / "broken.json").write_text("[1, 2]\n")
    with pytest.raises(ValueError):
        S.load_state("broken", data)


def test_default_folder_is_the_checkouts_data():
    assert S.DEFAULT_DATA == REPO / "data"
