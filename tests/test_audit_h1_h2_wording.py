"""Audit H1/H2 regressions (Round 14b).

H2: "ch 12, dc in 4th ch from hook and in each ch across (12)" used to be
VERIFIED_PASS by the canonical engine: the parser only recognised the
"in 2nd ch from hook and ... across" phrasing, so the dc clause was
dropped and the foundation chain count (12) matched the declared total.
Rule now applied in both engines' counting (and documented in the
adapter): chains skipped to the ordinal target are consumed by the
turning chain, and round totals count worked stitches only — so the
example row produces 9 dc and "(12)" is an error, "(9)" passes.

H1: common amigurumi wording was rejected or silently miscounted:
"(sc, inc) around" / "*sc, inc; repeat from * around" ran the repeat
once instead of filling the available stitches, and
"2 sc in each st around [12] after 6 stitches" was miscounted (the
multiplier was ignored, the bracketed total was not recognised as the
declared count because of the trailing clause, and the main validator
flagged the word "after" as an undefined abbreviation).
"""

import pytest

from crochet_checker.parser.parser import CrochetParser
from crochet_checker.validation import validate_pattern
from crochet_checker.verification.engine import verify_text

H2_TEXT = "Round 1: ch 12, dc in 4th ch from hook and in each ch across ({total})"
SETUP8 = "Round 1: 8 sc in magic ring (8)\n"


# --- H2: canonical engine ---------------------------------------------------


def test_h2_wrong_declared_total_fails():
    trace = verify_text(H2_TEXT.format(total=12))
    assert trace.status == "VERIFIED_FAIL"
    assert trace.ending_count == 9
    assert any(
        "declared ending count 12" in f.message and "9" in f.message
        for f in trace.findings
    )


def test_h2_correct_declared_total_passes():
    trace = verify_text(H2_TEXT.format(total=9))
    assert trace.status == "VERIFIED_PASS"
    assert trace.ending_count == 9
    assert trace.findings == []


def test_h2_sc_foundation_row_passes_without_unworked_error():
    trace = verify_text(
        "Round 1: ch 10, sc in 2nd ch from hook and in each ch across (9)"
    )
    assert trace.status == "VERIFIED_PASS"
    trace_bad = verify_text(
        "Round 1: ch 10, sc in 2nd ch from hook and in each ch across (10)"
    )
    assert trace_bad.status == "VERIFIED_FAIL"


# --- H2: main parser ordinal handling ---------------------------------------


@pytest.mark.parametrize("stitch", ["sc", "hdc", "dc", "tr"])
@pytest.mark.parametrize("ordinal", ["2nd", "3rd", "4th", "5th", "fourth"])
def test_parser_keeps_stitch_clause_for_any_ordinal(stitch, ordinal):
    parsed = CrochetParser().parse(
        f"Round 1: ch 12, {stitch} in {ordinal} ch from hook "
        "and in each ch across (9)"
    )
    ops = [
        op
        for item in parsed.rounds
        for inst in item.instructions
        for op in inst.operations
    ]
    types = {
        str(op.stitch_type.value if hasattr(op.stitch_type, "value") else op.stitch_type)
        for op in ops
    }
    expected = {
        "sc": "single_crochet",
        "hdc": "half_double_crochet",
        "dc": "double_crochet",
        "tr": "treble_crochet",
    }[stitch]
    assert expected in types


def test_h2_main_validator_never_passes_wrong_total():
    # The main pipeline's count assessment cannot calculate foundation
    # rows with an ordinal clause and honestly reports NEEDS_REVIEW
    # (no score); crucially it must not PASS the wrong total 12.
    report = validate_pattern(H2_TEXT.format(total=12))
    assert report.overall_status != "PASS"
    assert report.score != 100


# --- H1b/H1c: "around" fill semantics ----------------------------------------


def test_around_repeat_fills_available_stitches():
    trace = verify_text(SETUP8 + "Round 2: (sc, inc) around (12)")
    assert trace.status == "VERIFIED_PASS"
    assert trace.ending_count == 12


def test_star_repeat_from_around_fills_available_stitches():
    trace = verify_text(SETUP8 + "Round 2: *sc, inc; repeat from * around (12)")
    assert trace.status == "VERIFIED_PASS"
    assert trace.ending_count == 12


def test_around_fill_reports_remainder():
    # 5 available stitches cannot tile (sc, inc) groups of 2: one stitch
    # remains unworked and the round must fail, not silently pass.
    trace = verify_text(
        "Round 1: 5 sc in magic ring (5)\nRound 2: (sc, inc) around (12)"
    )
    assert trace.status == "VERIFIED_FAIL"
    assert any("unworked" in f.message for f in trace.findings)


# --- H1a: counted "in each st around" ----------------------------------------


def test_counted_each_stitch_around_canonical():
    text = (
        "Round 1: 6 sc in magic ring (6)\n"
        "Round 2: 2 sc in each st around [12] after 6 stitches"
    )
    trace = verify_text(text)
    assert trace.status == "VERIFIED_PASS"
    assert trace.ending_count == 12


def test_counted_each_stitch_around_declared_mismatch_fails():
    text = (
        "Round 1: 6 sc in magic ring (6)\n"
        "Round 2: 2 sc in each st around [10] after 6 stitches"
    )
    trace = verify_text(text)
    assert trace.status == "VERIFIED_FAIL"
    assert any("declared ending count 10" in f.message for f in trace.findings)


def test_counted_each_stitch_around_main_validator():
    text = (
        "Round 1: 6 sc in magic ring (6)\n"
        "Round 2: 2 sc in each st around [12] after 6 stitches"
    )
    report = validate_pattern(text)
    messages = [getattr(e, "message", str(e)) for e in report.errors]
    assert not any("Undefined abbreviation 'after'" in m for m in messages)
    assert report.overall_status == "PASS"
    assert report.score == 100
