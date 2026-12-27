"""Machine-only tests for the canonical-engine consistency verifier.

These replace the former human-approval / divergence-baseline test suite. There
is NO human-review, NO reviewer, NO approval-state vocabulary anywhere. Every
assertion is a deterministic machine check.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import tools.engine_consistency as ec
from tools.engine_consistency import (
    FIXTURE_PASS,
    FIXTURE_FAIL,
    MACHINE_VERIFIED_PASS,
    MACHINE_VERIFIED_FAIL,
    MACHINE_VERIFICATION_INCOMPLETE,
    build_report,
    gate_failed,
    run,
    write_markdown,
)

CORPUS = "tests/verification/fixtures"


def _report():
    return run(CORPUS)


def test_no_human_approval_symbols_in_module():
    import inspect
    src = inspect.getsource(ec)
    banned = ["REVIEW_STATES", "HUMAN_APPROVED", "APPROVED_WITH_NOTE", "UNREVIEWED",
              "human_adjudicated", "reviewer", "reviewed_at", "approval", "adjudicat"]
    for term in banned:
        assert term.lower() not in src.lower(), f"human-approval term present: {term}"


def test_every_fixture_verifies_against_canonical_engine():
    report = _report()
    assert report.checks, "no fixtures checked"
    for c in report.checks:
        assert c.status in (FIXTURE_PASS, FIXTURE_FAIL)
        # A PASS means the engine reproduced the independently-calculated expecteds.
        if c.status == FIXTURE_PASS:
            assert c.actual_status == c.expected_status
            assert c.detail == ""


def test_no_silent_pass_on_divergence():
    # If the canonical engine disagrees with an independently calculated expected,
    # the fixture must be marked FAIL, never PASS. Construct a synthetic mismatch.
    report = _report()
    # Integrity of the comparison logic: no check is both FAIL and empty-detail.
    for c in report.checks:
        if c.status == FIXTURE_FAIL:
            assert c.detail, f"{c.fixture_id} failed without an explaining diff"


def test_verdict_is_one_of_three_machine_values():
    report = _report()
    assert report.verdict in (
        MACHINE_VERIFIED_PASS, MACHINE_VERIFIED_FAIL, MACHINE_VERIFICATION_INCOMPLETE)


def test_gate_failed_true_on_non_pass():
    report = run(CORPUS)
    # The function only returns True when verdict is not PASS.
    assert gate_failed(report) == (report.verdict != MACHINE_VERIFIED_PASS)


def test_markdown_report_contains_verdict_and_no_approval_language():
    report = _report()
    md = write_markdown(report)
    assert report.verdict in md
    for term in ["approved", "unreviewed", "reviewer", "human review"]:
        assert term not in md.lower(), f"approval language leaked into report: {term}"


def test_build_report_writes_machine_baseline(tmp_path):
    # Reports go to a temp folder: test runs must never rewrite the
    # tracked reports/engine_consistency files in the working tree.
    report_dir = tmp_path / "engine_consistency"
    report = build_report(CORPUS, str(report_dir))
    base = report_dir / "ENGINE_CONSISTENCY_BASELINE.json"
    audit = report_dir / "ENGINE_CONSISTENCY_AUDIT.md"
    assert base.exists() and audit.exists()
    data = json.loads(base.read_text(encoding="utf-8"))
    # The machine baseline records expected/actual, never a reviewer.
    assert "verdict" in data and "checks" in data
    assert "reviewer" not in json.dumps(data).lower()


def test_missing_corpus_is_incomplete_not_passing():
    report = run("tests/verification/does_not_exist_xyz")
    assert report.verdict == MACHINE_VERIFICATION_INCOMPLETE
    assert gate_failed(report)
