"""
Validator - Main entry point for pattern validation
Implements the multi-pass compiler design for comprehensive pattern validation
"""

import re
from dataclasses import dataclass, field
from enum import Enum as _Enum
from functools import lru_cache
from typing import Any

from ..ast.nodes import InstructionNode, PatternNode
from ..ast.unroller import ASTUnroller
from ..engine.assembly_graph import AssemblyGraph
from ..engine.state_machine import StateMachine
from ..lexer.glossary_extractor import GlossaryExtractor
from ..lexer.markdown_parser import MarkdownParser


@dataclass
class ValidationError:
    """Represents a validation error"""

    line_number: int
    message: str
    severity: str = "error"  # 'error', 'warning', 'info'
    piece_name: str = ""
    round_number: int = 0


@dataclass
class ValidationResult:
    """Result of pattern validation"""

    is_valid: bool
    total_stitches: int
    piece_count: int
    errors: list[ValidationError] = field(default_factory=list)
    warnings: list[ValidationError] = field(default_factory=list)
    info: list[ValidationError] = field(default_factory=list)
    stitch_counts: dict[tuple[str, int], int] = field(default_factory=dict)
    execution_time: float = 0.0
    stitch_count_report: dict | None = None


@lru_cache(maxsize=4096)
def _parse_round_instructions_cached(raw_text: str):
    """Parse one round with the live instruction parser, not the unroller.

    Continuity checks ask for the same round text several times per
    validation; identical rounds (common in generated patterns) parse once.
    Callers treat the returned instructions as read-only.
    """
    from ..parser.grammar import is_row_header
    from ..parser.parser import CrochetParser

    # Bold and code markers hide headers. A single asterisk is a repeat
    # marker, as in "*sc, inc* 6 times", and must not be deleted.
    from ..parser.normalizer import sanitize_pattern_text

    cleaned = sanitize_pattern_text(raw_text or "").strip()
    if not cleaned:
        return None
    header, _header_type, _number, rest, _end = is_row_header(cleaned)
    text = rest if header else cleaned
    return CrochetParser()._parse_instruction_text(text, cleaned)


