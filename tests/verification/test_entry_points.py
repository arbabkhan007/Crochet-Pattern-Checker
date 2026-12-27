"""Cross-entry-point integration tests (spec section 10, P0(b)).

Every wired production entry point must resolve identical extracted pattern
content to an identical normalized trace and verdict. These tests prove that the
canonical engine is the single authority for the in-process API, the process-
isolated engine worker, and the strict CLI gate -- no entry point independently
decides a stitch-count verdict.

Unwired paths (PDF text-extraction, web/HTTP batch, visualizer export) are NOT
claimed here; they are reported as not-wired by the unification report and would
make the full cross-platform gate INCOMPLETE until connected.
"""

from __future__ import annotations

import hashlib
import http.server
import json
import os
import re
import shutil
import socketserver
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

import pytest

from crochet_checker.verification.engine import verify_text
from crochet_checker.verification.timeout import run_isolated_engine

REPO = Path(__file__).resolve().parents[2]
CORPUS = str(REPO / "tests" / "verification" / "fixtures")

# ---------------------------------------------------------------------------
# Test harness for GitHub-supported origin authentication (defect fix).
#
# The production gate authenticates platform artifacts with (1) `gh
# attestation verify` and (2) the GitHub REST run metadata API. Both external
# services are simulated here so the REAL authentication code path runs in
# the CLI subprocess:
#   * a fake `gh` executable on PATH returns a schema-accurate verified
#     attestation built from the CURRENT file bytes and the runner env;
#   * a local HTTP server stands in for the GitHub Actions jobs/artifacts API.
# GitHub-side attestation signing/verification did not occur in this sandbox;
# the validation logic itself is exercised end to end.
# ---------------------------------------------------------------------------

_HEAD_SHA = subprocess.run(["git", "rev-parse", "HEAD"], cwd=str(REPO),
                           capture_output=True, text=True).stdout.strip()

_FAKE_GH_DIR = Path(tempfile.mkdtemp(prefix="fakegh-"))
_FAKE_GH = _FAKE_GH_DIR / "gh"
_FAKE_GH.write_text(
    "#!/usr/bin/env python3\n"
    "import hashlib, json, os, sys\n"
    "args = sys.argv[1:]\n"
    "if len(args) < 4 or args[0] != 'attestation' or args[1] != 'verify':\n"
    "    sys.stderr.write('fake gh: unsupported invocation\\n')\n"
    "    sys.exit(2)\n"
    "path = args[2]\n"
    "env = os.environ\n"
    "server = env.get('GITHUB_SERVER_URL', 'https://github.com')\n"
    "repo = env.get('GITHUB_REPOSITORY', '')\n"
    "ref = env.get('GITHUB_REF', 'refs/heads/main')\n"
    "run_id = env.get('GITHUB_RUN_ID', '')\n"
    "attempt = env.get('GITHUB_RUN_ATTEMPT', '1')\n"
    "h = hashlib.sha256()\n"
    "with open(path, 'rb') as fh:\n"
    "    h.update(fh.read())\n"
    "cert = {\n"
    "    'subjectAlternativeName': f'{server}/{repo}/.github/workflows/tests.yml@{ref}',\n"
    "    'issuer': 'https://token.actions.githubusercontent.com',\n"
    "    'githubWorkflowName': env.get('GITHUB_WORKFLOW', ''),\n"
    "    'githubWorkflowRepository': repo,\n"
    "    'githubWorkflowRef': ref,\n"
    "    'sourceRepositoryURI': f'{server}/{repo}',\n"
    "    'sourceRepositoryDigest': env.get('GITHUB_SHA', ''),\n"
    "    'runnerEnvironment': 'github-hosted',\n"
    "    'runInvocationURI': f'{server}/{repo}/actions/runs/{run_id}/attempts/{attempt}',\n"
    "}\n"
    "payload = [{\n"
    "    'attestation': {'mediaType': 'application/vnd.dev.sigstore.bundle.v0.3+json'},\n"
    "    'verificationResult': {\n"
    "        'signature': {'certificate': cert},\n"
    "        'verifiedTimestamps': [{'type': 'tlog', 'timestamp': '2026-01-01T00:00:00Z'}],\n"
    "        'statement': {\n"
    "            '_type': 'https://in-toto.io/statement/v1',\n"
    "            'subject': [{'name': os.path.basename(path), 'digest': {'sha256': h.hexdigest()}}],\n"
    "            'predicateType': 'https://slsa.dev/provenance/v1',\n"
    "            'predicate': {\n"
    "                'buildDefinition': {\n"
    "                    'buildType': 'https://actions.github.io/buildtypes/workflow/v1',\n"
    "                    'externalParameters': {'workflow': {\n"
    "                        'path': '.github/workflows/tests.yml',\n"
    "                        'ref': ref, 'repository': f'{server}/{repo}'}}},\n"
    "                'runDetails': {'metadata': {'invocationId': f'{server}/{repo}/actions/runs/{run_id}/attempts/{attempt}'}},\n"
    "            },\n"
    "        },\n"
    "    },\n"
    "}]\n"
    "print(json.dumps(payload))\n")
