"""Shared setup: the scripts are plain modules in scripts/, imported by name."""

import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "scripts"))
