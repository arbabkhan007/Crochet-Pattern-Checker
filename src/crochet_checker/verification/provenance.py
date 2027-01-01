"""Independently verifiable CI artifact provenance (GitHub-supported mechanisms).

Two GitHub-supported, independently verifiable mechanisms authenticate the
origin of a platform artifact:

1. GitHub artifact attestations (``actions/attest``; verified with
   ``gh attestation verify``): Sigstore-signed statements whose Fulcio X.509
   certificate is populated directly from the GitHub Actions OIDC token of
   the originating workflow job. Per GitHub's documentation, the certificate
   and the transparency-log timestamps CANNOT be forged by the originating
   workflow. The verified certificate proves, for the attested file:
     * originating workflow run id AND run attempt (``runInvocationURI``),
     * repository identity (``githubWorkflowRepository``,
       ``sourceRepositoryURI``),
     * source commit SHA (``sourceRepositoryDigest``),
     * workflow identity and workflow file
       (``subjectAlternativeName``, ``githubWorkflowName``,
       ``githubWorkflowRef``),
     * GitHub-hosted runner environment (``runnerEnvironment``), and
     * artifact identity and integrity — ``gh attestation verify`` recomputes
       the subject digest against the actual file bytes, and the attestation
       is witnessed in a transparency log (``verifiedTimestamps``).

2. Trusted GitHub Actions run metadata (REST API, ``GITHUB_TOKEN``): the jobs
   of the current workflow run record, server-side, the actual job names and
   the actual runner labels (``ubuntu-latest`` / ``windows-latest`` /
   ``macos-latest``). This proves the ACTUAL originating job identity and the
   ACTUAL runner platform — values that no artifact JSON can forge.

The artifact JSON's own ``job_id`` and ``runner.os`` fields are NEVER
accepted as proof of origin; they are only consistency-checked against the
authenticated facts. The aggregate job can never impersonate a platform
matrix job: the aggregate job's id is rejected for platform artifacts, the
attested origin record written by the producing job must name the matrix job
and the platform's runner OS, and the trusted run metadata must show the
platform's own matrix job succeeded in this run.

Nothing here is claimed to be verified by GitHub unless the relevant
workflow execution actually occurred: outside a trusted GitHub Actions
context, provenance cannot be established and is rejected — never assumed.
"""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
import urllib.request
from pathlib import Path
from typing import Any

# GitHub Actions OIDC issuer (certificate `issuer` field).
ATTESTATION_OIDC_ISSUER = "https://token.actions.githubusercontent.com"
# The workflow file that defines the machine-verification jobs. The signer
# workflow (certificate SAN) must reference this exact file.
TRUSTED_WORKFLOW_PATH = ".github/workflows/tests.yml"
# The matrix job that legitimately produces platform artifacts. GITHUB_JOB is
# the YAML job id, so this is what the runner records.
MATRIX_JOB_ID = "machine-verification"
# The aggregate job — its artifacts can NEVER be platform matrix evidence.
AGGREGATE_JOB_ID = "machine-verification-aggregate"
# Server-side runner labels of each platform's matrix leg (the workflow's
# matrix.os values) and the runner OS each of those runners reports.
PLATFORM_RUNNER_LABELS = {"linux": "ubuntu-latest",
                          "windows": "windows-latest",
                          "macos": "macos-latest"}
RUNNER_OS_VALUES = {"linux": "Linux", "windows": "Windows", "macos": "macOS"}
RUNNER_OS_TO_PLATFORM = {v: k for k, v in RUNNER_OS_VALUES.items()}
SLSA_PREDICATE_TYPE = "https://slsa.dev/provenance/v1"

_RUN_INVOCATION_RE = re.compile(
    r"/actions/runs/(\d+)/attempts/(\d+)")