_FAKE_GH.chmod(0o755)


class _FakeActionsAPI(http.server.BaseHTTPRequestHandler):
    """Stands in for the GitHub Actions jobs/artifacts REST endpoints."""

    def log_message(self, *a):  # silence
        pass

    def _send(self, obj):
        body = json.dumps(obj).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        m = re.search(r"/repos/([^/]+)/([^/]+)/actions/runs/(\d+)/attempts/(\d+)/jobs",
                      self.path)
        if m:
            run_id = int(m.group(3))
            run_attempt = int(m.group(4))
            jobs = []
            for i, (_label, runner) in enumerate((("linux", "ubuntu-latest"),
                                                 ("windows", "windows-latest"),
                                                 ("macos", "macos-latest"))):
                jobs.append({"id": 100 + i,
                             "name": f"Machine verification gate ({runner})",
                             "status": "completed", "conclusion": "success",
                             "labels": [runner], "run_id": run_id,
                             "run_attempt": run_attempt})
            self._send({"total_count": len(jobs), "jobs": jobs})
            return
        m = re.search(r"/repos/([^/]+)/([^/]+)/actions/runs/(\d+)/artifacts",
                      self.path)
        if m:
            run_id = int(m.group(3))
            arts = []
            for i, (_label, runner) in enumerate((("linux", "ubuntu-latest"),
                                                 ("windows", "windows-latest"),
                                                 ("macos", "macos-latest"))):
                arts.append({"id": 200 + i, "name": f"platform-{runner}",
                             "workflow_run": {"id": run_id,
                                              "head_sha": _HEAD_SHA}})
            self._send({"total_count": len(arts), "artifacts": arts})
            return
        self.send_response(404)
        self.end_headers()


