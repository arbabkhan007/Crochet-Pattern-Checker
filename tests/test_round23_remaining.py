"""Round 23 follow-up: dc/tr ch 1 turns and remaining notation forms.

Both engines (validate_pattern and verify_text) must agree on every case:
valid uses of each form pass (VP may warn), wrong stated counts still fail.
"""

from __future__ import annotations

from crochet_checker.validation import validate_pattern
from crochet_checker.verification.engine import verify_text


def _messages(report):
    return [str(getattr(f, "message", f)) for f in report.errors]


def assert_both_fail(text):
    report = validate_pattern(text)
    assert not report.is_valid, f"validate_pattern passed: {text!r} -> {_messages(report)}"
    trace = verify_text(text)
    assert trace.status != "VERIFIED_PASS", f"verify_text passed: {text!r} -> {trace.status}"


def assert_both_pass(text):
    report = validate_pattern(text)
    assert report.is_valid, f"validate_pattern failed: {text!r} -> {_messages(report)}"
    trace = verify_text(text)
    assert trace.status == "VERIFIED_PASS", f"verify_text failed: {text!r} -> {trace.status}"


START = "Round 1: 6 sc into magic ring (6)\nRound 2: inc x 6 (12)\n"


# --- dc/tr rows turned with ch 1 ----------------------------------------------

DC_ROWS = (
    "Row 1: ch 31, dc in 4th ch from hook and each ch across (28 sts)\n"
    "Row 2: ch 1, turn, dc in each st across ({count} sts)\n"
)
TR_ROWS = (
    "Row 1: ch 41, tr in 5th ch from hook and each ch across (37 sts)\n"
    "Row 2: ch 1, turn, tr in each st across ({count} sts)\n"
)


def test_dc_ch1_turn_passes_both_engines():
    assert_both_pass(DC_ROWS.format(count=28))


def test_tr_ch1_turn_passes_both_engines():
    assert_both_pass(TR_ROWS.format(count=37))


def test_dc_ch1_turn_wrong_count_fails_both_engines():
    assert_both_fail(DC_ROWS.format(count=27))


def test_tr_ch1_turn_wrong_count_fails_both_engines():
    assert_both_fail(TR_ROWS.format(count=36))


# --- number-word repeat counts -------------------------------------------------

def test_six_times_passes_both_engines():
    assert_both_pass(START + "Round 3: (sc, inc) six times (18)\n")


def test_six_times_wrong_count_fails_both_engines():
    assert_both_fail(START + "Round 3: (sc, inc) six times (17)\n")


def test_star_six_times_passes_both_engines():
    assert_both_pass(START + "Round 3: *sc, inc* six times (18)\n")


# --- brace repeat delimiters ---------------------------------------------------

def test_brace_repeat_passes_both_engines():
    assert_both_pass(START + "Round 3: {sc, inc} x 6 (18)\n")


def test_brace_repeat_wrong_count_fails_both_engines():
    assert_both_fail(START + "Round 3: {sc, inc} x 6 (17)\n")


# --- invdec --------------------------------------------------------------------

INVDEC = START + "Round 3: (sc, inc) x 6 (18)\nRound 4: invdec x 6 ({count})\n"


def test_invdec_passes_both_engines():
    assert_both_pass(INVDEC.format(count=6))


def test_invdec_wrong_count_fails_both_engines():
    assert_both_fail(INVDEC.format(count=5))


# --- trailing // comments ------------------------------------------------------

def test_slash_comment_passes_both_engines():
    assert_both_pass(
        "Round 1: 6 sc into magic ring (6)\nRound 2: sc around (6) // nice\n"
    )


def test_slash_comment_wrong_count_fails_both_engines():
    assert_both_fail(
        "Round 1: 6 sc into magic ring (6)\nRound 2: sc around (7) // nice\n"
    )


# --- stated-count separators: "= N" and "-- N sts" -----------------------------

def test_equals_stated_count_passes_both_engines():
    assert_both_pass(START + "Round 3: (sc, inc) x 6 = 18\n")


def test_equals_stated_count_wrong_fails_both_engines():
    assert_both_fail(START + "Round 3: (sc, inc) x 6 = 17\n")


def test_dashdash_stated_count_passes_both_engines():
    assert_both_pass(START + "Round 3: (sc, inc) x 6 -- 18 sts\n")


def test_dashdash_stated_count_wrong_fails_both_engines():
    assert_both_fail(START + "Round 3: (sc, inc) x 6 -- 17 sts\n")


# --- bullet prefixes -----------------------------------------------------------

def test_bullet_rounds_pass_both_engines():
    assert_both_pass(
        "• Round 1: 6 sc into magic ring (6)\n• Round 2: inc x 6 (12)\n"
    )


def test_bullet_rounds_wrong_count_fails_both_engines():
    assert_both_fail(
        "• Round 1: 6 sc into magic ring (6)\n• Round 2: inc x 6 (11)\n"
    )


def test_bullet_rows_pass_both_engines():
    assert_both_pass(
        "• Row 1: ch 22, hdc in 3rd ch from hook and each ch across (20 sts)\n"
        "• Row 2: ch 2, turn, hdc in each st across (20 sts)\n"
    )


# --- enumerated line prefixes --------------------------------------------------

def test_numbered_lines_pass_both_engines():
    assert_both_pass(
        "1) Round 1: 6 sc into magic ring (6)\n2) Round 2: inc x 6 (12)\n"
    )


def test_numbered_lines_wrong_count_fails_both_engines():
    assert_both_fail(
        "1) Round 1: 6 sc into magic ring (6)\n2) Round 2: inc x 6 (11)\n"
    )


def test_numbered_rows_pass_both_engines():
    assert_both_pass(
        "1) Row 1: ch 22, hdc in 3rd ch from hook and each ch across (20 sts)\n"
        "2) Row 2: ch 2, turn, hdc in each st across (20 sts)\n"
    )
