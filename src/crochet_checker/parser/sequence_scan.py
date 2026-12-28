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
    r"(?:\d{1,3}[.)]\s*)?[^A-Za-z0-9]{0,4}(rounds?|rnds?|rows?)\s*[-–—:]?\s*(\d+)(?![0-9A-Za-z])",
    re.IGNORECASE,
)
_RANGE_END = re.compile(r"\s*[-–—]\s*(\d+)")
_QUALIFIER = re.compile(r"[^A-Za-z0-9]*\d*\s*,\s*([A-Za-z0-9 ]{1,30}):")
_ZERO_CHAIN = re.compile(r"\b(?:ch|chain)\s+0\b", re.IGNORECASE)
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
    ("Row 11a") are distinct rows, not repeats of "Row 11". Range headers
    register their whole interval, so a later single header inside a
    preceding range ("Rounds 3-6" then "Round 5") is a repeat; a decrease
    into a previously declared range is an overlap, not a restart.
    """
    seen: set[tuple[str, int, str]] = set()
    ranges_seen: dict[tuple[str, str], list[tuple[int, int]]] = {}
    previous: dict[str, int] = {}
    repeats: list[tuple[str, int]] = []
    header_count = 0

    def _clear_kind(kind: str) -> None:
        seen.difference_update({key for key in seen if key[0] == kind})
        for key in [k for k in ranges_seen if k[0] == kind]:
            del ranges_seen[key]

    def _overlap(kind: str, qualifier: str, start: int, end: int) -> int | None:
        """First number of [start, end] already covered by a declared
        range interval for this kind/qualifier, or None. Singles are
        not consulted: a range arriving after smaller singles is a
        numbering restart, not an overlap."""
        for lo, hi in ranges_seen.get((kind, qualifier), ()):
            if lo <= end and start <= hi:
                return max(start, lo)
        return None

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        match = _HEADER.match(line)
        if match:
            word = match.group(1).lower()
            kind = "Row" if word.startswith("row") else "Round"
            number = int(match.group(2))
            end_match = _RANGE_END.match(line, match.end())
            range_end = int(end_match.group(1)) if end_match else number
            if range_end < number:
                # Reversed ranges are reported by find_reversed_ranges;
                # for repeat purposes they register only their start.
                range_end = number
            pos = end_match.end() if end_match else match.end()
            # Qualifier suffixes distinguish make-two pieces ("Rounds 1-12,
            # Leg 1" vs "Leg 2"); plain headers have none.
            # Bound the qualifier scan: the capture is at most 30 chars,
            # and an unbounded [^A-Za-z0-9]* prefix partitions a long
            # whitespace run between adjacent quantifiers (quadratic).
            qualifier_match = _QUALIFIER.match(line[pos : pos + 64])
            qualifier = (
                " ".join(qualifier_match.group(1).lower().split())
                if qualifier_match
                else ""
            )
            key = (kind, number, qualifier)
            overlap: int | None = None
            if number >= 1:
                if previous.get(kind, 0) > number:
                    # Numbering dropped. Landing inside a previously
                    # declared range ("Rounds 3-6" then "Round 5") is a
                    # repeat of that round; anywhere else a new piece
                    # restarts the run, so decide before the seen check.
                    overlap = _overlap(kind, qualifier, number, range_end)
                    if overlap is None:
                        _clear_kind(kind)
                if overlap is None:
                    if key in seen:
                        overlap = number
                    else:
                        overlap = _overlap(kind, qualifier, number, range_end)
            if number >= 1:
                header_count += 1
                if overlap is not None and (kind, overlap) not in repeats:
                    repeats.append((kind, overlap))
            seen.add(key)
            if range_end > number and number >= 1:
                ranges_seen.setdefault((kind, qualifier), []).append(
                    (number, range_end)
                )
            previous[kind] = range_end
            continue
        if _is_heading_line(line):
            seen.clear()
            ranges_seen.clear()
            previous.clear()
            continue
        # Discourse lines (prose sentences, "use:" introductions) separate
        # variant presentations of a round in critique-style documents;
        # they restart the run just like headings do. A false restart only
        # ever misses a repeat, never invents one.
        if line.endswith(":") and len(line) <= 80:
            seen.clear()
            ranges_seen.clear()
            previous.clear()
        elif line.endswith(".") and len(line) > 48:
            seen.clear()
            ranges_seen.clear()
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


def find_zero_chains(text: str) -> list[int]:
    """Return 1-based line numbers carrying a zero chain ("ch 0"/"chain 0").

    Chaining zero makes no chain to work into, so any line instructing it
    cannot be followed as written. Mirrors the main validator's phrase
    rule (batch.py "chain_zero", plus the spelled-out form) so both
    engines reject the same lines.
    """
    return [
        lineno
        for lineno, line in enumerate(text.splitlines(), start=1)
        if _ZERO_CHAIN.search(line)
    ]
