"""Failure branches of the verify.py gate stages.

Fabricated VerificationRun objects drive each stage into its failure path:
missing corpus (INCOMPLETE, never PASS), axiom gate failures and
not-verified axioms, engine/reference one-sided divergence, cross-entry
mismatch (worker status / verdict / trace), production entry-point crash
and non-parity, regression accounting with synthetic fixture generation,
non-determinism, metrics over a malformed fixture and an empty operation
registry, missing release artifacts, report-writing and report-consistency
failures, a crashing corpus stage inside run_gate, and main() exit codes.

Collaborators are patched only where the divergence cannot occur naturally
(a second engine disagreeing with itself); everything else runs for real.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from crochet_checker.verification import verify as vmod
from crochet_checker.verification.fixtures import generate_fixture, save_fixture
from crochet_checker.verification.models import AXIOM_VERSION, ENGINE_VERSION
from crochet_checker.verification.scoring import Scoring
from crochet_checker.verification.verify import (
    CHECK_FAIL,
    CHECK_INCOMPLETE,
    CHECK_PASS,
    VerificationRun,
    _compute_metrics,
    _render_independent,
    _source_revision,
    _stage_axioms,
    _stage_corpus,
    _stage_cross_entry_point,
    _stage_determinism,
    _stage_independent,
    _stage_production_entry_points,
    _stage_regression,
    _stage_release_artifacts,
    _verify_report_consistency,
    _write_reports,
    main,
    run_gate,
)

VALID = "R1 end=6: mr 6\n"


def _run(corpus_dir: str = "") -> VerificationRun:
    return VerificationRun(
        timestamp=datetime.now(timezone.utc).isoformat(),
        engine_version=ENGINE_VERSION,
        axiom_version=AXIOM_VERSION,
        corpus_dir=corpus_dir,
    )


def _write_fixture(directory, fixture_id="fx0", text=VALID, filename="fx0.json"):
    directory.mkdir(parents=True, exist_ok=True)
    fx = generate_fixture(fixture_id, text)
    assert fx.expected["status"] == "VERIFIED_PASS", fx.expected
    save_fixture(fx, str(directory / filename))
    return fx


def _checks(run, category=None, name=None):
    out = run.checks
    if category is not None:
        out = [c for c in out if c.category == category]
    if name is not None:
        out = [c for c in out if c.name == name]
    return out


# ---- corpus stage ------------------------------------------------------------


def test_stage_corpus_missing_directory_is_incomplete(tmp_path):
    run = _run()
    _stage_corpus(run, str(tmp_path / "does_not_exist"))
    found = _checks(run, "corpus", "corpus_integrity")
    assert len(found) == 1
    assert found[0].status == CHECK_INCOMPLETE
    assert "missing" in found[0].detail


# ---- axioms stage ------------------------------------------------------------


def _fake_axiom_trace(axioms):
    def fake_verify_text(text, pid=None):
        return SimpleNamespace(axioms=axioms)

    return fake_verify_text


def test_stage_axioms_gate_failures_and_not_verified(tmp_path, monkeypatch):
    corpus = tmp_path / "corpus"
    _write_fixture(corpus)
    monkeypatch.setattr(vmod, "verify_text", _fake_axiom_trace([
        SimpleNamespace(axiom_id="A1", status="FAIL", evidence="count mismatch"),
        SimpleNamespace(axiom_id="A2", status="NOT_VERIFIED", evidence=""),
        SimpleNamespace(axiom_id="A10", status="FAIL", evidence="skipped by stage"),
    ]))
    run = _run(str(corpus))
    _stage_axioms(run, str(corpus))
    assert run.counts["axiom_fail"] == 1
    assert run.counts["axiom_not_verified"] == 1
    assert run.counts["axiom_evaluations"] == 2  # A10 excluded from stage accounting
    summary = _checks(run, "axioms", "all_applicable_axioms_pass")
    assert summary[0].status == CHECK_FAIL
    assert "2 gate failures" in summary[0].detail
    per_axiom = _checks(run, "axioms", "fx0:A2")
    assert per_axiom and "axiom not verified" in per_axiom[0].detail


# ---- independent stage -------------------------------------------------------


def test_stage_independent_one_sided_divergence_fails(tmp_path, monkeypatch):
    corpus = tmp_path / "corpus"
    _write_fixture(corpus)
    monkeypatch.setattr(
        vmod, "verify_independent",
        lambda text, pid=None: SimpleNamespace(status="UNSUPPORTED", findings=[]))
    run = _run(str(corpus))
    _stage_independent(run, str(corpus))
    assert run.counts["independent_divergent"] == 1
    assert run.counts["independent_coverage_pct"] == 0.0
    agreement = _checks(run, "independent", "reference_agreement")
    assert agreement[0].status == CHECK_FAIL
    assert any("one-sided" in c.name for c in _checks(run, "independent"))


# ---- cross entry point stage -------------------------------------------------


def _cross_stage(tmp_path, monkeypatch, iso):
    corpus = tmp_path / "corpus"
    _write_fixture(corpus)
    monkeypatch.setattr(
        vmod, "run_isolated_engine_many",
        lambda texts, exec_timeout=10.0, spawn=True: [iso])
    run = _run(str(corpus))
    _stage_cross_entry_point(run, str(corpus))
    return run


def test_stage_cross_entry_point_worker_failure(tmp_path, monkeypatch):
    iso = SimpleNamespace(status="TIMEOUT", verdict=None, payload=None, trace=None)
    run = _cross_stage(tmp_path, monkeypatch, iso)
    found = _checks(run, "cross_entry_point", "fx0")
    assert found and found[0].status == CHECK_FAIL
    assert "isolated worker status=TIMEOUT" in found[0].detail
    summary = _checks(run, "cross_entry_point", "api_vs_isolated_process")
    assert summary[0].status == CHECK_FAIL and "1/1" in summary[0].detail


def test_stage_cross_entry_point_verdict_mismatch(tmp_path, monkeypatch):
    iso = SimpleNamespace(status="SUCCESS", verdict="VERIFIED_PASS",
                          payload=7, trace=[])
    run = _cross_stage(tmp_path, monkeypatch, iso)
    found = _checks(run, "cross_entry_point", "fx0")
    assert found and "api=6/VERIFIED_PASS isolated=7/VERIFIED_PASS" in found[0].detail


def test_stage_cross_entry_point_trace_divergence(tmp_path, monkeypatch):
    iso = SimpleNamespace(status="SUCCESS", verdict="VERIFIED_PASS",
                          payload=6, trace=[])
    run = _cross_stage(tmp_path, monkeypatch, iso)
    found = _checks(run, "cross_entry_point", "fx0")
    assert found and "normalized step trace diverges" in found[0].detail


# ---- production entry points -------------------------------------------------


def test_stage_production_entry_points_crash_is_incomplete(monkeypatch):
    def boom(pattern):
        raise RuntimeError("entry boom")

    monkeypatch.setattr(
        "crochet_checker.verification.entry_points.check_entry_points", boom)
    run = _run()
    _stage_production_entry_points(run)
    found = _checks(run, "production_entry_point", "all_entry_points")
    assert len(found) == 1
    assert found[0].status == CHECK_INCOMPLETE
    assert "RuntimeError" in found[0].detail and "entry boom" in found[0].detail


def test_stage_production_entry_points_divergence_and_not_executed(monkeypatch):
    results = [
        SimpleNamespace(name="api", executed=True, parity=False,
                        detail="diverged", engine_status="VERIFIED_PASS"),
        SimpleNamespace(name="cli", executed=False, parity=False,
                        detail="no binary", engine_status=""),
        SimpleNamespace(name="ok", executed=True, parity=True,
                        detail="", engine_status="VERIFIED_PASS"),
    ]
    monkeypatch.setattr(
        "crochet_checker.verification.entry_points.check_entry_points",
        lambda pattern: results)
    run = _run()
    _stage_production_entry_points(run)
    by_name = {c.name: c for c in _checks(run, "production_entry_point")}
    assert by_name["api"].status == CHECK_FAIL
    assert by_name["cli"].status == CHECK_INCOMPLETE
    assert by_name["ok"].status == CHECK_PASS
    assert run.counts["production_entry_points_total"] == 3
    assert run.counts["production_entry_points_executed"] == 1


# ---- regression stage --------------------------------------------------------


def _fake_regression_ok():
    return SimpleNamespace(name="fake_ok", passed=True, detail="ok")


def _fake_regression_bad():
    return SimpleNamespace(name="fake_bad", passed=False, detail="broken")


def test_stage_regression_synthesizes_fixtures_and_counts_failures(tmp_path, monkeypatch):
    # Running outside the repo makes tests/verification/fixtures absent, so
    # the stage must synthesize its two-fixture corpus itself.
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(vmod.reg, "ALL_REGRESSIONS",
                        [_fake_regression_ok, _fake_regression_bad])
    monkeypatch.setattr(
        vmod.reg, "reg_missing_corpus_not_skipped",
        lambda path: SimpleNamespace(name="missing", passed=False, detail="bad"))
    monkeypatch.setattr(
        vmod.reg, "reg_patterns_disappearing_gate_fails",
        lambda cdir: SimpleNamespace(name="disappearing", passed=True, detail="ok"))
    run = _run()
    _stage_regression(run)
    assert run.counts["regression_total"] == 4
    assert run.counts["regression_passed"] == 2
    assert run.counts["regression_failed"] == 2
    failed_names = {c.name for c in _checks(run, "regression") if c.status == CHECK_FAIL}
    assert failed_names == {"fake_bad", "missing"}


# ---- determinism stage -------------------------------------------------------


def test_stage_determinism_non_deterministic_fixture_fails_a10(tmp_path, monkeypatch):
    corpus = tmp_path / "corpus"
    _write_fixture(corpus)
    monkeypatch.setattr(
        vmod, "check_determinism",
        lambda text, reps=3: SimpleNamespace(consistent=False, detail="flaky fixture"))
    run = _run(str(corpus))
    _stage_determinism(run, str(corpus))
    found = _checks(run, "determinism", "fx0")
    assert found and found[0].status == CHECK_FAIL and "flaky" in found[0].detail
    a10 = _checks(run, "axioms", "A10_determinism")
    assert a10[0].status == CHECK_FAIL and "1 fixtures non-deterministic" in a10[0].detail


# ---- metrics -----------------------------------------------------------------


def test_compute_metrics_skips_malformed_fixture(tmp_path):
    corpus = tmp_path / "corpus"
    corpus.mkdir()
    (corpus / "bad.json").write_text("{not json", encoding="utf-8")
    run = _run(str(corpus))
    scores = _compute_metrics(run)
    assert isinstance(scores, Scoring)


def test_compute_metrics_empty_registry_is_not_verified(tmp_path, monkeypatch):
    corpus = tmp_path / "corpus"
    corpus.mkdir()
    monkeypatch.setattr(vmod, "list_supported", list)
    run = _run(str(corpus))
    scores = _compute_metrics(run)
    assert scores.metric_completeness == "NOT_VERIFIED"
    assert scores.supported_operation_coverage_pct == 0.0


# ---- release artifacts -------------------------------------------------------


def test_stage_release_artifacts_missing_doc_and_corpus_fail(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    empty_corpus = tmp_path / "empty_corpus"
    empty_corpus.mkdir()
    run = _run(str(empty_corpus))
    _stage_release_artifacts(run, str(tmp_path / "out"))
    by_name = {c.name: c for c in _checks(run, "release_artifacts")}
    assert by_name["canonical_axiom_doc"].status == CHECK_FAIL
    assert by_name["fixture_corpus"].status == CHECK_FAIL


# ---- source revision ---------------------------------------------------------


def test_source_revision_git_failure_returns_unknown(monkeypatch):
    def boom(*args, **kwargs):
        raise OSError("git missing")

    monkeypatch.setattr(vmod.subprocess, "run", boom)
    assert _source_revision() == "unknown"


# ---- report writing / rendering ----------------------------------------------


def test_write_reports_captures_json_write_failure(tmp_path):
    out = tmp_path / "out"
    out.mkdir()
    (out / "verification.json").mkdir()  # a directory where the file must go
    corpus = tmp_path / "corpus"
    corpus.mkdir()
    run = _run(str(corpus))
    errors = _write_reports(run, str(out), [])
    assert any(e.startswith("verification.json:") for e in errors), errors


def test_render_independent_tolerates_corrupt_disagreement_record():
    run = _run()
    run.counts["independent_disagreements"] = "{broken json"
    run.add("independent", "fx9:one-sided", CHECK_FAIL, "diverged detail")
    text = _render_independent(run)
    assert "diverged detail" in text
    assert "- (none)" in text


def test_verify_report_consistency_missing_json_raises(tmp_path):
    run = _run()
    run.verdict = "SOME_VERDICT"
    with pytest.raises(AssertionError, match="verification.json was not written"):
        _verify_report_consistency(run, str(tmp_path))


def test_verify_report_consistency_missing_final_report_raises(tmp_path):
    run = _run()
    run.verdict = "SOME_VERDICT"
    run.scope = "some scope"
    (tmp_path / "verification.json").write_text(
        json.dumps({"verdict": "SOME_VERDICT", "scope": "some scope"}),
        encoding="utf-8")
    with pytest.raises(AssertionError, match="final report was not written"):
        _verify_report_consistency(run, str(tmp_path))


# ---- run_gate wiring ----------------------------------------------------------


def test_run_gate_corpus_crash_is_fail_evidence_and_continues(tmp_path, monkeypatch):
    captured = {}

    def boom(run, corpus_dir):
        raise RuntimeError("corpus boom")

    def fake_write_reports(run, out_dir, corpus_results):
        captured["corpus_results"] = corpus_results
        out = tmp_path / "out"
        out.mkdir(parents=True, exist_ok=True)
        (out / "verification.json").write_text(
            json.dumps({"verdict": run.verdict, "scope": run.scope}),
            encoding="utf-8")
        (out / "ENGINE_FINAL_MACHINE_VERIFICATION_REPORT.md").write_text(
            f"{run.verdict}\n{run.scope}\n", encoding="utf-8")
        return []

    def noop(*args, **kwargs):
        return None

    monkeypatch.setattr(vmod, "_stage_corpus", boom)
    for name in ("_stage_axioms", "_stage_independent", "_stage_canonical",
                 "_stage_cross_entry_point", "_stage_production_entry_points",
                 "_stage_root_cause", "_stage_regression", "_stage_timeout",
                 "_stage_determinism", "_stage_release_artifacts",
                 "_stage_platform_aggregation"):
        monkeypatch.setattr(vmod, name, noop)
    monkeypatch.setattr(vmod, "_compute_metrics", lambda run: Scoring())
    monkeypatch.setattr(vmod, "_write_reports", fake_write_reports)

    run = run_gate(str(tmp_path / "corpus"), str(tmp_path / "out"))
    guard = _checks(run, "stage_guard", "corpus")
    assert len(guard) == 1
    assert guard[0].status == CHECK_FAIL
    assert "RuntimeError" in guard[0].detail and "corpus boom" in guard[0].detail
    assert captured["corpus_results"] == []  # crashed stage degrades to empty, not a crash
    assert run.verdict == "MACHINE_VERIFIED_FAIL"


# ---- main() -------------------------------------------------------------------


class _FakeGateRun:
    def __init__(self, verdict, platform_status=None):
        self.verdict = verdict
        self.scope = "fake scope"
        self.engine_version = "fake-engine"
        self.platform_status = platform_status or {}
        self.checks = [vmod.Check("smoke", "checks_present", "PASS", "ok")]

    def ax_version(self):
        return "fake-axiom"

    def to_dict(self):
        return {"verdict": self.verdict}


@pytest.fixture
def fake_gate(monkeypatch):
    captured = {}

    def install(result):
        def fake_run_gate(corpus, out, strict=False, artifacts_dir=None,
                          self_platform=False, own_artifact_dir=None):
            captured.update(corpus=corpus, out=out, strict=strict,
                            artifacts_dir=artifacts_dir,
                            self_platform=self_platform,
                            own_artifact_dir=own_artifact_dir)
            return result

        monkeypatch.setattr(vmod, "run_gate", fake_run_gate)
        return captured

    return install


def test_main_strict_pass_returns_zero(fake_gate, capsys):
    captured = fake_gate(_FakeGateRun("MACHINE_VERIFIED_PASS"))
    assert main(["--strict"]) == 0
    assert captured["strict"] is True
    assert captured["corpus"].endswith("tests/verification/fixtures")
    assert "VERDICT: MACHINE_VERIFIED_PASS" in capsys.readouterr().out


def test_main_strict_failure_returns_one(fake_gate):
    fake_gate(_FakeGateRun("MACHINE_VERIFIED_FAIL"))
    assert main(["--strict"]) == 1


def test_main_non_strict_always_returns_zero(fake_gate):
    fake_gate(_FakeGateRun("MACHINE_VERIFIED_FAIL"))
    assert main([]) == 0


def test_main_strict_self_platform_uses_own_status(fake_gate):
    key = vmod._platform_key()
    fake_gate(_FakeGateRun("MACHINE_VERIFICATION_INCOMPLETE",
                           platform_status={key: "VERIFIED_PASS"}))
    assert main(["--strict", "--self-platform"]) == 0
    fake_gate(_FakeGateRun("MACHINE_VERIFICATION_INCOMPLETE",
                           platform_status={key: "VERIFIED_FAIL"}))
    assert main(["--strict", "--self-platform"]) == 1
    fake_gate(_FakeGateRun("MACHINE_VERIFICATION_INCOMPLETE",
                           platform_status={}))
    assert main(["--strict", "--self-platform"]) == 1


def test_main_json_output_written(fake_gate, tmp_path, capsys):
    fake_gate(_FakeGateRun("MACHINE_VERIFICATION_INCOMPLETE"))
    target = tmp_path / "nested" / "result.json"
    assert main(["--json", str(target)]) == 0
    assert json.loads(target.read_text(encoding="utf-8"))["verdict"] == \
        "MACHINE_VERIFICATION_INCOMPLETE"
    assert "JSON written to" in capsys.readouterr().out
