"""Deterministic stitch-accounting primitives used by the validation engine.

The interpreter keeps actual execution state separate from printed totals and
from foundation/bridge setup. Unknown or invalid state stays unknown; a declared
count never repairs it.
"""

from __future__ import annotations

import re
from functools import lru_cache
from dataclasses import dataclass, field
from enum import Enum
from typing import Any
from collections.abc import Iterable

from ..model.instruction import Instruction, ParsedOperation
from ..model.stitch import STITCH_CONSUMPTION, STITCH_PRODUCTION, StitchType


class PropagationStatus(str, Enum):
    VERIFIED = "Verified"
    CONDITIONAL = "Conditional"
    BLOCKED = "Blocked"
    INDEPENDENT = "Independently verifiable"


@dataclass(frozen=True)
class ExecutionIssue:
    rule_id: str
    message: str
    severity: str = "ERROR"
    expected: int | None = None
    actual: int | None = None


@dataclass
class ExecutionTrace:
    actual_start_count: int | None = None
    declared_start_count: int | None = None
    actual_stitches_produced: int | None = None
    computed_stitches_produced: int | None = None
    actual_end_count: int | None = None
    declared_count: int | None = None
    stitches_consumed: int | None = None
    unworked_input_stitches: int | None = None
    chain_stitches: int = 0
    skipped_input_stitches: int = 0
    held_input_stitches: int = 0
    held_sites_worked: int = 0
    edge_stitches_produced: int = 0
    raw_edge_stitches_produced: int = 0
    has_foundation_anchor: bool = False
    intentional_partial: bool = False
    unresolved: bool = False
    blocked: bool = False
    count_convention_ambiguous: bool = False
    chain_bridge_explained: bool = False
    external_site_only: bool = False
    issues: list[ExecutionIssue] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


_CONTEXT_TARGETS = {
    "each_stitch_around",
    "each_stitch_across",
    "each_chain",
    "each_row_end",
    "remaining",
}
_NO_EFFECT_TARGETS = {"join", "foundation_setup"}
_FOUNDATION_TARGETS = {"foundation", "foundation_chain"}
_VOID_STITCHES = {
    StitchType.COLOR_CHANGE,
    StitchType.FASTEN_OFF,
    StitchType.REPEAT,
    StitchType.JOIN,
    StitchType.MAGIC_RING,
    StitchType.TURNING_CHAIN,
}
_LOOP_MODIFIERS = {StitchType.FRONT_LOOP_ONLY, StitchType.BACK_LOOP_ONLY}
_POST_STITCHES = {StitchType.FRONT_POST, StitchType.BACK_POST}


def _value(value: Any) -> str:
    return str(getattr(value, "value", value)).strip().lower()


def _operation_sequence(instruction: Instruction) -> Iterable[ParsedOperation]:
    """Yield a repeated unit once per written repetition, without double-counting
    the parser's convenience-expanded ``operations`` list.
    """
    if instruction.is_repeat_block and instruction.repeat_unit and instruction.repeat_count:
        for _ in range(instruction.repeat_count):
            yield from instruction.repeat_unit
    else:
        yield from instruction.operations


_STITCH_EFFECT_CACHE: dict[tuple, tuple[int | None, int | None]] = {}


def _stitch_effect_memo(operation: ParsedOperation):
    """_stitch_effect keyed by (stitch_type, count, multi-into) -- its inputs."""
    key = (operation.stitch_type, operation.count, operation.into_stitch == "next_multi")
    hit = _STITCH_EFFECT_CACHE.get(key)
    if hit is None:
        hit = _stitch_effect(operation)
        if len(_STITCH_EFFECT_CACHE) < 4096:
            _STITCH_EFFECT_CACHE[key] = hit
    return hit


def _stitch_effect(operation: ParsedOperation) -> tuple[int | None, int | None]:
    """Return count of consumed and produced sites for a single operation."""
    stitch_type = operation.stitch_type
    if stitch_type in _VOID_STITCHES or stitch_type in _LOOP_MODIFIERS:
        return 0, 0
    if stitch_type in _POST_STITCHES:
        return operation.count, operation.count
    if stitch_type == StitchType.CHAIN:
        return 0, 0
    if stitch_type == StitchType.SKIP:
        return operation.count, 0
    if str(operation.into_stitch or "") == "next_multi":
        # N stitches worked into the single next stitch: consume 1.
        return (1, operation.count) if operation.count > 0 else (0, 0)
    consumed_per = STITCH_CONSUMPTION.get(stitch_type)
    produced_per = STITCH_PRODUCTION.get(stitch_type)
    if consumed_per is None or produced_per is None:
        return None, None
    return operation.count * consumed_per, operation.count * produced_per


