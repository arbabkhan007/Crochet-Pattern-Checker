"""Round 22 robustness: hangs, wrong passes, valid-pattern coverage, engines agree.

One section per numbered item in the Round 22 brief. Timing tests follow the
Round-18 convention: warm caches first, then an absolute budget when no
coverage tracer is active, or a scaling invariant under tracing (where wall
clock measures the tracer, not the code).
"""

from __future__ import annotations

import sys
import time

from crochet_checker.validation import validate_pattern
from crochet_checker.verification.engine import verify_text


def _timed(fn, text):
    """Run fn(text) after a warm-up call; return (result, elapsed_seconds)."""
    fn("Round 1: 6 sc (6)\nRound 2: inc x 6 (12)\n")
    start = time.perf_counter()
    result = fn(text)
    return result, time.perf_counter() - start


def _assert_fast(elapsed, budget, small_elapsed, label):
    if sys.gettrace() is None:
        assert elapsed < budget, f"{label} took {elapsed:.2f}s (budget {budget}s)"
        return
    # Under coverage tracing, assert the scaling invariant instead: 4x the
    # input must cost well under 16x (quadratic) time.
    assert elapsed < 6.0 * small_elapsed + 1.0, (
        f"{label} scales super-linearly under tracing: {elapsed:.2f}s vs "
        f"{small_elapsed:.2f}s for a quarter of the input"
    )


# --- Item 1: long-whitespace regex backtracking ----------------------------

def test_long_whitespace_validates_fast():
    text = "Round 1:" + " " * 200_000 + "x"
    _report, elapsed = _timed(validate_pattern, text)
    _small, small_elapsed = _timed(validate_pattern, "Round 1:" + " " * 50_000 + "x")
    _assert_fast(elapsed, 1.0, small_elapsed, "validate_pattern on 200k-spaces line")


def test_long_whitespace_verifies_fast():
    text = "Round 1:" + " " * 200_000 + "x"
    _trace, elapsed = _timed(verify_text, text)
    _small, small_elapsed = _timed(verify_text, "Round 1:" + " " * 50_000 + "x")
    _assert_fast(elapsed, 1.0, small_elapsed, "verify_text on 200k-spaces line")


# --- Item 2: huge round/row ranges must be capped before expansion ---------

HUGE_RANGE = "Round 1: 6 sc into magic ring (6)\nRounds 2-1000000: sc around (6)"


def _messages(report):
    parts = []
    for coll in ("errors", "findings", "warnings"):
        for f in getattr(report, coll, []) or []:
            parts.append(str(getattr(f, "message", f)))
    return " ".join(parts)


def test_huge_round_range_rejected_fast_both_engines():
    start = time.perf_counter()
    report = validate_pattern(HUGE_RANGE)
    assert time.perf_counter() - start < 2
    assert not report.is_valid
    assert "exceeds maximum" in _messages(report)
    start = time.perf_counter()
    trace = verify_text(HUGE_RANGE)
    assert time.perf_counter() - start < 2
    assert trace.status == "EXECUTION_ERROR"
    assert any("exceeds maximum" in f.message for f in trace.findings)


def test_huge_row_range_rejected_fast():
    text = "Row 1: hdc in each st (6)\nRows 2-1000000: hdc in each st (6)"
    start = time.perf_counter()
    report = validate_pattern(text)
    assert time.perf_counter() - start < 2
    assert not report.is_valid
    assert "exceeds maximum" in _messages(report)


def test_huge_range_cli_short_error(tmp_path):
    import os
    import subprocess

    target = tmp_path / "huge-range.txt"
    target.write_text(HUGE_RANGE + "\n", encoding="utf-8")
    from pathlib import Path

    repo_root = Path(__file__).resolve().parents[1]
    env = dict(os.environ)
    env["PYTHONPATH"] = str(repo_root / "src") + os.pathsep + env.get("PYTHONPATH", "")
    start = time.perf_counter()
    result = subprocess.run(
        [sys.executable, "-m", "crochet_checker.cli", "check", str(target)],
        cwd=str(repo_root),
        env=env, capture_output=True, text=True, timeout=60,
    )
    assert time.perf_counter() - start < 15
    combined = result.stdout + result.stderr
    assert result.returncode != 0
    assert "exceeds maximum" in combined
    assert "Traceback" not in combined


