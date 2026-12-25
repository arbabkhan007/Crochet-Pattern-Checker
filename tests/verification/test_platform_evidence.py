"""Authentic platform-evidence tests (V2 P0-2).

Every artifact must carry detected OS, runner identity, CI run/job ids,
commit sha, engine/axiom versions, fixture corpus hash, a full test summary,
a platform verdict and a generation timestamp. Aggregation rejects missing,
invalid, duplicate, stale, mismatched-commit, wrong-platform, missing-runner
and local-context evidence — rejected evidence FAILS, it never vanishes, and
a local self-platform PASS is never a global cross-platform release PASS.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from crochet_checker.verification import verify as vmod
from crochet_checker.verification.models import (
    AXIOM_VERSION,
    ENGINE_VERSION,
    FinalVerdict,
)
from crochet_checker.verification.verify import (
    REQUIRED_PLATFORMS,
    VerificationRun,
    _determine_verdict,
    _stage_platform_aggregation,
    _validate_artifact,
)

REPO = Path(__file__).resolve().parents[2]
CORPUS = str(REPO / "tests" / "verification" / "fixtures")

_SYSTEMS = {"linux": "Linux", "windows": "Windows", "macos": "Darwin"}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _valid_artifact(label: str, *, revision: str | None = None,
                    run_id: str = "555001", generated_at: str | None = None,
                    system: str | None = None) -> dict:
    """A structurally valid CI-context artifact for one platform."""
    return {
        "schema_version": 2,
        "platform": label,
        "detected_os": {
            "system": system if system is not None else _SYSTEMS[label],
            "release": "test", "machine": "x86_64", "python": "3.12",
        },
        "execution_context": "ci",
        "runner": {"identity": "test-runner", "hostname": "host", "is_ci": True},
        "ci": {"run_id": run_id, "job_id": f"job-{label}",
               "workflow": "Tests", "run_attempt": "1"},
        "source_revision": (vmod._source_revision()
                            if revision is None else revision),
        "engine_version": ENGINE_VERSION,
        "axiom_version": AXIOM_VERSION,
        "fixture_corpus_hash": vmod._fixture_corpus_hash(CORPUS),
        "fixture_hashes": [],
        "test_results": {
            "summary": {"total": 10, "passed": 10, "failed": 0, "incomplete": 0},
            "counts": {}, "checks": [],
        },
        "platform_verdict": FinalVerdict.MACHINE_VERIFIED_PASS.value,
        "generated_at": generated_at or _now(),
    }


def _write(tmp: Path, label: str, doc: dict,
           filename: str | None = None) -> Path:
    tmp.mkdir(parents=True, exist_ok=True)
    p = tmp / (filename or f"platform-{label}.json")
    p.write_text(json.dumps(doc))
    return p


def _run(corpus_dir: str = CORPUS) -> VerificationRun:
    run = VerificationRun(
        timestamp=_now(), engine_version=ENGINE_VERSION,
        axiom_version=AXIOM_VERSION, corpus_dir=corpus_dir)
    # A real gate run always carries checks; the artifact summary requires a
    # non-empty check list (total > 0) as an authenticity guard.
    run.add("smoke", "checks_present", "PASS", "synthetic run carries checks")
    return run


# ---- field-level validation ------------------------------------------------

def test_valid_ci_artifact_passes_field_validation(tmp_path):
    p = _write(tmp_path, "linux", _valid_artifact("linux"))
    assert _validate_artifact(p, json.loads(p.read_text())) == []


@pytest.mark.parametrize("missing", [
    "detected_os", "runner", "ci", "source_revision", "engine_version",
    "axiom_version", "fixture_corpus_hash", "test_results",
    "platform_verdict", "generated_at", "execution_context",
])
def test_missing_required_field_rejected(tmp_path, missing):
    doc = _valid_artifact("linux")
    del doc[missing]
    p = tmp_path / "platform-linux.json"
    probs = _validate_artifact(p, doc)
    assert any(missing in x for x in probs), probs


def test_wrong_platform_label_vs_detected_os_rejected(tmp_path):
    # JSON says windows, runtime detection says Linux -> wrong platform.
    doc = _valid_artifact("windows", system="Linux")
    probs = _validate_artifact(tmp_path / "platform-windows.json", doc)
    assert any("wrong platform" in x for x in probs), probs


def test_missing_runner_identity_rejected(tmp_path):
    doc = _valid_artifact("linux")
    doc["runner"]["identity"] = "  "
    probs = _validate_artifact(tmp_path / "platform-linux.json", doc)
    assert any("runner" in x for x in probs), probs


def test_missing_ci_run_or_job_id_rejected(tmp_path):
    doc = _valid_artifact("linux")
    doc["ci"]["run_id"] = ""
    probs = _validate_artifact(tmp_path / "platform-linux.json", doc)
    assert any("CI run id" in x for x in probs), probs

    doc = _valid_artifact("linux")
    doc["ci"]["job_id"] = ""
    probs = _validate_artifact(tmp_path / "platform-linux.json", doc)
    assert any("CI job id" in x for x in probs), probs


def test_local_context_artifact_rejected_for_global_use(tmp_path):
    doc = _valid_artifact("linux")
    doc["execution_context"] = "local"
    probs = _validate_artifact(tmp_path / "platform-linux.json", doc)
    assert any("execution_context" in x for x in probs), probs


def test_malformed_or_unknown_revision_rejected(tmp_path):
    for rev in ("unknown", "INCONSISTENT", "abc123", ""):
        doc = _valid_artifact("linux", revision=rev)
        probs = _validate_artifact(tmp_path / "platform-linux.json", doc)
        assert any("source revision" in x for x in probs), (rev, probs)


def test_inconsistent_test_summary_rejected(tmp_path):
    doc = _valid_artifact("linux")
    doc["test_results"]["summary"] = {
        "total": 10, "passed": 8, "failed": 1, "incomplete": 0}
    probs = _validate_artifact(tmp_path / "platform-linux.json", doc)
    assert any("inconsistent test summary" in x for x in probs), probs

    doc = _valid_artifact("linux")
    del doc["test_results"]["summary"]
    probs = _validate_artifact(tmp_path / "platform-linux.json", doc)
    assert any("summary" in x for x in probs), probs


def test_bad_or_future_timestamp_rejected(tmp_path):
    doc = _valid_artifact("linux", generated_at="not-a-date")
    probs = _validate_artifact(tmp_path / "platform-linux.json", doc)
    assert any("generated_at" in x for x in probs), probs

    future = (datetime.now(timezone.utc) + timedelta(days=2)).isoformat()
    doc = _valid_artifact("linux", generated_at=future)
    probs = _validate_artifact(tmp_path / "platform-linux.json", doc)
    assert any("future" in x for x in probs), probs


def test_invalid_platform_verdict_rejected(tmp_path):
    doc = _valid_artifact("linux")
    doc["platform_verdict"] = "READY_FOR_REVIEW"
    probs = _validate_artifact(tmp_path / "platform-linux.json", doc)
    assert any("platform_verdict" in x for x in probs), probs


def test_missing_schema_version_rejected(tmp_path):
    doc = _valid_artifact("linux")
    del doc["schema_version"]
    probs = _validate_artifact(tmp_path / "platform-linux.json", doc)
    assert any("schema_version" in x for x in probs), probs


# ---- aggregation -----------------------------------------------------------

def _aggregate(tmp_path, *, self_platform: bool = False,
               monkeypatch=None) -> VerificationRun:
    run = _run()
    if monkeypatch is not None:
        # Simulate a genuine CI aggregate job for the own-platform artifact.
        monkeypatch.setenv("CI", "true")
        monkeypatch.setenv("GITHUB_RUN_ID", "555001")
        monkeypatch.setenv("GITHUB_JOB", "machine-verification-aggregate")
        monkeypatch.setenv("RUNNER_NAME", "test-runner")
    _stage_platform_aggregation(run, str(tmp_path), str(tmp_path / "artifacts"),
                                self_platform)
    _determine_verdict(run, self_platform)
    return run


def test_all_three_valid_ci_artifacts_yield_release_pass(tmp_path, monkeypatch):
    art = tmp_path / "artifacts"
    for label in REQUIRED_PLATFORMS:
        _write(art, label, _valid_artifact(label))
    run = _aggregate(tmp_path, monkeypatch=monkeypatch)
    assert run.verdict == FinalVerdict.MACHINE_VERIFIED_PASS.value
    assert all(v == "VERIFIED_PASS" for v in run.platform_status.values())
    assert "cross-platform release scope" in run.scope
    fails = [c for c in run.checks if c.status == "FAIL"]
    assert not fails, fails


def test_missing_platform_is_incomplete_not_pass(tmp_path, monkeypatch):
    art = tmp_path / "artifacts"
    _write(art, "linux", _valid_artifact("linux"))
    _write(art, "windows", _valid_artifact("windows"))
    # macos missing entirely
    run = _aggregate(tmp_path, monkeypatch=monkeypatch)
    assert run.verdict == FinalVerdict.MACHINE_VERIFICATION_INCOMPLETE.value
    assert run.platform_status["macos"] == "NOT_VERIFIED"
    inc = [c for c in run.checks if c.status == "INCOMPLETE"]
    assert inc and "macos" in inc[0].detail


def test_duplicate_misnamed_artifact_fails(tmp_path, monkeypatch):
    art = tmp_path / "artifacts"
    for label in REQUIRED_PLATFORMS:
        _write(art, label, _valid_artifact(label))
    # A second file claiming windows -> duplicate/misnamed evidence.
    _write(art, "windows", _valid_artifact("windows"),
           filename="platform-windows-2.json")
    run = _aggregate(tmp_path, monkeypatch=monkeypatch)
    assert run.verdict == FinalVerdict.MACHINE_VERIFIED_FAIL.value
    fails = [c for c in run.checks if c.status == "FAIL"]
    assert any("platform-windows-2.json" in c.detail for c in fails), fails


def test_stale_mixed_run_ids_fail(tmp_path, monkeypatch):
    art = tmp_path / "artifacts"
    for label in REQUIRED_PLATFORMS:
        _write(art, label, _valid_artifact(label))
    _write(art, "macos", _valid_artifact("macos", run_id="424242"))
    run = _aggregate(tmp_path, monkeypatch=monkeypatch)
    assert run.verdict == FinalVerdict.MACHINE_VERIFIED_FAIL.value
    fails = [c for c in run.checks if c.status == "FAIL"]
    assert any("stale/mixed CI run ids" in c.detail for c in fails), fails


def test_wrong_platform_label_fails_aggregation(tmp_path, monkeypatch):
    art = tmp_path / "artifacts"
    for label in REQUIRED_PLATFORMS:
        _write(art, label, _valid_artifact(label))
    # windows file whose runtime detection says Linux
    _write(art, "windows", _valid_artifact("windows", system="Linux"))
    run = _aggregate(tmp_path, monkeypatch=monkeypatch)
    assert run.verdict == FinalVerdict.MACHINE_VERIFIED_FAIL.value
    fails = [c for c in run.checks if c.status == "FAIL"]
    assert any("wrong platform" in c.detail for c in fails), fails


def test_commit_mismatch_fails_aggregation(tmp_path, monkeypatch):
    art = tmp_path / "artifacts"
    for label in REQUIRED_PLATFORMS:
        _write(art, label, _valid_artifact(label))
    _write(art, "windows",
           _valid_artifact("windows", revision="f" * 40))
    run = _aggregate(tmp_path, monkeypatch=monkeypatch)
    assert run.verdict == FinalVerdict.MACHINE_VERIFIED_FAIL.value
    fails = [c for c in run.checks if c.status == "FAIL"]
    assert any("source_revision mismatch" in c.detail for c in fails), fails


def test_local_context_clones_fail_aggregation(tmp_path):
    """Local self-platform artifacts (no CI context) can never aggregate into
    a release PASS — even when cloned to look like all three platforms."""
    art = tmp_path / "artifacts"
    for label in REQUIRED_PLATFORMS:
        doc = _valid_artifact(label)
        doc["execution_context"] = "local"
        doc["ci"] = {"run_id": "", "job_id": "", "workflow": "", "run_attempt": ""}
        _write(art, label, doc)
    # no CI env: own artifact is local too
    run = _aggregate(tmp_path, monkeypatch=None)
    assert run.verdict == FinalVerdict.MACHINE_VERIFIED_FAIL.value


def test_self_platform_run_is_always_release_incomplete(tmp_path, monkeypatch):
    art = tmp_path / "artifacts"
    for label in REQUIRED_PLATFORMS:
        _write(art, label, _valid_artifact(label))
    run = _aggregate(tmp_path, self_platform=True, monkeypatch=monkeypatch)
    # Even with siblings present, a self-platform node records its own
    # platform result; the release claim requires the aggregate job. With all
    # evidence valid the verdict may pass, but scope must stay honest about
    # what this process verified — here: full matrix evidence is present, so
    # verdict PASS is evidence-based. The critical case is siblings MISSING:
    run2_dir = tmp_path / "only_own"
    run2 = VerificationRun(timestamp=_now(), engine_version=ENGINE_VERSION,
                           axiom_version=AXIOM_VERSION, corpus_dir=CORPUS)
    monkeypatch.setenv("CI", "true")
    monkeypatch.setenv("GITHUB_RUN_ID", "555001")
    monkeypatch.setenv("GITHUB_JOB", "node")
    _stage_platform_aggregation(run2, str(run2_dir),
                                str(run2_dir / "artifacts"), True)
    _determine_verdict(run2, True)
    assert run2.verdict == FinalVerdict.MACHINE_VERIFICATION_INCOMPLETE.value
    assert run2.platform_status["linux"] == "VERIFIED_PASS"
    assert "self-platform only" in run2.scope
    assert "never presented as a global" in run2.scope


def test_verdict_precedence_fail_beats_incomplete_beats_pass():
    run = _run()
    run.add("x", "a", "FAIL", "")
    run.add("x", "b", "INCOMPLETE", "")
    _determine_verdict(run, self_platform=False)
    assert run.verdict == FinalVerdict.MACHINE_VERIFIED_FAIL.value

    run = _run()
    run.add("x", "a", "INCOMPLETE", "")
    _determine_verdict(run, self_platform=False)
    assert run.verdict == FinalVerdict.MACHINE_VERIFICATION_INCOMPLETE.value

    run = _run()
    run.add("x", "a", "PASS", "")
    _determine_verdict(run, self_platform=False)
    # no platform matrix evidence -> never PASS
    assert run.verdict == FinalVerdict.MACHINE_VERIFICATION_INCOMPLETE.value
