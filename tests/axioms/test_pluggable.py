from crochet_checker.axioms import (
    Axiom,
    AxiomSeverity,
    register_axiom_set,
    verify_pattern_axioms,
)
from crochet_checker.axioms.dsl import load_axiom_set_dict
from crochet_checker.axioms.types import AxiomResult, PatternTrace


GOOD = (
    "Round 1: 6 sc into magic ring (6)\n"
    "Round 2: inc in each st around (12)\n"
    "Round 3: sc in each st around (12)\n"
)


def _weaving_axioms():
    """A craft-specific axiom set defined entirely as DSL data."""
    return load_axiom_set_dict(
        [
            {
                "id": "AX.WEAVE.FOUNDATION",
                "title": "Loom is dressed before weaving",
                "description": "The first step must create warp threads.",
                "severity": "error",
                "forall": "step",
                "where": "step.index == 0",
                "assert": "step.prev is None and step.produced > 0",
            },
            {
                "id": "AX.WEAVE.MIN_WIDTH",
                "title": "Finished width is non-trivial",
                "severity": "warning",
                "forall": "trace",
                "assert": "trace.final_count >= 4",
            },
        ]
    )


def test_register_custom_craft_set():
    register_axiom_set("weaving", _weaving_axioms())
    proof = verify_pattern_axioms(GOOD, craft="weaving")
    ids = {r.axiom_id for r in proof.results}
    assert "AX.WEAVE.FOUNDATION" in ids
    assert "AX.WEAVE.MIN_WIDTH" in ids
    # The generic invariants must still run alongside the craft set.
    assert "AX.GENERIC.NONNEG" in ids


def test_custom_python_axiom_via_registry():
    def _check(trace: PatternTrace) -> list[AxiomResult]:
        ok = all(s.count >= 0 for p in trace.pieces for s in p.steps)
        return [
            AxiomResult(
                "AX.CUSTOM.ALL_NONNEG",
                "All counts non-negative (custom)",
                "error",
                "proved" if ok else "failed",
                "Custom Python axiom registered through the registry.",
            )
        ]

    register_axiom_set(
        "custom",
        [Axiom("AX.CUSTOM.ALL_NONNEG", "All counts non-negative", "custom", AxiomSeverity.ERROR, "property", _check)],
    )
    proof = verify_pattern_axioms(GOOD, craft="custom")
    assert any(r.axiom_id == "AX.CUSTOM.ALL_NONNEG" for r in proof.results)
