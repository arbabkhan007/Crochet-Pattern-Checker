"""Executable axiom definitions for engine verification (spec section 1).

Each axiom is a precisely defined mathematical/logical statement about crochet
stitch arithmetic and validation. They are NOT prose assumptions: the canonical
engine (:mod:`engine`) evaluates them concretely and emits :class:`AxiomResult`
records. This module holds the declarative definitions and the shared result
types so the same axiom set is referenced by documentation, the engine, and the
release gate.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import List

from .models import AXIOM_VERSION, ENGINE_VERSION, AxiomResult, AxiomStatus

# Re-exported for the crochet_pattern_checker shim and external consumers.
__all__ = [
    "AXIOM_VERSION",
    "ENGINE_VERSION",
    "AxiomResult",
    "AxiomStatus",
    "AXIOMS",
    "Axiom",
    "list_axioms",
]


@dataclass
class Axiom:
    axiom_id: str
    title: str
    statement: str
    formal: str  # precise definition usable as a machine check


AXIOMS: List[Axiom] = [
    Axiom("A1", "Stitch conservation",
          "Every operation consumes exactly the number of input stitches its semantics specify; "
          "ending available = starting available - consumed + produced.",
          "forall step s: s.available_after == s.available_before - s.consume + s.produce"),
    Axiom("A2", "Increase semantics",
          "An increase consuming one stitch and producing two has net change +1 (generalized to "
          "all supported increase operations).",
          "forall inc step s: s.produce - s.consume == +1"),
    Axiom("A3", "Decrease semantics",
          "A decrease consuming two stitches and producing one has net change -1 (generalized to "
          "all supported decrease operations).",
          "forall dec step s: s.produce - s.consume == -1"),
    Axiom("A4", "Repeat semantics",
          "For a repeat of N: total consumption = consumption per repeat x N; total production = "
          "production per repeat x N; no operation is silently discarded at repeat/group boundaries.",
          "forall round r: executed_steps(r) == expanded_steps(r)  (no silent drop)"),
    Axiom("A5", "Round closure",
          "A closed round (joined/spiral) must consume exactly the available stitches; otherwise an "
          "explicitly supported construction operation must state otherwise.",
          "forall closed round r: r.available_after == 0"),
    Axiom("A6", "Declared count consistency",
          "A declared ending stitch count must equal the calculated ending count.",
          "forall round r with declared_end d: d == r.calculated_end"),
    Axiom("A7", "Dependency integrity",
          "A downstream round receives the actual ending count of its predecessor, not the "
          "predecessor's declared count after a mismatch.",
          "forall round r[i] (i>0): r[i].start == r[i-1].actual_end"),
    Axiom("A8", "Root-cause integrity",
          "Derived errors retain all relevant upstream root-cause identifiers; a derived mismatch "
          "must not be reported as an independent primary error.",
          "forall derived finding f: f.root_cause_ids nonempty when f is derived"),
    Axiom("A9", "Unsupported operation safety",
          "An unknown or unsupported operation must never silently pass; it must yield an explicit "
          "UNSUPPORTED result.",
          "forall unsupported step s: s.status == UNSUPPORTED and trace.status != VERIFIED_PASS"),
    Axiom("A10", "Determinism",
          "Identical inputs, engine versions, configuration, and environment-independent semantics "
          "must produce identical normalized verification results.",
          "forall inputs x: run(x) == run(x)  (bit-identical normalized output)"),
    Axiom("A11", "No false success on execution failure",
          "An exception, timeout, parser failure, or incomplete validation must never be represented "
          "as a successful clean pattern.",
          "if execution_error(t): t.status != VERIFIED_PASS"),
    Axiom("A12", "Source traceability",
          "Every machine-generated finding must contain the source location, rule identifier, "
          "evidence, and the calculation needed to reproduce it.",
          "forall finding f: f.source_location and f.rule_id and f.evidence nonempty"),
]


def list_axioms() -> List[Axiom]:
    return list(AXIOMS)
