"""
The Axiom Engine.

Given a pattern (text or a parsed ``Pattern``), the engine builds a verification
trace, runs the virtual-hook machine to produce an execution log, and then proves
every registered axiom over that trace. The result is a :class:`ProofResult`
whose status answers the question "can this pattern be constructed as written?"
without ever picking up a hook.
"""

from __future__ import annotations

import time
from typing import Optional, Union

from .machine import run_machine
from .registry import get_axiom_set
from .trace import build_trace
from .types import (
    Axiom,
    AxiomResult,
    AxiomSeverity,
    AxiomStatus,
    PatternTrace,
    ProofResult,
)


class AxiomEngine:
    """Runs a set of axioms over a crochet (or other textile) pattern."""

    def __init__(
        self,
        craft: str = "crochet",
        dsl_axioms: Optional[list[Axiom]] = None,
        dsl_specs: Optional[list[dict]] = None,
    ) -> None:
        self.craft = craft
        if dsl_specs:
            from .dsl import load_axiom_set_dict

            dsl_axioms = load_axiom_set_dict(dsl_specs)
        self.dsl_axioms = dsl_axioms
        self.axioms: list[Axiom] = get_axiom_set(craft, dsl_axioms)

    def verify_pattern(self, pattern) -> ProofResult:
        trace = build_trace(pattern, self.craft)
        return self._prove(trace)

    def verify_text(self, text: str) -> ProofResult:
        from ..parser.parser import CrochetParser

        try:
            pattern = CrochetParser().parse(text)
        except Exception as exc:  # parsing failure is itself a verification failure
            return ProofResult(
                craft=self.craft,
                status="FAILED",
                errors=[f"pattern could not be parsed: {exc}"],
                machine_log=[],
                results=[],
            )
        return self.verify_pattern(pattern)

    def _prove(self, trace: PatternTrace) -> ProofResult:
        start = time.perf_counter()
        machine_log = run_machine(trace)
        results: list[AxiomResult] = []
        for ax in self.axioms:
            try:
                results.extend(ax.check(trace))
            except Exception as exc:  # an axiom must never crash the proof
                results.append(
                    AxiomResult(
                        axiom_id=ax.id,
                        title=ax.title,
                        severity=ax.severity.value,
                        status=AxiomStatus.INCONCLUSIVE.value,
                        description=ax.description,
                        derivation=[f"engine error while proving: {exc}"],
                    )
                )
        proved = failed = skipped = inconclusive = 0
        error_failed = warn_failed = False
        for r in results:
            if r.status == AxiomStatus.PROVED.value:
                proved += 1
            elif r.status == AxiomStatus.FAILED.value:
                failed += 1
                if r.severity == AxiomSeverity.ERROR.value:
                    error_failed = True
                else:
                    warn_failed = True
            elif r.status == AxiomStatus.SKIPPED.value:
                skipped += 1
            elif r.status == AxiomStatus.INCONCLUSIVE.value:
                inconclusive += 1

        if not results:
            status = "NO_AXIOMS"
        elif proved == 0 and failed == 0 and inconclusive == 0 and skipped > 0:
            # Nothing could be evaluated (e.g. an empty/unparsed pattern): we have
            # proven nothing, so this is not a pass.
            status = "NO_AXIOMS"
        elif error_failed:
            status = "FAILED"
        elif warn_failed or inconclusive:
            status = "INCONCLUSIVE" if proved == 0 else "PROVED_WITH_WARNINGS"
        else:
            status = "PROVED"

        duration = (time.perf_counter() - start) * 1000.0
        return ProofResult(
            craft=self.craft,
            status=status,
            axioms_ran=len(results),
            proved=proved,
            failed=failed,
            skipped=skipped,
            inconclusive=inconclusive,
            results=results,
            machine_log=machine_log,
            duration_ms=duration,
        )


def verify_pattern_axioms(
    source: Union[str, object],
    craft: str = "crochet",
    dsl_axioms: Optional[list[Axiom]] = None,
    dsl_specs: Optional[list[dict]] = None,
) -> ProofResult:
    """Convenience entry point: prove axioms for text or a parsed ``Pattern``."""
    engine = AxiomEngine(craft=craft, dsl_axioms=dsl_axioms, dsl_specs=dsl_specs)
    if isinstance(source, str):
        return engine.verify_text(source)
    return engine.verify_pattern(source)
