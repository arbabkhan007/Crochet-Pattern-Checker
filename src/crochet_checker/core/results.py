"""Verification result wrapper.

A thin, serializable envelope around the canonical
:class:`~crochet_checker.verification.models.EngineTrace`, used by the
``application.py`` orchestrator and the ``api/`` layer so every entry point
returns the same shape.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from crochet_checker.verification.models import EngineTrace, Finding


@dataclass
class VerificationResult:
    """Result of verifying one pattern through the canonical engine."""

    pattern_id: str
    status: str
    trace: Optional[EngineTrace] = None
    findings: List[Finding] = field(default_factory=list)
    engine_version: str = ""

    @classmethod
    def from_trace(cls, trace: EngineTrace) -> "VerificationResult":
        return cls(
            pattern_id=trace.pattern_id,
            status=trace.status,
            trace=trace,
            findings=list(trace.findings),
            engine_version=trace.engine_version,
        )

    @property
    def passed(self) -> bool:
        """True only on an explicit verified pass (never on incomplete)."""
        return self.status == "VERIFIED_PASS"

    def to_dict(self) -> Dict[str, Any]:
        return {
            "pattern_id": self.pattern_id,
            "status": self.status,
            "engine_version": self.engine_version,
            "findings": [f.to_dict() for f in self.findings],
            "trace": self.trace.to_dict() if self.trace is not None else None,
        }
