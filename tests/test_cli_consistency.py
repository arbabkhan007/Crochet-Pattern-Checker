"""The CLI check must never show contradictory engine verdicts.

``check`` prints the canonical engine line (always kept visible) and the
legacy validation report. When the canonical engine does not pass a
pattern the legacy validator passed, the headline status is reconciled
to NEEDS_REVIEW (see ``cli._combined_status``) and the numeric score is
withheld, instead of showing PASS / 100 beside VERIFIED_FAIL.
"""

import json
from pathlib import Path

import pytest
from click.testing import CliRunner

from crochet_checker.cli import _combined_status, cli

REPO = Path(__file__).resolve().parents[1]
EXAMPLES = REPO / "examples"


@pytest.mark.parametrize(
    "legacy, canonical, combined",
    [
        ("PASS", "VERIFIED_PASS", "PASS"),
        ("PASS_WITH_WARNINGS", "VERIFIED_PASS", "PASS_WITH_WARNINGS"),
        ("NEEDS_REVIEW", "VERIFIED_PASS", "NEEDS_REVIEW"),
        ("PASS", "VERIFIED_FAIL", "NEEDS_REVIEW"),
        ("PASS_WITH_WARNINGS", "EXECUTION_ERROR", "NEEDS_REVIEW"),
        ("NEEDS_REVIEW", "VERIFIED_FAIL", "NEEDS_REVIEW"),
        ("ERROR", "VERIFIED_FAIL", "ERROR"),
        ("ERROR", "VERIFIED_PASS", "ERROR"),
    ],
)
def test_combined_status_truth_table(legacy, canonical, combined):
    assert _combined_status(legacy, canonical) == combined


def test_cli_check_agreeing_engines_show_pass():
    result = CliRunner().invoke(cli, ["check", str(EXAMPLES / "scarf.txt")])
    assert result.exit_code == 0, result.output
    assert "Canonical engine: VERIFIED_PASS" in result.output
    assert "Status: PASS" in result.output


def test_cli_check_ns16_shows_canonical_line_without_contradiction():
    # ns16 is NEEDS_REVIEW (legacy) / VERIFIED_FAIL (canonical): both
    # non-pass, and crucially no "PASS" headline or perfect score may be
    # shown beside the canonical verdict.
    result = CliRunner().invoke(cli, ["check", str(EXAMPLES / "ns16_mini_stocking.txt")])
    assert result.exit_code == 1, result.output
    assert "Canonical engine: VERIFIED_FAIL" in result.output
    assert "NEEDS_REVIEW" in result.output
    assert "Status: PASS" not in result.output
    assert "100/100" not in result.output


class _FakeCanonical:
    status = "VERIFIED_FAIL"
    ending_count = 0

    def to_dict(self):
        return {"status": self.status, "ending_count": self.ending_count}


def _disagreeing_scarf(monkeypatch, tmp_path):
    """A pattern the legacy validator passes but canonical fails."""
    monkeypatch.setattr(
        "crochet_checker.verification.engine.verify_text",
        lambda text, pid="pattern": _FakeCanonical(),
    )
    path = tmp_path / "scarf.txt"
    path.write_text((EXAMPLES / "scarf.txt").read_text())
    return str(path)


def test_cli_check_disagreement_reconciles_headline_status(monkeypatch, tmp_path):
    path = _disagreeing_scarf(monkeypatch, tmp_path)
    result = CliRunner().invoke(cli, ["check", path])
    # The canonical line is still shown (not hidden)...
    assert "Canonical engine: VERIFIED_FAIL" in result.output
    # ...but the headline no longer claims PASS beside it, and the
    # perfect score earned under the legacy pass is withheld.
    assert "Status: PASS" not in result.output
    assert "NEEDS_REVIEW" in result.output
    assert "100/100" not in result.output


def test_cli_check_json_reports_combined_and_legacy_status(monkeypatch, tmp_path):
    path = _disagreeing_scarf(monkeypatch, tmp_path)
    result = CliRunner().invoke(cli, ["check", path, "--json"])
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload["legacy_status"] == "PASS"
    assert payload["combined_status"] == "NEEDS_REVIEW"
    # The canonical block is preserved verbatim for parity consumers.
    assert payload["canonical_engine"]["status"] == "VERIFIED_FAIL"
