"""Deterministic parser for the engine-consistency pattern DSL.

The DSL is intentionally small and fully specified so parsing is reproducible
and environment-independent (spec A10). It supports the constructions required
by section 4: repeats, nested repeats, parenthesized/bracketed groups,
remaining-stitch assertions, skip instructions, magic rings, multi-stitch
clusters, post stitches, color changes, and round-kind markers.

The parser never silently discards operations (Axiom A4) and never treats an
unknown token as valid: unknown tokens raise ParseError, which the engine
reports as an EXECUTION_ERROR / UNSUPPORTED rather than a false success.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from .operations import is_supported as _op_supported


class ParseError(Exception):
    pass


# Resource limits (audit C1): repeats are expanded eagerly into Step lists,
# so counts are capped before any expansion happens. Legitimate patterns
# stay orders of magnitude below these bounds; exceeding them is a clear
# parse error, never an unbounded allocation.
MAX_REPEAT_COUNT = 10_000
MAX_EXPANDED_STEPS = 100_000


def _limit_error(message: str) -> ParseError:
    err = ParseError(message)
    err.is_resource_limit = True
    return err


@dataclass
class Step:
    name: str
    args: dict = field(default_factory=dict)
    source: str = ""


@dataclass
class Round:
    rid: str
    kind: str  # joined | spiral | short_row
    declared_end: int | None
    steps: list[Step] = field(default_factory=list)
    # Multipiece support: `piece` is the unique segment key ("" for the
    # implicit single piece, preserving legacy source locations), and
    # `piece_start` marks the first round of a piece, where stitch state
    # resets and a foundation operation (mr/ch) establishes a new working set.
    piece: str = ""
    piece_start: bool = False


@dataclass
class Pattern:
    pid: str
    rounds: list[Round] = field(default_factory=list)
    # Original written text when built from natural language, so engine
    # checks that scan written lines (e.g. repeated headers) can run.
    # Empty for canonical DSL patterns, whose headers the DSL parser owns.
    source_text: str = ""


_TOKEN_RE = re.compile(
    r"""
    (?P<lparen>\()
    |(?P<rparen>\))
    |(?P<lbrack>\[)
    |(?P<rbrack>\])
    |(?P<lbrace>\{)
    |(?P<rbrace>\})
    |(?P<star>\*)
    |(?P<comma>,)
    |(?P<number>\d+)
    |(?P<word>[A-Za-z][A-Za-z0-9_]*)
    """,
    re.VERBOSE,
)

_HEADER_RE = re.compile(
    r"^R(?P<num>\d+)(?:\[(?P<kind>joined|spiral|short_row)\])?"
    r"(?:\s+end=(?P<end>\d+))?\s*:"
)


def _tokenize(text: str):
    pos = 0
    tokens = []
    while pos < len(text):
        m = _TOKEN_RE.match(text, pos)
        if not m:
            if text[pos].isspace():
                pos += 1
                continue
            raise ParseError(f"unexpected character {text[pos]!r} at offset {pos}")
        kind = m.lastgroup
        value = m.group()
        tokens.append((kind, value, pos))
        pos = m.end()
    return tokens


def _maybe_repeat(tokens, pos, round_id):
    """If the next token is '*', consume it and return (new_pos, repeat_count)."""
    if pos < len(tokens) and tokens[pos][0] == "star":
        return _expect_int(tokens, pos + 1, round_id)
    return pos, 1


def _append_block(steps, block, repeat):
    """Append `block` (a list of Steps) `repeat` times with fresh source locations."""
    where = block[0].source if block else "pattern"
    if repeat > MAX_REPEAT_COUNT:
        raise _limit_error(
            f"{where}: repeat count {repeat} exceeds maximum {MAX_REPEAT_COUNT}"
        )
    if len(steps) + len(block) * repeat > MAX_EXPANDED_STEPS:
        raise _limit_error(
            f"{where}: repeat expansion would exceed maximum "
            f"{MAX_EXPANDED_STEPS} steps in one round"
        )
    for _ in range(repeat):
        for s in block:
            steps.append(Step(name=s.name, args=dict(s.args), source=f"{s.source}"))


def _parse_body(tokens, pos, end_types, round_id, op_index):
    """Parse a sequence of items until one of end_types is encountered.

    Returns (steps, new_pos). Repeats and groups are expanded eagerly (Axiom A4:
    no operation is silently discarded at repeat/group boundaries). A trailing
    '*N' repeats either a single operation or a parenthesized group.
    """
    steps: list[Step] = []
    n = len(tokens)
    while pos < n:
        kind, value, p = tokens[pos]
        if kind in end_types:
            return steps, pos
        if kind == "lparen":
            group, pos = _parse_body(tokens, pos + 1, {"rparen"}, round_id, len(steps))
            # `pos` now points at the closing ')' if the group was closed, or at EOF if
            # it was never closed. An unmatched '(' is a genuine syntax error.
            if pos >= n or tokens[pos][0] != "rparen":
                raise ParseError(f"{round_id}: unmatched '(' at offset {p}")
            pos += 1  # consume the closing ')'
            pos, repeat = _maybe_repeat(tokens, pos, round_id)
            _append_block(steps, group, repeat)
            continue
        if kind == "star":
            raise ParseError(f"{round_id}: stray '*' at offset {p}")
        if kind in ("lbrack", "lbrace"):
            raise ParseError(f"{round_id}: unsupported bracket type at offset {p}")
        if kind == "word":
            name = value
            args: dict = {}
            pos += 1
            # numeric args (e.g. mr 6, skip 2, multi_into 3, multi_across 3 5)
            nums: list[int] = []
            while pos < n and tokens[pos][0] == "number":
                nums.append(int(tokens[pos][1]))
                pos += 1
            if name == "mr" and not nums:
                # A magic ring without a stitch count is malformed. An empty
                # operation would otherwise execute as produce=0 and could
                # become a false VERIFIED_PASS (axiom A9/A11: incomplete parse
                # must never produce unconditional success).
                raise ParseError(
                    f"{round_id}: 'mr' requires a stitch count (e.g. 'mr 6') "
                    f"at offset {p}")
            if name in ("mr", "skip") and nums:
                args["n"] = nums[0]
            elif name == "multi_into" and nums:
                args["produce"] = nums[0]
            elif name == "multi_across" and nums:
                args["consume"] = nums[0]
                args["produce"] = nums[1] if len(nums) > 1 else nums[0]
            elif name == "ch" and nums:
                args["n"] = nums[0]
            elif _op_supported(name) and nums:
                # A known operation that does not accept a numeric argument was given one.
                raise ParseError(
                    f"{round_id}: operation {name!r} does not accept numeric argument(s) {nums}")
            # Unknown operations: numeric arguments are ignored here and the op is later
            # flagged UNSUPPORTED; it is never silently passed.
            pos, repeat = _maybe_repeat(tokens, pos, round_id)
            _append_block(steps, [Step(name=name, args=dict(args), source=f"{round_id}:op{len(steps)}")], repeat)
            continue
        if kind == "number":
            raise ParseError(f"{round_id}: number without operation at offset {p}")
        if kind == "rparen":
            # Only end the current group if we are inside one; an unmatched ')' is a
            # genuine syntax error and must not be silently discarded.
            if "rparen" in end_types:
                return steps, pos
            raise ParseError(f"{round_id}: unmatched ')' at offset {p}")
        if kind in ("rbrack", "rbrace"):
            raise ParseError(f"{round_id}: unmatched {value!r} at offset {p}")
        if kind == "comma":
            # Comma is a legitimate operation separator inside a group: (sc, inc).
            pos += 1
            continue
        pos += 1
    return steps, pos


def _expect_int(tokens, pos, round_id):
    if pos >= len(tokens) or tokens[pos][0] != "number":
        raise ParseError(f"{round_id}: expected repeat count after '*'")
    val = int(tokens[pos][1])
    if val < 1:
        raise ParseError(f"{round_id}: repeat count must be >= 1")
    return pos + 1, val


_PIECE_RE = re.compile(r"^PIECE(?:\s*:|\s+)\s*(.+?)\s*:?$", re.IGNORECASE)


def _piece_segment_key(base: str, counts: dict) -> str:
    """Unique key for one piece segment; repeated names get a #n suffix."""
    counts[base] = counts.get(base, 0) + 1
    n = counts[base]
    return base if n == 1 else f"{base}#{n}"


