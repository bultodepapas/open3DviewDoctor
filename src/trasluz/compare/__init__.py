"""Two runs of the same exam side by side: how they were made and what came out.

A comparison says by how much two runs differ. Neither run is the truth, so it never says which
one is right. See docs/runs.md.
"""

from .compare import NotComparable, compare_runs, how_made
from .records import Comparison
from .table import as_table

__all__ = ["Comparison", "NotComparable", "as_table", "compare_runs", "how_made"]
