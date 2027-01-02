"""
Normalizer for crochet pattern text.

Handles variations in how crochet patterns are written:
- Different abbreviation styles
- US vs UK terminology
- Formatting inconsistencies
- Common shorthand variations
"""

from __future__ import annotations

import re
from functools import lru_cache


_INLINE_HEADER_SPLIT_RE = re.compile(
    r"(?<=[.)])\s+(?=(?:rounds?|rnds?|rows?|r)\.?\s*\d+(?:\s*[-–—]\s*\d+)?\s*[:.])",
    re.IGNORECASE,
)


_LEADING_ENUMERATION_RE = re.compile(
    r"\s*\d{1,3}[.)]\s+(?=(?:rounds?|rnds?|rows?|r)\.?\s*\d+)",
    re.IGNORECASE,
)


def split_inline_header_lines(lines: list[str]) -> list[str]:
    """Split lines carrying a following round/row header after a stated
    count or sentence end, e.g. "Round 1: ... (6) Round 2: ... (12)".
    Compact patterns write several rounds per line; without the split
    the later headers are swallowed as instruction text of the first.
    A leading enumeration ("1) Round 1: ...") belongs to the header, so
    a split point right after it is never taken.
    """
    split_lines: list[str] = []
    for line in lines:
        if ")" in line or ". " in line:
            lead = _LEADING_ENUMERATION_RE.match(line)
            protected = lead.end() if lead else 0
            parts: list[str] = []
            start = 0
            for match in _INLINE_HEADER_SPLIT_RE.finditer(line):
                if match.start() < protected:
                    continue
                parts.append(line[start : match.start()])
                start = match.end()
            parts.append(line[start:])
            split_lines.extend(parts)
        else:
            split_lines.append(line)
    return split_lines


class TerminologyDialect(str):
    """Supported terminology dialects."""

    US = "us"
    UK = "uk"


# US to UK terminology mapping
US_TO_UK: dict[str, str] = {
    "sc": "dc",
    "hdc": "tr",
    "dc": "tr",  # Note: ambiguity - US dc = UK tr
    "tr": "dtr",
    "sl st": "sl st",
    "ch": "ch",
    "single crochet": "double crochet",
    "half double crochet": "treble crochet",
    "double crochet": "treble crochet",  # Ambiguous
    "treble crochet": "double treble crochet",
}

# UK to US terminology mapping
UK_TO_US: dict[str, str] = {
    "dc": "sc",
    "tr": "hdc",
    "dtr": "tr",
    "double crochet": "single crochet",
    "treble crochet": "half double crochet",
    "double treble crochet": "treble crochet",
}


class PatternNormalizer:
    """Normalizes crochet pattern text for consistent parsing."""

    def __init__(self, source_dialect: str = TerminologyDialect.US) -> None:
        self.source_dialect = source_dialect
        self._normalizations_applied: list[str] = []

    def normalize(self, text: str) -> str:
        """
        Normalize pattern text for consistent parsing.

        Does NOT modify the original - returns a new normalized string.
        """
        self._normalizations_applied = []

        result = text

        # Normalize whitespace
        result = self._normalize_whitespace(result)

        # Normalize common symbols
        result = self._normalize_symbols(result)

        # Normalize abbreviations
        result = self._normalize_abbreviations(result)

        # Normalize case for abbreviations
        result = self._normalize_case(result)

        return result

    def _normalize_whitespace(self, text: str) -> str:
        """Normalize whitespace."""
        # Replace tabs with spaces
        result = text.replace("\t", " ")
        # Collapse multiple spaces
        result = re.sub(r"  +", " ", result)
        # Normalize line endings
        result = result.replace("\r\n", "\n").replace("\r", "\n")
        # Strip trailing whitespace per line
        lines = [line.rstrip() for line in result.split("\n")]
        result = "\n".join(lines)
        return result

    def _normalize_symbols(self, text: str) -> str:
        """Normalize special symbols."""
        result = text
        # Normalize multiplication signs
        result = result.replace("×", "x")
        # Normalize dashes
        result = result.replace("–", "-")
        result = result.replace("—", "-")
        # Normalize quotes
        result = result.replace(""", '"').replace(""", '"')
        result = result.replace("'", "'").replace("'", "'")
        return result

    def _normalize_abbreviations(self, text: str) -> str:
        """Normalize common abbreviation variations."""
        result = text

        # "2 sc in next st" -> "inc in next st" (for amigurumi style)
        # Actually keep both forms - just ensure consistency
        # "2sc" -> "inc"
        result = re.sub(r"2sc\b", "inc", result, flags=re.IGNORECASE)

        # "sc2tog" -> "dec" (single crochet two together)
        # Keep both forms, they're valid

        # "ss" or "ss" -> "sl st"
        result = re.sub(r"\bss\b", "sl st", result, flags=re.IGNORECASE)

        # "m.r." or "M.R." -> "MR"
        result = re.sub(r"\bm\.?r\.?\b", "MR", result, flags=re.IGNORECASE)

        return result

    def _normalize_case(self, text: str) -> str:
        """Normalize case - keep abbreviations lowercase."""
        # Keep the text as-is for case; the parser handles case-insensitive matching
        return text

    def detect_dialect(self, text: str) -> str:
        """
        Attempt to detect whether a pattern uses US or UK terminology.

        This is heuristic-based and may not be 100% accurate.
        """
        us_indicators = ["single crochet", "hdc", "sc2tog"]
        uk_indicators = ["double crochet", "treble crochet"]

        lower = text.lower()

        us_score = sum(1 for ind in us_indicators if ind in lower)
        uk_score = sum(1 for ind in uk_indicators if ind in lower)

        # Abbreviation-based detection
        # "sc" is US, UK uses "dc" for the same stitch
        # This is ambiguous since both are valid abbreviations
        if "single crochet" in lower:
            us_score += 3
        if "double crochet" in lower:
            uk_score += 2  # Could be either, slight UK lean

        if uk_score > us_score:
            return TerminologyDialect.UK
        return TerminologyDialect.US

    def get_normalizations(self) -> list[str]:
        """Return a list of normalizations that were applied."""
        return list(self._normalizations_applied)


