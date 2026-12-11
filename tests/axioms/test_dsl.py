import pytest

from crochet_checker.axioms import verify_pattern_axioms
from crochet_checker.axioms.dsl import (
    DslAxiom,
    DslSecurityError,
    TraceView,
    load_axiom_set_dict,
    safe_eval,
)


def test_safe_eval_basic_math_and_compare():
    env = {"x": 3}
    assert safe_eval("x * 2 + 1", env) == 7
    assert safe_eval("x >= 3 and x < 10", env) is True
    assert safe_eval("x == 3 or x == 4", env) is True


def test_safe_eval_is_none_guard():
    env = {"step": type("S", (), {"prev": None, "produced": 6})()}
    assert safe_eval("step.prev is None and step.produced > 0", env) is True


def test_safe_eval_all_quantifier():
    env = {"trace": type("T", (), {"steps": [type("S", (), {"count": i})() for i in (1, 2, 3)]})()}
    assert safe_eval("all(s.count >= 0 for s in trace.steps)", env) is True
    assert safe_eval("all(s.count > 1 for s in trace.steps)", env) is False


def test_security_blocks_import():
    with pytest.raises(DslSecurityError):
        safe_eval("__import__('os')", {})


def test_security_blocks_dunder_access():
    class Obj:
        secret = 1

    with pytest.raises(DslSecurityError):
        safe_eval("obj.__class__", {"obj": Obj()})


def test_security_blocks_disallowed_call():
    with pytest.raises(DslSecurityError):
        safe_eval("open('/etc/passwd')", {})


def test_step_level_dsl_axiom_proves_and_fails():
    specs = [
        {
            "id": "AX.DSL.FOUNDATION",
            "title": "Foundation creates stitches",
            "severity": "error",
            "forall": "step",
            "where": "step.index == 0",
            "assert": "step.prev is None and step.produced > 0",
        },
        {
            "id": "AX.DSL.NEVER",
            "title": "Counts are never negative",
            "severity": "error",
            "forall": "step",
            "assert": "step.count < 0",
        },
    ]
    axioms = load_axiom_set_dict(specs)
    assert len(axioms) == 2
    proof = verify_pattern_axioms(_good(), dsl_axioms=axioms)
    by = {r.axiom_id: r for r in proof.results}
    assert by["AX.DSL.FOUNDATION"].status == "proved"
    assert by["AX.DSL.NEVER"].status == "failed"


def test_trace_level_dsl_axiom():
    specs = [
        {
            "id": "AX.DSL.END",
            "title": "Ends with at least one stitch",
            "severity": "warning",
            "forall": "trace",
            "assert": "trace.final_count >= 1",
        }
    ]
    proof = verify_pattern_axioms(_good(), dsl_specs=specs)
    by = {r.axiom_id: r for r in proof.results}
    assert by["AX.DSL.END"].status == "proved"


def _good() -> str:
    return (
        "Round 1: 6 sc into magic ring (6)\n"
        "Round 2: inc in each st around (12)\n"
        "Round 3: sc in each st around (12)\n"
    )
