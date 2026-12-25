"""Scoring category tests (spec §15).

Proves that category deductions are correct and reproducible:
a finding only deducts from its own bucket, propagated consequences are not
double-counted (but stay visible), AI findings never deduct, severity caps
are explicit, unassessed categories (e.g. PDF) are never claimed, and the
same inputs always produce the same score.
"""

from __future__ import annotations

from crochet_checker.reporting.findings import NormalizedFinding
from crochet_checker.reporting.scoring import SEVERITY_CAPS, WEIGHTS, score_pattern


def _f(category, severity="error", classification="CONFIRMED_ERROR",
       propagated=False, supplementary=False, rid="R1"):
    return NormalizedFinding(
        finding_id=f"F-{category}-{rid}",
        rule_id="test",
        severity=severity,
        classification=classification,
        category=category,
        propagated=propagated,
        supplementary=supplementary,
        round_or_row=rid,
    )


ALL_ASSESSED = list(WEIGHTS)


def test_finding_only_deducts_from_its_own_category():
    # One materials error: materials loses marks, stitch_arithmetic untouched.
    score = score_pattern(
        [_f("materials")], assessed_categories=ALL_ASSESSED
    )
    assert score.category_scores["materials"] < WEIGHTS["materials"]
    assert score.category_scores["stitch_arithmetic"] == WEIGHTS["stitch_arithmetic"]
    assert score.category_scores["construction_assembly"] == WEIGHTS["construction_assembly"]
    assert score.category_scores["cross_section"] == WEIGHTS["cross_section"]


def test_two_categories_deduct_independently():
    score = score_pattern(
        [_f("materials"), _f("gauge_dimensions")],
        assessed_categories=ALL_ASSESSED,
    )
    assert score.category_scores["materials"] < WEIGHTS["materials"]
    assert score.category_scores["gauge_dimensions"] < WEIGHTS["gauge_dimensions"]
    # Unrelated categories remain at full marks.
    assert score.category_scores["stitch_arithmetic"] == WEIGHTS["stitch_arithmetic"]
    assert score.category_scores["instruction_clarity"] == WEIGHTS["instruction_clarity"]


def test_scoring_is_reproducible():
    findings = [
        _f("stitch_arithmetic"),
        _f("instruction_clarity", severity="warning", classification="WARNING"),
        _f("cross_section", severity="warning", classification="CONTRADICTION"),
    ]
    a = score_pattern(findings, assessed_categories=ALL_ASSESSED)
    b = score_pattern(findings, assessed_categories=ALL_ASSESSED)
    assert a.to_dict() == b.to_dict()


def test_propagated_consequence_not_deducted_but_visible():
    root = _f("stitch_arithmetic", rid="R1")
    downstream = _f("stitch_arithmetic", rid="R3", propagated=True)
    score = score_pattern(
        [root, downstream], assessed_categories=ALL_ASSESSED
    )
    only_root = score_pattern([root], assessed_categories=ALL_ASSESSED)
    # Same deduction as the root alone: no double-counting.
    assert score.category_scores == only_root.category_scores
    # But the propagated location stays visible in the deduction log.
    assert any("propagated consequences" in d and "R3" in d
               for d in score.deductions), score.deductions


def test_supplementary_ai_finding_never_deducts():
    ai = _f("stitch_arithmetic", supplementary=True, severity="error")
    score = score_pattern([ai], assessed_categories=ALL_ASSESSED)
    assert score.category_scores["stitch_arithmetic"] == WEIGHTS["stitch_arithmetic"]
    assert score.total == sum(WEIGHTS.values())
    assert score.severity_cap_applied == "none"


def test_critical_error_cap_is_explicit():
    score = score_pattern(
        [_f("stitch_arithmetic")], assessed_categories=ALL_ASSESSED
    )
    assert score.severity_cap_applied == "critical_error"
    assert score.total == SEVERITY_CAPS["critical_error"]
    assert score.verdict == "FAIL"


def test_ordinary_error_cap_differs_from_critical():
    # A confirmed error OUTSIDE stitch arithmetic (e.g. materials) is
    # ordinary: capped at 74, not 49, and never PASS.
    score = score_pattern(
        [_f("materials")], assessed_categories=ALL_ASSESSED
    )
    assert score.severity_cap_applied == "error"
    assert score.total == SEVERITY_CAPS["error"]
    assert score.verdict in ("NEEDS_REVISION", "FAIL")


def test_warning_cap():
    score = score_pattern(
        [_f("materials", severity="warning", classification="WARNING")],
        assessed_categories=ALL_ASSESSED,
    )
    assert score.severity_cap_applied == "warning"
    assert score.total == SEVERITY_CAPS["warning"]


def test_pdf_not_claimed_when_pipeline_did_not_run():
    # PDF pipeline did not run: pdf_publication is NOT in assessed.
    score = score_pattern([], assessed_categories=[
        "stitch_arithmetic", "instruction_clarity", "construction_assembly",
        "gauge_dimensions", "materials", "cross_section",
    ])
    assert score.category_assessed["pdf_publication"] is False
    assert score.category_scores["pdf_publication"] == 0.0
    assert "pdf_publication" in score.unassessed_categories
    assert any("pdf_publication: not assessed" in d for d in score.deductions)
    assert score.coverage == "6/7 categories assessed"


