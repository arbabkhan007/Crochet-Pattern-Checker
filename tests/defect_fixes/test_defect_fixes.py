"""Outstanding-defect regression tests (defect-fix task, 9 areas).

Each test targets ONE defect area and proves the fix with real execution —
no derived expectations from the production engine, no fabricated results:

1. Release gate is failure-safe: every stage is guarded; an executed required
   stage that crashes is recorded (name/type/message/traceback) as FAIL,
   independent stages continue, and a final machine verdict + reports are
   ALWAYS produced. CHECK_INCOMPLETE is reserved for required checks that
   genuinely could not be executed. Verdicts are only the three machine
   verdicts with FAIL > INCOMPLETE > PASS precedence.
2. Duplicate fixture IDs are a mandatory corpus failure — including a
   duplicate whose one member is invalid/unloadable — and the canonical
   stage fails on corpus-level errors, not just per-fixture results.
3. Only explicitly recognized controlled parser exceptions (ParseError)
   may satisfy an expected EXECUTION_ERROR; programming errors
   (AttributeError/TypeError/KeyError/AssertionError/RuntimeError/
   ImportError) fail verification, and the expected error classification
   + source location are validated.
4. CI aggregate depends on every required job; downloaded matrix
   artifacts live in their own directory and are never overwritten by the
   aggregate's own artifact output; expected artifacts must exist and be
   genuine CI results.
5. Classification is authoritative in scoring: UNSUPPORTED / AMBIGUITY /
   UNDERSPECIFIED / NEVER-ASSESSED findings never become confirmed errors
   via severity; genuine confirmed errors still deduct.
6. AI diversity counts genuinely attempted calls only (unavailable
   reviewers, missing adapters and placeholder model IDs excluded) and
   min_distinct_models is exposed at the application-level API.
7. PDF quality is connected to the actual PDF review workflow: real PDF →
   validate + extract + deterministic inspection → combined report with
   the pdf_publication category; inspection that cannot run yields
   NOT_ASSESSED + incomplete overall, never a silent pass.
"""

from __future__ import annotations

import asyncio
import json
import shutil
from pathlib import Path
from types import SimpleNamespace

import pytest

from crochet_checker.ai_review.orchestrator import (
    REVIEWER_ROLES,
    _independence_report,
    run_ai_review,
)
from crochet_checker.application import review_pattern, review_pdf_pattern
from crochet_checker.api.client import check_pattern_sync
from crochet_checker.reporting.scoring import WEIGHTS, score_pattern
from crochet_checker.verification import corpus as corpus_mod
from crochet_checker.verification import verify as verify_mod
from crochet_checker.verification.corpus import _compare, verify_corpus
from crochet_checker.verification.fixtures import (
    AXIOM_VERSION,
    ENGINE_VERSION,
    Fixture,
    input_hash,
    load_fixture,
)
from crochet_checker.verification.parser import ParseError
from crochet_checker.verification.verify import (
    CHECK_FAIL,
    CHECK_INCOMPLETE,
    CHECK_PASS,
    VerificationRun,
)
from crochet_checker.verification.models import FinalVerdict, Status

REPO_ROOT = Path(__file__).resolve().parents[2]
FIXTURES = REPO_ROOT / "tests" / "verification" / "fixtures"
WORKFLOW = REPO_ROOT / ".github" / "workflows" / "tests.yml"

MACHINE_VERDICTS = {
    FinalVerdict.MACHINE_VERIFIED_PASS.value,
    FinalVerdict.MACHINE_VERIFIED_FAIL.value,
    FinalVerdict.MACHINE_VERIFICATION_INCOMPLETE.value,
}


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


def _valid_fx() -> Fixture:
    """A real, parseable fixture input (expected values come from the
    independently-derived production fixture file, not from any engine run
    performed here)."""
    return load_fixture(FIXTURES / "fx_01_basic_ring.json")