class PatternValidator:
    """Main validator implementing multi-pass compiler design"""

    def __init__(self):
        self.parser = MarkdownParser()
        self.glossary_extractor = GlossaryExtractor()
        self.unroller = ASTUnroller()
        self.state_machine = StateMachine()
        self.assembly_graph = AssemblyGraph()
        self.errors: list[ValidationError] = []
        self.warnings: list[ValidationError] = []

    def validate(self, pattern_text: str) -> ValidationResult:
        """
        Validate a crochet pattern using multi-pass compiler design

        Pass 1: Extract frontmatter and glossary
        Pass 2: Build AST and unroll loops
        Pass 3: Validate and check topology
        """
        import time

        start_time = time.time()

        # Pass 1: Parse and extract glossary
        pattern_ast = self._pass1_extract_and_parse(pattern_text)

        # Pass 2: Build AST and unroll
        unrolled_instructions = self._pass2_build_and_unroll(pattern_ast)

        # Pass 3: Validate with state machine
        validation_result = self._pass3_validate(unrolled_instructions, pattern_ast)

        # Run deterministic advanced rules only when the written evidence is explicit.
        # These checks are independent of optional AI/provider integrations.
        from .advanced_checks import find_advanced_findings

        for finding in find_advanced_findings(pattern_text):
            if finding.severity == "error":
                collection = validation_result.errors
            elif finding.severity == "info":
                collection = validation_result.info
            else:
                collection = validation_result.warnings
            message = f"[{finding.code}] {finding.message}"
            if not any(
                item.message in {message, finding.message} for item in collection
            ):
                collection.append(
                    ValidationError(
                        line_number=finding.line_number,
                        message=message,
                        severity=finding.severity,
                    )
                )
        validation_result.is_valid = not validation_result.errors

        # Detailed actual-vs-declared accounting is additive. It is attached
        # for inspection but does not alter the compatibility verdict above.
        try:
            from .text_counts import validate_stitch_counts_text

            validation_result.stitch_count_report = validate_stitch_counts_text(
                pattern_text
            ).to_dict()
        except Exception:
            validation_result.stitch_count_report = {
                "availability": "unavailable",
                "parser_coverage_caveats": [
                    "Detailed stitch-count execution did not complete; manually review every row/round body."
                ],
            }

        execution_time = time.time() - start_time
        validation_result.execution_time = execution_time

        return validation_result

    def _pass1_extract_and_parse(self, pattern_text: str) -> PatternNode:
        """Pass 1: Extract glossary and parse markdown structure"""
        # The compiler reads Markdown structure as-authored; the compatibility
        # parser separately handles bold/plain row headers for legacy inputs.
        extracted_glossary = self.glossary_extractor.extract_from_text(pattern_text)
        pattern_ast = self.parser.parse(pattern_text)

        # Merge glossaries
        pattern_ast.glossary.update(extracted_glossary)

        return pattern_ast

    def _pass2_build_and_unroll(
        self, pattern_ast: PatternNode
    ) -> dict[str, list[list[InstructionNode]]]:
        """Pass 2: Unroll all loops and repeats into atomic instructions"""
        unrolled = {}

        for piece in pattern_ast.pieces:
            piece_instructions = []
            prev_stitch_count = 0

            for round_node in piece.rounds:
                # Unroll the round instructions
                instructions = self.unroller.unroll_round(
                    round_node.raw_text, round_node.line_number, prev_stitch_count
                )

                piece_instructions.append(instructions)

                # Calculate expected stitch count for next round
                prev_stitch_count = self.unroller.calculate_round_stitch_count(
                    instructions, prev_stitch_count
                )

            unrolled[piece.name] = piece_instructions

        return unrolled

    def _pass3_validate(
        self,
        unrolled_instructions: dict[str, list[list[InstructionNode]]],
        pattern_ast: PatternNode,
    ) -> ValidationResult:
        """Pass 3: Validate using state machine and check topology"""
        total_stitches = 0
        stitch_counts = {}

        # Validate each piece
        for piece_name, piece_rounds in unrolled_instructions.items():
            piece = pattern_ast.get_piece(piece_name)
            if not piece:
                continue

            prev_count = 0
            previous_loops = None
            foundation_chain = None
            last_number = None
            round_nodes = piece.rounds

            for round_idx, instructions in enumerate(piece_rounds, 1):
                raw_text = ""
                line_number = 0
                number = None
                if round_idx - 1 < len(round_nodes):
                    raw_text = round_nodes[round_idx - 1].raw_text
                    line_number = round_nodes[round_idx - 1].line_number
                    number = round_nodes[round_idx - 1].number
                # A repeated "Round 1" is a new piece when headings were not split.
                if number is not None and last_number is not None and (
                    number <= last_number or number > last_number + 1
                ):
                    previous_loops = None
                    foundation_chain = None
                if number is not None:
                    # Range headers ("Rounds 2-3: ...") are one AST node
                    # spanning several numbers; the next node's number
                    # legitimately follows the range end, so track the
                    # end instead of mistaking the gap for a new piece.
                    from ..parser.grammar import is_row_header

                    _hdr, _kind, _start, _rest, _endnum = is_row_header(raw_text)
                    last_number = _endnum if _endnum else number
                parsed = self._parsed_round_instructions(raw_text)
                if parsed is not None:
                    message = self._continuity_message(
                        raw_text, line_number, previous_loops, foundation_chain
                    )
                    if message:
                        self.errors.append(
                            ValidationError(
                                line_number=line_number,
                                message=message,
                                severity="error",
                                piece_name=piece_name,
                                round_number=round_idx,
                            )
                        )
                    counted = self._loops_after_round(raw_text, previous_loops)
                    ops = [op for inst in parsed for op in inst.operations]
                    if ops and all(
                        getattr(op.stitch_type, "value", "") == "chain" for op in ops
                    ):
                        foundation_chain = counted
                    else:
                        foundation_chain = None
                    previous_loops = counted
                    stitch_counts[(piece_name, round_idx)] = counted
                    total_stitches += counted or 0
                    prev_count = counted or 0
                    continue
                # Initialize state machine for this round
                if round_idx == 1:
                    # Foundation round: works into a magic ring / chain,
                    # stitches are created fresh (no previous canvas to consume)
                    self.state_machine.initialize_round(0, round_idx, create_mode=True)
                else:
                    self.state_machine.initialize_round(prev_count, round_idx)

                # Execute each instruction
                round_stitches = 0
                for instr in instructions:
                    # Validate directional movement
                    self.state_machine.validate_directional_movement(instr)

                    # Execute instruction
                    produced = self.state_machine.execute_instruction(instr)
                    round_stitches += produced

                    # Check for errors
                    if self.state_machine.errors:
                        for error in self.state_machine.errors:
                            self.errors.append(
                                ValidationError(
                                    line_number=instr.line_number,
                                    message=error,
                                    severity="error",
                                    piece_name=piece_name,
                                    round_number=round_idx,
                                )
                            )
                        self.state_machine.errors.clear()

                    # Check for warnings
                    if self.state_machine.warnings:
                        for warning in self.state_machine.warnings:
                            self.warnings.append(
                                ValidationError(
                                    line_number=instr.line_number,
                                    message=warning,
                                    severity="warning",
                                    piece_name=piece_name,
                                    round_number=round_idx,
                                )
                            )
                        self.state_machine.warnings.clear()

                # Finalize round. This path is only for text the live parser
                # could not read. Parsed rounds are checked above.
                final_count = self.state_machine.finalize_round()
                previous_loops = None
                foundation_chain = None
                stitch_counts[(piece_name, round_idx)] = final_count
                total_stitches += final_count
                prev_count = final_count

        # Validate assembly (if multiple pieces)
        if len(pattern_ast.pieces) > 1:
            self._validate_assembly(pattern_ast)

        is_valid = len(self.errors) == 0

        return ValidationResult(
            is_valid=is_valid,
            total_stitches=total_stitches,
            piece_count=len(pattern_ast.pieces),
            errors=self.errors.copy(),
            warnings=self.warnings.copy(),
            stitch_counts=stitch_counts,
        )

    def _parsed_round_instructions(self, raw_text: str):
        """Parse one round with the live instruction parser, not the unroller."""
        return _parse_round_instructions_cached(raw_text or "")

    def _context_consumed(self, instructions, previous) -> int:
        """Loops a round works into, expanding 'each st around'."""
        context = {"each_stitch_around", "each_stitch_across", "remaining"}
        skip = {"join", "foundation", "foundation_chain"}
        from ..model.stitch import STITCH_CONSUMPTION

        total = 0
        for instruction in instructions:
            unit_consumed = _around_unit_consumption(instruction)
            if unit_consumed:
                # '(unit) around' tiles the previous round once per full
                # unit; it does not consume the whole round per op.
                if previous is not None:
                    total += (previous // unit_consumed) * unit_consumed
                continue
            for op in instruction.operations:
                value = getattr(op.stitch_type, "value", "")
                target = getattr(op, "into_stitch", None)
                if value in ("chain", "magic_ring") or target in skip:
                    continue
                if target in context:
                    total += 0 if previous is None else previous
                    continue
                if target == "next_multi":
                    total += 1 if int(op.count) > 0 else 0
                    continue
                total += STITCH_CONSUMPTION.get(op.stitch_type, 1) * int(op.count)
        return total

    def _continuity_message(self, raw_text, line_number, previous, foundation_chain):
        """Flag a count change that the stitches do not explain.

        '(sc, inc) x 6' after 6 stitches is an increase, so it is not a loop
        error. '9 sc' after '10 sc' is. A starting chain is the base for the
        next row, and one turning-chain row may use one less stitch.
        """
        instructions = self._parsed_round_instructions(raw_text) or []
        ops = [op for instruction in instructions for op in instruction.operations]
        if not ops or previous is None:
            return None
        if all(getattr(op.stitch_type, "value", "") == "chain" for op in ops):
            return None
        values = {getattr(op.stitch_type, "value", "") for op in ops}
        produced = self._loops_after_round(raw_text, previous)
        consumed = self._context_consumed(instructions, previous)
        if consumed > previous:
            excess = consumed - previous
            noun = "stitch" if excess == 1 else "stitches"
            return (
                f"Line {line_number}: this round consumes {consumed} "
                f"{'stitch' if consumed == 1 else 'stitches'}, "
                f"but only {previous} {'is' if previous == 1 else 'are'} "
                f"available from the previous round; "
                f"{excess} extra {noun} "
                f"{'is' if excess == 1 else 'are'} requested."
            )
        if produced < previous and "decrease" not in values:
            if foundation_chain and produced == foundation_chain - 1:
                return None
            noun = "stitch" if produced == 1 else "stitches"
            return (
                f"Line {line_number}: worked {produced} {noun} into {previous} "
                f"without a decrease."
            )
        return None

    def _loops_after_round(self, raw_text: str, previous) -> int | None:
        """Stitches the next round can work into.

        Returns None when the base this round works into is not visible to
        this pass (a context instruction such as "sc in each ch across"
        whose foundation line the AST does not carry as a round): the
        produced count is then unknown, not the raw operation count.
        """
        instructions = self._parsed_round_instructions(raw_text) or []
        ops = [op for instruction in instructions for op in instruction.operations]
        if ops and all(
            getattr(op.stitch_type, "value", "") == "chain" for op in ops
        ):
            return sum(int(op.count) for op in ops)
        total = 0
        available = previous
        for instruction in instructions:
            if available is None and _needs_previous_round(instruction):
                return None
            total += _produced_with_context(instruction, available)
            if _needs_previous_round(instruction):
                available = 0
            elif available is not None:
                available -= instruction.total_stitches_consumed
        return total

    def _validate_assembly(self, pattern_ast: PatternNode):
        """Validate assembly connections between pieces"""
        # Register all pieces
        for piece in pattern_ast.pieces:
            self.assembly_graph.register_piece(
                piece.name,
                {
                    "construction_type": piece.construction_type.value,
                    "round_count": len(piece.rounds),
                },
            )

        # Check for assembly instructions in pattern text
        # This would need to be enhanced to detect join instructions
        # For now, just validate completeness
        orphans = self.assembly_graph.detect_orphan_pieces()
        recorded_joins = bool(getattr(self.assembly_graph, "edges", None))

        # With no recorded joins, every piece looks orphaned. That is not
        # evidence of a bad pattern, and a heading used to swallow later
        # rounds into the piece name.
        if orphans and recorded_joins:
            names = [name.splitlines()[0].strip() for name in orphans]
            self.warnings.append(
                ValidationError(
                    line_number=0,
                    message=f"Pieces without joins detected: {', '.join(names)}",
                    severity="warning",
                )
            )


if __name__ == "__main__":
    print("✅ Pattern Validator")
    print("=" * 60)

    validator = PatternValidator()

    test_pattern = """
# Simple Amigurumi Ball

## Body (worked in rounds)
Round 1: 6 sc in magic ring (6)
Round 2: inc in each st around (12)
Round 3: *sc 1, inc* rep around (18)
Round 4: sc in each st around (18)
Round 5: *sc 2, dec* rep around (12)
Round 6: dec around (6)

## Glossary
sc - single crochet
inc - increase
dec - decrease
rep - repeat
"""

    result = validator.validate(test_pattern)

    print("\nValidation Result:")
    print(f"  Valid: {result.is_valid}")
    print(f"  Total Stitches: {result.total_stitches}")
    print(f"  Pieces: {result.piece_count}")
    print(f"  Execution Time: {result.execution_time:.3f}s")

    print("\nStitch Counts:")
    for (piece, round_num), count in sorted(result.stitch_counts.items()):
        print(f"  {piece} Round {round_num}: {count} stitches")

    if result.errors:
        print(f"\n❌ Errors ({len(result.errors)}):")
        for error in result.errors[:5]:
            print(f"  Line {error.line_number}: {error.message}")

    if result.warnings:
        print(f"\n⚠️ Warnings ({len(result.warnings)}):")
        for warning in result.warnings[:5]:
            print(f"  Line {warning.line_number}: {warning.message}")

    print("\n✅ Pattern Validator working!")


# ============================================================================
# ============================================================================
# Compatibility exports
# ============================================================================

class Severity(_Enum):
    INFO = "info"
    WARNING = "warning"
    ERROR = "error"
    CRITICAL = "critical"


@dataclass
class _CompatFinding:
    """Legacy finding object used by AI and suggestion consumers."""

    message: str
    severity: str = "error"
    location: str = ""

    def __str__(self) -> str:
        return self.message


@dataclass(frozen=True)
class FindingRecord:
    """Stable additive machine-readable representation of a finding."""

    rule_id: str
    severity: str
    message: str
    location: str | None = None
    expected: int | None = None
    actual: int | None = None
    source_line: str | None = None
    suggestion: str = ""

    def to_dict(self) -> dict:
        return {
            "rule_id": self.rule_id,
            "severity": self.severity,
            "message": self.message,
            "location": self.location,
            "expected": self.expected,
            "actual": self.actual,
            "source_line": self.source_line,
            "suggestion": self.suggestion,
        }


# One-line fixes shown beside findings. Keyed by rule id; rules without
# an entry simply show no suggestion.
_SUGGESTIONS = {
    "CPC.STITCH.STATED_COUNT_MISMATCH": (
        "Recount the operations in this line, then correct the operations "
        "or the stated total so they agree."
    ),
    "CPC.STITCH.REPEAT_OVERCONSUMPTION": (
        "Remove stitches from the repeat (fewer stitches per repeat or "
        "fewer repeats), or check the incoming count."
    ),
    "CPC.STITCH.OVERCONSUMPTION": (
        "Remove stitches from the repeat (fewer stitches per repeat or "
        "fewer repeats), or check the incoming count."
    ),
    "CPC.STITCH.LARGE_INCREASE_REVIEW": (
        "If the jump is intended shaping, keep it; otherwise spread the "
        "increases over more rounds."
    ),
    "CPC.SHAPE.LARGE_STEP_REVIEW": (
        "If the jump is intended shaping, keep it; otherwise spread the "
        "change over more rounds."
    ),
    "CPC.COUNT.ASSUMPTION_OR_CONTEXT_REVIEW": (
        "This count was assumed from the stated total; verify the "
        "stitch operators in this line by hand."
    ),
    "CPC.COUNT.NUMBERING_GAP_REVIEW": (
        "Add the missing round/row, or renumber so the sequence is "
        "continuous."
    ),
    "CPC.PARSER.ROW_UNPARSED": (
        "Rewrite the line in a supported phrasing (see README) and "
        "check for typos in stitch abbreviations."
    ),
    "CPC.PARSER.REPEAT_SUFFIX_UNPARSED": (
        "Check the text after the repeat multiplier; part of it may "
        "not have been read as stitches."
    ),
    "CPC.PARSER.EMPTY_ROW_BODY": (
        "Add the stitch instructions for this row/round, or remove "
        "the empty header."
    ),
}


RULESET_ID = "CPC-RULESET-1"


@dataclass
class ValidationReport:
    """
    Compatibility report shared by the validator, AI, visualization, PDF,
    and web layers.
    """

    valid: bool = True
    errors: list[str | _CompatFinding] = field(default_factory=list)
    warnings: list[str | _CompatFinding] = field(default_factory=list)
    stitch_count: int = 0
    score: int | None = 100
    overall_status: str = "PASS"
    stitch_counts: dict[tuple[str, int], int] = field(default_factory=dict)
    row_transitions: list[dict] = field(default_factory=list)
    consistency: bool = True
    not_checked: list[str] = field(default_factory=list)
    findings: list[FindingRecord] = field(default_factory=list)
    count_assessments: list[dict] = field(default_factory=list)
    ruleset_id: str = RULESET_ID
    stitch_count_report: dict | None = None

    @property
    def has_errors(self) -> bool:
        return bool(self.errors)

    @property
    def is_valid(self) -> bool:
        return self.valid

    @property
    def total_lines(self) -> int:
        """Counted row/round lines in the assessment trace."""
        return len(self.count_assessments)

    @property
    def verified_lines(self) -> int:
        """Assessed lines whose count was calculated, not assumed."""
        return sum(
            1
            for assessment in self.count_assessments
            if assessment.get("calculation_state") == "verified"
        )

    @property
    def score_text(self) -> str:
        """Human score label: a number only when a score was earned."""
        if self.score is not None:
            return f"{self.score}/100"
        if self.total_lines:
            return (
                f"not scored ({self.verified_lines} of {self.total_lines} "
                "lines verified)"
            )
        return "not scored"

    def to_dict(self) -> dict:
        """Return a JSON-safe report without dropping per-piece counts."""
        stitch_counts: dict[str, dict[str, int] | int] = {}
        for key, count in self.stitch_counts.items():
            if isinstance(key, tuple) and len(key) == 2:
                piece, ordinal = key
                piece_counts = stitch_counts.setdefault(str(piece), {})
                if isinstance(piece_counts, dict):
                    piece_counts[str(ordinal)] = count
            else:
                stitch_counts[str(key)] = count

        return {
            "valid": self.valid,
            "errors": [getattr(item, "message", str(item)) for item in self.errors],
            "warnings": [getattr(item, "message", str(item)) for item in self.warnings],
            "stitch_count": self.stitch_count,
            "score": self.score,
            "score_text": self.score_text,
            "verified_lines": self.verified_lines,
            "total_lines": self.total_lines,
            "overall_status": self.overall_status,
            "stitch_counts": stitch_counts,
            "row_transitions": self.row_transitions,
            "consistency": self.consistency,
            "not_checked": list(self.not_checked),
            "findings": [finding.to_dict() for finding in self.findings],
            "count_assessments": list(self.count_assessments),
            "stitch_count_report": self.stitch_count_report,
            "ruleset_id": self.ruleset_id,
        }


@lru_cache(maxsize=8)
def _source_line_index(
    source_text: str,
) -> tuple[tuple[str, ...], dict[int, int], dict[int, int], dict[int, int]]:
    """Raw lines plus first-header-index maps for one source text.

    Built once per source text (audit M1): the previous implementation
    re-sanitised the whole pattern and re-scanned every line through
    ``is_row_header`` for every single finding, which made validation
    quadratic in pattern size. Maps are keyed by header number and give
    the first matching header in document order, split by header kind:
    any header, Row headers only, and non-Row headers only.
    """
    from ..parser.grammar import is_row_header
    from ..parser.normalizer import sanitize_pattern_text

    lines = tuple(source_text.splitlines())
    first_any: dict[int, int] = {}
    first_row: dict[int, int] = {}
    first_round: dict[int, int] = {}
    for index, candidate in enumerate(sanitize_pattern_text(source_text).splitlines()):
        clean = candidate.strip()
        for marker in ("- ", "* ", "+ "):
            if clean.startswith(marker):
                clean = clean[len(marker) :].strip()
                break
        is_header, header_type, header_number, _, _ = is_row_header(clean)
        if not is_header or header_number is None:
            continue
        first_any.setdefault(header_number, index)
        if header_type.lower() == "row":
            first_row.setdefault(header_number, index)
        else:
            first_round.setdefault(header_number, index)
    return lines, first_any, first_row, first_round


def _finding_source(message: str, source_text: str) -> tuple[str | None, str | None]:
    """Resolve source location and source line when a finding exposes one."""
    line_match = re.match(r"^Line (\d+):", message)
    label_match = (
        None
        if line_match
        else re.match(r"^(Round/row|Round|Row|Rnd) (\d+)\b", message, re.IGNORECASE)
    )
    if not line_match and not label_match:
        return None, None

    try:
        lines, first_any, first_row, first_round = _source_line_index(source_text)
    except Exception:
        lines = tuple(source_text.splitlines())
        first_any = first_row = first_round = {}

    if line_match:
        number = int(line_match.group(1))
        source_line = lines[number - 1].strip() if number <= len(lines) else None
        return f"Line {number}", source_line

    assert label_match is not None  # narrowed above
    label = label_match.group(1)
    number = int(label_match.group(2))
    location = f"{label} {number}"
    table = (
        first_row
        if label.lower() == "row"
        else first_round
        if label.lower() == "round"
        else first_any
    )
    index = table.get(number)
    if index is not None and index < len(lines):
        return location, lines[index].strip()
    return location, None


def _finding_record(message: str, severity: str, source_text: str) -> FindingRecord:
    """Assign audited IDs to known findings; keep legacy findings explicit."""
    rule_id = "CPC.LEGACY.UNCLASSIFIED"
    expected = None
    actual = None

    repeat = re.search(
        r"\b(?:Round|Row) (\d+) consumes (\d+) stitches but "
        r"(?:Round|Row) (\d+) produced (\d+) stitches\b",
        message,
        re.IGNORECASE,
    )
    increase = re.search(
        r"\b(?:Round|Row) (\d+) jumps from (\d+) to (\d+)\. "
        r"More than doubling is a large increase",
        message,
        re.IGNORECASE,
    )
    stated = re.search(
        r"\b(?:Round/row|Round|Row) (\d+): stated (\d+) stitches "
        r"but operations produce (\d+)",
        message,
        re.IGNORECASE,
    )
    shape_step = re.search(
        r"\b(?:Round/row|Round|Row) (\d+): 12 to 24 stitches doubles "
        r"the count in one round",
        message,
        re.IGNORECASE,
    )

    coded = re.match(r"^\[(CPC\.[A-Z0-9_.-]+)\]", message)
    consumes = re.search(
        r"this round consumes (\d+) stitch(?:es)?, but only (\d+) (?:are|is) available",
        message,
        re.IGNORECASE,
    )
    states = re.search(
        r"(?:Round|Row) (\d+) states (\d+) stitches, but operations produce (\d+)",
        message,
        re.IGNORECASE,
    )
    if coded:
        rule_id = coded.group(1)
        coded_consumes = re.search(
            r"consumes (\d+) stitch(?:es)?, but only (\d+)",
            message,
            re.IGNORECASE,
        )
        coded_states = re.search(
            r"states (\d+) stitch(?:es)?, but countable stitch operations "
            r"produce (\d+)",
            message,
            re.IGNORECASE,
        )
        if coded_consumes:
            actual = int(coded_consumes.group(1))
            expected = int(coded_consumes.group(2))
        elif coded_states:
            expected = int(coded_states.group(1))
            actual = int(coded_states.group(2))
    elif consumes:
        rule_id = "CPC.STITCH.REPEAT_OVERCONSUMPTION"
        actual, expected = int(consumes.group(1)), int(consumes.group(2))
    elif repeat:
        rule_id = "CPC.STITCH.REPEAT_OVERCONSUMPTION"
        expected = int(repeat.group(4))
        actual = int(repeat.group(2))
    elif increase:
        rule_id = "CPC.STITCH.LARGE_INCREASE_REVIEW"
        expected = int(increase.group(2))
        actual = int(increase.group(3))
    elif stated:
        rule_id = "CPC.STITCH.STATED_COUNT_MISMATCH"
        expected = int(stated.group(2))
        actual = int(stated.group(3))
    elif states:
        rule_id = "CPC.STITCH.STATED_COUNT_MISMATCH"
        expected = int(states.group(2))
        actual = int(states.group(3))
    elif shape_step:
        rule_id = "CPC.SHAPE.LARGE_STEP_REVIEW"
        severity = "warning"
        expected = 12
        actual = 24
    elif "text after the repeat may be unparsed" in message:
        rule_id = "CPC.PARSER.REPEAT_SUFFIX_UNPARSED"
        severity = "review"
    elif "parser could not fully interpret" in message:
        rule_id = "CPC.PARSER.ROW_UNPARSED"
        severity = "review"
    elif "row/round header has no instruction body" in message:
        rule_id = "CPC.PARSER.EMPTY_ROW_BODY"
        severity = "review"
    elif "parser coverage could not complete" in message:
        rule_id = "CPC.PARSER.COVERAGE_AUDIT_FAILED"
        severity = "review"
    elif "count calculation is not fully verified" in message:
        rule_id = "CPC.COUNT.ASSUMPTION_OR_CONTEXT_REVIEW"
        severity = "review"
    elif "numbering skips" in message:
        rule_id = "CPC.COUNT.NUMBERING_GAP_REVIEW"
        severity = "review"

    location, source_line = _finding_source(message, source_text)
    return FindingRecord(
        rule_id=rule_id,
        severity=severity,
        message=message,
        location=location,
        expected=expected,
        actual=actual,
        source_line=source_line,
        suggestion=_SUGGESTIONS.get(rule_id, ""),
    )


def _build_finding_records(
    errors: list[str],
    warnings: list[str],
    not_checked: list[str],
    source_text: str,
) -> list[FindingRecord]:
    records = [
        _finding_record(str(message), "error", source_text) for message in errors
    ]
    records.extend(
        _finding_record(str(message), "warning", source_text) for message in warnings
    )
    records.extend(
        _finding_record(str(message), "review", source_text) for message in not_checked
    )
    unique: list[FindingRecord] = []
    seen: set[tuple] = set()
    for record in records:
        key = (
            record.rule_id,
            record.severity,
            record.location,
            record.expected,
            record.actual,
            record.source_line,
        )
        if key not in seen:
            seen.add(key)
            unique.append(record)
    return unique


_CONTEXT_TARGETS = ("each_stitch_around", "each_stitch_across", "each_chain", "remaining")


def _needs_previous_round(instruction) -> bool:
    """True when a context target is not satisfied by a local foundation.

    A foundation chain in the same instruction supplies the ``each_chain``
    context, and a foundation row supplies its own across/around sites. These
    are local counts, not assumptions about a previous row or round.
    """
    targets = {
        getattr(operation, "into_stitch", None)
        for operation in getattr(instruction, "operations", []) or []
    }
    local_targets = set()
    if "foundation_chain" in targets:
        local_targets.add("each_chain")
    if "foundation" in targets:
        local_targets.update({"each_stitch_around", "each_stitch_across"})
    return bool((targets & set(_CONTEXT_TARGETS)) - local_targets)


_ORDINAL_WORDS = {
    "first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5, "sixth": 6,
    "seventh": 7, "eighth": 8, "ninth": 9, "tenth": 10, "eleventh": 11,
    "twelfth": 12,
}


def _chain_skip_from_source(source: str) -> int:
    """Chains skipped to reach an ordinal target ("in 4th ch from hook" -> 3)."""
    match = re.search(
        r"\b(\d+)(?:st|nd|rd|th)\s+(?:ch|chain)\s+from\s+hook\b",
        source,
        re.IGNORECASE,
    )
    if match:
        return max(int(match.group(1)) - 1, 0)
    match = re.search(
        r"\b(first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth|"
        r"eleventh|twelfth)\s+(?:ch|chain)\s+from\s+hook\b",
        source,
        re.IGNORECASE,
    )
    if match:
        return _ORDINAL_WORDS[match.group(1).lower()] - 1
    return 0


def _around_unit_consumption(instruction) -> int | None:
    """Stitches one '(unit) around' repetition consumes, or None.

    Applies only to around repeats (is_repeat_block with repeat_count
    None); single-stitch units keep the legacy context-op accounting.
    """
    if not (
        getattr(instruction, "is_repeat_block", False)
        and getattr(instruction, "repeat_count", None) is None
        and getattr(instruction, "repeat_unit", None)
    ):
        return None
    from ..model.stitch import STITCH_CONSUMPTION

    def _unit_consume(op) -> int:
        if getattr(op, "into_stitch", None) == "next_multi":
            return 1 if int(getattr(op, "count", 1) or 1) > 0 else 0
        return STITCH_CONSUMPTION.get(op.stitch_type, 1) * int(
            getattr(op, "count", 1) or 1
        )

    consumed = sum(_unit_consume(op) for op in instruction.repeat_unit)
    return consumed or None


def _produced_with_context(instruction, previous: int | None) -> int:
    """Count stitches produced, expanding context-dependent operations.

    'inc in each st around' is stored as one increase. Without the previous
    round that is 2, not 12. A joined foundation chain ('ch 40, sl st to
    join') counts as the chain length. A turning chain does not.
    """
    ops = getattr(instruction, "operations", []) or []
    targets = {getattr(op, "into_stitch", None) for op in ops}
    has_foundation = "foundation" in targets
    has_foundation_chain = "foundation_chain" in targets
    needs_context = bool(targets & set(_CONTEXT_TARGETS))
    if not has_foundation and not has_foundation_chain and not needs_context and not targets & {"join"}:
        return instruction.total_stitches_produced
    if needs_context and previous is None and not has_foundation and not has_foundation_chain:
        return instruction.total_stitches_produced

    from ..model.stitch import STITCH_CONSUMPTION, STITCH_PRODUCTION

    unit_consumed = _around_unit_consumption(instruction)
    if unit_consumed:
        if previous is None:
            return instruction.total_stitches_produced
        produced_unit = sum(
            STITCH_PRODUCTION.get(op.stitch_type, 1)
            * int(getattr(op, "count", 1) or 1)
            for op in instruction.repeat_unit
        )
        return (previous // unit_consumed) * produced_unit

    remaining = 0 if previous is None else previous
    total = 0
    # Audit H1a/H2: any ordinal ("dc in 4th ch from hook") skips n-1 chains,
    # and a counted contextual stitch ("2 sc in each st around") produces
    # `count` stitches per available stitch.
    chain_skip = _chain_skip_from_source(instruction.source_text or "")
    for op in ops:
        target = getattr(op, "into_stitch", None)
        if target == "foundation":
            total += op.count
            remaining = op.count
            continue
        if target == "foundation_chain":
            remaining = max(int(op.count) - chain_skip, 0)
            continue
        if target == "join":
            continue
        if target in _CONTEXT_TARGETS:
            per = STITCH_PRODUCTION.get(op.stitch_type, 1)
            sites = remaining
            if target == "each_chain" and not has_foundation_chain and chain_skip:
                sites = max(sites - chain_skip, 0)
            total += sites * per * max(1, int(getattr(op, "count", 1) or 1))
            remaining = 0
            continue
        per = STITCH_PRODUCTION.get(op.stitch_type, 1)
        cons = STITCH_CONSUMPTION.get(op.stitch_type, 1)
        total += op.count * per
        remaining -= op.count * cons
    return total


def _group_consecutive_notes(notes: list[str]) -> list[str]:
    """Collapse consecutive unverified-line notes into ranges.

    "Line 7: ...", "Line 8: ...", "Line 9: ..." with identical text after
    the number become one "Lines 7\u20139: ..." entry. Notes of any other
    shape, or with differing text, pass through unchanged and in order.
    """
    pattern = re.compile(r"^(Line|Round|Row) (\d+): (.*)$")
    grouped: list[str] = []
    pending: list | None = None  # [label, suffix, first, last]

    def flush() -> None:
        nonlocal pending
        if pending is None:
            return
        label, suffix, first, last = pending
        if first == last:
            grouped.append(f"{label} {first}: {suffix}")
        elif label == "Line":
            grouped.append(f"Lines {first}\u2013{last}: {suffix}")
        else:
            grouped.append(f"{label} {first}\u2013{last}: {suffix}")
        pending = None

    for note in notes:
        match = pattern.match(note)
        if match is None:
            flush()
            grouped.append(note)
            continue
        label, number, suffix = match.group(1), int(match.group(2)), match.group(3)
        if (
            pending is not None
            and pending[0] == label
            and pending[1] == suffix
            and pending[3] == number - 1
        ):
            pending[3] = number
        else:
            flush()
            pending = [label, suffix, number, number]
    flush()
    return grouped


def apply_empty_pattern_verdict(report: ValidationReport) -> ValidationReport:
    """Downgrade a PASS report over text with no countable stitches (audit H3).

    ``validate_pattern`` is also the oracle for single-sentence phrase-rule
    checks, where a fragment with no parseable rounds legitimately reports
    PASS when no rule fires. Full-pattern surfaces (web checker, verdict
    API) must not present that as a earned 100/100: when nothing was
    counted, the honest verdict is NEEDS_REVIEW with no score.
    """
    if (
        report.overall_status == "PASS"
        and report.stitch_count == 0
        and not report.stitch_counts
    ):
        report.overall_status = "NEEDS_REVIEW"
        report.score = None
        report.valid = False
        report.warnings.append(
            _CompatFinding(
                "No pattern instructions found in the text; nothing could be checked.",
                "warning",
                "",
            )
        )
    return report


def validate_pattern(pattern_input: Any, strict: bool = False) -> ValidationReport:
    """
    Validate raw pattern text or a parsed Pattern object and return the
    compatibility ValidationReport expected by legacy callers.
    """

    pattern_text: str | None
    if isinstance(pattern_input, str):
        pattern_text = pattern_input
    else:
        pattern_text = getattr(pattern_input, "source_text", None)

    if not isinstance(pattern_text, str):
        raise TypeError(
            "validate_pattern expects pattern text or a parsed Pattern with source_text"
        )

    result = PatternValidator().validate(pattern_text)

    errors = [item.message for item in result.errors]
    warnings = [item.message for item in result.warnings]
    error_locations: dict[str, str] = {}
    warning_locations: dict[str, str] = {}

    # Compatibility check for stated stitch counts.
    # The compiler pipeline validates spatial consumption, while the legacy
    # suite also expects internal counts such as "(sc, inc) x 7 (18)" to fail
    # because the operations produce 21 stitches, not 18.
    # "each st around" / "remaining" are resolved from the previous round
    # instead of the placeholder count stored on the operation.
    try:
        from ..parser.parser import parse_pattern
        from ..verification.limits import has_unparsed_repeat_suffix
        from .count_assessment import (
            _is_explicit_range_start,
            _is_non_count_instruction,
        )

        parsed = (
            pattern_input
            if not isinstance(pattern_input, str)
            else parse_pattern(pattern_text)
        )
        if parsed.pieces and len(parsed.pieces) > 1:
            groups = [
                piece.rounds or piece.rows
                for piece in parsed.pieces
                if piece.rounds or piece.rows
            ]
        else:
            groups = [parsed.rounds or parsed.rows]

        for rows_or_rounds in groups:
            previous = None
            previous_number = None
            previous_kind = None

            for item in rows_or_rounds:
                item_kind = "Round" if hasattr(item, "round_number") else "Row"
                is_row = item_kind == "Row"
                number = int(
                    getattr(item, "round_number", getattr(item, "row_number", 0))
                )
                available_at_start = previous
                if previous_number is not None and (
                    item_kind != previous_kind
                    or number <= previous_number
                    or (
                        number > previous_number + 1
                        and not _is_explicit_range_start(
                            str(getattr(item, "source_text", "") or ""),
                            number,
                            item_kind,
                        )
                    )
                ):
                    previous = None
                produced_this_round = 0
                available = previous
                round_unverified = False
                for instruction in item.instructions:
                    if _is_non_count_instruction(instruction.source_text or ""):
                        continue
                    if (
                        instruction.is_ambiguous
                        or bool(instruction.parse_warnings)
                        or (_needs_previous_round(instruction) and available is None)
                        or (
                            instruction.is_repeat_block
                            and has_unparsed_repeat_suffix(instruction.source_text or "")
                        )
                    ):
                        round_unverified = True
                        continue
                    available_before = available
                    computed = _produced_with_context(instruction, available)
                    produced_this_round += computed
                    if _needs_previous_round(instruction):
                        available = 0
                    elif available is not None:
                        available -= instruction.total_stitches_consumed

                    round_label = str(
                        getattr(item, "round_number", getattr(item, "row_number", "?"))
                    )
                    stated = getattr(instruction, "stated_stitch_count", None)
                    # '(unit) around' must tile the available stitches; any
                    # remainder is reported whether or not a count is stated
                    # (the canonical engine fails the same inputs).
                    unit_consumed = _around_unit_consumption(instruction)
                    if unit_consumed and available_before:
                        remainder = available_before % unit_consumed
                        if remainder:
                            message = (
                                f"{item_kind} {round_label}: repeating the unit "
                                f"around leaves {remainder} "
                                f"{'stitch' if remainder == 1 else 'stitches'} unworked "
                                f"(previous round has {available_before}); "
                                "the unit does not tile the round."
                            )
                            if message not in errors:
                                errors.append(message)
                                error_locations[message] = f"{item_kind} {number}"
                    if stated is None:
                        continue
                    # Productions this compatibility loop cannot judge:
                    # per-site edge repeats ("into each row end across")
                    # multiply by a site count the loop does not track (the
                    # detailed trace resolves them via row_end_sites), so
                    # the stated total is unverifiable here. Chain bridges
                    # after worked stitches occupy loop positions included
                    # in the stated total, while the model total excludes
                    # every chain (turning chains correctly so); add the
                    # non-leading chain counts back for the comparison.
                    stated_ops = getattr(instruction, "operations", []) or []
                    if any(
                        getattr(op, "into_stitch", None) == "each_row_end"
                        for op in stated_ops
                    ):
                        continue
                    bridge_chains = 0
                    seen_work = False
                    for op in stated_ops:
                        op_value = getattr(
                            getattr(op, "stitch_type", None), "value", ""
                        )
                        if op_value in ("chain", "turning_chain"):
                            if seen_work and op_value == "chain":
                                bridge_chains += int(getattr(op, "count", 0) or 0)
                        else:
                            seen_work = True
                    if bridge_chains:
                        computed += bridge_chains
                    round_label = str(
                        getattr(item, "round_number", getattr(item, "row_number", "?"))
                    )
                    if computed != stated:
                        round_label = str(
                            getattr(item, "round_number", getattr(item, "row_number", "?"))
                        )
                        plain = (
                            _needs_previous_round(instruction)
                            and previous is not None
                            and not any(
                                getattr(getattr(op, "stitch_type", None), "value", "")
                                in ("increase", "decrease")
                                for op in instruction.operations
                            )
                        )
                        if plain:
                            message = (
                                f"Round/row {round_label}: plain round received {previous} {'stitch' if previous == 1 else 'stitches'} "
                                f"and has no increase or decrease, but states {stated}."
                            )
                        elif is_row:
                            # Keep the legacy Row wording as well as the newer
                            # Round/row diagnostic below; downstream clients use
                            # the former wording to recognize row count conflicts.
                            message = (
                                f"Row {round_label} states {stated} {'stitch' if stated == 1 else 'stitches'}, but operations "
                                f"produce {computed}."
                            )
                        else:
                            message = (
                                f"Round/row {round_label}: "
                                f"stated {stated} {'stitch' if stated == 1 else 'stitches'} but operations produce {computed}"
                            )
                        if message not in errors:
                            errors.append(message)
                            error_locations[message] = f"{item_kind} {number}"

                # "DO NOT TURN" continues the same row; it is not a turn
                # that leaves stitches behind.
                turn_search_text = re.sub(
                    r"\bdo\s+not\s+turn\b",
                    "",
                    str(getattr(item, "source_text", "")),
                    flags=re.IGNORECASE,
                )
                if (
                    is_row
                    and available_at_start is not None
                    and available is not None
                    and available > 0
                    and re.search(r"\bturn\b", turn_search_text, re.IGNORECASE)
                ):
                    message = (
                        f"Row {number} turns with {available} "
                        f"{'stitch' if available == 1 else 'stitches'} unworked; "
                        "check the short-row shaping."
                    )
                    if message not in warnings:
                        warnings.append(message)
                        warning_locations[message] = f"Row {number}"
                if (
                    not round_unverified
                    and previous is None
                    and produced_this_round == 0
                ):
                    # A standalone foundation chain ("Foundation: ch 36")
                    # works no stitches into the round; it seeds the count
                    # the next round works into. Chain operations produce
                    # 0 in the per-instruction accounting, so without this
                    # the following round is judged against 0 stitches.
                    # Mirrors the execution trace's bare-chain convention.
                    _item_ops = [
                        op
                        for instruction in item.instructions
                        for op in (instruction.operations or [])
                    ]
                    if _item_ops and all(
                        getattr(getattr(op, "stitch_type", None), "value", "")
                        == "chain"
                        for op in _item_ops
                    ):
                        produced_this_round = sum(
                            int(getattr(op, "count", 0) or 0) for op in _item_ops
                        )
                previous = None if round_unverified else produced_this_round
                previous_number = number
                previous_kind = item_kind
    except Exception:
        # The compiler result remains authoritative if legacy parsing is
        # unavailable for an unusual input.
        pass

    try:
        from .joins import join_interface_errors

        for message in join_interface_errors(pattern_text):
            if message not in errors:
                errors.append(message)
    except Exception:
        pass

    try:
        from .audit_rules import audit_findings

        audit_errors, audit_warnings = audit_findings(pattern_text)
        for message in audit_errors:
            if message not in errors:
                errors.append(message)
        for message in audit_warnings:
            if message not in warnings:
                warnings.append(message)
    except Exception:
        pass

    # A repeated explicit round/row header within one run (no heading or
    # numbering restart between) makes the written sequence unfollowable.
    try:
        from ..parser.sequence_scan import find_repeated_numbered_headers

        _repeats, _headers = find_repeated_numbered_headers(pattern_text)
        for _kind, _number in _repeats:
            message = (
                f"{_kind} {_number} is repeated within the same piece; "
                "round/row numbers must not repeat."
            )
            if message not in errors:
                errors.append(message)
                error_locations[message] = f"{_kind} {_number}"
    except Exception:
        pass

    # The detailed stitch-count execution engine already decides, with full
    # partial-row / held-site / foundation awareness, whether a round leaves
    # input stitches unworked or consumes more than the previous round
    # produced. Those are objective count errors, so its primary ERROR
    # findings participate in the verdict; this keeps the web, CLI and
    # canonical engines in agreement instead of letting the compatibility
    # loop overrule them.
    try:
        _report_findings = (result.stitch_count_report or {}).get("findings", [])
    except Exception:
        _report_findings = []
    for _finding in _report_findings:
        if not isinstance(_finding, dict):
            continue
        if _finding.get("rule_id") != "CPC.STITCH.UNWORKED_INPUT":
            continue
        if _finding.get("severity") != "ERROR" or not _finding.get("is_primary"):
            continue
        _message = str(_finding.get("message") or "")
        _location = str(_finding.get("location") or "")
        _full = (
            f"{_location}: {_message}"
            if _location and not _message.startswith(_location)
            else _message
        )
        if _full and _full not in errors:
            errors.append(_full)
            error_locations[_full] = _location

    # Keep the score useful for legacy callers. An empty parse is not a pass;
    # there is no stitch data on which to base a validation result.
    explicitly_empty = not pattern_text.strip() or bool(
        re.search(r"\bno\s+(?:stitch\s+)?(?:lines|instructions)\b", pattern_text, re.IGNORECASE)
    )
    needs_review = (
        not result.stitch_counts
        and result.total_stitches == 0
        and explicitly_empty
    )
    if errors:
        score = max(0, 100 - min(100, len(errors) * 25))
        status = "ERROR"
    elif warnings:
        score = 90
        status = "PASS_WITH_WARNINGS"
    elif needs_review:
        score = 0
        status = "NEEDS_REVIEW"
    else:
        score = 100
        status = "PASS"

    # AI and suggestion consumers expect finding objects with useful locations.
    error_objects = [
        item
        if hasattr(item, "message")
        else _CompatFinding(
            str(item), location=error_locations.get(str(item), "")
        )
        for item in errors
    ]
    warning_objects = [
        item
        if hasattr(item, "message")
        else _CompatFinding(
            str(item), "warning", warning_locations.get(str(item), "")
        )
        for item in warnings
    ]

    report = ValidationReport(
        valid=bool(result.is_valid) and not errors and not needs_review,
        errors=error_objects,
        warnings=warning_objects,
        stitch_count=result.total_stitches,
        score=score,
        overall_status=status,
        stitch_counts=dict(result.stitch_counts),
        consistency=not bool(errors),
        stitch_count_report=result.stitch_count_report,
    )

    review_required = needs_review

    def _surface_resource_limit(exc: Exception) -> bool:
        # A resource-limit parse error (repeat/range caps) is a short,
        # user-facing error, not a generic coverage gap: surface its
        # message as an error finding instead of the review note below.
        if not getattr(exc, "is_resource_limit", False):
            return False
        message = str(exc)
        if not any(getattr(e, "message", "") == message for e in report.errors):
            report.errors.append(_CompatFinding(message, "error", ""))
        report.overall_status = "ERROR"
        report.valid = False
        return True

    try:
        from ..verification.limits import parser_coverage_notes, unread_notes

        coverage_notes = parser_coverage_notes(pattern_text)
        report.not_checked = unread_notes(pattern_text)
        review_required = review_required or bool(coverage_notes)
    except Exception as exc:
        if not _surface_resource_limit(exc):
            # A coverage-audit failure must not be converted into a clean pass.
            coverage_notes = [
                "Row/round parser coverage could not complete; manual review is required."
            ]
            report.not_checked = list(coverage_notes)
        review_required = True

    try:
        from .count_assessment import assess_pattern_counts

        report.count_assessments = assess_pattern_counts(pattern_text)
    except Exception as exc:
        if not _surface_resource_limit(exc):
            # Failure to build the count trace is itself an unassessed condition.
            report.not_checked.append(
                "Per-row/round count assessment could not complete; manual review is required."
            )
        review_required = True

    for assessment in report.count_assessments:
        line_number = assessment.get("source_line_number")
        location = (
            f"Line {line_number}"
            if line_number is not None
            else f"{assessment['item_kind']} {assessment['number']}"
        )
        if any(note.startswith("Numbering skips") for note in assessment["notes"]):
            gap_note = (
                f"{location}: numbering skips; intervening row/round operations "
                "were not assessed."
            )
            if gap_note not in report.not_checked:
                report.not_checked.append(gap_note)
            review_required = True

        state = assessment["calculation_state"]
        if state not in {"assumed_from_declaration", "context_unavailable", "unparsed"}:
            continue
        if report.errors and state in {"assumed_from_declaration", "context_unavailable"}:
            # An ERROR verdict and the per-row trace already expose this
            # propagation gap; keep the parser-specific not_checked list exact.
            continue
        line_number = assessment.get("source_line_number")
        if line_number is not None and any(
            note.startswith(f"Line {line_number}:") for note in report.not_checked
        ):
            continue
        location = (
            f"Line {line_number}"
            if line_number is not None
            else f"{assessment['item_kind']} {assessment['number']}"
        )
        report.not_checked.append(
            f"{location}: count calculation is not fully verified "
            f"(state: {state}); review the count trace."
        )
        review_required = True

    if report.not_checked:
        report.not_checked = list(dict.fromkeys(report.not_checked))
        report.not_checked = _group_consecutive_notes(report.not_checked)
    if review_required:
        report.valid = False
        if not report.errors:
            report.overall_status = "NEEDS_REVIEW"
            # Counts were assumed from the writer's stated totals rather
            # than calculated, so no verified score exists to report.
            # Withholding it avoids a misleading perfect score beside a
            # needs-review status.
            report.score = None

    report.findings = _build_finding_records(
        errors,
        warnings,
        report.not_checked,
        pattern_text,
    )
    return report
