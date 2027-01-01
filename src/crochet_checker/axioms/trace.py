"""
Build a verification trace from a parsed crochet pattern.

A ``Pattern`` (from ``crochet_checker.parser``) is turned into a
``PatternTrace`` -- one ``PieceTrace`` per piece (or one anonymous piece for a
single round/row list) -- where each step records the base loops it works into
(``prev``), the stitches it produces, the loops it consumes, and the resulting
``count``. The trace is the single source of truth the axiom engine reasons over.
"""

from __future__ import annotations

import re
from collections.abc import Iterable

from ..model.stitch import STITCH_CONSUMPTION, STITCH_PRODUCTION
from .types import PatternTrace, PieceTrace, TraceStep

# Operations whose target resolves to "all remaining base loops".
_CONTEXT_TARGETS = ("each_stitch_around", "each_stitch_across", "remaining")

_MAGIC = {"magic_ring"}
_FOUNDATION_TARGETS = {"foundation", "foundation_chain", "join"}


def _parse_stated(source: str) -> int | None:
    """Best-effort extraction of a written stitch count such as '(18)'.

    We take the last parenthesised integer on the line; that is the conventional
    place for the running total. Parenthesised hook sizes like '(3.5mm)' contain
    non-digits and are ignored.
    """
    if not source:
        return None
    matches = re.findall(r"\((\d+)\)", source)
    if not matches:
        return None
    try:
        return int(matches[-1])
    except ValueError:
        return None


def _chain_heuristic(source: str) -> int | None:
    """A foundation that begins with a chain, e.g. 'ch 20, sl st to join'."""
    if not source:
        return None
    match = re.search(r"\bch\s+(\d+)", source, re.IGNORECASE)
    if not match:
        return None
    try:
        return int(match.group(1))
    except ValueError:
        return None


