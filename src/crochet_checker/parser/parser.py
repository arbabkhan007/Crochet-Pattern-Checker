"""
Parser for crochet pattern instructions.

Converts human-readable crochet pattern text into structured Pattern objects.
This is the most critical component - it must handle the wide variety of
ways crochet patterns are written while preserving the original text.
"""

from __future__ import annotations

import re
from functools import lru_cache

from ..model.instruction import Instruction, ParsedOperation
from ..model.pattern import ConstructionType, Pattern, PatternMetadata
from ..model.row import Round, Row
from ..model.stitch import ABBREVIATION_MAP, STITCH_PRODUCTION, StitchType
from ..model.yarn import Gauge, Hook, Yarn
from .normalizer import sanitize_pattern_text, split_inline_header_lines
from .grammar import (
    COUNT_TOKEN,
    EACH_AROUND,
    MAGIC_RING_START,
    NEXT_N,
    NUMBER_WORDS,
    REMAINING,
    REPEAT_BLOCK,
    STATED_COUNT,
    is_row_header,
)


class ParseError(Exception):
    """Error during pattern parsing."""

    def __init__(self, message: str, source_text: str = "", position: int = 0):
        self.source_text = source_text
        self.position = position
        super().__init__(message)


# Resource limits (audit C1): repeat blocks are expanded eagerly into
# instruction.operations, so counts are capped before any expansion happens.
# Legitimate patterns stay orders of magnitude below these bounds; exceeding
# them is a clear parse error, never an unbounded allocation.
MAX_REPEAT_COUNT = 10_000
MAX_EXPANDED_OPERATIONS = 100_000
MAX_RANGE_ROUNDS = 10_000


def _repeat_limit_error(message: str, source_text: str = "") -> ParseError:
    err = ParseError(message, source_text=source_text)
    err.is_resource_limit = True
    return err


# Bounded process cache for _parse_instruction_text results, keyed by the
# stripped instruction text. Parse results depend only on that text
# (abbreviation tables are read-only after parser construction); the
# unknown-abbreviation warnings a parse emits are stored alongside and
# replayed onto each new parser instance, so pattern warning lists are
# unchanged. Callers receive shallow copies of the cached templates:
# instruction fields are replaced wholesale where needed, never edited
# in place, so sharing operation objects is safe.
_INSTRUCTION_TEXT_CACHE: dict[str, tuple[list[Instruction], tuple[str, ...]]] = {}