def test_engine_failure_never_green():
    score = score_pattern(
        [], assessed_categories=ALL_ASSESSED,
        engine_status="EXECUTION_ERROR",
    )
    assert score.verdict == "INSUFFICIENT_INFORMATION"
    score2 = score_pattern(
        [_f("stitch_arithmetic")], assessed_categories=ALL_ASSESSED,
        engine_status="VERIFIED_FAIL",
    )
    assert score2.verdict == "FAIL"


def test_physical_testing_always_excluded():
    score = score_pattern([], assessed_categories=ALL_ASSESSED)
    assert "NOT_PERFORMED" in score.physical_testing


def test_full_marks_requires_all_categories_assessed():
    score = score_pattern([], assessed_categories=ALL_ASSESSED)
    assert score.total == 100.0
    assert score.verdict == "PASS"
    assert score.coverage == "7/7 categories assessed"
    # A partial assessment can never read as full marks.
    partial = score_pattern([], assessed_categories=["stitch_arithmetic"])
    assert partial.total == WEIGHTS["stitch_arithmetic"]
    assert partial.verdict != "PASS" or partial.total < 100


# ---- V2 P0-3: coverage/verdict contract -----------------------------------

def test_partial_coverage_never_yields_complete_pass():
    """1, 2, 3 and 6 assessed categories: partial review can never show a
    complete PASS. The numeric score may be high; the verdict stays
    INSUFFICIENT_INFORMATION (unless confirmed defects make it FAIL)."""
    for n in (1, 2, 3, 6):
        cats = ALL_ASSESSED[:n]
        score = score_pattern([], assessed_categories=cats)
        assert score.verdict == "INSUFFICIENT_INFORMATION", (n, score.verdict)
        assert score.verdict != "PASS"
        assert score.assessed_count == n
        assert len(score.unassessed_categories) == 7 - n
        assert score.coverage_pct == round(100.0 * n / 7, 2)
        assert score.assessed_weight_pct == round(
            100.0 * sum(WEIGHTS[c] for c in cats) / sum(WEIGHTS.values()), 2)
        assert "partial review" in score.verdict_basis
        assert "complete PASS requires every required category" in \
            score.verdict_basis


def test_numeric_score_is_separate_from_verdict():
    """6/7 clean categories: earned marks are high (90) while the verdict is
    INSUFFICIENT_INFORMATION — score and verdict never merge."""
    score = score_pattern([], assessed_categories=ALL_ASSESSED[:6])
    assert score.earned_marks == 90.0
    assert score.total == 90.0
    assert score.verdict == "INSUFFICIENT_INFORMATION"
    d = score.to_dict()
    assert d["total"] == 90.0
    assert d["verdict"] == "INSUFFICIENT_INFORMATION"
    assert d["score_kind"].startswith("numeric")
    assert d["verdict_basis"]


def test_partial_with_defects_fails_not_pass():
    """Confirmed defects are definitive even under partial coverage: FAIL,
    still never PASS. A defect in an assessed category (here stitch
    arithmetic, within the first two assessed) is critical -> FAIL."""
    score = score_pattern([_f("stitch_arithmetic")],
                          assessed_categories=ALL_ASSESSED[:2])
    assert score.verdict == "FAIL"
    assert score.verdict != "PASS"
    # Defect outside the assessed slice still never yields PASS.
    out = score_pattern([_f("materials")], assessed_categories=ALL_ASSESSED[:2])
    assert out.verdict != "PASS"
    assert out.verdict in ("FAIL", "NEEDS_REVISION",
                           "INSUFFICIENT_INFORMATION")


def test_full_coverage_clean_pattern_passes_with_high_confidence():
    score = score_pattern([], assessed_categories=ALL_ASSESSED)
    assert score.verdict == "PASS"
    assert score.score_confidence == "high"
    assert score.coverage_pct == 100.0
    assert score.assessed_count == 7
    assert not score.unassessed_categories


def test_incomplete_engine_verification_never_passes_even_full_coverage():
    for status in ("EXECUTION_ERROR", "VERIFIED_FAIL", "UNSUPPORTED"):
        score = score_pattern([], assessed_categories=ALL_ASSESSED,
                              engine_status=status)
        assert score.verdict != "PASS", status
        assert score.verdict in ("INSUFFICIENT_INFORMATION", "FAIL")


def test_critical_stitch_defect_never_passes():
    score = score_pattern(
        [_f("stitch_arithmetic")], assessed_categories=ALL_ASSESSED,
        engine_status="VERIFIED_PASS")
    assert score.verdict == "FAIL"
    assert score.severity_cap_applied == "critical_error"


def test_score_confidence_reflects_coverage():
    assert score_pattern([], assessed_categories=ALL_ASSESSED).score_confidence == "high"
    assert score_pattern([], assessed_categories=ALL_ASSESSED[:4]).score_confidence == "medium"
    assert score_pattern([], assessed_categories=ALL_ASSESSED[:2]).score_confidence == "low"
