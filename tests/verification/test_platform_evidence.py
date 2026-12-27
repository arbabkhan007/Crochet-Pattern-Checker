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
import os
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

import provenance_fakes as pf  # noqa: E402  (same test directory)

REPO = Path(__file__).resolve().parents[2]
CORPUS = str(REPO / "tests" / "verification" / "fixtures")

_SYSTEMS = {"linux": "Linux", "windows": "Windows", "macos": "Darwin"}

# Trusted GitHub Actions execution context shared by the simulated aggregate
# job and the artifacts it validates (same run/repository/commit/workflow —
# exactly what a genuine same-run aggregate sees from the runner env).
_REPO_SLUG = "arbabkhan007/Crochet-Pattern-Checker"
_WF_NAME = "Tests"
_WF_REF = f"{_REPO_SLUG}/.github/workflows/tests.yml@refs/heads/main"
_SHA = vmod._source_revision()  # real git HEAD of this checkout


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _valid_artifact(label: str, *, revision: str | None = None,
                    run_id: str = "555001", generated_at: str | None = None,
                    system: str | None = None, commit_sha: str | None = None,
                    job_id: str = "machine-verification",
                    repository: str = _REPO_SLUG,
                    workflow: str = _WF_NAME,
                    runner_os: str | None = None) -> dict:
    """A structurally valid CI-context artifact for one platform whose
    provenance fields match the trusted simulated workflow run."""
    doc = {
        "schema_version": 2,
        "platform": label,
        "detected_os": {
            "system": system if system is not None else _SYSTEMS[label],
            "release": "test", "machine": "x86_64", "python": "3.12",
        },
        "execution_context": "ci",
        "runner": {"identity": "test-runner", "hostname": "host",
                   "is_ci": True, "os": runner_os or ""},
        "ci": {"run_id": run_id, "job_id": job_id,
               "workflow": workflow, "run_attempt": "1",
               "repository": repository,
               "commit_sha": _SHA if commit_sha is None else commit_sha,
               "workflow_ref": _WF_REF},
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
    return doc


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


def test_fixture_corpus_hash_line_ending_invariant(tmp_path):
    """Identical JSON corpus bytes differing only by LF vs CRLF checkout line
    endings must hash identically — otherwise genuine same-commit artifacts
    from Windows (CRLF checkout) and Linux/macOS (LF) falsely fail
    cross-platform consistency on fixture_corpus_hash."""
    lf_dir = tmp_path / "lf"
    crlf_dir = tmp_path / "crlf"
    lf_dir.mkdir()
    crlf_dir.mkdir()
    body = b'{"id": "fx", "steps": []}\n'
    (lf_dir / "fx_01.json").write_bytes(body)
    (crlf_dir / "fx_01.json").write_bytes(body.replace(b"\n", b"\r\n"))
    assert vmod._fixture_corpus_hash(str(lf_dir)) == \
        vmod._fixture_corpus_hash(str(crlf_dir))
    # Content changes still change the hash (normalization is not a blank pass).
    (crlf_dir / "fx_01.json").write_bytes(b'{"id": "other", "steps": []}\r\n')
    assert vmod._fixture_corpus_hash(str(lf_dir)) != \
        vmod._fixture_corpus_hash(str(crlf_dir))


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
    runner = fetcher = None
    if monkeypatch is not None:
        # Simulate a genuine GitHub Actions aggregate job: the runner-provided
        # trusted execution context of the SAME workflow run that produced
        # the artifacts (run id + attempt / repository / commit / workflow).
        monkeypatch.setenv("CI", "true")
        monkeypatch.setenv("GITHUB_ACTIONS", "true")
        monkeypatch.setenv("GITHUB_RUN_ID", "555001")
        monkeypatch.setenv("GITHUB_RUN_ATTEMPT", "1")
        monkeypatch.setenv("GITHUB_JOB", "machine-verification-aggregate")
        monkeypatch.setenv("GITHUB_WORKFLOW", _WF_NAME)
        monkeypatch.setenv("GITHUB_WORKFLOW_REF", _WF_REF)
        monkeypatch.setenv("GITHUB_REPOSITORY", _REPO_SLUG)
        monkeypatch.setenv("GITHUB_SHA", _SHA)
        monkeypatch.setenv("GITHUB_REF", "refs/heads/main")
        monkeypatch.setenv("GITHUB_SERVER_URL", "https://github.com")
        monkeypatch.setenv("GITHUB_API_URL", "https://api.github.com")
        monkeypatch.setenv("GITHUB_TOKEN", "test-token")
        monkeypatch.setenv("RUNNER_NAME", "test-runner")
        # The real aggregate job runs on a Linux runner — mirror that
        # explicitly so the test behaves identically on any host.
        monkeypatch.setenv("RUNNER_OS", "Linux")
        env = dict(os.environ)
        # Genuine harness: schema-accurate attestation + run-metadata fakes.
        runner = pf.FakeAttestationRunner(env)
        fetcher = pf.FakeApiFetcher(env)
        art = tmp_path / "artifacts"
        art.mkdir(parents=True, exist_ok=True)
        for label in REQUIRED_PLATFORMS:
            ap = art / f"platform-{label}.json"
            op = pf.write_origin_record(art, label, pf.leg_env(env, label))
            if ap.is_file():
                runner.sign(ap)
            runner.sign(op)
    _stage_platform_aggregation(
        run, str(tmp_path), str(tmp_path / "artifacts"), self_platform,
        own_artifact_dir=str(tmp_path / "own-out"),
        attestation_runner=runner, api_fetcher=fetcher)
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
    # The stale run id is rejected by provenance (mismatch against the
    # trusted current run) — and would also trip cross-artifact mixing.
    assert any(("does not match the current workflow run" in c.detail
                or "stale/mixed CI run ids" in c.detail) for c in fails), fails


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
    # The tampered revision is rejected by provenance (it disagrees with the
    # runner-reported commit sha) — and would also trip the cross-artifact
    # source_revision mismatch check.
    assert any("source_revision" in c.detail for c in fails), fails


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


# ---- trusted CI provenance (defect fix) ------------------------------------

def _fails(run) -> list:
    return [c for c in run.checks if c.status == "FAIL"]


def test_mismatched_run_id_rejected_by_provenance(tmp_path, monkeypatch):
    """An artifact whose run id is not the current trusted workflow run is
    stale/copied evidence -> rejected -> FAIL (no PASS possible)."""
    art = tmp_path / "artifacts"
    for label in REQUIRED_PLATFORMS:
        doc = _valid_artifact(label, run_id=("999999" if label == "macos"
                                            else "555001"))
        _write(art, label, doc)
    run = _aggregate(tmp_path, monkeypatch=monkeypatch)
    assert run.verdict == FinalVerdict.MACHINE_VERIFIED_FAIL.value
    assert run.platform_status["macos"] == "REJECTED_INVALID"
    assert any("does not match the current workflow run" in c.detail
               for c in _fails(run)), _fails(run)


def test_mismatched_commit_sha_rejected_by_provenance(tmp_path, monkeypatch):
    """An artifact whose recorded CI commit sha is not the current workflow
    commit is stale/copied/fabricated -> rejected -> FAIL."""
    art = tmp_path / "artifacts"
    for label in REQUIRED_PLATFORMS:
        doc = _valid_artifact(label, commit_sha=("a" * 40 if label == "windows"
                                                 else _SHA))
        _write(art, label, doc)
    run = _aggregate(tmp_path, monkeypatch=monkeypatch)
    assert run.verdict == FinalVerdict.MACHINE_VERIFIED_FAIL.value
    assert run.platform_status["windows"] == "REJECTED_INVALID"
    assert any("does not match the current workflow commit" in c.detail
               for c in _fails(run)), _fails(run)


def test_mismatched_job_identity_rejected_by_provenance(tmp_path, monkeypatch):
    """An artifact produced by a job that is not an expected job of this
    workflow (here: an unknown job id) is rejected -> FAIL."""
    art = tmp_path / "artifacts"
    for label in REQUIRED_PLATFORMS:
        doc = _valid_artifact(label, job_id=("some-random-job"
                                            if label == "windows"
                                            else "machine-verification"))
        _write(art, label, doc)
    run = _aggregate(tmp_path, monkeypatch=monkeypatch)
    assert run.verdict == FinalVerdict.MACHINE_VERIFIED_FAIL.value
    assert run.platform_status["windows"] == "REJECTED_INVALID"
    assert any("is not the platform matrix job" in c.detail
               for c in _fails(run)), _fails(run)


def test_mismatched_platform_identity_rejected_by_provenance(tmp_path,
                                                            monkeypatch):
    """An artifact whose runner OS identity contradicts its claimed platform
    label is rejected -> FAIL (JSON label alone is never trusted)."""
    art = tmp_path / "artifacts"
    for label in REQUIRED_PLATFORMS:
        ros = {"linux": "Linux", "windows": "Windows", "macos": "macOS"}[label]
        if label == "windows":
            ros = "Linux"            # claims windows, runner says Linux
        _write(art, label, _valid_artifact(label, runner_os=ros))
    run = _aggregate(tmp_path, monkeypatch=monkeypatch)
    assert run.verdict == FinalVerdict.MACHINE_VERIFIED_FAIL.value
    assert run.platform_status["windows"] == "REJECTED_INVALID"
    assert any("runner OS identity" in c.detail for c in _fails(run)), \
        _fails(run)


def test_fabricated_ci_artifacts_rejected_outside_trusted_context(
        tmp_path, monkeypatch):
    """Manually fabricated CI-context artifacts validated OUTSIDE the trusted
    GitHub Actions run (no GITHUB_* context in this process) can never be
    accepted as genuine cross-platform evidence -> rejected -> FAIL.

    The trusted context is actively REMOVED from the environment so the test
    is deterministic even when the test process itself runs inside a real
    GitHub Actions job (whose runner provides a full GITHUB_* context)."""
    for var in ("CI", "GITHUB_ACTIONS", "GITHUB_RUN_ID", "GITHUB_RUN_ATTEMPT",
                "GITHUB_JOB", "GITHUB_WORKFLOW", "GITHUB_WORKFLOW_REF",
                "GITHUB_REPOSITORY", "GITHUB_SHA", "GITHUB_REF",
                "GITHUB_SERVER_URL", "GITHUB_API_URL", "GITHUB_TOKEN",
                "GH_TOKEN", "RUNNER_OS", "RUNNER_NAME"):
        monkeypatch.delenv(var, raising=False)
    art = tmp_path / "artifacts"
    for label in REQUIRED_PLATFORMS:
        _write(art, label, _valid_artifact(label))
    run = _aggregate(tmp_path, monkeypatch=None)   # no trusted CI env here
    assert run.verdict == FinalVerdict.MACHINE_VERIFIED_FAIL.value
    for label in REQUIRED_PLATFORMS:
        assert run.platform_status[label] == "REJECTED_INVALID"
    assert any("provenance not established" in c.detail for c in _fails(run)), \
        _fails(run)


# ---- targeted validation branches (round 10) ---------------------------------


def test_validate_rejects_non_object_artifact(tmp_path):
    probs = _validate_artifact(tmp_path / "platform-linux.json", [1, 2])
    assert probs == ["platform-linux.json: artifact is not a JSON object"]


def test_validate_rejects_bad_platform_label_early(tmp_path):
    doc = _valid_artifact("linux")
    doc["platform"] = "plan9"
    probs = _validate_artifact(tmp_path / "platform-plan9.json", doc)
    assert probs == ["platform-plan9.json: invalid platform label 'plan9'"]


def test_validate_filename_must_match_label(tmp_path):
    doc = _valid_artifact("linux")
    probs = _validate_artifact(tmp_path / "platform-windows.json", doc)
    assert any("file name does not match platform label 'linux'" in p for p in probs)


def test_validate_zero_total_summary_rejected(tmp_path):
    doc = _valid_artifact("linux")
    doc["test_results"]["summary"] = {
        "total": 0, "passed": 0, "failed": 0, "incomplete": 0}
    probs = _validate_artifact(tmp_path / "platform-linux.json", doc)
    assert any("test summary total must be > 0" in p for p in probs)


def test_validate_malformed_summary_rejected(tmp_path):
    doc = _valid_artifact("linux")
    doc["test_results"]["summary"] = {
        "total": "abc", "passed": 1, "failed": 0, "incomplete": 0}
    probs = _validate_artifact(tmp_path / "platform-linux.json", doc)
    assert any("malformed test summary" in p for p in probs)


def test_validate_naive_timestamp_rejected(tmp_path):
    doc = _valid_artifact("linux", generated_at="2026-01-01T00:00:00")
    probs = _validate_artifact(tmp_path / "platform-linux.json", doc)
    assert any("lacks timezone info" in p for p in probs)


def test_read_artifact_unparseable_and_missing_return_none(tmp_path):
    bad = tmp_path / "platform-linux.json"
    bad.write_text("{not json", encoding="utf-8")
    assert vmod._read_artifact(bad) is None
    assert vmod._read_artifact(tmp_path / "missing.json") is None
    good = _write(tmp_path, "linux", _valid_artifact("linux"))
    assert vmod._read_artifact(good)["platform"] == "linux"


# ---- trusted CI context + provenance consistency (round 10) ------------------

_SHA40 = "a" * 40


def _ci_env(**overrides):
    env = {
        "GITHUB_ACTIONS": "true",
        "GITHUB_RUN_ID": "555001",
        "GITHUB_RUN_ATTEMPT": "1",
        "GITHUB_REPOSITORY": _REPO_SLUG,
        "GITHUB_SHA": _SHA40,
        "GITHUB_WORKFLOW": _WF_NAME,
        "GITHUB_WORKFLOW_REF": _WF_REF,
        "GITHUB_JOB": "machine-verification-aggregate",
    }
    env.update(overrides)
    return env


def test_trusted_context_rejects_non_actions_env():
    ctx, reason = vmod._trusted_ci_context({})
    assert ctx is None and "not running inside GitHub Actions" in reason


def test_trusted_context_missing_fields_named():
    ctx, reason = vmod._trusted_ci_context({"GITHUB_ACTIONS": "true"})
    assert ctx is None and "GITHUB_SHA" in reason and "incomplete" in reason


def test_trusted_context_bad_sha_rejected():
    ctx, reason = vmod._trusted_ci_context(_ci_env(GITHUB_SHA="xyz"))
    assert ctx is None and "is not a 40-char commit sha" in reason


def test_trusted_context_valid_env():
    ctx, reason = vmod._trusted_ci_context(_ci_env())
    assert reason == ""
    assert ctx["run_id"] == "555001" and ctx["sha"] == _SHA40


def _provenance_doc(**ci_overrides):
    doc = _valid_artifact("linux", revision=_SHA40, commit_sha=_SHA40,
                          run_id="555001")
    doc["ci"].update(ci_overrides)
    return doc


def _provenance_probs(tmp_path, doc, env, monkeypatch):
    # Origin authentication itself is covered by the provenance fakes above;
    # stub it out to isolate the env-consistency checks.
    monkeypatch.setattr(
        "crochet_checker.verification.provenance.authenticate_artifact_origin",
        lambda *args, **kwargs: [])
    return vmod._validate_provenance(tmp_path / "platform-linux.json", doc, env)


def test_provenance_consistent_artifact_passes(tmp_path, monkeypatch):
    probs = _provenance_probs(tmp_path, _provenance_doc(), _ci_env(), monkeypatch)
    assert probs == []


def test_provenance_workflow_mismatch_rejected(tmp_path, monkeypatch):
    doc = _provenance_doc(workflow="Other Workflow")
    probs = _provenance_probs(tmp_path, doc, _ci_env(), monkeypatch)
    assert any("workflow identity" in p for p in probs)


def test_provenance_workflow_ref_mismatch_rejected(tmp_path, monkeypatch):
    env = _ci_env(
        GITHUB_WORKFLOW_REF=f"{_REPO_SLUG}/.github/workflows/tests.yml@refs/heads/dev")
    probs = _provenance_probs(tmp_path, _provenance_doc(), env, monkeypatch)
    assert any("workflow_ref" in p and "does not match" in p for p in probs)


def test_provenance_workflow_ref_wrong_file_rejected(tmp_path, monkeypatch):
    wrong = f"{_REPO_SLUG}/.github/workflows/other.yml@refs/heads/main"
    doc = _provenance_doc(workflow_ref=wrong)
    probs = _provenance_probs(
        tmp_path, doc, _ci_env(GITHUB_WORKFLOW_REF=wrong), monkeypatch)
    assert any("does not reference the expected workflow file" in p for p in probs)


def test_provenance_unknown_platform_label_rejected(tmp_path, monkeypatch):
    doc = _provenance_doc()
    doc["platform"] = "plan9"
    probs = _provenance_probs(tmp_path, doc, _ci_env(), monkeypatch)
    assert any("unknown platform label" in p for p in probs)


# ---- aggregation rejection + consistency branches (round 10) -----------------


def _direct_aggregate(tmp_path, monkeypatch, *, modify=None, raw_files=None):
    """Aggregate pre-written artifacts with provenance stubbed out.

    Field validation still runs for real; only GitHub-origin authentication
    is stubbed (covered separately above), which is what makes the
    cross-artifact consistency checks reachable.
    """
    art = tmp_path / "artifacts"
    for label in REQUIRED_PLATFORMS:
        doc = _valid_artifact(label)
        if modify is not None:
            modify(label, doc)
        _write(art, label, doc)
    for name, text in (raw_files or {}).items():
        (art / name).write_text(text, encoding="utf-8")
    monkeypatch.setattr(vmod, "_validate_provenance", lambda *a, **k: [])
    run = _run()
    _stage_platform_aggregation(
        run, str(tmp_path), str(art), False,
        own_artifact_dir=str(tmp_path / "own"))
    return run


def _platform_checks(run, name):
    return [c for c in run.checks if c.category == "platform" and c.name == name]


def _consistency_details(run):
    return [c.detail for c in _platform_checks(run, "cross_platform_consistency")]


def test_aggregation_source_revision_mismatch_fails(tmp_path, monkeypatch):
    def modify(label, doc):
        if label == "windows":
            doc["source_revision"] = "b" * 40
            doc["ci"]["commit_sha"] = "b" * 40

    run = _direct_aggregate(tmp_path, monkeypatch, modify=modify)
    assert any("source_revision mismatch" in d for d in _consistency_details(run))


def test_aggregation_engine_version_mismatch_fails(tmp_path, monkeypatch):
    def modify(label, doc):
        if label == "macos":
            doc["engine_version"] = "0.0.0-test"

    run = _direct_aggregate(tmp_path, monkeypatch, modify=modify)
    assert any("engine_version mismatch" in d for d in _consistency_details(run))


def test_aggregation_axiom_version_mismatch_fails(tmp_path, monkeypatch):
    def modify(label, doc):
        if label == "macos":
            doc["axiom_version"] = "0-test"

    run = _direct_aggregate(tmp_path, monkeypatch, modify=modify)
    assert any("axiom_version mismatch" in d for d in _consistency_details(run))


def test_aggregation_corpus_hash_mismatch_fails(tmp_path, monkeypatch):
    def modify(label, doc):
        if label == "windows":
            doc["fixture_corpus_hash"] = "sha256:" + "c" * 64

    run = _direct_aggregate(tmp_path, monkeypatch, modify=modify)
    assert any("fixture_corpus mismatch" in d for d in _consistency_details(run))


def test_aggregation_mixed_run_ids_fail(tmp_path, monkeypatch):
    def modify(label, doc):
        if label == "windows":
            doc["ci"]["run_id"] = "999"

    run = _direct_aggregate(tmp_path, monkeypatch, modify=modify)
    assert any("stale/mixed CI run ids" in d for d in _consistency_details(run))


def test_aggregation_stale_timestamps_fail(tmp_path, monkeypatch):
    now = datetime.now(timezone.utc)

    def modify(label, doc):
        if label == "linux":
            doc["generated_at"] = (now - timedelta(days=3)).isoformat()
        elif label == "windows":
            doc["generated_at"] = (now - timedelta(days=2)).isoformat()

    run = _direct_aggregate(tmp_path, monkeypatch, modify=modify)
    assert any("stale artifact timestamps span" in d
               for d in _consistency_details(run))


def test_aggregation_failing_platform_verdict_fails(tmp_path, monkeypatch):
    def modify(label, doc):
        if label == "windows":
            doc["platform_verdict"] = FinalVerdict.MACHINE_VERIFIED_FAIL.value

    run = _direct_aggregate(tmp_path, monkeypatch, modify=modify)
    assert run.platform_status["windows"] == "VERIFIED_FAIL"
    found = _platform_checks(run, "all_platforms_pass")
    assert found and found[0].status == "FAIL"
    assert "failing platforms: ['windows']" in found[0].detail


def test_aggregation_incomplete_platform_verdict_status(tmp_path, monkeypatch):
    def modify(label, doc):
        if label == "windows":
            doc["platform_verdict"] = \
                FinalVerdict.MACHINE_VERIFICATION_INCOMPLETE.value

    run = _direct_aggregate(tmp_path, monkeypatch, modify=modify)
    assert run.platform_status["windows"] == "VERIFIED_INCOMPLETE"
    found = _platform_checks(run, "all_platforms_pass")
    assert found and found[0].status == "FAIL"


def test_aggregation_unparseable_named_artifact_rejected(tmp_path, monkeypatch):
    run = _direct_aggregate(
        tmp_path, monkeypatch, raw_files={"platform-linux.json": "{broken"})
    assert run.platform_status["linux"] == "REJECTED_INVALID"
    assert any("unparseable artifact JSON" in c.detail for c in run.checks)


def test_aggregation_unparseable_unknown_platform_file_rejected(tmp_path, monkeypatch):
    run = _direct_aggregate(
        tmp_path, monkeypatch, raw_files={"platform-plan9.json": "{broken"})
    assert any("platform-plan9.json: unparseable artifact JSON" in c.detail
               for c in run.checks)
    assert run.platform_status["linux"] == "VERIFIED_PASS"


def test_aggregation_non_object_artifact_rejected(tmp_path, monkeypatch):
    run = _direct_aggregate(
        tmp_path, monkeypatch, raw_files={"platform-windows.json": "[1, 2]"})
    assert run.platform_status["windows"] == "REJECTED_INVALID"
    assert any("artifact is not a JSON object" in c.detail for c in run.checks)


def test_aggregation_unknown_label_artifact_rejected(tmp_path, monkeypatch):
    def modify(label, doc):
        if label == "macos":
            doc["platform"] = "plan9"

    run = _direct_aggregate(tmp_path, monkeypatch, modify=modify)
    assert run.platform_status["macos"] == "REJECTED_INVALID"
    assert any("unknown/missing platform label" in c.detail for c in run.checks)
