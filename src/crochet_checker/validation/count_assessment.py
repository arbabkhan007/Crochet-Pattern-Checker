"""Provenance-aware stitch-count trace for rows and rounds.

The arithmetic here reports counts calculated from written operations; it
cannot observe the physical stitches in a crocheter's work. Declared counts
are never silently substituted for calculated counts: when a declaration is
used to seed later context after an uncalculated row, it is recorded as an
assumption.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal


CalculationState = Literal[
    "verified",
    "declared_mismatch",
    "assumed_from_declaration",
    "unparsed",
    "context_unavailable",
]


@dataclass(frozen=True)
class CountAssessment:
    """Separate written, calculated, and assumed counts for one row/round."""

    piece: str
    item_kind: str
    number: int
    source_text: str
    source_line_number: int | None
    incoming_count: int | None
    incoming_count_assumed: bool
    actual_count: int | None
    declared_count: int | None
    assumed_count: int | None
    calculation_state: CalculationState
    notes: tuple[str, ...] = ()

    def to_dict(self) -> dict:
        return {
            "piece": self.piece,
            "item_kind": self.item_kind,
            "number": self.number,
            "source_text": self.source_text,
            "source_line_number": self.source_line_number,
            "incoming_count": self.incoming_count,
            "incoming_count_assumed": self.incoming_count_assumed,
            "actual_count": self.actual_count,
            "declared_count": self.declared_count,
            "assumed_count": self.assumed_count,
            "calculation_state": self.calculation_state,
            "notes": self.notes,
        }


_NON_COUNT_PHRASE = re.compile(
    r"^(?:repeat|rep)\s+until\b|^join to (?:round|rnd)\b|"
    r"^(?:fo|cinch|fasten off|sew|attach|stuff|insert|"
    r"weave in|cut yarn|place|mount|finish|finishing|assembly|turn)\b|"
    r"^use (?:the )?(?:unused|front|back) loops?\b",

    re.IGNORECASE,
)
_SECTION_NAMES = {
    "head", "body", "arm", "arms", "ear", "ears", "leg", "legs", "tail",
    "fin", "fins", "wing", "wings", "torso", "brim", "sole", "heel", "toe",
    "top", "bottom", "panel", "strap", "handle", "border", "sleeve", "front",
    "back", "neck", "foot", "feet", "flower", "petals", "base", "collar", "cuff",
}


def _is_non_count_instruction(source_text: str) -> bool:
    """Recognize common finishing prose and component labels, not stitch work."""
    text = source_text.strip().strip("*# :.").strip()
    if not text:
        return False
    # Page furniture absorbed from extracted PDFs ("... | Page 2 of 9")
    # is not an instruction that failed to parse.
    if re.search(r"\bPage\s+\d+\s+of\s+\d+\b", text, re.IGNORECASE):
        return True
    return bool(_NON_COUNT_PHRASE.search(text) or text.casefold() in _SECTION_NAMES)


def _normalized_item_kind(kind: str) -> str:
    value = kind.casefold()
    return "round" if value in {"r", "rnd", "round", "rounds"} else "row"


def _explicit_item_header(source_text: str, number: int, item_kind: str) -> bool:
    """Ignore parser-created implicit rows; only trace explicit row/round lines."""
    from ..parser.grammar import is_row_header
    from ..parser.normalizer import sanitize_pattern_text

    normalized = sanitize_pattern_text(source_text).strip()
    header, header_kind, start, _body, _end = is_row_header(normalized)
    return (
        header
        and _normalized_item_kind(header_kind) == _normalized_item_kind(item_kind)
        and number == start
    )


def _explicit_range_end(source_text: str, number: int, item_kind: str) -> int:
    """Return the inclusive end of an explicit range, else the item number."""
    from ..parser.grammar import is_row_header
    from ..parser.normalizer import sanitize_pattern_text

    normalized = sanitize_pattern_text(source_text).strip()
    header, header_kind, start, _body, end = is_row_header(normalized)
    if (
        header
        and _normalized_item_kind(header_kind) == _normalized_item_kind(item_kind)
        and number == start
        and end > start
    ):
        return end
    return number


def _is_explicit_range_start(source_text: str, number: int, item_kind: str) -> bool:
    """A declared round/row range is an explicit summarized interval."""
    return _explicit_range_end(source_text, number, item_kind) > number


def assess_pattern_counts(pattern_text: str) -> list[dict]:
    """Build a conservative per-piece count trace from parsed instructions.

    A declared count can continue the trace only as an explicit assumption
    when operations or required context are unavailable. A row whose
    calculated and declared counts disagree does not seed the next row.
    """
    from ..parser.normalizer import sanitize_pattern_text
    from ..parser.parser import parse_pattern
    from ..verification.limits import has_unparsed_repeat_suffix
    from .validator import _needs_previous_round, _produced_with_context

    parsed = parse_pattern(pattern_text)
    source_lines = sanitize_pattern_text(pattern_text).splitlines()
    source_cursor = 0
    if parsed.pieces and len(parsed.pieces) > 1:
        groups = [
            (piece.name, piece.rounds or piece.rows)
            for piece in parsed.pieces
            if piece.rounds or piece.rows
        ]
    else:
        groups = [("Main", parsed.rounds or parsed.rows)]

    assessments: list[CountAssessment] = []
    header_cache: dict[tuple[str, int, str], bool] = {}
    range_start_cache: dict[tuple[str, int, str], bool] = {}
    range_end_cache: dict[tuple[str, int, str], int] = {}
    normalized_cache: dict[str, str] = {}
    non_count_cache: dict[str, bool] = {}

    def _header_memo(source_text: str, number: int, item_kind: str) -> bool:
        key = (source_text, number, item_kind)
        hit = header_cache.get(key)
        if hit is None:
            hit = _explicit_item_header(source_text, number, item_kind)
            if len(header_cache) < 8192:
                header_cache[key] = hit
        return hit

    def _range_end_memo(source_text: str, number: int, item_kind: str) -> int:
        key = (source_text, number, item_kind)
        hit = range_end_cache.get(key)
        if hit is None:
            hit = _explicit_range_end(source_text, number, item_kind)
            if len(range_end_cache) < 8192:
                range_end_cache[key] = hit
        return hit

    def _range_start_memo(source_text: str, number: int, item_kind: str) -> bool:
        key = (source_text, number, item_kind)
        hit = range_start_cache.get(key)
        if hit is None:
            hit = _is_explicit_range_start(source_text, number, item_kind)
            if len(range_start_cache) < 8192:
                range_start_cache[key] = hit
        return hit

    for piece_name, items in groups:
        previous_count: int | None = None
        previous_assumed = False
        previous_number: int | None = None
        previous_kind: str | None = None

        for item in items:
            item_kind = "Round" if hasattr(item, "round_number") else "Row"
            number = int(getattr(item, "round_number", getattr(item, "row_number", 0)))
            source_text = str(getattr(item, "source_text", "") or "")
            if not _header_memo(source_text, number, item_kind):
                # A standalone foundation chain before Row 1 ("Ch 9.") seeds
                # the working count for the first explicit row, which then
                # works into that chain ("sc in second ch from hook ...").
                # It is context, not an assumption: do not advance numbering.
                chain_match = re.fullmatch(
                    r"\s*ch\s+(\d+)\s*\.?\s*", source_text, re.IGNORECASE)
                if chain_match and previous_number is None:
                    previous_count = int(chain_match.group(1))
                    previous_assumed = False
                    continue
                # "Foundation: Ch 20, join to form a ring. (20)" likewise
                # seeds the first explicit round's working count.
                foundation_match = re.match(
                    r"\s*foundation\b.*?\bch\s+(\d+)",
                    source_text,
                    re.IGNORECASE | re.DOTALL,
                )
                if foundation_match and previous_number is None:
                    previous_count = int(foundation_match.group(1))
                    previous_assumed = False
                continue
            explicit_range_start = _range_start_memo(
                source_text, number, item_kind
            )
            numbering_gap = (
                previous_number is not None
                and item_kind == previous_kind
                and number > previous_number + 1
                and not explicit_range_start
            )
            if previous_number is not None and (
                item_kind != previous_kind
                or number <= previous_number
                or numbering_gap
            ):
                previous_count = None
                previous_assumed = False
            instructions = []
            for instruction in list(getattr(item, "instructions", []) or []):
                inst_source = instruction.source_text or ""
                is_non_count = non_count_cache.get(inst_source)
                if is_non_count is None:
                    is_non_count = _is_non_count_instruction(inst_source)
                    if len(non_count_cache) < 8192:
                        non_count_cache[inst_source] = is_non_count
                if not is_non_count:
                    instructions.append(instruction)
            normalized_source = normalized_cache.get(source_text)
            if normalized_source is None:
                normalized_source = sanitize_pattern_text(source_text).strip()
                if len(normalized_cache) < 8192:
                    normalized_cache[source_text] = normalized_source
            source_index = next(
                (
                    index
                    for index in range(source_cursor, len(source_lines))
                    if source_lines[index].strip() == normalized_source
                ),
                None,
            )
            if source_index is None:
                # Component extraction can reorder pieces; fall back to an
                # earlier exact source occurrence when the forward scan misses.
                source_index = next(
                    (
                        index
                        for index, line in enumerate(source_lines)
                        if line.strip() == normalized_source
                    ),
                    None,
                )
            source_line_number = source_index + 1 if source_index is not None else None
            if source_index is not None:
                source_cursor = source_index + 1
            declared_values = {
                int(instruction.stated_stitch_count)
                for instruction in instructions
                if instruction.stated_stitch_count is not None
            }
            notes: list[str] = []
            if (
                previous_number is not None
                and item_kind == previous_kind
                and number > previous_number + 1
                and not explicit_range_start
            ):
                notes.append(
                    f"Numbering skips from {previous_kind} {previous_number} to "
                    f"{item_kind} {number}; intervening operations are not inferred."
                )
            declared_count = next(iter(declared_values)) if len(declared_values) == 1 else None
            if len(declared_values) > 1:
                notes.append("Multiple different ending counts are stated in this row/round.")

            has_unparsed_suffix = any(
                instruction.is_repeat_block
                and has_unparsed_repeat_suffix(instruction.source_text or "")
                for instruction in instructions
            )
            parser_unparsed = (
                not instructions
                or any(
                    instruction.is_ambiguous or bool(instruction.parse_warnings)
                    for instruction in instructions
                )
                or has_unparsed_suffix
                or len(declared_values) > 1
            )
            needs_context = any(_needs_previous_round(instruction) for instruction in instructions)
            incoming_count = previous_count
            incoming_assumed = previous_assumed
            actual_count: int | None = None
            assumed_count: int | None = None

            if parser_unparsed:
                state: CalculationState = "unparsed"
                notes.append("The written operations were not fully parsed; no calculated count is asserted.")
            elif needs_context and previous_count is None:
                state = "context_unavailable"
                notes.append("A prior stitch count is required for this context-dependent instruction.")
            else:
                available = previous_count
                total = 0
                for instruction in instructions:
                    total += _produced_with_context(instruction, available)
                    if _needs_previous_round(instruction):
                        available = 0
                    elif available is not None:
                        available -= instruction.total_stitches_consumed
                actual_count = total
                state = "verified"
                if declared_count is not None and actual_count != declared_count:
                    state = "declared_mismatch"
                    notes.append(
                        f"Calculated count {actual_count} differs from declared count {declared_count}."
                    )
                elif incoming_assumed:
                    state = "assumed_from_declaration"
                    assumed_count = actual_count
                    notes.append(
                        "This calculation depends on an incoming count previously assumed from a declaration."
                    )

            if state in ("unparsed", "context_unavailable") and declared_count is not None:
                state = "assumed_from_declaration"
                assumed_count = declared_count
                notes.append(
                    "Declared count is carried forward as an assumption; it was not independently calculated."
                )

            assessments.append(
                CountAssessment(
                    piece=str(piece_name),
                    item_kind=item_kind,
                    number=number,
                    source_text=source_text,
                    source_line_number=source_line_number,
                    incoming_count=incoming_count,
                    incoming_count_assumed=incoming_assumed,
                    actual_count=actual_count,
                    declared_count=declared_count,
                    assumed_count=assumed_count,
                    calculation_state=state,
                    notes=tuple(notes),
                )
            )

            if state == "declared_mismatch":
                # Neither the computed value nor the conflicting declaration is
                # a safe basis for later context without human clarification.
                previous_count = None
                previous_assumed = False
            elif actual_count is not None and state in ("verified", "assumed_from_declaration"):
                previous_count = actual_count
                previous_assumed = state == "assumed_from_declaration"
            elif state == "assumed_from_declaration" and assumed_count is not None:
                previous_count = assumed_count
                previous_assumed = True
            else:
                previous_count = None
                previous_assumed = False
            previous_number = _range_end_memo(source_text, number, item_kind)
            previous_kind = item_kind

    return [assessment.to_dict() for assessment in assessments]