def _fx_with_expected(expected_status: str, roots: list | None = None) -> Fixture:
    base = _valid_fx()
    return Fixture(
        fixture_id="fx_defect_test",
        input=base.input,
        input_hash=input_hash(base.input),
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


def _raise_with(exc_cls):
    def _boom(*_args, **_kwargs):
        raise exc_cls("simulated defect-test exception")
    return _boom


class _FakeAdapter:
    def __init__(self):
        self.calls = 0

    async def generate(self, system_prompt: str, user_prompt: str):
        self.calls += 1
        payload = json.dumps({
            "summary": "Reviewed the written instruction.",
            "coverage": [],
            "findings": [],
            "assessments": [],
            "open_questions": [],
        })
        return SimpleNamespace(text=payload, reported_model=None)


def _provider(pid: str, model: str):
    return SimpleNamespace(provider_id=pid, model=model)


# ===========================================================================
# Defect 1 — release gate failure-safe
# ===========================================================================

def test_gate_survives_corrupt_fixture_and_always_writes_final_report(tmp_path):
    """A corrupt fixture must not terminate the release before a final
    report: the gate returns normally, records a machine verdict from the
    three allowed values, and writes JSON + Markdown reports that agree."""
    corpus = _make_corpus(tmp_path)
    (corpus / "corrupt.json").write_text("{not valid json", encoding="utf-8")

    run = verify_mod.run_gate(str(corpus), str(tmp_path / "out"), strict=True)

    assert run.verdict in MACHINE_VERDICTS
    assert run.verdict == FinalVerdict.MACHINE_VERIFIED_FAIL.value, (
        "a corrupt fixture is an executed corpus verification failure — it "
        "must yield FAIL, never PASS and never a downgraded INCOMPLETE")
    # final reports exist and carry the same verdict
    data = json.loads((tmp_path / "out" / "verification.json").read_text(
        encoding="utf-8"))
    assert data["verdict"] == run.verdict
    md = (tmp_path / "out" / "ENGINE_FINAL_MACHINE_VERIFICATION_REPORT.md"
          ).read_text(encoding="utf-8")
    assert run.verdict in md
    # the corrupt fixture itself is recorded, not swallowed
    assert any(c.name == "corrupt.json" and c.status in (CHECK_FAIL,)
               for c in run.checks)


def test_stage_exception_recorded_and_independent_stages_continue(tmp_path,
                                                                  monkeypatch):
    """An unexpected exception in an EXECUTED required stage is an executed
    required check failure: it is recorded as FAIL (stage, type, message,
    traceback) and the remaining independent stages still run; the final
    verdict is MACHINE_VERIFIED_FAIL — never INCOMPLETE, never PASS."""
    corpus = _make_corpus(tmp_path)

    def _boom(run, *_args, **_kwargs):
        raise RuntimeError("simulated stage crash")

    ran_after: list[str] = []
    original_timeout = verify_mod._stage_timeout

    def _spy(run, *_args, **_kwargs):
        ran_after.append("timeout")
        return original_timeout(run, *_args, **_kwargs)

    monkeypatch.setattr(verify_mod, "_stage_regression", _boom)
    monkeypatch.setattr(verify_mod, "_stage_timeout", _spy)

    run = verify_mod.run_gate(str(corpus), str(tmp_path / "out"), strict=True)

    guards = [c for c in run.checks
              if c.category == "stage_guard" and c.name == "regression"]
    assert guards, "the crashed stage must be recorded"
    guard = guards[0]
    # An executed required stage that crashed FAILED -> CHECK_FAIL.
    assert guard.status == CHECK_FAIL
    assert "RuntimeError" in guard.detail
    assert "simulated stage crash" in guard.detail
    assert "traceback:" in guard.detail
    assert "Traceback (most recent call last)" in guard.detail
    # stages after the crashed one still executed
    assert ran_after == ["timeout"]
    # executed required check failure -> FAIL verdict (FAIL > INCOMPLETE > PASS)
    assert run.verdict == FinalVerdict.MACHINE_VERIFIED_FAIL.value
    # final reports still produced, carrying the same FAIL verdict
    assert (tmp_path / "out" / "verification.json").exists()
    data = json.loads((tmp_path / "out" / "verification.json").read_text(
        encoding="utf-8"))
    assert data["verdict"] == run.verdict
    assert run.verdict in (
        tmp_path / "out" / "ENGINE_FINAL_MACHINE_VERIFICATION_REPORT.md"
        ).read_text(encoding="utf-8")


def test_verdict_precedence_fail_over_incomplete_over_pass():
    """Verdicts are only the three machine verdicts and precedence is
    FAIL > INCOMPLETE > PASS — no human approval/adjudication exists."""
    # FAIL wins over INCOMPLETE
    run = _new_run()
    run.add("t", "a", CHECK_FAIL, "boom")
    run.add("t", "b", CHECK_INCOMPLETE, "missing")
    verify_mod._determine_verdict(run, self_platform=False)
    assert run.verdict == FinalVerdict.MACHINE_VERIFIED_FAIL.value

    # INCOMPLETE when no failure but a required check did not execute
    run = _new_run()
    run.add("t", "a", CHECK_PASS, "ok")
    run.add("t", "b", CHECK_INCOMPLETE, "missing")
    verify_mod._determine_verdict(run, self_platform=False)
    assert run.verdict == FinalVerdict.MACHINE_VERIFICATION_INCOMPLETE.value

    # PASS only when every check passed AND all platforms verified
    run = _new_run()
    run.add("t", "a", CHECK_PASS, "ok")
    run.platform_status = {"linux": "VERIFIED_PASS",
                           "windows": "VERIFIED_PASS",
                           "macos": "VERIFIED_PASS"}
    verify_mod._determine_verdict(run, self_platform=False)
    assert run.verdict == FinalVerdict.MACHINE_VERIFIED_PASS.value

    # all checks pass but the platform matrix is incomplete -> INCOMPLETE
    run = _new_run()
    run.add("t", "a", CHECK_PASS, "ok")
    verify_mod._determine_verdict(run, self_platform=False)
    assert run.verdict == FinalVerdict.MACHINE_VERIFICATION_INCOMPLETE.value

    assert MACHINE_VERDICTS == {
        "MACHINE_VERIFIED_PASS", "MACHINE_VERIFIED_FAIL",
        "MACHINE_VERIFICATION_INCOMPLETE"}


# ===========================================================================
# Defect 2 — duplicate fixture IDs are a mandatory corpus failure
# ===========================================================================

def test_duplicate_fixture_ids_are_mandatory_corpus_failure(tmp_path):
    corpus = _make_corpus(tmp_path)                       # fx_01 ...
    shutil.copy(corpus / "fx_01_basic_ring.json",
                corpus / "duplicate.json")                # ... twice

    report = verify_corpus(str(corpus), required=True)

    assert any("duplicate fixture IDs" in e for e in report.errors), (
        report.errors)
    # every individual fixture may pass — the corpus-level error still
    # forces the overall verdict to FAIL
    assert all(r.status == Status.VERIFIED_PASS.value
               for r in report.results)
    assert report.overall == Status.VERIFIED_FAIL.value


def test_duplicate_with_one_invalid_member_is_still_detected(tmp_path):
    """One VALID copy plus one INVALID member (fails verification status)
    with the same ID: the duplicate must still be caught — the ID counts
    immediately after load, before validity checks."""
    corpus = _make_corpus(tmp_path)
    invalid = json.loads((corpus / "fx_01_basic_ring.json").read_text(
        encoding="utf-8"))
    invalid["verification_status"] = "NOT_VERIFIED"
    (corpus / "invalid_duplicate.json").write_text(
        json.dumps(invalid), encoding="utf-8")

    report = verify_corpus(str(corpus), required=True)

    assert any("duplicate fixture IDs" in e for e in report.errors), (
        report.errors)
    assert any(r.status == Status.NOT_VERIFIED.value
               for r in report.results), "invalid member is also reported"
    assert report.overall == Status.VERIFIED_FAIL.value


def test_duplicate_with_unloadable_member_is_still_detected(tmp_path):
    """One VALID copy plus one UNLOADABLE member declaring the same
    fixture_id (readable raw JSON): the duplicate must still be caught —
    best-effort raw-ID counting on load failure."""
    corpus = _make_corpus(tmp_path)
    (corpus / "broken_duplicate.json").write_text(
        json.dumps({"fixture_id": "fx_01_basic_ring",
                    "this": "cannot load"}), encoding="utf-8")

    report = verify_corpus(str(corpus), required=True)

    assert any("duplicate fixture IDs" in e for e in report.errors), (
        report.errors)
    assert any(r.status == Status.INVALID_FIXTURE.value
               for r in report.results), "unloadable member is also reported"
    assert report.overall == Status.VERIFIED_FAIL.value


def test_canonical_stage_fails_on_corpus_level_errors(tmp_path):
    """_stage_canonical checks individual results AND corpus-level errors."""
    corpus = _make_corpus(tmp_path)
    shutil.copy(corpus / "fx_01_basic_ring.json",
                corpus / "duplicate.json")

    run = _new_run(str(corpus))
    verify_mod._stage_canonical(run, str(corpus))

    integrity = [c for c in run.checks
                 if c.category == "canonical"
                 and c.name == "corpus_integrity"]
    assert integrity, "corpus-level errors must reach the canonical stage"
    assert integrity[0].status == CHECK_FAIL
    assert "duplicate fixture IDs" in integrity[0].detail
    # and the stage does not claim an overall pass
    assert not any(c.name == "engine_vs_fixture" and c.status == CHECK_PASS
                   for c in run.checks)


# ===========================================================================
# Defect 3 — controlled parser exceptions only; classification validated
# ===========================================================================

@pytest.mark.parametrize("exc_cls", [
    AttributeError, TypeError, KeyError, AssertionError, RuntimeError,
    ImportError,
])
def test_programming_errors_fail_verification(monkeypatch, exc_cls):
    """A programming error can never satisfy an expected EXECUTION_ERROR."""
    fx = _fx_with_expected(Status.EXECUTION_ERROR.value,
                           roots=[{"rule": "A7.parse.round_bounds",
                                   "location": "R1"}])
    monkeypatch.setattr(corpus_mod, "execute_pattern", _raise_with(exc_cls))

    result = _compare(fx)

    assert result.status == Status.VERIFIED_FAIL.value
    assert result.actual_status == f"UNEXPECTED_{exc_cls.__name__.upper()}"
    assert exc_cls.__name__ in result.detail
    assert "programming error" in result.detail


def test_controlled_parse_error_passes_only_with_validated_classification(
        monkeypatch):
    fx = _fx_with_expected(
        Status.EXECUTION_ERROR.value,
        roots=[{"rule": "A7.parse.round_bounds", "location": "R1"}])

    def _raise_parse(*_a, **_k):
        raise ParseError("malformed input at R1")
    monkeypatch.setattr(corpus_mod, "execute_pattern", _raise_parse)

    result = _compare(fx)

    assert result.status == Status.VERIFIED_PASS.value
    assert result.actual_status == Status.EXECUTION_ERROR.value
    assert "stage=parse" in result.detail
    assert "ParseError" in result.detail


def test_parse_error_with_no_declared_roots_still_validates_classification(
        monkeypatch):
    """Production fixtures fx_63/fx_64 expect EXECUTION_ERROR with NO
    declared root causes: the classification is validated directly —
    expected status matched by a recognized controlled parser exception
    (inherently parse-stage) — and the fixture passes."""
    fx = _fx_with_expected(Status.EXECUTION_ERROR.value, roots=[])

    def _raise_parse(*_a, **_k):
        raise ParseError("unexpected end of pattern")
    monkeypatch.setattr(corpus_mod, "execute_pattern", _raise_parse)

    result = _compare(fx)

    assert result.status == Status.VERIFIED_PASS.value
    assert result.actual_status == Status.EXECUTION_ERROR.value
    assert "classification=EXECUTION_ERROR matched" in result.detail
    assert "stage=parse" in result.detail


def test_parse_error_without_parse_stage_root_fails(monkeypatch):
    fx = _fx_with_expected(
        Status.EXECUTION_ERROR.value,
        roots=[{"rule": "A12.ambiguity.unclear_gauge", "location": "R1"}])

    def _raise_parse(*_a, **_k):
        raise ParseError("malformed input at R1")
    monkeypatch.setattr(corpus_mod, "execute_pattern", _raise_parse)

    result = _compare(fx)

    assert result.status == Status.VERIFIED_FAIL.value
    assert "classification not validated" in result.detail


def test_parse_error_location_mismatch_fails(monkeypatch):
    fx = _fx_with_expected(
        Status.EXECUTION_ERROR.value,
        roots=[{"rule": "A7.parse.round_bounds", "location": "R1"}])

    def _raise_parse(*_a, **_k):
        raise ParseError("malformed input at R2")   # declared R1, raised R2
    monkeypatch.setattr(corpus_mod, "execute_pattern", _raise_parse)

    result = _compare(fx)

    assert result.status == Status.VERIFIED_FAIL.value
    assert "location mismatch" in result.detail


def test_parse_error_when_pass_expected_fails(monkeypatch):
    fx = _fx_with_expected(Status.VERIFIED_PASS.value)

    def _raise_parse(*_a, **_k):
        raise ParseError("malformed input at R1")
    monkeypatch.setattr(corpus_mod, "execute_pattern", _raise_parse)

    result = _compare(fx)

    assert result.status == Status.VERIFIED_FAIL.value
    assert "engine rejected input" in result.detail


# ===========================================================================
# Defect 4 — CI aggregation wiring + own-artifact separation
# ===========================================================================

def test_aggregate_workflow_needs_every_required_job_and_separates_dirs():
    text = WORKFLOW.read_text(encoding="utf-8")
    agg = text[text.index("machine-verification-aggregate:"):]
    # depends on EVERY required test + platform job
    assert ("needs:\n"
            "      - test\n"
            "      - test-windows-engine-consistency\n"
            "      - machine-verification") in agg
    # downloaded artifacts held separately from aggregate output
    assert "path: ci-artifacts" in agg
    assert "--artifacts-dir ci-artifacts" in agg
    assert "--own-artifact-dir aggregate-out" in agg
    assert "path: results" not in agg, (
        "downloads must not land in a directory the gate writes into")
    # explicit existence + genuineness verification before aggregation
    assert ("Verify all expected platform artifacts exist and are genuine "
            "CI results") in agg
    assert 'execution_context' in agg
    # origin authentication: the workflow's verification step authenticates
    # each artifact's origin with GitHub-supported mechanisms — the same code
    # the gate enforces internally (attestation + origin record + trusted run
    # metadata). Self-reported job_id/runner OS are never accepted as proof.
    assert "authenticate_artifact_origin" in agg
    assert "GITHUB_TOKEN" in agg
    assert "attestations: read" in agg and "actions: read" in agg
    assert "ARTIFACT ORIGIN AUTHENTICATION FAILED" in agg
    # the matrix jobs genuinely attest their artifacts (GitHub-signed)
    assert "actions/attest@v4" in text
    assert "id-token: write" in text and "attestations: write" in text


def test_own_artifact_dir_never_overwrites_downloaded_artifact(tmp_path):
    art = tmp_path / "ci-artifacts"
    art.mkdir()
    sentinel = art / "platform-linux.json"
    original = json.dumps({"sentinel": True, "platform": "linux"})
    sentinel.write_text(original, encoding="utf-8")

    run = _new_run()
    verify_mod._stage_platform_aggregation(
        run, str(tmp_path / "reports"), str(art),
        self_platform=False, own_artifact_dir=str(tmp_path / "aggregate-out"))

    # the downloaded matrix artifact is untouched ...
    assert sentinel.read_text(encoding="utf-8") == original
    # ... while the aggregate's own artifact went to its own directory
    own = tmp_path / "aggregate-out" / "platform-linux.json"
    assert own.exists()
    own_data = json.loads(own.read_text(encoding="utf-8"))
    assert own_data.get("platform") == "linux"
    assert own_data.get("schema_version") == 2
    assert "sentinel" not in own_data


# ===========================================================================
# Defect 5 — classification authoritative in scoring
# ===========================================================================

@pytest.mark.parametrize("classification", [
    "UNSUPPORTED", "AMBIGUITY", "AMBIGUOUS", "UNDERSPECIFIED", "NOT_ASSESSED",
])
def test_non_error_classifications_never_get_confirmed_error_deduction(
        classification):
    finding = SimpleNamespace(
        code="T1", message="test finding", severity="error",
        category="stitch_arithmetic", classification=classification,
        line_number=0, round_or_row="",
    )
    score = score_pattern([finding],
                          assessed_categories=["stitch_arithmetic"],
                          engine_status="VERIFIED_PASS")

    assert score.severity_cap_applied == "none"
    assert score.category_scores["stitch_arithmetic"] == (
        WEIGHTS["stitch_arithmetic"]), (
        "severity=error must not deduct when classification forbids it")
    assert not any("confirmed error" in d for d in score.deductions)


def test_genuine_confirmed_errors_still_deduct_and_cap():
    finding = SimpleNamespace(
        code="T2", message="real defect", severity="error",
        category="stitch_arithmetic", classification="CONFIRMED_ERROR",
        line_number=1, round_or_row="R1",
    )
    score = score_pattern([finding],
                          assessed_categories=["stitch_arithmetic"],
                          engine_status="VERIFIED_PASS")

    # a genuine confirmed error always applies a severity cap (critical for
    # stitch arithmetic, ordinary error elsewhere) and never yields PASS
    assert score.severity_cap_applied in {"error", "critical_error"}
    assert score.category_scores["stitch_arithmetic"] < (
        WEIGHTS["stitch_arithmetic"])
    assert score.verdict in {"FAIL", "NEEDS_REVISION"}


def test_severity_fallback_preserved_without_classification():
    """Findings with no explicit classification keep the historical
    severity behaviour (genuine confirmed errors are not lost)."""
    finding = SimpleNamespace(
        code="T3", message="legacy error", severity="error",
        category="materials", classification="",
        line_number=0, round_or_row="",
    )
    score = score_pattern([finding],
                          assessed_categories=["materials"],
                          engine_status="VERIFIED_PASS")
    assert score.severity_cap_applied == "error"


# ===========================================================================
# Defect 6 — AI diversity counts attempted execution only
# ===========================================================================

def test_diversity_counts_attempted_execution_only():
    """Unavailable reviewers (missing adapter) never executed: they are
    excluded from distinct providers/models and counted separately."""
    roles = {}
    for i, role in enumerate(REVIEWER_ROLES):
        if i % 2 == 0:
            roles[role] = {"role": role, "status": "completed",
                           "provider_id": "p1", "model": "model-x",
                           "input_hash": "h" * 64,
                           "result_hash": "r" * 64, "error": None}
        else:
            roles[role] = {"role": role, "status": "unavailable",
                           "provider_id": "p2", "model": "model-y",
                           "input_hash": None, "result_hash": None,
                           "error": "no adapter available for provider"}

    ind = _independence_report(roles, None)

    assert ind["reviewers_configured"] == len(REVIEWER_ROLES)
    assert ind["reviewers_attempted"] == 5
    assert ind["reviewers_successful"] == 5
    assert ind["reviewers_unavailable"] == 5
    assert ind["reviewers_missing"] == 0
    # diversity reflects EXECUTION: model-y never ran
    assert ind["distinct_model_count"] == 1
    assert ind["distinct_model_ids"] == ["model-x"]
    assert ind["distinct_provider_count"] == 1
    assert ind["total_role_executions"] == 5
    assert ind["roles_executed"] == 5
    # hashes exist only for genuinely attempted roles
    assert len(ind["individual_input_hashes"]) == 5
    assert len(ind["individual_result_hashes"]) == 5
    assert "5 role execution(s)" in ind["statement"]


def test_placeholder_model_ids_never_count_as_diversity():
    roles = {}
    for i, role in enumerate(REVIEWER_ROLES):
        placeholder = (i % 2 == 0)
        roles[role] = {
            "role": role, "status": "completed",
            "provider_id": "p-placeholder" if placeholder else "p-real",
            "model": "unknown-model" if placeholder else "model-real",
            "input_hash": "h" * 64, "result_hash": "r" * 64, "error": None,
        }

    ind = _independence_report(roles, None)

    # both providers executed, but placeholder identities are not diversity
    assert ind["reviewers_attempted"] == len(REVIEWER_ROLES)
    assert ind["distinct_model_count"] == 1
    assert ind["distinct_model_ids"] == ["model-real"]
    assert ind["distinct_provider_count"] == 1
    assert ind["distinct_provider_ids"] == ["p-real"]
    assert ind["distinct_provider_model_pairs"] == ["p-real::model-real"]


def test_full_run_excludes_unavailable_reviewers_from_diversity():
    """Integration: one provider with a real adapter, one without — the
    unavailable half never executed and never inflates diversity."""
    result = asyncio.run(run_ai_review(
        "Round 1: 6 sc into magic ring (6)",
        providers=[_provider("p1", "model-x"), _provider("p2", "model-y")],
        adapters={"p1": _FakeAdapter()},   # p2 has no adapter
    ))
    ind = result["independence"]

    assert ind["reviewers_attempted"] == 5
    assert ind["reviewers_unavailable"] == 5
    assert ind["distinct_model_count"] == 1
    assert ind["distinct_model_ids"] == ["model-x"]
    assert ind["total_role_executions"] == 5
    assert len(ind["individual_input_hashes"]) == 5
    assert "never multiple independent AI systems" in ind["statement"]


def test_min_distinct_models_diversity_requirement_recorded():
    result = asyncio.run(run_ai_review(
        "Round 1: 6 sc into magic ring (6)",
        providers=[_provider("p1", "model-x")],
        adapters={"p1": _FakeAdapter()},
        min_distinct_models=2,
    ))
    ind = result["independence"]
    req = ind["diversity_requirement"]
    assert req["enforced"] is True
    assert req["min_distinct_models"] == 2
    assert req["actual_distinct_models"] == 1
    assert req["result"] == "INSUFFICIENT_DIVERSITY"
    assert "DIVERSITY REQUIREMENT NOT MET" in ind["statement"]


def test_min_distinct_models_exposed_at_application_api():
    # application-level API (async): explicit argument is forwarded and echoed
    res = asyncio.run(review_pattern(
        "Round 1: 6 sc into magic ring (6)",
        pid="div-api", run_ai=True, min_distinct_models=2))
    assert res["min_distinct_models"] == 2
    independence = res["ai_review"]["independence"]
    assert independence["diversity_requirement"]["min_distinct_models"] == 2
    assert independence["diversity_requirement"]["result"] == (
        "INSUFFICIENT_DIVERSITY")

    # sync API client passes it through
    res2 = check_pattern_sync(
        "Round 1: 6 sc into magic ring (6)",
        pid="div-api-2", min_distinct_models=3)
    assert res2["min_distinct_models"] == 3

    # default: not configured, explicitly reported as such
    res3 = check_pattern_sync("Round 1: 6 sc into magic ring (6)",
                              pid="div-api-3")
    assert res3["min_distinct_models"] is None


# ===========================================================================
# Defect 7 — PDF quality connected to the actual review workflow
# ===========================================================================

def _pdf_bytes(fontsize: float = 10.0) -> bytes:
    import fitz
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 72),
                     "Round 1: 6 sc into magic ring (6)",
                     fontsize=fontsize)
    data = doc.tobytes()
    doc.close()
    return data