def _stated_count(item: Any) -> int | None:
    for instruction in getattr(item, "instructions", []) or []:
        if instruction.stated_stitch_count is not None:
            return int(instruction.stated_stitch_count)
    expected = getattr(item, "expected_ending_stitch_count", None)
    return int(expected) if expected is not None else None


@lru_cache(maxsize=8192)
def _explicitly_turns(source: str) -> bool:
    """Recognize a turn instruction without mistaking 'do not turn' for one."""
    negative = re.compile(
        r"\b(?:do\s+not|don't|never|without|not)\s*$", re.IGNORECASE
    )
    for match in re.finditer(r"\bturn(?:ed|ing)?\b", source, re.IGNORECASE):
        prefix = source[max(0, match.start() - 16) : match.start()]
        if not negative.search(prefix):
            return True
    return False


def _is_partial_work(source: str) -> bool:
    """Recognize short rows without treating held limb sites as row leftovers."""
    if re.search(
        r"\b(?:short\s+row|partial\s+row|partial)\b",
        source,
        re.IGNORECASE,
    ):
        return True
    return bool(
        re.search(
            r"\b(?:hold|holding)\s+(?:the\s+)?(?:next\s+)?\d+\s+(?:sts?|stitches?)\b"
            r"|\b\d+\s+(?:sts?|stitches?)\s+(?:on\s+hold|held\s+for\s+(?:the\s+)?(?:next|round|row))\b"
            # Explicitly declared leftovers ("leaving 8 sts outer" while
            # other sites are worked now) are partial work by declaration.
            r"|\bleaving\s+\d+\s+(?:sts?|stitches?)\b",
            source,
            re.IGNORECASE,
        )
    )


@lru_cache(maxsize=8192)
def _chain_from_hook_offset(source: str) -> int:
    """Count explicitly omitted foundation chains before the first worked one."""
    if re.search(r"\b(?:3rd|third)\s+(?:ch|chain)\s+from\s+hook\b", source, re.I):
        return 2
    if re.search(r"\b(?:2nd|second)\s+(?:ch|chain)\s+from\s+hook\b", source, re.I):
        return 1
    return 0


def _bridge_explanation_present(source: str) -> bool:
    """Detect an explicit note describing both sides of a shared chain bridge."""
    normalized = re.sub(r"\s+", " ", source)
    shared_bridge = re.search(
        r"\bbridge\b.{0,250}\bshared\b|\bshared\b.{0,250}\bbridge\b",
        normalized,
        re.IGNORECASE,
    )
    return bool(
        shared_bridge
        and re.search(r"\btop\b", source, re.IGNORECASE)
        and re.search(r"\bunderside\b", source, re.IGNORECASE)
    )


def _explicit_held_site_count(source: str) -> int:
    """Read only explicitly written held/leftover stitch counts."""
    total = 0
    for match in re.finditer(
        r"(?:leaving\s+)?(\d+)\s+(?:(?:inner|outer)\s+)?"
        r"(?:(?:sts?|stitches?)\s+)?(?:held|unworked|remaining)",
        source,
        re.IGNORECASE,
    ):
        total += int(match.group(1))
    return total


_SOURCE_HELPER_CACHE: dict[str, tuple[bool, int, bool]] = {}


def _source_helpers(source: str) -> tuple[bool, int, bool]:
    """Memoized (partial, held count, bridge) for one source string."""
    hit = _SOURCE_HELPER_CACHE.get(source)
    if hit is None:
        hit = (
            _is_partial_work(source),
            _explicit_held_site_count(source),
            _bridge_explanation_present(source),
        )
        if len(_SOURCE_HELPER_CACHE) < 8192:
            _SOURCE_HELPER_CACHE[source] = hit
    return hit


