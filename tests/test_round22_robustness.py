"""Round 22 robustness: hangs, wrong passes, valid-pattern coverage, engines agree.

One section per numbered item in the Round 22 brief. Timing tests follow the
Round-18 convention: warm caches first, then an absolute budget when no
coverage tracer is active, or a scaling invariant under tracing (where wall
clock measures the tracer, not the code).
"""

from __future__ import annotations

import random
import re
import sys
import time

from crochet_checker.validation import validate_pattern
from crochet_checker.verification.engine import verify_text


def _timed(fn, text, budget=None):
    """Run fn(text) after a warm-up call; return (result, cpu_seconds).

    CPU time (process_time), not wall time: on shared CI runners the wall
    clock includes preemption by other tenants and spikes without the
    code doing more work (the Round-18 guardrail lesson). With an
    explicit budget and no tracer active, an over-budget sample is
    re-measured once and the better sample kept, guarding against a
    single sustained contention burst. Budgets themselves never move.
    """
    fn("Round 1: 6 sc (6)\nRound 2: inc x 6 (12)\n")
    start = time.process_time()
    result = fn(text)
    elapsed = time.process_time() - start
    if budget is not None and sys.gettrace() is None and elapsed >= budget:
        start = time.process_time()
        fn(text)
        elapsed = min(elapsed, time.process_time() - start)
    return result, elapsed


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
    small = "Round 1: 6 sc into magic ring (6)\nRounds 2-4: sc around (6)"
    report, elapsed = _timed(validate_pattern, HUGE_RANGE, budget=2.0)
    _small, small_elapsed = _timed(validate_pattern, small)
    _assert_fast(elapsed, 2.0, small_elapsed, "validate_pattern huge round range")
    assert not report.is_valid
    assert "exceeds maximum" in _messages(report)
    trace, elapsed = _timed(verify_text, HUGE_RANGE, budget=2.0)
    _small, small_elapsed = _timed(verify_text, small)
    _assert_fast(elapsed, 2.0, small_elapsed, "verify_text huge round range")
    assert trace.status == "EXECUTION_ERROR"
    assert any("exceeds maximum" in f.message for f in trace.findings)


def test_huge_row_range_rejected_fast():
    text = "Row 1: hdc in each st (6)\nRows 2-1000000: hdc in each st (6)"
    small = "Row 1: hdc in each st (6)\nRows 2-4: hdc in each st (6)"
    report, elapsed = _timed(validate_pattern, text, budget=2.0)
    _small, small_elapsed = _timed(validate_pattern, small)
    _assert_fast(elapsed, 2.0, small_elapsed, "validate_pattern huge row range")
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
    small = "Round 1: 6 sc into magic ring (6)\nRounds 2-4: sc around (6)"

    def _post(payload):
        start = time.process_time()
        resp = client.post("/api/check", json={"pattern_text": payload})
        return resp, time.process_time() - start

    response, elapsed = _post(HUGE_RANGE)
    if sys.gettrace() is None and elapsed >= 5:
        # One re-measure keeping the better sample (see _timed).
        response, retry_elapsed = _post(HUGE_RANGE)
        elapsed = min(elapsed, retry_elapsed)
    _small_resp, small_elapsed = _post(small)
    _assert_fast(elapsed, 5.0, small_elapsed, "web check on huge round range")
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


# --- Item 12: seeded generated patterns, engines agree ---------------------------

def test_bare_restart_at_round1_passes_both_engines():
    assert_both_pass(START + START)


def test_restart_at_round2_fails_both_engines():
    text = (
        "Round 1: 6 sc into magic ring (6)\n"
        "Round 2: inc x 6 (12)\n"
        "Round 3: sc around (12)\n"
        "Round 2: inc x 6 (12)\n"
        "Round 3: sc around (12)\n"
    )
    assert_both_fail(text)