class _Server(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True


_API_SERVER = _Server(("127.0.0.1", 0), _FakeActionsAPI)
_API_PORT = _API_SERVER.server_address[1]
threading.Thread(target=_API_SERVER.serve_forever, daemon=True).start()

SAMPLES = [
    "R1: mr 6\nR2: sc *6",
    "R1: mr 8\nR2: inc *8",
    "R1: mr 6\nR2: dec *3",
    "R1: mr 6\nR2: sc *5 ch",
    "R1: mr 6\nR2: frobnicate 3",   # unsupported op -> UNSUPPORTED at every entry point
]


def _api_result(text):
    tr = verify_text(text, pid="ep")
    return tr.status, tr.ending_count


_ISO_CACHE = {}


def _isolated_result(text):
    if text in _ISO_CACHE:
        return _ISO_CACHE[text]
    res = run_isolated_engine(text, exec_timeout=10.0, spawn=True)
    assert res.status == "SUCCESS", res.status
    # res.verdict is the canonical engine verdict produced inside the isolated worker;
    # res.payload is the ending count. Both must match the in-process API.
    _ISO_CACHE[text] = (res.verdict, res.payload)
    return _ISO_CACHE[text]


@pytest.mark.parametrize("text", SAMPLES)
def test_api_and_isolated_agree(text):
    api_status, api_ending = _api_result(text)
    iso_status, iso_ending = _isolated_result(text)
    assert api_status == iso_status, (api_status, iso_status)
    assert api_ending == iso_ending, (api_ending, iso_ending)


@pytest.mark.parametrize("text", SAMPLES)
def test_unsupported_op_not_passing_at_any_entry_point(text):
    api_status, _ = _api_result(text)
    iso_status, _ = _isolated_result(text)
    if "frobnicate" in text:
        assert api_status == "UNSUPPORTED"
        assert iso_status == "UNSUPPORTED"
    else:
        assert api_status == "VERIFIED_PASS"
        assert iso_status == "VERIFIED_PASS"


_GATE_OUT = Path(tempfile.mkdtemp(prefix="gate-out-"))
_SELF_PLATFORM = {}


def _run_gate(extra_args, out_dir=None):
    return subprocess.run(
        [sys.executable, "-m", "crochet_pattern_checker.verify", "--strict",
         "--corpus", CORPUS, *extra_args, "--out",
         str(out_dir or _GATE_OUT)],
        cwd=str(REPO), capture_output=True, text=True,
        env={**os.environ, "PYTHONPATH": str(REPO / "src")},
    )


def _self_platform_proc():
    """Run the self-platform gate once; snapshot its reports for later tests."""
    if "proc" not in _SELF_PLATFORM:
        proc = _run_gate(["--self-platform"])
        snapshot = Path(tempfile.mkdtemp(prefix="gate-snapshot-"))
        for name in ("verification.json",):
            src = _GATE_OUT / name
            if src.exists():
                shutil.copy2(src, snapshot / name)
        for md in _GATE_OUT.glob("ENGINE_*.md"):
            shutil.copy2(md, snapshot / md.name)
        _SELF_PLATFORM["proc"] = proc
        _SELF_PLATFORM["snapshot"] = snapshot
    return _SELF_PLATFORM["proc"]


def test_strict_cli_self_platform_reports_own_pass_release_incomplete():
    """A single matrix node run with --self-platform exits 0 only when ITS OWN
    platform passes — but the release-level verdict is INCOMPLETE (sibling
    platforms were not executed here). A local self-platform PASS must never be
    presented as a global cross-platform release PASS."""
    proc = _self_platform_proc()
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "VERDICT: MACHINE_VERIFICATION_INCOMPLETE" in proc.stdout, proc.stdout
    assert "linux=VERIFIED_PASS" in proc.stdout, proc.stdout
    assert "never presented as a global cross-platform release PASS" in proc.stdout, \
        proc.stdout
    assert "MACHINE_VERIFIED_PASS" not in proc.stdout.split("\n")[0], proc.stdout
    # the platform artifact must be written for the aggregation job to consume
    art = _GATE_OUT / "artifacts"
    assert (art / "platform-linux.json").exists(), list(art.glob("*.json"))
    # artifact carries the authentic-evidence schema
    doc = json.loads((art / "platform-linux.json").read_text())
    assert doc["schema_version"] == 2
    for key in ("detected_os", "execution_context", "runner", "ci",
                "source_revision", "engine_version", "axiom_version",
                "fixture_corpus_hash", "test_results", "platform_verdict",
                "generated_at"):
        assert key in doc, f"artifact missing {key}"
    assert doc["detected_os"]["system"].lower() == "linux"


def test_strict_cli_default_is_incomplete_without_siblings():
    """Without sibling artifacts (or --self-platform), the default run cannot assert
    a full cross-platform matrix, so it returns MACHINE_VERIFICATION_INCOMPLETE and a
    non-zero exit. Missing platforms must NOT be silently passed."""
    proc = _run_gate([])
    assert proc.returncode != 0, proc.stdout + proc.stderr
    assert "MACHINE_VERIFICATION_INCOMPLETE" in proc.stdout, proc.stdout


def _ci_env(run_id="777001", job="machine-verification"):
    """Environment of a genuine GitHub Actions job — used only to build
    authentic-shaped test artifacts; the values are recorded by the gate
    itself, never faked inside the artifact. The GITHUB_* fields are the
    runner-provided trusted execution context origin authentication is
    anchored to (fake `gh` on PATH + local Actions API server — see the
    harness above)."""
    return {**os.environ, "PYTHONPATH": str(REPO / "src"),
            "PATH": str(_FAKE_GH_DIR) + os.pathsep + os.environ.get("PATH", ""),
            "CI": "true", "GITHUB_ACTIONS": "true",
            "GITHUB_RUN_ID": run_id, "GITHUB_RUN_ATTEMPT": "1",
            "GITHUB_JOB": job,
            "GITHUB_WORKFLOW": "Tests",
            "GITHUB_WORKFLOW_REF": ("arbabkhan007/Crochet-Pattern-Checker/"
                                   ".github/workflows/tests.yml@refs/heads/main"),
            "GITHUB_REPOSITORY": "arbabkhan007/Crochet-Pattern-Checker",
            "GITHUB_SHA": _head_sha(),
            "GITHUB_REF": "refs/heads/main",
            "GITHUB_SERVER_URL": "https://github.com",
            "GITHUB_API_URL": f"http://127.0.0.1:{_API_PORT}",
            "GITHUB_TOKEN": "test-token",
            "RUNNER_NAME": "test-runner",
            # Neutralize any RUNNER_OS leaked from a real GitHub Actions
            # runner hosting this test process: the shared env carries no
            # platform identity; each matrix leg sets its own below.
            "RUNNER_OS": ""}


def _head_sha() -> str:
    out = subprocess.run(["git", "rev-parse", "HEAD"], cwd=str(REPO),
                         capture_output=True, text=True, timeout=10)
    return out.stdout.strip() or ("0" * 39 + "1")


def _run_gate_env(extra_args, env, out_dir=None):
    return subprocess.run(
        [sys.executable, "-m", "crochet_pattern_checker.verify", "--strict",
         "--corpus", CORPUS, *extra_args, "--out",
         str(out_dir or _GATE_OUT)],
        cwd=str(REPO), capture_output=True, text=True, env=env,
    )


_CI_BASE_DOC = None


def _ci_base_artifact():
    """Produce a CI-context linux artifact through the real gate (once)."""
    global _CI_BASE_DOC
    if _CI_BASE_DOC is not None:
        return _CI_BASE_DOC
    proc = _run_gate_env(["--self-platform"], _ci_env())
    assert proc.returncode == 0, proc.stdout + proc.stderr
    base = _GATE_OUT / "artifacts" / "platform-linux.json"
    doc = json.loads(base.read_text())
    assert doc["execution_context"] == "ci", doc["execution_context"]
    assert doc["ci"]["run_id"], doc["ci"]
    _CI_BASE_DOC = doc
    return doc


def _write_leg_artifacts(art_dir, base_doc, run_id="777001"):
    """Simulate the three matrix legs: same run/commit/corpus, each leg's own
    platform label + runtime-detected OS (exactly what each real OS job
    records) — including each leg's attested origin record, built from THAT
    leg's own runner env (GITHUB_JOB=machine-verification + RUNNER_OS)."""
    from crochet_checker.verification.provenance import build_origin_record
    art_dir.mkdir(parents=True, exist_ok=True)
    systems = {"linux": "Linux", "windows": "Windows", "macos": "Darwin"}
    runner_os = {"linux": "Linux", "windows": "Windows", "macos": "macOS"}
    base_env = _ci_env(run_id=run_id, job="machine-verification")
    for plat, sysname in systems.items():
        d = json.loads(json.dumps(base_doc))
        d["platform"] = plat
        d["detected_os"]["system"] = sysname
        d["ci"]["run_id"] = run_id
        # GITHUB_JOB is the YAML job id for every matrix leg — exactly what
        # each real OS job of this workflow records.
        d["ci"]["job_id"] = "machine-verification"
        # Each leg's own recorded runner OS — exactly what the real matrix
        # job of this platform writes (never the host runner's value).
        d.setdefault("runner", {})["os"] = runner_os[plat]
        (art_dir / f"platform-{plat}.json").write_text(json.dumps(d))
        # The leg's own attested origin record (runner-provided env).
        leg_env = dict(base_env)
        leg_env["GITHUB_JOB"] = "machine-verification"
        leg_env["RUNNER_OS"] = runner_os[plat]
        (art_dir / f"origin-{plat}.json").write_text(
            json.dumps(build_origin_record(leg_env)))


def test_strict_cli_aggregate_pass_requires_consistent_ci_artifacts(tmp_path):
    """The aggregation run reads ACTUAL platform artifacts. Three valid,
    consistent CI-context artifacts (one per OS, same run/commit/corpus) yield
    MACHINE_VERIFIED_PASS; a commit mismatch or a stale/mixed run id yields
    FAIL; LOCAL-context clones are never accepted as global evidence."""
    base_doc = _ci_base_artifact()
    art_dir = tmp_path / "artifacts"
    _write_leg_artifacts(art_dir, base_doc)

    # The aggregate job runs inside CI too (real workflow: same run id) and
    # writes its OWN artifact to a separate directory (exactly like the real
    # aggregate job) so it can never overwrite or impersonate a matrix leg.
    agg_env = _ci_env(run_id="777001", job="machine-verification-aggregate")
    own_out = str(tmp_path / "aggregate-out")
    agg_out = str(tmp_path / "agg-reports")
    proc = _run_gate_env(["--artifacts-dir", str(art_dir),
                          "--own-artifact-dir", own_out], agg_env,
                         out_dir=agg_out)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "MACHINE_VERIFIED_PASS" in proc.stdout, proc.stdout

    # Break commit consistency -> FAIL (invalid evidence, not silent drop).
    bad = json.loads((art_dir / "platform-windows.json").read_text())
    bad["source_revision"] = "0000000000000000000000000000000000000000"
    (art_dir / "platform-windows.json").write_text(json.dumps(bad))
    proc2 = _run_gate_env(["--artifacts-dir", str(art_dir),
                             "--own-artifact-dir", own_out], agg_env,
                            out_dir=agg_out)
    assert proc2.returncode != 0, proc2.stdout + proc2.stderr
    assert "MACHINE_VERIFIED_FAIL" in proc2.stdout, proc2.stdout

    # Restore, then mix in a stale artifact from ANOTHER CI run -> FAIL.
    _write_leg_artifacts(art_dir, base_doc)
    stale = json.loads((art_dir / "platform-macos.json").read_text())
    stale["ci"]["run_id"] = "111222"  # older run -> stale evidence
    (art_dir / "platform-macos.json").write_text(json.dumps(stale))
    proc3 = _run_gate_env(["--artifacts-dir", str(art_dir),
                             "--own-artifact-dir", own_out], agg_env,
                            out_dir=agg_out)
    assert proc3.returncode != 0, proc3.stdout + proc3.stderr
    assert "MACHINE_VERIFIED_FAIL" in proc3.stdout, proc3.stdout

    # LOCAL-context artifacts (no CI run id) are never global evidence.
    _write_leg_artifacts(art_dir, base_doc)
    for plat in ("linux", "windows", "macos"):
        d = json.loads((art_dir / f"platform-{plat}.json").read_text())
        d["execution_context"] = "local"
        d["ci"] = {"run_id": "", "job_id": "", "workflow": "", "run_attempt": ""}
        (art_dir / f"platform-{plat}.json").write_text(json.dumps(d))
    proc4 = _run_gate_env(["--artifacts-dir", str(art_dir),
                             "--own-artifact-dir", own_out], agg_env,
                            out_dir=agg_out)
    assert proc4.returncode != 0, proc4.stdout + proc4.stderr
    assert "MACHINE_VERIFIED_FAIL" in proc4.stdout, proc4.stdout


def test_final_verdict_present_in_every_report():
    """Every generated report must contain the actual final verdict (no report may
    omit it), and the JSON verdict must equal the Markdown final report verdict.
    A local self-platform run's release verdict is INCOMPLETE and every report
    must say so — none may claim MACHINE_VERIFIED_PASS."""
    _self_platform_proc()
    out = _SELF_PLATFORM["snapshot"]
    md_reports = sorted(out.glob("ENGINE_*.md"))
    assert md_reports, "no markdown reports generated"
    for md in md_reports:
        text = md.read_text()
        assert "Verdict: **MACHINE_VERIFICATION_INCOMPLETE**" in text, \
            f"missing verdict in {md.name}"
        assert "Verdict: **MACHINE_VERIFIED_PASS**" not in text, \
            f"{md.name} claims a PASS the local run never earned"
    vj = json.loads((out / "verification.json").read_text())
    assert vj["verdict"] == "MACHINE_VERIFICATION_INCOMPLETE"
    assert vj["scope"]
    final_md = (out / "ENGINE_FINAL_MACHINE_VERIFICATION_REPORT.md").read_text()
    assert vj["verdict"] in final_md, "JSON verdict not present in final markdown"
    assert vj["scope"] in final_md, "JSON scope not present in final markdown"
    # own-platform evidence is still visible and truthful
    assert "linux: VERIFIED_PASS" in final_md, final_md[:500]
