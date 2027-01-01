"""Adversarial regression tests — authenticated CI artifact origin (P0).

These tests prove that artifact ORIGIN is authenticated with GitHub-supported
mechanisms (GitHub-signed attestation via `gh attestation verify` + attested
origin record + trusted server-side run metadata) — they exercise the ACTUAL
validation logic and assert on the actual rejection reasons, not merely on
the presence of field names in JSON or YAML:

  * an artifact with a fabricated/copied job_id is rejected — even when the
    copied value looks exactly like the expected one;
  * an artifact with a fabricated/copied runner OS is rejected — even when
    the copied value looks exactly like the expected one;
  * an aggregate-job artifact cannot impersonate a linux, windows or macos
    matrix artifact (the impersonation is rejected, never accepted);
  * an artifact from another workflow run, commit or run attempt is rejected;
  * an artifact whose provenance or integrity cannot be verified can never
    contribute to a PASS verdict;
  * genuine artifacts from all three platform jobs pass verification.

The two external GitHub services (gh attestation verify output, REST run
metadata) are simulated by schema-accurate fakes (see
tests/verification/provenance_fakes.py); the certificate fields follow the
documented output of `gh attestation verify --format json` (GitHub CLI
manual). GitHub-side attestation signing/verification did not execute in this
sandbox — that is reported as NOT EXECUTED, never claimed as verified.
"""

from __future__ import annotations

import contextlib
import json
import os
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "src"))
sys.path.insert(0, str(REPO_ROOT / "tests" / "verification"))

import provenance_fakes as pf  # noqa: E402

from crochet_checker.verification import verify as verify_mod  # noqa: E402
from crochet_checker.verification.models import (  # noqa: E402
    AXIOM_VERSION,
    ENGINE_VERSION,
    FinalVerdict,
)
from crochet_checker.verification.verify import (  # noqa: E402
    REQUIRED_PLATFORMS,
    VerificationRun,
    _determine_verdict,
    _stage_platform_aggregation,
)
from crochet_checker.verification.provenance import (  # noqa: E402
    verify_trusted_run_metadata,
)


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------