def _gen_rounds_body(rng, max_rounds=5):
    """A valid rounds body with tracked counts; returns (lines, next_number)."""
    lines = ["Round 1: 6 sc into magic ring (6)"]
    count = 6
    nrounds = rng.randint(2, max_rounds)
    r = 2
    while r <= nrounds:
        kinds = ["inc-all", "sc-around"]
        if count % 2 == 0:
            kinds += ["sc-inc", "dec-all", "dec-around", "sc2tog-around",
                      "hdc-dec", "rep-star", "prefix", "suffix-nx", "bracket-around"]
        if count % 3 == 0:
            kinds.append("sc-dec")
        if nrounds - r >= 1:
            kinds.append("range-sc")
        kind = rng.choice(kinds)
        if kind == "inc-all":
            new = count * 2
            lines.append(f"Round {r}: inc x {count} ({new})")
        elif kind == "sc-around":
            new = count
            lines.append(f"Round {r}: sc around ({new})")
        elif kind == "sc-inc":
            new = count + count // 2
            lines.append(f"Round {r}: (sc, inc) x {count // 2} ({new})")
        elif kind == "dec-all":
            new = count // 2
            lines.append(f"Round {r}: dec x {count // 2} ({new})")
        elif kind == "dec-around":
            new = count // 2
            lines.append(f"Round {r}: dec around ({new})")
        elif kind == "sc2tog-around":
            new = count // 2
            lines.append(f"Round {r}: sc2tog around ({new})")
        elif kind == "hdc-dec":
            new = count // 2
            lines.append(f"Round {r}: hdc dec x {count // 2} ({new})")
        elif kind == "rep-star":
            new = count + count // 2
            lines.append(f"Round {r}: *sc in next st, 2 sc in next st; rep from * around ({new})")
        elif kind == "prefix":
            new = count + count // 2
            lines.append(f"Round {r}: {count // 2} x (sc, inc) ({new})")
        elif kind == "suffix-nx":
            new = count + count // 2
            lines.append(f"Round {r}: (sc, inc) {count // 2}x ({new})")
        elif kind == "bracket-around":
            new = count + count // 2
            lines.append(f"Round {r}: [sc, inc] around. ({new} sts)")
        elif kind == "sc-dec":
            new = count - count // 3
            lines.append(f"Round {r}: (sc, dec) x {count // 3} ({new})")
        elif kind == "range-sc":
            new = count
            lines.append(f"Rounds {r}-{r + 1}: sc around ({new})")
            r += 1
        else:  # pragma: no cover - defensive
            new = count
            lines.append(f"Round {r}: sc around ({new})")
        count = new
        r += 1
    return lines


def _gen_rows_body(rng):
    n = rng.choice([10, 12, 20])
    stitch = rng.choice(["sc", "hdc"])
    if stitch == "sc":
        lines = [f"Row 1: ch {n + 1}, sc in 2nd ch from hook and each ch across ({n} sts)"]
        turn = "ch 1"
    else:
        lines = [f"Row 1: ch {n + 2}, hdc in 3rd ch from hook and each ch across ({n} sts)"]
        turn = rng.choice(["ch 1", "ch 2"])
    lines.append(f"Row 2: {turn}, turn, {stitch} in each st across ({n} sts)")
    if rng.random() < 0.5:
        lines.append(f"Row 3: {turn}, turn, {stitch} in each st across ({n} sts)")
    return lines


_HEADING_PAIRS = [
    ("Head:", "Head:"),
    ("**Body**", "**Body**"),
    ("Piece 1:", "Piece 2:"),
    ("Body - brown", "Body - cream"),
    ("## Body", "## Body"),
]


def _gen_valid_pattern(rng):
    kind = rng.choice(["rounds", "rounds", "rows", "two-pieces", "bare-restart"])
    if kind == "rounds":
        return "\n".join(_gen_rounds_body(rng)) + "\n"
    if kind == "rows":
        return "\n".join(_gen_rows_body(rng)) + "\n"
    if kind == "two-pieces":
        first, second = rng.choice(_HEADING_PAIRS)
        return (
            f"{first}\n" + "\n".join(_gen_rounds_body(rng)) + "\n"
            + f"{second}\n" + "\n".join(_gen_rounds_body(rng)) + "\n"
        )
    # bare-restart: two rounds bodies back to back, numbering restarts at 1
    return "\n".join(_gen_rounds_body(rng)) + "\n" + "\n".join(_gen_rounds_body(rng)) + "\n"


