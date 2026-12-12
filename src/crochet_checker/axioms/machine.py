"""
The verification machine.

This is the "machine engine" half of the axiom engine: given a pattern trace it
runs a forward pass of a virtual hook, just as the existing
``crochet_checker.engine.state_machine`` does for execution, but at the level of
whole construction steps. For every step it records the base loops available, the
loops consumed, and whether the step is executable. The log it produces is the
evidence the axioms cite, so a failed proof always points at the exact step that
cannot be worked -- the practical substitute for physically crocheting the piece.
"""

from __future__ import annotations

from .types import PatternTrace, TraceStep


class VerificationMachine:
    """Forward simulator over a :class:`PatternTrace`."""

    def simulate(self, trace: PatternTrace) -> list[str]:
        log: list[str] = []
        for piece in trace.pieces:
            log.append(f"Piece '{piece.name}' ({piece.construction or 'construction'}):")
            live = None
            for step in piece.steps:
                live, line = self._simulate_step(step, live)
                log.append(f"  {line}")
        return log

    def _simulate_step(self, step: TraceStep, live: int | None) -> tuple[int | None, str]:
        if step.is_foundation:
            feasible = step.reachable
            verdict = "feasible" if feasible else "INFEASIBLE"
            new_live = step.count
            line = (
                f"{step.label}: base=∅ (foundation), produce {step.produced} "
                f"-> live {new_live} [{verdict}]"
            )
            return new_live, line

        base = live if live is not None else 0
        feasible = step.reachable
        verdict = "feasible" if feasible else "INFEASIBLE"
        detail = (
            f"{step.label}: base={base}, work {step.consumed} loop(s), "
            f"produce {step.produced} -> live {step.count}"
        )
        if not feasible:
            reason = []
            if step.consumed > base:
                reason.append(f"needs {step.consumed} base loops but only {base} exist")
            if step.count < 0:
                reason.append(f"would drive count to {step.count}")
            detail += f" [{verdict}: {'; '.join(reason)}]"
        else:
            detail += f" [{verdict}]"
        return step.count, detail


def run_machine(trace: PatternTrace) -> list[str]:
    return VerificationMachine().simulate(trace)
