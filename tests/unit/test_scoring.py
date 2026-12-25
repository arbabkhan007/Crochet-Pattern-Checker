"""Unit tests for pattern scoring (spec §15)."""

from crochet_checker.reporting.findings import NormalizedFinding
from crochet_checker.reporting.scoring import score_pattern


def _finding(severity="error", propagated=False):
    return NormalizedFinding(
        finding_id="F1",
        rule_id="r",
        severity=severity,
        propagated=propagated,
    )


def test_unassessed_categories_get_no_marks():
    score = score_pattern([], assessed_categories=[])
    assert score.total == 0
    assert score.verdict == "INSUFFICIENT_INFORMATION"
    assert not any(score.category_assessed.values())


def test_critical_error_caps_total():
    score = score_pattern(
        [_finding("error")],
        assessed_categories=["stitch_arithmetic"],
        critical_error=True,
    )
    assert score.total <= 49
    assert score.verdict == "FAIL"


def test_propagated_findings_not_double_counted():
    base = score_pattern(
        [_finding("error", propagated=False)],
        assessed_categories=["stitch_arithmetic"],
    )
    with_prop = score_pattern(
        [_finding("error", propagated=False), _finding("error", propagated=True)],
        assessed_categories=["stitch_arithmetic"],
    )
    assert base.total == with_prop.total


def test_clean_partial_assessment_never_passes():
    """V2 P0-3: 2/7 categories assessed — the numeric score is 45 but the
    verdict is INSUFFICIENT_INFORMATION, never PASS. Numeric score and
    verdict are separate claims."""
    score = score_pattern(
        [],
        assessed_categories=["stitch_arithmetic", "instruction_clarity"],
    )
    assert score.total == 45  # 30 + 15 — numeric score stands alone
    assert score.verdict == "INSUFFICIENT_INFORMATION"
    assert score.assessed_count == 2
    assert score.coverage_pct == round(100.0 * 2 / 7, 2)
    assert "partial review" in score.verdict_basis


def test_physical_testing_always_excluded():
    score = score_pattern([], assessed_categories=["stitch_arithmetic"])
    assert "NOT_PERFORMED" in score.physical_testing