class CrochetParser:
    """
    Parses crochet pattern text into structured Pattern objects.

    The parser works in three stages:
    1. Split the pattern into lines and identify row/round headers
    2. Parse each instruction into structured operations
    3. Assemble the complete Pattern object
    """

    def __init__(self) -> None:
        self.abbreviations: dict[str, StitchType] = dict(
            ABBREVIATION_MAP.get_all_abbreviations()
        )
        self.warnings: list[str] = []

    def parse(self, text: str) -> Pattern:
        """
        Parse a complete crochet pattern from text.

        Args:
            text: The full pattern text

        Returns:
            A structured Pattern object
        """
        self.warnings = []
        cleaned = sanitize_pattern_text(text)
        lines = self._split_into_lines(cleaned)
        metadata, yarn, hook, gauge, lines = self._extract_metadata(lines)

        # Determine if pattern uses rows or rounds
        construction = self._detect_construction(lines)

        # Parse each row/round
        pattern = Pattern(
            metadata=metadata,
            source_text=text,
            construction=construction,
            yarn=yarn,
            hook=hook,
            gauge=gauge,
        )

        if (
            construction == ConstructionType.IN_THE_ROUND
            or construction == ConstructionType.JOINED_ROUNDS
        ):
            pattern.rounds = self._parse_rounds(lines)
        else:
            pattern.rows = self._parse_rows(lines)

        # Set notes and finishing from metadata extraction
        pattern.notes = getattr(self, "_parsed_notes", [])
        pattern.finishing = getattr(self, "_parsed_finishing", [])

        # Detect and populate pieces for multi-piece patterns
        from .parser import detect_pattern_pieces

        piece_boundaries = detect_pattern_pieces(cleaned)
        if piece_boundaries and len(piece_boundaries) > 1:
            # Multi-piece pattern detected
            from ..model.pattern import PatternPiece

            # Parse each piece separately
            text_lines = cleaned.split("\n")

            for piece_info in piece_boundaries:
                # Extract lines for this piece
                start_line = piece_info["start_line"]
                end_line = piece_info["end_line"]
                piece_lines = text_lines[start_line:end_line]

                # Filter to only content lines (rounds/rows)
                piece_content_lines = []
                for line in piece_lines:
                    is_header, _, _, _, _ = is_row_header(line)
                    if is_header or self._looks_like_instruction(line):
                        piece_content_lines.append(line)

                # Each piece chooses rows or rounds from its own headers.
                row_headers = 0
                round_headers = 0
                for line in piece_content_lines:
                    header, header_type, _, _, _ = is_row_header(line)
                    if not header:
                        continue
                    if header_type.lower() == "row":
                        row_headers += 1
                    elif header_type.lower() in ("round", "rnd", "r"):
                        round_headers += 1
                if row_headers > round_headers:
                    piece = PatternPiece(
                        name=piece_info["name"],
                        make_count=piece_info["make_count"],
                        rows=self._parse_rows(piece_content_lines),
                    )
                else:
                    piece = PatternPiece(
                        name=piece_info["name"],
                        make_count=piece_info["make_count"],
                        rounds=self._parse_rounds(piece_content_lines),
                    )
                pattern.pieces.append(piece)

        return pattern

    def _split_into_lines(self, text: str) -> list[str]:
        """Split pattern text into non-empty lines."""
        lines = []
        for line in text.split("\n"):
            stripped = line.strip()
            if stripped:
                lines.append(stripped)
        return lines

    def _extract_metadata(
        self, lines: list[str]
    ) -> tuple[PatternMetadata, Yarn | None, Hook | None, Gauge | None, list[str]]:
        """Extract and remove metadata lines (title, materials, etc.)."""

        metadata = PatternMetadata()
        yarn: Yarn | None = None
        hook: Hook | None = None
        gauge: Gauge | None = None
        content_lines: list[str] = []
        notes: list[str] = []
        finishing: list[str] = []

        # Track if we've seen any round/row instructions yet
        seen_instruction = False
        in_notes = False
        in_finishing = False

        for i, line in enumerate(lines):
            lower = line.lower().strip()

            # Check if this is a round/row header
            is_header, _, _, _, _ = is_row_header(line)

            if is_header:
                seen_instruction = True
                content_lines.append(line)
                continue

            # After instructions start, collect notes/finishing
            if seen_instruction:
                if lower.startswith(("finish", "assembly", "sew")):
                    in_finishing = True
                    in_notes = False
                if in_finishing:
                    finishing.append(line)
                elif lower.startswith("note"):
                    in_notes = True
                    in_finishing = False
                elif in_notes:
                    notes.append(line)
                else:
                    content_lines.append(line)
                continue

            # Before instructions - parse metadata
            # Title - first non-metadata line
            if (
                i == 0
                and not self._is_metadata_line(line)
                and not lower.startswith("foundation")
            ):
                metadata.title = line.strip()
                continue

            # Difficulty
            if lower.startswith("difficulty:"):
                metadata.difficulty = line.split(":", 1)[1].strip()
                continue

            # Category
            if lower.startswith("category:"):
                metadata.category = line.split(":", 1)[1].strip()
                continue

            # Yarn
            if lower.startswith("yarn:"):
                yarn_text = line.split(":", 1)[1].strip()
                yarn = self._parse_yarn(yarn_text)
                continue

            # Hook
            if lower.startswith("hook:"):
                hook_text = line.split(":", 1)[1].strip()
                hook = self._parse_hook(hook_text)
                continue

            # Gauge
            if lower.startswith("gauge:"):
                gauge_text = line.split(":", 1)[1].strip()
                gauge = self._parse_gauge(gauge_text)
                continue

            # Designer
            if lower.startswith(("designer:", "design:")):
                metadata.designer = line.split(":", 1)[1].strip()
                continue

            # Description - line after title that isn't metadata
            if (
                metadata.title
                and not metadata.description
                and not self._is_metadata_line(line)
            ):
                if not is_header and not self._looks_like_instruction(line):
                    metadata.description = line.strip()
                    continue

            # If nothing matched, add as content
            if self._looks_like_instruction(line) or is_header:
                content_lines.append(line)

        # (Notes reach the Pattern via self._parsed_notes, set below;
        # a filtered PatternMetadata copy was built here and discarded —
        # removed in the Round-17 audit cleanup.)

        # Detect section headers (HEAD, BODY, EARS, etc.)
        section_headers = []
        for i, line in enumerate(content_lines):
            # Match patterns like "HEAD (make 1)", "BODY:", "EARS (make 2)"
            if re.match(r"^[A-Z][A-Z\s]+\s*(\(make\s+\d+\))?\s*:?$", line.strip()):
                section_headers.append((i, line.strip()))

        # Store for validator use
        self._section_headers = section_headers

        # Store notes/finishing for later
        self._parsed_notes = notes
        self._parsed_finishing = finishing

        return metadata, yarn, hook, gauge, content_lines

    def _is_metadata_line(self, line: str) -> bool:
        """Check if a line is a metadata line (not a pattern instruction)."""
        lower = line.lower().strip()
        metadata_prefixes = [
            "difficulty:",
            "category:",
            "yarn:",
            "hook:",
            "gauge:",
            "designer:",
            "design:",
            "size:",
            "finished size:",
            "materials:",
            "notes:",
            "abbreviation",
        ]
        return any(lower.startswith(p) for p in metadata_prefixes)

    def _parse_yarn(self, text: str) -> Yarn:
        """Parse yarn information from text."""
        from ..model.yarn import Yarn

        yarn = Yarn()
        text_lower = text.lower()

        # Try to extract weight
        weight_patterns = {
            "lace": "lace",
            "fingering": "fingering",
            "sock": "fingering",
            "sport": "sport",
            "dk": "dk",
            "double knit": "dk",
            "worsted": "worsted",
            "aran": "worsted",
            "afghan": "aran",
            "bulky": "bulky",
            "chunky": "bulky",
            "super bulky": "super_bulky",
            "jumbo": "jumbo",
            "#0": "lace",
            "#1": "fingering",
            "#2": "sport",
            "#3": "dk",
            "#4": "worsted",
            "#5": "bulky",
            "#6": "super_bulky",
            "#7": "jumbo",
        }
        for pattern, weight in weight_patterns.items():
            if pattern in text_lower:
                yarn.weight = weight
                break

        # Extract hook size if mentioned in yarn line
        hook_match = re.search(r"(\d+\.?\d*)\s*mm", text)
        if hook_match:
            yarn.hook_size_mm = float(hook_match.group(1))

        # Use full text as name if no weight found
        if not yarn.weight:
            yarn.name = text.strip()
        else:
            yarn.name = text.strip()

        return yarn

    def _parse_hook(self, text: str) -> Hook:
        """Parse hook information from text."""
        from ..model.yarn import Hook

        hook = Hook()

        # Extract mm size
        mm_match = re.search(r"(\d+\.?\d*)\s*mm", text)
        if mm_match:
            hook.size_mm = float(mm_match.group(1))

        # Extract US size
        us_match = re.search(r"US\s+([A-G]-?\d+|\d+)", text, re.IGNORECASE)
        if us_match:
            hook.us_size = us_match.group(1)

        return hook

    def _parse_gauge(self, text: str) -> Gauge | None:
        """Parse supported stitch/row gauges; leave unsupported text unparsed."""
        unit_pattern = r"(inches|inch|in|cm|mm)"
        match = re.search(
            rf"(\d+)\s*(?:stitches?|sts?|sc|hdc|dc|tr)\s*(?:[x×]|and)\s*"
            rf"(\d+)\s*(?:rows?|rnds?|rounds?)\s*=\s*"
            rf"(\d+(?:\.\d+)?)\s*{unit_pattern}\b",
            text,
            re.IGNORECASE,
        )
        if match:
            raw_unit = match.group(4).lower()
            unit = "in" if raw_unit.startswith("in") else raw_unit
            return Gauge(
                stitches_per_unit=int(match.group(1)),
                rows_per_unit=int(match.group(2)),
                unit_size=float(match.group(3)),
                unit=unit,
            )

        # Single-axis gauge forms are retained for older patterns that state
        # stitches around a measured width but omit a row count.
        match = re.search(
            rf"(\d+)\s*(?:stitches?|sts?|sc|hdc|dc|tr)\s*"
            rf"(?:around\s*)?(?:measures?\s*)?(?:about\s*)?(?:=\s*)?"
            rf"(\d+(?:\.\d+)?)\s*{unit_pattern}\b",
            text,
            re.IGNORECASE,
        )
        if match:
            raw_unit = match.group(3).lower()
            unit = "in" if raw_unit.startswith("in") else raw_unit
            return Gauge(
                stitches_per_unit=int(match.group(1)),
                rows_per_unit=1,
                unit_size=float(match.group(2)),
                unit=unit,
            )
        return None

    def _detect_construction(self, lines: list[str]) -> ConstructionType:
        """Detect whether the pattern uses rows or rounds."""
        round_indicators = 0
        row_indicators = 0

        for line in lines:
            lower = line.lower()
            is_header, header_type, _, _, _ = is_row_header(line)
            if is_header:
                if header_type.lower() in ("round", "rnd"):
                    round_indicators += 1
                elif header_type.lower() == "row":
                    row_indicators += 1
            if "magic ring" in lower or "mr" in lower.lower().split():
                round_indicators += 2
            if "around" in lower:
                round_indicators += 1
            if "turn" in lower:
                row_indicators += 1

        if round_indicators > row_indicators:
            return ConstructionType.IN_THE_ROUND
        return ConstructionType.FLAT

    def _parse_rounds(self, lines: list[str]) -> list[Round]:
        """Parse pattern lines into Round objects."""
        lines = split_inline_header_lines(lines)
        rounds: list[Round] = []
        current_round: Round | None = None

        for line in lines:
            is_header, header_type, number, rest, end_number = is_row_header(line)

            if is_header and header_type.lower() in ("round", "rnd", "r"):
                if current_round is not None:
                    rounds.append(current_round)

                # Handle range notation (e.g., "Round 11-18: sc in each st around")
                if end_number > number:
                    if end_number - number + 1 > MAX_RANGE_ROUNDS:
                        raise _repeat_limit_error(
                            f"round range {number}-{end_number} exceeds maximum "
                            f"{MAX_RANGE_ROUNDS} rounds",
                            source_text=line,
                        )
                    # Create copies for each round in the range
                    for n in range(number, end_number + 1):
                        instructions = self._parse_instruction_text(rest, line)
                        rounds.append(
                            Round(
                                round_number=n,
                                instructions=instructions,
                                source_text=line,
                            )
                        )
                    current_round = None
                else:
                    instructions = self._parse_instruction_text(rest, line)
                    current_round = Round(
                        round_number=number,
                        instructions=instructions,
                        source_text=line,
                    )
            elif _line_starts_new_section(line) or (
                is_header and header_type.lower() == "row"
            ):
                # The next piece, or a row, is not part of this round.
                if current_round is not None:
                    rounds.append(current_round)
                    current_round = None
            elif current_round is not None:
                # Continuation of current round
                additional = self._parse_instruction_text(line, line)
                current_round.instructions.extend(additional)
            else:
                # Try to parse as instruction anyway (first round might not have header)
                if self._looks_like_instruction(line):
                    instructions = self._parse_instruction_text(line, line)
                    if instructions:
                        current_round = Round(
                            round_number=0
                            if line.strip().lower().startswith("foundation")
                            else 1,
                            instructions=instructions,
                            source_text=line,
                        )

        if current_round is not None:
            rounds.append(current_round)

        return rounds

    def _parse_rows(self, lines: list[str]) -> list[Row]:
        """Parse pattern lines into Row objects."""
        lines = split_inline_header_lines(lines)
        rows: list[Row] = []
        current_row: Row | None = None

        for line in lines:
            is_header, header_type, number, rest, end_number = is_row_header(line)

            if is_header and header_type.lower() == "row":
                if current_row is not None:
                    rows.append(current_row)

                # Handle range notation
                if end_number > number:
                    if end_number - number + 1 > MAX_RANGE_ROUNDS:
                        raise _repeat_limit_error(
                            f"row range {number}-{end_number} exceeds maximum "
                            f"{MAX_RANGE_ROUNDS} rounds",
                            source_text=line,
                        )
                    for n in range(number, end_number + 1):
                        instructions = self._parse_instruction_text(rest, line)
                        rows.append(
                            Row(
                                row_number=n,
                                instructions=instructions,
                                source_text=line,
                            )
                        )
                    current_row = None
                else:
                    instructions = self._parse_instruction_text(rest, line)
                    current_row = Row(
                        row_number=number,
                        instructions=instructions,
                        source_text=line,
                    )
            elif _line_starts_new_section(line) or (
                is_header and header_type.lower() in ("round", "rnd", "r")
            ):
                if current_row is not None:
                    rows.append(current_row)
                    current_row = None
            elif current_row is not None:
                additional = self._parse_instruction_text(line, line)
                current_row.instructions.extend(additional)
            else:
                if self._looks_like_instruction(line):
                    instructions = self._parse_instruction_text(line, line)
                    if instructions:
                        current_row = Row(
                            row_number=0
                            if line.strip().lower().startswith("foundation")
                            else 1,
                            instructions=instructions,
                            source_text=line,
                        )

        if current_row is not None:
            rows.append(current_row)

        return rows

    def _looks_like_instruction(self, line: str) -> bool:
        """Check if a line looks like a crochet instruction."""
        lower = line.lower()
        # Skip metadata-like lines
        if any(
            lower.startswith(x)
            for x in [
                "materials:",
                "yarn:",
                "hook:",
                "gauge:",
                "difficulty:",
                "size:",
                "notes:",
                "finished",
                "this pattern",
            ]
        ):
            return False
        # Skip lines that look like titles (no stitch abbreviations and no row/round prefix)
        if not re.match(r"^(row|round|rnd)\s+\d", lower):
            # If it doesn't start with a row/round header, check for stitch abbreviations
            # Use word boundaries to avoid matching "ch" in "crochet" etc.
            abbrev_patterns = [
                r"\bsc\b",
                r"\bdc\b",
                r"\bhdc\b",
                r"\btr\b",
                r"\bch\s+\d",
                r"\binc\b",
                r"\bdec\b",
                r"\bsl\s+st\b",
                r"\bmr\b",
                r"\bmagic\s+ring\b",
                r"\bmagic\s+circle\b",
            ]
            has_abbrev = any(re.search(p, lower) for p in abbrev_patterns)
            if not has_abbrev:
                return False
            return True
        return True

    def _parse_instruction_text(self, text: str, source_line: str) -> list[Instruction]:
        """Parse instruction text, reusing identical parses in this process."""
        key = text.strip()
        hit = _INSTRUCTION_TEXT_CACHE.get(key)
        if hit is not None:
            templates, warning_delta = hit
            if warning_delta:
                self.warnings.extend(warning_delta)
            return [template.model_copy() for template in templates]
        before = len(self.warnings)
        result = self._parse_instruction_text_uncached(text, source_line)
        if len(_INSTRUCTION_TEXT_CACHE) < 8192:
            _INSTRUCTION_TEXT_CACHE[key] = (result, tuple(self.warnings[before:]))
        return [template.model_copy() for template in result]

    def _parse_instruction_text_uncached(
        self, text: str, source_line: str
    ) -> list[Instruction]:
        """Parse a piece of instruction text into Instruction objects."""
        text = text.strip()
        if not text or self._is_glossary_definition(text):
            return []

        # Split on sentence boundaries (periods followed by space and new instruction)
        parts = self._split_instruction_parts(text)
        instructions: list[Instruction] = []

        for part in parts:
            part = part.strip()
            if not part:
                continue
            if re.match(r"join\b", part, flags=re.IGNORECASE):
                # A join sentence ("Join with sl st to first sc. (20)")
                # carries no countable operation, but its stated total
                # belongs to the instruction before it.
                _, join_count = self._extract_stated_count(part)
                if (join_count is not None and instructions
                        and instructions[-1].stated_stitch_count is None):
                    instructions[-1].stated_stitch_count = join_count
                if instructions:
                    # The join may be its own sentence after a foundation
                    # chain ("Ch 20 loosely. Join ... to form a ring."):
                    # judge the chain against both sentences together.
                    self._apply_foundation_count(
                        instructions[-1],
                        f"{instructions[-1].source_text} {part}",
                    )
                continue
            inst = self._parse_single_instruction(part)
            if (
                inst
                and not inst.operations
                and re.match(r"(?:do\s+not\s+turn|turn)\b", part, flags=re.IGNORECASE)
            ):
                # A turn-direction sentence ("DO NOT TURN. (3)") carries no
                # countable operation; its stated total belongs to the
                # instruction before it, as with a join sentence.
                if (
                    inst.stated_stitch_count is not None
                    and instructions
                    and instructions[-1].stated_stitch_count is None
                ):
                    instructions[-1].stated_stitch_count = inst.stated_stitch_count
                continue
            if inst:
                instructions.append(inst)

        return instructions

    def _split_instruction_parts(self, text: str) -> list[str]:
        """
        Split an instruction text into separate parts.

        Handles semicolons, periods between instructions, and "then" connections.
        """
        # Keep a terminal stitch total attached to its instruction when a
        # writer puts a period before the parenthesis: "sc around. (12 sts)".
        text = re.sub(
            r"\.\s+([\[(]\s*\d+\s*(?:sts?|stitches?)?\s*[\])])",
            r" \1",
            text,
            flags=re.IGNORECASE,
        )
        # Remove trailing period
        text = text.rstrip(".")

        # Split on period followed by space and what looks like a new instruction
        parts = re.split(
            r"\.\s+(?=\d|\(|sc|dc|hdc|tr|ch|inc|invdec|dec|sl|skip|join|fasten|do\s+not\s+turn\b|turn\b)",
            text,
            flags=re.IGNORECASE,
        )

        if len(parts) == 1:
            # Try splitting on semicolons
            parts = re.split(r"\s*;(?!\s*(?:repeat|rep)\s+from\s+\*\s+(?:around|" + COUNT_TOKEN + r"\s+times|[x×]\s*" + COUNT_TOKEN + r"))\s*", text, flags=re.IGNORECASE)

        return [p.strip() for p in parts if p.strip()]

    def _parse_single_instruction(self, text: str) -> Instruction | None:
        """Parse a single instruction string into an Instruction object."""
        text = text.strip()
        if not text:
            return None

        # Extract stated count if present
        clean_text, stated_count = self._extract_stated_count(text)
        clean_text = re.sub(r"^\s*foundation\s*:\s*", "", clean_text,
                            flags=re.IGNORECASE)

        instruction = Instruction(
            source_text=text,
            normalized_text=clean_text,
            stated_stitch_count=stated_count,
        )

        # "*sc, inc* 6 times" is the same repeat as "(sc, inc) x 6".
        # Do this before the comma split, which would otherwise cut the group
        # into "sc" and "inc" and count it once.
        if self._try_parse_star_repeat(clean_text, instruction):
            return instruction

        # Foundation-row phrasing spans a comma ("ch 12, dc in 4th ch from
        # hook and in each ch across"), so claim it before the comma split.
        if self._try_parse_chain_from_hook_across(clean_text, instruction):
            return instruction

        # A comma outside parentheses starts another clause. Prefix parsers
        # such as "10 sc" and "ch 40" used to return before reading the rest.
        clauses = self._split_top_level_commas(clean_text)
        if len(clauses) > 1:
            operations = []
            unparsed_clauses = []
            for clause in clauses:
                clause_operations = self._parse_clause_operations(clause)
                operations.extend(clause_operations)
                if not clause_operations and self._looks_like_count_clause(clause):
                    unparsed_clauses.append(clause)
            if operations:
                instruction.operations = operations
                self._apply_foundation_count(instruction, clean_text)
                if unparsed_clauses:
                    instruction.is_ambiguous = True
                    instruction.parse_warnings.extend(
                        f"Could not fully parse clause: '{clause.strip()}'"
                        for clause in unparsed_clauses
                    )
                instruction.confidence = 0.85 if not unparsed_clauses else 0.55
                return instruction

        if self._try_parse_magic_ring(clean_text, instruction):
            return instruction
        if self._try_parse_chain_from_hook_across(clean_text, instruction):
            return instruction
        if self._try_parse_compact_around_repeat(clean_text, instruction):
            return instruction

        # Preserve repeat metadata (unit and multiplier), not just the
        # expanded operations returned by a clause helper.
        if self._try_parse_repeat_block(clean_text, instruction):
            return instruction

        clause_operations = self._parse_clause_operations(clean_text)
        if clause_operations:
            instruction.operations = clause_operations
            instruction.confidence = 0.9
            return instruction

        # Try different parsing strategies in order of specificity

        # Strategy 1: Magic ring start - "6 sc into magic ring"
        if self._try_parse_magic_ring(clean_text, instruction):
            return instruction

        # Strategy 2: Repeat block - "(sc, inc) x 6"
        if self._try_parse_repeat_block(clean_text, instruction):
            return instruction

        # Strategy 3: "sc in each st around"
        if self._try_parse_each_around(clean_text, instruction):
            return instruction

        # Strategy 4: "sc in next N sts"
        if self._try_parse_next_n(clean_text, instruction):
            return instruction

        # Strategy 5: Generic count + stitch - "3 dc", "2 sc"
        if self._try_parse_count_stitch(clean_text, instruction):
            return instruction

        # Strategy 6: Chain - "ch 5"
        if self._try_parse_chain(clean_text, instruction):
            return instruction

        # Strategy 7: Remaining stitches - "sc in each remaining st"
        if self._try_parse_remaining(clean_text, instruction):
            return instruction

        # Strategy 8: Stitch x count - "dec x 6", "inc x 3"
        if self._try_parse_stitch_times_count(clean_text, instruction):
            return instruction

        # "sc around" and "sc in each stitch" mean one stitch in every
        # previous stitch. The generic scan would count that as 1.
        if self._try_parse_shorthand_around(clean_text, instruction):
            return instruction

        # A glossary cluster is one stitch. Do this before the generic scan,
        # which would match "tr" inside "3-tr-cl" and "ch" inside "each".
        if self._try_parse_cluster_each(clean_text, instruction):
            return instruction

        # Strategy 9: Generic parsing - try to find any recognizable operations
        if self._try_parse_generic(clean_text, instruction):
            return instruction

        # If nothing worked, mark as ambiguous
        instruction.is_ambiguous = True
        instruction.parse_warnings.append(f"Could not parse: '{text}'")
        instruction.confidence = 0.0
        return instruction

    def _extract_stated_count(self, text: str) -> tuple[str, int | None]:
        """Extract stated stitch count from end of instruction."""
        match = STATED_COUNT.search(text.strip())
        if match:
            count_text = next(group for group in match.groups() if group is not None)
            count = int(count_text)
            clean = text[: match.start()].strip().rstrip(",")
            return clean, count
        return text, None


    def _split_top_level_commas(self, text: str) -> list[str]:
        """Split on commas that are not inside parentheses or brackets."""
        parts: list[str] = []
        buf: list[str] = []
        depth = 0
        in_star = False
        for ch in text:
            if ch == "*" and depth == 0:
                in_star = not in_star
                buf.append(ch)
            elif ch in "([{":
                depth += 1
                buf.append(ch)
            elif ch in ")]}":
                depth = max(0, depth - 1)
                buf.append(ch)
            elif ch == "," and depth == 0 and not in_star:
                part = "".join(buf).strip()
                if part:
                    parts.append(part)
                buf = []
            else:
                buf.append(ch)
        tail = "".join(buf).strip()
        if tail:
            parts.append(tail)
        return parts

    @staticmethod
    def _looks_like_count_clause(clause: str) -> bool:
        """Whether an unparsed comma clause looks like stitch-work syntax."""
        value = clause.strip()
        if not value or re.fullmatch(r"turn|join|to join", value, re.IGNORECASE):
            return False
        if re.search(r"\b(?:2nd|second)\s+(?:ch|chain)\s+from\s+hook\b", value, re.IGNORECASE):
            return False
        if re.match(r"^(?:with|switch|change|continue|attach|join|fasten)\b", value, re.IGNORECASE):
            return False
        return bool(
            re.search(
                r"\b(?:sc|hdc|dc|tr|sl\s*st|ch|inc|invdec|dec|sc2tog|dc2tog|skip|miss)\b",
                value,
                re.IGNORECASE,
            )
        )

    def _parse_clause_operations(self, clause: str) -> list[ParsedOperation]:
        """Parse one comma-separated clause into count-aware operations."""
        text = re.sub(r"^(?:then\s+)", "", clause.strip(), flags=re.IGNORECASE)
        text = re.sub(r"^(?:do\s+not\s+turn|turn)\b\s*", "", text, flags=re.IGNORECASE).strip(" ,.")
        # A trailing turn direction ("dec TURN", "dec. DO NOT TURN") is
        # shaping prose, not part of the stitch clause; without removing
        # it the anchored clause parsers drop the whole clause.
        text = re.sub(
            r"[\s.]+(?:do\s+not\s+turn|turn)(?:\s*\([^)]*\))?\s*\.?\s*$",
            "",
            text,
            flags=re.IGNORECASE,
        ).strip(" ,.")
        if not text or re.fullmatch(r"turn|to join|join|do\s+not\s+turn", text, flags=re.IGNORECASE):
            return []
        text = re.sub(r"^(?:BLO|FLO)\s*:?\s*", "", text, flags=re.IGNORECASE)
        if re.match(r"join\b", text, flags=re.IGNORECASE):
            # "Join with sl st to first sc" closes the round; it neither
            # consumes nor produces a countable stitch here.
            return []

        temp = Instruction(source_text=text, normalized_text=text)
        if self._try_parse_chain_from_hook_across(text, temp):
            return temp.operations
        ordinal_from_hook = re.fullmatch(
            r"(sc|hdc|dc|tr|sl\s*st)\s+in\s+(?:the\s+)?"
            r"(?:\d+(?:st|nd|rd|th)|first|second|third|fourth|fifth|sixth|"
            r"seventh|eighth|ninth|tenth|eleventh|twelfth)"
            r"\s+(?:ch|chain)\s+from\s+hook",
            text.strip(),
            flags=re.IGNORECASE,
        )
        if ordinal_from_hook:
            return [
                ParsedOperation(
                    stitch_type=self._resolve_stitch(ordinal_from_hook.group(1)),
                    count=1,
                    into_stitch="each_chain",
                )
            ]
        if self._try_parse_compact_around_repeat(text, temp):
            return temp.operations
        if self._try_parse_magic_ring(text, temp):
            return temp.operations

        if re.search(r"\beach\s+row[- ]end\b", text, re.IGNORECASE):
            unit_match = re.search(r"\*\s*(.+?)\s*\*\s*(?:into|in)\s+each\s+row[- ]end", text, re.IGNORECASE)
            if unit_match:
                unit_text = unit_match.group(1).strip().strip("[]() ")
                unit_operations = self._parse_operation_sequence(unit_text)
                per_edge = sum(
                    operation.count * STITCH_PRODUCTION.get(operation.stitch_type, 1)
                    for operation in unit_operations
                )
                if unit_operations:
                    return [
                        ParsedOperation(
                            stitch_type=StitchType.SLIP_STITCH,
                            count=per_edge,
                            into_stitch="each_row_end",
                        )
                    ]
            return [
                ParsedOperation(
                    stitch_type=StitchType.SLIP_STITCH,
                    count=1,
                    into_stitch="each_row_end",
                )
            ]

        exact_next = NEXT_N.match(text)
        if exact_next:
            return [
                ParsedOperation(
                    stitch_type=self._resolve_stitch(exact_next.group(1)),
                    count=int(exact_next.group(2)),
                    into_stitch="next",
                )
            ]

        group_ops = self._group_in_next_ops(text)
        if group_ops:
            return group_ops

        if re.match(
            r"sl\s*st\s+(?:to\s+join|in\s+(?:the\s+)?first|"
            r"(?:into|to)\s+(?:the\s+)?first(?:\s+(?:ch|chain))?\s+to\s+join)",
            text,
            re.IGNORECASE,
        ):
            return [
                ParsedOperation(
                    stitch_type=StitchType.SLIP_STITCH,
                    count=1,
                    into_stitch="join",
                )
            ]

        # Explicitly skipped base stitches consume the old round but make no
        # new stitch. Kept as an operation so the interpreter can detect a
        # dropped/held input site instead of silently ignoring the clause.
        skipped = re.match(r"(?:skip|sk|miss)\s+(\d+)\b", text, re.IGNORECASE)
        if skipped:
            return [
                ParsedOperation(
                    stitch_type=StitchType.SKIP,
                    count=int(skipped.group(1)),
                )
            ]

        each = re.match(
            r"(sc|hdc|dc|tr|sl\s*st|inc)\s+in\s+"
            r"(?:(?:BLO|FLO|back\s+loops?\s+only|front\s+loops?\s+only)\s+of\s+)?"
            r"each\s+(st|sts|ch)(?:\s+(around|across))?",
            text,
            re.IGNORECASE,
        )
        if each:
            stitch = self._resolve_stitch(each.group(1))
            if each.group(2).lower() == "ch":
                into = "each_chain"
            elif (each.group(3) or "").lower() == "across":
                into = "each_stitch_across"
            else:
                into = "each_stitch_around"
            return [
                ParsedOperation(stitch_type=stitch, count=1, into_stitch=into)
            ]

        if re.search(r"2nd\s+ch\s+from\s+hook", text, re.IGNORECASE):
            return []

        times = re.match(
            r"((?:hdc|dc|tr|sc)\s+dec|ch|sl\s*st|sc|hdc|dc|tr|bobble|bo|popcorn|cluster|inc|invdec|dec|sc2tog|dc2tog|hdc2tog)\s*[x×]\s*(" + COUNT_TOKEN + r")",
            text,
            re.IGNORECASE,
        )
        if times:
            return [
                ParsedOperation(
                    stitch_type=self._resolve_stitch(times.group(1)),
                    count=self._count_value(times.group(2)),
                )
            ]

        times_phrase = re.fullmatch(
            r"(ch|sl\s*st|sc|hdc|dc|tr|bobble|bo|popcorn|cluster|inc|invdec|dec|sc2tog|dc2tog)\s+(" + COUNT_TOKEN + r")\s+times",
            text,
            re.IGNORECASE,
        )
        if times_phrase:
            return [
                ParsedOperation(
                    stitch_type=self._resolve_stitch(times_phrase.group(1)),
                    count=self._count_value(times_phrase.group(2)),
                )
            ]

        # Both "4 sc across Body" and "sc 4 across Body" occur in written
        # patterns. Preserve the explicit count and classify only sites which
        # are demonstrably external to the current round.
        counted_before = re.match(
            r"(\d+)\s+(ch|sl\s*st|sc|hdc|dc|tr|bobble|bo|popcorn|cluster|inc|invdec|dec|sc2tog|dc2tog)\b",
            text,
            re.IGNORECASE,
        )
        if counted_before and not re.search(r"\bin\s+each\b", text, re.IGNORECASE):
            return [
                ParsedOperation(
                    stitch_type=self._resolve_stitch(counted_before.group(2)),
                    count=int(counted_before.group(1)),
                    into_stitch=self._site_target(text),
                )
            ]

        counted_after = re.match(
            r"(ch|sl\s*st|sc|hdc|dc|tr|bobble|bo|popcorn|cluster|inc|invdec|dec|sc2tog|dc2tog)\s+(\d+)\b",
            text,
            re.IGNORECASE,
        )
        if counted_after:
            return [
                ParsedOperation(
                    stitch_type=self._resolve_stitch(counted_after.group(1)),
                    count=int(counted_after.group(2)),
                    into_stitch=self._site_target(text),
                )
            ]

        counted_in = re.match(
            r"(ch|sl\s*st|sc|hdc|dc|tr|bobble|bo|popcorn|cluster|inc|invdec|dec|sc2tog|dc2tog)\s+in\s+"
            r"(?:(?:all|each)(?:\s+of)?\s+)?(?:the\s+)?(\d+)\s+"
            r"(?:(?:skipped|held|unworked)\s+)?(?:st|sts|stitch|stitches|base\s+sts?)\b",
            text,
            re.IGNORECASE,
        )
        if counted_in:
            return [
                ParsedOperation(
                    stitch_type=self._resolve_stitch(counted_in.group(1)),
                    count=int(counted_in.group(2)),
                    into_stitch=self._site_target(text),
                )
            ]

        chain = re.match(r"ch\s+(\d+)", text, re.IGNORECASE)
        if chain:
            return [
                ParsedOperation(
                    stitch_type=StitchType.CHAIN,
                    count=int(chain.group(1)),
                )
            ]

        star = Instruction(source_text=text, normalized_text=text)
        if self._try_parse_star_repeat(text, star):
            return list(star.operations)

        temp = Instruction(source_text=text, normalized_text=text)
        if self._try_parse_repeat_block(text, temp):
            return list(temp.operations)

        bare = re.fullmatch(
            r"(ch|sl\s*st|sc|hdc|dc|tr|inc|invdec|dec|sc2tog|dc2tog)",
            text,
            re.IGNORECASE,
        )
        if bare:
            return [
                ParsedOperation(
                    stitch_type=self._resolve_stitch(bare.group(1)),
                    count=1,
                    into_stitch=self._site_target(text),
                )
            ]
        return []

    def _site_target(self, text: str) -> str | None:
        """Classify explicitly named non-current-row stitch sites."""
        lower = text.casefold()
        if re.search(r"\braw\s+row[- ]end(?:s)?\b|\brow[- ]end\s+edge\b", lower):
            return "row_end"
        if re.search(r"\b(?:outer|inner)\s+edge\b", lower):
            return "attachment_edge"
        if re.search(
            r"\b(?:held|skipped|unworked)\b|\b(?:underside|top)\s+of\s+(?:the\s+)?ch(?:ain)?[- ]?\d*\s+bridge\b",
            lower,
        ):
            return "held_edge"
        return None

    def _apply_foundation_count(self, instruction: Instruction, text: str) -> None:
        """A starting chain is the stitch count only when nothing is worked into it.

        'ch 40, sl st to join (40)' counts as 40. 'ch 20, sc in 2nd ch from
        hook, sc in each ch across (19)' counts as 19. A turning chain beside
        'sc in each st across' stays at 0 and does not consume the row.
        """
        chains = [
            op for op in instruction.operations if op.stitch_type == StitchType.CHAIN
        ]
        if not chains:
            return
        chain_n = chains[0].count
        if re.search(r"\b(?:\d+(?:st|nd|rd|th)|first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth|eleventh|twelfth)\s+(?:ch|chain)\s+from\s+hook\b", text, re.IGNORECASE):
            each_chain = next(
                (op for op in instruction.operations if op.into_stitch == "each_chain"),
                None,
            )
            if each_chain is not None:
                instruction.operations = [
                    op.model_copy(update={"into_stitch": "foundation_chain"})
                    if op is chains[0]
                    else op
                    for op in instruction.operations
                ]
                return
            # Legacy wording may leave the across-clause implicit. Keep the
            # first chain as foundation and explicitly account for the rest.
            stitch = StitchType.SINGLE_CROCHET
            found = re.search(r"\b(sc|hdc|dc|tr)\b", text, re.IGNORECASE)
            if found:
                stitch = self._resolve_stitch(found.group(1))
            instruction.operations = [
                ParsedOperation(stitch_type=StitchType.CHAIN, count=chain_n, into_stitch="foundation_chain"),
                ParsedOperation(stitch_type=stitch, count=max(chain_n - 1, 0)),
            ]
            return
        if any(op.into_stitch == "each_chain" for op in instruction.operations):
            # "ch 36, sc in each ch across": the chain is the foundation the
            # following stitches work into, exactly as in the ordinal form
            # above. Without the marker every consumer counts the chain as
            # producing 0 and the each-chain stitches as one.
            instruction.operations = [
                op.model_copy(update={"into_stitch": "foundation_chain"})
                if op is chains[0]
                else op
                for op in instruction.operations
            ]
            return
        joined = any(
            op.into_stitch == "join" for op in instruction.operations
        ) or bool(re.search(r"\bjoin\b[^.;]*\bring\b", text, re.IGNORECASE))
        has_body = any(
            op.into_stitch not in ("join", "foundation", "foundation_chain")
            and op.stitch_type not in (StitchType.CHAIN, StitchType.SLIP_STITCH)
            for op in instruction.operations
        )
        if joined and not has_body:
            instruction.operations = [
                ParsedOperation(
                    stitch_type=StitchType.CHAIN,
                    count=chain_n,
                    into_stitch="foundation",
                ),
                ParsedOperation(
                    stitch_type=StitchType.SLIP_STITCH,
                    count=1,
                    into_stitch="join",
                ),
            ]

    def _try_parse_magic_ring(self, text: str, instruction: Instruction) -> bool:
        """Try to parse 'N sc into magic ring' style instructions."""
        match = MAGIC_RING_START.match(text)
        if not match:
            # Also try just "N sc in MR" and the common "magic ring 6 sc" order.
            match = re.match(
                r"(\d+)\s+(sc|hdc|dc|tr)\s+(?:in|into)\s+MR",
                text,
                re.IGNORECASE,
            )
        if not match:
            match = re.search(
                r"(?:magic\s+ring|magic\s+circle|MR)\s*[,;:]?\s*"
                r"(\d+)\s+(sc|hdc|dc|tr)\b",
                text,
                re.IGNORECASE,
            )
        if not match:
            return False

        count = int(match.group(1))
        stitch = self._resolve_stitch(match.group(2))

        instruction.operations = [
            ParsedOperation(stitch_type=StitchType.MAGIC_RING, count=1),
            ParsedOperation(stitch_type=stitch, count=count),
        ]
        instruction.confidence = 0.95
        return True

    def _try_parse_repeat_block(self, text: str, instruction: Instruction) -> bool:
        """Parse repeated units and the compact "stitch N times" form."""
        single_times = re.fullmatch(
            r"(ch|sl\s*st|sc|hdc|dc|tr|bobble|bo|popcorn|cluster|inc|invdec|dec|sc2tog|dc2tog)\s+(" + COUNT_TOKEN + r")\s+times",
            text.strip().rstrip("."),
            re.IGNORECASE,
        )
        if single_times:
            instruction.operations = [
                ParsedOperation(
                    stitch_type=self._resolve_stitch(single_times.group(1)),
                    count=self._count_value(single_times.group(2)),
                )
            ]
            instruction.confidence = 0.9
            return True

        wrapped = self._wrapping_repeat(text) or self._prefix_repeat(text)
        if wrapped:
            repeat_text, repeat_count = wrapped
            unit_ops = self._operations_for_repeat_unit(repeat_text)
        else:
            # Match the complete clause. A search could accept the repeated
            # prefix of ``[2 sc, inc] x 4, 2 sc`` and silently discard the tail.
            candidate = text.strip().rstrip(".").strip()
            match = REPEAT_BLOCK.fullmatch(candidate)
            if not match:
                return False
            repeat_text = match.group(1)
            repeat_count = self._count_value(match.group(2) or match.group(3) or match.group(4))
            unit_ops = self._parse_operation_sequence(repeat_text)
        if not unit_ops:
            return False

        instruction.is_repeat_block = True
        instruction.repeat_unit = unit_ops
        instruction.repeat_count = repeat_count

        if (
            repeat_count > MAX_REPEAT_COUNT
            or len(unit_ops) * repeat_count > MAX_EXPANDED_OPERATIONS
        ):
            raise _repeat_limit_error(
                f"repeat count {repeat_count} exceeds maximum {MAX_REPEAT_COUNT} "
                f"or expands to more than {MAX_EXPANDED_OPERATIONS} operations",
                source_text=text,
            )

        # Also store expanded operations
        instruction.operations = []
        for _ in range(repeat_count):
            for op in unit_ops:
                instruction.operations.append(
                    op.model_copy(
                        update={"is_part_of_repeat": True, "repeat_count": repeat_count}
                    )
                )

        instruction.confidence = 0.9
        return True

    def _try_parse_star_repeat(self, text: str, instruction: Instruction) -> bool:
        """Parse '*sc, inc* 6 times' as one repeat, same as '(sc, inc) x 6'.

        The stated count is checked later. '*sc, inc* 6 times (12)' produces
        18, so that line stays an error. 'repeat around' is not a fixed count
        and is left alone.
        """
        stripped = text.strip().rstrip(".").strip()
        around = re.fullmatch(
            r"\*(.+?);\s*(?:repeat|rep)\s+from\s+\*\s+around",
            stripped,
            flags=re.IGNORECASE,
        )
        if around:
            unit = around.group(1).strip()
            if not unit or "*" in unit:
                return False
            unit_ops = self._parse_operation_sequence(unit)
            if not unit_ops:
                return False
            self._set_around_repeat(instruction, unit_ops)
            return True
        match = re.fullmatch(
            r"\*(.+?)\*\s*(?:rep(?:eat)?\s+)?(?:(" + COUNT_TOKEN + r")\s+times|[x×]\s*(" + COUNT_TOKEN + r"))",
            stripped,
            flags=re.IGNORECASE,
        )
        if not match:
            # "*sc, inc; repeat from * 6 times" is the same fixed repeat.
            match = re.fullmatch(
                r"\*(.+?);\s*(?:repeat|rep)\s+from\s+\*\s+(?:(" + COUNT_TOKEN + r")\s+times|[x×]\s*(" + COUNT_TOKEN + r"))",
                stripped,
                flags=re.IGNORECASE,
            )
        if not match:
            return False
        unit = match.group(1).strip()
        if not unit or "*" in unit:
            return False
        count = self._count_value(match.group(2) or match.group(3))
        if count < 1:
            return False
        unit_ops = self._parse_operation_sequence(unit)
        if not unit_ops:
            return False

        instruction.is_repeat_block = True
        instruction.repeat_unit = unit_ops
        instruction.repeat_count = count
        if (
            count > MAX_REPEAT_COUNT
            or len(unit_ops) * count > MAX_EXPANDED_OPERATIONS
        ):
            raise _repeat_limit_error(
                f"repeat count {count} exceeds maximum {MAX_REPEAT_COUNT} "
                f"or expands to more than {MAX_EXPANDED_OPERATIONS} operations",
                source_text=text,
            )
        instruction.operations = []
        for _ in range(count):
            for op in unit_ops:
                instruction.operations.append(
                    op.model_copy(
                        update={"is_part_of_repeat": True, "repeat_count": count}
                    )
                )
        instruction.confidence = 0.9
        return True

    def _wrapping_repeat(self, text: str) -> tuple[str, int] | None:
        """Return the inside and count when the whole clause is one bracket repeat."""
        stripped = text.strip().rstrip(".").strip()
        if len(stripped) < 5 or stripped[0] not in "([{" :
            return None
        depth = 0
        end = None
        for index, char in enumerate(stripped):
            if char in "([{":
                depth += 1
            elif char in ")]}":
                depth -= 1
                if depth == 0:
                    end = index
                    break
        if end is None:
            return None
        tail = stripped[end + 1 :].strip()
        count_match = re.fullmatch(
            r"(?:[x×]\s*(" + COUNT_TOKEN + r")|(" + COUNT_TOKEN + r")\s*[x×]|(" + COUNT_TOKEN + r")\s+times)",
            tail,
            flags=re.IGNORECASE,
        )
        if not count_match:
            return None
        return stripped[1:end], self._count_value(count_match.group(1) or count_match.group(2) or count_match.group(3))

    def _prefix_repeat(self, text: str) -> tuple[str, int] | None:
        """Return the inside and count for a leading-count repeat ("6 x (sc, inc)")."""
        stripped = text.strip().rstrip(".").strip()
        prefix = re.match(r"(" + COUNT_TOKEN + r")\s*[x×]\s*", stripped, flags=re.IGNORECASE)
        if not prefix:
            return None
        rest = stripped[prefix.end():]
        if not rest or rest[0] not in "([{":
            return None
        depth = 0
        end = None
        for index, char in enumerate(rest):
            if char in "([{":
                depth += 1
            elif char in ")]}":
                depth -= 1
                if depth == 0:
                    end = index
                    break
        if end is None or rest[end + 1 :].strip():
            return None
        return rest[1:end], self._count_value(prefix.group(1))

    def _operations_for_repeat_unit(self, text: str) -> list[ParsedOperation]:
        """Parse a repeat unit, including a repeat nested inside it."""
        if self._wrapping_repeat(text):
            temp = Instruction(source_text=text, normalized_text=text)
            if self._try_parse_repeat_block(text, temp):
                return list(temp.operations)
        return self._parse_operation_sequence(text)

    def _try_parse_chain_from_hook_across(self, text: str, instruction: Instruction) -> bool:
        """Parse first-chain-from-hook phrasing as a chain-context operation.

        Any ordinal is accepted (audit H2): "dc in 4th ch from hook and in
        each ch across" is the standard foundation-row phrasing for taller
        stitches, not just "sc in 2nd ch ...". The adapter consumes the
        skipped chains via the same ordinal found in the source text.
        """
        ordinal = (
            r"(?:\d+(?:st|nd|rd|th)|first|second|third|fourth|fifth|sixth|"
            r"seventh|eighth|ninth|tenth|eleventh|twelfth)"
        )
        match = re.search(
            r"\b(sc|hdc|dc|tr|sl\s*st)\s+in\s+(?:the\s+)?"
            + ordinal
            + r"\s+(?:ch|chain)\s+from\s+hook\s+and\s+"
            r"(?:in\s+)?(?:(?:each|every)\s+(?:ch|chain)\s+)?across\b",
            text.strip().rstrip("."),
            re.IGNORECASE,
        )
        if not match:
            # A frequently used shortened form omits "each chain" after "and".
            match = re.search(
                r"\b(sc|hdc|dc|tr|sl\s*st)\s+in\s+(?:the\s+)?"
                + ordinal
                + r"\s+(?:ch|chain)\s+from\s+hook\s+and\s+(?:in\s+)?across\b",
                text.strip().rstrip("."),
                re.IGNORECASE,
            )
        if not match:
            return False
        operations = []
        # The foundation chain may follow a setup clause ("With Color C,
        # ch 21, sc in 2nd ch from hook ..."), so search for it anywhere
        # before the ordinal stitch rather than anchoring at the start.
        chain_prefix = re.search(
            r"\bch\s+(\d+)\s*,", text[: match.start()], flags=re.IGNORECASE
        )
        if chain_prefix:
            # The leading "ch N," is the foundation the across-clause works
            # into; tagging it lets the validator apply the ordinal skip
            # (skipped chains produce no stitches).
            operations.append(
                ParsedOperation(
                    stitch_type=StitchType.CHAIN,
                    count=int(chain_prefix.group(1)),
                    into_stitch="foundation_chain",
                )
            )
        operations.append(
            ParsedOperation(
                stitch_type=self._resolve_stitch(match.group(1)),
                count=1,
                into_stitch="each_chain",
            )
        )
        instruction.operations = operations
        instruction.confidence = 0.95
        return True

    def _set_around_repeat(
        self, instruction: Instruction, unit_ops: list[ParsedOperation]
    ) -> None:
        """Represent '(unit) around' / '*unit; repeat from * around'.

        The unit repeats until the incoming stitches are used up; the
        multiplier is resolved against the previous round by the validator
        (repeat_count stays None). Single-stitch units of count 1 keep the
        legacy each_stitch_around marker form. Decrease units (consume 2)
        use the repeat-block form instead, so the multiplier resolves
        against the incoming count rather than one decrease per stitch.
        """
        instruction.confidence = 0.9
        if (
            len(unit_ops) == 1
            and unit_ops[0].count == 1
            and unit_ops[0].stitch_type != StitchType.DECREASE
        ):
            instruction.operations = [
                unit_ops[0].model_copy(
                    update={
                        "into_stitch": unit_ops[0].into_stitch
                        or "each_stitch_around"
                    }
                )
            ]
            return
        instruction.is_repeat_block = True
        instruction.repeat_unit = unit_ops
        instruction.repeat_count = None
        instruction.operations = [
            op.model_copy(update={"into_stitch": "each_stitch_around"})
            if op.into_stitch is None
            else op
            for op in unit_ops
        ]

    def _try_parse_compact_around_repeat(self, text: str, instruction: Instruction) -> bool:
        """Parse compact forms such as '[inc] around' using actual row context."""
        match = re.fullmatch(r"\s*[\[(]\s*([^\])]+?)\s*[\])]\s+around(?:\s*[\(\[]\s*\d+(?:\s*(?:sts?|stitches?))?\s*[\)\]])?\s*", text.strip().rstrip("."), re.IGNORECASE)
        if not match:
            return False
        unit = self._parse_operation_sequence(match.group(1))
        if not unit:
            return False
        self._set_around_repeat(instruction, unit)
        return True

    def _try_parse_each_around(self, text: str, instruction: Instruction) -> bool:
        """Try to parse 'sc in each st around' style instructions."""
        normalized = re.sub(r"^(?:BLO|FLO)\s+", "", text.strip(), flags=re.IGNORECASE)
        match = EACH_AROUND.match(normalized)
        if not match:
            return False

        count = int(match.group(1)) if match.group(1) else 1
        stitch = self._resolve_stitch(match.group(2))
        where = (match.group(4) or "around").lower()
        into = "each_stitch_around" if where == "around" else "each_stitch_across"

        # "each st around/across" means we don't know the exact count from the text
        # The count depends on the previous round's stitch count. A leading
        # count ("2 sc in each st around", audit H1a) is preserved so context
        # expansion multiplies by it.
        instruction.operations = [
            ParsedOperation(
                stitch_type=stitch,
                count=count,
                into_stitch=into,
            )
        ]
        instruction.confidence = 0.85
        return True

    def _try_parse_next_n(self, text: str, instruction: Instruction) -> bool:
        """Try to parse 'sc in next N sts' style instructions."""
        match = NEXT_N.match(text)
        if not match:
            return False

        stitch = self._resolve_stitch(match.group(1))
        count = int(match.group(2))

        instruction.operations = [
            ParsedOperation(stitch_type=stitch, count=count, into_stitch="next")
        ]
        instruction.confidence = 0.9
        return True

    def _try_parse_count_stitch(self, text: str, instruction: Instruction) -> bool:
        """Try to parse 'N stitch' style instructions."""
        match = re.match(
            r"(\d+)\s+(ch|sl\s*st|sc|hdc|dc|tr|inc|invdec|dec|sc2tog|dc2tog)",
            text,
            re.IGNORECASE,
        )
        if not match:
            return False

        count = int(match.group(1))
        stitch = self._resolve_stitch(match.group(2))

        instruction.operations = [ParsedOperation(stitch_type=stitch, count=count)]
        instruction.confidence = 0.9
        return True

    def _try_parse_chain(self, text: str, instruction: Instruction) -> bool:
        """Try to parse 'ch N' style instructions."""
        match = re.match(r"ch\s+(\d+)", text, re.IGNORECASE)
        if not match:
            return False

        count = int(match.group(1))
        instruction.operations = [
            ParsedOperation(stitch_type=StitchType.CHAIN, count=count)
        ]
        instruction.confidence = 0.95
        return True

    def _try_parse_remaining(self, text: str, instruction: Instruction) -> bool:
        """Try to parse 'stitch in remaining sts' style instructions."""
        match = REMAINING.match(text)
        if not match:
            return False

        stitch = self._resolve_stitch(match.group(1))
        instruction.operations = [
            ParsedOperation(
                stitch_type=stitch,
                count=1,  # Will be resolved based on context
                into_stitch="remaining",
            )
        ]
        instruction.confidence = 0.8
        return True

    def _try_parse_stitch_times_count(
        self, text: str, instruction: Instruction
    ) -> bool:
        """Try to parse 'stitch x N' style instructions like 'dec x 6'."""
        match = re.match(
            r"((?:hdc|dc|tr|sc)\s+dec|ch|sl\s*st|sc|hdc|dc|tr|bobble|bo|popcorn|cluster|inc|invdec|dec|sc2tog|dc2tog|hdc2tog)\s*[x×]\s*(" + COUNT_TOKEN + r")",
            text,
            re.IGNORECASE,
        )
        if not match:
            return False

        stitch = self._resolve_stitch(match.group(1))
        count = self._count_value(match.group(2))

        instruction.operations = [ParsedOperation(stitch_type=stitch, count=count)]
        instruction.confidence = 0.9
        return True

    def _try_parse_shorthand_around(self, text: str, instruction: Instruction) -> bool:
        """Parse 'sc around' and 'sc in each stitch' as one stitch per loop.

        Decreases ('dec around', 'sc2tog around', 'hdc dec around') take
        the around-repeat form instead: each repetition consumes two
        loops, so the one-per-stitch marker would invent the wrong count.
        """
        cleaned = text.strip().rstrip(".")
        cleaned = re.sub(r"^(?:BLO|FLO)\s*:?\s*", "", cleaned, flags=re.IGNORECASE)
        match = re.match(
            r"((?:hdc|dc|tr|sc)\s+dec|sc2tog|dc2tog|hdc2tog|sc|hdc|dc|tr|sl\s*st|inc|invdec|dec)"
            r"(?:\s+in\s+each\s+(?:stitch(?:es)?|sts?))?"
            r"(?:\s+(around|across))?\s*$",
            cleaned,
            flags=re.IGNORECASE,
        )
        if not match or not (
            re.search(r"\baround\b|\bacross\b", cleaned, flags=re.IGNORECASE)
            or re.search(r"\beach\s+(?:stitch|sts?)\b", cleaned, flags=re.IGNORECASE)
        ):
            return False
        where = (match.group(2) or "around").lower()
        stitch = self._resolve_stitch(match.group(1))
        if stitch == StitchType.DECREASE:
            self._set_around_repeat(
                instruction, [ParsedOperation(stitch_type=stitch, count=1)]
            )
            return True
        instruction.operations = [
            ParsedOperation(
                stitch_type=stitch,
                count=1,
                into_stitch=(
                    "each_stitch_around" if where == "around" else "each_stitch_across"
                ),
            )
        ]
        instruction.confidence = 0.9
        return True

    def _is_glossary_definition(self, text: str) -> bool:
        """A line such as '3-tr-cl: 3 treble cluster' defines a stitch. It is not a round."""
        return bool(
            re.match(r"\d+-[a-z]+-cl\s*:\s*\S", text.strip(), flags=re.IGNORECASE)
        )

    def _try_parse_cluster_each(self, text: str, instruction: Instruction) -> bool:
        """Count '3-tr-cl in each stitch' as one cluster in every previous stitch."""
        match = re.match(
            r"(\d+-[a-z]+-cl)\s+in\s+each\s+(?:stitch(?:es)?|sts?)"
            r"(?:\s+(?:around|across))?\s*$",
            text.strip().rstrip("."),
            flags=re.IGNORECASE,
        )
        if not match:
            return False
        instruction.operations = [
            ParsedOperation(
                stitch_type=StitchType.CLUSTER,
                count=1,
                into_stitch="each_stitch_around",
            )
        ]
        instruction.confidence = 0.9
        return True

    def _try_parse_generic(self, text: str, instruction: Instruction) -> bool:
        """Generic fallback parser - find any recognizable operations."""
        ops: list[ParsedOperation] = []

        # Try to find any stitch abbreviations with optional counts
        pattern = re.compile(
            r"(\d+)?\s*(ch|sl\s*st|sc|hdc|dc|tr|inc|invdec|dec|sc2tog|dc2tog)",
            re.IGNORECASE,
        )

        for match in pattern.finditer(text):
            count = int(match.group(1)) if match.group(1) else 1
            stitch = self._resolve_stitch(match.group(2))
            ops.append(ParsedOperation(stitch_type=stitch, count=count))

        if ops:
            instruction.operations = ops
            instruction.confidence = 0.6
            instruction.parse_warnings.append(
                "Parsed with generic fallback - may be incomplete"
            )
            return True

        return False

    def _group_in_next_ops(self, text: str) -> list[ParsedOperation] | None:
        """Parenthesised group worked into one stitch: "(sc, hdc, sc) in
        next st" / "(5 dc) in next st". Both interpreters treat a
        next_multi op as consume-1/produce-count, so emit one op whose
        count is the group's total production."""
        match = re.match(
            r"\(\s*(.+?)\s*\)\s+in\s+(?:the\s+)?next\s+(?:st|stitch)\b",
            text.strip(),
            flags=re.IGNORECASE,
        )
        if not match:
            return None
        inner = self._parse_operation_sequence(match.group(1))
        if not inner:
            return None
        produced = sum(
            op.count * STITCH_PRODUCTION.get(op.stitch_type, 1) for op in inner
        )
        if produced <= 0:
            return None
        first_type = inner[0].stitch_type
        if first_type not in (
            StitchType.SINGLE_CROCHET,
            StitchType.HALF_DOUBLE_CROCHET,
            StitchType.DOUBLE_CROCHET,
            StitchType.TREBLE_CROCHET,
        ):
            first_type = StitchType.SINGLE_CROCHET
        return [
            ParsedOperation(
                stitch_type=first_type, count=produced, into_stitch="next_multi"
            )
        ]

    def _parse_operation_sequence(self, text: str) -> list[ParsedOperation]:
        """Parse a sequence of operations inside a repeat unit."""
        ops: list[ParsedOperation] = []
        for part in self._split_top_level_commas(text):
            part = part.strip().rstrip(".")
            if not part or re.search(r"2nd\s+ch\s+from\s+hook", part, re.IGNORECASE):
                continue
            part = re.sub(r"^(?:BLO|FLO)\s*:?\s*", "", part, flags=re.IGNORECASE)

            # "2 sc in next st": N stitches worked into the single next
            # stitch (consume 1, produce N), unlike "sc in next 3 sts".
            multi_into = re.fullmatch(
                r"(\d+)\s+(sc|hdc|dc|tr)\s+in\s+(?:the\s+)?next\s+(?:st|stitch)\b",
                part,
                flags=re.IGNORECASE,
            )
            if multi_into:
                ops.append(
                    ParsedOperation(
                        stitch_type=self._resolve_stitch(multi_into.group(2)),
                        count=int(multi_into.group(1)),
                        into_stitch="next_multi",
                    )
                )
                continue

            group_ops = self._group_in_next_ops(part)
            if group_ops:
                ops.extend(group_ops)
                continue

            # Preserve explicitly counted groups in either common word order.
            patterns = (
                (r"(\d+)\s+((?:hdc|dc|tr|sc)\s+dec|ch|sl\s*st|sc|hdc|dc|tr|bobble|bo|popcorn|cluster|inc|invdec|dec|sc2tog|dc2tog|hdc2tog)\b", 2, 1),
                (r"((?:hdc|dc|tr|sc)\s+dec|ch|sl\s*st|sc|hdc|dc|tr|bobble|bo|popcorn|cluster|inc|invdec|dec|sc2tog|dc2tog|hdc2tog)\s+(\d+)\b", 1, 2),
                (r"((?:hdc|dc|tr|sc)\s+dec|ch|sl\s*st|sc|hdc|dc|tr|bobble|bo|popcorn|cluster|inc|invdec|dec|sc2tog|dc2tog|hdc2tog)\s*[x×]\s*(\d+)\b", 1, 2),
            )
            parsed = False
            for pattern, stitch_group, count_group in patterns:
                match = re.fullmatch(pattern, part, flags=re.IGNORECASE)
                if match:
                    ops.append(
                        ParsedOperation(
                            stitch_type=self._resolve_stitch(match.group(stitch_group)),
                            count=int(match.group(count_group)),
                        )
                    )
                    parsed = True
                    break
            if parsed:
                continue

            exact_next = NEXT_N.match(part)
            if exact_next:
                ops.append(
                    ParsedOperation(
                        stitch_type=self._resolve_stitch(exact_next.group(1)),
                        count=int(exact_next.group(2)),
                        into_stitch="next",
                    )
                )
                continue

            bare = re.fullmatch(
                r"((?:hdc|dc|tr|sc)\s+dec|ch|sl\s*st|sc|hdc|dc|tr|bobble|bo|popcorn|cluster|inc|invdec|dec|sc2tog|dc2tog|hdc2tog)",
                part,
                flags=re.IGNORECASE,
            )
            if bare:
                ops.append(
                    ParsedOperation(
                        stitch_type=self._resolve_stitch(bare.group(1)), count=1
                    )
                )
                continue

            stitch = self._resolve_stitch_from_text(part)
            if stitch:
                ops.append(ParsedOperation(stitch_type=stitch, count=1))
        return ops

    @staticmethod
    def _count_value(token: str) -> int:
        """Repeat-count token: digits or a number word ("six times")."""
        token = token.strip().lower()
        return int(token) if token.isdigit() else NUMBER_WORDS[token]

    def _resolve_stitch(self, abbrev: str) -> StitchType:
        """Resolve an abbreviation string to a StitchType."""
        normalized = " ".join(abbrev.lower().split())

        # Direct mapping
        direct = {
            "ch": StitchType.CHAIN,
            "sl st": StitchType.SLIP_STITCH,
            "slst": StitchType.SLIP_STITCH,
            "sc": StitchType.SINGLE_CROCHET,
            "hdc": StitchType.HALF_DOUBLE_CROCHET,
            "dc": StitchType.DOUBLE_CROCHET,
            "tr": StitchType.TREBLE_CROCHET,
            "bo": StitchType.BOBBLE,
            "bobble": StitchType.BOBBLE,
            "popcorn": StitchType.POPCORN,
            "cluster": StitchType.CLUSTER,
            "inc": StitchType.INCREASE,
            "2sc": StitchType.INCREASE,
            "dec": StitchType.DECREASE,
            "invdec": StitchType.DECREASE,
            "sc2tog": StitchType.DECREASE,
            "dc2tog": StitchType.DECREASE,
            "hdc2tog": StitchType.DECREASE,
            "hdc dec": StitchType.DECREASE,
            "dc dec": StitchType.DECREASE,
            "tr dec": StitchType.DECREASE,
            "sc dec": StitchType.DECREASE,
        }

        if normalized in direct:
            return direct[normalized]

        result = ABBREVIATION_MAP.lookup(normalized)
        if result:
            return result

        self.warnings.append(f"Unknown stitch abbreviation: '{abbrev}'")
        return StitchType.UNKNOWN

    def _resolve_stitch_from_text(self, text: str) -> StitchType | None:
        """Try to resolve a stitch type from arbitrary text."""
        text = text.lower().strip()

        # Direct abbreviation match
        abbrevs = {
            "ch": StitchType.CHAIN,
            "sl st": StitchType.SLIP_STITCH,
            "sc": StitchType.SINGLE_CROCHET,
            "hdc": StitchType.HALF_DOUBLE_CROCHET,
            "dc": StitchType.DOUBLE_CROCHET,
            "tr": StitchType.TREBLE_CROCHET,
            "bobble": StitchType.BOBBLE,
            "popcorn": StitchType.POPCORN,
            "cluster": StitchType.CLUSTER,
            "inc": StitchType.INCREASE,
            "dec": StitchType.DECREASE,
        }

        if text in abbrevs:
            return abbrevs[text]

        # Try partial match
        for abbrev, stitch_type in abbrevs.items():
            if abbrev in text:
                return stitch_type

        return None


