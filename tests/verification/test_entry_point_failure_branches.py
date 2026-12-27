"""Round-10 entry-point failure-branch tests (entry_points.py).

Real entry points (CLI subprocess, PDF round-trip, web batch) are exercised
by the existing entry-point tests; this file pins the failure branches that
only fire when a collaborator misbehaves. Subprocess / worker / PDF-builder /
web-client fakes are used ONLY where the real collaborator cannot be made to
fail on demand in a unit test (a healthy CLI does not emit garbage, a healthy
TestClient does not 500). Each fake asserts the exact ``EntryCheck`` the
production code builds from that failure.
"""

from __future__ import annotations

import subprocess
import sys
from types import SimpleNamespace

import pytest

from crochet_checker.verification import entry_points
from crochet_checker.verification.entry_points import (
    EntryCheck,
    check_cli,
    check_entry_points,
    check_pdf_extraction,
    check_process_isolated,
    check_web_batch,
)

SAMPLE = "R1: mr 6\nR2: sc *6\n"


def _completed(stdout="", stderr="", returncode=0):
    return subprocess.CompletedProcess(
        args=["fake"], returncode=returncode, stdout=stdout, stderr=stderr
    )


# ---------------------------------------------------------------------------
# EntryCheck.to_dict (line 52)
# ---------------------------------------------------------------------------

def test_entry_check_to_dict():
    check = EntryCheck(
        name="cli", executed=True, parity=False, detail="drift",
        engine_status="VERIFIED_PASS", output={"status": "VERIFIED_PASS"},
    )
    assert check.to_dict() == {
        "entry_point": "cli",
        "executed": True,
        "parity": False,
        "detail": "drift",
        "engine_status": "VERIFIED_PASS",
    }


# ---------------------------------------------------------------------------
# check_process_isolated: non-SUCCESS worker status (line 92)
# ---------------------------------------------------------------------------

def test_process_isolated_timeout_not_executed(monkeypatch):
    import crochet_checker.verification.timeout as timeout_module

    monkeypatch.setattr(
        timeout_module, "run_isolated_engine",
        lambda text, **kw: SimpleNamespace(status="TIMEOUT"),
    )
    result = check_process_isolated(SAMPLE)
    assert result.name == "process_isolated"
    assert result.executed is False
    assert result.parity is False
    assert "status=TIMEOUT" in result.detail


# ---------------------------------------------------------------------------
# check_cli failure branches (lines 141, 148-149, 155)
# ---------------------------------------------------------------------------

def test_cli_empty_stdout_not_executed(monkeypatch):
    monkeypatch.setattr(
        subprocess, "run",
        lambda *a, **kw: _completed(stdout="", stderr="usage error", returncode=2),
    )
    result = check_cli(SAMPLE)
    assert result.name == "cli"
    assert result.executed is False
    assert result.parity is False
    assert "CLI produced no JSON (rc=2)" in result.detail
    assert "usage error" in result.detail


def test_cli_unparseable_json_not_executed(monkeypatch):
    monkeypatch.setattr(
        subprocess, "run",
        lambda *a, **kw: _completed(stdout="not json at all"),
    )
    result = check_cli(SAMPLE)
    assert result.executed is False
    assert result.detail.startswith("CLI JSON unparseable:"), result.detail


def test_cli_missing_canonical_engine_block(monkeypatch):
    monkeypatch.setattr(
        subprocess, "run",
        lambda *a, **kw: _completed(stdout='{"something_else": 1}'),
    )
    result = check_cli(SAMPLE)
    assert result.executed is False
    assert result.detail == "CLI JSON missing canonical_engine block"


# ---------------------------------------------------------------------------
# check_pdf_extraction failure branches (lines 178, 186) and the PDF
# builder's no-backend fallback (lines 226-227)
# ---------------------------------------------------------------------------

def test_pdf_builder_unavailable(monkeypatch):
    monkeypatch.setattr(entry_points, "_build_sample_pdf", lambda text: None)
    result = check_pdf_extraction(SAMPLE)
    assert result.name == "pdf_extraction"
    assert result.executed is False
    assert "PDF builder unavailable" in result.detail


