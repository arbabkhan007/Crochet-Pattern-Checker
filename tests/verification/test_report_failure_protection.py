"""Report-generation failure protection tests (V2 P1).

Report-generation and report-consistency exceptions must be captured as
machine evidence and produce a valid machine verdict (one of the three) —
the gate never crashes, never hides a broken report behind a PASS, and the
final JSON/Markdown always carry the SAME final verdict.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import crochet_checker.verification.verify as vmod
from crochet_checker.verification.models import FinalVerdict

REPO = Path(__file__).resolve().parents[2]
CORPUS = str(REPO / "tests" / "verification" / "fixtures")


def test_report_renderer_crash_yields_machine_fail_not_crash(
        tmp_path, monkeypatch):
    """A renderer that raises is captured: verdict becomes
    MACHINE_VERIFIED_FAIL with a reporting check, JSON still written, and the
    re-read JSON verdict equals the final run verdict."""
    def boom(run):
        raise RuntimeError("simulated renderer crash")

    monkeypatch.setattr(vmod, "_render_regression", boom)
    run = vmod.run_gate(CORPUS, str(tmp_path), self_platform=True)

    # A valid machine verdict — exactly one of the three.
    assert run.verdict == FinalVerdict.MACHINE_VERIFIED_FAIL.value
    reporting = [c for c in run.checks if c.category == "reporting"]
    assert reporting, "reporting failure must be recorded as a check"
    assert any(c.name == "report_generation" for c in reporting)
    assert any("simulated renderer crash" in c.detail for c in reporting)

    # JSON was still written and re-read consistent with the final verdict.
    data = json.loads((tmp_path / "verification.json").read_text())
    assert data["verdict"] == run.verdict
    assert data["scope"] == run.scope


def test_consistency_failure_recorded_and_verdict_still_valid(
        tmp_path, monkeypatch):
    """A verdict-consistency assertion failure is captured as evidence and
    the loop rewrites reports so JSON/MD converge on one final verdict."""
    real_verify = vmod._verify_report_consistency
    calls = {"n": 0}

    def flaky(run, out_dir):
        calls["n"] += 1
        if calls["n"] == 1:
            raise AssertionError("simulated stale verdict in JSON")
        return real_verify(run, out_dir)

    monkeypatch.setattr(vmod, "_verify_report_consistency", flaky)
    run = vmod.run_gate(CORPUS, str(tmp_path), self_platform=True)

    reporting = [c for c in run.checks if c.category == "reporting"]
    assert any(c.name == "report_consistency"
               and "simulated stale verdict" in c.detail
               for c in reporting)
    # convergence: final JSON matches final verdict
    data = json.loads((tmp_path / "verification.json").read_text())
    assert data["verdict"] == run.verdict
    assert run.verdict in (FinalVerdict.MACHINE_VERIFIED_PASS.value,
                           FinalVerdict.MACHINE_VERIFIED_FAIL.value,
                           FinalVerdict.MACHINE_VERIFICATION_INCOMPLETE.value)


def test_healthy_run_has_no_reporting_failures(tmp_path):
    run = vmod.run_gate(CORPUS, str(tmp_path), self_platform=True)
    reporting = [c for c in run.checks if c.category == "reporting"]
    assert not reporting, reporting
    data = json.loads((tmp_path / "verification.json").read_text())
    assert data["verdict"] == run.verdict