_HEADER_LINE_RE = re.compile(r"^\s*(?:-\s*)?(?:rounds?|rnds?|rows?)\b", re.IGNORECASE)


def _break_pattern(rng, text):
    lines = [line for line in text.splitlines() if line.strip()]
    mutation = rng.choice(["count", "duplicate", "reversed", "overlap", "ch0", "oneline"])
    stated = [int(m.group(1)) for line in lines for m in re.finditer(r"\((\d+)", line)]
    last_count = stated[-1] if stated else 6
    if mutation == "count":
        hits = [(i, m) for i, line in enumerate(lines) for m in re.finditer(r"\((\d+)", line)]
        i, m = rng.choice(hits)
        new = int(m.group(1)) + rng.choice([-1, 1, 2])
        if new < 1:
            new = int(m.group(1)) + 1
        lines[i] = lines[i][:m.start(1)] + str(new) + lines[i][m.end(1):]
    elif mutation == "duplicate":
        headers = [i for i, line in enumerate(lines) if _HEADER_LINE_RE.match(line)]
        i = rng.choice(headers[1:] or headers)
        lines.insert(i + 1, lines[i])
    elif mutation == "reversed":
        lines.append(f"Rounds 9-7: sc around ({last_count})")
    elif mutation == "overlap":
        lines.append(f"Rounds 5-8: sc around ({last_count})")
        lines.append(f"Round 6: sc around ({last_count})")
    elif mutation == "ch0":
        headers = [i for i, line in enumerate(lines) if _HEADER_LINE_RE.match(line)]
        i = rng.choice(headers)
        lines[i] = re.sub(r"^([^:]*:)\s*.*$", r"\1 ch 0 (0)", lines[i])
    elif mutation == "oneline":
        if len(lines) < 2 or not (_HEADER_LINE_RE.match(lines[0]) and _HEADER_LINE_RE.match(lines[1])):
            return _break_pattern(rng, text)
        joined = lines[0] + " " + lines[1]
        joined, nsub = re.subn(r"\((\d+)\)\s*$", lambda m: f"({int(m.group(1)) + 7})", joined)
        if not nsub:
            return _break_pattern(rng, text)
        lines = [joined] + lines[2:]
    return "\n".join(lines) + "\n"


def test_seeded_generated_patterns_engines_agree():
    for seed in range(48):
        rng = random.Random(20261211 + seed)
        valid_text = _gen_valid_pattern(rng)
        report = validate_pattern(valid_text)
        assert report.is_valid, f"seed {seed} valid-pattern rejected by validate_pattern: {_messages(report)}\n{valid_text}"
        trace = verify_text(valid_text)
        assert trace.status == "VERIFIED_PASS", f"seed {seed} valid-pattern rejected by verify_text: {trace.status}\n{valid_text}"
        broken_text = _break_pattern(rng, valid_text)
        report = validate_pattern(broken_text)
        assert not report.is_valid, f"seed {seed} broken pattern passed validate_pattern:\n{broken_text}"
        trace = verify_text(broken_text)
        assert trace.status != "VERIFIED_PASS", f"seed {seed} broken pattern passed verify_text:\n{broken_text}"


# --- Item 13: time limits (deep brackets, huge numbers, huge ranges) ---------------

def _produce_errors(text):
    report = validate_pattern(text)
    return [
        str(getattr(f, "message", f))
        for f in report.errors
        if "operations produce" in str(getattr(f, "message", f))
    ]


def test_chain_bridge_stated_count_includes_bridge():
    # "sc 6, ch 2, skip 6 sts (8 sts)": the ch-2 bridge occupies loop
    # positions counted in the stated total (the next round works across
    # it), so the compatibility loop must count non-leading chains when
    # comparing stated vs produced — while a wrong total still fails.
    ok = (
        "Round 1: 12 sc in magic ring (12)\n"
        "Round 2: sc 6, ch 2, skip 6 sts (8 sts)\n"
    )
    assert _produce_errors(ok) == []
    wrong = ok.replace("(8 sts)", "(9 sts)")
    (message,) = _produce_errors(wrong)
    assert "stated 9" in message and "produce 8" in message