@lru_cache(maxsize=4)
def parse_pattern(text: str) -> Pattern:
    """Convenience function to parse a pattern from text.

    Results are cached (bounded): validation pipelines parse the same
    text several times (compat counts, assessment, audit linters), and
    callers treat the returned Pattern as read-only. Do not mutate it.
    """
    parser = CrochetParser()
    return parser.parse(text)


def parse_instruction(text: str) -> Instruction:
    """Parse a single instruction, allowing an optional row/round header."""
    parser = CrochetParser()
    is_header, _, _, rest, _ = is_row_header(text.strip())
    instruction_text = rest if is_header else text
    result = parser._parse_single_instruction(instruction_text)
    if result is None:
        return Instruction(
            source_text=text,
            is_ambiguous=True,
            parse_warnings=["Could not parse instruction"],
            confidence=0.0,
        )
    if result.source_text != text:
        result = result.model_copy(update={"source_text": text})
    return result



def _piece_heading_core(line: str) -> str:
    """Strip trailing notes from a piece-heading candidate.

    "HEAD (cream)", "HORNS make 2 (dark brown/gray)" and
    "EARS (make 2)" all name a piece; the bracketed note (colour, make
    count, working instructions) must not stop the name matching.
    """
    core = line.strip()
    for _ in range(3):
        stripped = re.sub(r"(?<!\s)\s*\([^()]*\)\s*:?\s*$", "", core).strip()
        stripped = re.sub(r"(?<!\s)\s*\bmake\s+\d+\s*:?\s*$", "", stripped,
                          flags=re.IGNORECASE).strip()
        if stripped == core:
            break
        core = stripped
    return core.strip(" :")


