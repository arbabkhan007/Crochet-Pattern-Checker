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
