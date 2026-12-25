"""Schema-accurate fakes for GitHub attestation + run-metadata verification.

The certificate/statement field names and structure below follow the
documented output of ``gh attestation verify --format json`` (GitHub CLI
manual) and the SLSA provenance v1 predicate produced by ``actions/attest``.
They let the REAL production validation logic run offline: the production
code still invokes the verify command (here: an injected runner), parses its
JSON output, enforces the certificate policy, computes the sha256 of the
ACTUAL files, and queries the trusted run metadata (here: an injected
fetcher) — only the two external services are simulated.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

TRUSTED_REPO = "arbabkhan007/Crochet-Pattern-Checker"
TRUSTED_WORKFLOW = "Tests"
TRUSTED_WORKFLOW_PATH = ".github/workflows/tests.yml"
TRUSTED_REF = "refs/heads/main"
TRUSTED_SHA = "b" * 40
TRUSTED_RUN_ID = "424242"
TRUSTED_RUN_ATTEMPT = "1"

PLATFORM_LEGS = (("linux", "ubuntu-latest"),
                 ("windows", "windows-latest"),
                 ("macos", "macos-latest"))


def sha256_file(path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def trusted_env(**overrides) -> dict:
    """A trusted GitHub Actions execution context (runner-provided values)."""
    env = {
        "GITHUB_ACTIONS": "true",
        "GITHUB_RUN_ID": TRUSTED_RUN_ID,
        "GITHUB_RUN_ATTEMPT": TRUSTED_RUN_ATTEMPT,
        "GITHUB_REPOSITORY": TRUSTED_REPO,
        "GITHUB_SHA": TRUSTED_SHA,
        "GITHUB_WORKFLOW": TRUSTED_WORKFLOW,
        "GITHUB_WORKFLOW_REF":
            f"{TRUSTED_REPO}/{TRUSTED_WORKFLOW_PATH}@{TRUSTED_REF}",
        "GITHUB_REF": TRUSTED_REF,
        "GITHUB_SERVER_URL": "https://github.com",
        "GITHUB_API_URL": "https://api.github.com",
        "GITHUB_TOKEN": "test-token",
        "GITHUB_JOB": "machine-verification-aggregate",
        "CI": "true",
        "RUNNER_NAME": "test-runner",
    }
    env.update(overrides)
    return env


def make_certificate(env, *, run_id=None, run_attempt=None, sha=None,
                     repo=None, workflow_name=None, workflow_ref=None,
                     workflow_path=None, ref=None,
                     runner_environment="github-hosted",
                     issuer="https://token.actions.githubusercontent.com",
                     san_override=None) -> dict:
    """The parsed X.509 certificate of a verified attestation — populated
    from the job's OIDC token (unforgeable by the workflow per GitHub)."""
    repo = repo or env["GITHUB_REPOSITORY"]
    ref = ref or env.get("GITHUB_REF", TRUSTED_REF)
    wf_path = workflow_path or TRUSTED_WORKFLOW_PATH
    server = env.get("GITHUB_SERVER_URL", "https://github.com")
    return {
        "subjectAlternativeName": (
            san_override if san_override is not None
            else f"{server}/{repo}/{wf_path}@{ref}"),
        "issuer": issuer,
        "githubWorkflowName": (workflow_name if workflow_name is not None
                               else env.get("GITHUB_WORKFLOW")),
        "githubWorkflowRepository": repo,
        "githubWorkflowRef": (workflow_ref if workflow_ref is not None
                              else env.get("GITHUB_REF")),
        "sourceRepositoryURI": f"{server}/{repo}",
        "sourceRepositoryDigest": (sha if sha is not None
                                   else env["GITHUB_SHA"]),
        "runnerEnvironment": runner_environment,
        "runInvocationURI": (
            f"{server}/{repo}/actions/runs/"
            f"{run_id if run_id is not None else env['GITHUB_RUN_ID']}"
            f"/attempts/"
            f"{run_attempt if run_attempt is not None else env['GITHUB_RUN_ATTEMPT']}"),
    }


def make_attestation_json(file_path, env, *, cert_overrides=None,
                          digest_override=None, timestamps=True,
                          predicate_workflow_path=TRUSTED_WORKFLOW_PATH,
                          subject_name=None) -> list:
    """A `gh attestation verify --format json` payload for ONE file."""
    digest = digest_override or sha256_file(file_path)
    cert = make_certificate(env, **(cert_overrides or {}))
    repo = env["GITHUB_REPOSITORY"]
    server = env.get("GITHUB_SERVER_URL", "https://github.com")
    run_id = env["GITHUB_RUN_ID"]
    attempt = env["GITHUB_RUN_ATTEMPT"]
    ref = env.get("GITHUB_REF", TRUSTED_REF)
    return [{
        "attestation": {
            "mediaType": "application/vnd.dev.sigstore.bundle.v0.3+json"},
        "verificationResult": {
            "signature": {"certificate": cert},
            "verifiedTimestamps": (
                [{"type": "tlog", "timestamp": "2026-01-01T00:00:00Z"}]
                if timestamps else []),
            "statement": {
                "_type": "https://in-toto.io/statement/v1",
                "subject": [{"name": subject_name or Path(file_path).name,
                             "digest": {"sha256": digest}}],
                "predicateType": "https://slsa.dev/provenance/v1",
                "predicate": {
                    "buildDefinition": {
                        "buildType":
                            "https://actions.github.io/buildtypes/workflow/v1",
                        "externalParameters": {"workflow": {
                            "path": predicate_workflow_path,
                            "ref": ref,
                            "repository": f"{server}/{repo}"}},
                        "resolvedDependencies": [{
                            "uri": f"git+{server}/{repo}@{ref}",
                            "digest": {"gitCommit": env["GITHUB_SHA"]}}],
                    },
                    "runDetails": {
                        "builder": {"id":
                                    f"{server}/{repo}/actions/attest@v4"},
                        "metadata": {"invocationId":
                                     f"{server}/{repo}/actions/runs/{run_id}"
                                     f"/attempts/{attempt}"}},
                },
            },
        },
    }]


