"""Phase-plan regressions (checker accuracy, score display, docs).

Covers:
* Row 10 of ``ns16_mini_stocking`` consumes 4 and makes 3 with no
  false decrease/unworked findings (Phase 1.1).
* ``fire_goat_2027`` is fully verified: every round calculated, no
  ``assumed_from_declaration`` lines remain (Phase 1.2).
* ``NEEDS_REVIEW`` shows "not scored (x of y lines verified)", never a
  perfect score (Phase 2.1); consecutive unverified lines are grouped
  (Phase 2.2); errors carry expected/actual counts and a fix (2.3).
* The README example table matches actual checker output (Phase 3.1).
"""

import re
from pathlib import Path

from crochet_checker.parser.parser import CrochetParser
from crochet_checker.validation.count_assessment import assess_pattern_counts
from crochet_checker.validation.validator import validate_pattern
from crochet_checker.verification import limits

REPO = Path(__file__).resolve().parents[1]
EXAMPLES = REPO / "examples"


def _example(name):
    return (EXAMPLES / name).read_text()


def _messages(report):
    return [
        str(getattr(item, "message", item))
        for item in list(report.errors) + list(report.warnings)
    ]


# --- Phase 1.1: Row 10 -------------------------------------------------


def test_row10_consumes_four_makes_three():
    instructions = CrochetParser()._parse_instruction_text(
        "Ch 1, sc 2, dec. DO NOT TURN. (3)",
        "Row 10: Ch 1, sc 2, dec. DO NOT TURN. (3)",
    )
    consumed = sum(inst.total_stitches_consumed for inst in instructions)
    produced = sum(inst.total_stitches_produced for inst in instructions)
    assert consumed == 4
    assert produced == 3


def test_row10_pattern_raises_no_false_findings():
    pattern = (
        "Row 1: Ch 1, sc in each of the 4 sts. TURN. (4)\n"
        "Row 2: Ch 1, sc 2, dec. DO NOT TURN. (3)\n"
    )
    report = validate_pattern(pattern)
    messages = _messages(report)
    assert not any("without a decrease" in m for m in messages)
    assert not any("Row 2 turns with" in m for m in messages)
    assert report.errors == []


# --- Phase 1.2: fire_goat fully verified -------------------------------


def test_fire_goat_every_line_calculated():
    assessments = assess_pattern_counts(_example("fire_goat_2027.txt"))
    assert assessments
    states = {a["calculation_state"] for a in assessments}
    assert states == {"verified"}


def test_fire_goat_passes_with_no_unchecked_lines():
    report = validate_pattern(_example("fire_goat_2027.txt"))
    assert report.overall_status == "PASS"
    assert report.score == 100
    assert report.errors == []
    assert report.not_checked == []


def test_bracketed_repeat_suffix_is_parsed_coverage():
    # "(sc 1, inc) x 6 [18]" was the phrasing group behind every
    # assumed_from_declaration line in fire_goat_2027.
    assert not limits.has_unparsed_repeat_suffix("(sc 1, inc) x 6 [18]")
    assert not limits.has_unparsed_repeat_suffix("(sc 1, inc) x 6 [18 sts]")
    assert not limits.has_unparsed_repeat_suffix("(sc 1, inc) x 6 (18)")
    # Genuine trailing prose after the stated total is still flagged.
    assert limits.has_unparsed_repeat_suffix("(sc 1, inc) x 6 [18] then chain 5")


# --- Phase 2.1/2.2: score display and grouped notes --------------------


def test_needs_review_score_text_shows_verified_tally():
    report = validate_pattern(_example("ns16_mini_stocking.txt"))
    assert report.overall_status == "NEEDS_REVIEW"
    assert report.score is None
    match = re.fullmatch(
        r"not scored \((\d+) of (\d+) lines verified\)", report.score_text
    )
    assert match, report.score_text
    verified, total = int(match.group(1)), int(match.group(2))
    assert verified == report.verified_lines
    assert total == report.total_lines
    assert verified < total


def test_pass_score_text_is_numeric():
    report = validate_pattern(_example("fire_goat_2027.txt"))
    assert report.score_text == "100/100"


def test_unverified_lines_are_grouped():
    report = validate_pattern(_example("ns16_mini_stocking.txt"))
    notes = report.not_checked
    # Lines 8-9 (the cuff foundation ring rounds) verify outright since the
    # foundation-chain seeding fix; the first unverified group is the LEG
    # continuation at lines 12-13, which must still collapse into a range.
    assert any(note.startswith("Lines 12") for note in notes)
    assert not any(
        note.startswith("Line 12:") and "count calculation" in note for note in notes
    )
    assert not any(
        note.startswith("Line 13:") and "count calculation" in note for note in notes
    )


# --- Phase 2.3: explained errors ---------------------------------------


def test_count_mismatch_finding_has_expected_actual_and_fix():
    report = validate_pattern(_example("baby_booties.txt"))
    explained = [
        finding
        for finding in report.findings
        if finding.expected is not None and finding.actual is not None
    ]
    assert explained
    assert any(finding.suggestion for finding in explained)


def test_cli_explains_errors_with_counts_and_fix(tmp_path):
    from click.testing import CliRunner

    from crochet_checker.cli import cli

    target = tmp_path / "mismatch.txt"
    target.write_text("Rnd 1: 6 sc in MR [6]\nRnd 2: [inc in each st] x 6 (11)\n")
    result = CliRunner().invoke(cli, ["check", str(target)])
    assert "expected 11" in result.output
    assert "Fix:" in result.output


# --- Phase 3.1: README table stays correct -----------------------------


def test_readme_example_table_matches_actual_statuses():
    readme = (REPO / "README.md").read_text()
    rows = re.findall(
        r"^\| `(examples/[^`]+)` \| `([A-Z_]+)`", readme, flags=re.MULTILINE
    )
    assert len(rows) >= 8
    for relpath, expected_status in rows:
        report = validate_pattern((REPO / relpath).read_text())
        assert str(report.overall_status) == expected_status, relpath
