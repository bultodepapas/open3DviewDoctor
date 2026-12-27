"""Stage 2: choose the stack to reconstruct from and state the best tier it can support."""

from .records import Candidate, TriageRecord
from .rules import best_tier, limits, rejection, triage

__all__ = ["Candidate", "TriageRecord", "best_tier", "limits", "rejection", "triage"]
