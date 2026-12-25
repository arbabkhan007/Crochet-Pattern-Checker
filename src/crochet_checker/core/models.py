"""Canonical shared data models.

Re-exports :mod:`crochet_checker.verification.models` verbatim. The verification
package remains the single source of truth for these dataclasses; this module
exists so the spec's ``core/models.py`` path resolves to the same objects.
"""

from crochet_checker.verification.models import (  # noqa: F401
    ENGINE_VERSION,
    AxiomResult,
    AxiomStatus,
    EngineTrace,
    FinalVerdict,
    Finding,
    Status,
    TraceStep,
    input_hash,
)

__all__ = [
    "ENGINE_VERSION",
    "AxiomResult",
    "AxiomStatus",
    "EngineTrace",
    "FinalVerdict",
    "Finding",
    "Status",
    "TraceStep",
    "input_hash",
]