def interpret_item(
    item: Any,
    previous_actual_count: int | None,
    row_end_sites: int | None = None,
) -> ExecutionTrace:
    """Execute one row/round against its preceding *actual* output.

    Printed ending and starting counts are retained for comparison only.
    """
    source = str(getattr(item, "source_text", "") or "")
    instructions: list[Instruction] = list(getattr(item, "instructions", []) or [])
    intentional_partial, held_input_stitches, chain_bridge_explained = (
        _source_helpers(source)
    )
    trace = ExecutionTrace(
        actual_start_count=previous_actual_count,
        declared_start_count=getattr(item, "starting_stitch_count", None),
        declared_count=_stated_count(item),
        intentional_partial=intentional_partial,
        held_input_stitches=held_input_stitches,
        chain_bridge_explained=chain_bridge_explained,
    )
    if not instructions:
        trace.unresolved = True
        trace.notes.append("No parsed stitch operations are available for this row/round.")

    all_operations: list[tuple[ParsedOperation, Instruction]] = []
    parse_incomplete = not instructions
    for instruction in instructions:
        if instruction.is_ambiguous or not instruction.operations:
            trace.unresolved = True
            parse_incomplete = True
            trace.notes.append("At least one instruction could not be interpreted completely.")
            continue
        if instruction.parse_warnings:
            trace.unresolved = True
            parse_incomplete = True
            trace.notes.extend(instruction.parse_warnings)
        all_operations.extend((op, instruction) for op in _operation_sequence(instruction))

    has_magic_ring = any(op.stitch_type == StitchType.MAGIC_RING for op, _ in all_operations)
    foundation_chain = next(
        (
            op.count
            for op, _ in all_operations
            if op.into_stitch == "foundation_chain" and op.stitch_type == StitchType.CHAIN
        ),
        None,
    )
    foundation_sites = next(
        (
            op.count
            for op, _ in all_operations
            if op.into_stitch == "foundation" and op.stitch_type == StitchType.CHAIN
        ),
        None,
    )
    if (
        previous_actual_count is None
        and foundation_chain is None
        and foundation_sites is None
        and not has_magic_ring
    ):
        bare_chain_count = sum(
            op.count for op, _ in all_operations if op.stitch_type == StitchType.CHAIN
        )
        has_non_chain_work = any(
            op.stitch_type not in (_VOID_STITCHES | _LOOP_MODIFIERS | {StitchType.CHAIN})
            and str(op.into_stitch or "").strip().lower()
            not in (_NO_EFFECT_TARGETS | _FOUNDATION_TARGETS)
            for op, _ in all_operations
        )
        if bare_chain_count > 0 and not has_non_chain_work:
            # A standalone opening chain is the base for a following row.
            foundation_sites = bare_chain_count

    external_targets = {"attachment_edge", "held_edge", "row_end", "each_row_end"}
    has_held_edge = any(
        str(op.into_stitch or "").strip().lower() in external_targets
        for op, _ in all_operations
    )
    has_held_input = any(
        str(op.into_stitch or "").strip().lower() in {"held_edge", "row_end"}
        for op, _ in all_operations
    )
    trace.has_foundation_anchor = bool(
        has_magic_ring
        or foundation_chain is not None
        or foundation_sites is not None
        or has_held_edge
    )

    remaining = previous_actual_count
    foundation_mode = False
    magic_ring_mode = False
    if has_magic_ring:
        remaining = None
        foundation_mode = True
        magic_ring_mode = True
    elif foundation_chain is not None:
        # Keep the full chain length here. A contextual each-chain operation
        # applies the explicitly omitted hook chain exactly once below.
        remaining = foundation_chain
        foundation_mode = True
    elif foundation_sites is not None:
        remaining = foundation_sites
        foundation_mode = True

    trace.stitches_consumed = 0
    produced = 0
    initial_available = remaining
    unresolved_count = parse_incomplete
    overconsumed = False
    work_started = False
    handled_around: set[int] = set()

    for operation, instruction in all_operations:
        target = str(operation.into_stitch or "").strip().lower()
        stitch_type = operation.stitch_type
        if target in _NO_EFFECT_TARGETS:
            continue
        if target in _FOUNDATION_TARGETS:
            continue
        if target in {"attachment_edge", "held_edge", "row_end", "each_row_end"}:
            _external_consumed, external_output = _stitch_effect_memo(operation)
            if target == "each_row_end":
                if row_end_sites is None:
                    external_output = None
                    trace.notes.append(
                        "The row-end instruction names a per-edge repeat, but the number of available row ends is unknown."
                    )
                else:
                    external_output = None if external_output is None else external_output * row_end_sites
                    trace.notes.append(f"Applied the edge repeat to {row_end_sites} explicit row-end site(s).")
            if external_output is None:
                unresolved_count = True
                trace.unresolved = True
            else:
                produced += external_output
                trace.edge_stitches_produced += external_output
                if target == "held_edge":
                    trace.held_sites_worked += operation.count
                if target in {"row_end", "each_row_end"}:
                    trace.raw_edge_stitches_produced += external_output
                work_started = work_started or external_output > 0
            continue
        if stitch_type == StitchType.MAGIC_RING:
            continue
        if stitch_type in _VOID_STITCHES or stitch_type in _LOOP_MODIFIERS:
            continue

        if id(instruction) in handled_around:
            # Subsequent unit ops of an around-repeat already applied in
            # bulk below; applying them singly would double-count.
            continue
        if (
            getattr(instruction, "is_repeat_block", False)
            and getattr(instruction, "repeat_count", None) is None
            and getattr(instruction, "repeat_unit", None)
        ):
            # "(unit) around": the unit repeats until the incoming
            # stitches are used up. Expand in bulk from the unit's total
            # effect; the single-op context handling below would let the
            # first unit op consume every remaining stitch alone.
            handled_around.add(id(instruction))
            if remaining is None:
                unresolved_count = True
                trace.unresolved = True
                trace.notes.append(
                    "'(unit) around' requires a known actual starting "
                    "count; no declared total was substituted."
                )
                continue
            unit_consumed = 0
            unit_produced = 0
            unit_ok = True
            for unit_op in instruction.repeat_unit:
                uc, up = _stitch_effect_memo(unit_op)
                if uc is None or up is None:
                    unit_ok = False
                    break
                unit_consumed += uc
                unit_produced += up
            if not unit_ok or unit_consumed <= 0:
                unresolved_count = True
                trace.unresolved = True
                continue
            reps = remaining // unit_consumed
            total_consumed = reps * unit_consumed
            total_produced = reps * unit_produced
            remaining -= total_consumed
            trace.stitches_consumed += total_consumed
            produced += total_produced
            work_started = work_started or total_consumed > 0 or total_produced > 0
            continue

        if target in _CONTEXT_TARGETS:
            if remaining is None:
                unresolved_count = True
                trace.unresolved = True
                trace.notes.append(
                    f"'{target}' requires a known actual starting count; no declared total was substituted."
                )
                continue
            operation_consumed = remaining
            working_sites = operation_consumed
            if target == "each_chain":
                # The first chain from the hook is skipped only when it is
                # explicitly named. A foundation-chain count still includes it.
                offset = _chain_from_hook_offset(source)
                working_sites = max(operation_consumed - offset, 0)
            consumed_per = STITCH_CONSUMPTION.get(stitch_type)
            produced_per = STITCH_PRODUCTION.get(stitch_type)
            if stitch_type in _POST_STITCHES:
                consumed_per = produced_per = 1
            if consumed_per is None or produced_per is None:
                unresolved_count = True
                trace.unresolved = True
                continue
            if stitch_type == StitchType.INCREASE:
                produced += working_sites * 2
            elif stitch_type == StitchType.DECREASE:
                if working_sites % 2:
                    unresolved_count = True
                    trace.unresolved = True
                    trace.notes.append(
                        "A decrease across an odd number of remaining stitches is under-specified."
                    )
                produced += working_sites // 2
            else:
                produced += working_sites * produced_per
            trace.stitches_consumed += working_sites if target == "each_chain" else operation_consumed
            remaining = 0
            work_started = work_started or operation_consumed > 0
            continue

        consumed, output = _stitch_effect_memo(operation)
        if consumed is None or output is None:
            trace.unresolved = True
            unresolved_count = True
            trace.notes.append(
                f"The output count for '{_value(stitch_type)}' depends on a stitch definition not present in the pattern model."
            )
            continue
        if stitch_type == StitchType.CHAIN:
            trace.chain_stitches += operation.count
            # A starting chain is usually foundation/turning setup. A chain
            # after worked stitches can create a bridge/space with ambiguous
            # cross-round count semantics.
            instruction_source = instruction.source_text or ""
            if (
                work_started
                and not _explicitly_turns(source)
                and not _explicitly_turns(instruction_source)
            ):
                trace.count_convention_ambiguous = True
            continue

        if remaining is not None and not magic_ring_mode and consumed > remaining:
            overconsumed = True
            remaining = 0
        elif remaining is not None and not magic_ring_mode:
            remaining -= consumed
        trace.stitches_consumed += consumed
        if stitch_type == StitchType.SKIP:
            trace.skipped_input_stitches += operation.count
        produced += output
        work_started = work_started or consumed > 0 or output > 0

    if overconsumed:
        context_label = "foundation sites" if foundation_mode else "preceding actual stitch count"
        trace.issues.append(
            ExecutionIssue(
                "CPC.STITCH.OVERCONSUMPTION",
                f"This row/round consumes {trace.stitches_consumed} {'stitch' if trace.stitches_consumed == 1 else 'stitches'}, "
                f"but only {initial_available or 0} "
                f"{'foundation site' if foundation_mode and (initial_available or 0) == 1 else context_label} "
                f"{'is' if (initial_available or 0) == 1 else 'are'} available.",
                expected=initial_available or 0,
                actual=trace.stitches_consumed,
            )
        )

    trace.external_site_only = has_held_input and trace.stitches_consumed == 0
    if trace.external_site_only and previous_actual_count is not None:
        trace.notes.append(
            "This line names held/base/bridge sites rather than the preceding round's stitches; their cross-round reuse is conditional in the parsed text."
        )
    trace.computed_stitches_produced = None if unresolved_count else produced
    trace.actual_stitches_produced = None if unresolved_count or overconsumed else produced
    if foundation_chain is not None and remaining:
        # Chains the pattern explicitly omits ("sc 6 starting in 2nd ch
        # from hook" on a ch 7 foundation) are not unworked input stitches.
        remaining = max(remaining - _chain_from_hook_offset(source), 0)
    trace.unworked_input_stitches = remaining
    if remaining is not None and remaining > 0 and _explicitly_turns(source):
        trace.intentional_partial = True
        trace.notes.append(
            "An explicit turn leaves input sites unworked; they are treated as a partial row, not as a completed full row."
        )

    if trace.count_convention_ambiguous and not trace.intentional_partial:
        trace.actual_end_count = None
        trace.notes.append(
            "A non-turning chain bridge is present; the number of next-round working sites depends on how the pattern treats the chain space."
        )
    elif overconsumed or unresolved_count:
        trace.actual_end_count = None
        trace.blocked = True
    elif foundation_sites is not None and produced == 0:
        trace.actual_end_count = foundation_sites
    else:
        trace.actual_end_count = produced

    if foundation_sites is not None and produced == 0 and not overconsumed:
        trace.actual_stitches_produced = foundation_sites
        trace.actual_end_count = foundation_sites
        trace.stitches_consumed = 0
        trace.unworked_input_stitches = 0

    if (
        remaining is not None
        and remaining > 0
        and not trace.intentional_partial
        and not magic_ring_mode
        and not (has_held_input and trace.stitches_consumed == 0)
        and not (foundation_sites is not None and produced == 0)
        and not overconsumed
        and not trace.unresolved
    ):
        trace.issues.append(
            ExecutionIssue(
                "CPC.STITCH.UNWORKED_INPUT",
                f"This row/round leaves {remaining} available input stitch(es) unworked without an explicit turn, hold, or partial-row instruction.",
                expected=0,
                actual=remaining,
            )
        )

    if (
        trace.declared_count is not None
        and trace.actual_stitches_produced is not None
        and not overconsumed
        and trace.declared_count != trace.actual_stitches_produced
    ):
        if trace.count_convention_ambiguous:
            chain_inclusive = trace.actual_stitches_produced + trace.chain_stitches
            if trace.declared_count == chain_inclusive:
                trace.notes.append(
                    "The stated total matches a chain-inclusive convention; the pattern does not say whether the bridge chains count as stitches."
                )
            else:
                trace.notes.append(
                    "The stated total differs from countable crochet stitches, but a bridge-chain counting convention is not specified; review the total manually."
                )
        else:
            trace.issues.append(
                ExecutionIssue(
                    "CPC.STITCH.STATED_COUNT_MISMATCH",
                    f"The row/round states {trace.declared_count} {'stitch' if trace.declared_count == 1 else 'stitches'}, but countable stitch operations produce {trace.actual_stitches_produced}.",
                    expected=trace.declared_count,
                    actual=trace.actual_stitches_produced,
                )
            )
    if trace.count_convention_ambiguous:
        if trace.chain_bridge_explained:
            trace.notes.append(
                "The written note describes the shared bridge sides; the fork total remains conditional on its chain-count convention."
            )
        else:
            trace.issues.append(
                ExecutionIssue(
                    "CPC.STITCH.CHAIN_BRIDGE_AMBIGUOUS",
                    "A non-turning chain bridge is present without an explicit description of how each branch uses it; the fork count remains conditional.",
                    severity="WARNING",
                )
            )
    if trace.unresolved and not trace.blocked:
        trace.blocked = trace.actual_end_count is None
    return trace
