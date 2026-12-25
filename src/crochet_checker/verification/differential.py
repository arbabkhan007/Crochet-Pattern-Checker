"""Differential verification (spec §8).

Compares the canonical engine's complete normalized output against the
independent reference verifier's output. Compositional façade over
:mod:`crochet_checker.verification.reference`.
"""

from __future__ import annotations

from typing import List, Tuple

from crochet_checker.verification.engine import verify_text
from crochet_checker.verification.reference import (
    compare_normalized,
    verify_independent,
)


def differential_check(text: str, pid: str = "pattern") -> Tuple[bool, List[str]]:
    """Run both implementations and compare complete normalized outputs.

    Returns ``(agree, differences)``. ``agree`` is True only when the two
    independent implementations produce identical normalized results.
    """
    trace = verify_text(text, pid=pid)
    independent = verify_independent(text, pid=pid)
    return compare_normalized(trace, independent)


__all__ = ["compare_normalized", "differential_check", "verify_independent", "verify_text"]