def test_review_pdf_pattern_runs_quality_pipeline_on_real_pdf():
    pdf = _pdf_bytes(fontsize=5)   # 5pt < MIN_FONT_PT=7 -> quality FAIL

    res = asyncio.run(review_pdf_pattern(pdf, pid="pdf-real"))

    quality = res["pdf_quality"]
    assert quality["extraction_status"] == "success"
    assert quality["inspection_ran"] is True
    assert quality["quality_assessment"] == "ASSESSED"
    assert quality["report"] is not None and quality["report"]["checks"]
    # the category participates in the combined score
    score = res["pattern_score"]
    assert score["category_assessed"]["pdf_publication"] is True
    assert "pdf_publication" not in score["unassessed_categories"]
    # deterministic checker found the tiny font -> normalized finding in
    # the pdf_publication bucket of the COMBINED report
    assert quality["quality_status"] == "FAIL"
    assert quality["finding_count"] >= 1
    pdf_findings = [f for f in res["findings"]
                    if str(f.get("rule_id", "")).startswith("PDF-")]
    assert pdf_findings, "quality failures must appear as findings"
    assert all(f["category"] == "pdf_publication" for f in pdf_findings)
    assert score["category_scores"]["pdf_publication"] < (
        WEIGHTS["pdf_publication"]), "quality findings must deduct"
    # combined reports were rebuilt over the merged findings
    assert res["json_report"]["pattern_id"] == "pdf-real"
    # extraction succeeded with text AND real pages were inspected, so the
    # combined assessment itself is COMPLETE (completeness is not a pass
    # verdict — the verdict above still reflects the confirmed quality FAIL)
    assert res["assessment_complete"] is True
    assert res["assessment_status"] == "COMPLETE"
    assert res["incomplete_reasons"] == []


