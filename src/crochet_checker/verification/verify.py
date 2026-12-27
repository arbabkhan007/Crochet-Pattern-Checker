"""Strict machine-verification release gate (spec sections 10-15).

Single authoritative command::

    python -m crochet_checker.verify --strict

It executes, in order:
  1. Corpus integrity checks
  2. Fixture schema validation
  3. Axiom tests
  4. Independent reference verification
  5. Canonical engine verification
  6. Cross-entry-point consistency checks
  7. Root-cause integrity tests
  8. Regression tests (all 17 corrected defects)
  9. Timeout and process-cleanup tests
 10. Determinism tests
 11. Release artifact integrity checks

The gate returns a non-zero exit code unless every executed required check passes.
The final verdict is one of MACHINE_VERIFIED_PASS / MACHINE_VERIFIED_FAIL /
MACHINE_VERIFICATION_INCOMPLETE. The verdict is decided entirely by machine checks and
cannot be altered by any manual sign-off.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import subprocess
import tempfile
import traceback
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from . import regression as reg
from .corpus import verify_corpus
from .determinism import check_determinism
from .engine import verify_text
from .fixtures import input_hash, load_fixture
from .models import (
    AXIOM_VERSION,
    ENGINE_VERSION,
    FinalVerdict,
    Status,
)
from .operations import list_supported
from .reference import compare_normalized, verify_independent
from .scoring import Scoring
from .timeout import run_isolated_engine, run_isolated_engine_many


CHECK_PASS = "PASS"
CHECK_FAIL = "FAIL"
CHECK_INCOMPLETE = "INCOMPLETE"


@dataclass
class Check:
    category: str
    name: str
    status: str
    detail: str = ""


@dataclass
class VerificationRun:
    timestamp: str
    engine_version: str
    axiom_version: str
    checks: List[Check] = field(default_factory=list)
    metrics: dict = field(default_factory=dict)
    platform_status: dict = field(default_factory=dict)
    counts: dict = field(default_factory=dict)
    verdict: str = ""
    # Explicit scope of the verdict (e.g. "cross-platform release scope" vs
    # "self-platform only ... never a global release PASS"). Never empty in a
    # written report.
    scope: str = ""
    input_hashes: List[str] = field(default_factory=list)
    corpus_dir: str = ""

    def add(self, category, name, status, detail=""):
        self.checks.append(Check(category, name, status, detail))

    def to_dict(self) -> dict:
        return {
            "timestamp": self.timestamp,
            "engine_version": self.engine_version,
            "axiom_version": self.ax_version(),
            "verdict": self.verdict,
            "scope": self.scope,
            "counts": self.counts,
            "metrics": self.metrics,
            "platform_status": self.platform_status,
            "input_hashes": self.input_hashes,
            "checks": [
                {"category": c.category, "name": c.name, "status": c.status, "detail": c.detail}
                for c in self.checks
            ],
        }

    def ax_version(self):
        return AXIOM_VERSION


# ---- individual gate stages -------------------------------------------------

def _stage_corpus(run: VerificationRun, corpus_dir: str) -> List[dict]:
    report = verify_corpus(corpus_dir, required=True)
    run.counts["corpus_fixtures"] = report.fixture_count
    run.counts["corpus_verified_pass"] = report.verified_pass
    status = report.overall
    if status == Status.VERIFIED_PASS.value:
        run.add("corpus", "corpus_integrity", CHECK_PASS, f"{report.verified_pass}/{report.fixture_count} pass")
    elif status == Status.MISSING_INPUT.value or status == Status.EXECUTION_ERROR.value:
        run.add("corpus", "corpus_integrity", CHECK_INCOMPLETE, "; ".join(report.errors) or status)
    else:
        run.add("corpus", "corpus_integrity", CHECK_FAIL, "; ".join(report.errors) or status)
    # per-fixture schema validation is part of corpus verification
    bad_schema = [r for r in report.results if r.status == Status.INVALID_FIXTURE.value]
    if bad_schema:
        run.add("fixture_schema", "schema_validation", CHECK_FAIL,
                f"{len(bad_schema)} invalid fixtures")
    else:
        run.add("fixture_schema", "schema_validation", CHECK_PASS,
                f"{len(report.results)} fixtures schema-valid")
    return [r.__dict__ for r in report.results]


def _stage_axioms(run: VerificationRun, corpus_dir: str) -> None:
    fixtures = sorted(Path(corpus_dir).glob("*.json"))
    # Count ACTUAL axiom evaluations (one per axiom per fixture), not merely fixtures.
    eval_total = 0
    eval_pass = 0
    eval_fail = 0
    eval_na = 0
    eval_nv = 0
    gate_fail = 0
    for f in fixtures:
        fx = load_fixture(f)
        tr = verify_text(fx.input, pid=fx.fixture_id)
        expected_pass = (fx.expected.get("status") == "VERIFIED_PASS")
        for a in tr.axioms:
            if a.axiom_id == "A10":
                continue  # A10 verified independently by the determinism stage
            eval_total += 1
            if a.status == "PASS":
                eval_pass += 1
            elif a.status == "FAIL":
                eval_fail += 1
                # A failure is a gate failure only when the fixture is expected to PASS.
                # Negative fixtures (declared-mismatch, unsupported) are *required* to
                # violate at least one axiom, so their failures are expected, not errors.
                if expected_pass:
                    gate_fail += 1
                    run.add("axioms", f"{fx.fixture_id}:{a.axiom_id}", CHECK_FAIL, a.evidence)
            elif a.status == "NOT_APPLICABLE":
                eval_na += 1
            else:  # NOT_VERIFIED or anything else
                eval_nv += 1
                gate_fail += 1
                run.add("axioms", f"{fx.fixture_id}:{a.axiom_id}", CHECK_FAIL,
                        f"axiom not verified: {a.status}")
    run.counts["axiom_evaluations"] = eval_total
    run.counts["axiom_pass"] = eval_pass
    run.counts["axiom_fail"] = eval_fail
    run.counts["axiom_not_applicable"] = eval_na
    run.counts["axiom_not_verified"] = eval_nv
    breakdown = (f"evaluated={eval_total} PASS={eval_pass} FAIL={eval_fail} "
                 f"NOT_APPLICABLE={eval_na} NOT_VERIFIED={eval_nv}")
    if gate_fail == 0 and eval_nv == 0:
        run.add("axioms", "all_applicable_axioms_pass", CHECK_PASS, breakdown)
    else:
        run.add("axioms", "all_applicable_axioms_pass", CHECK_FAIL,
                f"{gate_fail} gate failures; {breakdown}")


def _rejection_keys(pairs) -> set:
    """Normalize (rule_id, source_location) pairs for rejection comparison.

    The engine and the reference use slightly different rule spellings for the
    same parse rejection ('parse' vs 'parse-error'); they are the same error
    family for classification purposes. Everything else must match exactly.
    """
    keys = set()
    for rule, loc in pairs:
        rule = str(rule)
        norm = "parse" if "parse" in rule else rule
        keys.add((norm, str(loc)))
    return keys


def _stage_independent(run: VerificationRun, corpus_dir: str) -> None:
    """Independent-reference re-execution over the whole corpus.

    V2 NO-SKIP ACCOUNTING — a disagreement must never disappear from the
    denominator without an explicit, documented reason. Every corpus fixture
    lands in exactly one bucket, and the stage asserts the invariant::

        corpus_fixtures = matching + divergent + unsupported + unexecuted
                           + reference_errors + engine_crashes

    Buckets:
      * ``matching``/``divergent`` (within ``fully_compared``): both engines
        EXECUTED the fixture -> the COMPLETE normalized outputs are compared
        (status, full operation trace, consumption/production/remaining,
        declared counts, findings, locations); any disagreement is a
        divergence and fails this stage.
      * ``unsupported``: both engines REJECTED as UNSUPPORTED — coverage is
        recorded explicitly and excluded from agreement per rule (4); it is
        NEVER counted as agreement.
      * ``unexecuted``: both engines rejected with the SAME error
        classification and locations — agreement on rejection, but there is
        no execution to compare, so it is NEVER counted as a verified match.
      * any ONE-SIDED outcome (one engine executes, the other rejects) or an
        error-classification mismatch is a genuine DIVERGENCE (fails stage).
      * ``reference_errors``/``engine_crashes``: a crash is never an
        agreement — reference crash => INCOMPLETE, engine crash => FAIL.
    """
    fixtures = sorted(Path(corpus_dir).glob("*.json"))
    corpus_size = len(fixtures)
    fully_compared = 0
    matching = 0
    divergent = 0
    unsupported = 0
    unexecuted = 0
    reference_errors = 0
    engine_crashes = 0
    disagreements: List[Dict[str, Any]] = []

    for f in fixtures:
        fx = load_fixture(f)
        try:
            tr = verify_text(fx.input, pid=fx.fixture_id)
        except Exception as exc:  # engine must never crash: FAIL, stay accounted
            engine_crashes += 1
            disagreements.append({
                "fixture_id": fx.fixture_id, "kind": "engine-crash",
                "detail": f"{type(exc).__name__}: {exc}"})
            run.add("independent", f"{fx.fixture_id}:engine-crash", CHECK_FAIL,
                    f"{type(exc).__name__}: {exc}")
            continue
        try:
            ref = verify_independent(fx.input, pid=fx.fixture_id)
        except Exception as exc:  # reference crash: unaccounted -> INCOMPLETE
            reference_errors += 1
            disagreements.append({
                "fixture_id": fx.fixture_id, "kind": "reference-crash",
                "detail": f"{type(exc).__name__}: {exc}"})
            continue

        p_exec = tr.status in (Status.VERIFIED_PASS.value, Status.VERIFIED_FAIL.value)
        r_exec = ref.status in (Status.VERIFIED_PASS.value, Status.VERIFIED_FAIL.value)

        if p_exec and r_exec:
            # Both executed: FULL normalized comparison (spec section 7) —
            # operation sequence, source locations, consumption, production,
            # remaining stitches, per-round endings, declared counts,
            # root-cause relationships, findings, overall status.
            fully_compared += 1
            ok, diffs = compare_normalized(tr, ref)
            if ok:
                matching += 1
            else:
                divergent += 1
                detail = "; ".join(str(d) for d in diffs[:6])
                disagreements.append({
                    "fixture_id": fx.fixture_id,
                    "kind": "full-comparison", "detail": detail})
                run.add("independent", fx.fixture_id, CHECK_FAIL, detail)
            continue

        if tr.status == Status.UNSUPPORTED.value and ref.status == Status.UNSUPPORTED.value:
            # Rule (4): both reject as unsupported. Recorded explicitly;
            # excluded from agreement, never silently dropped, never counted
            # as a match.
            unsupported += 1
            disagreements.append({
                "fixture_id": fx.fixture_id, "kind": "both-unsupported",
                "detail": "both engines UNSUPPORTED — coverage recorded, "
                          "excluded from agreement (rule 4)"})
            continue

        if not p_exec and not r_exec:
            # Both reject: compare error classification + locations.
            p_keys = _rejection_keys(
                [(fnd.rule_id, fnd.source_location) for fnd in tr.findings])
            r_keys = _rejection_keys(
                [(fnd.rule_id, fnd.source_location) for fnd in ref.findings])
            if tr.status == ref.status and p_keys == r_keys:
                unexecuted += 1
                disagreements.append({
                    "fixture_id": fx.fixture_id, "kind": "both-reject-agree",
                    "detail": f"both {tr.status} with matching error "
                              "classification/locations — no execution to "
                              "compare (not a verified match)"})
            else:
                divergent += 1
                detail = (f"prod={tr.status}/{sorted(p_keys)} "
                          f"ref={ref.status}/{sorted(r_keys)}")
                disagreements.append({
                    "fixture_id": fx.fixture_id,
                    "kind": "rejection-mismatch", "detail": detail})
                run.add("independent", f"{fx.fixture_id}:rejection", CHECK_FAIL,
                        detail)
            continue

        # One side executed, the other rejected: genuine disagreement — it
        # stays in the denominator and fails this stage.
        divergent += 1
        detail = f"production={tr.status} reference={ref.status}"
        disagreements.append({
            "fixture_id": fx.fixture_id, "kind": "one-sided", "detail": detail})
        run.add("independent", f"{fx.fixture_id}:one-sided", CHECK_FAIL, detail)

    invariant = (corpus_size == matching + divergent + unsupported
                 + unexecuted + reference_errors + engine_crashes)
    if not invariant:
        # An accounting bug would silently drop fixtures: fail loudly.
        divergent += 1
        run.add("independent", "accounting-invariant", CHECK_FAIL,
                f"corpus={corpus_size} != matching={matching} + "
                f"divergent={divergent} + unsupported={unsupported} + "
                f"unexecuted={unexecuted} + ref_errors={reference_errors} + "
                f"engine_crashes={engine_crashes}")

    # Legacy metric keys (consumed by scoring + MD report):
    #   total = fixtures fully compared, agree = matching, mismatch = divergent
    run.counts["independent_total"] = fully_compared
    run.counts["independent_agree"] = matching
    run.counts["independent_mismatch"] = divergent
    # V2 explicit coverage/bucket disclosure:
    run.counts["independent_corpus"] = corpus_size
    run.counts["independent_fully_compared"] = fully_compared
    run.counts["independent_divergent"] = divergent
    run.counts["independent_unsupported"] = unsupported
    run.counts["independent_unexecuted"] = unexecuted
    run.counts["independent_reference_errors"] = reference_errors
    run.counts["independent_engine_crashes"] = engine_crashes
    run.counts["independent_coverage_pct"] = (
        round(100.0 * fully_compared / corpus_size, 2) if corpus_size else 0.0)
    run.counts["independent_disagreements"] = json.dumps(disagreements)

    bucket_line = (f"corpus={corpus_size} fully_compared={fully_compared} "
                   f"matching={matching} divergent={divergent} "
                   f"unsupported={unsupported} unexecuted={unexecuted} "
                   f"ref_errors={reference_errors} "
                   f"engine_crashes={engine_crashes} "
                   f"(invariant: total = matching + divergent + unsupported "
                   f"+ unexecuted + ref_errors + engine_crashes -> "
                   f"{'holds' if invariant else 'BROKEN'})")
    if reference_errors:
        run.add("independent", "reference_agreement", CHECK_INCOMPLETE,
                f"{bucket_line}; reference crashed on "
                f"{reference_errors} fixture(s) — required verification "
                "incomplete")
    elif divergent or engine_crashes or not invariant:
        run.add("independent", "reference_agreement", CHECK_FAIL, bucket_line)
    else:
        run.add("independent", "reference_agreement", CHECK_PASS, bucket_line)


def _stage_canonical(run: VerificationRun, corpus_dir: str) -> None:
    report = verify_corpus(corpus_dir, required=True)
    # Corpus-level errors (duplicate fixture IDs, unreadable corpus, ...) are
    # mandatory failures in addition to per-fixture results.
    corpus_error_checks = []
    for err in report.errors:
        corpus_error_checks.append(
            Check("canonical", "corpus_integrity", CHECK_FAIL, err))
    fails = [r for r in report.results if r.status != Status.VERIFIED_PASS.value]
    if not fails and not corpus_error_checks:
        run.add("canonical", "engine_vs_fixture", CHECK_PASS, f"{len(report.results)} fixtures")
    else:
        for c in corpus_error_checks:
            run.checks.append(c)
        for r in fails:
            run.add("canonical", r.fixture_id, CHECK_FAIL, r.detail)


def _stage_cross_entry_point(run: VerificationRun, corpus_dir: str) -> None:
    fixtures = sorted(Path(corpus_dir).glob("*.json"))
    loaded = [load_fixture(f) for f in fixtures]
    # One spawned worker serves the whole batch (respawned on timeout);
    # every fixture still executes in a separate process from this one.
    iso_results = run_isolated_engine_many(
        [fx.input for fx in loaded], exec_timeout=10.0, spawn=True)
    mism = 0
    checked = 0
    for fx, iso in zip(loaded, iso_results, strict=True):
        api = verify_text(fx.input, pid=fx.fixture_id)
        checked += 1
        # API (in-process) vs isolated spawned process must agree exactly on
        # status, ending count AND the complete normalized step-by-step trace
        # (spec §16: complete normalized outputs, not final counts).
        if iso.status != "SUCCESS":
            mism += 1
            run.add("cross_entry_point", fx.fixture_id, CHECK_FAIL,
                    f"isolated worker status={iso.status}")
            continue
        if iso.verdict != api.status or iso.payload != api.ending_count:
            mism += 1
            run.add("cross_entry_point", fx.fixture_id, CHECK_FAIL,
                    f"api={api.ending_count}/{api.status} "
                    f"isolated={iso.payload}/{iso.verdict}")
            continue
        api_steps = [s.to_dict() for s in api.steps]
        if iso.trace != api_steps:
            mism += 1
            run.add("cross_entry_point", fx.fixture_id, CHECK_FAIL,
                    f"normalized step trace diverges "
                    f"(api={len(api_steps)} steps, isolated="
                    f"{len(iso.trace) if isinstance(iso.trace, list) else 'None'}")
    run.counts["cross_entry_checked"] = checked
    if mism == 0:
        run.add("cross_entry_point", "api_vs_isolated_process", CHECK_PASS,
                f"{checked} fixtures agree on complete normalized traces "
                f"across in-process API and spawned process")
    else:
        run.add("cross_entry_point", "api_vs_isolated_process", CHECK_FAIL,
                f"{mism}/{checked} fixtures disagree")


def _stage_production_entry_points(run: VerificationRun) -> None:
    """Execute every required production entry point and compare complete
    normalized outputs (spec §16).

    * executed + full parity  -> CHECK_PASS
    * executed but divergence -> CHECK_FAIL (a required check failed)
    * not executed            -> CHECK_INCOMPLETE (missing evidence must
      never become a pass; the final verdict becomes
      MACHINE_VERIFICATION_INCOMPLETE)
    """
    from .entry_points import SAMPLE_PATTERN, check_entry_points

    try:
        results = check_entry_points(SAMPLE_PATTERN)
    except Exception as exc:  # noqa: BLE001 - a crash is honest INCOMPLETE
        run.add("production_entry_point", "all_entry_points", CHECK_INCOMPLETE,
                f"entry-point execution raised {type(exc).__name__}: {exc}")
        return
    for check in results:
        if check.executed and check.parity:
            run.add("production_entry_point", check.name, CHECK_PASS,
                    f"complete normalized output parity ({check.engine_status})")
        elif check.executed:
            run.add("production_entry_point", check.name, CHECK_FAIL,
                    check.detail or "normalized output divergence")
        else:
            run.add("production_entry_point", check.name, CHECK_INCOMPLETE,
                    f"not executed: {check.detail or 'no detail'}")
    run.counts["production_entry_points_total"] = len(results)
    run.counts["production_entry_points_executed"] = sum(
        1 for c in results if c.executed and c.parity
    )


def _stage_root_cause(run: VerificationRun) -> None:
    r1 = reg.reg_multiple_root_cause_retained()
    r2 = reg.reg_multi_root_propagation()
    for r in (r1, r2):
        run.add("root_cause", r.name, CHECK_PASS if r.passed else CHECK_FAIL, r.detail)


def _stage_regression(run: VerificationRun) -> None:
    passed = 0
    failed = 0
    # two regressions need temp dirs; build them here.
    tmp = tempfile.mkdtemp(prefix="engver_")
    missing = os.path.join(tmp, "does_not_exist_xyz")
    r_missing = reg.reg_missing_corpus_not_skipped(missing)
    # build a 2-fixture corpus
    cdir = os.path.join(tmp, "corpus2")
    os.makedirs(cdir, exist_ok=True)
    # reuse the canonical fixture set if present, else synthesize two
    import shutil
    src = Path("tests/verification/fixtures")
    if src.exists():
        for i, fl in enumerate(sorted(src.glob('*.json'))[:2]):
            shutil.copy(fl, os.path.join(cdir, f"fx{i}.json"))
    else:
        from .fixtures import generate_fixture, save_fixture
        save_fixture(generate_fixture("fx0", "R1: mr 6\nR2: sc *6"), os.path.join(cdir, "fx0.json"))
        save_fixture(generate_fixture("fx1", "R1: mr 8\nR2: inc *8"), os.path.join(cdir, "fx1.json"))
    r_disp = reg.reg_patterns_disappearing_gate_fails(cdir)

    rest = [fn for fn in reg.ALL_REGRESSIONS
            if fn.__name__ not in ("reg_missing_corpus_not_skipped",
                                   "reg_patterns_disappearing_gate_fails")]
    for fn in rest:
        r = fn()
        if r.passed:
            passed += 1
        else:
            failed += 1
        run.add("regression", r.name, CHECK_PASS if r.passed else CHECK_FAIL, r.detail)
    for r in (r_missing, r_disp):
        if r.passed:
            passed += 1
        else:
            failed += 1
        run.add("regression", r.name, CHECK_PASS if r.passed else CHECK_FAIL, r.detail)
    run.counts["regression_total"] = passed + failed
    run.counts["regression_passed"] = passed
    run.counts["regression_failed"] = failed


def _stage_timeout(run: VerificationRun) -> None:
    for fn in (reg.reg_timeout_terminates, reg.reg_no_orphan_processes, reg.reg_windows_spawn_compatible):
        r = fn()
        run.add("timeout", r.name, CHECK_PASS if r.passed else CHECK_FAIL, r.detail)


def _stage_determinism(run: VerificationRun, corpus_dir: str) -> None:
    fixtures = sorted(Path(corpus_dir).glob("*.json"))
    incon = 0
    for f in fixtures:
        fx = load_fixture(f)
        d = check_determinism(fx.input, reps=3)
        if not d.consistent:
            incon += 1
            run.add("determinism", fx.fixture_id, CHECK_FAIL, d.detail)
    if incon == 0:
        run.add("determinism", "all_fixtures_deterministic", CHECK_PASS, f"{len(fixtures)} fixtures")
    run.counts["determinism_fixtures"] = len(fixtures)
    # Axiom A10 is verified here through actual deterministic normalized-output comparison.
    if incon == 0:
        run.add("axioms", "A10_determinism", CHECK_PASS,
                f"{len(fixtures)} fixtures bit-identical across 3 runs")
    else:
        run.add("axioms", "A10_determinism", CHECK_FAIL, f"{incon} fixtures non-deterministic")


def _compute_metrics(run: VerificationRun) -> Scoring:
    s = Scoring()
    # axiom compliance: based on ACTUAL evaluations, not fixtures
    ep = run.counts.get("axiom_pass", 0)
    ef = run.counts.get("axiom_fail", 0)
    ena = run.counts.get("axiom_not_applicable", 0)
    etot = run.counts.get("axiom_evaluations", 0)
    applicable = ep + ef
    s.axiom_compliance_pct = (100.0 * ep / applicable) if applicable else 0.0
    if run.counts.get("axiom_not_verified", 0) or etot == 0:
        s.metric_completeness = "NOT_VERIFIED"

    # independent arithmetic agreement (full normalized comparison)
    tot = run.counts.get("independent_total", 0)
    agr = run.counts.get("independent_agree", 0)
    s.independent_arithmetic_agreement_pct = (100.0 * agr / tot) if tot else 0.0

    # canonical regression pass rate
    rt = run.counts.get("regression_total", 0)
    rp = run.counts.get("regression_passed", 0)
    s.canonical_regression_pass_rate = (100.0 * rp / rt) if rt else 0.0

    # cross entry point (includes production entry-point parity checks)
    ce = [c for c in run.checks
          if c.category in ("cross_entry_point", "production_entry_point")]
    s.cross_entry_point_consistency_pct = 100.0 if ce and all(c.status == CHECK_PASS for c in ce) else 0.0

    # corpus coverage
    cf = run.counts.get("corpus_fixtures", 0)
    cv = run.counts.get("corpus_verified_pass", 0)
    s.corpus_verification_coverage = (100.0 * cv / cf) if cf else 0.0

    # determinism
    de = [c for c in run.checks if c.category == "determinism"]
    s.deterministic_reproducibility_rate = 100.0 if de and all(c.status == CHECK_PASS for c in de) else 0.0

    # Operation coverage: distinguish SUPPORTED-op coverage from UNKNOWN-op rejection.
    registry = set(list_supported())
    supported_exercised: set = set()
    unknown_fixtures = 0
    unknown_rejected = 0
    try:
        from .parser import parse_pattern
        fxs = sorted(Path(run.corpus_dir or "tests/verification/fixtures").glob("*.json"))
    except Exception:
        fxs = []
    for f in fxs:
        try:
            fx = load_fixture(f)
            pat = parse_pattern(fx.input, pid=fx.fixture_id)
        except Exception:
            continue
        names = {st.name for r in pat.rounds for st in r.steps}
        supported_exercised |= (names & registry)
        unknown = names - registry - {"rep", "group"}
        if unknown:
            unknown_fixtures += 1
            tr = verify_text(fx.input, pid=fx.fixture_id)
            if tr.status in ("UNSUPPORTED", "EXECUTION_ERROR"):
                unknown_rejected += 1
    s.supported_operation_coverage_pct = (
        100.0 * len(supported_exercised) / len(registry)) if registry else 0.0
    s.unknown_operation_rejection_pct = (
        100.0 * unknown_rejected / unknown_fixtures) if unknown_fixtures else 0.0
    if not registry:
        s.metric_completeness = "NOT_VERIFIED"

    # execution reliability
    execs = [c for c in run.checks if c.category in
             ("timeout", "cross_entry_point", "canonical",
              "production_entry_point")]
    errs = [c for c in execs if c.status == CHECK_FAIL]
    s.execution_reliability = 100.0 * (len(execs) - len(errs)) / len(execs) if execs else 0.0
    return s


def _stage_release_artifacts(run: VerificationRun, out_dir: str) -> None:
    """Verify the canonical, pre-existing release artifacts that must ship with the
    verification subsystem. The machine-generated reports produced by this run are
    validated separately by the step-8 report-consistency re-read (which also
    asserts the final verdict is present and identical in JSON and Markdown)."""
    # Canonical authoritative axiom specification (must exist and be non-empty).
    axiom_doc = Path("docs/verification/ENGINE_VERIFICATION_AXIOMS.md")
    if not axiom_doc.exists() or axiom_doc.stat().st_size == 0:
        run.add("release_artifacts", "canonical_axiom_doc", CHECK_FAIL,
                f"missing or empty: {axiom_doc}")
    else:
        run.add("release_artifacts", "canonical_axiom_doc", CHECK_PASS, str(axiom_doc))
    # Fixture corpus must be present and non-empty (the required verification corpus).
    corpus = Path(run.corpus_dir)
    if not corpus.exists() or not any(corpus.glob("*.json")):
        run.add("release_artifacts", "fixture_corpus", CHECK_FAIL,
                f"missing or empty corpus: {corpus}")
    else:
        run.add("release_artifacts", "fixture_corpus", CHECK_PASS, f"{run.corpus_dir}")


# ---- report generation ------------------------------------------------------

def _write_reports(run: VerificationRun, out_dir: str,
                   corpus_results: List[dict]) -> List[str]:
    """Write every report, capturing per-file failures instead of raising.

    Returns the list of report-generation problems (empty = all written).
    A report that cannot be generated is machine evidence: the caller
    records it as a FAIL check so the final verdict can never be PASS while
    required reporting is broken.
    """
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    scores: Scoring = _compute_metrics(run)
    run.metrics = scores.to_dict()
    errors: List[str] = []

    def _safe(name: str, render) -> None:
        try:
            (out / name).write_text(render(), encoding="utf-8")
        except Exception as exc:  # noqa: BLE001 - captured as machine evidence
            errors.append(f"{name}: {type(exc).__name__}: {exc}")

    # 1. Axioms
    _safe("ENGINE_VERIFICATION_AXIOMS.md", lambda: _render_axioms(run))
    # 2. Unification
    _safe("ENGINE_UNIFICATION_REPORT.md", lambda: _render_unification(run))
    # 3. Independent
    _safe("ENGINE_INDEPENDENT_VERIFICATION_REPORT.md",
          lambda: _render_independent(run))
    # 4. Regression
    _safe("ENGINE_REGRESSION_REPORT.md", lambda: _render_regression(run))
    # 5. Corpus
    _safe("ENGINE_CORPUS_INTEGRITY_REPORT.md",
          lambda: _render_corpus(run, corpus_results))
    # 6. Determinism
    _safe("ENGINE_DETERMINISM_REPORT.md", lambda: _render_determinism(run))
    # 7. Final
    _safe("ENGINE_FINAL_MACHINE_VERIFICATION_REPORT.md",
          lambda: _render_final(run))
    # Machine-readable full result (single source of truth for the verdict).
    try:
        (out / "verification.json").write_text(
            json.dumps(run.to_dict(), indent=2), encoding="utf-8")
    except Exception as exc:  # noqa: BLE001
        errors.append(f"verification.json: {type(exc).__name__}: {exc}")
    return errors


def _render_axioms(run: VerificationRun) -> str:
    lines = ["# Engine Verification Axioms", "",
             f"Verdict: **{run.verdict}**", "",
             "Machine-checkable axioms for crochet stitch arithmetic and validation. Each axiom is "
             "evaluated by `src/crochet_checker/verification/axioms`-driven code (`engine.py`) and "
             "must be executable, not a prose assumption.",
             "", "## Axiom index", "",
             "| ID | Statement |", "|----|-----------|"]
    axioms = [
        ("A1", "Stitch conservation with separated quantities: remaining_input_after = "
               "remaining_input_before - consumed_input; produced_output = sum(operation outputs); "
               "next_round_working_count = produced_output (never remaining + produced)."),
        ("A2", "Increase semantics: consume 1, produce 2, net +1 (generalized)."),
        ("A3", "Decrease semantics: consume 2, produce 1, net -1 (generalized)."),
        ("A4", "Repeat semantics: total = per-repeat × N; no silent discard at boundaries."),
        ("A5", "Round closure: a closed round consumes exactly the available stitches."),
        ("A6", "Declared count consistency: declared ending = calculated ending."),
        ("A7", "Dependency integrity: downstream receives actual (not declared) predecessor ending."),
        ("A8", "Root-cause integrity: derived errors retain upstream root-cause identifiers."),
        ("A9", "Unsupported-operation safety: unknown ops yield explicit UNSUPPORTED, never PASS."),
        ("A10", "Determinism: identical inputs/config yield identical normalized results."),
        ("A11", "No false success: exceptions/timeouts/parse failures are never a clean result."),
        ("A12", "Source traceability: every finding carries source, rule, evidence, calculation."),
    ]
    for aid, stmt in axioms:
        lines.append(f"| {aid} | {stmt} |")
    lines += ["", f"Engine version: {ENGINE_VERSION}  Axiom version: {AXIOM_VERSION}", ""]

    # Per-run axiom evaluation summary. Each check is classified as PASS / FAIL /
    # NOT_APPLICABLE / NOT_VERIFIED. Expected vs unexpected failures are reported
    # explicitly: a negative fixture (one whose spec predicts a failure) is a
    # verification SUCCESS only when the observed failure matches its independently
    # derived specification. An UNEXPECTED axiom failure is never relabeled a success.
    lines += ["", "## Axiom evaluation (this run)", ""]
    ax = [c for c in run.checks if c.category == "axioms"]
    if ax:
        lines.append("| Axiom | Result | Detail |")
        lines.append("|--------|--------|--------|")
        for c in ax:
            lines.append(f"| {c.name} | {c.status} | {c.detail} |")
    else:
        lines.append("(no axiom checks recorded for this run)")
    lines += ["", "Expected vs unexpected failures: a negative fixture is a verification "
                "SUCCESS only when its expected failure matches an independently-derived "
                "specification (see corpus integrity report). An UNEXPECTED axiom failure "
                "is always reported as a failure and is never relabeled a success.", ""]
    return "\n".join(lines)


def _render_unification(run: VerificationRun) -> str:
    """Render the unification report from ACTUAL executed checks.

    An entry point is only listed as unified when its production-entry-point
    parity check actually executed and passed in this run. Anything not
    executed is reported explicitly so the gate never claims premature
    unification (spec §16).
    """
    ep_checks = [c for c in run.checks
                 if c.category == "production_entry_point"]
    wired = [(c.name, c.detail) for c in ep_checks if c.status == CHECK_PASS]
    not_wired = [
        f"{c.name}: {c.detail}"
        for c in ep_checks if c.status != CHECK_PASS
    ]
    labels = {
        "cli": "CLI (`crochet-check check --json`)",
        "python_api": "Python API (`api.check_pattern_sync`)",
        "pdf_extraction": "PDF extraction pipeline (`pdf.extraction.verify_pdf`)",
        "web_batch": "Web/HTTP batch endpoint (`POST /api/verify/batch`)",
        "visualizer_export": "Interactive visualizer export (`visualization.export`)",
        "process_isolated": "Process-isolated execution (`run_isolated_engine`)",
    }
    lines = ["# Engine Unification Report", "",
             f"Verdict: **{run.verdict}**", "",
             "## Authoritative canonical engine",
             "Single deterministic stitch-count engine: "
             "`src/crochet_checker/verification/engine.py` with the authoritative operation "
             "registry in `operations.py`. One execution model, one count-propagation model, "
             "one root-cause model.",
             "", "## Production entry points verified as unified",
             ""] + [
             f"- {labels.get(name, name)}: **VERIFIED_PASS** — {detail}"
             for name, detail in wired
             ] + [
             "", "## Production entry points NOT verified as unified (reported, not claimed)",
             ""] + [f"- {x}" for x in not_wired] + [
             "", "Every unified entry point above was executed in this run and its COMPLETE "
             "normalized engine output (status, steps, findings, axioms, counts) was compared "
             "for exact equality with the in-process API. Unverified paths are listed "
             "explicitly so the release gate never claims premature unification.", ""]
    return "\n".join(lines)


def _render_independent(run: VerificationRun) -> str:
    counts = run.counts
    lines = ["# Independent Reference Verification Report", "",
             f"Verdict: **{run.verdict}**", "",
             "The independent reference verifier (`reference.py`) re-implements stitch arithmetic "
             "from first principles and does NOT call the canonical engine or share its registry.",
             "",
             "## Bucket accounting (no silent skips — every fixture is accounted for)",
             "",
             f"- corpus fixtures: {counts.get('independent_corpus', 0)}",
             f"- fully compared (both executed, complete normalized comparison): "
             f"{counts.get('independent_fully_compared', 0)}",
             f"- matching: {counts.get('independent_agree', 0)}",
             f"- divergent: {counts.get('independent_divergent', 0)}",
             f"- unsupported (both UNSUPPORTED, rule 4 exclusion — never agreement): "
             f"{counts.get('independent_unsupported', 0)}",
             f"- unexecuted (both rejected with identical classification — never a "
             f"verified match): {counts.get('independent_unexecuted', 0)}",
             f"- reference errors: {counts.get('independent_reference_errors', 0)}",
             f"- engine crashes: {counts.get('independent_engine_crashes', 0)}",
             f"- execution coverage: {counts.get('independent_coverage_pct', 0)}% of corpus",
             f"- invariant: {counts.get('independent_corpus', 0)} = matching + divergent "
             "+ unsupported + unexecuted + ref_errors + engine_crashes",
             "",
             "## Every recorded disagreement / exclusion (with reason)", ""]
    try:
        records = json.loads(counts.get("independent_disagreements") or "[]")
    except (TypeError, ValueError):
        records = []
    for r in records:
        lines.append(f"- [{r.get('kind')}] {r.get('fixture_id')}: {r.get('detail')}")
    if not records:
        lines.append("- (none)")
    lines += ["", "## Check-level failures (must be empty for PASS)", ""]
    for c in run.checks:
        if c.category == "independent" and c.status == CHECK_FAIL:
            lines.append(f"- {c.name}: {c.detail}")
    if not any(c.category == "independent" and c.status == CHECK_FAIL for c in run.checks):
        lines.append("- (none)")
    return "\n".join(lines) + "\n"


def _render_regression(run: VerificationRun) -> str:
    lines = ["# Engine Regression Report", "",
             f"Verdict: **{run.verdict}**", "",
             f"Regression tests: {run.counts.get('regression_passed')}/"
             f"{run.counts.get('regression_total')} passed.",
             "", "Each corrected defect has an executable regression check:", ""]
    for c in run.checks:
        if c.category == "regression":
            lines.append(f"- [{c.status}] {c.name}: {c.detail}")
    return "\n".join(lines) + "\n"


def _render_corpus(run: VerificationRun, corpus_results: List[dict]) -> str:
    lines = ["# Corpus Integrity Report", "",
             f"Verdict: **{run.verdict}**", "",
             f"Fixtures: {run.counts.get('corpus_fixtures')}  "
             f"Verified pass: {run.counts.get('corpus_verified_pass')}",
             "", "Per-fixture status:", ""]
    for r in corpus_results:
        lines.append(f"- {r.get('fixture_id')}: {r.get('status')} "
                     f"(exp={r.get('expected_status')} got={r.get('actual_status')}) {r.get('detail','')}")
    return "\n".join(lines) + "\n"


def _render_determinism(run: VerificationRun) -> str:
    lines = ["# Determinism Report", "",
             f"Verdict: **{run.verdict}**", "",
             f"Fixtures checked: {run.counts.get('determinism_fixtures')}",
             "", "Axiom A10: identical inputs + config + engine version yield identical normalized results.",
             "", "Results:"]
    for c in run.checks:
        if c.category == "determinism":
            lines.append(f"- [{c.status}] {c.name}: {c.detail}")
    return "\n".join(lines) + "\n"


def _render_final(run: VerificationRun) -> str:
    lines = ["# Final Machine Verification Report", "",
             f"Verdict: **{run.verdict}**", "",
             f"Scope: {run.scope}", "",
             f"Engine version: {ENGINE_VERSION}", f"Axiom version: {AXIOM_VERSION}",
             f"Verification timestamp: {run.timestamp}", "",
             "## Metrics (objective, reported separately)", ""]
    for k, v in run.metrics.items():
        lines.append(f"- {k}: {v}")
    lines += ["", "## Counts", ""]
    for k, v in run.counts.items():
        lines.append(f"- {k}: {v}")
    lines += ["", "## Platform status", ""]
    for k, v in run.platform_status.items():
        lines.append(f"- {k}: {v}")
    lines += ["", "## Checks", ""]
    for c in run.checks:
        lines.append(f"- [{c.status}] {c.category}/{c.name}: {c.detail}")
    return "\n".join(lines) + "\n"


# ---- platform verification -------------------------------------------------

REQUIRED_PLATFORMS = ("linux", "windows", "macos")


def _platform_key() -> str:
    s = platform.system().lower()
    return "macos" if s == "darwin" else s


def _source_revision() -> str:
    """Best-effort deterministic source revision; never a hand-supplied value."""
    try:
        out = subprocess.run(["git", "rev-parse", "HEAD"], cwd=os.getcwd(),
                             capture_output=True, text=True, timeout=10)
        if out.returncode == 0 and out.stdout.strip():
            return out.stdout.strip()
    except Exception:
        pass
    return "unknown"


def _fixture_corpus_hash(corpus_dir: str) -> str:
    h = hashlib.sha256()
    for f in sorted(Path(corpus_dir).glob("*.json")):
        # Normalize line endings before hashing: corpus identity is the JSON
        # text content, not the checkout's incidental LF/CRLF convention
        # (Windows checkouts may materialize CRLF). Without this, identical
        # corpora hash differently per platform and cross-platform
        # consistency falsely rejects genuine same-commit evidence.
        data = f.read_bytes().replace(b"\r\n", b"\n").replace(b"\r", b"\n")
        h.update(data)
    return "sha256:" + h.hexdigest()


def _build_platform_artifact(run: VerificationRun, platform_name: str,
                             corpus_dir: str) -> Dict[str, Any]:
    """Machine-generated artifact (schema v2) for one platform.

    Carries AUTHENTIC execution evidence — every field is recorded from the
    live environment or this run's actual results, never hand-supplied:
    detected OS, runner identity, CI run/job ids, source revision, engine and
    axiom versions, fixture corpus hash, the full test summary, this
    platform's verdict, and a generation timestamp.
    """
    fails = [c for c in run.checks if c.status == CHECK_FAIL]
    inc = [c for c in run.checks if c.status == CHECK_INCOMPLETE]
    if fails:
        platform_verdict = FinalVerdict.MACHINE_VERIFIED_FAIL.value
    elif inc:
        platform_verdict = FinalVerdict.MACHINE_VERIFICATION_INCOMPLETE.value
    else:
        platform_verdict = FinalVerdict.MACHINE_VERIFIED_PASS.value

    fixture_hashes = []
    try:
        for f in sorted(Path(corpus_dir).glob("*.json")):
            data = json.loads(f.read_text(encoding="utf-8"))
            fixture_hashes.append(data.get("input_hash", input_hash(f.read_text(encoding="utf-8"))))
    except Exception:
        pass

    env = os.environ
    is_ci = str(env.get("CI", "")).strip().lower() in ("1", "true", "yes")
    runner_identity = (
        env.get("RUNNER_NAME")
        or env.get("CI_RUNNER_DESCRIPTION")
        or platform.node()  # local runs record the actual host, not nothing
        or ""
    )
    summary = {
        "total": len(run.checks),
        "passed": len([c for c in run.checks if c.status == CHECK_PASS]),
        "failed": len(fails),
        "incomplete": len(inc),
    }

    return {
        "schema_version": 2,
        "platform": platform_name,
        # Runtime-detected OS: the JSON "platform" label is NEVER trusted
        # alone — aggregation cross-checks it against this detection.
        "detected_os": {
            "system": platform.system(),
            "release": platform.release(),
            "machine": platform.machine(),
            "python": platform.python_version(),
        },
        "execution_context": "ci" if is_ci else "local",
        "runner": {
            "identity": runner_identity,
            "hostname": platform.node(),
            "is_ci": is_ci,
            # RUNNER_OS as reported by the CI runner itself ("" locally):
            # the platform identity of the job that executed this run.
            "os": (env.get("RUNNER_OS") or ""),
        },
        "ci": {
            # Empty for local runs: local evidence can never satisfy the
            # cross-platform aggregation requirements. In GitHub Actions
            # every field below is recorded from the runner-provided
            # GITHUB_* execution context of THIS workflow run — never
            # hand-supplied — so the aggregate job can re-verify that the
            # artifact belongs to its own trusted run, repository, commit,
            # workflow and job (see _validate_provenance).
            "run_id": (env.get("GITHUB_RUN_ID") or env.get("CI_PIPELINE_ID")
                       or env.get("BUILD_BUILDID") or ""),
            "job_id": (env.get("GITHUB_JOB") or env.get("CI_JOB_ID") or ""),
            "workflow": (env.get("GITHUB_WORKFLOW") or env.get("CI_JOB_NAME") or ""),
            "run_attempt": (env.get("GITHUB_RUN_ATTEMPT") or ""),
            "run_number": (env.get("GITHUB_RUN_NUMBER") or ""),
            "repository": (env.get("GITHUB_REPOSITORY") or ""),
            "repository_id": (env.get("GITHUB_REPOSITORY_ID") or ""),
            "commit_sha": (env.get("GITHUB_SHA") or ""),
            "ref": (env.get("GITHUB_REF") or ""),
            "workflow_ref": (env.get("GITHUB_WORKFLOW_REF") or ""),
        },
        "source_revision": _source_revision(),
        "engine_version": ENGINE_VERSION,
        "axiom_version": AXIOM_VERSION,
        "fixture_corpus_hash": _fixture_corpus_hash(corpus_dir),
        "fixture_hashes": fixture_hashes,
        "test_results": {
            "summary": summary,
            "counts": dict(run.counts),
            "checks": [{"category": c.category, "name": c.name, "status": c.status}
                       for c in run.checks],
        },
        "platform_verdict": platform_verdict,
        "generated_at": run.timestamp,
    }


def _read_artifact(path: Path) -> Optional[Dict[str, Any]]:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


_DETECTED_TO_LABEL = {
    "linux": "linux",
    "windows": "windows",
    "darwin": "macos",
}
_VALID_VERDICTS = {
    FinalVerdict.MACHINE_VERIFIED_PASS.value,
    FinalVerdict.MACHINE_VERIFIED_FAIL.value,
    FinalVerdict.MACHINE_VERIFICATION_INCOMPLETE.value,
}


def _validate_artifact(path: Path, data: Any) -> List[str]:
    """Field-level validation of one artifact for cross-platform aggregation.

    Returns a list of problems (empty = valid). Rejects missing/invalid
    fields, wrong-platform labels (JSON label vs runtime-detected OS),
    missing runner identity, missing CI run/job ids, non-CI execution
    context, missing CI repository/commit-sha/workflow provenance fields,
    malformed revisions/hashes/summaries/timestamps. Structural validity is
    necessary but NOT sufficient: _validate_provenance additionally ties the
    artifact to the trusted GitHub Actions execution context of the current
    run.
    """
    probs: List[str] = []
    name = path.name

    def bad(msg: str) -> None:
        probs.append(f"{name}: {msg}")

    if not isinstance(data, dict):
        bad("artifact is not a JSON object")
        return probs

    if data.get("schema_version") != 2:
        bad(f"missing/invalid schema_version (got {data.get('schema_version')!r}, "
            "expected 2)")
    label = data.get("platform")
    if label not in REQUIRED_PLATFORMS:
        bad(f"invalid platform label {label!r}")
        return probs

    required = ("detected_os", "execution_context", "runner", "ci",
                "source_revision", "engine_version", "axiom_version",
                "fixture_corpus_hash", "test_results", "platform_verdict",
                "generated_at")
    for field_name in required:
        if field_name not in data:
            bad(f"missing required field {field_name!r}")

    # Filename <-> label agreement (the label in the file name must match).
    if name != f"platform-{label}.json":
        bad(f"file name does not match platform label {label!r}")

    # JSON platform label vs runtime-detected OS: never trust the label alone.
    detected = data.get("detected_os") or {}
    sys_name = str(detected.get("system", "")).strip().lower()
    expected = _DETECTED_TO_LABEL.get(sys_name)
    if expected is None:
        bad(f"undetectable/missing OS in detected_os.system "
            f"({detected.get('system')!r})")
    elif expected != label:
        bad(f"wrong platform: label {label!r} but runtime OS detected "
            f"{detected.get('system')!r}")

    # Runner identity must be present.
    runner = data.get("runner") or {}
    if not str(runner.get("identity") or "").strip():
        bad("missing runner identity")

    # Execution context + CI run/job ids: local self-platform evidence can
    # never be promoted into global cross-platform evidence.
    if data.get("execution_context") != "ci":
        bad(f"execution_context is {data.get('execution_context')!r} — only "
            "genuine CI-context artifacts count as cross-platform evidence")
    ci = data.get("ci") or {}
    if not str(ci.get("run_id") or "").strip():
        bad("missing CI run id")
    if not str(ci.get("job_id") or "").strip():
        bad("missing CI job id")

    # Trusted CI provenance fields (structurally required for CI-context
    # artifacts): repository identity, the runner-reported commit SHA and
    # the workflow identity. The aggregate job re-verifies these against its
    # OWN trusted GitHub Actions execution context (_validate_provenance) —
    # a non-empty string here is necessary but never sufficient.
    if data.get("execution_context") == "ci":
        if not str(ci.get("repository") or "").strip():
            bad("missing CI repository identity (ci.repository)")
        csha = str(ci.get("commit_sha") or "")
        if not (len(csha) == 40 and all(c in "0123456789abcdef" for c in csha)):
            bad(f"invalid/missing CI commit sha {csha!r} (expected 40-char "
                "runner-reported GITHUB_SHA)")
        if not str(ci.get("workflow") or "").strip():
            bad("missing CI workflow identity (ci.workflow)")

    # Source revision: a real commit sha (never 'unknown' for aggregation).
    rev = str(data.get("source_revision") or "")
    if not (len(rev) == 40 and all(c in "0123456789abcdef" for c in rev)):
        bad(f"invalid source revision {rev!r} (expected 40-char commit sha)")

    # Versions + corpus hash format.
    if not str(data.get("engine_version") or "").strip():
        bad("missing engine_version")
    if not str(data.get("axiom_version") or "").strip():
        bad("missing axiom_version")
    chash = str(data.get("fixture_corpus_hash") or "")
    if not (chash.startswith("sha256:") and len(chash) > 7 + 32):
        bad(f"invalid fixture_corpus_hash {chash!r}")

    # Full test summary must exist and be internally consistent.
    summary = (data.get("test_results") or {}).get("summary")
    if not isinstance(summary, dict):
        bad("missing test_results.summary")
    else:
        try:
            total = int(summary["total"])
            passed = int(summary["passed"])
            failed = int(summary["failed"])
            incomplete = int(summary["incomplete"])
            if total <= 0:
                bad("test summary total must be > 0")
            if passed + failed + incomplete != total:
                bad(f"inconsistent test summary {summary!r} "
                    f"(passed+failed+incomplete != total)")
        except (KeyError, TypeError, ValueError):
            bad(f"malformed test summary {summary!r}")

    # Platform verdict must be one of the three machine verdicts.
    if data.get("platform_verdict") not in _VALID_VERDICTS:
        bad(f"invalid platform_verdict {data.get('platform_verdict')!r}")

    # Generation timestamp must be a real, non-future ISO timestamp.
    ts = data.get("generated_at")
    try:
        dt = datetime.fromisoformat(str(ts))
        if dt.tzinfo is None:
            bad(f"generated_at {ts!r} lacks timezone info")
        else:
            now = datetime.now(timezone.utc)
            if dt.astimezone(timezone.utc) > now + timedelta(hours=1):
                bad(f"generated_at {ts!r} is in the future (stale/invalid)")
    except (TypeError, ValueError):
        bad(f"unparseable generated_at {ts!r}")

    return probs


# ---- trusted GitHub Actions provenance (authenticated origin) ---------------
#
# Platform artifacts are JSON files: self-reported non-empty ids do NOT by
# themselves establish provenance, and a fabricated artifact could copy every
# expected self-reported value. The aggregate job runs INSIDE the same
# GitHub Actions workflow run as the matrix jobs, so provenance is
# established with GitHub-supported, independently verifiable mechanisms
# (see verification/provenance.py):
#   1. GitHub artifact attestations (actions/attest + `gh attestation
#      verify`): the Fulcio certificate, populated from the job's OIDC token
#      and unforgeable by the workflow, proves the originating run id + run
#      attempt, repository, source commit SHA, workflow identity and workflow
#      file, github-hosted runner — and the verified subject digest proves
#      artifact identity and integrity.
#   2. Trusted GitHub Actions run metadata (REST API with GITHUB_TOKEN):
#      server-side job names and runner labels prove the ACTUAL originating
#      job identity and the ACTUAL runner platform.
#   3. The attested origin record written by the producing job binds the
#      artifact to its matrix job and platform runner OS.
# The artifact JSON's own job_id / runner.os fields are only
# consistency-checked — never accepted as proof of origin. Outside a trusted
# GitHub Actions context provenance cannot be established and is rejected.

# The matrix job (the YAML job id, which is what GITHUB_JOB contains) that is
# allowed to produce platform artifacts. The aggregate job's own artifact is
# aggregation OUTPUT — an aggregate-job artifact can never impersonate a
# platform matrix artifact.
_TRUSTED_CI_JOB_IDS = ("machine-verification",)
# The workflow file that defines the machine-verification jobs. When a
# workflow_ref is recorded/available it must reference this file.
_TRUSTED_WORKFLOW_FILE = ".github/workflows/tests.yml"
# RUNNER_OS values GitHub Actions reports for each required platform.
_RUNNER_OS_TO_LABEL = {"linux": "Linux", "windows": "Windows", "macos": "macOS"}


def _trusted_ci_context(env) -> tuple:
    """Return (context, "") when `env` is a trusted GitHub Actions execution
    context, else (None, reason). Required: GITHUB_ACTIONS=true plus the
    runner-provided run id, run attempt, repository, commit SHA and workflow
    identity."""
    if str(env.get("GITHUB_ACTIONS", "")).strip().lower() != "true":
        return None, ("not running inside GitHub Actions (GITHUB_ACTIONS != "
                      "'true') — the trusted CI execution context is "
                      "unavailable, so CI artifact provenance cannot be "
                      "established")
    run_id = str(env.get("GITHUB_RUN_ID") or "").strip()
    run_attempt = str(env.get("GITHUB_RUN_ATTEMPT") or "").strip()
    repository = str(env.get("GITHUB_REPOSITORY") or "").strip()
    sha = str(env.get("GITHUB_SHA") or "").strip()
    workflow = str(env.get("GITHUB_WORKFLOW") or "").strip()
    missing = [name for name, val in (
        ("GITHUB_RUN_ID", run_id), ("GITHUB_RUN_ATTEMPT", run_attempt),
        ("GITHUB_REPOSITORY", repository),
        ("GITHUB_SHA", sha), ("GITHUB_WORKFLOW", workflow)) if not val]
    if missing:
        return None, ("trusted GitHub Actions context incomplete: runner "
                      f"environment is missing {missing}")
    if not (len(sha) == 40 and all(c in "0123456789abcdef" for c in sha)):
        return None, (f"trusted GitHub Actions context invalid: GITHUB_SHA "
                      f"{sha!r} is not a 40-char commit sha")
    return {
        "run_id": run_id,
        "repository": repository,
        "sha": sha,
        "workflow": workflow,
        "workflow_ref": str(env.get("GITHUB_WORKFLOW_REF") or "").strip(),
        "job": str(env.get("GITHUB_JOB") or "").strip(),
    }, ""


def _validate_provenance(path: Path, data: Any, env=None, *,
                         attestation_runner=None,
                         api_fetcher=None) -> List[str]:
    """Authenticate the ORIGIN of one CI-context artifact.

    Returns provenance problems (empty = provenance authenticated). An
    artifact is accepted only when:
      * this process runs inside the trusted GitHub Actions execution
        context of the current workflow run (GITHUB_* env), and
      * the artifact's self-reported fields are consistent with that context
        (run id, repository, commit SHA, workflow identity, matrix-job
        identity, platform/runner-OS agreement — a claimed job ID or runner
        OS is consistency-checked ONLY, never accepted as proof), and
      * FULL ORIGIN AUTHENTICATION succeeds (verification/provenance.py):
        the GitHub-signed attestation (certificate populated from the job's
        OIDC token) proves the originating run id + attempt, repository,
        source commit SHA, workflow identity and file, github-hosted runner,
        and — via the verified subject digest — artifact identity and
        integrity; the attested origin record binds the artifact to the
        platform matrix job (the aggregate job is rejected); and the trusted
        server-side run metadata shows the platform's actual matrix job
        succeeded in this run/attempt with GitHub's recorded runner label.

    Missing, stale, copied, substituted, modified, misattributed or
    unverifiable evidence is rejected — never assumed.
    """
    if env is None:
        env = os.environ
    probs: List[str] = []
    name = path.name
    label = data.get("platform")

    def bad(msg: str) -> None:
        probs.append(f"{name}: {msg}")

    ctx, reason = _trusted_ci_context(env)
    if ctx is None:
        bad(f"provenance not established — {reason}")
        return probs

    ci = data.get("ci") or {}
    # 1. Expected workflow run: same run id as the trusted current run.
    if str(ci.get("run_id") or "") != ctx["run_id"]:
        bad(f"CI run id {ci.get('run_id')!r} does not match the current "
            f"workflow run {ctx['run_id']!r} (stale or copied artifact)")
    # 2. Repository identity: same repository as the trusted current run.
    if str(ci.get("repository") or "") != ctx["repository"]:
        bad(f"repository identity {ci.get('repository')!r} does not match the "
            f"current repository {ctx['repository']!r}")
    # 3. Commit SHA: the runner-reported GITHUB_SHA of this run.
    csha = str(ci.get("commit_sha") or "")
    if csha != ctx["sha"]:
        bad(f"commit SHA {csha!r} does not match the current workflow commit "
            f"{ctx['sha']!r} (stale, copied or fabricated artifact)")
    # 3b. Self-consistency: the git-derived source revision must agree with
    # the runner-reported commit sha (in a genuine Actions job the checkout
    # is exactly GITHUB_SHA).
    rev = str(data.get("source_revision") or "")
    if rev != csha:
        bad(f"source_revision {rev!r} does not match the recorded CI commit "
            f"sha {csha!r}")
    # 4. Workflow identity: same workflow (name) as the trusted current run.
    if str(ci.get("workflow") or "") != ctx["workflow"]:
        bad(f"workflow identity {ci.get('workflow')!r} does not match the "
            f"current workflow {ctx['workflow']!r}")
    wref = str(ci.get("workflow_ref") or "")
    if ctx["workflow_ref"] and wref and wref != ctx["workflow_ref"]:
        bad(f"workflow_ref {wref!r} does not match the current workflow_ref "
            f"{ctx['workflow_ref']!r}")
    if wref and _TRUSTED_WORKFLOW_FILE not in wref:
        bad(f"workflow_ref {wref!r} does not reference the expected workflow "
            f"file {_TRUSTED_WORKFLOW_FILE!r}")
    # 5. Job identity (consistency only — the proof is the attested origin
    # record + trusted run metadata, NOT this self-reported field): the
    # claimed job must be the platform matrix job. The aggregate job can
    # never impersonate a platform matrix job.
    job = str(ci.get("job_id") or "")
    if job == "machine-verification-aggregate":
        bad("claimed job identity is the aggregate job — an aggregate-job "
            "artifact cannot impersonate a platform matrix artifact")
    elif job not in _TRUSTED_CI_JOB_IDS:
        bad(f"claimed CI job identity {job!r} is not the platform matrix "
            f"job {list(_TRUSTED_CI_JOB_IDS)}")
    # 6. Platform identity: when the runner recorded RUNNER_OS, it must
    # agree with the claimed platform label (consistency only).
    runner_os = str((data.get("runner") or {}).get("os") or "").strip()
    if runner_os and label in _RUNNER_OS_TO_LABEL and \
            runner_os != _RUNNER_OS_TO_LABEL[label]:
        bad(f"runner OS identity {runner_os!r} does not match platform label "
            f"{label!r} (expected {_RUNNER_OS_TO_LABEL[label]!r})")

    # 7. FULL ORIGIN AUTHENTICATION (GitHub-supported mechanisms):
    #    GitHub-signed attestation + attested origin record + trusted
    #    server-side run metadata. This is what proves the actual originating
    #    job and runner platform — the fields above never do.
    from .provenance import authenticate_artifact_origin
    if label in REQUIRED_PLATFORMS:
        probs.extend(authenticate_artifact_origin(
            label, path, env,
            attestation_runner=attestation_runner,
            api_fetcher=api_fetcher))
    else:
        bad(f"unknown platform label {label!r} — origin cannot be "
            "authenticated")
    return probs


def _stage_platform_aggregation(run: VerificationRun, out_dir: str,
                                artifacts_dir: Optional[str],
                                self_platform: bool = False,
                                own_artifact_dir: Optional[str] = None,
                                attestation_runner=None,
                                api_fetcher=None,
                                ) -> None:
    """Write this platform's artifact and aggregate the required-platform matrix.

    Evidence rules (V2, authentic platform evidence + authenticated origin):
      * Missing artifacts -> INCOMPLETE (evidence absent, never PASS).
      * Present-but-invalid artifacts -> FAIL (missing fields, wrong platform
        label vs runtime-detected OS, missing runner/CI ids, local-context
        evidence, malformed revision/hash/summary/timestamp, unparseable
        JSON, duplicate or misnamed files) — rejected evidence fails the
        aggregation, it does not vanish.
      * Authenticated provenance -> an artifact is accepted as genuine CI
        evidence only when _validate_provenance + authenticate_artifact_origin
        PROVE its origin with GitHub-supported mechanisms: the GitHub-signed
        attestation (OIDC-backed certificate: run id + attempt, repository,
        commit SHA, workflow identity and file, github-hosted runner; subject
        digest = artifact identity and integrity), the attested origin record
        (platform matrix job — never the aggregate job — and the platform's
        runner OS), and the trusted server-side run metadata (the platform's
        actual matrix job succeeded in this run/attempt with GitHub's recorded
        runner label). Stale, copied, substituted, modified, misattributed
        or unverifiable artifacts are rejected (FAIL). Self-reported job_id
        or runner OS values are never accepted as proof of origin.
      * Cross-platform inconsistency (source revision / engine / axiom /
        fixture corpus / CI run id / stale timestamps) -> FAIL.
      * A failing platform verdict -> FAIL.
      * A local self-platform run records its own result but the release
        verdict stays INCOMPLETE until all three platforms are present,
        valid and consistent — a local PASS is never a global PASS.

    A platform may only report its own verdict; it cannot claim another's
    success. Records results as checks and in run.platform_status.
    """
    cur = _platform_key()
    artifact = _build_platform_artifact(run, cur, run.corpus_dir)

    art_dir = Path(artifacts_dir) if artifacts_dir else (Path(out_dir) / "artifacts")
    art_dir.mkdir(parents=True, exist_ok=True)
    # Where THIS run's own artifact is written. By default it joins the
    # artifacts dir; an aggregate job passes a separate directory so the
    # freshly generated aggregate output NEVER overwrites a downloaded
    # matrix artifact (e.g. the original Linux matrix result).
    own_dir = Path(own_artifact_dir) if own_artifact_dir else art_dir
    own_dir.mkdir(parents=True, exist_ok=True)
    own_name = f"platform-{cur}.json"
    (own_dir / own_name).write_text(
        json.dumps(artifact, indent=2), encoding="utf-8")
    # In a CI context the producing job ALSO writes an origin record built
    # directly from the runner-provided environment. The workflow attests
    # artifact + origin record together (actions/attest), so both are bound
    # by the same GitHub-signed attestation. Local runs write no origin
    # record: there is no trusted job origin to attest.
    if artifact.get("execution_context") == "ci":
        from .provenance import build_origin_record
        (own_dir / f"origin-{cur}.json").write_text(
            json.dumps(build_origin_record(os.environ), indent=2),
            encoding="utf-8")

    # --- read + validate every artifact on disk -----------------------------
    present: Dict[str, Dict[str, Any]] = {}
    label_probs: Dict[str, List[str]] = {}
    problems: List[str] = []

    def _reject(label: Optional[str], msg: str) -> None:
        problems.append(msg)
        if label in REQUIRED_PLATFORMS:
            label_probs.setdefault(label, []).append(msg)

    # A self-platform node trusts its own live-built artifact (its own checks
    # already determine its platform verdict); foreign artifacts are validated
    # strictly. An aggregate run validates everything, including its own copy.
    skip_valid = {own_name} if self_platform else set()

    for p in sorted(art_dir.glob("*.json")):
        # Origin records (origin-<platform>.json) are attestation evidence
        # bound to their platform artifact — they are never platform
        # artifacts themselves and are validated via
        # authenticate_artifact_origin, not here.
        if p.name.startswith("origin-"):
            continue
        data = _read_artifact(p)
        if p.name in skip_valid and isinstance(data, dict) and \
                data.get("platform") in REQUIRED_PLATFORMS:
            present[data["platform"]] = data
            continue
        # A file named like an artifact that will not parse is rejected
        # evidence; unrelated JSON files are ignored.
        fname_label = None
        for cand in REQUIRED_PLATFORMS:
            if p.name == f"platform-{cand}.json":
                fname_label = cand
        if data is None:
            if fname_label:
                _reject(fname_label, f"{p.name}: unparseable artifact JSON")
            elif p.name.startswith("platform-"):
                _reject(None, f"{p.name}: unparseable artifact JSON")
            continue
        if not isinstance(data, dict):
            _reject(fname_label, f"{p.name}: artifact is not a JSON object")
            continue
        label = data.get("platform")
        if label not in REQUIRED_PLATFORMS:
            _reject(fname_label, f"{p.name}: unknown/missing platform label "
                                 f"{label!r}")
            continue
        if f"platform-{label}.json" != p.name:
            _reject(label, f"{p.name}: artifact claims platform {label!r} "
                           f"(duplicate/misnamed artifact file)")
            continue
        file_probs = _validate_artifact(p, data)
        if not file_probs and data.get("execution_context") == "ci":
            # Structural fields are necessary but NOT sufficient: tie the
            # artifact to the trusted GitHub Actions execution context of
            # THIS workflow run AND authenticates its origin with
            # GitHub-supported mechanisms (attestation + origin record +
            # trusted run metadata).
            file_probs = _validate_provenance(
                p, data, attestation_runner=attestation_runner,
                api_fetcher=api_fetcher)
        if file_probs:
            # Bad evidence registers as present-but-invalid: the aggregation
            # reports FAIL (rejected), never INCOMPLETE (absent).
            for fp in file_probs:
                _reject(label, fp)
            present.setdefault(label, data)
            continue
        if label in present:
            _reject(label, f"{p.name}: duplicate artifact for {label}")
            continue
        present[label] = data

    def _status(p: str) -> str:
        if label_probs.get(p):
            return "REJECTED_INVALID"
        if p not in present:
            return "NOT_VERIFIED"
        v = present[p].get("platform_verdict")
        if v == FinalVerdict.MACHINE_VERIFIED_PASS.value:
            return "VERIFIED_PASS"
        if v == FinalVerdict.MACHINE_VERIFICATION_INCOMPLETE.value:
            return "VERIFIED_INCOMPLETE"
        return "VERIFIED_FAIL"

    run.platform_status = {p: _status(p) for p in REQUIRED_PLATFORMS}

    # Missing = no usable entry at all. A platform whose artifact exists but
    # was REJECTED (invalid/duplicate/misnamed) is present-but-bad, which
    # fails the aggregation rather than vanishing as "missing".
    missing = [p for p in REQUIRED_PLATFORMS
               if p not in present and not label_probs.get(p)]
    if missing:
        # Evidence absent -> honest INCOMPLETE with the reason recorded.
        # (Validity problems seen so far are noted but do not turn an
        # incomplete matrix into a fabricated FAIL for a single-platform run.)
        detail = f"missing artifacts: {missing}"
        if self_platform:
            detail += (" (self-platform node run; the cross-platform matrix "
                       "is enforced by the aggregate job — this run's local "
                       "PASS is never a global release PASS)")
        if problems:
            detail += f"; observed artifact problems: {problems[:5]}"
        run.add("platform", "all_required_platforms_present",
                CHECK_INCOMPLETE, detail)
        return

    if problems:
        # All three present but some evidence is invalid/duplicate/stale ->
        # rejected: FAIL, never silently excluded.
        for pr in problems:
            run.add("platform", "artifact_validity", CHECK_FAIL, pr)
        return

    # Cross-platform consistency: identical source revision, engine, axiom,
    # corpus, CI run id (stale artifacts from an older run are rejected) and
    # fresh generation timestamps.
    revs = {s["source_revision"] for s in present.values()}
    evs = {s["engine_version"] for s in present.values()}
    avs = {s["axiom_version"] for s in present.values()}
    chs = {s["fixture_corpus_hash"] for s in present.values()}
    runs = {(s.get("ci") or {}).get("run_id", "") for s in present.values()}
    consistency = []
    if len(revs) > 1:
        consistency.append(f"source_revision mismatch: {sorted(revs)}")
    if len(evs) > 1:
        consistency.append(f"engine_version mismatch: {sorted(evs)}")
    if len(avs) > 1:
        consistency.append(f"axiom_version mismatch: {sorted(avs)}")
    if len(chs) > 1:
        consistency.append(f"fixture_corpus mismatch: {sorted(chs)}")
    if len(runs) > 1:
        consistency.append(
            f"stale/mixed CI run ids: {sorted(runs)} (artifacts must come "
            "from one CI run)")
    stamps = []
    for s in present.values():
        try:
            stamps.append(datetime.fromisoformat(str(s["generated_at"]))
                          .astimezone(timezone.utc))
        except (TypeError, ValueError):
            pass
    if stamps and (max(stamps) - min(stamps)) > timedelta(hours=48):
        consistency.append(
            f"stale artifact timestamps span {(max(stamps) - min(stamps))}: "
            f"{sorted(str(s) for s in stamps)}")
    for p in REQUIRED_PLATFORMS:
        if present[p].get("platform") != p:
            consistency.append(
                f"artifact {p} mislabels itself as "
                f"{present[p].get('platform')}")
    if consistency:
        for pr in consistency:
            run.add("platform", "cross_platform_consistency", CHECK_FAIL, pr)
        return

    failed = [p for p in REQUIRED_PLATFORMS
              if present[p].get("platform_verdict")
              != FinalVerdict.MACHINE_VERIFIED_PASS.value]
    if failed:
        run.add("platform", "all_platforms_pass", CHECK_FAIL,
                f"failing platforms: {failed}")
        return
    run.add("platform", "all_platforms_pass", CHECK_PASS,
            f"{len(REQUIRED_PLATFORMS)}/{len(REQUIRED_PLATFORMS)} required "
            "platforms present, valid, consistent and PASS")


def _determine_verdict(run: VerificationRun, self_platform: bool) -> None:
    """Final machine verdict + explicit scope.

    Verdict precedence: FAIL > INCOMPLETE > PASS. The verdict is the
    RELEASE-level claim: MACHINE_VERIFIED_PASS requires every required
    platform artifact to be present, valid, consistent and passing. A local
    self-platform run therefore ends INCOMPLETE (its own platform result is
    recorded in platform_status), so a local PASS can never be presented as
    a global cross-platform release PASS.
    """
    fails = [c for c in run.checks if c.status == CHECK_FAIL]
    inc = [c for c in run.checks if c.status == CHECK_INCOMPLETE]
    if fails:
        run.verdict = FinalVerdict.MACHINE_VERIFIED_FAIL.value
    elif inc:
        run.verdict = FinalVerdict.MACHINE_VERIFICATION_INCOMPLETE.value
    elif run.platform_status and all(
            v == "VERIFIED_PASS" for v in run.platform_status.values()):
        run.verdict = FinalVerdict.MACHINE_VERIFIED_PASS.value
        run.scope = ("cross-platform release scope: linux + windows + macos "
                     "artifacts present, valid, consistent and passing")
    else:
        # Required platforms were not all present/verified here -> honest INCOMPLETE.
        run.verdict = FinalVerdict.MACHINE_VERIFICATION_INCOMPLETE.value

    if not run.scope:
        cur = _platform_key()
        if self_platform:
            run.scope = (f"self-platform only: this run verified {cur} alone; "
                         "the cross-platform matrix (linux/windows/macos) was "
                         "NOT executed here — a local PASS is never presented "
                         "as a global cross-platform release PASS")
        elif fails:
            if any(c.category in ("stage_guard", "reporting") for c in fails):
                run.scope = ("executed required verification stage(s) failed: "
                             "an unexpected exception was raised while executing "
                             "a required stage and is recorded as FAIL with the "
                             "stage name, exception class, message and full "
                             "traceback")
            else:
                run.scope = ("cross-platform evidence rejected: one or more "
                             "platform artifacts/consistency checks failed")
        else:
            run.scope = ("cross-platform matrix incomplete: required platform "
                         "evidence missing or invalid")


def _verify_report_consistency(run: VerificationRun, out_dir: str) -> None:
    """Re-read generated reports and assert the verdict is present and identical
    across JSON and Markdown (no empty/placeholder/stale verdict)."""
    out = Path(out_dir)
    json_path = out / "verification.json"
    if json_path.exists():
        data = json.loads(json_path.read_text(encoding="utf-8"))
        assert data.get("verdict") == run.verdict, (
            f"JSON verdict {data.get('verdict')!r} != run verdict {run.verdict!r}")
        assert data.get("scope") == run.scope, (
            f"JSON scope {data.get('scope')!r} != run scope {run.scope!r}")
    else:
        raise AssertionError("verification.json was not written")
    final_md = out / "ENGINE_FINAL_MACHINE_VERIFICATION_REPORT.md"
    if final_md.exists():
        md = final_md.read_text(encoding="utf-8")
        assert run.verdict in md, f"final report missing verdict {run.verdict}"
        assert run.scope in md, f"final report missing scope {run.scope!r}"
        # The final report must restate the scope verdict relationship so a
        # self-platform result can never read as a global release PASS.
        if run.verdict != FinalVerdict.MACHINE_VERIFIED_PASS.value:
            assert "global cross-platform release PASS" not in md or \
                "never" in md, "incomplete/failing run must not claim a global PASS"
    else:
        raise AssertionError("final report was not written")
    # Every report must carry the actual verdict.
    for name in (
        "ENGINE_VERIFICATION_AXIOMS.md", "ENGINE_UNIFICATION_REPORT.md",
        "ENGINE_INDEPENDENT_VERIFICATION_REPORT.md", "ENGINE_REGRESSION_REPORT.md",
        "ENGINE_CORPUS_INTEGRITY_REPORT.md", "ENGINE_DETERMINISM_REPORT.md",
        "ENGINE_FINAL_MACHINE_VERIFICATION_REPORT.md",
    ):
        p = out / name
        if p.exists():
            assert run.verdict in p.read_text(encoding="utf-8"), f"{name} missing verdict"


# ---- main ------------------------------------------------------------------

def _run_stage(run: VerificationRun, stage_name: str, fn, *args, **kwargs):
    """Run ONE verification stage failure-safely.

    An unexpected exception raised by an EXECUTED required verification
    stage (corrupt fixture, unexpected bug, ...) is an executed required
    check that FAILED: it is recorded as CHECK_FAIL machine evidence — the
    failed stage name, exception class, message and full traceback — and the
    gate still CONTINUES with the remaining independent stages so a final
    machine verdict and reports are always produced. CHECK_INCOMPLETE is
    reserved for required checks that genuinely could not be executed or
    whose evidence could not be verified; a crashed executed stage is never
    downgraded to INCOMPLETE and can never improve the verdict.
    """
    try:
        return fn(*args, **kwargs)
    except Exception as exc:  # noqa: BLE001 - captured as machine evidence
        tb = traceback.format_exc()
        run.add("stage_guard", stage_name, CHECK_FAIL,
                f"stage {stage_name!r} raised an unexpected exception while "
                f"executing: {type(exc).__name__}: {exc}\ntraceback:\n{tb}")
        return None


def run_gate(corpus_dir: str, out_dir: str, strict: bool = True,
             artifacts_dir: Optional[str] = None,
             self_platform: bool = False,
             own_artifact_dir: Optional[str] = None,
             attestation_runner=None,
             api_fetcher=None) -> VerificationRun:
    run = VerificationRun(
        timestamp=datetime.now(timezone.utc).isoformat(),
        engine_version=ENGINE_VERSION,
        axiom_version=AXIOM_VERSION,
        corpus_dir=corpus_dir,
    )
    # 1. All verification stages — each guarded so one crashing stage can
    #    never terminate the release process before a final verdict/report.
    corpus_results = _run_stage(run, "corpus", _stage_corpus, run, corpus_dir)
    if corpus_results is None:
        corpus_results = []
    _run_stage(run, "axioms", _stage_axioms, run, corpus_dir)
    _run_stage(run, "independent", _stage_independent, run, corpus_dir)
    _run_stage(run, "canonical", _stage_canonical, run, corpus_dir)
    _run_stage(run, "cross_entry_point", _stage_cross_entry_point, run,
               corpus_dir)
    _run_stage(run, "production_entry_points", _stage_production_entry_points,
               run)
    _run_stage(run, "root_cause", _stage_root_cause, run)
    _run_stage(run, "regression", _stage_regression, run)
    _run_stage(run, "timeout", _stage_timeout, run)
    _run_stage(run, "determinism", _stage_determinism, run, corpus_dir)
    # 2. Release artifact integrity checks.
    _run_stage(run, "release_artifacts", _stage_release_artifacts, run,
               out_dir)
    # 3. Platform aggregation (writes this platform's artifact; aggregates if siblings present).
    _run_stage(run, "platform_aggregation", _stage_platform_aggregation, run,
               out_dir, artifacts_dir, self_platform, own_artifact_dir,
               attestation_runner, api_fetcher)
    # 4. Objective metrics from actual execution.
    scores = _run_stage(run, "metrics", _compute_metrics, run)
    if scores is not None:
        run.metrics = scores.to_dict()
    # 5. Final machine verdict.
    _determine_verdict(run, self_platform)
    # 6-8. Write reports, re-read them, and capture reporting exceptions as
    # machine evidence. A report-generation or consistency failure can only
    # WORSEN the verdict (never improve it). If recording such a failure
    # changes the verdict, the reports are rewritten once so the final
    # JSON + Markdown always carry the SAME final verdict.
    for _attempt in range(2):
        errors = _write_reports(run, out_dir, corpus_results)
        existing = {(c.name, c.detail) for c in run.checks
                    if c.category == "reporting"}
        for err in errors:
            if ("report_generation", err) not in existing:
                run.add("reporting", "report_generation", CHECK_FAIL, err)
        try:
            _verify_report_consistency(run, out_dir)
        except AssertionError as exc:
            key = ("report_consistency", str(exc))
            if key not in existing:
                run.add("reporting", "report_consistency", CHECK_FAIL,
                        str(exc))
        previous = run.verdict
        _determine_verdict(run, self_platform)
        if run.verdict == previous:
            # JSON/Markdown already carry this final verdict.
            break
    return run


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(prog="crochet_checker.verify")
    ap.add_argument("--strict", action="store_true", help="strict release gate (non-zero on any failure)")
    ap.add_argument("--corpus", default="tests/verification/fixtures",
                    help="directory of axiom-derived fixtures")
    ap.add_argument("--out", default="reports/engine_verification",
                    help="output directory for the reports")
    ap.add_argument("--json", default=None, help="also write the full JSON result here")
    ap.add_argument("--artifacts-dir", default=None,
                    help="directory containing the per-platform artifacts (platform-{linux,"
                         "windows,macos}.json). When all three are present the gate aggregates "
                         "them; otherwise the verdict is INCOMPLETE.")
    ap.add_argument("--self-platform", action="store_true",
                    help="this process is one node of the CI matrix: report only this platform's "
                         "own verdict (do not require sibling artifacts).")
    ap.add_argument("--own-artifact-dir", default=None,
                    help="where THIS run writes its own platform artifact. Use a "
                         "separate directory in the aggregate job so downloaded "
                         "matrix artifacts are never overwritten.")
    args = ap.parse_args(argv)

    corpus = args.corpus
    if not os.path.isabs(corpus):
        # resolve relative to repo root (cwd)
        corpus = os.path.join(os.getcwd(), corpus)
    run = run_gate(corpus, args.out, strict=args.strict,
                   artifacts_dir=args.artifacts_dir,
                   self_platform=args.self_platform,
                   own_artifact_dir=args.own_artifact_dir)

    print(f"VERDICT: {run.verdict}")
    print(f"SCOPE: {run.scope}")
    print(f"Engine {run.engine_version} | Axiom {run.ax_version()}")
    print("Platform matrix: " + " ".join(
        f"{p}={s}" for p, s in run.platform_status.items()))
    for c in run.checks:
        print(f"  [{c.status}] {c.category}/{c.name}")
    if args.json:
        Path(args.json).parent.mkdir(parents=True, exist_ok=True)
        Path(args.json).write_text(json.dumps(run.to_dict(), indent=2), encoding="utf-8")
        print(f"JSON written to {args.json}")

    if args.strict:
        if args.self_platform:
            # A CI matrix node is strict about ITS OWN platform: it exits
            # non-zero when its own platform does not pass. Its release-level
            # verdict is INCOMPLETE by design (it holds no sibling evidence).
            own = run.platform_status.get(_platform_key(), "NOT_VERIFIED")
            return 0 if own == "VERIFIED_PASS" else 1
        # Aggregate/release mode: strict means the full cross-platform
        # release verdict must be MACHINE_VERIFIED_PASS.
        return 0 if run.verdict == FinalVerdict.MACHINE_VERIFIED_PASS.value else 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
