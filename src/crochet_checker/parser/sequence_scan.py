"""Source-line scan for repeated round/row headers.

Written patterns legitimately restart round numbering whenever a new piece
or subsection begins (signalled by a heading, or by the number dropping back
as a new piece starts). What is never legitimate is the same explicit header
appearing twice in one run with nothing between: the sequence cannot be
followed as numbered.

Scanning the written lines directly (rather than parsed items) keeps this
independent of parser itemization quirks -- range headers expand, preamble
lines acquire synthesized numbers, and multi-piece documents parse into
scrambled item lists, all of which would false-positive an item-based check.
Both the main validator and the canonical axiom engine use this scan so
their verdicts agree.
"""

from __future__ import annotations

import re

_HEADER = re.compile(
    r"[^A-Za-z0-9]{0,4}(rounds?|rnds?|rows?)\s*[-–—:]?\s*(\d+)(?![0-9A-Za-z])",
    re.IGNORECASE,
)
_RANGE_END = re.compile(r"\s*[-–—]\s*(\d+)")
_QUALIFIER = re.compile(r"[^A-Za-z0-9]*\d*\s*,\s*([A-Za-z0-9 ]{1,30}):")
_MD_HEADING = re.compile(r"^\s*#{1,6}\s+\S")
_ENUM_HEADING = re.compile(r"^\s*\d{1,3}[.)]\s+\S")
_TITLEISH = re.compile(r"^[A-Za-z0-9][A-Za-z0-9'&() /-]*:?$")
_STITCH_WORDS = {
    "sc", "dc", "hdc", "tr", "dtr", "ch", "sl", "st", "sts", "inc", "dec",
    "slst", "hdc2tog", "dc2tog", "sc2tog", "invdec", "sk", "sp", "tog",
    "yo", "rep", "mr",
}


def _is_heading_line(line: str) -> bool:
    """Markdown/enumerated headings, plus bare title lines ("Body",
    "Pattern 2: Wyvern", "**Leg 1:**"). Short lines carrying stitch
    instructions are never headings; a false heading only restarts a run,
    so the failure mode is a missed repeat, never a false error."""
    if _MD_HEADING.match(line) or _ENUM_HEADING.match(line):
        return True
    stripped = line.strip().strip("*_#").strip()
    if not stripped or len(stripped) > 64 or stripped.endswith("."):
        return False
    if not _TITLEISH.match(stripped):
        return False
    words = {word.lower() for word in re.findall(r"[A-Za-z]+", stripped)}
    return not (words & _STITCH_WORDS)


def find_repeated_numbered_headers(text: str) -> tuple[list[tuple[str, int]], int]:
    """Return ((kind, number) repeats, total explicit header count).

    A run restarts at a heading line (Markdown, enumerated subsection, or a
    bare title line such as "Body") or when a kind's number strictly
    decreases (a new piece restarting its numbering). Sub-labelled headers
    ("Row 11a") are distinct rows, not repeats of "Row 11".
    """
    seen: set[tuple[str, int, str]] = set()
    previous: dict[str, int] = {}
    repeats: list[tuple[str, int]] = []
    header_count = 0

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        match = _HEADER.match(line)
        if match:
            word = match.group(1).lower()
            kind = "Row" if word.startswith("row") else "Round"
            number = int(match.group(2))
            if number >= 1 and previous.get(kind, 0) > number:
                seen = {key for key in seen if key[0] != kind}
            # Qualifier suffixes distinguish make-two pieces ("Rounds 1-12,
            # Leg 1" vs "Leg 2"); plain headers have none.
            # Bound the qualifier scan: the capture is at most 30 chars,
            # and an unbounded [^A-Za-z0-9]* prefix partitions a long
            # whitespace run between adjacent quantifiers (quadratic).
            qualifier_match = _QUALIFIER.match(line[match.end() : match.end() + 64])
            qualifier = (
                " ".join(qualifier_match.group(1).lower().split())
                if qualifier_match
                else ""
            )
            key = (kind, number, qualifier)
            if number >= 1:
                header_count += 1
                if key in seen and (kind, number) not in repeats:
                    repeats.append((kind, number))
            seen.add(key)
            previous[kind] = number
            continue
        if _is_heading_line(line):
            seen.clear()
            previous.clear()
            continue
        # Discourse lines (prose sentences, "use:" introductions) separate
        # variant presentations of a round in critique-style documents;
        # they restart the run just like headings do. A false restart only
        # ever misses a repeat, never invents one.
        if line.endswith(":") and len(line) <= 80:
            seen.clear()
            previous.clear()
        elif line.endswith(".") and len(line) > 48:
            seen.clear()
            previous.clear()

    return repeats, header_count


def find_reversed_ranges(text: str) -> list[tuple[str, int, int]]:
    """Return (kind, start, end) for range headers whose end precedes start.

    "Rounds 5-3" cannot be followed as written: the range runs backwards.
    Only the header's own range tail (immediately after the start number)
    counts, so instruction dashes later in the line are not ranges.
    """
    reversed_ranges: list[tuple[str, int, int]] = []
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        match = _HEADER.match(line)
        if not match:
            continue
        end_match = _RANGE_END.match(line, match.end())
        if not end_match:
            continue
        start = int(match.group(2))
        end = int(end_match.group(1))
        if end < start:
            word = match.group(1).lower()
            kind = "Row" if word.startswith("row") else "Round"
            reversed_ranges.append((kind, start, end))
    return reversed_ranges