def test_review_pdf_pattern_rejects_non_pdf_input():
    with pytest.raises(ValueError):
        asyncio.run(review_pdf_pattern(b"definitely not a pdf"))
    with pytest.raises(ValueError):
        asyncio.run(review_pdf_pattern(b""))
    with pytest.raises(ValueError):
        asyncio.run(review_pdf_pattern("I am not bytes"))


def test_review_pdf_pattern_inspection_failure_is_not_assessed_not_pass(
        monkeypatch):
    """If the deterministic inspection cannot run, the pdf_publication
    category stays NOT_ASSESSED and the overall verdict is incomplete —
    never a silent pass."""
    import crochet_checker.pdf.quality as quality_mod

    def _unavailable(_pdf):
        raise RuntimeError("PDF backend unavailable (simulated)")

    monkeypatch.setattr(quality_mod, "inspect_pdf_quality", _unavailable)

    res = asyncio.run(review_pdf_pattern(_pdf_bytes(), pid="pdf-no-backend"))

    quality = res["pdf_quality"]
    assert quality["inspection_ran"] is False
    assert quality["quality_assessment"] == "NOT_ASSESSED"
    assert "RuntimeError" in quality["inspection_error"]
    score = res["pattern_score"]
    assert score["category_assessed"]["pdf_publication"] is False
    assert "pdf_publication" in score["unassessed_categories"]
    assert score["verdict"] not in {"PASS", "PASS_WITH_WARNINGS"}, (
        "unassessed publication quality can never produce a complete PASS")
    assert "never publication proof" in quality["note"]
    # assessment completeness reflects BOTH evidence sources
    assert res["assessment_complete"] is False
    assert res["assessment_status"] == "INCOMPLETE"
    assert any("pdf_quality_not_assessed" in r
               for r in res["incomplete_reasons"])