def sha256_file(path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def origin_record_path(artifact_path) -> Path:
    """The attested origin record sits next to the platform artifact."""
    p = Path(artifact_path)
    return p.parent / ("origin-" + p.name[len("platform-"):])


def build_origin_record(env) -> dict[str, Any]:
    """Build the origin record of THIS job run.

    Every field is copied DIRECTLY from the runner-provided GitHub Actions
    environment — never hand-supplied. The record is written next to the
    platform artifact and attested alongside it, so its bytes are bound by
    the same GitHub-signed attestation (digest + certificate).
    """
    env = env or {}
    return {
        "schema_version": 1,
        "record_type": "platform_artifact_origin",
        "run_id": str(env.get("GITHUB_RUN_ID") or ""),
        "run_attempt": str(env.get("GITHUB_RUN_ATTEMPT") or ""),
        "job_id": str(env.get("GITHUB_JOB") or ""),
        "workflow": str(env.get("GITHUB_WORKFLOW") or ""),
        "workflow_ref": str(env.get("GITHUB_WORKFLOW_REF") or ""),
        "repository": str(env.get("GITHUB_REPOSITORY") or ""),
        "commit_sha": str(env.get("GITHUB_SHA") or ""),
        "runner_os": str(env.get("RUNNER_OS") or ""),
        "runner_name": str(env.get("RUNNER_NAME") or ""),
    }


def expected_job_name(label: str) -> str:
    """The workflow's display name of the matrix leg for a platform."""
    return f"Machine verification gate ({PLATFORM_RUNNER_LABELS[label]})"


def parse_run_invocation(uri: str) -> tuple[str | None, str | None]:
    """Extract (run_id, run_attempt) from a runInvocationURI."""
    m = _RUN_INVOCATION_RE.search(str(uri or ""))
    if not m:
        return None, None
    return m.group(1), m.group(2)


# ---- default external calls (replaced by injected fakes in tests) ---------

def _default_attestation_runner(cmd: list[str], env) -> tuple[int, str, str]:
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, env=env,
                              timeout=120)
        return proc.returncode, proc.stdout, proc.stderr
    except Exception as exc:  # noqa: BLE001 - reported as unverifiable
        return 127, "", f"{type(exc).__name__}: {exc}"


def _default_api_fetcher(url: str, token: str) -> tuple[int, str]:
    req = urllib.request.Request(url, headers={
        "Accept": "application/vnd.github+json",
        "Authorization": f"Bearer {token}",
        "X-GitHub-Api-Version": "2022-11-28",
    })
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return resp.status, resp.read().decode("utf-8", "replace")
    except Exception as exc:  # noqa: BLE001 - reported as unverifiable
        return 0, f"{type(exc).__name__}: {exc}"


# ---- attestation verification (GitHub-supported, cryptographic) ------------

def verify_attestation(file_path, env, *, runner=None,
                       subject_digest: str | None = None,
                       ) -> tuple[list[str], dict[str, Any] | None]:
    """Verify the GitHub-signed attestation of ONE file and enforce policy.

    Runs ``gh attestation verify <file> --repo <repo> --signer-workflow
    <repo>/<workflow-path> --deny-self-hosted-runners --format json`` and
    validates the returned, cryptographically verified material:

      * certificate issuer is the GitHub Actions OIDC issuer,
      * certificate SAN is exactly this repository's workflow file+ref,
      * ``githubWorkflowRepository`` / ``sourceRepositoryURI`` are this repo,
      * ``githubWorkflowName`` / ``githubWorkflowRef`` match the current
        workflow (when recorded),
      * ``sourceRepositoryDigest`` is the current commit SHA,
      * ``runInvocationURI`` is the CURRENT workflow run id AND run attempt,
      * ``runnerEnvironment`` is github-hosted,
      * ``verifiedTimestamps`` is non-empty (transparency log witnessed),
      * the verified statement's subject digest equals the sha256 of the
        ACTUAL file bytes (artifact identity + integrity), and its predicate
        type is SLSA provenance v1.

    Per GitHub's documentation the certificate and verifiedTimestamps are
    populated from the OIDC token / transparency log and cannot be forged by
    the originating workflow; the statement predicate is NOT trusted for
    identity here.

    Returns (problems, certificate-or-None).
    """
    path = Path(file_path)
    env = env or {}
    runner = runner or _default_attestation_runner
    name = path.name

    repo = str(env.get("GITHUB_REPOSITORY") or "")
    sha = str(env.get("GITHUB_SHA") or "")
    run_id = str(env.get("GITHUB_RUN_ID") or "")
    run_attempt = str(env.get("GITHUB_RUN_ATTEMPT") or "")
    server = str(env.get("GITHUB_SERVER_URL") or "https://github.com")
    if not (repo and sha and run_id and run_attempt):
        return ([f"{name}: trusted GitHub Actions context incomplete "
                 "(need GITHUB_REPOSITORY/GITHUB_SHA/GITHUB_RUN_ID/"
                 "GITHUB_RUN_ATTEMPT) — attestation cannot be verified"], None)

    if not path.is_file():
        return ([f"{name}: attested file not found: {path}"], None)
    digest = subject_digest or sha256_file(path)

    cmd = [
        "gh", "attestation", "verify", str(path),
        "--repo", repo,
        "--signer-workflow", f"{repo}/{TRUSTED_WORKFLOW_PATH}",
        "--deny-self-hosted-runners",
        "--format", "json",
    ]
    rc, out, err = runner(cmd, dict(env))
    if rc != 0:
        return ([f"{name}: GitHub attestation could not be verified "
                 f"(gh attestation verify failed rc={rc}: "
                 f"{(err or out).strip()[:400]})"], None)
    try:
        results = json.loads(out)
    except Exception as exc:  # noqa: BLE001
        return ([f"{name}: unparseable gh attestation verify output: {exc}"],
                None)
    if not isinstance(results, list) or not results:
        return ([f"{name}: gh attestation verify returned no verified "
                 "attestations"], None)

    failures: list[str] = []
    for entry in results:
        problems_this = _enforce_attestation_policy(
            entry, name, env, server, repo, sha, run_id, run_attempt, digest)
        if not problems_this:
            cert = (((entry.get("verificationResult") or {})
                     .get("signature") or {}).get("certificate") or {})
            return [], cert
        failures.extend(problems_this)
    # No verified attestation satisfied the policy — report every reason.
    return failures, None


