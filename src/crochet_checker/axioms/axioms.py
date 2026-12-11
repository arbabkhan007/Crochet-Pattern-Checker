"""
Built-in axiom sets.

Two layers are provided:

* ``GENERIC`` -- craft-agnostic invariants that every textile pattern should
  satisfy (non-negative stitch counts, executability on the virtual hook, and
  agreement between any written counts and the operations that produce them).
* ``CROCHET`` -- crochet-specific invariants (a real foundation, bounded growth,
  form closure, and unimodal topology for closed solids).

Each axiom is a thin wrapper around a predicate and returns a single
``AxiomResult`` carrying the derivation, so the proof is auditable step by step.
Other crafts add their own sets through :mod:`crochet_checker.axioms.dsl`.
"""

from __future__ import annotations

import re
from typing import Callable, Optional, Tuple

from .types import (
    Axiom,
    AxiomResult,
    AxiomSeverity,
    AxiomStatus,
    PatternTrace,
    PieceTrace,
    TraceStep,
)

_CLOSURE_KEYWORDS = (
    "cinch",
    "fasten off",
    "fastenoff",
    "close",
    "closed",
    "sew",
    "sl st tog",
    "sc tog",
    "whipstitch",
)


def _result(
    ax: Axiom,
    status: AxiomStatus,
    derivation: list[str],
    location: Optional[str] = None,
) -> AxiomResult:
    return AxiomResult(
        axiom_id=ax.id,
        title=ax.title,
        severity=ax.severity.value,
        status=status.value,
        description=ax.description,
        derivation=derivation,
        location=location,
    )


def _step_axiom(ax: Axiom, trace: PatternTrace, predicate: Callable[[TraceStep], Tuple[bool, str]]) -> AxiomResult:
    fails: list[str] = []
    proofs: list[str] = []
    loc: Optional[str] = None
    for piece in trace.pieces:
        for step in piece.steps:
            ok, detail = predicate(step)
            if ok:
                proofs.append(f"{step.label}: {detail}")
            else:
                fails.append(f"{step.label}: {detail}")
                if loc is None:
                    loc = step.label
    if fails:
        return _result(ax, AxiomStatus.FAILED, fails, loc)
    if not proofs:
        return _result(ax, AxiomStatus.SKIPPED, ["no steps to evaluate"])
    trimmed = proofs[:8]
    if len(proofs) > 8:
        trimmed.append(f"... and {len(proofs) - 8} more step(s)")
    return _result(ax, AxiomStatus.PROVED, trimmed)


def _piece_axiom(ax: Axiom, trace: PatternTrace, predicate: Callable[[PieceTrace], Tuple[bool, str]]) -> AxiomResult:
    fails: list[str] = []
    proofs: list[str] = []
    loc: Optional[str] = None
    for piece in trace.pieces:
        ok, detail = predicate(piece)
        if ok:
            proofs.append(f"{piece.name}: {detail}")
        else:
            fails.append(f"{piece.name}: {detail}")
            if loc is None:
                loc = piece.name
    if fails:
        return _result(ax, AxiomStatus.FAILED, fails, loc)
    if not proofs:
        return _result(ax, AxiomStatus.SKIPPED, ["no pieces to evaluate"])
    return _result(ax, AxiomStatus.PROVED, proofs)


# --------------------------------------------------------------------------- #
# Generic, craft-agnostic invariants                                           #
# --------------------------------------------------------------------------- #

AX_NONNEG = Axiom(
    id="AX.GENERIC.NONNEG",
    title="Stitch counts never go negative",
    description="Every construction step must leave a non-negative number of live loops.",
    severity=AxiomSeverity.ERROR,
    kind="step",
    check=lambda t: [_step_axiom(
        AX_NONNEG, t,
        lambda s: (s.count >= 0, f"count={s.count}"),
    )],
)

AX_REACHABLE = Axiom(
    id="AX.GENERIC.REACHABLE",
    title="Every step is executable on the virtual hook",
    description=(
        "The machine engine must be able to work each step: a step cannot consume "
        "more base loops than the previous step produced, and it cannot drive the "
        "count below zero. This is the formal substitute for physically crocheting "
        "the piece."
    ),
    severity=AxiomSeverity.ERROR,
    kind="step",
    check=lambda t: [_step_axiom(
        AX_REACHABLE, t,
        lambda s: (
            s.reachable,
            f"base={s.prev}, work {s.consumed}, produce {s.produced}, live {s.count}",
        ),
    )],
)

AX_STATED_MATCH = Axiom(
    id="AX.GENERIC.STATED_MATCH",
    title="Written counts match the operations",
    description=(
        "Where the pattern states a stitch count in parentheses, the operations it "
        "lists must actually produce that many stitches."
    ),
    severity=AxiomSeverity.ERROR,
    kind="step",
    check=lambda t: _stated_match(t),
)


def _stated_match(trace: PatternTrace) -> list[AxiomResult]:
    fails: list[str] = []
    proofs: list[str] = []
    loc: Optional[str] = None
    for piece in trace.pieces:
        for step in piece.steps:
            if step.stated is None:
                continue
            ok = step.produced == step.stated
            if ok:
                proofs.append(f"{step.label}: stated {step.stated} == produced {step.produced}")
            else:
                fails.append(f"{step.label}: stated {step.stated} but operations produce {step.produced}")
                if loc is None:
                    loc = step.label
    if not (proofs or fails):
        return [_result(AX_STATED_MATCH, AxiomStatus.SKIPPED, ["no stated stitch counts to verify"])]
    if fails:
        return [_result(AX_STATED_MATCH, AxiomStatus.FAILED, fails, loc)]
    return [_result(AX_STATED_MATCH, AxiomStatus.PROVED, proofs[:8])]