def test_huge_range_web_client_error_fast():
    from fastapi.testclient import TestClient

    from crochet_checker.web.app import app

    client = TestClient(app)
    start = time.perf_counter()
    response = client.post("/api/check", json={"pattern_text": HUGE_RANGE})
    assert time.perf_counter() - start < 5
    assert response.status_code == 400
    assert "exceeds maximum" in response.json()["detail"]


def test_legit_range_still_expands():
    from crochet_checker.parser.parser import CrochetParser

    parsed = CrochetParser().parse(
        "Round 1: 6 sc into magic ring (6)\nRounds 2-4: sc around (6)"
    )
    assert [r.round_number for r in parsed.rounds] == [1, 2, 3, 4]


# --- Shared helpers for P1/P2 engine-agreement cases ------------------------

def assert_both_fail(text):
    report = validate_pattern(text)
    assert not report.is_valid, f"validate_pattern passed: {text!r}"
    trace = verify_text(text)
    assert trace.status != "VERIFIED_PASS", f"verify_text passed: {text!r}"


def assert_both_pass(text):
    report = validate_pattern(text)
    assert report.is_valid, f"validate_pattern failed: {text!r} -> {_messages(report)}"
    trace = verify_text(text)
    assert trace.status == "VERIFIED_PASS", f"verify_text failed: {text!r} -> {trace.status}"


START = "Round 1: 6 sc into magic ring (6)\nRound 2: inc x 6 (12)\n"


# --- Item 3: repeated later round number ------------------------------------

def test_repeated_round_number_fails_both_engines():
    assert_both_fail(START + "Round 3: sc around (12)\nRound 3: sc around (12)")


def test_repeated_round9_fails_both_engines():
    assert_both_fail(
        START + "Round 3: sc around (12)\nRound 9: sc around (12)\nRound 9: sc around (12)"
    )


def test_single_round9_and_valid_sequence_pass():
    assert_both_pass(START + "Round 3: sc around (12)\nRound 4: sc around (12)")


# --- Item 4: reversed round range -------------------------------------------

def test_reversed_range_fails_both_engines():
    assert_both_fail(START + "Rounds 5-3: sc around (12)")


def test_forward_range_passes_both_engines():
    assert_both_pass(START + "Rounds 3-5: sc around (12)")


# --- Item 5: single round inside a preceding range --------------------------

def test_round_inside_preceding_range_fails_both_engines():
    assert_both_fail(START + "Rounds 3-6: sc around (12)\nRound 5: sc around (12)")


def test_round_after_range_end_passes_both_engines():
    assert_both_pass(START + "Rounds 3-6: sc around (12)\nRound 7: sc around (12)")


# --- Item 6: two rounds on one line ------------------------------------------

def test_two_rounds_one_line_wrong_count_fails_both_engines():
    assert_both_fail("Round 1: 6 sc in MR (6) Round 2: inc x 6 (99)")


def test_two_rounds_one_line_correct_count_passes_both_engines():
    assert_both_pass("Round 1: 6 sc in MR (6) Round 2: inc x 6 (12)")


# --- Item 7: zero chain makes no chain -----------------------------------------

def test_ch_zero_fails_both_engines():
    assert_both_fail("Round 1: ch 0 (0)")


def test_ch_zero_before_valid_stitches_fails_both_engines():
    assert_both_fail("Round 1: ch 0, 6 sc in MR (6)")


def test_chain_zero_spelled_fails_both_engines():
    assert_both_fail("Round 1: chain 0, 6 sc in MR (6)")


def test_empty_zero_round_fails_both_engines():
    assert_both_fail("Round 1: (0)")


def test_instructionless_zero_round_fails_both_engines():
    assert_both_fail("Round 1: frobnicate xyzzy (0)")


def test_nonzero_chain_passes_both_engines():
    assert_both_pass("Round 1: ch 10, sl st to join (10)")


# --- Item 8: common valid Round 3 forms -----------------------------------------

def test_rep_from_asterisk_passes_both_engines():
    assert_both_pass(START + "Round 3: *sc in next st, 2 sc in next st; rep from * around (18)")


def test_rep_from_asterisk_wrong_count_fails():
    assert_both_fail(START + "Round 3: *sc in next st, 2 sc in next st; rep from * around (17)")


def test_group_6x_suffix_passes_both_engines():
    assert_both_pass(START + "Round 3: (sc in next st, inc) 6x (18)")


def test_group_6x_suffix_wrong_count_fails():
    assert_both_fail(START + "Round 3: (sc in next st, inc) 6x (19)")


