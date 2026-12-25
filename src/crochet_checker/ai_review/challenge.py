"""Adversarial challenge step (spec §12).

Reviewers challenge unsupported claims; proposed corrections are rechecked
through the deterministic engine before they can be accepted. This module
implements the deterministic part of that workflow: a proposed correction is
only accepted if the canonical engine confirms it.
"""

from __future__ import annotations

from typing import Any, Dict, List

from crochet_checker.verification.engine import verify_text


def challenge_findings(
    proposed_corrections: List[str],
    pid: str = "pattern",
) -> List[Dict[str, Any]]:
    """Recheck proposed corrections through the deterministic engine.

    Each proposed correction (pattern text) is verified independently. A
    correction is marked ``accepted`` only if the engine returns
    ``VERIFIED_PASS``; otherwise it is rejected with the engine's status.
    AI-proposed corrections are never trusted without recalculation.
    """
    results: List[Dict[str, Any]] = []
    for i, correction in enumerate(proposed_corrections):
        trace = verify_text(correction, pid=f"{pid}-correction-{i}")
        results.append(
            {
                "index": i,
                "accepted": trace.status == "VERIFIED_PASS",
                "engine_status": trace.status,
                "note": "Rechecked through the deterministic engine.",
            }
        )
    return results


__all__ = ["challenge_findings"]
