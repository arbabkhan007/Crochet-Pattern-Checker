"""
Grammar definitions for crochet pattern instructions.

Defines the expected patterns for crochet instructions using regex and
structural rules for the parser.
"""

from __future__ import annotations

import re
from functools import lru_cache

# Pattern: "N stitches" or "N sc" etc.
COUNT_STITCH = re.compile(
    r"(\d+)\s+(ch|sl\s*st|sc|hdc|dc|tr|dtr|inc|invdec|dec|sc2tog|dc2tog|fpdc|bpdc)"
    r"(?:\s+(in|into|around|next|each|st|sts|rem))?",
    re.IGNORECASE,
)

NUMBER_WORDS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
    "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11,
    "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15,
    "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19,
    "twenty": 20,
}
COUNT_TOKEN = r"(?:\d+|" + "|".join(NUMBER_WORDS) + r")"

# Pattern: "(stuff) x N" or "(stuff) × N"
REPEAT_BLOCK = re.compile(
    r"[\(\[\{]([^)\]\}]+)[\)\]\}]\s*(?:[x×]\s*(" + COUNT_TOKEN + r")|(" + COUNT_TOKEN + r")\s*[x×]|\s+(" + COUNT_TOKEN + r")\s+times)",
    re.IGNORECASE,
)

# Pattern: "sc in each st around", optionally counted: "2 sc in each st
# around" (audit H1a) works the stitch twice into every available stitch.
EACH_AROUND = re.compile(
    r"(?:(\d+)\s+)?(sc|hdc|dc|tr|sl\s*st|inc)\s+in\s+"
    r"(?:(?:BLO|FLO|back\s+loops?\s+only|front\s+loops?\s+only)\s+of\s+)?"
    r"each\s+(st|sts|ch)(?:\s+(around|across))?",
    re.IGNORECASE,
)

# Pattern: "sc in each st around (N)" or "sc around (N)"
STATED_COUNT = re.compile(
    # A trailing "after N stitches" clause ("[12] after 6 stitches", audit
    # H1a) restates the previous round's count; it is not part of the count.
    r"(?:\(\s*(\d+)(?:\s*(?:sts?|stitches?))?\s*\)|\[\s*(\d+)(?:\s*(?:sts?|stitches?))?\s*\]|=\s*(\d+)(?:\s*(?:sts?|stitches?))?|--\s*(\d+)(?:\s*(?:sts?|stitches?))?)\s*(?:after\s+\d+\s+stitches)?\s*$",
    re.IGNORECASE,
)

# Pattern: "N sc into magic ring" or "N sc in MR"
MAGIC_RING_START = re.compile(
    r"(\d+)\s+(sc|hdc|dc|tr)\s+(?:in|into)\s+(?:magic\s+ring|MR|magic\s+circle)",
    re.IGNORECASE,
)

# Pattern: "sc in each remaining st"
REMAINING = re.compile(
    r"(sc|hdc|dc|tr|sl\s*st|inc|dec)\s+in\s+(?:each\s+)?(?:remaining|rem)\s+(?:sts?)",
    re.IGNORECASE,
)

# Pattern: "ch N" or "ch N, turn"
CHAIN_START = re.compile(
    r"ch\s+(\d+)",
    re.IGNORECASE,
)

# Pattern: "sc in next N sts"
NEXT_N = re.compile(
    r"(sc|hdc|dc|tr|sl\s*st|inc|dec)\s+in\s+"
    r"(?:(?:BLO|FLO|back\s+loops?\s+only|front\s+loops?\s+only)\s+of\s+)?"
    r"(?:(?:each\s+(?:of\s+)?(?:the\s+)?(?:next\s+)?)|(?:the\s+)?(?:next\s+)?)"
    r"(\d+)\s+(?:sts?|stitches?)(?:\s+only)?\b",
    re.IGNORECASE,
)

# Pattern: "inc in next N sts" or "2 sc in each of next N sts"
INCREASE_PATTERN = re.compile(
    r"(?:inc|2\s+sc)\s+(?:in\s+)?(?:each\s+(?:of\s+)?(?:next\s+)?)?(\d+)?\s*(?:sts?)?",
    re.IGNORECASE,
)

# Row/Round header: "Row N:" or "Round N:" or "Rnd N:"
# Also handles ranges: "Round 11-18:" or "Rows 3-5"
ROW_HEADER = re.compile(
    # An optional bullet ("- ", "• ", "* ") or enumeration ("1) ", "2. ")
    # prefix precedes
    # the header word; capture groups are unchanged.
    r"^(?:[-•*]\s*|\d{1,3}[.)]\s*)?(Row|Rnd|Round|R)s?\.?\s*(\d+)(?:\s*[-–—]\s*R?(\d+))?(?:\s*\([^)]*\))?\s*[:\.]?\s*(.*)",
    re.IGNORECASE,
)

# Turn instruction
TURN = re.compile(r",?\s*turn\.?", re.IGNORECASE)


def extract_stated_count(text: str) -> tuple[str, int | None]:
    """
    Extract the stated stitch count from the end of an instruction.

    Returns:
        Tuple of (text without count, stated count or None)
    """
    match = STATED_COUNT.search(text.strip())
    if match:
        count_text = next(group for group in match.groups() if group is not None)
        count = int(count_text)
        clean_text = text[: match.start()].strip().rstrip(",")
        return clean_text, count
    return text, None


@lru_cache(maxsize=8192)
def is_row_header(line: str) -> tuple[bool, str, int, str, int]:
    """
    Check if a line starts with a row/round header.

    Returns:
        (is_header, type, start_number, rest_of_line, end_number)
        type is "Row", "Round", or "Rnd"
        end_number is 0 if not a range
    """
    match = ROW_HEADER.match(line.strip())
    if match:
        start = int(match.group(2))
        end = int(match.group(3)) if match.group(3) else 0
        return True, match.group(1), start, match.group(4), end
    return False, "", 0, "", 0