class FakeAttestationRunner:
    """Stands in for ``gh attestation verify``. ``sign()`` snapshots the
    digest of the current file bytes (the 'signing' event); ``__call__``
    emits gh-style verified output for signed files and rc=1 for unsigned
    ones. Certificate overrides allow adversarial attestations (wrong run,
    wrong commit, wrong attempt, ...) to be produced deliberately."""

    def __init__(self, env, cert_overrides=None):
        self.env = env
        self.cert_overrides = dict(cert_overrides or {})
        self._signed = {}

    def sign(self, path, *, cert_overrides=None, digest_override=None):
        self._signed[str(Path(path))] = {
            "digest": digest_override or sha256_file(path),
            "cert_overrides": {**self.cert_overrides,
                               **(cert_overrides or {})},
        }
        return self

    def __call__(self, cmd, env):
        path = cmd[3]
        rec = self._signed.get(str(Path(path)))
        if rec is None:
            return 1, "", "no attestation found for this subject"
        payload = make_attestation_json(
            path, self.env, cert_overrides=rec["cert_overrides"],
            digest_override=rec["digest"])
        return 0, json.dumps(payload), ""


def genuine_jobs(env, *, conclusions=None, labels_override=None,
                 names_override=None, drop=()) -> list:
    jobs = []
    for label, runner_label in PLATFORM_LEGS:
        if label in drop:
            continue
        jobs.append({
            "id": 1000 + len(jobs),
            "name": (names_override or {}).get(
                label, f"Machine verification gate ({runner_label})"),
            "status": "completed",
            "conclusion": (conclusions or {}).get(label, "success"),
            "labels": (labels_override or {}).get(label, [runner_label]),
            "run_id": int(env["GITHUB_RUN_ID"]),
            "run_attempt": int(env.get("GITHUB_RUN_ATTEMPT") or 1),
        })
    return jobs


def genuine_artifacts(env, *, drop=(), head_sha=None, run_id=None) -> list:
    arts = []
    for label, runner_label in PLATFORM_LEGS:
        if label in drop:
            continue
        arts.append({
            "id": 2000 + len(arts),
            "name": f"platform-{runner_label}",
            "workflow_run": {
                "id": int(run_id or env["GITHUB_RUN_ID"]),
                "head_sha": (head_sha if head_sha is not None
                             else env["GITHUB_SHA"])},
        })
    return arts


class FakeApiFetcher:
    """Stands in for the GitHub REST API (jobs + artifacts of the run)."""

    def __init__(self, env, jobs=None, artifacts=None, status=200):
        self.env = env
        self.jobs = jobs if jobs is not None else genuine_jobs(env)
        self.artifacts = (artifacts if artifacts is not None
                          else genuine_artifacts(env))
        self.status = status
        self.calls = []

    def __call__(self, url, token):
        self.calls.append((url, token))
        if self.status != 200:
            return self.status, "simulated API failure"
        if "/jobs" in url:
            return 200, json.dumps(
                {"total_count": len(self.jobs), "jobs": self.jobs})
        if "/artifacts" in url:
            return 200, json.dumps(
                {"total_count": len(self.artifacts),
                 "artifacts": self.artifacts})
        return 404, "not found"


RUNNER_OS_BY_LABEL = {"linux": "Linux", "windows": "Windows", "macos": "macOS"}


def leg_env(env, label, **overrides) -> dict:
    """The runner env of the ACTUAL matrix leg for `label`: GITHUB_JOB is
    the matrix job and RUNNER_OS is the platform's runner OS — exactly what
    the producing job records in real CI."""
    out = dict(env)
    out["GITHUB_JOB"] = "machine-verification"
    out["RUNNER_OS"] = RUNNER_OS_BY_LABEL[label]
    out.update(overrides)
    return out


def write_origin_record(art_dir, label, env, **overrides) -> Path:
    from crochet_checker.verification.provenance import build_origin_record
    rec = build_origin_record(env)
    rec.update(overrides)
    p = Path(art_dir) / f"origin-{label}.json"
    p.write_text(json.dumps(rec, indent=2), encoding="utf-8")
    return p


def sign_artifact_and_origin(runner, art_dir, label, env, *,
                             artifact_cert_overrides=None,
                             origin_overrides=None,
                             origin_cert_overrides=None):
    """Write a genuine origin record for `label` (built from the leg's own
    runner env) and sign artifact + origin."""
    op = write_origin_record(art_dir, label, leg_env(env, label),
                              **(origin_overrides or {}))
    ap = Path(art_dir) / f"platform-{label}.json"
    runner.sign(ap, cert_overrides=artifact_cert_overrides)
    runner.sign(op, cert_overrides=origin_cert_overrides)
    return ap, op