def _enforce_attestation_policy(entry, name, env, server, repo, sha,
                                run_id, run_attempt, digest) -> list[str]:
    problems: list[str] = []
    if not isinstance(entry, dict):
        return [f"{name}: malformed attestation verification entry"]
    vr = entry.get("verificationResult") or {}
    cert = (vr.get("signature") or {}).get("certificate") or {}
    statement = vr.get("statement") or {}
    if not cert or not statement:
        return [f"{name}: attestation verification result lacks certificate/"
                "statement material"]

    def bad(msg: str) -> None:
        problems.append(f"{name}: {msg}")

    # -- certificate (populated from the GitHub OIDC token: unforgeable) ----
    if str(cert.get("issuer") or "") != ATTESTATION_OIDC_ISSUER:
        bad(f"certificate issuer {cert.get('issuer')!r} is not the GitHub "
            "Actions OIDC issuer")
    san = str(cert.get("subjectAlternativeName") or "")
    if not (san.startswith(f"{server}/{repo}/") and
            f"/{TRUSTED_WORKFLOW_PATH}@" in san):
        bad(f"signer workflow identity {san!r} is not "
            f"{server}/{repo}/{TRUSTED_WORKFLOW_PATH}@<ref>")
    if str(cert.get("githubWorkflowRepository") or "") != repo:
        bad(f"certificate repository {cert.get('githubWorkflowRepository')!r} "
            f"is not {repo!r}")
    src_uri = str(cert.get("sourceRepositoryURI") or "").rstrip("/")
    if src_uri != f"{server}/{repo}":
        bad(f"certificate source repository {cert.get('sourceRepositoryURI')!r}"
            f" is not {server}/{repo}")
    wf_name = str(env.get("GITHUB_WORKFLOW") or "")
    if wf_name and str(cert.get("githubWorkflowName") or "") != wf_name:
        bad(f"certificate workflow name {cert.get('githubWorkflowName')!r} "
            f"is not the current workflow {wf_name!r}")
    wf_ref = str(env.get("GITHUB_REF") or "")
    if wf_ref and str(cert.get("githubWorkflowRef") or "") != wf_ref:
        bad(f"certificate workflow ref {cert.get('githubWorkflowRef')!r} is "
            f"not the current ref {wf_ref!r}")
    if str(cert.get("sourceRepositoryDigest") or "") != sha:
        bad(f"certificate source commit SHA "
            f"{cert.get('sourceRepositoryDigest')!r} is not the current "
            f"workflow commit {sha!r}")
    cert_run, cert_attempt = parse_run_invocation(cert.get("runInvocationURI"))
    if cert_run != run_id:
        bad(f"attested originating run id {cert.get('runInvocationURI')!r} "
            f"is not the current workflow run {run_id!r}")
    if cert_attempt != run_attempt:
        bad(f"attested originating run attempt "
            f"{cert.get('runInvocationURI')!r} is not the current run "
            f"attempt {run_attempt!r}")
    if str(cert.get("runnerEnvironment") or "") != "github-hosted":
        bad(f"certificate runner environment "
            f"{cert.get('runnerEnvironment')!r} is not github-hosted")

    # -- transparency log witness (unforgeable) ------------------------------
    if not (vr.get("verifiedTimestamps") or []):
        bad("attestation has no verified transparency-log timestamps")

    # -- subject: artifact identity + integrity ------------------------------
    if str(statement.get("predicateType") or "") != SLSA_PREDICATE_TYPE:
        bad(f"attestation predicate type {statement.get('predicateType')!r} "
            f"is not {SLSA_PREDICATE_TYPE!r}")
    subjects = statement.get("subject") or []
    digests = set()
    for subj in subjects:
        if isinstance(subj, dict):
            d = subj.get("digest") or {}
            if d.get("sha256"):
                digests.add(str(d["sha256"]))
    if digest not in digests:
        bad("attested subject digest does not match the sha256 of the actual "
            "file bytes (artifact substituted or modified)")

    # -- predicate: consistency only (GitHub docs: workflow-controllable) ----
    predicate = statement.get("predicate") or {}
    ext_wf = (((predicate.get("buildDefinition") or {})
               .get("externalParameters") or {}).get("workflow") or {})
    wf_path = str(ext_wf.get("path") or "")
    if wf_path and wf_path != TRUSTED_WORKFLOW_PATH:
        bad(f"attested predicate workflow path {wf_path!r} is not "
            f"{TRUSTED_WORKFLOW_PATH!r}")
    return problems


