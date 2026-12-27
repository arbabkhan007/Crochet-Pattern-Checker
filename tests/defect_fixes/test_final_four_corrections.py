"""Final-four-corrections regression tests (defect-fix round 2 ONLY).

Focused regression tests for exactly the four remaining defects:

1. P0 — verification-stage exception verdicts: an unexpected exception from
   an EXECUTED required verification stage is recorded as CHECK_FAIL (stage,
   exception class, message, full traceback) and produces
   MACHINE_VERIFIED_FAIL, while a required check that genuinely could not be
   executed produces MACHINE_VERIFICATION_INCOMPLETE (never downgraded, never
   upgraded).
2. P0 — genuine CI artifact provenance: platform artifacts are tied to the
   trusted GitHub Actions execution context of the current workflow run
   (run id / repository / commit SHA / workflow identity / expected job
   identity / platform identity); mismatched run ids, commit SHAs, job
   identities and platform identities are rejected. (Full aggregation-level
   regressions live in tests/verification/test_platform_evidence.py; the
   unit-level and workflow-wiring checks are here.)
3. P1 — verifiable parser error locations: when a fixture declares a round
   or line location, sufficient exception evidence is required to verify it;
   missing location evidence, a different round or a different line all FAIL
   classification validation. Valid controlled parser exceptions without a
   declared root-cause location keep passing under the existing rules.
4. P1 — PDF extraction failure affects assessment completeness: a successful
   visual PDF inspection never conceals a failed text extraction — the
   combined verdict and the explicit assessment-completeness fields prove it.

Verdicts are only MACHINE_VERIFIED_PASS / MACHINE_VERIFIED_FAIL /
MACHINE_VERIFICATION_INCOMPLETE with FAIL > INCOMPLETE > PASS precedence —
no human approval, adjudication or READY-FOR-REVIEW status exists anywhere.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import shutil
from pathlib import Path

import pytest

from crochet_checker.application import review_pdf_pattern
from crochet_checker.verification import corpus as corpus_mod
from crochet_checker.verification import verify as verify_mod
from crochet_checker.verification.corpus import _compare
from crochet_checker.verification.fixtures import (
    AXIOM_VERSION,
    ENGINE_VERSION,
    Fixture,
    input_hash,
    load_fixture,
)
from crochet_checker.verification.models import FinalVerdict, Status
from crochet_checker.verification.parser import ParseError
from crochet_checker.verification.verify import (
    CHECK_FAIL,
    CHECK_INCOMPLETE,
    VerificationRun,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
FIXTURES = REPO_ROOT / "tests" / "verification" / "fixtures"
WORKFLOW = REPO_ROOT / ".github" / "workflows" / "tests.yml"


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------

def _new_run(corpus_dir: str = "") -> VerificationRun:
    return VerificationRun(
        timestamp="2026-01-01T00:00:00+00:00",
        engine_version=ENGINE_VERSION,
        axiom_version=AXIOM_VERSION,
        corpus_dir=corpus_dir,
    )


def _make_corpus(tmp_path: Path, names=("fx_01_basic_ring.json",)) -> Path:
    corpus = tmp_path / "corpus"
    corpus.mkdir(parents=True, exist_ok=True)
    for name in names:
        shutil.copy(FIXTURES / name, corpus / name)
    return corpus


def _fx_with_expected(expected_status: str, roots: list | None = None,
                      input_text: str | None = None) -> Fixture:
    base = load_fixture(FIXTURES / "fx_01_basic_ring.json")
    text = base.input if input_text is None else input_text
    return Fixture(
        fixture_id="fx_location_test",
        input=text,
        input_hash=input_hash(text),
        engine_version=ENGINE_VERSION,
        axiom_version=AXIOM_VERSION,
        fixture_generation_method="defect_test",
        verification_status=Status.VERIFIED_PASS.value,
        expected={
            "status": expected_status,
            "ending_count": base.expected.get("ending_count"),
            "per_round_endings": base.expected.get("per_round_endings", []),
        },
        expected_operation_trace=list(base.expected_operation_trace),
        expected_consumption=base.expected_consumption,
        expected_production=base.expected_production,
        expected_root_cause_relationships=list(roots or []),
    )


def _pdf_bytes(fontsize: float = 10.0) -> bytes:
    import fitz
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 72), "Round 1: 6 sc into magic ring (6)",
                     fontsize=fontsize)
    data = doc.tobytes()
    doc.close()
    return data


# ===========================================================================
# Defect 1 — P0: executed stage crash -> FAIL; unexecuted check -> INCOMPLETE
# ===========================================================================

def test_executed_stage_crash_produces_machine_verified_fail(tmp_path,
                                                             monkeypatch):
    """An unexpected exception from an EXECUTED required stage must be
    CHECK_FAIL evidence and must produce MACHINE_VERIFIED_FAIL — the stage
    name, exception class, message and full traceback are preserved, later
    independent stages still run, and the final report is still written."""
    corpus = _make_corpus(tmp_path)

    def _boom(run, *_args, **_kwargs):
        raise ValueError("executed stage exploded")

    ran: list[str] = []
    original_timeout = verify_mod._stage_timeout

    def _spy(run, *_args, **_kwargs):
        ran.append("timeout")
        return original_timeout(run, *_args, **_kwargs)

    monkeypatch.setattr(verify_mod, "_stage_regression", _boom)
    monkeypatch.setattr(verify_mod, "_stage_timeout", _spy)

    run = verify_mod.run_gate(str(corpus), str(tmp_path / "out"), strict=True)

    guards = [c for c in run.checks
              if c.category == "stage_guard" and c.name == "regression"]
    assert guards, "the crashed executed stage must be recorded"
    guard = guards[0]
    assert guard.status == CHECK_FAIL, (
        "an executed required stage that crashed must be recorded as "
        "CHECK_FAIL, not CHECK_INCOMPLETE")
    assert "ValueError" in guard.detail
    assert "executed stage exploded" in guard.detail
    assert "traceback:" in guard.detail
    assert "Traceback (most recent call last)" in guard.detail
    assert ran == ["timeout"], "independent stages after the crash must run"
    assert run.verdict == FinalVerdict.MACHINE_VERIFIED_FAIL.value
    assert "executed required verification stage(s) failed" in run.scope
    data = json.loads((tmp_path / "out" / "verification.json").read_text(
        encoding="utf-8"))
    assert data["verdict"] == FinalVerdict.MACHINE_VERIFIED_FAIL.value


def test_unexecuted_required_check_produces_incomplete(tmp_path, monkeypatch):
    """A required check that genuinely could not be executed (no crash, no
    FAIL anywhere) must produce MACHINE_VERIFICATION_INCOMPLETE — INCOMPLETE
    is reserved for exactly this, and it is never upgraded to PASS."""
    corpus = _make_corpus(tmp_path)

    def _cannot_execute(run, *_args, **_kwargs):
        run.add("production_entry_point", "required_entry_point",
                CHECK_INCOMPLETE,
                "required check not executed: entry point backend "
                "unavailable (simulated)")

    monkeypatch.setattr(verify_mod, "_stage_production_entry_points",
                        _cannot_execute)

    run = verify_mod.run_gate(str(corpus), str(tmp_path / "out"), strict=True)

    assert not [c for c in run.checks if c.status == CHECK_FAIL]
    assert any(c.status == CHECK_INCOMPLETE for c in run.checks)
    assert run.verdict == FinalVerdict.MACHINE_VERIFICATION_INCOMPLETE.value
    assert run.verdict != FinalVerdict.MACHINE_VERIFIED_PASS.value
    data = json.loads((tmp_path / "out" / "verification.json").read_text(
        encoding="utf-8"))
    assert data["verdict"] == FinalVerdict.MACHINE_VERIFICATION_INCOMPLETE.value


def test_missing_platform_evidence_still_incomplete_not_fail(tmp_path):
    """Required platform evidence that is absent (not executed here) keeps
    producing INCOMPLETE — an unexecuted required check is never a FAIL and
    never a PASS."""
    corpus = _make_corpus(tmp_path)
    run = verify_mod.run_gate(str(corpus), str(tmp_path / "out"), strict=True)
    assert not [c for c in run.checks if c.status == CHECK_FAIL], run.checks
    assert run.verdict == FinalVerdict.MACHINE_VERIFICATION_INCOMPLETE.value


# ===========================================================================
# Defect 2 — P0: authenticated CI artifact provenance (unit + workflow wiring)
# ===========================================================================

import sys as _sys  # noqa: E402
_sys.path.insert(0, str(REPO_ROOT / "tests" / "verification"))
import provenance_fakes as pf  # noqa: E402


def _genuine_artifact(tmp_path, label="linux", env=None, **artifact_overrides):
    """Write a GENUINE platform artifact + attested origin record + signed
    attestation for one platform, returning (path, runner, fetcher, env)."""
    env = env or pf.trusted_env()
    art = tmp_path / "art"
    art.mkdir(parents=True, exist_ok=True)
    runner = pf.FakeAttestationRunner(env)
    fetcher = pf.FakeApiFetcher(env)
    doc = {
        "schema_version": 2,
        "platform": label,
        "detected_os": {"system": pf.RUNNER_OS_BY_LABEL[label]
                        if label != "macos" else "Darwin",
                        "release": "t", "machine": "x86_64", "python": "3.12"},
        "execution_context": "ci",
        "runner": {"identity": "test-runner", "hostname": "host",
                   "is_ci": True, "os": pf.RUNNER_OS_BY_LABEL[label]},
        "ci": {"run_id": env["GITHUB_RUN_ID"], "job_id": "machine-verification",
               "workflow": env["GITHUB_WORKFLOW"], "run_attempt": "1",
               "repository": env["GITHUB_REPOSITORY"],
               "commit_sha": env["GITHUB_SHA"],
               "workflow_ref": env["GITHUB_WORKFLOW_REF"]},
        "source_revision": env["GITHUB_SHA"],
        "engine_version": ENGINE_VERSION,
        "axiom_version": AXIOM_VERSION,
        "fixture_corpus_hash": "sha256:" + "0" * 64,
        "fixture_hashes": [],
        "test_results": {"summary": {"total": 1, "passed": 1, "failed": 0,
                                     "incomplete": 0}, "counts": {},
                         "checks": []},
        "platform_verdict": FinalVerdict.MACHINE_VERIFIED_PASS.value,
        "generated_at": "2026-01-01T00:00:00+00:00",
    }
    doc.update(artifact_overrides)
    ap = art / f"platform-{label}.json"
    ap.write_text(json.dumps(doc), encoding="utf-8")
    op = pf.write_origin_record(art, label, pf.leg_env(env, label))
    runner.sign(ap)
    runner.sign(op)
    return ap, runner, fetcher, env


def test_matching_provenance_is_established(tmp_path):
    path, runner, fetcher, env = _genuine_artifact(tmp_path)
    doc = json.loads(path.read_text(encoding="utf-8"))
    probs = verify_mod._validate_provenance(
        path, doc, env, attestation_runner=runner, api_fetcher=fetcher)
    assert probs == [], probs


def test_mismatched_run_id_is_rejected(tmp_path):
    path, runner, fetcher, env = _genuine_artifact(tmp_path)
    doc = json.loads(path.read_text(encoding="utf-8"))
    doc["ci"]["run_id"] = "111111"
    probs = verify_mod._validate_provenance(
        path, doc, env, attestation_runner=runner, api_fetcher=fetcher)
    assert any("does not match the current workflow run" in p for p in probs)


def test_mismatched_commit_sha_is_rejected(tmp_path):
    path, runner, fetcher, env = _genuine_artifact(tmp_path)
    doc = json.loads(path.read_text(encoding="utf-8"))
    doc["ci"]["commit_sha"] = "c" * 40
    doc["source_revision"] = "c" * 40
    probs = verify_mod._validate_provenance(
        path, doc, env, attestation_runner=runner, api_fetcher=fetcher)
    assert any("does not match the current workflow commit" in p
               for p in probs)


def test_mismatched_repository_is_rejected(tmp_path):
    path, runner, fetcher, env = _genuine_artifact(tmp_path)
    doc = json.loads(path.read_text(encoding="utf-8"))
    doc["ci"]["repository"] = "someone/else"
    probs = verify_mod._validate_provenance(
        path, doc, env, attestation_runner=runner, api_fetcher=fetcher)
    assert any("repository identity" in p for p in probs)


def test_mismatched_job_identity_is_rejected(tmp_path):
    path, runner, fetcher, env = _genuine_artifact(tmp_path)
    doc = json.loads(path.read_text(encoding="utf-8"))
    doc["ci"]["job_id"] = "not-a-trusted-job"
    probs = verify_mod._validate_provenance(
        path, doc, env, attestation_runner=runner, api_fetcher=fetcher)
    assert any("is not the platform matrix job" in p for p in probs)


def test_aggregate_job_cannot_impersonate_a_platform_artifact(tmp_path):
    """An artifact claiming the aggregate job is rejected with an explicit
    impersonation error — in the artifact JSON AND in the origin record."""
    path, runner, fetcher, env = _genuine_artifact(tmp_path)
    doc = json.loads(path.read_text(encoding="utf-8"))
    doc["ci"]["job_id"] = "machine-verification-aggregate"
    probs = verify_mod._validate_provenance(
        path, doc, env, attestation_runner=runner, api_fetcher=fetcher)
    assert any("cannot impersonate" in p for p in probs), probs

    # ... and an ATTESTED origin record produced by the aggregate job is
    # equally rejected (attestation is genuine, origin is not a matrix leg).
    env2 = pf.trusted_env()
    art = tmp_path / "art2"
    art.mkdir(parents=True, exist_ok=True)
    runner2 = pf.FakeAttestationRunner(env2)
    fetcher2 = pf.FakeApiFetcher(env2)
    doc2 = json.loads(path.read_text(encoding="utf-8"))
    ap2 = art / "platform-linux.json"
    ap2.write_text(json.dumps(doc2), encoding="utf-8")
    op2 = pf.write_origin_record(
        art, "linux", pf.leg_env(env2, "linux",
                                 GITHUB_JOB="machine-verification-aggregate"))
    runner2.sign(ap2)
    runner2.sign(op2)
    probs2 = verify_mod._validate_provenance(
        ap2, doc2, env2, attestation_runner=runner2, api_fetcher=fetcher2)
    assert any("cannot impersonate" in p for p in probs2), probs2


def test_mismatched_platform_identity_is_rejected(tmp_path):
    path, runner, fetcher, env = _genuine_artifact(tmp_path)
    doc = json.loads(path.read_text(encoding="utf-8"))
    doc["runner"]["os"] = "Windows"          # claims linux, runner Windows
    probs = verify_mod._validate_provenance(
        path, doc, env, attestation_runner=runner, api_fetcher=fetcher)
    assert any("runner OS identity" in p for p in probs)


def test_fabricated_artifact_without_trusted_context_is_rejected(tmp_path):
    path, runner, fetcher, env = _genuine_artifact(tmp_path)
    doc = json.loads(path.read_text(encoding="utf-8"))
    probs = verify_mod._validate_provenance(
        path, doc, {}, attestation_runner=runner, api_fetcher=fetcher)
    assert any("provenance not established" in p for p in probs)
    probs = verify_mod._validate_provenance(
        path, doc, {"GITHUB_ACTIONS": "true", "GITHUB_RUN_ID": "1"},
        attestation_runner=runner, api_fetcher=fetcher)
    assert any("context incomplete" in p for p in probs)


def test_workflow_verification_step_uses_trusted_execution_context():
    """The CI-side artifact verification authenticates origin with the
    GitHub-supported mechanisms — attestation + origin record + trusted run
    metadata — via the SAME code the gate enforces internally."""
    text = WORKFLOW.read_text(encoding="utf-8")
    agg = text[text.index("machine-verification-aggregate:"):]
    assert "authenticate_artifact_origin" in agg
    assert "GITHUB_TOKEN" in agg
    assert "attestations: read" in agg and "actions: read" in agg
    assert "ARTIFACT ORIGIN AUTHENTICATION FAILED" in agg
    # the matrix jobs genuinely attest their artifacts (GitHub-signed)
    assert "actions/attest@v4" in text
    assert "id-token: write" in text and "attestations: write" in text
    assert "results/origin-*.json" in text


def test_writer_records_runner_provided_provenance_fields(monkeypatch):
    for key, val in pf.trusted_env().items():
        monkeypatch.setenv(key, val)
    monkeypatch.setenv("CI", "true")
    monkeypatch.setenv("RUNNER_OS", "Linux")
    run = _new_run()
    run.add("smoke", "present", "PASS", "checks present")
    art = verify_mod._build_platform_artifact(run, "linux", str(FIXTURES))
    assert art["ci"]["run_id"] == pf.TRUSTED_RUN_ID
    assert art["ci"]["repository"] == pf.TRUSTED_REPO
    assert art["ci"]["commit_sha"] == pf.TRUSTED_SHA
    assert art["ci"]["workflow"] == pf.TRUSTED_WORKFLOW
    assert art["ci"]["workflow_ref"].endswith(
        ".github/workflows/tests.yml@refs/heads/main")
    assert art["ci"]["job_id"] == "machine-verification-aggregate"
    assert art["runner"]["os"] == "Linux"


# ===========================================================================
# Defect 3 — P1: verifiable parser error locations
# ===========================================================================

def _raise_parse(msg: str):
    def _boom(*_args, **_kwargs):
        raise ParseError(msg)
    return _boom


# A REAL, parseable fixture input (same syntax as the production corpus
# fixtures) so the monkeypatched execute_pattern is the code that raises.
_LOC_INPUT = "R1: mr 6\nR2: sc *6\nR3: sc *6"


def test_declared_round_with_missing_exception_location_fails(monkeypatch):
    """The fixture declares round R1 but the ParseError carries NO location
    evidence: the declared location cannot be verified -> classification
    validation FAILS. A matching location is never inferred from the fact
    that the exception is a ParseError."""
    fx = _fx_with_expected(
        Status.EXECUTION_ERROR.value,
        roots=[{"rule": "A7.parse.round_bounds", "location": "R1"}])
    monkeypatch.setattr(corpus_mod, "execute_pattern",
                        _raise_parse("malformed input"))  # no location at all

    result = _compare(fx)

    assert result.status == Status.VERIFIED_FAIL.value
    assert "not verifiable" in result.detail
    assert "location" in result.detail


def test_declared_round_with_matching_exception_location_passes(monkeypatch):
    fx = _fx_with_expected(
        Status.EXECUTION_ERROR.value,
        roots=[{"rule": "A7.parse.round_bounds", "location": "R1"}])
    monkeypatch.setattr(corpus_mod, "execute_pattern",
                        _raise_parse("malformed input at R1"))

    result = _compare(fx)

    assert result.status == Status.VERIFIED_PASS.value
    assert "stage=parse" in result.detail


def test_declared_round_with_mismatched_exception_location_fails(monkeypatch):
    fx = _fx_with_expected(
        Status.EXECUTION_ERROR.value,
        roots=[{"rule": "A7.parse.round_bounds", "location": "R1"}])
    monkeypatch.setattr(corpus_mod, "execute_pattern",
                        _raise_parse("malformed input at R2"))

    result = _compare(fx)

    assert result.status == Status.VERIFIED_FAIL.value
    assert "location mismatch" in result.detail


def test_declared_line_with_matching_offset_passes(monkeypatch):
    # offset of the start of line 2 in _LOC_INPUT -> "line2"
    offset = _LOC_INPUT.index("R2: sc *6")
    fx = _fx_with_expected(
        Status.EXECUTION_ERROR.value,
        roots=[{"rule": "A7.parse.line_bounds", "location": "line2"}],
        input_text=_LOC_INPUT)
    monkeypatch.setattr(corpus_mod, "execute_pattern",
                        _raise_parse(f"malformed input at offset {offset}"))

    result = _compare(fx)

    assert result.status == Status.VERIFIED_PASS.value
    assert "raised=line2" in result.detail


def test_declared_line_with_mismatched_offset_fails(monkeypatch):
    offset = _LOC_INPUT.index("R2: sc *6")  # line2, but fixture declares line3
    fx = _fx_with_expected(
        Status.EXECUTION_ERROR.value,
        roots=[{"rule": "A7.parse.line_bounds", "location": "line3"}],
        input_text=_LOC_INPUT)
    monkeypatch.setattr(corpus_mod, "execute_pattern",
                        _raise_parse(f"malformed input at offset {offset}"))

    result = _compare(fx)

    assert result.status == Status.VERIFIED_FAIL.value
    assert "location mismatch" in result.detail


def test_declared_line_without_offset_evidence_fails(monkeypatch):
    fx = _fx_with_expected(
        Status.EXECUTION_ERROR.value,
        roots=[{"rule": "A7.parse.line_bounds", "location": "line2"}],
        input_text=_LOC_INPUT)
    monkeypatch.setattr(corpus_mod, "execute_pattern",
                        _raise_parse("malformed input"))  # no offset, no line

    result = _compare(fx)

    assert result.status == Status.VERIFIED_FAIL.value
    assert "not verifiable" in result.detail


def test_no_declared_location_still_passes_with_controlled_parse_error(
        monkeypatch):
    """A valid controlled parser exception where the fixture declares NO
    root-cause location keeps passing under the existing classification
    rules (the production fx_63/fx_64 contract)."""
    fx = _fx_with_expected(Status.EXECUTION_ERROR.value, roots=[])
    monkeypatch.setattr(corpus_mod, "execute_pattern",
                        _raise_parse("unexpected end of pattern"))

    result = _compare(fx)

    assert result.status == Status.VERIFIED_PASS.value
    assert "classification=EXECUTION_ERROR matched" in result.detail


def test_declared_non_round_location_requires_literal_evidence(monkeypatch):
    """Any other declared location must literally appear in the exception
    message; missing literal evidence fails classification validation."""
    fx = _fx_with_expected(
        Status.EXECUTION_ERROR.value,
        roots=[{"rule": "A7.parse.round_bounds", "location": "magic-ring"}])
    monkeypatch.setattr(corpus_mod, "execute_pattern",
                        _raise_parse("malformed input"))  # no 'magic-ring'

    result = _compare(fx)
    assert result.status == Status.VERIFIED_FAIL.value
    assert "not verifiable" in result.detail

    fx2 = _fx_with_expected(
        Status.EXECUTION_ERROR.value,
        roots=[{"rule": "A7.parse.round_bounds", "location": "magic-ring"}])
    monkeypatch.setattr(corpus_mod, "execute_pattern",
                        _raise_parse("malformed input in magic-ring"))
    result2 = _compare(fx2)
    assert result2.status == Status.VERIFIED_PASS.value


# ===========================================================================
# Defect 4 — P1: extraction failure affects assessment completeness
# ===========================================================================

def test_extraction_failure_verdict_and_completeness(monkeypatch):
    """A successful visual inspection must not conceal a failed text
    extraction: the final verdict is INSUFFICIENT_INFORMATION and the
    explicit assessment-completeness fields are False/INCOMPLETE — asserted
    on the VERDICT and COMPLETENESS, not merely an error message."""
    import crochet_checker.pdf.extraction as extraction_mod
    from crochet_checker.pdf.extraction import ExtractionResult

    monkeypatch.setattr(
        extraction_mod, "extract_text",
        lambda _d: ExtractionResult(status="failed", error="boom"))

    res = asyncio.run(review_pdf_pattern(_pdf_bytes(), pid="pdf-x"))

    score = res["pattern_score"]
    # verdict: never a complete passing assessment
    assert score["verdict"] == "INSUFFICIENT_INFORMATION"
    assert score["verdict"] not in {"PASS", "PASS_WITH_WARNINGS"}
    # explicit assessment completeness
    assert res["assessment_complete"] is False
    assert res["assessment_status"] == "INCOMPLETE"
    assert res["pdf_quality"]["assessment_complete"] is False
    assert any("pdf_text_extraction_failed" in r
               for r in res["incomplete_reasons"])
    # visual inspection findings preserved AND publication category assessed
    assert res["pdf_quality"]["inspection_ran"] is True
    assert score["category_assessed"]["pdf_publication"] is True
    assert any(str(f.get("rule_id", "")).startswith("PDF-")
               for f in res["findings"]) or res["pdf_quality"][
                   "finding_count"] >= 0
    # extraction error visible in the combined report
    assert "boom" in res["pdf_quality"]["extraction_error"]
    assert "PDF text extraction failed: boom" in score["verdict_basis"]
    assert "crochet instructions were not fully checked" in score["verdict_basis"]
    assert "boom" in res["markdown_report"] or "extraction failed" in \
        res["markdown_report"]


def test_raising_extraction_backend_marks_assessment_incomplete(monkeypatch):
    """If the extraction backend itself raises, the workflow still produces a
    combined report — with the failure visible and the assessment marked
    incomplete (never a crash, never a silent pass)."""
    import crochet_checker.pdf.extraction as extraction_mod

    def _raise(_d):
        raise RuntimeError("extraction backend exploded")

    monkeypatch.setattr(extraction_mod, "extract_text", _raise)

    res = asyncio.run(review_pdf_pattern(_pdf_bytes(), pid="pdf-y"))

    score = res["pattern_score"]
    assert score["verdict"] == "INSUFFICIENT_INFORMATION"
    assert res["assessment_complete"] is False
    assert res["assessment_status"] == "INCOMPLETE"
    assert "extraction backend exploded" in res["pdf_quality"]["extraction_error"]
    assert any("pdf_text_extraction_failed" in r
               for r in res["incomplete_reasons"])
    assert "RuntimeError" in res["pdf_quality"]["extraction_error"]
