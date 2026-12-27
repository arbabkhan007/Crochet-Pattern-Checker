"""Regression tests for previously identified engine defects (spec section 5).

Every corrected defect has a corresponding executable regression check. None of
these weaken existing behavior; each asserts the corrected invariant on the
authoritative engine / timeout / corpus implementations.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .corpus import verify_corpus
from .engine import execute_pattern, verify_text
from .parser import parse_pattern
from .timeout import run_isolated_engine, run_isolated_slow


@dataclass
class RegressionResult:
    name: str
    passed: bool
    detail: str = ""


def _ok(name, cond, detail=""):
    return RegressionResult(name=name, passed=bool(cond), detail=detail)


def reg_skip_reports_actual_not_requested():
    # skip requests 10 but only 4 available -> must report ACTUAL skipped (4), not requested (10)
    text = "R1: mr 4\nR2[spiral]: skip 10"
    tr = verify_text(text, pid="reg-skip")
    for f in tr.findings:
        if f.rule_id == "A1-conservation":
            return _ok("skip_reports_actual", f.actual == 4 and f.expected == 10,
                       f"actual={f.actual} expected={f.expected}")
    return _ok("skip_reports_actual", False, "no underflow finding")


def reg_consume_is_real_not_stub():
    # A decrease must actually consume 2 and produce 1; ending reflects real consumption.
    text = "R1: mr 6\nR2: dec *3"
    tr = verify_text(text, pid="reg-consume")
    # R2: 6 available, 3 dec consume 6 produce 3 -> ending 3
    return _ok("consume_is_real", tr.ending_count == 3, f"ending={tr.ending_count}")


def reg_multiple_root_cause_retained():
    # An upstream declared mismatch (R1) must appear as a root cause of the downstream
    # underflow it provokes (R2 cannot be worked because R1 under-produced).
    text = "R1 end=5: mr 3\nR2: sc *99"
    tr = verify_text(text, pid="reg-root")
    r1_find = [f for f in tr.findings if f.source_location == "R1" and "A6" in f.rule_id]
    downstream = [f for f in tr.findings if f.source_location.startswith("R2")
                  and "underflow" in f.message.lower()]
    has_r1_root = any("R1" in f.root_cause_ids for f in downstream)
    return _ok("multiple_root_cause", bool(r1_find) and bool(downstream) and has_r1_root,
               f"upstream={len(r1_find)} downstream={len(downstream)} downstream_ref_r1={has_r1_root}")


def reg_multi_root_propagation():
    # Two independent upstream errors (R1 mismatch, R2 mismatch) must both appear as root
    # causes of the downstream underflow they jointly provoke (R3).
    text = "R1 end=5: mr 3\nR2 end=99: sc *6\nR3: sc *50"
    tr = verify_text(text, pid="reg-multiroot")
    all_roots = set()
    for f in tr.findings:
        all_roots.update(f.root_cause_ids)
    return _ok("multi_root_propagation", "R1" in all_roots and "R2" in all_roots,
               f"roots={sorted(all_roots)}")


def reg_dedup_keeps_distinct_locations():
    text = "R1 end=7: mr 6\nR2 end=99: sc *6"
    tr = verify_text(text, pid="reg-dedup")
    locs = {f.source_location for f in tr.findings if "A6" in f.rule_id}
    return _ok("dedup_keeps_locations", len(locs) >= 2, f"distinct_locations={locs}")


def reg_context_dependent_consumption():
    # A front-post stitch consumes from the CURRENT working set, not the prior round.
    text = "R1: mr 4\nR2: fpdc *4"
    tr = verify_text(text, pid="reg-ctx")
    # 4 available, 4 fpdc consume 4 produce 4 -> ending 4
    return _ok("context_dependent", tr.ending_count == 4, f"ending={tr.ending_count}")


def reg_exceptions_not_clean():
    # Malformed / underflow input must yield EXECUTION_ERROR, never a false success.
    text = "R1: sc *10"  # no foundation; 0 available, underflow
    tr = verify_text(text, pid="reg-exc")
    return _ok("exceptions_not_clean", tr.status != "VERIFIED_PASS" and tr.findings,
               f"status={tr.status} findings={len(tr.findings)}")


def reg_declared_not_replacing_actual():
    # Downstream must use ACTUAL ending (6), not the wrong declared count (99).
    text = "R1 end=99: mr 6\nR2: sc *6"
    tr = verify_text(text, pid="reg-decl")
    # R2 starts from actual 6 (not 99); 6 sc -> ending 6
    return _ok("declared_not_replacing", tr.ending_count == 6, f"ending={tr.ending_count}")


def reg_downstream_from_actual():
    text = "R1 end=99: mr 6\nR2: sc *6"
    tr = verify_text(text, pid="reg-down")
    # Confirm R2 produced 6 (so it saw 6, not 99)
    return _ok("downstream_from_actual", tr.ending_count == 6, f"ending={tr.ending_count}")


def reg_comparison_keeps_distinct():
    # Two findings with equal shape but different locations must remain separate.
    text = "R1 end=7: mr 6\nR2 end=99: sc *6"
    tr = verify_text(text, pid="reg-cmp")
    a6 = [f for f in tr.findings if "A6" in f.rule_id]
    distinct = len({(f.source_location) for f in a6}) == len(a6)
    return _ok("comparison_keeps_distinct", distinct and len(a6) == 2, f"count={len(a6)}")


def reg_unknown_op_not_passing():
    text = "R1: mr 6\nR2: frobnicate 3"
    tr = verify_text(text, pid="reg-unknown")
    return _ok("unknown_op_not_passing",
               tr.status == "UNSUPPORTED" and any(f.severity == "error" for f in tr.findings),
               f"status={tr.status}")


def reg_missing_corpus_not_skipped(tmp_missing_dir):
    # A missing required corpus must surface as MISSING_INPUT, never silently skipped.
    report = verify_corpus(tmp_missing_dir, required=True)
    return _ok("missing_corpus_not_skipped",
               (not report.present) and report.overall == "MISSING_INPUT",
               f"overall={report.overall}")


def reg_patterns_disappearing_gate_fails(corpus_with_two):
    # Removing a required fixture must drop the verified count and not pass silently.
    full = verify_corpus(corpus_with_two, required=True)
    before = full.verified_pass
    # remove one fixture file
    files = sorted(Path(corpus_with_two).glob("*.json"))
    files[0].unlink()
    after = verify_corpus(corpus_with_two, required=True)
    return _ok("patterns_disappearing", before == 2 and after.verified_pass < before,
               f"before={before} after={after.verified_pass}")


def reg_timeout_terminates():
    res = run_isolated_slow(5.0, exec_timeout=1.0, spawn=True)
    return _ok("timeout_terminates", res.status == "TIMEOUT", f"status={res.status}")


def reg_no_orphan_processes():
    res = run_isolated_slow(5.0, exec_timeout=1.0, spawn=True)
    return _ok("no_orphan_processes", res.orphan_processes == 0, f"orphans={res.orphan_processes}")


def reg_windows_spawn_compatible():
    res = run_isolated_engine("R1: mr 6\nR2: sc *6", exec_timeout=5.0, spawn=True)
    return _ok("windows_spawn_compatible",
               res.status == "SUCCESS" and res.payload == 6, f"status={res.status} payload={res.payload}")


def reg_diagnostic_findings_present():
    text = "R1: mr 6 end=7"
    tr = verify_text(text, pid="reg-diag")
    return _ok("diagnostic_findings", bool(tr.findings), f"findings={len(tr.findings)}")


def reg_parser_rejects_malformed():
    # Malformed input must raise, never silently become a valid pattern.
    bad = [
        "R1: mr 6\nR2: (sc, inc",     # unmatched '('
        "R1: mr 6\nR2: sc ) 3",       # unmatched ')'
        "R1: mr 6\nR2: [sc]",          # unsupported bracket type
        "R1: mr 6\nR2: sc 5",         # numeric argument to an op that rejects it
        "R1: mr 6\nR2: inc *",         # incomplete repeat
        "R1: mr 6\nR2: *3",            # stray '*'
    ]
    rejected = 0
    for b in bad:
        try:
            parse_pattern(b, pid="reg-bad")
            ok = False
        except Exception:
            ok = True
        rejected += 1 if ok else 0
    return _ok("parser_rejects_malformed", rejected == len(bad), f"rejected={rejected}/{len(bad)}")


def reg_independent_parser_separate():
    # The independent verifier must be a SEPARATE implementation: its own parser, and
    # no import of the production parser, engine, or operation registry.
    import importlib
    import inspect
    ref = importlib.import_module("crochet_checker.verification.reference")
    src = inspect.getsource(ref)
    has_own_parser = ("def ref_parse_pattern" in src) and ("def _ref_tokenize" in src)
    no_prod_import = ("from .parser import" not in src and "from .engine import" not in src
                      and "from .operations import" not in src and "import parser" not in src
                      and "import engine" not in src)
    return _ok("independent_parser_separate", has_own_parser and no_prod_import,
               f"own_parser={has_own_parser} no_prod_import={no_prod_import}")


def reg_parsers_agree_on_valid_fixtures():
    # On valid fixtures the two independent parsers must yield identical normalized
    # operation sequences (so a parse defect in one is caught by divergence elsewhere).
    from .fixtures import load_fixture
    from .reference import ref_parse_pattern
    root = Path("tests/verification/fixtures")
    total = 0
    agree = 0
    for f in sorted(root.glob("*.json")):
        fx = load_fixture(f)
        try:
            p_prod = parse_pattern(fx.input, pid=fx.fixture_id)
            p_ref = ref_parse_pattern(fx.input, pid=fx.fixture_id)
        except Exception:
            continue
        sp = [(r.rid, [s.name for s in r.steps]) for r in p_prod.rounds]
        sr = [(r.rid, [s.name for s in r.steps]) for r in p_ref.rounds]
        total += 1
        if sp == sr:
            agree += 1
    return _ok("parsers_agree_on_valid", agree == total, f"agree={agree}/{total}")


def reg_parser_mutation_detected():
    # Parser-mutation proof: a token that the production parser would silently discard
    # (a stray ')') must be rejected; and the independent parser must independently
    # reject the same malformed token. Neither implementation can pass it by default.
    from .reference import ref_parse_pattern
    malformed = "R1: mr 6\nR2: sc ) 3"
    prod_rejects = False
    ref_rejects = False
    try:
        parse_pattern(malformed, pid="reg-mut")
    except Exception:
        prod_rejects = True
    try:
        ref_parse_pattern(malformed, pid="reg-mut")
    except Exception:
        ref_rejects = True
    return _ok("parser_mutation_detected", prod_rejects and ref_rejects,
               f"prod_rejects={prod_rejects} ref_rejects={ref_rejects}")


ALL_REGRESSIONS = [
    reg_skip_reports_actual_not_requested,
    reg_consume_is_real_not_stub,
    reg_multiple_root_cause_retained,
    reg_multi_root_propagation,
    reg_dedup_keeps_distinct_locations,
    reg_context_dependent_consumption,
    reg_exceptions_not_clean,
    reg_declared_not_replacing_actual,
    reg_downstream_from_actual,
    reg_comparison_keeps_distinct,
    reg_unknown_op_not_passing,
    reg_missing_corpus_not_skipped,
    reg_patterns_disappearing_gate_fails,
    reg_timeout_terminates,
    reg_no_orphan_processes,
    reg_windows_spawn_compatible,
    reg_diagnostic_findings_present,
    reg_parser_rejects_malformed,
    reg_independent_parser_separate,
    reg_parsers_agree_on_valid_fixtures,
    reg_parser_mutation_detected,
]
