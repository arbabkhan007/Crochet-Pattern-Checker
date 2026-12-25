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

import os
import json
import subprocess
import sys
from pathlib import Path

import pytest

from crochet_checker.verification.engine import verify_text
from crochet_checker.verification.timeout import run_isolated_engine

REPO = Path(__file__).resolve().parents[2]
CORPUS = str(REPO / "tests" / "verification" / "fixtures")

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


def _isolated_result(text):
    res = run_isolated_engine(text, exec_timeout=10.0, spawn=True)
    assert res.status == "SUCCESS", res.status
    # res.verdict is the canonical engine verdict produced inside the isolated worker;
    # res.payload is the ending count. Both must match the in-process API.
    return res.verdict, res.payload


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


def _run_gate(extra_args):
    return subprocess.run(
        [sys.executable, "-m", "crochet_pattern_checker.verify", "--strict",
         "--corpus", CORPUS, *extra_args, "--out",
         str(REPO / "reports" / "engine_verification")],
        cwd=str(REPO), capture_output=True, text=True,
        env={**os.environ, "PYTHONPATH": str(REPO / "src")},
    )


def test_strict_cli_self_platform_reports_own_pass_release_incomplete():
    """A single matrix node run with --self-platform exits 0 only when ITS OWN
    platform passes — but the release-level verdict is INCOMPLETE (sibling
    platforms were not executed here). A local self-platform PASS must never be
    presented as a global cross-platform release PASS."""
    proc = _run_gate(["--self-platform"])
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "VERDICT: MACHINE_VERIFICATION_INCOMPLETE" in proc.stdout, proc.stdout
    assert "linux=VERIFIED_PASS" in proc.stdout, proc.stdout
    assert "never presented as a global cross-platform release PASS" in proc.stdout, \
        proc.stdout
    assert "MACHINE_VERIFIED_PASS" not in proc.stdout.split("\n")[0], proc.stdout
    # the platform artifact must be written for the aggregation job to consume
    art = REPO / "reports" / "engine_verification" / "artifacts"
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
    runner-provided trusted execution context provenance is anchored to."""
    return {**os.environ, "PYTHONPATH": str(REPO / "src"),
            "CI": "true", "GITHUB_ACTIONS": "true",
            "GITHUB_RUN_ID": run_id, "GITHUB_JOB": job,
            "GITHUB_WORKFLOW": "Tests",
            "GITHUB_WORKFLOW_REF": (f"arbabkhan007/Crochet-Pattern-Checker/"
                                   ".github/workflows/tests.yml@refs/heads/main"),
            "GITHUB_REPOSITORY": "arbabkhan007/Crochet-Pattern-Checker",
            "GITHUB_SHA": _head_sha(),
            "RUNNER_NAME": "test-runner"}


def _head_sha() -> str:
    out = subprocess.run(["git", "rev-parse", "HEAD"], cwd=str(REPO),
                         capture_output=True, text=True, timeout=10)
    return out.stdout.strip() or ("0" * 39 + "1")


def _run_gate_env(extra_args, env):
    return subprocess.run(
        [sys.executable, "-m", "crochet_pattern_checker.verify", "--strict",
         "--corpus", CORPUS, *extra_args, "--out",
         str(REPO / "reports" / "engine_verification")],
        cwd=str(REPO), capture_output=True, text=True, env=env,
    )


def _ci_base_artifact():
    """Produce a CI-context linux artifact through the real gate."""
    proc = _run_gate_env(["--self-platform"], _ci_env())
    assert proc.returncode == 0, proc.stdout + proc.stderr
    base = REPO / "reports" / "engine_verification" / "artifacts" / "platform-linux.json"
    doc = json.loads(base.read_text())
    assert doc["execution_context"] == "ci", doc["execution_context"]
    assert doc["ci"]["run_id"], doc["ci"]
    return doc


def _write_leg_artifacts(art_dir, base_doc, run_id="777001"):
    """Simulate the three matrix legs: same run/commit/corpus, each leg's own
    platform label + runtime-detected OS (exactly what each real OS job
    records)."""
    art_dir.mkdir(parents=True, exist_ok=True)
    systems = {"linux": "Linux", "windows": "Windows", "macos": "Darwin"}
    for plat, sysname in systems.items():
        d = json.loads(json.dumps(base_doc))
        d["platform"] = plat
        d["detected_os"]["system"] = sysname
        d["ci"]["run_id"] = run_id
        # GITHUB_JOB is the YAML job id for every matrix leg — exactly what
        # each real OS job of this workflow records.
        d["ci"]["job_id"] = "machine-verification"
        (art_dir / f"platform-{plat}.json").write_text(json.dumps(d))


def test_strict_cli_aggregate_pass_requires_consistent_ci_artifacts(tmp_path):
    """The aggregation run reads ACTUAL platform artifacts. Three valid,
    consistent CI-context artifacts (one per OS, same run/commit/corpus) yield
    MACHINE_VERIFIED_PASS; a commit mismatch or a stale/mixed run id yields
    FAIL; LOCAL-context clones are never accepted as global evidence."""
    base_doc = _ci_base_artifact()
    art_dir = tmp_path / "artifacts"
    _write_leg_artifacts(art_dir, base_doc)

    # The aggregate job runs inside CI too (real workflow: same run id).
    agg_env = _ci_env(run_id="777001", job="machine-verification-aggregate")
    proc = _run_gate_env(["--artifacts-dir", str(art_dir)], agg_env)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "MACHINE_VERIFIED_PASS" in proc.stdout, proc.stdout

    # Break commit consistency -> FAIL (invalid evidence, not silent drop).
    bad = json.loads((art_dir / "platform-windows.json").read_text())
    bad["source_revision"] = "0000000000000000000000000000000000000000"
    (art_dir / "platform-windows.json").write_text(json.dumps(bad))
    proc2 = _run_gate_env(["--artifacts-dir", str(art_dir)], agg_env)
    assert proc2.returncode != 0, proc2.stdout + proc2.stderr
    assert "MACHINE_VERIFIED_FAIL" in proc2.stdout, proc2.stdout

    # Restore, then mix in a stale artifact from ANOTHER CI run -> FAIL.
    _write_leg_artifacts(art_dir, base_doc)
    stale = json.loads((art_dir / "platform-macos.json").read_text())
    stale["ci"]["run_id"] = "111222"  # older run -> stale evidence
    (art_dir / "platform-macos.json").write_text(json.dumps(stale))
    proc3 = _run_gate_env(["--artifacts-dir", str(art_dir)], agg_env)
    assert proc3.returncode != 0, proc3.stdout + proc3.stderr
    assert "MACHINE_VERIFIED_FAIL" in proc3.stdout, proc3.stdout

    # LOCAL-context artifacts (no CI run id) are never global evidence.
    _write_leg_artifacts(art_dir, base_doc)
    for plat in ("linux", "windows", "macos"):
        d = json.loads((art_dir / f"platform-{plat}.json").read_text())
        d["execution_context"] = "local"
        d["ci"] = {"run_id": "", "job_id": "", "workflow": "", "run_attempt": ""}
        (art_dir / f"platform-{plat}.json").write_text(json.dumps(d))
    proc4 = _run_gate_env(["--artifacts-dir", str(art_dir)], agg_env)
    assert proc4.returncode != 0, proc4.stdout + proc4.stderr
    assert "MACHINE_VERIFIED_FAIL" in proc4.stdout, proc4.stdout


def test_final_verdict_present_in_every_report():
    """Every generated report must contain the actual final verdict (no report may
    omit it), and the JSON verdict must equal the Markdown final report verdict.
    A local self-platform run's release verdict is INCOMPLETE and every report
    must say so — none may claim MACHINE_VERIFIED_PASS."""
    _run_gate(["--self-platform"])
    out = REPO / "reports" / "engine_verification"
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
