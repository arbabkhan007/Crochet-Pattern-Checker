"""Shared type aliases for the crochet checker.

Compositional: these aliases describe the canonical verification types without
redefining them.
"""

from typing import Any

from crochet_checker.verification.models import (
    AxiomResult,
    EngineTrace,
    Finding,
    TraceStep,
)

# A normalized per-round count record: (round_label, actual, declared).
RoundCount = tuple[str, int, int | None]

# A finding serialized for JSON/Markdown reporting.
FindingDict = dict[str, Any]

# A full verification result serialized for reporting.
TraceDict = dict[str, Any]

__all__ = [
    "AxiomResult",
    "EngineTrace",
    "Finding",
    "FindingDict",
    "RoundCount",
    "TraceDict",
    "TraceStep",
]
