"""Verdict agreement: web (validate_pattern), CLI, and the canonical axiom
engine must return the same result for the same pattern text.

Cases (default prefix unless a case replaces it):
    Round 1: 6 sc into magic ring (6)
    Round 2: inc x 6 (12)
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from crochet_checker.axioms import verify_pattern_axioms  # noqa: E402
from crochet_checker.validation.validator import validate_pattern  # noqa: E402

PREFIX = "Round 1: 6 sc into magic ring (6)\nRound 2: inc x 6 (12)\n"
CASE_A = PREFIX + "Round 3: (sc, inc) x 4 (12)\n"  # 4 stitches left unworked
CASE_B = "Round 1: 6 sc (6)\n" * 3  # repeated round number
CASE_C = PREFIX + "Round 3: with red, sc in each st around (12)\n"  # colour change
CASE_D = "Round 1: ch 0 (0)\n"  # zero-length foundation chain


def _cli_returncode(tmp_path: Path, text: str) -> int:
    target = tmp_path / "pattern.txt"
    target.write_text(text, encoding="utf-8")
    env = dict(os.environ)
    env["PYTHONPATH"] = str(ROOT / "src") + os.pathsep + env.get("PYTHONPATH", "")
    result = subprocess.run(
        [sys.executable, "-m", "crochet_checker.cli", "check", str(target)],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=180,
    )
    return result.returncode


def test_case_a_unworked_stitches_error_on_every_engine(tmp_path):
    report = validate_pattern(CASE_A)
    assert report.overall_status == "ERROR", report.errors
    assert verify_pattern_axioms(CASE_A).status == "FAILED"
    assert _cli_returncode(tmp_path, CASE_A) != 0


def test_case_b_repeated_round_error_on_every_engine(tmp_path):
    report = validate_pattern(CASE_B)
    assert report.overall_status == "ERROR", report.errors
    assert verify_pattern_axioms(CASE_B).status == "FAILED"
    assert _cli_returncode(tmp_path, CASE_B) != 0


def test_case_c_colour_change_passes_on_every_engine(tmp_path):
    report = validate_pattern(CASE_C)
    assert report.overall_status == "PASS", report.errors
    assert verify_pattern_axioms(CASE_C).status == "PROVED"
    assert _cli_returncode(tmp_path, CASE_C) == 0


def test_case_d_zero_chain_error_on_every_engine(tmp_path):
    report = validate_pattern(CASE_D)
    assert report.overall_status == "ERROR", report.errors
    assert verify_pattern_axioms(CASE_D).status == "FAILED"
    assert _cli_returncode(tmp_path, CASE_D) != 0


@pytest.mark.parametrize(
    "text,main_ok",
    [(CASE_A, False), (CASE_B, False), (CASE_C, True), (CASE_D, False)],
)
def test_engines_agree(text, main_ok):
    main_verdict = validate_pattern(text).overall_status
    canonical_verdict = verify_pattern_axioms(text).status
    if main_ok:
        assert main_verdict == "PASS"
        assert canonical_verdict == "PROVED"
    else:
        assert main_verdict == "ERROR"
        assert canonical_verdict == "FAILED"
