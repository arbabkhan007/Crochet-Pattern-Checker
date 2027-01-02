"""Part 2 (backend audit): one honest verdict across entry points.

Reproductions that motivated these tests (2026-12-11 audit):
- CLI ``check`` on gibberish/prose-only text exited 0 with
  ``valid: true`` and score 100/100, while web returned NEEDS_REVIEW:
  the CLI never applied the empty-pattern downgrade the web/verdict
  surfaces apply.
- Canonical ``verify_text`` on empty/gibberish/prose text returned
  EXECUTION_ERROR ("no rounds found" / malformed header) instead of
  NEEDS_REVIEW.
- Web, CLI and the engines each presented their own verdict vocabulary
  with no single shared verdict field.
"""

import json
import pathlib

from click.testing import CliRunner

from crochet_checker.cli import cli
from crochet_checker.verification.engine import verify_text

GIBBERISH = "blorp zanzibar quuxl frobnicate wizzle\nsnarple doop de-doop baz\n"
PROSE = "This is just a story about a bear. He likes honey.\n"
PASS_TEXT = "Round 1: 6 sc in MR (6)\nRound 2: inc in each st around (12)\n"


def _cli_check_json(tmp_path, text):
    target = tmp_path / "pattern.md"
    target.write_text(text, encoding="utf-8")
    result = CliRunner().invoke(cli, ["check", str(target), "--json"])
    payload = json.loads(result.output) if result.output.strip().startswith("{") else {}
    return result, payload


# --- F1: CLI applies the empty-pattern downgrade ---------------------------


def test_cli_gibberish_is_needs_review_not_pass(tmp_path):
    result, payload = _cli_check_json(tmp_path, GIBBERISH)
    assert result.exit_code == 1, result.output
    assert payload["valid"] is False
    assert payload["legacy_status"] == "NEEDS_REVIEW"
    assert payload["combined_status"] == "NEEDS_REVIEW"
    assert payload["score"] is None


def test_cli_prose_only_is_needs_review_not_pass(tmp_path):
    result, payload = _cli_check_json(tmp_path, PROSE)
    assert result.exit_code == 1, result.output
    assert payload["valid"] is False
    assert payload["legacy_status"] == "NEEDS_REVIEW"


def test_cli_legit_pattern_still_passes(tmp_path):
    result, payload = _cli_check_json(tmp_path, PASS_TEXT)
    assert result.exit_code == 0, result.output
    assert payload["valid"] is True
    assert payload["legacy_status"] == "PASS"


# --- F2: canonical engine returns NEEDS_REVIEW for unreadable input --------


def test_canonical_empty_input_needs_review():
    trace = verify_text("", pid="empty")
    assert trace.status == "NEEDS_REVIEW"
    assert any("No countable rounds" in f.message for f in trace.findings)


def test_canonical_gibberish_needs_review():
    trace = verify_text(GIBBERISH, pid="gibberish")
    assert trace.status == "NEEDS_REVIEW"


def test_canonical_prose_only_needs_review():
    trace = verify_text(PROSE, pid="prose")
    assert trace.status == "NEEDS_REVIEW"


def test_canonical_pattern_shaped_limit_failure_stays_execution_error():
    # Pattern-shaped text that trips a parser limit keeps the established
    # EXECUTION_ERROR contract (see test_repeat_expansion_limits).
    trace = verify_text("Round 1: (sc) x 999999999 (6)\n", pid="stress")
    assert trace.status == "EXECUTION_ERROR"
    assert any("exceeds maximum" in f.message for f in trace.findings)


# --- F4: upload reads are bounded before the size check --------------------


def test_upload_oversized_file_rejected_413():
    from fastapi.testclient import TestClient

    from crochet_checker.web.app import app

    client = TestClient(app)
    big = b"sc " * 100_000  # 300_000 bytes > 200_000 ceiling
    response = client.post("/api/upload", files={"file": ("big.md", big)})
    assert response.status_code == 413


