"""Round-5 regressions.

* ``dec. DO NOT TURN.`` must keep its decrease (heel Row 10 of
  ``ns16_mini_stocking``).
* A ``NEEDS_REVIEW`` verdict must not sit beside a perfect score: when
  counts are assumed from the writer's stated totals the score is
  withheld (``None``) rather than reported as 100/100.
* Count messages must agree in number ("1 stitch", not "1 stitches").
* The README example table lists the multi-piece examples.
"""

import re
from pathlib import Path

from crochet_checker.parser.parser import CrochetParser
from crochet_checker.validation.validator import validate_pattern
from crochet_checker.verification.verdict import verify_pattern

REPO = Path(__file__).resolve().parents[1]
EXAMPLES = REPO / "examples"


def _messages(report):
    return [
        str(getattr(item, "message", item))
        for item in list(report.errors) + list(report.warnings)
    ]


def _example(name):
    return (EXAMPLES / name).read_text()


def test_dec_before_do_not_turn_sentence_is_counted():
    instructions = CrochetParser()._parse_instruction_text(
        "Ch 1, sc 2, dec. DO NOT TURN. (3)",
        "Row 10: Ch 1, sc 2, dec. DO NOT TURN. (3)",
    )
    ops = [op for inst in instructions for op in inst.operations]
    values = [getattr(op.stitch_type, "value", "") for op in ops]
    assert "decrease" in values
    assert instructions[0].stated_stitch_count == 3


def test_dec_before_bare_turn_is_counted():
    instructions = CrochetParser()._parse_instruction_text(
        "Ch 1, sc 2, dec TURN. (3)",
        "Row 10: Ch 1, sc 2, dec TURN. (3)",
    )
    ops = [op for inst in instructions for op in inst.operations]
    values = [getattr(op.stitch_type, "value", "") for op in ops]
    assert "decrease" in values


def test_ns16_row10_has_no_false_decrease_or_unworked_findings():
    report = validate_pattern(_example("ns16_mini_stocking.txt"))
    messages = _messages(report)
    assert not any("without a decrease" in m for m in messages)
    assert not any("Row 10 turns with" in m for m in messages)
    assert report.errors == []


def test_count_messages_agree_in_number():
    report = validate_pattern(_example("ns16_mini_stocking.txt"))
    messages = _messages(report)
    joined = "\n".join(messages)
    # "11 stitches" is fine; a bare "1 stitches" is not.
    assert not re.search(r"(?<![0-9])1 stitches\b", joined)
    # Row 8 really does leave one stitch unworked (short row), said so
    # in the singular.
    assert any("Row 8 turns with 1 stitch unworked" in m for m in messages)


def test_needs_review_withholds_score():
    # ns16_mini_stocking still has assumed counts (fire_goat_2027 became
    # fully verified in the phase round, so it no longer serves here).
    report = validate_pattern(_example("ns16_mini_stocking.txt"))
    assert report.overall_status == "NEEDS_REVIEW"
    assert report.errors == []
    assert report.score is None
    assert report.not_checked  # counts were assumed, hence the review


def test_pass_still_reports_score_100():
    report = validate_pattern(_example("simple_hat.txt"))
    assert report.overall_status == "PASS"
    assert report.score == 100


def test_verdict_withholds_score_for_needs_review():
    verdict = verify_pattern(_example("ns16_mini_stocking.txt"))
    assert verdict.status == "NEEDS_REVIEW"
    assert verdict.score is None


def test_cli_shows_withheld_score_not_100():
    from click.testing import CliRunner

    from crochet_checker.cli import cli

    result = CliRunner().invoke(
        cli, ["check", str(EXAMPLES / "ns16_mini_stocking.txt")]
    )
    assert "Score: not scored" in result.output
    assert "100/100" not in result.output


def test_readme_lists_multipiece_examples():
    readme = (REPO / "README.md").read_text()
    assert "examples/fire_goat_2027.txt" in readme
    assert "examples/ns16_mini_stocking.txt" in readme