def normalize_pattern(text: str, dialect: str = TerminologyDialect.US) -> str:
    """Convenience function to normalize pattern text."""
    normalizer = PatternNormalizer(source_dialect=dialect)
    return normalizer.normalize(text)


_BOLD_STAR = re.compile(r"\*\*(.+?)\*\*")
_BOLD_UNDER = re.compile(r"__(.+?)__")
_CODE_SPAN = re.compile(r"`([^`]+)`")
_SINGLE_HASH = re.compile(r"(?m)^[ \t]*#(?!#)[ \t]*")


_TABLE_HEAD_RE = re.compile(
    r"^(rnd|round|rounds|row|rows|r)\.?\s*(\d+)[a-z]?$", re.IGNORECASE
)
_TABLE_HEAD_LOOSE_RE = re.compile(
    r"^(rnd|round|rounds|row|rows|r)\.?\s*(\d+)\b\s+(.*)$", re.IGNORECASE
)
_TABLE_HEADER_WORDS = {"instruction", "instructions", "instr", "sts", "stitch",
                       "stitches", "note", "notes"}
_TABLE_STITCH_RE = re.compile(
    r"\b(?:sc|hdc|dc|tr|dtr|inc|dec|invdec|ch|sl\s*st|mr|sc2tog|dc2tog|hdc2tog)\b",
    re.IGNORECASE,
)
_PAREN_COUNT_RE = re.compile(r"\((\d+)\)")
_BARE_COUNT_NOTE_RE = re.compile(r"^(.+?)\s+(\d+)\s+-\s+.*$")