def _count_ops(
    instructions: Iterable, prev: int | None = None
) -> tuple[int, int]:
    """Count increase / decrease operations, expanding repeat blocks."""
    inc = dec = 0
    remaining = 0 if prev is None else prev
    for inst in instructions:
        if getattr(inst, "is_repeat_block", False) and getattr(inst, "repeat_unit", None):
            ops = inst.repeat_unit
            rep = getattr(inst, "repeat_count", None)
            if rep is None:
                # Around-repeat: reps tile the stitches still available.
                unit_cons = sum(
                    (getattr(op, "count", 1) or 1)
                    * STITCH_CONSUMPTION.get(getattr(op, "stitch_type", None), 1)
                    for op in ops
                )
                rep = (remaining // unit_cons) if unit_cons and remaining else 0
            remaining -= rep * sum(
                (getattr(op, "count", 1) or 1)
                * STITCH_CONSUMPTION.get(getattr(op, "stitch_type", None), 1)
                for op in ops
            )
        else:
            ops = getattr(inst, "operations", []) or []
            rep = 1
            remaining -= sum(
                (getattr(op, "count", 1) or 1)
                * STITCH_CONSUMPTION.get(getattr(op, "stitch_type", None), 1)
                for op in ops
                if getattr(op, "into_stitch", None) not in _CONTEXT_TARGETS
                and getattr(op, "into_stitch", None) not in _FOUNDATION_TARGETS
            )
        for op in ops:
            value = getattr(getattr(op, "stitch_type", None), "value", "")
            count = (getattr(op, "count", 1) or 1) * rep
            if value == "increase":
                inc += count
            elif value == "decrease":
                dec += count
    return inc, dec


def _expand(instructions: Iterable, prev: int | None) -> tuple[int, int]:
    """Expand a step's instructions into (produced, consumed).

    Mirrors the production/consumption logic used by the rest of the checker so
    the axiom engine agrees with the deterministic validator's counts.
    """
    remaining = 0 if prev is None else prev
    produced = 0
    consumed = 0
    for inst in instructions:
        if getattr(inst, "is_repeat_block", False) and getattr(inst, "repeat_unit", None):
            rep = getattr(inst, "repeat_count", None)
            if rep is None:
                # '(unit) around': tile the stitches still available here.
                unit_cons = sum(
                    (op.count or 1)
                    * STITCH_CONSUMPTION.get(getattr(op, "stitch_type", None), 1)
                    for op in inst.repeat_unit
                )
                rep = (remaining // unit_cons) if unit_cons and remaining else 0
                for op in inst.repeat_unit:
                    per = STITCH_PRODUCTION.get(getattr(op, "stitch_type", None), 1)
                    produced += (op.count or 1) * per * rep
                consumed += rep * unit_cons
                remaining -= rep * unit_cons
                continue
            for op in inst.repeat_unit:
                per = STITCH_PRODUCTION.get(getattr(op, "stitch_type", None), 1)
                cons = STITCH_CONSUMPTION.get(getattr(op, "stitch_type", None), 1)
                produced += (op.count or 1) * per * rep
                consumed += (op.count or 1) * cons * rep
                if getattr(op, "into_stitch", None) in _CONTEXT_TARGETS:
                    remaining = 0
            continue
        for op in getattr(inst, "operations", []) or []:
            st = getattr(op, "stitch_type", None)
            target = getattr(op, "into_stitch", None)
            count = op.count or 1
            if target == "foundation":
                # Working into the foundation (magic ring / cast-on): the stitches
                # made here are the new count; they consume no previous base loop.
                produced += count
                remaining = count
                continue
            if target in _FOUNDATION_TARGETS:
                continue
            if target in _CONTEXT_TARGETS:
                per = STITCH_PRODUCTION.get(st, 1)
                produced += (remaining or 0) * per
                consumed += remaining or 0
                remaining = 0
                continue
            per = STITCH_PRODUCTION.get(st, 1)
            cons = STITCH_CONSUMPTION.get(st, 1)
            produced += count * per
            consumed += count * cons
            remaining -= count * cons
    return produced, consumed


def _piece_steps(items: list, is_round: bool, construction: str) -> list[TraceStep]:
    steps: list[TraceStep] = []
    prev: int | None = None
    for i, item in enumerate(items):
        produced, consumed = _expand(item.instructions, prev)
        inc, dec = _count_ops(item.instructions, prev)
        stated = _parse_stated(getattr(item, "source_text", "") or "")
        is_foundation = i == 0
        if is_foundation:
            if produced == 0:
                chain = _chain_heuristic(getattr(item, "source_text", "") or "")
                if chain:
                    produced = chain
            count = produced
            consumed = 0
        else:
            count = prev + produced - consumed  # type: ignore[operator]
        net = produced - consumed
        label = (
            f"Round {getattr(item, 'round_number', i + 1)}"
            if is_round
            else f"Row {getattr(item, 'row_number', i + 1)}"
        )
        steps.append(
            TraceStep(
                index=i,
                label=label,
                is_round=is_round,
                prev=prev,
                produced=produced,
                consumed=consumed,
                net=net,
                count=count,
                increases=inc,
                decreases=dec,
                stated=stated,
                is_foundation=is_foundation,
                source_text=getattr(item, "source_text", "") or "",
            )
        )
        prev = count
    return steps


def _split_on_restart(items: list, is_round: bool) -> list[list]:
    """Split one piece's items wherever the numbering restarts at 1.

    A written pattern legitimately restarts round/row numbering whenever it
    presents a new table (NS-17's complete ears have a shorter and a longer
    alternative, both numbered Row 1-4).  A restart is a new independent
    piece: its first item is a fresh foundation, not a continuation of the
    previous table's ending count.  The canonical engine splits on the same
    convention.
    """
    attr = "round_number" if is_round else "row_number"
    groups: list[list] = []
    current: list = []
    prev: int | None = None
    for item in items:
        number = getattr(item, attr, None)
        restarted = (
            isinstance(number, int)
            and number == 1
            and isinstance(prev, int)
            and prev > 1
        )
        if restarted and current:
            groups.append(current)
            current = []
        current.append(item)
        prev = number
    if current:
        groups.append(current)
    return groups


def build_trace(pattern, craft: str = "crochet") -> PatternTrace:
    """Construct a :class:`PatternTrace` from a parsed ``Pattern`` object."""
    pieces: list[PieceTrace] = []
    raw_pieces = getattr(pattern, "pieces", None)
    if raw_pieces:
        for piece in raw_pieces:
            items = piece.rounds or piece.rows
            if not items:
                continue
            is_round = bool(piece.rounds)
            groups = _split_on_restart(items, is_round)
            name = getattr(piece, "name", "piece")
            for gi, group in enumerate(groups):
                steps = _piece_steps(group, is_round, "")
                label = name if gi == 0 else f"{name} (alternative {gi + 1})"
                pieces.append(PieceTrace(name=label, construction="", steps=steps))
    else:
        items = pattern.rounds or pattern.rows
        if items:
            is_round = bool(pattern.rounds)
            construction = getattr(pattern, "construction", "")
            for gi, group in enumerate(_split_on_restart(items, is_round)):
                steps = _piece_steps(group, is_round, construction)
                label = "main" if gi == 0 else f"main (alternative {gi + 1})"
                pieces.append(PieceTrace(name=label, construction=construction, steps=steps))

    if not pieces:
        # Fall back to any instruction-level structure we can find.
        items = pattern.rounds or pattern.rows
        if items:
            steps = _piece_steps(items, bool(pattern.rounds), "")
            pieces.append(PieceTrace(name="main", construction="", steps=steps))

    return PatternTrace(
        craft=craft,
        pieces=pieces,
        source_text=getattr(pattern, "source_text", "") or "",
    )
