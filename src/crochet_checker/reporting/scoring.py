"""Transparent pattern quality scoring out of 100 (spec §15).

This is the PATTERN-REVIEW score, kept strictly separate from the repository's
machine-verification status.

Corrected guarantees:

* Findings carry an explicit ``category``; a finding deducts marks **only
  from its own category** — never from unrelated buckets.
* Propagated consequences are deduplicated (the root cause deducts once) but
  their locations stay visible in the findings list and in the deduction log.
* Critical errors (confirmed stitch-arithmetic/count defects) are distinguished
  from ordinary confirmed errors, each with an **explicit severity cap**.
* A category that was not actually executed (e.g. PDF publication quality when
  the PDF pipeline did not run) is never claimed as assessed: it scores 0 and
  is listed under ``unassessed_categories``.
* Physical testing is always excluded and always labelled as such.
* The score never hides a critical confirmed stitch-count error.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Sequence

# Spec §15 weights.
WEIGHTS: Dict[str, int] = {
    "stitch_arithmetic": 30,
    "instruction_clarity": 15,
    "construction_assembly": 15,
    "gauge_dimensions": 10,
    "materials": 10,
    "cross_section": 10,
    "pdf_publication": 10,
}

# Explicit severity caps (spec §15: "Apply severity-based score caps for
# critical defects"). A critical confirmed stitch-count error caps the total
# at 49; an ordinary confirmed error at 74; warnings at 89.
SEVERITY_CAPS: Dict[str, float] = {
    "critical_error": 49.0,
    "error": 74.0,
    "warning": 89.0,
    "none": 100.0,
}

# Kept for backwards compatibility with earlier call sites.
_SEVERITY_CAPS = {"error": int(SEVERITY_CAPS["critical_error"]),
                  "warning": int(SEVERITY_CAPS["warning"])}


def _severity_of(f) -> str:
    return str(getattr(f, "severity", "") or "")


def _category_of(f) -> str:
    return str(getattr(f, "category", "") or "")


def _is_propagated(f) -> bool:
    return bool(getattr(f, "propagated", False))


def _is_supplementary(f) -> bool:
    return bool(getattr(f, "supplementary", False))


# Classifications that are NEVER confirmed errors, regardless of severity.
# Finding classification is authoritative: an UNSUPPORTED / AMBIGUITY /
# AMBIGUOUS / UNDERSPECIFIED / NOT_ASSESSED finding must not become a
# confirmed error merely because its recorded severity is "error".
_NON_ERROR_CLASSIFICATIONS = {
    "UNSUPPORTED", "AMBIGUITY", "AMBIGUOUS", "UNDERSPECIFIED", "NOT_ASSESSED",
}


def _is_confirmed_error(f) -> bool:
    classification = str(getattr(f, "classification", "") or "")
    if classification in _NON_ERROR_CLASSIFICATIONS:
        return False
    if classification == "CONFIRMED_ERROR":
        return True
    # Sources without an explicit classification keep the severity fallback
    # (genuine confirmed errors behave exactly as before).
    return _severity_of(f) == "error"


def _is_critical(f) -> bool:
    """A critical error: a confirmed stitch-arithmetic/count defect."""
    if _is_supplementary(f) or _is_propagated(f):
        return False
    if getattr(f, "classification", "") != "CONFIRMED_ERROR":
        return False
    return _category_of(f) == "stitch_arithmetic"


@dataclass
class PatternScore:
    """Transparent pattern quality score (spec §15).

    The NUMERIC score (``total``, 0-100) and the categorical ``verdict`` are
    separate outputs: a high numeric score over a PARTIAL assessment never
    becomes a complete PASS — the verdict additionally requires full
    assessment coverage, a passing engine verification, and the absence of
    critical stitch defects.
    """

    category_scores: Dict[str, float] = field(default_factory=dict)
    category_assessed: Dict[str, bool] = field(default_factory=dict)
    deductions: List[str] = field(default_factory=list)
    total: float = 0.0
    verdict: str = "INSUFFICIENT_INFORMATION"
    confidence: str = "low"
    coverage: str = "none"
    unassessed_categories: List[str] = field(default_factory=list)
    severity_cap_applied: str = "none"
    physical_testing: str = "NOT_PERFORMED (excluded from assessment)"
    # V2 coverage disclosure: assessed count, assessed weight %, earned marks,
    # coverage %, score confidence and the exact verdict rule that fired.
    assessed_count: int = 0
    assessed_weight_pct: float = 0.0
    earned_marks: float = 0.0
    coverage_pct: float = 0.0
    score_confidence: str = "low"
    verdict_basis: str = ""

    def to_dict(self) -> dict:
        return {
            "total": round(self.total, 2),
            "verdict": self.verdict,
            "verdict_basis": self.verdict_basis,
            "category_scores": {k: round(v, 2)
                                for k, v in self.category_scores.items()},
            "category_assessed": dict(self.category_assessed),
            "deductions": list(self.deductions),
            "confidence": self.confidence,
            "score_confidence": self.score_confidence,
            "coverage": self.coverage,
            "coverage_pct": round(self.coverage_pct, 2),
            "assessed_count": self.assessed_count,
            "assessed_weight_pct": round(self.assessed_weight_pct, 2),
            "earned_marks": round(self.earned_marks, 2),
            "unassessed_categories": list(self.unassessed_categories),
            "severity_cap_applied": self.severity_cap_applied,
            "physical_testing": self.physical_testing,
            "score_kind": "numeric (0-100), reported separately from verdict",
        }


def score_pattern(
    findings: Sequence[object],
    assessed_categories: Sequence[str] | None = None,
    critical_error: bool = False,
    engine_status: str | None = None,
) -> PatternScore:
    """Score a pattern from its normalized findings.

    Only categories in ``assessed_categories`` can earn marks; unassessed
    categories score 0 and are listed in ``unassessed_categories`` — a
    category whose pipeline did not run is never claimed as assessed.

    ``engine_status`` is the authoritative engine verdict. When it is anything
    other than ``VERIFIED_PASS``, the pattern verdict can never be PASS or
    PASS_WITH_WARNINGS (spec §15/§19: no green indicator for an incomplete or
    failed verification).
    """
    assessed = set(assessed_categories or [])
    scores: Dict[str, float] = {}
    deductions: List[str] = []
    assessed_flags: Dict[str, bool] = {}

    # Partition findings into their own category buckets. Supplementary (AI)
    # findings never deduct; propagated consequences never deduct (their root
    # cause deducts once) but are logged so locations stay visible.
    by_category: Dict[str, List[object]] = {c: [] for c in WEIGHTS}
    unattributed_propagated: List[object] = []
    for f in findings:
        if _is_supplementary(f):
            continue
        if _is_propagated(f):
            unattributed_propagated.append(f)
            continue
        cat = _category_of(f)
        if cat in by_category:
            by_category[cat].append(f)
        # Findings without a category do not silently penalize other buckets.

    critical_count = sum(1 for f in findings if _is_critical(f))
    if critical_error:
        critical_count = max(critical_count, 1)
    error_count = sum(
        1 for f in findings
        if not _is_supplementary(f) and not _is_propagated(f)
        and _is_confirmed_error(f)
    )
    warning_count = sum(
        1 for f in findings
        if not _is_supplementary(f) and not _is_propagated(f)
        and _severity_of(f) == "warning"
    )

    for cat, weight in WEIGHTS.items():
        is_assessed = cat in assessed
        assessed_flags[cat] = is_assessed
        if not is_assessed:
            scores[cat] = 0.0
            deductions.append(f"{cat}: not assessed (0/{weight})")
            continue
        local_errors = sum(1 for f in by_category[cat]
                           if _is_confirmed_error(f))
        local_warnings = sum(1 for f in by_category[cat]
                             if not _is_confirmed_error(f)
                             and _severity_of(f) == "warning")
        # Deduction is computed ONLY from this category's own findings.
        local_weight_units = local_errors * 1.0 + local_warnings * 0.5
        deduction = min(weight, local_weight_units * (weight / 4.0))
        scores[cat] = round(weight - deduction, 2)
        if deduction > 0:
            deductions.append(
                f"{cat}: -{deduction:.1f} ({local_errors} error(s), "
                f"{local_warnings} warning(s))"
            )

    # Propagated consequences: visible, deduplicated (no extra deduction).
    if unattributed_propagated:
        locs = sorted({
            str(getattr(f, "round_or_row", "")
                or getattr(f, "source_location", ""))
            for f in unattributed_propagated
        })
        deductions.append(
            f"propagated consequences (not re-deducted; locations kept): "
            f"{', '.join(locs) if locs else 'n/a'}"
        )

    total = sum(scores.values())
    cap = "none"
    if critical_count > 0:
        total = min(total, SEVERITY_CAPS["critical_error"])
        cap = "critical_error"
        deductions.append(
            f"critical confirmed stitch-count error: total capped at "
            f"{int(SEVERITY_CAPS['critical_error'])}"
        )
    elif error_count > 0:
        total = min(total, SEVERITY_CAPS["error"])
        cap = "error"
        deductions.append(
            f"confirmed error: total capped at {int(SEVERITY_CAPS['error'])}"
        )
    elif warning_count > 0:
        total = min(total, SEVERITY_CAPS["warning"])
        cap = "warning"

    n_assessed = sum(1 for v in assessed_flags.values() if v)
    unassessed = [c for c, v in assessed_flags.items() if not v]
    assessed_weight = sum(WEIGHTS[c] for c in assessed if c in WEIGHTS)
    earned_assessed = sum(scores[c] for c in assessed if c in scores)
    ratio = (earned_assessed / assessed_weight) if assessed_weight else 0.0
    total_weight = sum(WEIGHTS.values())
    coverage_complete = (n_assessed == len(WEIGHTS) and not unassessed)

    # --- verdict (explicit precedence) ------------------------------------
    # FAIL > INCOMPLETE(INSUFFICIENT_INFORMATION) > PASS-family. The numeric
    # score above is computed independently; the verdict is a separate claim.
    if n_assessed == 0:
        verdict = "INSUFFICIENT_INFORMATION"
        verdict_basis = "no categories assessed"
    elif engine_status is not None and engine_status != "VERIFIED_PASS":
        # Incomplete/failed engine verification: never PASS.
        if error_count > 0 or critical_count > 0:
            verdict = "FAIL"
            verdict_basis = (f"engine verification {engine_status} with "
                             "confirmed defects")
        else:
            verdict = "INSUFFICIENT_INFORMATION"
            verdict_basis = (f"engine verification incomplete "
                             f"({engine_status}); no complete verdict")
    elif critical_count > 0:
        # A critical stitch-arithmetic/count defect never yields PASS.
        verdict = "FAIL"
        verdict_basis = "critical confirmed stitch-arithmetic defect"
    elif error_count > 0:
        # An ordinary confirmed error: never PASS; needs revision at best.
        verdict = "NEEDS_REVISION" if ratio >= 0.75 else "FAIL"
        verdict_basis = "confirmed error(s) present"
    elif not coverage_complete:
        # PARTIAL REVIEW: even a flawless partial assessment can never show a
        # complete PASS. Unassessed categories mean unverified claims.
        verdict = "INSUFFICIENT_INFORMATION"
        verdict_basis = (
            f"partial review: {n_assessed}/{len(WEIGHTS)} categories "
            f"assessed (missing: {', '.join(unassessed)}); complete PASS "
            "requires every required category assessed")
    elif ratio >= 0.90:
        verdict = "PASS_WITH_WARNINGS" if warning_count > 0 else "PASS"
        verdict_basis = "full coverage, no confirmed errors"
    elif ratio >= 0.75:
        verdict = "PASS_WITH_WARNINGS" if warning_count > 0 else "NEEDS_REVISION"
        verdict_basis = "full coverage, marks below pass threshold"
    elif ratio >= 0.50:
        verdict = "NEEDS_REVISION"
        verdict_basis = "full coverage, marks below revision threshold"
    else:
        verdict = "FAIL"
        verdict_basis = "full coverage, marks in failure range"

    coverage = f"{n_assessed}/{len(WEIGHTS)} categories assessed"
    confidence = ("high" if coverage_complete
                  else ("medium" if n_assessed >= 3 else "low"))

    return PatternScore(
        category_scores=scores,
        category_assessed=assessed_flags,
        deductions=deductions,
        total=round(total, 2),
        verdict=verdict,
        confidence=confidence,
        coverage=coverage,
        unassessed_categories=unassessed,
        severity_cap_applied=cap,
        assessed_count=n_assessed,
        assessed_weight_pct=round(100.0 * assessed_weight / total_weight, 2)
        if total_weight else 0.0,
        earned_marks=round(total, 2),
        coverage_pct=round(100.0 * n_assessed / len(WEIGHTS), 2)
        if WEIGHTS else 0.0,
        score_confidence=confidence,
        verdict_basis=verdict_basis,
    )


__all__ = [
    "WEIGHTS",
    "SEVERITY_CAPS",
    "PatternScore",
    "score_pattern",
]