def _line_starts_new_section(line: str) -> bool:
    """True when a line starts another piece and must not join the previous round."""
    stripped = line.strip()
    if re.match(r"^#{2,6}\s+\S", stripped):
        return True
    core = _piece_heading_core(stripped)
    if re.match(
        r"^[A-Z][A-Z\s,/&]{1,40}\s*(?:\(make\s+\d+\))?\s*:?\s*$",
        core,
    ):
        return True
    if re.match(
        r"^[A-Z][A-Za-z][A-Za-z\s,/&]{0,40}\s*\(make\s+\d+\)\s*:?\s*$",
        core,
    ):
        return True
    return False


_TITLE_HEADING_STITCH_WORDS = {
    "sc", "dc", "hdc", "tr", "dtr", "ch", "sl", "st", "sts", "inc", "dec",
    "slst", "hdc2tog", "dc2tog", "sc2tog", "invdec", "sk", "sp", "tog",
    "yo", "rep", "mr",
}
_ROUND_HEADER_START_RE = re.compile(
    r"(?:\d{1,3}[.)]\s*)?[^A-Za-z0-9]{0,4}(?:rounds?|rnds?|rows?)\b", re.IGNORECASE
)


def _is_title_piece_heading(bare: str, lines: list[str], index: int) -> bool:
    """True for a bare title line ("Head:", "Body - brown") before a round.

    Mirrors the source-scan heading test (short, no stitch vocabulary, no
    sentence ending) and additionally requires the next content line to be
    a round/row header, so prose titles and study notes never split a
    piece. Markdown, ALL-CAPS, and "(make N)" headings are handled by the
    main detector branches.
    """
    if not bare or len(bare) > 64 or bare.endswith("."):
        return False
    # Numbered shop headings ("3. Gills - fuzzy dark pink") lose their
    # markdown markers in PDF extraction; judge the name without the
    # enumeration (the caller strips it from the piece name too).
    enumerated = bool(re.match(r"^\d+\s*[.)]\s*", bare.strip()))
    bare = re.sub(r"^\d+\s*[.)]\s*", "", bare.strip())
    if not bare or not re.match(r"^[A-Za-z0-9][A-Za-z0-9'&(), /-]*:?$", bare):
        return False
    words = {word.lower() for word in re.findall(r"[A-Za-z]+", bare)}
    if words & _TITLE_HEADING_STITCH_WORDS:
        return False
    for following in lines[index + 1:]:
        following = following.strip()
        if not following:
            continue
        if _ROUND_HEADER_START_RE.match(following):
            return True
        # A numbered title with a colour descriptor or a make note is a
        # piece heading even when the piece is prose-only surface work
        # ("4. Tail fin - smooth dark pink" followed by instructions in
        # sentences, not rounds); without the split its prose glues
        # onto the previous piece's last round. Numbered prose list
        # items carry none of these markers and are already excluded
        # by the stitch-vocabulary / sentence-ending checks above.
        return bool(
            enumerated
            and (" - " in bare or re.search(r"\(make\s+\d+", bare, re.IGNORECASE))
        )
    return False