def parse_pattern(text: str, pid: str = "pattern") -> Pattern:
    pattern = Pattern(pid=pid)
    current_piece = ""
    current_base = ""
    piece_counts: dict = {}
    explicit_piece = False
    pending_piece_start = False
    auto_index = 1
    total_steps = 0
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        pm = _PIECE_RE.match(line)
        if pm:
            name = re.sub(r"[^A-Za-z0-9_]+", "_", pm.group(1).strip()).upper()
            if not name:
                raise ParseError(f"{pid}: malformed PIECE header: {line!r}")
            explicit_piece = True
            current_base = name
            current_piece = _piece_segment_key(name, piece_counts)
            pending_piece_start = True
            continue
        m = _HEADER_RE.match(line)
        if not m:
            raise ParseError(f"{pid}: malformed round header: {line!r}")
        rid = "R" + m.group("num")
        kind = m.group("kind") or "joined"
        declared = int(m.group("end")) if m.group("end") else None
        body = line[m.end():]
        tokens = _tokenize(body)
        steps, _ = _parse_body(tokens, 0, set(), rid, 0)
        total_steps += len(steps)
        if total_steps > MAX_EXPANDED_STEPS:
            raise _limit_error(
                f"{pid}: pattern expands to more than {MAX_EXPANDED_STEPS} steps"
            )
        piece_start = False
        if pending_piece_start:
            piece_start = True
            pending_piece_start = False
        elif pattern.rounds and rid == "R1":
            # A later R1 restarts stitch state: it begins a new piece segment
            # (concatenated multipiece DSL without explicit PIECE headers).
            piece_start = True
            if explicit_piece:
                current_piece = _piece_segment_key(current_base, piece_counts)
            else:
                auto_index += 1
                current_piece = f"piece{auto_index}"
        pattern.rounds.append(Round(rid=rid, kind=kind, declared_end=declared,
                                    steps=steps, piece=current_piece,
                                    piece_start=piece_start))
    if not pattern.rounds:
        raise ParseError(f"{pid}: no rounds found")
    return pattern
