"""Determinism verification (spec section 10.10 / A10).

Identical inputs, engine versions, configuration, and environment-independent
semantics must produce identical normalized results. We run the canonical engine
and the independent reference verifier repeatedly and compare normalized outputs
(spec A10). Results must not depend on process startup, scheduling, or platform.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import List

from .engine import verify_text
from .reference import verify_independent


@dataclass
class DeterminismResult:
    consistent: bool
    engine_endings: List[int] = field(default_factory=list)
    engine_statuses: List[str] = field(default_factory=list)
    reference_endings: List[int] = field(default_factory=list)
    detail: str = ""


def check_determinism(text: str, reps: int = 3) -> DeterminismResult:
    engine_endings: List[int] = []
    engine_statuses: List[str] = []
    ref_endings: List[int] = []
    for _ in range(reps):
        t = verify_text(text, pid="det")
        engine_endings.append(t.ending_count)
        engine_statuses.append(t.status)
        ref_endings.append(verify_independent(text, pid="det").ending_count)

    # A10 (determinism) concerns repeatability of the SAME implementation: identical
    # inputs/config must yield identical normalized results across runs. Engine/reference
    # cross-agreement is a separate check (independent arithmetic agreement / engine-vs-
    # fixture) and is NOT required here, so a reference verifier that models semantics
    # more leniently does not masquerade as a determinism failure.
    consistent = (
        len(set(engine_endings)) == 1
        and len(set(engine_statuses)) == 1
        and len(set(ref_endings)) == 1
    )
    detail = "" if consistent else (
        f"engine endings={engine_endings} statuses={engine_statuses} "
        f"reference endings={ref_endings}")
    return DeterminismResult(
        consistent=consistent, engine_endings=engine_endings,
        engine_statuses=engine_statuses, reference_endings=ref_endings, detail=detail)
