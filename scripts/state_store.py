"""State of the collector: seen.json and employers_state.json.

The one place that reads and writes the collector's state; other code calls only these two functions.

  load_state(name, data_dir=None) -> dict    # {} when there is no state yet
  save_state(name, data, data_dir=None)

`name` is the state's name without the extension ("seen", "employers_state"). This implementation keeps
each state as <data_dir>/<name>.json, data_dir by default the checkout's data/ folder. Top-level keys
are written sorted, one per line group (indent 1), UTF-8, so a day's change shows as a short git diff.
A write goes to a temporary file first and then replaces the old one, so a failed run never leaves
half a file.
"""

import json
import os
import re
from pathlib import Path

DEFAULT_DATA = Path(__file__).resolve().parent.parent / "data"
NAME = re.compile(r"^[a-z][a-z0-9_]*$")


def _path(name, data_dir):
    if not NAME.match(name or ""):
        raise ValueError(f"bad state name {name!r}: lower-case letters, digits and _ only, no extension")
    return Path(data_dir if data_dir is not None else DEFAULT_DATA) / f"{name}.json"


def load_state(name, data_dir=None):
    """The state saved under name, or {} when none was saved."""
    path = _path(name, data_dir)
    if not path.exists():
        return {}
    data = json.loads(path.read_text())
    if not isinstance(data, dict):
        raise ValueError(f"{path}: state must be a JSON object")
    return data


def save_state(name, data, data_dir=None):
    """Replace the state saved under name with data (a dict)."""
    if not isinstance(data, dict):
        raise TypeError(f"state {name!r} must be a dict, not {type(data).__name__}")
    path = _path(name, data_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(dict(sorted(data.items())), indent=1, ensure_ascii=False) + "\n")
    os.replace(tmp, path)
