"""Honest verdict over the checkers this repo actually runs.

This is not the full specification. Chart detection, photo stitch
classification, a hosted language model, and a stitch-accessibility mesh
are not implemented. Those engines are listed as skipped.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from ..validation.validator import RULESET_ID, validate_pattern

from .stages import run_stages
from .limits import purchase_blockers, unread_notes


SKIPPED = (
    "chart image detector",
    "photo stitch classifier",
    "hosted language model",
    "vision training set",
    "process cluster",
)


@dataclass
class Verdict:
    status: str
    score: int | None
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    engines_ran: list[str] = field(default_factory=list)
    engines_skipped: list[str] = field(default_factory=list)
    not_checked: list[str] = field(default_factory=list)
    not_a_purchase: list[str] = field(default_factory=list)
    findings: list[dict] = field(default_factory=list)
    ruleset_id: str = RULESET_ID

    def to_dict(self) -> dict:
        return {
            "status": self.status,
            "score": self.score,
            "errors": self.errors,
            "warnings": self.warnings,
            "engines_ran": self.engines_ran,
            "engines_skipped": self.engines_skipped,
            "not_checked": self.not_checked,
            "not_a_purchase": self.not_a_purchase,
            "findings": self.findings,
            "ruleset_id": self.ruleset_id,
        }


def verify_pattern(text: str) -> Verdict:
    """Run the deterministic checker and label the engines that did not run."""
    report = validate_pattern(text)
    return Verdict(
        status=str(report.overall_status),
        score=None if report.score is None else int(report.score),
        errors=[str(getattr(item, "message", item)) for item in report.errors],
        warnings=[str(getattr(item, "message", item)) for item in report.warnings],
        engines_ran=list(dict.fromkeys([
            "text checker",
            "row/round parser coverage",
            *run_stages(text).engines_ran,
        ])),
        engines_skipped=list(SKIPPED),
        not_checked=list(report.not_checked),
        not_a_purchase=purchase_blockers(),
        findings=[finding.to_dict() for finding in report.findings],
        ruleset_id=report.ruleset_id,
    )