def _artifact_doc(label, env, **overrides):
    doc = {
        "schema_version": 2,
        "platform": label,
        "detected_os": {"system": {"linux": "Linux", "windows": "Windows",
                                   "macos": "Darwin"}[label],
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
    doc.update(overrides)
    return doc


def _write_genuine(tmp_path, labels=REQUIRED_PLATFORMS, env=None):
    """Genuine harness: artifacts + attested origin records + signed
    attestations + genuine run metadata for the given platforms."""
    env = env or pf.trusted_env()
    art = tmp_path / "art"
    art.mkdir(parents=True, exist_ok=True)
    runner = pf.FakeAttestationRunner(env)
    fetcher = pf.FakeApiFetcher(env)
    paths = {}
    for label in labels:
        ap = art / f"platform-{label}.json"
        ap.write_text(json.dumps(_artifact_doc(label, env)), encoding="utf-8")
        op = pf.write_origin_record(art, label, pf.leg_env(env, label))
        runner.sign(ap)
        runner.sign(op)
        paths[label] = ap
    return env, art, runner, fetcher, paths


def _authenticate(path, env, runner, fetcher):
    label = json.loads(path.read_text(encoding="utf-8"))["platform"]
    doc = json.loads(path.read_text(encoding="utf-8"))
    return verify_mod._validate_provenance(
        path, doc, env, attestation_runner=runner, api_fetcher=fetcher)


@contextlib.contextmanager
def _process_env(env):
    """The production path reads the trusted GitHub Actions execution context
    from os.environ — install the simulated aggregate-job environment."""
    saved = dict(os.environ)
    os.environ.clear()
    os.environ.update(env)
    try:
        yield
    finally:
        os.environ.clear()
        os.environ.update(saved)


def _aggregate_verdict(tmp_path, art, runner, fetcher, env):
    run = VerificationRun(
        timestamp="2026-01-01T00:00:00+00:00", engine_version=ENGINE_VERSION,
        axiom_version=AXIOM_VERSION, corpus_dir="corpus")
    run.add("smoke", "checks_present", "PASS", "checks present")
    with _process_env(env):
        _stage_platform_aggregation(
            run, str(tmp_path / "out"), str(art), False,
            own_artifact_dir=str(tmp_path / "own-out"),
            attestation_runner=runner, api_fetcher=fetcher)
        _determine_verdict(run, False)
    return run


# ---------------------------------------------------------------------------
# 1. fabricated / copied job identity
# ---------------------------------------------------------------------------

def test_fabricated_job_id_value_is_rejected(tmp_path):
    """A fabricated (wrong) claimed job id is rejected outright."""
    env, art, runner, fetcher, paths = _write_genuine(tmp_path)
    doc = json.loads(paths["linux"].read_text(encoding="utf-8"))
    doc["ci"]["job_id"] = "some-random-job"
    paths["linux"].write_text(json.dumps(doc), encoding="utf-8")
    runner.sign(paths["linux"])          # even with a genuine attestation
    probs = _authenticate(paths["linux"], env, runner, fetcher)
    assert any("is not the platform matrix job" in p for p in probs), probs


def test_copied_expected_job_id_without_origin_proof_is_rejected(tmp_path):
    """An artifact that COPIES every expected self-reported value — including
    the exact expected job_id and runner OS — but has no attested origin
    record is rejected: the claimed values are never accepted as proof."""
    env = pf.trusted_env()
    art = tmp_path / "art"
    art.mkdir()
    runner = pf.FakeAttestationRunner(env)
    fetcher = pf.FakeApiFetcher(env)
    ap = art / "platform-linux.json"
    # every self-reported value is copied and looks exactly right ...
    ap.write_text(json.dumps(_artifact_doc("linux", env)), encoding="utf-8")
    runner.sign(ap)                     # ... even the attestation is genuine
    # ... but there is NO origin record and no proof of the originating job.
    probs = _authenticate(ap, env, runner, fetcher)
    assert any("origin record" in p and "missing" in p for p in probs), probs


def test_copied_job_id_is_rejected_by_trusted_run_metadata(tmp_path):
    """The artifact AND its (attested!) origin record both copy the expected
    job id 'machine-verification' — but the trusted server-side run metadata
    shows no such job ran in this run: rejected. Job identity is proven by
    GitHub's run metadata, never by copied claims."""
    env = pf.trusted_env()
    art = tmp_path / "art"
    art.mkdir()
    runner = pf.FakeAttestationRunner(env)
    # the linux matrix job did NOT run in this workflow run
    fetcher = pf.FakeApiFetcher(env, jobs=pf.genuine_jobs(env, drop=("linux",)))
    ap = art / "platform-linux.json"
    ap.write_text(json.dumps(_artifact_doc("linux", env)), encoding="utf-8")
    op = pf.write_origin_record(art, "linux", pf.leg_env(env, "linux"))
    runner.sign(ap)
    runner.sign(op)   # attestation genuine for BOTH files
    probs = _authenticate(ap, env, runner, fetcher)
    assert any("no job named 'Machine verification gate (ubuntu-latest)' "
               "exists in run" in p for p in probs), probs


# ---------------------------------------------------------------------------
# 2. fabricated / copied runner OS
# ---------------------------------------------------------------------------

def test_fabricated_runner_os_in_artifact_is_rejected(tmp_path):
    env, art, runner, fetcher, paths = _write_genuine(tmp_path)
    doc = json.loads(paths["linux"].read_text(encoding="utf-8"))
    doc["runner"]["os"] = "Windows"      # claims Linux, runner says Windows
    paths["linux"].write_text(json.dumps(doc), encoding="utf-8")
    runner.sign(paths["linux"])
    probs = _authenticate(paths["linux"], env, runner, fetcher)
    assert any("runner OS identity" in p for p in probs), probs


def test_copied_runner_os_is_rejected_by_trusted_run_metadata(tmp_path):
    """The origin record copies runner_os='Linux' (and is attested!) — but
    GitHub's server-side job metadata records that the job ran on a DIFFERENT
    runner label: rejected. The actual runner platform comes from GitHub's
    metadata, never from a copied claim."""
    env = pf.trusted_env()
    art = tmp_path / "art"
    art.mkdir()
    runner = pf.FakeAttestationRunner(env)
    # GitHub says the ubuntu-labelled job actually ran on windows-latest
    fetcher = pf.FakeApiFetcher(env, jobs=pf.genuine_jobs(
        env, labels_override={"linux": ["windows-latest"]}))
    ap = art / "platform-linux.json"
    ap.write_text(json.dumps(_artifact_doc("linux", env)), encoding="utf-8")
    op = pf.write_origin_record(art, "linux", pf.leg_env(env, "linux"))
    runner.sign(ap)
    runner.sign(op)
    probs = _authenticate(ap, env, runner, fetcher)
    assert any("does not record the 'ubuntu-latest' runner label" in p
               for p in probs), probs


def test_tampered_origin_record_runner_os_breaks_attestation(tmp_path):
    """The origin record claimed a different runner OS and was modified AFTER
    it was attested: the subject digest no longer matches the actual file
    bytes -> rejected (artifact integrity)."""
    env, art, runner, fetcher, paths = _write_genuine(tmp_path)
    op = art / "origin-linux.json"
    rec = json.loads(op.read_text(encoding="utf-8"))
    rec["runner_os"] = "Linux"           # content changed after signing
    rec["job_id"] = "machine-verification"
    op.write_text(json.dumps(rec), encoding="utf-8")
    probs = _authenticate(paths["linux"], env, runner, fetcher)
    assert any("substituted or modified" in p for p in probs), probs


# ---------------------------------------------------------------------------
# 3. aggregate-job impersonation (linux / windows / macos)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("label", REQUIRED_PLATFORMS)
def test_aggregate_job_artifact_cannot_impersonate_matrix_artifact(tmp_path,
                                                                 label):
    """An artifact + attested origin record produced by the AGGREGATE job
    cannot pass as the linux, windows or macos matrix artifact — the
    impersonation is explicitly rejected even when every other value (and
    the attestation itself) is genuine."""
    env = pf.trusted_env()
    art = tmp_path / "art"
    art.mkdir()
    runner = pf.FakeAttestationRunner(env)
    fetcher = pf.FakeApiFetcher(env)
    ap = art / f"platform-{label}.json"
    ap.write_text(json.dumps(_artifact_doc(label, env)), encoding="utf-8")
    # origin record genuinely produced by the aggregate job (attested too)
    op = pf.write_origin_record(
        art, label, pf.leg_env(env, label,
                               GITHUB_JOB="machine-verification-aggregate"))
    runner.sign(ap)
    runner.sign(op)
    probs = _authenticate(ap, env, runner, fetcher)
    assert any(f"cannot impersonate the {label} platform matrix job" in p
               for p in probs), probs
    # and the full aggregation verdict is FAIL, never PASS
    for other in REQUIRED_PLATFORMS:
        if other == label:
            continue
        ap2 = art / f"platform-{other}.json"
        ap2.write_text(json.dumps(_artifact_doc(other, env)), encoding="utf-8")
        op2 = pf.write_origin_record(art, other, pf.leg_env(env, other))
        runner.sign(ap2)
        runner.sign(op2)
    run = _aggregate_verdict(tmp_path, art, runner, fetcher, env)
    assert run.verdict == FinalVerdict.MACHINE_VERIFIED_FAIL.value


# ---------------------------------------------------------------------------
# 4. another workflow run / commit / run attempt
# ---------------------------------------------------------------------------

def test_artifact_from_another_workflow_run_is_rejected(tmp_path):
    """The attestation certificate is genuine but proves the artifact was
    produced by a DIFFERENT workflow run -> rejected."""
    env, art, runner, fetcher, paths = _write_genuine(tmp_path)
    env2 = pf.trusted_env()
    art2 = tmp_path / "art2"
    art2.mkdir()
    runner2 = pf.FakeAttestationRunner(env2)
    fetcher2 = pf.FakeApiFetcher(env2)
    ap = art2 / "platform-linux.json"
    ap.write_text(json.dumps(_artifact_doc("linux", env2)), encoding="utf-8")
    op = pf.write_origin_record(art2, "linux", pf.leg_env(env2, "linux"))
    # attestation certificate records ANOTHER originating run id
    runner2.sign(ap, cert_overrides={"run_id": "999999"})
    runner2.sign(op, cert_overrides={"run_id": "999999"})
    probs = _authenticate(ap, env2, runner2, fetcher2)
    assert any("is not the current workflow run" in p for p in probs), probs


def test_artifact_from_another_commit_is_rejected(tmp_path):
    env = pf.trusted_env()
    art = tmp_path / "art"
    art.mkdir()
    runner = pf.FakeAttestationRunner(env)
    fetcher = pf.FakeApiFetcher(env)
    ap = art / "platform-linux.json"
    ap.write_text(json.dumps(_artifact_doc("linux", env)), encoding="utf-8")
    op = pf.write_origin_record(art, "linux", pf.leg_env(env, "linux"))
    runner.sign(ap, cert_overrides={"sha": "c" * 40})
    runner.sign(op, cert_overrides={"sha": "c" * 40})
    probs = _authenticate(ap, env, runner, fetcher)
    assert any("is not the current workflow commit" in p for p in probs), probs


def test_artifact_from_another_run_attempt_is_rejected(tmp_path):
    env = pf.trusted_env()
    art = tmp_path / "art"
    art.mkdir()
    runner = pf.FakeAttestationRunner(env)
    fetcher = pf.FakeApiFetcher(env)
    ap = art / "platform-linux.json"
    ap.write_text(json.dumps(_artifact_doc("linux", env)), encoding="utf-8")
    op = pf.write_origin_record(art, "linux", pf.leg_env(env, "linux"))
    runner.sign(ap, cert_overrides={"run_attempt": "2"})
    runner.sign(op, cert_overrides={"run_attempt": "2"})
    probs = _authenticate(ap, env, runner, fetcher)
    assert any("is not the current run attempt" in p for p in probs), probs


# ---------------------------------------------------------------------------
# 5. unverifiable provenance or integrity can never yield PASS
# ---------------------------------------------------------------------------

def test_unverifiable_attestation_cannot_contribute_to_pass(tmp_path):
    """gh attestation verify fails -> origin cannot be authenticated -> the
    artifact is rejected and the verdict is FAIL, never PASS."""
    env, art, runner, fetcher, paths = _write_genuine(tmp_path)

    def _broken_gh(cmd, env_):
        return 1, "", "gh: command not found (simulated)"

    run = _aggregate_verdict(tmp_path, art, _broken_gh, fetcher, env)
    assert run.verdict == FinalVerdict.MACHINE_VERIFIED_FAIL.value
    assert run.verdict != FinalVerdict.MACHINE_VERIFIED_PASS.value
    fails = [c for c in run.checks if c.status == "FAIL"]
    assert any("could not be verified" in c.detail for c in fails), fails


def test_unavailable_run_metadata_cannot_contribute_to_pass(tmp_path):
    env, art, runner, fetcher, paths = _write_genuine(tmp_path)
    broken_api = pf.FakeApiFetcher(env, status=503)
    run = _aggregate_verdict(tmp_path, art, runner, broken_api, env)
    assert run.verdict == FinalVerdict.MACHINE_VERIFIED_FAIL.value
    fails = [c for c in run.checks if c.status == "FAIL"]
    assert any("trusted run metadata unavailable" in c.detail for c in fails), \
        fails


def test_tampered_artifact_bytes_cannot_contribute_to_pass(tmp_path):
    """The attestation is genuine for the ORIGINAL bytes; the file is then
    modified -> the subject digest no longer matches -> rejected -> FAIL."""
    env, art, runner, fetcher, paths = _write_genuine(tmp_path)
    doc = json.loads(paths["windows"].read_text(encoding="utf-8"))
    doc["platform_verdict"] = FinalVerdict.MACHINE_VERIFIED_FAIL.value
    paths["windows"].write_text(json.dumps(doc), encoding="utf-8")  # tampered
    run = _aggregate_verdict(tmp_path, art, runner, fetcher, env)
    assert run.verdict == FinalVerdict.MACHINE_VERIFIED_FAIL.value
    fails = [c for c in run.checks if c.status == "FAIL"]
    assert any("substituted or modified" in c.detail for c in fails), fails


# ---------------------------------------------------------------------------
# 6. genuine artifacts from all three platform jobs pass verification
# ---------------------------------------------------------------------------

def test_genuine_artifacts_from_all_three_platform_jobs_pass(tmp_path):
    env, art, runner, fetcher, paths = _write_genuine(tmp_path)
    for label in REQUIRED_PLATFORMS:
        probs = _authenticate(paths[label], env, runner, fetcher)
        assert probs == [], (label, probs)
    run = _aggregate_verdict(tmp_path, art, runner, fetcher, env)
    assert run.verdict == FinalVerdict.MACHINE_VERIFIED_PASS.value
    assert all(v == "VERIFIED_PASS" for v in run.platform_status.values())
    assert "cross-platform release scope" in run.scope
    assert not [c for c in run.checks if c.status == "FAIL"]


# ---------------------------------------------------------------------------
# 7. trusted run metadata fails closed on missing / empty / ambiguous
#    identity evidence (final metadata validation correction)
# ---------------------------------------------------------------------------

def _metadata(env, jobs=None, artifacts=None):
    return {"jobs": jobs if jobs is not None else pf.genuine_jobs(env),
            "artifacts": (artifacts if artifacts is not None
                          else pf.genuine_artifacts(env)),
            "run_id": env["GITHUB_RUN_ID"],
            "run_attempt": env["GITHUB_RUN_ATTEMPT"]}


def _artifact_index(artifacts, name="platform-ubuntu-latest"):
    for i, a in enumerate(artifacts):
        if a.get("name") == name:
            return i
    raise AssertionError(f"no artifact named {name!r} in fake metadata")


def test_metadata_genuine_records_pass_guard():
    """Guard: genuine, complete server-recorded metadata has no problems."""
    env = pf.trusted_env()
    assert verify_trusted_run_metadata("linux", env, _metadata(env)) == []


def test_metadata_missing_workflow_run_object_fails_closed():
    env = pf.trusted_env()
    arts = pf.genuine_artifacts(env)
    del arts[_artifact_index(arts)]["workflow_run"]
    probs = verify_trusted_run_metadata(
        "linux", env, _metadata(env, artifacts=arts))
    assert any("carries no workflow_run object" in p and "fail closed" in p
               for p in probs), probs


def test_metadata_missing_workflow_run_id_fails_closed():
    for bad in (None, ""):
        env = pf.trusted_env()
        arts = pf.genuine_artifacts(env)
        wf = arts[_artifact_index(arts)]["workflow_run"]
        if bad is None:
            del wf["id"]
        else:
            wf["id"] = bad
        probs = verify_trusted_run_metadata(
            "linux", env, _metadata(env, artifacts=arts))
        assert any("missing or empty workflow_run.id" in p and "fail closed" in p
                   for p in probs), (bad, probs)


def test_metadata_missing_workflow_run_head_sha_fails_closed():
    for bad in (None, ""):
        env = pf.trusted_env()
        arts = pf.genuine_artifacts(env)
        wf = arts[_artifact_index(arts)]["workflow_run"]
        if bad is None:
            del wf["head_sha"]
        else:
            wf["head_sha"] = bad
        probs = verify_trusted_run_metadata(
            "linux", env, _metadata(env, artifacts=arts))
        assert any("missing or empty workflow_run.head_sha" in p
                   and "fail closed" in p for p in probs), (bad, probs)


def test_metadata_mismatched_workflow_run_id_is_rejected():
    env = pf.trusted_env()
    arts = pf.genuine_artifacts(env)
    arts[_artifact_index(arts)]["workflow_run"]["id"] = 999999
    probs = verify_trusted_run_metadata(
        "linux", env, _metadata(env, artifacts=arts))
    assert any("belongs to workflow run 999999" in p
               and "not the current run" in p for p in probs), probs


def test_metadata_mismatched_workflow_run_head_sha_is_rejected():
    env = pf.trusted_env()
    arts = pf.genuine_artifacts(env)
    arts[_artifact_index(arts)]["workflow_run"]["head_sha"] = "d" * 40
    probs = verify_trusted_run_metadata(
        "linux", env, _metadata(env, artifacts=arts))
    assert any("was built for commit" in p and "not the current commit" in p
               for p in probs), probs


def test_metadata_duplicate_matching_artifact_records_are_rejected():
    env = pf.trusted_env()
    arts = pf.genuine_artifacts(env)
    arts.append(dict(arts[_artifact_index(arts)]))   # duplicate record
    probs = verify_trusted_run_metadata(
        "linux", env, _metadata(env, artifacts=arts))
    assert any("exactly one matching platform artifact is required" in p
               and "fail closed" in p for p in probs), probs


def test_metadata_job_missing_run_id_fails_closed():
    env = pf.trusted_env()
    jobs = pf.genuine_jobs(env)
    del jobs[0]["run_id"]
    probs = verify_trusted_run_metadata("linux", env,
                                        _metadata(env, jobs=jobs))
    assert any("carries no run id" in p and "fail closed" in p
               for p in probs), probs


def test_metadata_job_mismatched_run_id_is_rejected():
    env = pf.trusted_env()
    jobs = pf.genuine_jobs(env)
    jobs[0]["run_id"] = 999999
    probs = verify_trusted_run_metadata("linux", env,
                                        _metadata(env, jobs=jobs))
    assert any("belongs to run 999999" in p and "not the current run" in p
               for p in probs), probs


def test_metadata_job_missing_run_attempt_fails_closed():
    env = pf.trusted_env()
    jobs = pf.genuine_jobs(env)
    del jobs[0]["run_attempt"]
    probs = verify_trusted_run_metadata("linux", env,
                                        _metadata(env, jobs=jobs))
    assert any("carries no run attempt" in p and "fail closed" in p
               for p in probs), probs


def test_metadata_job_mismatched_run_attempt_is_rejected():
    env = pf.trusted_env()
    jobs = pf.genuine_jobs(env)
    jobs[0]["run_attempt"] = 2
    probs = verify_trusted_run_metadata("linux", env,
                                        _metadata(env, jobs=jobs))
    assert any("belongs to run attempt 2" in p
               and "not the current attempt" in p for p in probs), probs


def test_metadata_duplicate_matching_jobs_are_rejected():
    env = pf.trusted_env()
    jobs = pf.genuine_jobs(env)
    jobs.append(dict(jobs[0]))                       # duplicate job record
    probs = verify_trusted_run_metadata("linux", env,
                                        _metadata(env, jobs=jobs))
    assert any("exactly one actual linux platform matrix job is required" in p
               and "fail closed" in p for p in probs), probs


def test_metadata_missing_trusted_context_fails_closed():
    """If the trusted execution context itself lacks the run id, attempt or
    commit SHA, nothing can match 'by default' — verification fails closed."""
    env = pf.trusted_env()
    full_env = dict(env)
    for key in ("GITHUB_RUN_ID", "GITHUB_RUN_ATTEMPT", "GITHUB_SHA"):
        env.pop(key)
    probs = verify_trusted_run_metadata(
        "linux", env, _metadata(full_env))
    assert any("GITHUB_RUN_ID" in p and "fail closed" in p for p in probs), \
        probs
    assert any("GITHUB_RUN_ATTEMPT" in p and "fail closed" in p
               for p in probs), probs
    assert any("GITHUB_SHA" in p and "fail closed" in p for p in probs), probs


def test_duplicate_artifact_record_rejects_authentication_end_to_end(tmp_path):
    """Integration: duplicate server-recorded platform artifact makes the
    full origin authentication of an otherwise genuine artifact fail."""
    env, art, runner, fetcher, paths = _write_genuine(tmp_path)
    dup_arts = pf.genuine_artifacts(env)
    dup_arts.append(dict(dup_arts[_artifact_index(dup_arts)]))
    dup_fetcher = pf.FakeApiFetcher(env, artifacts=dup_arts)
    probs = _authenticate(paths["linux"], env, runner, dup_fetcher)
    assert any("exactly one matching platform artifact is required" in p
               for p in probs), probs
    run = _aggregate_verdict(tmp_path, art, runner, dup_fetcher, env)
    assert run.verdict == FinalVerdict.MACHINE_VERIFIED_FAIL.value


# ---- pull-request merge-ref head SHA (PR #11 CI failure, Round 27 fix) -----
#
# On pull_request runs GITHUB_SHA is GitHub's temporary merge commit, but
# the artifacts API records workflow_run.head_sha as the PR HEAD sha. The
# trusted event payload (GITHUB_EVENT_PATH) proves that relationship; only
# then may the head sha be accepted in place of the merge sha.

_PR_MERGE_SHA = "5" * 40
_PR_HEAD_SHA = "6" * 40


def _pr_env(tmp_path, *, payload="valid", with_event=True):
    env = pf.trusted_env()
    env["GITHUB_SHA"] = _PR_MERGE_SHA
    if with_event:
        event_path = tmp_path / "event.json"
        if payload == "valid":
            event_path.write_text(json.dumps({
                "pull_request": {"head": {"sha": _PR_HEAD_SHA},
                                 "base": {"sha": "7" * 40}}}),
                encoding="utf-8")
        else:
            event_path.write_text("{not json", encoding="utf-8")
        env["GITHUB_EVENT_PATH"] = str(event_path)
    else:
        env.pop("GITHUB_EVENT_PATH", None)
    return env


def _pr_artifacts(env, head_sha):
    arts = pf.genuine_artifacts(env)
    arts[_artifact_index(arts)]["workflow_run"]["head_sha"] = head_sha
    return arts


def test_metadata_pr_head_sha_accepted_with_trusted_event_payload(tmp_path):
    env = _pr_env(tmp_path)
    arts = _pr_artifacts(env, _PR_HEAD_SHA)
    probs = verify_trusted_run_metadata("linux", env, _metadata(env, artifacts=arts))
    assert probs == [], probs


def test_metadata_unrelated_head_sha_still_rejected_with_pr_payload(tmp_path):
    env = _pr_env(tmp_path)
    arts = _pr_artifacts(env, "d" * 40)
    probs = verify_trusted_run_metadata("linux", env, _metadata(env, artifacts=arts))
    assert any("was built for commit" in p and "not the current commit" in p
               for p in probs), probs


def test_metadata_pr_head_sha_rejected_without_event_payload(tmp_path):
    env = _pr_env(tmp_path, with_event=False)
    arts = _pr_artifacts(env, _PR_HEAD_SHA)
    probs = verify_trusted_run_metadata("linux", env, _metadata(env, artifacts=arts))
    assert any("was built for commit" in p and "not the current commit" in p
               for p in probs), probs


def test_metadata_malformed_event_payload_fails_closed(tmp_path):
    env = _pr_env(tmp_path, payload="malformed")
    # PR head is NOT accepted on an unparseable payload ...
    arts = _pr_artifacts(env, _PR_HEAD_SHA)
    probs = verify_trusted_run_metadata("linux", env, _metadata(env, artifacts=arts))
    assert any("was built for commit" in p for p in probs), probs
    # ... while the genuine merge-commit head still passes untouched.
    arts = _pr_artifacts(env, _PR_MERGE_SHA)
    probs = verify_trusted_run_metadata("linux", env, _metadata(env, artifacts=arts))
    assert probs == [], probs