# ---- trusted GitHub Actions run metadata (server-side, not self-reported) --

def fetch_run_metadata(env, *, fetcher=None) -> tuple[dict[str, Any] | None,
                                                       str | None]:
    """Fetch the trusted server-side metadata of the CURRENT workflow run.

    Uses the GitHub REST API with the workflow's own GITHUB_TOKEN:
      * jobs of this run AND attempt — server-recorded job names and the
        ACTUAL runner labels (ubuntu-latest/windows-latest/macos-latest);
      * artifacts of this run — server-recorded artifact names and their
        workflow_run (id, head_sha).

    Returns (metadata, problem). None metadata means the trusted metadata
    could not be fetched — provenance cannot be verified.
    """
    env = env or {}
    fetcher = fetcher or _default_api_fetcher
    api = str(env.get("GITHUB_API_URL") or "https://api.github.com").rstrip("/")
    repo = str(env.get("GITHUB_REPOSITORY") or "")
    run_id = str(env.get("GITHUB_RUN_ID") or "")
    run_attempt = str(env.get("GITHUB_RUN_ATTEMPT") or "")
    token = str(env.get("GITHUB_TOKEN") or "")
    if not (repo and run_id and run_attempt):
        return None, ("trusted run metadata unavailable: workflow context "
                      "incomplete")
    if not token:
        return None, ("trusted run metadata unavailable: GITHUB_TOKEN is not "
                      "set in this process — the GitHub API cannot be queried")
    base = f"{api}/repos/{repo}/actions/runs/{run_id}"
    status, body = fetcher(
        f"{base}/attempts/{run_attempt}/jobs?per_page=100", token)
    if status != 200:
        return None, (f"trusted run metadata unavailable: jobs API returned "
                      f"HTTP {status}: {body[:200]}")
    try:
        jobs = (json.loads(body) or {}).get("jobs") or []
    except Exception as exc:  # noqa: BLE001
        return None, f"unparseable jobs API response: {exc}"
    status, body = fetcher(f"{base}/artifacts?per_page=100", token)
    if status != 200:
        return None, (f"trusted run metadata unavailable: artifacts API "
                      f"returned HTTP {status}: {body[:200]}")
    try:
        artifacts = (json.loads(body) or {}).get("artifacts") or []
    except Exception as exc:  # noqa: BLE001
        return None, f"unparseable artifacts API response: {exc}"
    return {"jobs": jobs, "artifacts": artifacts,
            "run_id": run_id, "run_attempt": run_attempt}, None


