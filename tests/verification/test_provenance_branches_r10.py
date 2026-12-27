"""Round-10 branch tests for provenance.py (attestation policy, trusted run
metadata fetch/verification, artifact-origin authentication, and the default
external-call wrappers).

The ``gh attestation verify`` runner and the GitHub API fetcher are injected
fakes — exactly the seam the module exposes ("replaced by injected fakes in
tests"). The fakes build cryptographically-shaped payloads from the REAL
file bytes and the REAL env, then mutate one field at a time so each policy
``bad(...)`` branch is pinned against the production check that rejects it.
The two default wrappers are tested with patched ``subprocess.run`` /
``urllib.request.urlopen`` to cover their success and exception returns.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
from types import SimpleNamespace

import pytest

from crochet_checker.verification import provenance
from crochet_checker.verification.provenance import (
    ATTESTATION_OIDC_ISSUER,
    PLATFORM_RUNNER_LABELS,
    SLSA_PREDICATE_TYPE,
    TRUSTED_WORKFLOW_PATH,
    _default_api_fetcher,
    _default_attestation_runner,
    authenticate_artifact_origin,
    expected_job_name,
    fetch_run_metadata,
    parse_run_invocation,
    verify_attestation,
    verify_trusted_run_metadata,
)

REPO = "owner/repo"
SHA = "abc123def456"
RUN_ID = "42"
ATTEMPT = "1"
WORKFLOW = "Tests"
REF = "refs/heads/main"
SERVER = "https://github.com"

ENV = {
    "GITHUB_REPOSITORY": REPO,
    "GITHUB_SHA": SHA,
    "GITHUB_RUN_ID": RUN_ID,
    "GITHUB_RUN_ATTEMPT": ATTEMPT,
    "GITHUB_WORKFLOW": WORKFLOW,
    "GITHUB_REF": REF,
    "GITHUB_TOKEN": "tok",
}


def _valid_entry(digest):
    return {
        "verificationResult": {
            "signature": {
                "certificate": {
                    "issuer": ATTESTATION_OIDC_ISSUER,
                    "subjectAlternativeName": (
                        f"{SERVER}/{REPO}/{TRUSTED_WORKFLOW_PATH}@{REF}"
                    ),
                    "githubWorkflowRepository": REPO,
                    "sourceRepositoryURI": f"{SERVER}/{REPO}",
                    "githubWorkflowName": WORKFLOW,
                    "githubWorkflowRef": REF,
                    "sourceRepositoryDigest": SHA,
                    "runInvocationURI": (
                        f"{SERVER}/{REPO}/actions/runs/{RUN_ID}/attempts/{ATTEMPT}"
                    ),
                    "runnerEnvironment": "github-hosted",
                }
            },
            "statement": {
                "predicateType": SLSA_PREDICATE_TYPE,
                "subject": [{"digest": {"sha256": digest}}],
                "predicate": {
                    "buildDefinition": {
                        "externalParameters": {
                            "workflow": {"path": TRUSTED_WORKFLOW_PATH}
                        }
                    }
                },
            },
            "verifiedTimestamps": [{"timestamp": "2026-01-01T00:00:00Z"}],
        }
    }


def _runner_returning(entry):
    def runner(cmd, env):
        return 0, json.dumps([entry]), ""

    return runner


def _mutated_entry(digest, mutator):
    entry = _valid_entry(digest)
    mutator(entry["verificationResult"])
    return entry


@pytest.fixture()
def artifact(tmp_path):
    path = tmp_path / "platform-ubuntu-latest.json"
    path.write_bytes(b'{"run_id": "42"}\n')
    return path


def _digest_of(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


# ---------------------------------------------------------------------------
# parse_run_invocation (line 123)
# ---------------------------------------------------------------------------

def test_parse_run_invocation_no_match():
    assert parse_run_invocation("https://example.com/other") == (None, None)
    assert parse_run_invocation(None) == (None, None)
    assert parse_run_invocation("") == (None, None)


def test_parse_run_invocation_match():
    uri = f"{SERVER}/{REPO}/actions/runs/123/attempts/2"
    assert parse_run_invocation(uri) == ("123", "2")


# ---------------------------------------------------------------------------
# default attestation runner (lines 130-135)
# ---------------------------------------------------------------------------

def test_default_attestation_runner_success(monkeypatch):
    def fake_run(cmd, **kw):
        assert kw["timeout"] == 120
        return subprocess.CompletedProcess(cmd, 0, "out-text", "err-text")

    monkeypatch.setattr(subprocess, "run", fake_run)
    rc, out, err = _default_attestation_runner(["gh", "attestation"], {})
    assert (rc, out, err) == (0, "out-text", "err-text")


def test_default_attestation_runner_exception(monkeypatch):
    def fake_run(cmd, **kw):
        raise OSError("gh binary missing")

    monkeypatch.setattr(subprocess, "run", fake_run)
    rc, out, err = _default_attestation_runner(["gh"], {})
    assert rc == 127
    assert out == ""
    assert err == "OSError: gh binary missing"


# ---------------------------------------------------------------------------
# default API fetcher (lines 144-148)
# ---------------------------------------------------------------------------

class _FakeResp:
    status = 200

    def read(self):
        return b'{"ok": true}'

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def test_default_api_fetcher_success(monkeypatch):
    seen = {}

    def fake_urlopen(req, timeout=None):
        seen["url"] = req.full_url
        seen["auth"] = req.get_header("Authorization")
        seen["timeout"] = timeout
        return _FakeResp()

    monkeypatch.setattr(provenance.urllib.request, "urlopen", fake_urlopen)
    status, body = _default_api_fetcher("https://api.github.com/x", "sekret")
    assert status == 200
    assert body == '{"ok": true}'
    assert seen["url"] == "https://api.github.com/x"
    assert seen["auth"] == "Bearer sekret"
    assert seen["timeout"] == 30


def test_default_api_fetcher_exception(monkeypatch):
    def fake_urlopen(req, timeout=None):
        raise OSError("network unreachable")

    monkeypatch.setattr(provenance.urllib.request, "urlopen", fake_urlopen)
    status, body = _default_api_fetcher("https://api.github.com/x", "sekret")
    assert status == 0
    assert body == "OSError: network unreachable"


# ---------------------------------------------------------------------------
# verify_attestation entry conditions (lines 194, 199, 216-217, 220)
# ---------------------------------------------------------------------------

def test_verify_attestation_incomplete_context(artifact):
    def exploding_runner(cmd, env):  # pragma: no cover - must not be called
        raise AssertionError("runner called with incomplete context")

    problems, cert = verify_attestation(artifact, {}, runner=exploding_runner)
    assert cert is None
    assert any("trusted GitHub Actions context incomplete" in p for p in problems), problems


def test_verify_attestation_missing_file(tmp_path):
    missing = tmp_path / "platform-ubuntu-latest.json"
    problems, cert = verify_attestation(missing, dict(ENV), runner=_runner_returning({}))
    assert cert is None
    assert any("attested file not found" in p for p in problems), problems


def test_verify_attestation_gh_failure(artifact):
    problems, cert = verify_attestation(
        artifact, dict(ENV), runner=lambda cmd, env: (1, "", "denied by policy")
    )
    assert cert is None
    assert any("gh attestation verify failed rc=1" in p and "denied by policy" in p
               for p in problems), problems


def test_verify_attestation_unparseable_output(artifact):
    problems, cert = verify_attestation(
        artifact, dict(ENV), runner=lambda cmd, env: (0, "{oops", "")
    )
    assert cert is None
    assert any("unparseable gh attestation verify output" in p for p in problems), problems


@pytest.mark.parametrize("payload", ["[]", "{}"])
def test_verify_attestation_no_attestations(artifact, payload):
    problems, cert = verify_attestation(
        artifact, dict(ENV), runner=lambda cmd, env: (0, payload, "")
    )
    assert cert is None
    assert any("no verified attestations" in p for p in problems), problems


def test_verify_attestation_valid_entry_passes(artifact):
    entry = _valid_entry(_digest_of(artifact))
    problems, cert = verify_attestation(
        artifact, dict(ENV), runner=_runner_returning(entry)
    )
    assert problems == []
    assert cert["githubWorkflowRepository"] == REPO


# ---------------------------------------------------------------------------
# _enforce_attestation_policy: one mutation per bad() branch
# ---------------------------------------------------------------------------

def _cert_mutation(**changes):
    def mutate(vr):
        vr["signature"]["certificate"].update(changes)

    return mutate


_POLICY_CASES = [
    ("issuer", _cert_mutation(issuer="https://evil.example"), "certificate issuer"),
    ("san", _cert_mutation(
        subjectAlternativeName=f"{SERVER}/{REPO}/.github/workflows/other.yml@{REF}"),
     "signer workflow identity"),
    ("repository", _cert_mutation(githubWorkflowRepository="other/repo"),
     "certificate repository"),
    ("source-uri", _cert_mutation(sourceRepositoryURI=f"{SERVER}/other/repo"),
     "certificate source repository"),
    ("workflow-name", _cert_mutation(githubWorkflowName="Other Workflow"),
     "certificate workflow name"),
    ("workflow-ref", _cert_mutation(githubWorkflowRef="refs/heads/dev"),
     "certificate workflow ref"),
    ("digest-sha", _cert_mutation(sourceRepositoryDigest="f" * 40),
     "certificate source commit SHA"),
    ("run-id", _cert_mutation(
        runInvocationURI=f"{SERVER}/{REPO}/actions/runs/999/attempts/{ATTEMPT}"),
     "attested originating run id"),
    ("run-attempt", _cert_mutation(
        runInvocationURI=f"{SERVER}/{REPO}/actions/runs/{RUN_ID}/attempts/9"),
     "attested originating run attempt"),
    ("runner-env", _cert_mutation(runnerEnvironment="self-hosted"),
     "certificate runner environment"),
]


@pytest.mark.parametrize("case_id, mutator, needle", _POLICY_CASES, ids=[c[0] for c in _POLICY_CASES])
def test_policy_certificate_branches(artifact, case_id, mutator, needle):
    entry = _mutated_entry(_digest_of(artifact), mutator)
    problems, cert = verify_attestation(
        artifact, dict(ENV), runner=_runner_returning(entry)
    )
    assert cert is None
    assert any(needle in p for p in problems), (case_id, problems)


def test_policy_no_verified_timestamps(artifact):
    def mutate(vr):
        vr["verifiedTimestamps"] = []

    entry = _mutated_entry(_digest_of(artifact), mutate)
    problems, cert = verify_attestation(
        artifact, dict(ENV), runner=_runner_returning(entry)
    )
    assert cert is None
    assert any("no verified transparency-log timestamps" in p for p in problems), problems


def test_policy_predicate_type(artifact):
    def mutate(vr):
        vr["statement"]["predicateType"] = "https://example.com/not-slsa"

    entry = _mutated_entry(_digest_of(artifact), mutate)
    problems, cert = verify_attestation(
        artifact, dict(ENV), runner=_runner_returning(entry)
    )
    assert cert is None
    assert any("attestation predicate type" in p for p in problems), problems


def test_policy_subject_digest_mismatch(artifact):
    entry = _valid_entry("0" * 64)
    problems, cert = verify_attestation(
        artifact, dict(ENV), runner=_runner_returning(entry)
    )
    assert cert is None
    assert any("attested subject digest does not match" in p for p in problems), problems


def test_policy_predicate_workflow_path(artifact):
    def mutate(vr):
        ext = vr["statement"]["predicate"]["buildDefinition"]["externalParameters"]
        ext["workflow"]["path"] = ".github/workflows/other.yml"

    entry = _mutated_entry(_digest_of(artifact), mutate)
    problems, cert = verify_attestation(
        artifact, dict(ENV), runner=_runner_returning(entry)
    )
    assert cert is None
    assert any("attested predicate workflow path" in p for p in problems), problems


def test_policy_malformed_entry(artifact):
    problems, cert = verify_attestation(
        artifact, dict(ENV), runner=lambda cmd, env: (0, json.dumps(["junk"]), "")
    )
    assert cert is None
    assert any("malformed attestation verification entry" in p for p in problems), problems


def test_policy_missing_material(artifact):
    entry = {"verificationResult": {}}
    problems, cert = verify_attestation(
        artifact, dict(ENV), runner=_runner_returning(entry)
    )
    assert cert is None
    assert any("lacks certificate/statement material" in p for p in problems), problems


# ---------------------------------------------------------------------------
# fetch_run_metadata failure branches (lines 344, 347, 357-358, 361, 365-366)
# ---------------------------------------------------------------------------

class _SequenceFetcher:
    def __init__(self, responses):
        self._responses = list(responses)
        self.urls = []

    def __call__(self, url, token):
        self.urls.append(url)
        return self._responses.pop(0)


def test_fetch_incomplete_context():
    metadata, problem = fetch_run_metadata({}, fetcher=_SequenceFetcher([]))
    assert metadata is None
    assert "workflow context incomplete" in problem


def test_fetch_missing_token():
    env = dict(ENV)
    env.pop("GITHUB_TOKEN")
    metadata, problem = fetch_run_metadata(env, fetcher=_SequenceFetcher([]))
    assert metadata is None
    assert "GITHUB_TOKEN is not set" in problem


def test_fetch_jobs_http_error():
    fetcher = _SequenceFetcher([(500, "boom")])
    metadata, problem = fetch_run_metadata(dict(ENV), fetcher=fetcher)
    assert metadata is None
    assert "jobs API returned HTTP 500" in problem


def test_fetch_jobs_unparseable():
    fetcher = _SequenceFetcher([(200, "{oops")])
    metadata, problem = fetch_run_metadata(dict(ENV), fetcher=fetcher)
    assert metadata is None
    assert "unparseable jobs API response" in problem


def test_fetch_artifacts_http_error():
    fetcher = _SequenceFetcher([(200, '{"jobs": []}'), (503, "down")])
    metadata, problem = fetch_run_metadata(dict(ENV), fetcher=fetcher)
    assert metadata is None
    assert "artifacts API returned HTTP 503" in problem


def test_fetch_artifacts_unparseable():
    fetcher = _SequenceFetcher([(200, '{"jobs": []}'), (200, "nope")])
    metadata, problem = fetch_run_metadata(dict(ENV), fetcher=fetcher)
    assert metadata is None
    assert "unparseable artifacts API response" in problem


def test_fetch_success():
    fetcher = _SequenceFetcher([
        (200, json.dumps({"jobs": [{"name": "j"}]})),
        (200, json.dumps({"artifacts": [{"name": "a"}]})),
    ])
    metadata, problem = fetch_run_metadata(dict(ENV), fetcher=fetcher)
    assert problem is None
    assert metadata["run_id"] == RUN_ID
    assert metadata["run_attempt"] == ATTEMPT
    assert metadata["jobs"] == [{"name": "j"}]
    assert metadata["artifacts"] == [{"name": "a"}]
    assert "/attempts/1/jobs?per_page=100" in fetcher.urls[0]
    assert "/artifacts?per_page=100" in fetcher.urls[1]


# ---------------------------------------------------------------------------
# verify_trusted_run_metadata: job conclusion (427) and missing artifact (469)
# ---------------------------------------------------------------------------

def _valid_metadata(label="linux", **job_over):
    job = {
        "name": expected_job_name(label),
        "conclusion": "success",
        "labels": [PLATFORM_RUNNER_LABELS[label]],
        "run_id": int(RUN_ID),
        "run_attempt": int(ATTEMPT),
    }
    job.update(job_over)
    return {
        "jobs": [job],
        "artifacts": [{
            "name": f"platform-{PLATFORM_RUNNER_LABELS[label]}",
            "workflow_run": {"id": int(RUN_ID), "head_sha": SHA},
        }],
        "run_id": RUN_ID,
        "run_attempt": ATTEMPT,
    }


def test_trusted_metadata_job_conclusion_failure():
    metadata = _valid_metadata(conclusion="failure")
    problems = verify_trusted_run_metadata("linux", dict(ENV), metadata)
    assert any("concluded 'failure'" in p for p in problems), problems


def test_trusted_metadata_no_artifact():
    metadata = _valid_metadata()
    metadata["artifacts"] = []
    problems = verify_trusted_run_metadata("linux", dict(ENV), metadata)
    assert any("no server-recorded artifact named 'platform-ubuntu-latest'" in p
               for p in problems), problems


def test_trusted_metadata_valid_clean():
    problems = verify_trusted_run_metadata("linux", dict(ENV), _valid_metadata())
    assert problems == []


# ---------------------------------------------------------------------------
# authenticate_artifact_origin: unknown label (540), unparseable origin
# record (562-564), origin field mismatches (573+)
# ---------------------------------------------------------------------------

def _file_aware_runner(cmd, env):
    path = cmd[3]
    digest = hashlib.sha256(open(path, "rb").read()).hexdigest()
    return 0, json.dumps([_valid_entry(digest)]), ""


def _origin_fetcher(jobs_body=None, artifacts_body=None):
    jobs = jobs_body if jobs_body is not None else json.dumps(
        {"jobs": [_valid_metadata()["jobs"][0]]})
    artifacts = artifacts_body if artifacts_body is not None else json.dumps(
        {"artifacts": [_valid_metadata()["artifacts"][0]]})

    def fetch(url, token):
        if url.endswith("/jobs?per_page=100"):
            return 200, jobs
        return 200, artifacts

    return fetch


def _valid_origin():
    return {
        "schema_version": 1,
        "record_type": "platform_artifact_origin",
        "run_id": RUN_ID,
        "run_attempt": ATTEMPT,
        "job_id": "machine-verification",
        "workflow": WORKFLOW,
        "workflow_ref": REF,
        "repository": REPO,
        "commit_sha": SHA,
        "runner_os": "Linux",
        "runner_name": "runner-1",
    }


def test_authenticate_unknown_label(artifact):
    problems = authenticate_artifact_origin(
        "plan9", artifact, dict(ENV),
        attestation_runner=_file_aware_runner, api_fetcher=_origin_fetcher())
    assert len(problems) == 1
    assert "unknown platform label 'plan9'" in problems[0]


def test_authenticate_valid_chain_clean(tmp_path):
    artifact = tmp_path / "platform-ubuntu-latest.json"
    artifact.write_bytes(b"{}\n")
    origin_path = tmp_path / "origin-ubuntu-latest.json"
    origin_path.write_text(json.dumps(_valid_origin()), encoding="utf-8")
    problems = authenticate_artifact_origin(
        "linux", artifact, dict(ENV),
        attestation_runner=_file_aware_runner, api_fetcher=_origin_fetcher())
    assert problems == [], problems


def test_authenticate_unparseable_origin_record(tmp_path):
    artifact = tmp_path / "platform-ubuntu-latest.json"
    artifact.write_bytes(b"{}\n")
    (tmp_path / "origin-ubuntu-latest.json").write_text("{broken", encoding="utf-8")
    problems = authenticate_artifact_origin(
        "linux", artifact, dict(ENV),
        attestation_runner=_file_aware_runner, api_fetcher=_origin_fetcher())
    assert any("unparseable origin record" in p for p in problems), problems


def test_authenticate_origin_identity_mismatches(tmp_path):
    artifact = tmp_path / "platform-ubuntu-latest.json"
    artifact.write_bytes(b"{}\n")
    origin = _valid_origin()
    origin.update({
        "run_id": "999",
        "run_attempt": "7",
        "commit_sha": "f" * 40,
        "repository": "other/repo",
        "workflow": "Other Workflow",
    })
    (tmp_path / "origin-ubuntu-latest.json").write_text(
        json.dumps(origin), encoding="utf-8")
    problems = authenticate_artifact_origin(
        "linux", artifact, dict(ENV),
        attestation_runner=_file_aware_runner, api_fetcher=_origin_fetcher())
    joined = "\n".join(problems)
    assert "origin record run id '999' is not the current workflow run '42'" in joined, joined
    assert "origin record run attempt '7' is not the current run attempt '1'" in joined, joined
    assert "origin record commit" in joined and "is not the current commit" in joined, joined
    assert "origin record repository 'other/repo' is not the current repository" in joined, joined
    assert "origin record workflow 'Other Workflow' is not the current workflow" in joined, joined


def test_authenticate_origin_aggregate_job_and_wrong_os(tmp_path):
    artifact = tmp_path / "platform-ubuntu-latest.json"
    artifact.write_bytes(b"{}\n")
    origin = _valid_origin()
    origin.update({"job_id": "machine-verification-aggregate", "runner_os": "Windows"})
    (tmp_path / "origin-ubuntu-latest.json").write_text(
        json.dumps(origin), encoding="utf-8")
    problems = authenticate_artifact_origin(
        "linux", artifact, dict(ENV),
        attestation_runner=_file_aware_runner, api_fetcher=_origin_fetcher())
    joined = "\n".join(problems)
    assert "origin record was produced by the aggregate job" in joined, joined
    assert "origin record runner OS 'Windows' is not 'Linux'" in joined, joined


def test_authenticate_origin_wrong_matrix_job(tmp_path):
    artifact = tmp_path / "platform-ubuntu-latest.json"
    artifact.write_bytes(b"{}\n")
    origin = _valid_origin()
    origin["job_id"] = "some-other-job"
    (tmp_path / "origin-ubuntu-latest.json").write_text(
        json.dumps(origin), encoding="utf-8")
    problems = authenticate_artifact_origin(
        "linux", artifact, dict(ENV),
        attestation_runner=_file_aware_runner, api_fetcher=_origin_fetcher())
    assert any("origin record job identity 'some-other-job' is not the platform "
               "matrix job 'machine-verification'" in p for p in problems), problems


def test_authenticate_metadata_unavailable(tmp_path):
    artifact = tmp_path / "platform-ubuntu-latest.json"
    artifact.write_bytes(b"{}\n")
    (tmp_path / "origin-ubuntu-latest.json").write_text(
        json.dumps(_valid_origin()), encoding="utf-8")
    problems = authenticate_artifact_origin(
        "linux", artifact, dict(ENV),
        attestation_runner=_file_aware_runner,
        api_fetcher=lambda url, token: (500, "api down"))
    assert any("jobs API returned HTTP 500" in p for p in problems), problems


def test_authenticate_missing_origin_record(tmp_path):
    artifact = tmp_path / "platform-ubuntu-latest.json"
    artifact.write_bytes(b"{}\n")
    problems = authenticate_artifact_origin(
        "linux", artifact, dict(ENV),
        attestation_runner=_file_aware_runner, api_fetcher=_origin_fetcher())
    assert any("attested origin record origin-ubuntu-latest.json is missing"
               in p for p in problems), problems


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(pytest.main([__file__, "-q"]))
