"""Evidence package schema (spec §12).

Builds the structured evidence package that is sent to every independent
reviewer. The package contains deterministic results only — AI reviewers
receive evidence, they do not generate arithmetic.
"""

from __future__ import annotations

import hashlib
from typing import Any, Dict, List

from crochet_checker.verification.models import EngineTrace


def build_evidence_package(
    pattern_text: str,
    trace: EngineTrace | None = None,
    semantic_findings: List[Any] | None = None,
) -> Dict[str, Any]:
    """Build the deterministic evidence package for AI review.

    Includes the input hash so every reviewer provably saw the same input.
    """
    package: Dict[str, Any] = {
        "input_hash": hashlib.sha256(pattern_text.encode("utf-8")).hexdigest(),
        "pattern_text": pattern_text,
        "engine_trace": trace.to_dict() if trace is not None else None,
        "semantic_findings": [
            f.to_dict() if hasattr(f, "to_dict") else str(f)
            for f in (semantic_findings or [])
        ],
        "authority": (
            "Deterministic engine is authoritative for stitch arithmetic; "
            "AI reviewers are supplementary and cannot override it."
        ),
    }
    return package


__all__ = ["build_evidence_package"]
