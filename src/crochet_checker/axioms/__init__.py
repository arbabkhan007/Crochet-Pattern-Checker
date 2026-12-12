"""
The Axiom Engine: formal, explainable verification of textile patterns.

The engine proves that a pattern is *constructible as written* -- that every round
or row can be worked on the virtual hook, that stitches are conserved, and that
closed forms actually close -- so a maker can trust a pattern without physically
prototyping it. It complements (and names) the existing deterministic checks.

Quick start::

    from crochet_checker.axioms import verify_pattern_axioms
    proof = verify_pattern_axioms(open("pattern.txt").read())
    print(proof.status)  # PROVED | FAILED | PROVED_WITH_WARNINGS | INCONCLUSIVE

Other crafts add axioms with the safe DSL::

    specs = [{"id": "AX.KNIT.FOUNDATION", "title": "...", "severity": "error",
              "forall": "step", "where": "step.index == 0",
              "assert": "step.prev is None and step.produced > 0"}]
    proof = verify_pattern_axioms(text, craft="knitting", dsl_specs=specs)
"""

from __future__ import annotations

from .axioms import CROCHET, GENERIC
from .dsl import (
    DslAxiom,
    DslSecurityError,
    TraceView,
    load_axiom_set_dict,
    safe_eval,
)
from .engine import AxiomEngine, verify_pattern_axioms
from .machine import VerificationMachine, run_machine
from .registry import (
    get_axiom_set,
    list_crafts,
    register_axiom_set,
)
from .trace import build_trace
from .types import (
    Axiom,
    AxiomResult,
    AxiomSeverity,
    AxiomStatus,
    PatternTrace,
    PieceTrace,
    ProofResult,
    TraceStep,
)

__all__ = [
    "Axiom",
    "AxiomEngine",
    "AxiomResult",
    "AxiomSeverity",
    "AxiomStatus",
    "CROCHET",
    "DslAxiom",
    "DslSecurityError",
    "GENERIC",
    "PatternTrace",
    "PieceTrace",
    "ProofResult",
    "TraceStep",
    "TraceView",
    "VerificationMachine",
    "build_trace",
    "get_axiom_set",
    "list_crafts",
    "load_axiom_set_dict",
    "register_axiom_set",
    "run_machine",
    "safe_eval",
    "verify_pattern_axioms",
]