def _normalize_round_table_lines(text: str) -> str:
    """Rewrite extracted rnd-table rows as plain round/row lines.

    PDF extraction flattens per-piece tables (R1 | instruction | stitch
    count | note) into pipe rows or space-joined rows. Neither shape is a
    header the parser counts, so the rows vanished (or leaked their note
    column into the glossary scan). A row whose first cell is an
    R/Rnd/Round/Row number becomes ``Round N: instruction (count)`` and
    the note column is dropped; the table header and separator rows are
    dropped. Ordinary colon headers (``Round 1: ...``) and non-round
    tables (abbreviations, colourways) are left untouched.
    """
    out_lines = []
    for line in text.split("\n"):
        stripped = line.strip()
        # Bullet/enumeration/checkbox packaging on the row ("• R1 | ...",
        # "3) R3 ...", "[ ] R1 ...") is stripped for matching; untouched
        # lines below still written verbatim.
        stripped = re.sub(
            r"^(?:[•\-*]\s*|\d{1,3}[.)]\s*|\[[ xX]?\]\s*)"
            r"(?=(?:rnd|round|rounds|row|rows|r)\.?\s*\d+\b)",
            "",
            stripped,
            flags=re.IGNORECASE,
        )
        if "|" in stripped:
            cells = [c.strip() for c in stripped.strip("|").split("|")]
            cells = [c for c in cells if c != ""]
            if cells and all(re.fullmatch(r":?-{1,}:?", c) for c in cells):
                continue  # markdown separator row
            if cells and cells[0].lower().strip(".") in (
                "rnd", "round", "rounds", "row", "rows", "r",
            ) and any(
                c.lower().strip(".") in _TABLE_HEADER_WORDS for c in cells[1:]
            ):
                continue  # table header row
            head = _TABLE_HEAD_RE.match(cells[0]) if cells else None
            if head and len(cells) >= 2:
                kind = "Row" if head.group(1).lower().startswith("row") else "Round"
                instr = cells[1]
                stated = None
                if len(cells) >= 3:
                    count_match = re.search(r"(\d+)", cells[2])
                    if count_match:
                        stated = int(count_match.group(1))
                # A trailing "(count)" inside the instruction cell is the
                # stated count, not part of the instruction.
                instr = re.sub(r"\s*\(\d+\)\s*$", "", instr).strip()
                suffix = f" ({stated})" if stated is not None else ""
                out_lines.append(f"{kind} {head.group(2)}: {instr}{suffix}")
                continue
            out_lines.append(line)
            continue
        # No-pipe extracted rows: "R3 [sc, inc] x 6 (18) -". Colon headers
        # keep their existing handling; ranges ("Rounds 27-36") are prose.
        if re.match(r"^(?:rounds?|rnds?|rows?|r)\.?\s*\d+\s*[-–—]\s*\d+",
                    stripped, re.IGNORECASE):
            out_lines.append(line)
            continue
        if re.match(r"^(?:rounds?|rnds?|rows?|r)\.?\s*\d+\s*:", stripped,
                    re.IGNORECASE):
            out_lines.append(line)
            continue
        loose = _TABLE_HEAD_LOOSE_RE.match(stripped)
        if not loose:
            out_lines.append(line)
            continue
        remainder = loose.group(3).strip()
        first_word = re.split(r"\s+", remainder, maxsplit=1)[0].lower().strip(".")
        if first_word in _TABLE_HEADER_WORDS:
            continue  # flattened table header row
        if not _TABLE_STITCH_RE.search(remainder):
            out_lines.append(line)
            continue
        # A flattened table instruction starts with stitch work (a count,
        # a bracketed repeat, or a stitch abbreviation). Numbered prose
        # that merely mentions a round ("2. Round 16 works fptr into
        # round 14...") starts with an English verb and stays prose.
        if not re.match(
            r"^(?:\d|[\[(]|\*|(?:sc|hdc|dc|tr|dtr|inc|dec|invdec|ch|sl|mr)\b)",
            remainder,
            re.IGNORECASE,
        ):
            out_lines.append(line)
            continue
        kind = "Row" if loose.group(1).lower().startswith("row") else "Round"
        instr = remainder
        stated = None
        paren_matches = list(_PAREN_COUNT_RE.finditer(remainder))
        if paren_matches:
            last = paren_matches[-1]
            stated = int(last.group(1))
            instr = remainder[: last.start()].rstrip()
        else:
            bare = _BARE_COUNT_NOTE_RE.match(remainder)
            if bare:
                instr = bare.group(1).strip()
                stated = int(bare.group(2))
        suffix = f" ({stated})" if stated is not None else ""
        out_lines.append(f"{kind} {loose.group(2)}: {instr}{suffix}")
    return "\n".join(out_lines)


@lru_cache(maxsize=64)
def sanitize_pattern_text(raw_text: str) -> str:
    """Clean unicode and markdown before tokenization.

    En-dashes and bold markers were hiding round headers from the parser.
    Round ranges stay as hyphens. Rewriting them to the word "to" would
    break the header parser, which already understands "Rounds 6-10".
    Repeat asterisks are left alone.
    """
    text = raw_text.replace("\u00a0", " ").replace("\u2011", "-")
    text = text.replace("\u2013", "-").replace("\u2014", "-")
    text = text.replace("\u2018", "'").replace("\u2019", "'")
    text = text.replace("\u201c", '"').replace("\u201d", '"')
    text = _BOLD_STAR.sub(r"\1", text)
    text = _BOLD_UNDER.sub(r"\1", text)
    text = _CODE_SPAN.sub(r"\1", text)
    # A single hash is a title. ## and deeper are piece headings and must
    # survive, or the stitch counter glues the next piece onto the last round.
    text = _SINGLE_HASH.sub("", text)
    # Trailing "// comment" annotations are not instructions. A "//" that
    # starts a token (preceded by whitespace) comments out the rest of the
    # line; URLs ("https://...") keep theirs because ':' precedes the "//".
    text = re.sub(r"(?<!\S)//.*$", "", text, flags=re.MULTILINE)
    # List markers on round/row lines ("• Round 1:", "1) Round 1:", with
    # or without a following space) are packaging, not pattern content:
    # strip them so every downstream header recognizer sees the plain
    # header. The lookahead keeps prose bullets ("• Round up the yarn")
    # and enumerations that do not precede a header untouched.
    text = re.sub(
        r"^\s*(?:[•\-*]\s*|\d{1,3}[.)]\s*)(?=(?:rounds?|rnds?|rows?|r)\.?\s*\d+\b)",
        "",
        text,
        flags=re.MULTILINE | re.IGNORECASE,
    )
    # Flattened PDF rnd tables -> plain round lines (see helper).
    text = _normalize_round_table_lines(text)
    return text