def test_review_pdf_pattern_reports_extraction_failure(tmp_path, monkeypatch):
    """A failed text extraction is never concealed by a successful visual
    inspection: the COMBINED assessment is marked INCOMPLETE (final verdict
    INSUFFICIENT_INFORMATION, assessment_complete False) — the test asserts
    the verdict and the assessment completeness, not merely the presence of
    an extraction error message. Visual inspection findings are preserved
    and the extraction error stays visible."""
    import crochet_checker.pdf.extraction as extraction_mod
    from crochet_checker.pdf.extraction import ExtractionResult

    def _fail(_data):
        return ExtractionResult(status="failed", error="simulated failure")

    monkeypatch.setattr(extraction_mod, "extract_text", _fail)

    res = asyncio.run(review_pdf_pattern(_pdf_bytes(), pid="pdf-no-text"))

    quality = res["pdf_quality"]
    assert quality["extraction_status"] == "failed"
    assert quality["extraction_error"] == "simulated failure"
    assert quality["text_checked"] is False
    # the combined assessment is INCOMPLETE — asserted via verdict AND the
    # explicit completeness fields, not just the error message
    score = res["pattern_score"]
    assert score["verdict"] == "INSUFFICIENT_INFORMATION"
    assert score["verdict"] not in {"PASS", "PASS_WITH_WARNINGS"}
    assert res["assessment_complete"] is False
    assert res["assessment_status"] == "INCOMPLETE"
    assert any("pdf_text_extraction_failed" in r
               for r in res["incomplete_reasons"])
    # the crochet-instruction categories were NOT genuinely assessed
    for cat in ("stitch_arithmetic", "instruction_clarity",
                "construction_assembly", "gauge_dimensions", "materials",
                "cross_section"):
        assert score["category_assessed"][cat] is False, cat
    assert "stitch_arithmetic" in score["unassessed_categories"]
    # the reason is visible in the verdict basis of the combined report
    assert "PDF text extraction failed: simulated failure" in score["verdict_basis"]
    assert "crochet instructions were not fully checked" in score["verdict_basis"]
    # the visual inspection findings are preserved (inspection still ran)
    assert quality["inspection_ran"] is True
    assert score["category_assessed"]["pdf_publication"] is True
    assert "pdf_publication" not in score["unassessed_categories"]
    # the review completed and recorded the failure honestly
    assert res["pattern_id"] == "pdf-no-text"
    assert res["json_report"]["pattern_id"] == "pdf-no-text"


def test_review_pdf_pattern_empty_extraction_is_incomplete(monkeypatch):
    """Extraction that 'succeeds' but yields NO text means the crochet
    instructions were not checked: the combined assessment is incomplete
    (verdict INSUFFICIENT_INFORMATION), never a complete passing assessment."""
    import crochet_checker.pdf.extraction as extraction_mod
    from crochet_checker.pdf.extraction import ExtractionResult

    monkeypatch.setattr(
        extraction_mod, "extract_text",
        lambda _d: ExtractionResult(status="success", text="", page_count=1))

    res = asyncio.run(review_pdf_pattern(_pdf_bytes(), pid="pdf-empty-text"))

    score = res["pattern_score"]
    assert score["verdict"] == "INSUFFICIENT_INFORMATION"
    assert res["assessment_complete"] is False
    assert res["assessment_status"] == "INCOMPLETE"
    assert any("pdf_text_extraction_empty" in r
               for r in res["incomplete_reasons"])
    assert "crochet instructions were not fully checked" in score["verdict_basis"]
