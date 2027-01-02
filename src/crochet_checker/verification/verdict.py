"""Honest verdict over the checkers this repo actually runs.

This is not the full specification. Chart detection, photo stitch
classification, a hosted language model, and a stitch-accessibility mesh
are not implemented. Those engines are listed as skipped.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from ..validation.validator import (
    RULESET_ID,
    apply_empty_pattern_verdict,
    validate_pattern,
)

from .stages import run_stages
from .limits import purchase_blockers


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
    verified_lines: int = 0
    total_lines: int = 0
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    engines_ran: list[str] = field(default_factory=list)
    engines_skipped: list[str] = field(default_factory=list)
    not_checked: list[str] = field(default_factory=list)
    not_a_purchase: list[str] = field(default_factory=list)
    findings: list[dict] = field(default_factory=list)
    ruleset_id: str = RULESET_ID

    @property
    def score_text(self) -> str:
        if self.score is not None:
            return f"{self.score}/100"
        if self.total_lines:
            return (
                f"not scored ({self.verified_lines} of {self.total_lines} "
                "lines verified)"
            )
        return "not scored"

    def to_dict(self) -> dict:
        return {
            "status": self.status,
            "score": self.score,
            "score_text": self.score_text,
            "verified_lines": self.verified_lines,
            "total_lines": self.total_lines,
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
    report = apply_empty_pattern_verdict(validate_pattern(text))
    return Verdict(
        status=str(report.overall_status),
        score=None if report.score is None else int(report.score),
        verified_lines=report.verified_lines,
        total_lines=report.total_lines,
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


# --- One shared verdict across web, CLI and both engines -------------------
#
# Each engine keeps its native status vocabulary internally. The single
# user-facing verdict is computed here, once, and every entry point
# (web /api/check, web /api/verify, web /api/verify/batch, CLI check)
# reports this same ``verdict`` field.


def _normalize_legacy(status: str) -> str:
    if status in ("PASS", "PASS_WITH_WARNINGS"):
        return "PASS"
    if status == "ERROR":
        return "FAIL"
    return "NEEDS_REVIEW"


def _normalize_canonical(status: str) -> str:
    if status == "VERIFIED_PASS":
        return "PASS"
    if status == "VERIFIED_FAIL":
        return "FAIL"
    return "NEEDS_REVIEW"


def _normalize_axioms(status: str) -> str:
    if status in ("PROVED", "PROVED_WITH_WARNINGS"):
        return "PASS"
    if status == "FAILED":
        return "FAIL"
    return "NEEDS_REVIEW"


def axiom_verdict(status: str) -> str:
    """Shared verdict vocabulary for an axiom-engine status."""
    return _normalize_axioms(str(status))


def canonical_verdict(status: str) -> str:
    """Shared verdict vocabulary for a canonical-engine status."""
    return _normalize_canonical(str(status))


def shared_verdict(text: str, *, report=None, canonical=None, proof=None) -> dict:
    """The one headline verdict (PASS / FAIL / NEEDS_REVIEW) for *text*.

    Semantics (extending the CLI legacy/canonical reconciliation):
    - FAIL when the primary legacy checker reports ERROR;
    - PASS only when legacy, canonical and axiom engines all pass;
    - NEEDS_REVIEW otherwise (engines disagree, or an engine could not
      decide: unreadable input, parser limits, no axioms).

    Native per-engine statuses are preserved under ``engines`` and
    ``engines_agree`` records whether the normalized verdicts coincide.
    A parser-limit refusal (oversized repeats) is captured, not raised,
    so entry points never leak an exception for refused input.
    """
    from ..parser.parser import ParseError as _ParserParseError

    legacy_error = None
    if report is None:
        try:
            report = apply_empty_pattern_verdict(validate_pattern(text))
            legacy_native = str(report.overall_status)
        except _ParserParseError as exc:
            legacy_native = "EXECUTION_ERROR"
            legacy_error = str(exc).splitlines()[0] if str(exc) else type(exc).__name__
    else:
        legacy_native = str(report.overall_status)
    if canonical is None:
        from .engine import verify_text

        canonical = verify_text(text, pid="shared-verdict")
    if proof is None:
        try:
            from ..axioms.engine import verify_pattern_axioms

            proof = verify_pattern_axioms(text)
            axiom_native = str(proof.status)
        except Exception:  # noqa: BLE001 - the shared verdict must never raise
            axiom_native = "EXECUTION_ERROR"
    else:
        axiom_native = str(proof.status)
    normalized = {
        "legacy": _normalize_legacy(legacy_native),
        "canonical": _normalize_canonical(str(canonical.status)),
        "axioms": _normalize_axioms(axiom_native),
    }
    if normalized["legacy"] == "FAIL":
        verdict = "FAIL"
    elif all(value == "PASS" for value in normalized.values()):
        verdict = "PASS"
    else:
        verdict = "NEEDS_REVIEW"
    out = {
        "verdict": verdict,
        "engines": {
            "legacy": legacy_native,
            "canonical": str(canonical.status),
            "axioms": axiom_native,
        },
        "engines_agree": len(set(normalized.values())) == 1,
    }
    if legacy_error:
        out["legacy_error"] = legacy_error
    return out