GENERIC: list[Axiom] = [AX_NONNEG, AX_REACHABLE, AX_STATED_MATCH]


# --------------------------------------------------------------------------- #
# Crochet-specific invariants                                                  #
# --------------------------------------------------------------------------- #

AX_FOUNDATION = Axiom(
    id="AX.CROCHET.FOUNDATION.ROOT",
    title="Each piece begins from a real foundation",
    description=(
        "The first step of a piece must create stitches from nothing (a magic ring, "
        "a foundation chain, or a cast-on), not work into a previous row that does "
        "not exist."
    ),
    severity=AxiomSeverity.ERROR,
    kind="property",
    check=lambda t: [_piece_axiom(
        AX_FOUNDATION, t,
        lambda p: (
            (p.steps[0].is_foundation and p.steps[0].produced >= 1,
             f"foundation produces {p.steps[0].produced} stitch(es)")
            if p.steps else (True, "no steps")
        ),
    )],
)

AX_GROWTH = Axiom(
    id="AX.CROCHET.GROWTH.BOUNDED",
    title="No single round more than doubles the count",
    description=(
        "A growth step that more than doubles the live stitch count is usually a "
        "sign of a mis-stated repeat. A foundation is exempt."
    ),
    severity=AxiomSeverity.WARNING,
    kind="step",
    check=lambda t: [_step_axiom(
        AX_GROWTH, t,
        lambda s: (
            (True, "foundation") if s.is_foundation
            else (s.produced <= 2 * (s.prev or 0), f"count {s.count} vs 2x base {2 * (s.prev or 0)}")
        ),
    )],
)

AX_CLOSURE = Axiom(
    id="AX.CROCHET.CLOSURE.CLOSED",
    title="A closed solid actually closes",
    description=(
        "A piece worked in the round that decreases toward an end (an amigurumi "
        "body, a ball) should finish at a small opening or name a closing "
        "instruction (cinch, fasten off, sew closed)."
    ),
    severity=AxiomSeverity.WARNING,
    kind="property",
    check=lambda t: _closure(t),
)

AX_TOPOLOGY = Axiom(
    id="AX.CROCHET.TOPOLOGY.UNIMODAL",
    title="Closed-solid counts are unimodal",
    description=(
        "For a genus-0 closed solid, once decreases begin the stitch count must not "
        "grow again: the surface has started closing and cannot reopen without a "
        "seam the pattern does not name."
    ),
    severity=AxiomSeverity.WARNING,
    kind="property",
    check=lambda t: _unimodal(t),
)


def _is_closed_solid(piece: PieceTrace) -> bool:
    if not piece.steps:
        return False
    construction = (piece.construction or "").lower()
    if "round" not in construction and "tube" not in construction and "motif" not in construction:
        # Fall back to detecting decreases, the signature of a closing solid.
        return piece.total_decreases > 0
    return piece.total_decreases > 0


def _closure(trace: PatternTrace) -> list[AxiomResult]:
    fails: list[str] = []
    proofs: list[str] = []
    loc: Optional[str] = None
    for piece in trace.pieces:
        if not _is_closed_solid(piece):
            continue
        last = piece.steps[-1]
        closing_named = any(
            re.search(r"|".join(re.escape(k) for k in _CLOSURE_KEYWORDS), (s.source_text or ""), re.IGNORECASE)
            for s in piece.steps
        )
        if last.count <= 6 or closing_named:
            proofs.append(f"{piece.name}: closes to {last.count} stitch(es)" + ("" if closing_named else " (small opening)"))
        else:
            msg = f"ends at {last.count} stitches with no named closing instruction"
            fails.append(f"{piece.name}: {msg}")
            if loc is None:
                loc = piece.name
    if not (proofs or fails):
        return [_result(AX_CLOSURE, AxiomStatus.SKIPPED, ["no closed-solid pieces detected"])]
    if fails:
        return [_result(AX_CLOSURE, AxiomStatus.FAILED, fails, loc)]
    return [_result(AX_CLOSURE, AxiomStatus.PROVED, proofs)]


def _unimodal(trace: PatternTrace) -> list[AxiomResult]:
    fails: list[str] = []
    proofs: list[str] = []
    loc: Optional[str] = None
    for piece in trace.pieces:
        if not _is_closed_solid(piece):
            continue
        saw_decrease = False
        violation = None
        for step in piece.steps:
            if step.decreases > 0:
                saw_decrease = True
            if saw_decrease and step.net > 0:
                violation = f"{step.label} regrows to {step.count} after decreases began"
                break
        if violation:
            fails.append(f"{piece.name}: {violation}")
            if loc is None:
                loc = piece.name
        else:
            proofs.append(f"{piece.name}: counts only fall after decreases begin")
    if not (proofs or fails):
        return [_result(AX_TOPOLOGY, AxiomStatus.SKIPPED, ["no closed-solid pieces detected"])]
    if fails:
        return [_result(AX_TOPOLOGY, AxiomStatus.FAILED, fails, loc)]
    return [_result(AX_TOPOLOGY, AxiomStatus.PROVED, proofs)]


CROCHET: list[Axiom] = [AX_FOUNDATION, AX_GROWTH, AX_CLOSURE, AX_TOPOLOGY]
