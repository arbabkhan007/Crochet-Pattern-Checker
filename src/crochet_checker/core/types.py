"""Shared type aliases for the crochet checker.

Compositional: these aliases describe the canonical verification types without
redefining them.
"""

from typing import Any, Dict, List, Optional, Tuple

from crochet_checker.verification.models import (
    AxiomResult,
    EngineTrace,
    Finding,
    TraceStep,
)

# A normalized per-round count record: (round_label, actual, declared).
RoundCount = Tuple[str, int, Optional[int]]

# A finding serialized for JSON/Markdown reporting.
FindingDict = Dict[str, Any]

# A full verification result serialized for reporting.
TraceDict = Dict[str, Any]

__all__ = [
    "AxiomResult",
    "EngineTrace",
    "Finding",
    "FindingDict",
    "RoundCount",
    "TraceDict",
    "TraceStep",
]
