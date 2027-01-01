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
from collections.abc import Callable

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
    "whip-stitch",
    "whip stitch",
)


def _result(
    ax: Axiom,
    status: AxiomStatus,
    derivation: list[str],
    location: str | None = None,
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


def _step_axiom(ax: Axiom, trace: PatternTrace, predicate: Callable[[TraceStep], tuple[bool, str]]) -> AxiomResult:
    fails: list[str] = []
    proofs: list[str] = []
    loc: str | None = None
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


def _piece_axiom(ax: Axiom, trace: PatternTrace, predicate: Callable[[PieceTrace], tuple[bool, str]]) -> AxiomResult:
    fails: list[str] = []
    proofs: list[str] = []
    loc: str | None = None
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
    loc: str | None = None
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
        "seam the pattern does not name. Multi-lobe pieces (e.g. head and body in "
        "one piece with a narrow neck) legitimately fall, rise and fall again and "
        "are exempt."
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



def _closing_near_count(source: str, count: int) -> bool:
    """True when the document names a closing instruction tied to this
    opening size (e.g. "whip-stitch the 8-st opening flat" in finishing
    prose after the piece's last round)."""
    if not source or count is None:
        return False
    kw = "|".join(re.escape(k) for k in _CLOSURE_KEYWORDS)
    for match in re.finditer(rf"\b{count}(?:\s+\w+){{0,2}}?\s*-?\s*st\w*", source, re.IGNORECASE):
        window = source[max(0, match.start() - 220): match.end() + 220]
        if re.search(kw, window, re.IGNORECASE) or re.search(r"\bFO\b", window):
            return True
    return False


def _closing_named(piece: PieceTrace, trace: PatternTrace) -> bool:
    kw = "|".join(re.escape(k) for k in _CLOSURE_KEYWORDS)
    for step in piece.steps:
        text = step.source_text or ""
        if re.search(kw, text, re.IGNORECASE) or re.search(r"\bFO\b", text):
            return True
    return bool(piece.steps) and _closing_near_count(trace.source_text or "", piece.steps[-1].count)


def _closure(trace: PatternTrace) -> list[AxiomResult]:
    fails: list[str] = []
    proofs: list[str] = []
    loc: str | None = None
    for piece in trace.pieces:
        if not _is_closed_solid(piece):
            continue
        last = piece.steps[-1]
        closing_named = _closing_named(piece, trace)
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
    loc: str | None = None
    for piece in trace.pieces:
        if not _is_closed_solid(piece):
            continue
        saw_decrease = False
        violation = None
        violation_idx = None
        for idx, step in enumerate(piece.steps):
            if step.decreases > 0:
                saw_decrease = True
            if saw_decrease and step.net > 0:
                violation = f"{step.label} regrows to {step.count} after decreases began"
                violation_idx = idx
                break
        if violation and any(s.decreases > 0 for s in piece.steps[violation_idx + 1:]):
            # Falls, rises and falls again: a multi-lobe piece (e.g. head
            # and body worked in one piece with a narrow neck between).
            # Unimodality governs single-lobe closures only.
            proofs.append(f"{piece.name}: multi-lobe piece - count falls, rises and falls again by design")
        elif violation:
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


# --------------------------------------------------------------------------- #
# Full consumption and round-sequence invariants                               #
# --------------------------------------------------------------------------- #

_TURN_NEGATIVE = re.compile(r"\b(?:do\s+not|don't|never|without|not)\s*$", re.IGNORECASE)
_PARTIAL_WORK = re.compile(
    r"\b(?:short\s+row|partial\s+row|partial)\b"
    r"|\b(?:hold|holding)\s+(?:the\s+)?(?:next\s+)?\d+\s+(?:sts?|stitches?)\b"
    r"|\b\d+\s+(?:sts?|stitches?)\s+(?:on\s+hold|held\s+for\s+(?:the\s+)?(?:next|round|row))\b"
    r"|\bleaving\s+\d+\s+(?:sts?|stitches?)\b",
    re.IGNORECASE,
)
_CHAIN_SPACE = re.compile(r"chain[-\s]?space", re.IGNORECASE)


def _explicitly_turns(source: str) -> bool:
    """Recognize a turn instruction without mistaking 'do not turn' for one.

    Mirrors ``validation.execution._explicitly_turns`` so the canonical
    engine and the stitch-count engine agree on intentional partial rows.
    """
    for match in re.finditer(r"\bturn(?:ed|ing)?\b", source, re.IGNORECASE):
        prefix = source[max(0, match.start() - 16) : match.start()]
        if not _TURN_NEGATIVE.search(prefix):
            return True
    return False


_CHAIN_HOOK_OFFSET_2 = re.compile(
    r"\b(?:2nd|second)\s+(?:ch|chain)\s+from\s+hook\b", re.IGNORECASE
)
_CHAIN_HOOK_OFFSET_3 = re.compile(
    r"\b(?:3rd|third)\s+(?:ch|chain)\s+from\s+hook\b", re.IGNORECASE
)
_CHAIN_START = re.compile(r"\bch\s+\d+", re.IGNORECASE)


def _chain_hook_offset(source: str) -> int:
    """Foundation chains explicitly omitted before the first worked chain.

    Mirrors ``validation.execution._chain_from_hook_offset``.
    """
    if _CHAIN_HOOK_OFFSET_3.search(source):
        return 2
    if _CHAIN_HOOK_OFFSET_2.search(source):
        return 1
    return 0


def _intentional_partial(source: str) -> bool:
    """True when the written row/round deliberately leaves stitches unworked
    (short/partial row, held stitches, explicit turn, or a chain-space
    bridge whose working sites are conventionally ambiguous)."""
    if not source:
        return False
    return bool(
        _PARTIAL_WORK.search(source)
        or _explicitly_turns(source)
        or _CHAIN_SPACE.search(source)
    )


AX_CONSUMPTION = Axiom(
    id="AX.CROCHET.CONSUMPTION.FULL",
    title="Every available stitch is worked",
    description=(
        "A round/row written against a known stitch count must work into every "
        "available stitch of the previous round/row, unless it explicitly turns, "
        "holds stitches, or works a partial row. Finishing a round with stitches "
        "left unworked is a construction error, even when the stated total "
        "matches the operations produced."
    ),
    severity=AxiomSeverity.ERROR,
    kind="step",
    check=lambda t: _consumption_full(t),
)


def _consumption_full(trace: PatternTrace) -> list[AxiomResult]:
    fails: list[str] = []
    proofs: list[str] = []
    loc: str | None = None
    for piece in trace.pieces:
        for step in piece.steps:
            if step.is_foundation or step.prev is None:
                continue
            if _intentional_partial(step.source_text):
                proofs.append(f"{step.label}: intentional partial work")
                continue
            offset = _chain_hook_offset(step.source_text)
            if (
                offset
                and _CHAIN_START.search(step.source_text)
                and step.consumed == step.prev - offset
            ):
                proofs.append(
                    f"{step.label}: all stitches worked apart from the "
                    "explicitly omitted foundation chain(s)"
                )
                continue
            if step.consumed < step.prev:
                fails.append(
                    f"{step.label}: works into {step.consumed} of {step.prev} "
                    f"available stitches, leaving {step.prev - step.consumed} unworked"
                )
                if loc is None:
                    loc = step.label
            elif step.consumed == step.prev:
                proofs.append(f"{step.label}: all {step.prev} stitches worked")
            # consumed > prev is AX_REACHABLE's failure, not this axiom's.
    if not (proofs or fails):
        return [_result(AX_CONSUMPTION, AxiomStatus.SKIPPED, ["no steps with a known incoming count"])]
    if fails:
        return [_result(AX_CONSUMPTION, AxiomStatus.FAILED, fails, loc)]
    return [_result(AX_CONSUMPTION, AxiomStatus.PROVED, proofs[:8])]


AX_SEQUENCE = Axiom(
    id="AX.CROCHET.SEQUENCE.UNIQUE",
    title="Round/row numbers do not repeat within a piece",
    description=(
        "Within one piece, each round or row number may be given once. A repeated "
        "number with no heading or numbering restart between makes the written "
        "sequence impossible to follow as numbered."
    ),
    severity=AxiomSeverity.ERROR,
    kind="property",
    check=lambda t: _sequence_unique(t),
)


def _sequence_unique(trace: PatternTrace) -> list[AxiomResult]:
    # Scan the written lines, not parsed steps: parsers synthesize numbers
    # for unnumbered lines, expand ranges, and scramble multi-piece item
    # order, all of which would false-positive a step-based check. This is
    # the same scan the main validator runs, so the engines agree.
    source = trace.source_text or ""
    if not source:
        return [_result(AX_SEQUENCE, AxiomStatus.SKIPPED, ["no source text to scan"])]
    from ..parser.sequence_scan import find_repeated_numbered_headers

    repeats, header_count = find_repeated_numbered_headers(source)
    if header_count == 0:
        return [_result(AX_SEQUENCE, AxiomStatus.SKIPPED, ["no numbered round/row headers"])]
    if not repeats:
        return [_result(AX_SEQUENCE, AxiomStatus.PROVED, ["no repeated round/row headers"])]
    fails = [
        f"{kind} {number} is repeated within the same piece"
        for kind, number in repeats
    ]
    return [_result(AX_SEQUENCE, AxiomStatus.FAILED, fails, f"{repeats[0][0]} {repeats[0][1]}")]


CROCHET: list[Axiom] = [
    AX_FOUNDATION,
    AX_GROWTH,
    AX_CLOSURE,
    AX_TOPOLOGY,
    AX_CONSUMPTION,
    AX_SEQUENCE,
]