def test_per_site_edging_stated_count_not_judged_by_compat_loop():
    # "*[unit]* into each row end across (25 sts)": production multiplies
    # by the number of row ends, which the compatibility loop does not
    # track (the detailed trace resolves it), so no stated-count error
    # may be emitted for the edging row.
    text = (
        "Row 1: ch 21, sc in 2nd ch from hook and each ch across (20 sts)\n"
        "Row 2: ch 1, turn, sc in each st across (20 sts)\n"
        "Row 3: *[sl st, hdc, dc, hdc, sl st]* into each row end across (25 sts)\n"
    )
    assert _produce_errors(text) == []


def test_deep_brackets_fast_both_engines():
    text = "Round 1: " + "[" * 2000 + "sc" + "]" * 2000 + " x 6 (6)"
    _report, elapsed = _timed(validate_pattern, text)
    _small, small_elapsed = _timed(
        validate_pattern, "Round 1: " + "[" * 500 + "sc" + "]" * 500 + " x 6 (6)"
    )
    _assert_fast(elapsed, 2.0, small_elapsed, "validate_pattern on 2000-deep brackets")
    _trace, elapsed = _timed(verify_text, text)
    _small, small_elapsed = _timed(
        verify_text, "Round 1: " + "[" * 500 + "sc" + "]" * 500 + " x 6 (6)"
    )
    _assert_fast(elapsed, 2.0, small_elapsed, "verify_text on 2000-deep brackets")


def test_nested_groups_fast_both_engines():
    text = ("Round 1: 6 sc into magic ring (6)\nRound 2: "
            + "(" * 500 + "sc, inc" + ")" * 500 + " x 6 (18)")
    _report, elapsed = _timed(validate_pattern, text)
    _small, small_elapsed = _timed(
        validate_pattern,
        "Round 1: 6 sc into magic ring (6)\nRound 2: " + "(" * 125 + "sc, inc" + ")" * 125 + " x 6 (18)",
    )
    _assert_fast(elapsed, 2.0, small_elapsed, "validate_pattern on nested groups")
    _trace, elapsed = _timed(verify_text, text)
    _small, small_elapsed = _timed(
        verify_text,
        "Round 1: 6 sc into magic ring (6)\nRound 2: " + "(" * 125 + "sc, inc" + ")" * 125 + " x 6 (18)",
    )
    _assert_fast(elapsed, 2.0, small_elapsed, "verify_text on nested groups")


def test_huge_repeat_count_fast_both_engines():
    text = "Round 1: 6 sc into magic ring (6)\nRound 2: inc x 999999999 (12)"
    small = "Round 1: 6 sc into magic ring (6)\nRound 2: inc x 9999 (12)"
    _report, elapsed = _timed(validate_pattern, text, budget=2.0)
    _small, small_elapsed = _timed(validate_pattern, small)
    _assert_fast(elapsed, 2.0, small_elapsed, "validate_pattern huge repeat")
    assert not _report.is_valid
    _trace, elapsed = _timed(verify_text, text, budget=2.0)
    _small, small_elapsed = _timed(verify_text, small)
    _assert_fast(elapsed, 2.0, small_elapsed, "verify_text huge repeat")
    assert _trace.status != "VERIFIED_PASS"


def test_huge_stated_count_fails_both_engines():
    assert_both_fail("Round 1: 6 sc into magic ring (999999999999)")


def test_huge_round_number_fast_both_engines():
    text = "Round 999999999999: sc around (6)"
    small = "Round 9999: sc around (6)"
    _report, elapsed = _timed(validate_pattern, text, budget=2.0)
    _small, small_elapsed = _timed(validate_pattern, small)
    _assert_fast(elapsed, 2.0, small_elapsed, "validate_pattern huge round number")
    _trace, elapsed = _timed(verify_text, text, budget=2.0)
    _small, small_elapsed = _timed(verify_text, small)
    _assert_fast(elapsed, 2.0, small_elapsed, "verify_text huge round number")
