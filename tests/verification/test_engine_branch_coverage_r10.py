"""Round-10 engine branch tests: foundation-chain semantics, the
EXECUTION_ERROR+axiom-FAIL -> VERIFIED_FAIL derivation (engine.py:294), and
the natural-language skip emission in the each-stitch clause (engine.py:700).

Honestly unreachable (documented, not faked):
- engine.py:66-69: dead duplicate of the foundation-chain branch at 54-58
  (inside ``if is_foundation:``); a foundation ``ch`` returns at 58 and can
  never reach the second copy at 64-69.
- engine.py:294 (base PASS + axiom FAIL -> VERIFIED_FAIL): every reachable
  axiom FAIL (A1/A5/A6) coincides with an error finding or underflow, i.e.
  base != VERIFIED_PASS, so line 291 fires instead; A2/A3/A4/A8/A11/A12
  cannot fail on executor-built traces. The reachable sibling (291) is
  tested below.
- engine.py:327 (A1 remaining-input invariant) and 379-383 (A7 dependency
  break): ``execute_pattern`` builds trace steps/summaries correctly by
  construction, so these can only fire on hand-fabricated traces.
- engine.py:619-621 (unknown stitch type in the natural adapter's
  ``emit_op``): the production parser never emits a stitch type outside
  ``_CANON_OP`` (unknown words degrade to chain ops), so no natural text
  reaches it.
"""

from __future__ import annotations

from crochet_checker.verification.engine import _step_semantics, verify_text
from crochet_checker.verification.parser import Step


def _step(name, **args):
    return Step(name=name, args=args, source="R1:op0")


# ---------------------------------------------------------------------------
# _step_semantics foundation chain (engine.py:66-69)
# ---------------------------------------------------------------------------

def test_foundation_chain_produces_n_stitches():
    assert _step_semantics(_step("ch", n=6), True) == (0, 6, False, "")


def test_foundation_chain_zero_is_an_error():
    consume, produce, unsupported, err = _step_semantics(_step("ch", n=0), True)
    assert (consume, produce, unsupported) == (0, 0, False)
    assert "foundation chain must produce >= 1 stitch" in err


def test_nonfoundation_chain_counts_as_worked_stitch():
    assert _step_semantics(_step("ch", n=3), False) == (1, 1, False, "")


def test_foundation_chain_end_to_end():
    # "R1: ch 6" establishes 6 stitches; the ref verifier agrees (ending 6).
    trace = verify_text("R1: ch 6\n", pid="r10-found")
    assert trace.status == "VERIFIED_PASS"
    assert trace.ending_count == 6
    assert [s.operation for s in trace.steps] == ["ch"]


# ---------------------------------------------------------------------------
# _derive_status: base EXECUTION_ERROR + axiom FAIL -> VERIFIED_FAIL (291)
# ---------------------------------------------------------------------------

def test_declared_mismatch_becomes_verified_fail_via_axiom():
    trace = verify_text("R1 end=6: mr 5\nR2: sc *5\n", pid="r10-decl")
    assert trace.status == "VERIFIED_FAIL"
    a6 = next(a for a in trace.axioms if a.axiom_id == "A6")
    assert a6.status == "FAIL"
    assert any(f.rule_id == "A6-declared" for f in trace.findings)


# ---------------------------------------------------------------------------
# Natural-language skip in the each-stitch clause (engine.py:700):
# "skip 2 stitches in each stitch around" — every op in the instruction is a
# skip, so the each-clause falls back to ops[0] (the skip) and emits one skip
# consuming the whole available set.
# ---------------------------------------------------------------------------

def test_natural_skip_consumes_available_in_each_clause():
    text = (
        "Round 1: 6 sc in magic ring.\n"
        "Round 2: skip 2 stitches in each stitch around.\n"
    )
    trace = verify_text(text, pid="r10-skip")
    ops = [s.operation for s in trace.steps]
    assert ops == ["mr", "skip"], ops
    skip_step = trace.steps[-1]
    assert skip_step.consume == 6
    assert skip_step.produce == 0
    assert trace.ending_count == 0
