"""The three-series phantom of tests/fuse, importable whatever pytest's import mode."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "fuse"))