def _pull_request_head_sha(env) -> str:
    """PR head SHA from the trusted Actions event payload, or "".

    On pull_request runs GITHUB_SHA is GitHub's temporary merge commit,
    while the artifacts API records workflow_run.head_sha as the PR head.
    The event payload (written by the runner and pointed to by
    GITHUB_EVENT_PATH) is the trusted source proving that relationship;
    anything missing or unparseable fails closed to "" (no extra accepted
    SHA).
    """
    event_path = str((env or {}).get("GITHUB_EVENT_PATH") or "")
    if not event_path:
        return ""
    try:
        payload = json.loads(Path(event_path).read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001 - a malformed payload accepts nothing
        return ""
    if not isinstance(payload, dict):
        return ""
    pull_request = payload.get("pull_request")
    head = pull_request.get("head") if isinstance(pull_request, dict) else None
    sha = head.get("sha") if isinstance(head, dict) else None
    return str(sha) if sha else ""


def verify_trusted_run_metadata(label: str, env, metadata: dict[str, Any],
                                ) -> list[str]:
    """Bind the platform evidence to its ACTUAL matrix job via server-side
    run metadata (never via self-reported artifact fields).

    Every identity check FAILS CLOSED: a missing or empty workflow_run, run
    id, commit SHA, job run id or job run attempt is itself a verification
    failure — absence of identity evidence is never accepted as a match,
    and ambiguous (duplicate) job or artifact records are rejected.
    """
    problems: list[str] = []
    env = env or {}
    sha = str(env.get("GITHUB_SHA") or "")
    run_id = str(env.get("GITHUB_RUN_ID") or "")
    run_attempt = str(env.get("GITHUB_RUN_ATTEMPT") or "")
    # On pull_request runs the artifacts API reports the PR head SHA while
    # GITHUB_SHA is the merge commit; accept either, and only either, when
    # the trusted event payload proves the PR relationship.
    pr_head_sha = _pull_request_head_sha(env)
    accepted_shas = {s for s in (sha, pr_head_sha) if s}

    want_job = expected_job_name(label)
    want_label = PLATFORM_RUNNER_LABELS[label]

    # 0. The trusted execution context itself must carry complete identity —
    #    missing context values fail closed, they never match "by default".
    if not run_id:
        problems.append(
            "trusted run metadata: current workflow run id (GITHUB_RUN_ID) "
            "is missing from the trusted execution context — identity "
            "evidence incomplete (fail closed)")
    if not run_attempt:
        problems.append(
            "trusted run metadata: current workflow run attempt "
            "(GITHUB_RUN_ATTEMPT) is missing from the trusted execution "
            "context — identity evidence incomplete (fail closed)")
    if not sha:
        problems.append(
            "trusted run metadata: current commit SHA (GITHUB_SHA) is "
            "missing from the trusted execution context — identity "
            "evidence incomplete (fail closed)")

    # 1. Exactly one actual platform matrix job of THIS run AND attempt must
    #    exist, must have succeeded, GitHub must record its runner label, and
    #    the job must carry matching run id AND run attempt identity.
    matches = [j for j in metadata.get("jobs", [])
               if str(j.get("name") or "") == want_job]
    if not matches:
        problems.append(
            f"trusted run metadata: no job named {want_job!r} exists in run "
            f"{run_id} attempt {metadata.get('run_attempt')} — the {label} "
            "platform matrix job did not run in this workflow run")
    elif len(matches) > 1:
        problems.append(
            f"trusted run metadata: {len(matches)} jobs named {want_job!r} "
            f"exist in run {run_id} — exactly one actual {label} platform "
            "matrix job is required (ambiguous identity evidence, fail "
            "closed)")
    else:
        job = matches[0]
        if str(job.get("conclusion") or "") != "success":
            problems.append(
                f"trusted run metadata: the actual {label} matrix job "
                f"{want_job!r} concluded {job.get('conclusion')!r}, not "
                "'success'")
        labels = [str(x) for x in (job.get("labels") or [])]
        if want_label not in labels:
            problems.append(
                f"trusted run metadata: the actual {label} matrix job "
                f"{want_job!r} ran on labels {labels!r} — GitHub does not "
                f"record the {want_label!r} runner label for it")
        # The job's own run identity must be PRESENT and must match — a
        # missing value is never substituted by the current run id.
        job_run_id = job.get("run_id")
        if job_run_id is None or str(job_run_id) == "":
            problems.append(
                f"trusted run metadata: the actual {label} matrix job "
                f"{want_job!r} carries no run id — its workflow run "
                "identity cannot be established (fail closed)")
        elif run_id and str(job_run_id) != run_id:
            problems.append(
                f"trusted run metadata: the {label} matrix job belongs to "
                f"run {job_run_id!r}, not the current run {run_id!r}")
        job_run_attempt = job.get("run_attempt")
        if job_run_attempt is None or str(job_run_attempt) == "":
            problems.append(
                f"trusted run metadata: the actual {label} matrix job "
                f"{want_job!r} carries no run attempt — its workflow run "
                "attempt identity cannot be established (fail closed)")
        elif run_attempt and str(job_run_attempt) != run_attempt:
            problems.append(
                f"trusted run metadata: the {label} matrix job belongs to "
                f"run attempt {job_run_attempt!r}, not the current attempt "
                f"{run_attempt!r}")

    # 2. Exactly one server-recorded artifact of the platform upload must
    #    exist in this run; its workflow_run.id must match the current run
    #    id, and workflow_run.head_sha must be PRESENT (never empty) and
    #    match an expected source commit: GITHUB_SHA, or - on pull_request
    #    runs, where the artifacts API reports the PR head SHA while
    #    GITHUB_SHA is the merge commit - the head SHA proven by the
    #    trusted event payload.
    want_artifact = f"platform-{want_label}"
    arts = [a for a in metadata.get("artifacts", [])
            if str(a.get("name") or "") == want_artifact]
    if not arts:
        problems.append(
            f"trusted run metadata: no server-recorded artifact named "
            f"{want_artifact!r} exists in run {run_id}")
    elif len(arts) > 1:
        problems.append(
            f"trusted run metadata: {len(arts)} server-recorded artifacts "
            f"named {want_artifact!r} exist in run {run_id} — exactly one "
            "matching platform artifact is required (ambiguous artifact "
            "identity, fail closed)")
    else:
        wf_run = arts[0].get("workflow_run")
        if not isinstance(wf_run, dict) or not wf_run:
            problems.append(
                f"trusted run metadata: artifact {want_artifact!r} carries "
                "no workflow_run object — its originating workflow run "
                "cannot be established (fail closed)")
        else:
            wf_id = wf_run.get("id")
            if wf_id is None or str(wf_id) == "":
                problems.append(
                    f"trusted run metadata: artifact {want_artifact!r} has "
                    "a missing or empty workflow_run.id — its originating "
                    "workflow run cannot be established (fail closed)")
            elif run_id and str(wf_id) != run_id:
                problems.append(
                    f"trusted run metadata: artifact {want_artifact!r} "
                    f"belongs to workflow run {wf_id!r}, not the current "
                    f"run {run_id!r}")
            head_sha = str(wf_run.get("head_sha") or "")
            if not head_sha:
                problems.append(
                    f"trusted run metadata: artifact {want_artifact!r} has "
                    "a missing or empty workflow_run.head_sha — its source "
                    "commit cannot be established (fail closed)")
            elif sha and head_sha not in accepted_shas:
                extra = (f" or the pull-request head {pr_head_sha!r}"
                         if pr_head_sha and pr_head_sha != sha else "")
                problems.append(
                    f"trusted run metadata: artifact {want_artifact!r} was "
                    f"built for commit {head_sha!r}, not the current commit "
                    f"{sha!r}{extra}")
    return problems


# ---- full authentication of one platform artifact --------------------------

def authenticate_artifact_origin(label: str, artifact_path, env, *,
                                 attestation_runner=None,
                                 api_fetcher=None) -> list[str]:
    """Authenticate the ORIGIN of one platform artifact.

    Full chain (every link must hold; any failure is a rejection):
      1. GitHub-signed attestation of the artifact file — certificate proves
         the originating run id + attempt, repository, source commit SHA,
         workflow identity and file, github-hosted runner; the subject
         digest proves artifact identity and integrity.
      2. The attested origin record written by the producing job (same run,
         commit, workflow; must name the platform matrix job — the aggregate
         job is explicitly rejected — and the platform's runner OS).
      3. Trusted server-side run metadata: the platform's actual matrix job
         (name + GitHub-recorded runner label) succeeded in this run/attempt,
         and the server-recorded platform artifact exists in this run.

    Returns a list of problems (empty = origin authenticated). A self-reported
    job_id or runner OS inside the artifact JSON is never accepted as proof.
    """
    problems: list[str] = []
    env = env or {}
    artifact_path = Path(artifact_path)
    env = dict(env)
    env.setdefault("GITHUB_TOKEN", env.get("GH_TOKEN", ""))

    if label not in PLATFORM_RUNNER_LABELS:
        return [f"{artifact_path.name}: unknown platform label {label!r}"]
    run_id = str(env.get("GITHUB_RUN_ID") or "")
    run_attempt = str(env.get("GITHUB_RUN_ATTEMPT") or "")
    sha = str(env.get("GITHUB_SHA") or "")

    # -- 1. attestation of the platform artifact itself ---------------------
    p, _cert = verify_attestation(artifact_path, env,
                                  runner=attestation_runner)
    problems.extend(p)

    # -- 2. attested origin record of the producing job ----------------------
    opath = origin_record_path(artifact_path)
    if not opath.is_file():
        problems.append(
            f"{artifact_path.name}: attested origin record {opath.name} is "
            "missing — the originating job identity cannot be authenticated")
        origin = None
    else:
        p, _ocert = verify_attestation(opath, env, runner=attestation_runner)
        problems.extend(p)
        try:
            origin = json.loads(opath.read_text(encoding="utf-8"))
        except Exception as exc:  # noqa: BLE001
            origin = None
            problems.append(f"{opath.name}: unparseable origin record: {exc}")
    if isinstance(origin, dict):
        want_os = RUNNER_OS_VALUES[label]
        origin_problems: list[str] = []

        def bad(msg: str) -> None:
            origin_problems.append(f"{opath.name}: {msg}")

        if str(origin.get("run_id") or "") != run_id:
            bad(f"origin record run id {origin.get('run_id')!r} is not the "
                f"current workflow run {run_id!r}")
        if str(origin.get("run_attempt") or "") != run_attempt:
            bad(f"origin record run attempt {origin.get('run_attempt')!r} "
                f"is not the current run attempt {run_attempt!r}")
        if str(origin.get("commit_sha") or "") != sha:
            bad(f"origin record commit {origin.get('commit_sha')!r} is not "
                f"the current commit {sha!r}")
        if str(origin.get("repository") or "") != str(
                env.get("GITHUB_REPOSITORY") or ""):
            bad(f"origin record repository {origin.get('repository')!r} is "
                "not the current repository")
        if str(origin.get("workflow") or "") != str(
                env.get("GITHUB_WORKFLOW") or ""):
            bad(f"origin record workflow {origin.get('workflow')!r} is not "
                "the current workflow")
        job = str(origin.get("job_id") or "")
        if job == AGGREGATE_JOB_ID:
            bad(f"origin record was produced by the aggregate job "
                f"{AGGREGATE_JOB_ID!r} — an aggregate-job artifact cannot "
                f"impersonate the {label} platform matrix job")
        elif job != MATRIX_JOB_ID:
            bad(f"origin record job identity {job!r} is not the platform "
                f"matrix job {MATRIX_JOB_ID!r}")
        ros = str(origin.get("runner_os") or "")
        if ros != want_os:
            bad(f"origin record runner OS {ros!r} is not {want_os!r} — "
                f"{label} evidence must originate from the actual {label} "
                "matrix job")
        problems.extend(origin_problems)

    # -- 3. trusted server-side run metadata ---------------------------------
    metadata, meta_problem = fetch_run_metadata(env, fetcher=api_fetcher)
    if metadata is None:
        problems.append(f"{artifact_path.name}: {meta_problem}")
    else:
        problems.extend(
            f"{artifact_path.name}: {x}"
            for x in verify_trusted_run_metadata(label, env, metadata))
    return problems