def test_pdf_extraction_failure(monkeypatch):
    import crochet_checker.pdf.extraction as extraction_module

    monkeypatch.setattr(entry_points, "_build_sample_pdf", lambda text: b"%PDF-fake")
    fake_result = SimpleNamespace(
        extraction=SimpleNamespace(status="failed", error="no text layer", text=""),
        engine=None,
        engine_status="",
    )
    monkeypatch.setattr(extraction_module, "verify_pdf", lambda data, pid=None: fake_result)
    result = check_pdf_extraction(SAMPLE)
    assert result.executed is True
    assert result.parity is False
    assert result.detail == "extraction failed: no text layer"


def test_build_sample_pdf_no_backend_returns_none(monkeypatch):
    # Block reportlab so the builder's except-branch returns None honestly.
    monkeypatch.setitem(sys.modules, "reportlab", None)
    monkeypatch.setitem(sys.modules, "reportlab.lib.pagesizes", None)
    monkeypatch.setitem(sys.modules, "reportlab.pdfgen", None)
    assert entry_points._build_sample_pdf(SAMPLE) is None


# ---------------------------------------------------------------------------
# check_web_batch failure branches (lines 235-236, 247, 254, 272-273)
# ---------------------------------------------------------------------------

class _FakeResponse:
    def __init__(self, status_code=200, body=None, text=""):
        self.status_code = status_code
        self._body = body or {}
        self.text = text

    def json(self):
        return self._body


class _FakeClient:
    """Context-manager stand-in for fastapi's TestClient."""

    def __init__(self, app):
        self._app = app

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def post(self, path, json=None):
        behaviour = self._app.behaviour
        if isinstance(behaviour, BaseException):
            raise behaviour
        return behaviour


def _install_fake_web(monkeypatch, behaviour):
    testclient_module = SimpleNamespace(TestClient=_FakeClient)
    app_module = SimpleNamespace(app=SimpleNamespace(behaviour=behaviour))
    monkeypatch.setitem(sys.modules, "fastapi.testclient", testclient_module)
    monkeypatch.setitem(sys.modules, "crochet_checker.web.app", app_module)


def test_web_batch_import_failure(monkeypatch):
    monkeypatch.setitem(sys.modules, "fastapi.testclient", None)
    result = check_web_batch(SAMPLE)
    assert result.name == "web_batch"
    assert result.executed is False
    assert result.detail.startswith("web app unavailable:"), result.detail


def test_web_batch_http_error(monkeypatch):
    _install_fake_web(monkeypatch, _FakeResponse(status_code=500, text="server boom"))
    result = check_web_batch(SAMPLE)
    assert result.executed is False
    assert result.detail.startswith("HTTP 500:"), result.detail
    assert "server boom" in result.detail


def test_web_batch_no_results(monkeypatch):
    _install_fake_web(monkeypatch, _FakeResponse(status_code=200, body={"results": []}))
    result = check_web_batch(SAMPLE)
    assert result.executed is False
    assert result.detail == "batch returned no results"


def test_web_batch_execution_exception(monkeypatch):
    _install_fake_web(monkeypatch, RuntimeError("transport exploded"))
    result = check_web_batch(SAMPLE)
    assert result.executed is False
    assert result.detail.startswith("batch execution failed: RuntimeError:"), result.detail


# ---------------------------------------------------------------------------
# check_entry_points dispatch failures (lines 319/323, 326-327)
# ---------------------------------------------------------------------------

def test_check_entry_points_unknown_checker():
    results = check_entry_points(SAMPLE, only=["no_such_entry"])
    assert len(results) == 1
    result = results[0]
    assert result.name == "no_such_entry"
    assert result.executed is False
    assert result.parity is False
    assert result.detail == "no checker registered"


def test_check_entry_points_raising_checker_never_crashes_gate(monkeypatch):
    def raiser(text):
        raise ValueError("checker exploded")

    monkeypatch.setitem(entry_points._CHECKERS, "cli", raiser)
    results = check_entry_points(SAMPLE, only=["cli"])
    assert len(results) == 1
    result = results[0]
    assert result.name == "cli"
    assert result.executed is False
    assert result.detail == "checker raised ValueError: checker exploded"


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(pytest.main([__file__, "-q"]))
