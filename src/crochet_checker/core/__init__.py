"""Core shared models, types, errors and results.

Compositional package: re-exports the canonical verification models so the
spec's ``core/`` layer exists without duplicating the proven implementation
in :mod:`crochet_checker.verification.models`.
"""

from crochet_checker.core.errors import (
    CrochetCheckerError,
    ParseError,
    UnsupportedOperationError,
    VerificationError,
)
from crochet_checker.core.models import (
    AxiomResult,
    AxiomStatus,
    EngineTrace,
    FinalVerdict,
    Finding,
    Status,
    TraceStep,
    input_hash,
)
from crochet_checker.core.results import VerificationResult

__all__ = [
    "AxiomResult",
    "AxiomStatus",
    "CrochetCheckerError",
    "EngineTrace",
    "FinalVerdict",
    "Finding",
    "ParseError",
    "Status",
    "TraceStep",
    "UnsupportedOperationError",
    "VerificationError",
    "VerificationResult",
    "input_hash",
]