def detect_pattern_pieces(text: str) -> list[dict]:
    """
    Detect piece boundaries in multi-piece patterns.

    A piece line must be a markdown heading (## or deeper), an ALL-CAPS
    name, a line with an explicit make count, or a bare title line
    ("Head:", "**Body**", "Body - brown") directly before a round/row
    header. A bare title with no round following it (such as a pattern
    title above the materials list) is not a piece.

    Returns list of dicts with:
    - name: piece name (e.g., "HEAD", "ARMS")
    - make_count: how many to make (e.g., 2)
    - start_line: line index where piece starts
    - end_line: line index where piece ends
    """
    import re

    lines = text.split('\n')
    pieces = []
    current_piece = None

    non_piece_words = {
        "FO",
        "FINISH",
        "ASSEMBLY",
        "NOTES",
        "MATERIALS",
        "GLOSSARY",
        "INSTRUCTIONS",
        "PATTERN",
        "ABBREVIATIONS",
        "SPECIAL STITCHES",
    }

    for i, line in enumerate(lines):
        line_stripped = line.strip()
        if not line_stripped:
            continue

        heading = re.match('^(#{2,6})\\s+(.+)$', line_stripped)
        core = _piece_heading_core(line_stripped)
        make_hint = re.search(r"\bmake\s+(\d+)", line_stripped, re.IGNORECASE)
        caps = re.match(
            '^([A-Z][A-Z\\s,/&]+?)\\s*(?:\\(make\\s+(\\d+)\\))?\\s*:?\\s*$',
            core,
        )
        made = re.match(
            '^(?:\\d+\\s*[.)]\\s*)?([A-Z][A-Za-z][A-Za-z\\s,/&-]*?)\\s*\\(make\\s+(\\d+)[^)]*\\)\\s*:?\\s*$',
            line_stripped,
        )

        if heading:
            raw_name = heading.group(2)
            make_match = re.search('\\(make\\s+(\\d+)\\)', raw_name, re.IGNORECASE)
            name = re.split('\\s*\\(', raw_name, maxsplit=1)[0].strip(" :")
            make_count = int(make_match.group(1)) if make_match else 1
        else:
            label = re.match(
                r"^piece(?:\s*:|\s+)\s*(.+?)\s*:?\s*$", line_stripped, re.IGNORECASE
            )
            if label:
                # Explicit "PIECE: Head" / "Piece Head (make 2)" heading
                # (audit M5): the caps regex misses mixed-case names.
                name = re.sub(
                    r"\s*\(make\s+\d+\)\s*:?\s*$",
                    "",
                    label.group(1),
                    flags=re.IGNORECASE,
                ).strip(" :")
                if name.isdigit():
                    # "Piece 2" / "Piece 2:" enumerate pieces by number.
                    name = f"Piece {name}"
                make_count = int(make_hint.group(1)) if make_hint else 1
            else:
                instr = re.match(
                    r"^instructions?\s+\d+\s*[-\u2013\u2014:]\s*(.+?)\s*(?:\([^)]*\))?\s*:?\s*$",
                    line_stripped,
                    re.IGNORECASE,
                )
                if instr:
                    # Numbered shop heading ("Instructions 3 - Gills
                    # (Fuzzy Dark Pink, Make 6)"): PDF extraction drops the
                    # markdown heading markers these patterns use, so
                    # without this rule the piece's rounds (and the prose
                    # after them) glue onto the previous piece.
                    name = instr.group(1).strip(" :")
                    make_count = int(make_hint.group(1)) if make_hint else 1
                else:
                    match = caps if caps is not None else made
                    if match is None:
                        bare = line_stripped.strip("*_").strip()
                        if not _is_title_piece_heading(bare, lines, i):
                            continue
                        name = _piece_heading_core(
                            re.sub(r"^\d+\s*[.)]\s*", "", bare)
                        ).strip(" :")
                        make_count = int(make_hint.group(1)) if make_hint else 1
                    else:
                        name = match.group(1).strip()
                        if match is caps and make_hint:
                            make_count = int(make_hint.group(1))
                        else:
                            make_count = int(match.group(2)) if match.group(2) else 1

        if (
            name.upper() in non_piece_words
            or len(name) < 2
            or re.search('\\b(?:round|row|rnd)\\b', name, re.IGNORECASE)
        ):
            # A glossary or notes heading ends the previous piece.
            if current_piece is not None:
                current_piece["end_line"] = i
                pieces.append(current_piece)
                current_piece = None
            continue

        if current_piece:
            current_piece["end_line"] = i
            pieces.append(current_piece)

        current_piece = {
            "name": name,
            "make_count": make_count,
            "start_line": i + 1,
            "end_line": len(lines),
        }

    if current_piece:
        pieces.append(current_piece)

    return pieces