def test_prefix_multiplier_bracket_count_passes_both_engines():
    assert_both_pass(START + "Round 3: 6 x (sc, inc) [18]")


def test_prefix_multiplier_bracket_count_wrong_count_fails():
    assert_both_fail(START + "Round 3: 6 x (sc, inc) [17]")


def test_bracket_around_sts_passes_both_engines():
    assert_both_pass(START + "Round 3: [sc, inc] around. (18 sts)")


def test_bracket_around_sts_wrong_count_fails():
    assert_both_fail(START + "Round 3: [sc, inc] around. (19 sts)")


def test_sc2tog_around_passes_both_engines():
    assert_both_pass(START + "Round 3: sc2tog around (6)")


def test_sc2tog_around_wrong_count_fails():
    assert_both_fail(START + "Round 3: sc2tog around (7)")


def test_dec_around_passes_both_engines():
    assert_both_pass(START + "Round 3: dec around (6)")


def test_dec_around_wrong_count_fails():
    assert_both_fail(START + "Round 3: dec around (5)")


def test_hdc_dec_times_passes_both_engines():
    assert_both_pass(START + "Round 3: hdc dec x 6 (6)")


def test_hdc_dec_times_wrong_count_fails():
    assert_both_fail(START + "Round 3: hdc dec x 6 (7)")


# --- Item 9: piece headings -----------------------------------------------------

def _two_pieces(first_heading, second_heading, second_count="12"):
    return (
        f"{first_heading}\n"
        "Round 1: 6 sc into magic ring (6)\n"
        "Round 2: inc x 6 (12)\n"
        f"{second_heading}\n"
        "Round 1: 6 sc into magic ring (6)\n"
        f"Round 2: inc x 6 ({second_count})\n"
    )


def test_head_colon_heading_passes_both_engines():
    assert_both_pass(_two_pieces("Head:", "Head:"))


def test_head_colon_heading_wrong_count_fails():
    assert_both_fail(_two_pieces("Head:", "Head:", second_count="13"))


def test_bold_body_heading_passes_both_engines():
    assert_both_pass(_two_pieces("**Body**", "**Body**"))


def test_bold_body_heading_wrong_count_fails():
    assert_both_fail(_two_pieces("**Body**", "**Body**", second_count="13"))


def test_piece_number_headings_pass_both_engines():
    assert_both_pass(_two_pieces("Piece 1:", "Piece 2:"))


def test_piece_number_headings_wrong_count_fails():
    assert_both_fail(_two_pieces("Piece 1:", "Piece 2:", second_count="13"))


def test_body_color_heading_passes_both_engines():
    assert_both_pass(_two_pieces("Body - brown", "Body - brown"))


def test_body_color_heading_wrong_count_fails():
    assert_both_fail(_two_pieces("Body - brown", "Body - brown", second_count="13"))


# --- Item 10: bullet-list lines ---------------------------------------------------

BULLETED = "- Round 1: 6 sc into magic ring (6)\n- Round 2: inc x 6 (12)\n"


def test_bullet_lines_pass_both_engines():
    assert_both_pass(BULLETED)


def test_bullet_lines_wrong_count_fails():
    assert_both_fail(BULLETED.replace("(12)", "(13)"))


def test_bullet_lines_fully_counted():
    report = validate_pattern(BULLETED)
    assert report.is_valid
    assert "Not counted" not in _messages(report)


# --- Item 11: hdc rows turned with ch 1 -------------------------------------------

HDC_TURN = (
    "Row 1: ch 22, hdc in 3rd ch from hook and each ch across (20 sts)\n"
    "Row 2: ch 1, turn, hdc in each st across (20 sts)"
)


def test_hdc_ch1_turn_warns_not_errors():
    report = validate_pattern(HDC_TURN)
    assert not report.errors, _messages(report)
    assert any("too short to turn for a hdc" in str(getattr(w, "message", w)) for w in report.warnings)
    assert verify_text(HDC_TURN).status == "VERIFIED_PASS"


def test_hdc_ch2_turn_passes_both_engines():
    assert_both_pass(HDC_TURN.replace("ch 1, turn", "ch 2, turn"))


def test_hdc_ch1_turn_wrong_count_fails():
    assert_both_fail(
        "Row 1: ch 22, hdc in 3rd ch from hook and each ch across (20 sts)\n"
        "Row 2: ch 1, turn, hdc in each st across (19 sts)"
    )