def test_upload_valid_pattern_ok_with_verdict():
    from fastapi.testclient import TestClient

    from crochet_checker.web.app import app

    client = TestClient(app)
    response = client.post(
        "/api/upload", files={"file": ("p.md", PASS_TEXT.encode("utf-8"))}
    )
    assert response.status_code == 200, response.text[:200]
    assert response.json()["verdict"] == "PASS"


# --- F3: one shared verdict across web, CLI and both engines ---------------


def test_shared_verdict_gibberish_needs_review_and_engines_agree():
    from crochet_checker.verification.verdict import shared_verdict

    shared = shared_verdict(GIBBERISH)
    assert shared["verdict"] == "NEEDS_REVIEW"
    assert shared["engines_agree"] is True
    assert shared["engines"]["legacy"] == "NEEDS_REVIEW"
    assert shared["engines"]["canonical"] == "NEEDS_REVIEW"


def test_shared_verdict_huge_repeat_needs_review_without_raising():
    from crochet_checker.verification.verdict import shared_verdict

    shared = shared_verdict("Round 1: (sc) x 999999999 (6)\n")
    assert shared["verdict"] == "NEEDS_REVIEW"
    assert shared["engines"]["canonical"] == "EXECUTION_ERROR"
    assert shared["engines"]["legacy"] == "EXECUTION_ERROR"
    assert "exceeds maximum" in shared["legacy_error"]


def test_shared_verdict_pass_case():
    from crochet_checker.verification.verdict import shared_verdict

    shared = shared_verdict(PASS_TEXT)
    assert shared["verdict"] == "PASS"
    assert shared["engines_agree"] is True


def test_web_cli_and_shared_verdict_agree(tmp_path):
    from fastapi.testclient import TestClient

    from crochet_checker.verification.verdict import shared_verdict
    from crochet_checker.web.app import app

    client = TestClient(app)
    foundation36 = (
        "Round 1: ch 36, sc in each ch across (36)\n"
        "Round 2: [4 sc, invdec] x 6 (30)\n"
        "Round 3: [3 sc, invdec] x 6 (24)\n"
        "Round 4: [2 sc, invdec] x 6 (18)\n"
        "Round 5: [sc, invdec] x 6 (12)\n"
        "Round 6: dec x 6 (6)\n"
    )
    cases = {
        "pass": PASS_TEXT,
        "foundation36": foundation36,
        "wrong_count": "Round 1: 6 sc in MR (6)\nRound 2: inc in each st around (11)\n",
        "gibberish": GIBBERISH,
        "bullets": "• Round 1: 6 sc in MR (6)\n• Round 2: inc in each st around (12)\n",
    }
    for label, text in cases.items():
        expected = shared_verdict(text)["verdict"]
        web = client.post("/api/check", json={"pattern_text": text})
        assert web.status_code == 200, (label, web.text[:200])
        assert web.json()["verdict"] == expected, label
        assert web.json()["engines"]["canonical"], label
        _result, payload = _cli_check_json(tmp_path, text)
        assert payload["verdict"] == expected, label
        assert payload["engines"] == web.json()["engines"], label


# --- F5: CLI never shows a traceback for unreadable input ------------------


def test_cli_binary_file_is_one_line_error_not_traceback(tmp_path):
    import os
    import subprocess
    import sys

    src = pathlib.Path(__file__).resolve().parents[1] / "src"
    binary = tmp_path / "pattern.md"
    binary.write_bytes(b"\x89PNG\r\n\x1a\n\xff\xfe garbage \x00\x01")
    proc = subprocess.run(
        [sys.executable, "-m", "crochet_checker.cli", "check", str(binary)],
        capture_output=True,
        text=True,
        timeout=120,
        env={**os.environ, "PYTHONPATH": str(src)},
    )
    assert proc.returncode == 1
    assert "Traceback" not in proc.stderr
    assert "Error:" in proc.stderr
