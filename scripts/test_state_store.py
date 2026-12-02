"""Checks for state_store.py. Usage: python3 scripts/test_state_store.py"""

import json
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import state_store as S  # noqa: E402


def expect(error, f, *args):
    try:
        f(*args)
    except error:
        return
    raise AssertionError(f"{f.__name__}{args} did not raise {error.__name__}")


def main():
    with tempfile.TemporaryDirectory() as tmp:
        data = Path(tmp) / "data"

        # no state yet: empty, and nothing is created by reading
        assert S.load_state("seen", data) == {}
        assert not data.exists()

        # round trip, folder created, keys sorted, UTF-8 kept, file named <name>.json
        seen = {"reed:2": {"title": "Data Engineer", "company": "Café Ltd"},
                "ashby:krakentech:1": {"status": "in feed", "last_seen": "2026-11-26"}}
        S.save_state("seen", seen, data)
        assert S.load_state("seen", data) == seen
        text = (data / "seen.json").read_text()
        assert text.endswith("}\n") and "Café" in text, text
        assert list(json.loads(text)) == ["ashby:krakentech:1", "reed:2"], text
        assert not list(data.glob("*.tmp")), "temporary file left behind"

        # states are separate, and a save replaces the whole state
        S.save_state("employers_state", {"ATS:Fabrikam lever-eu": {"last_read": "2026-11-26"}}, data)
        S.save_state("seen", {"reed:3": {}}, data)
        assert S.load_state("seen", data) == {"reed:3": {}}
        assert S.load_state("employers_state", data) == {"ATS:Fabrikam lever-eu": {"last_read": "2026-11-26"}}
        assert sorted(p.name for p in data.iterdir()) == ["employers_state.json", "seen.json"]

        # empty state is saved and read back as {}
        S.save_state("seen", {}, data)
        assert S.load_state("seen", data) == {}

        # bad names never reach the file system; data must be a dict
        for bad in ("", "seen.json", "../seen", "Seen", "a/b"):
            expect(ValueError, S.load_state, bad, data)
            expect(ValueError, S.save_state, bad, {}, data)
        expect(TypeError, S.save_state, "seen", [1, 2], data)

        # a file that is not a JSON object is refused, not returned
        (data / "broken.json").write_text("[1, 2]\n")
        expect(ValueError, S.load_state, "broken", data)

    # without data_dir: the checkout's data/ folder
    assert S.DEFAULT_DATA == HERE.parent / "data"
    print("state_store checks passed")


if __name__ == "__main__":
    main()
