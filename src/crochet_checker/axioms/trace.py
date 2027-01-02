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
_CONTEXT_TARGETS = (
    "each_stitch_around",
    "each_stitch_across",
    "each_chain",
    "remaining",
)

_HOOK_ORDINAL_WORDS = {
    "first": 1,
    "second": 2,
    "third": 3,
    "fourth": 4,
    "fifth": 5,
    "sixth": 6,
    "seventh": 7,
    "eighth": 8,
    "ninth": 9,
    "tenth": 10,
    "eleventh": 11,
    "twelfth": 12,
}


def _hook_skip(source: str) -> int:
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
        return _HOOK_ORDINAL_WORDS[match.group(1).lower()] - 1
    return 0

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


def _op_cons(op) -> int:
    """Stitches one operation consumes; a next_multi group consumes 1."""
    if getattr(op, "into_stitch", None) == "next_multi":
        return 1 if (getattr(op, "count", 1) or 0) > 0 else 0
    return (getattr(op, "count", 1) or 1) * STITCH_CONSUMPTION.get(
        getattr(op, "stitch_type", None), 1
    )


def _op_prod(op) -> int:
    """Stitches one operation produces; a next_multi group produces count."""
    if getattr(op, "into_stitch", None) == "next_multi":
        return max(getattr(op, "count", 0) or 0, 0)
    return (getattr(op, "count", 1) or 1) * STITCH_PRODUCTION.get(
        getattr(op, "stitch_type", None), 1
    )


def _count_ops(
    instructions: Iterable, prev: int | None = None, foundation_context: bool = False
) -> tuple[int, int]:
    """Count increase / decrease operations, expanding repeat blocks."""
    inc = dec = 0
    remaining = 0 if prev is None else prev
    for inst in instructions:
        if _inst_is_prose(inst, foundation_context):
            continue
        if getattr(inst, "is_repeat_block", False) and getattr(inst, "repeat_unit", None):
            ops = inst.repeat_unit
            rep = getattr(inst, "repeat_count", None)
            if rep is None:
                # Around-repeat: reps tile the stitches still available.
                unit_cons = sum(_op_cons(op) for op in ops)
                rep = (remaining // unit_cons) if unit_cons and remaining else 0
            remaining -= rep * sum(_op_cons(op) for op in ops)
        else:
            ops = getattr(inst, "operations", []) or []
            rep = 1
            remaining -= sum(
                _op_cons(op)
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


def _expand(instructions: Iterable, prev: int | None, foundation_context: bool = False) -> tuple[int, int]:
    """Expand a step's instructions into (produced, consumed).

    Mirrors the production/consumption logic used by the rest of the checker so
    the axiom engine agrees with the deterministic validator's counts.
    """
    remaining = 0 if prev is None else prev
    produced = 0
    consumed = 0
    for inst in instructions:
        if _inst_is_prose(inst, foundation_context):
            continue
        _src = str(getattr(inst, "source_text", "") or "")
        _ord = _ordinal_range(_src)
        if _ord is not None and not getattr(inst, "is_repeat_block", False):
            _token, _skip_n, _work_n = _ord
            _cons, _prod = _ORDINAL_CP[_token]
            _present = any(
                _stitch_value(o) == _token or _ORDINAL_CP.get(_token) is not None
                and _stitch_value(o) in ("single_crochet", "half_double_crochet",
                                         "double_crochet", "treble_crochet",
                                         "increase", "decrease")
                and _token in ("sc", "hdc", "dc", "tr", "dtr", "inc", "dec", "invdec")
                and _stitch_value(o) == {"sc": "single_crochet", "hdc": "half_double_crochet",
                                         "dc": "double_crochet", "tr": "treble_crochet",
                                         "dtr": "treble_crochet", "inc": "increase",
                                         "dec": "decrease", "invdec": "decrease"}[_token]
                for o in (getattr(inst, "operations", []) or []))
            if not _present:
                # "sc in 2nd ch and next 5 ch, ch 1, turn": the parser keeps
                # only the turning chain; synthesise the worked range and
                # the chains skipped to the ordinal target.
                produced += _work_n * _prod
                consumed += _work_n * _cons + _skip_n
                remaining -= _work_n * _cons + _skip_n
                continue
        _turning = bool(_TURNING_CHAIN_RE.search(_src))
        if getattr(inst, "is_repeat_block", False) and getattr(inst, "repeat_unit", None):
            rep = getattr(inst, "repeat_count", None)
            if rep is None:
                # '(unit) around': tile the stitches still available here.
                unit_cons = sum(_op_cons(op) for op in inst.repeat_unit)
                rep = (remaining // unit_cons) if unit_cons and remaining else 0
                for op in inst.repeat_unit:
                    produced += _op_prod(op) * rep
                consumed += rep * unit_cons
                remaining -= rep * unit_cons
                continue
            for op in inst.repeat_unit:
                produced += _op_prod(op) * rep
                consumed += _op_cons(op) * rep
                if getattr(op, "into_stitch", None) in _CONTEXT_TARGETS:
                    remaining = 0
            continue
        for op in getattr(inst, "operations", []) or []:
            st = getattr(op, "stitch_type", None)
            if _turning and _stitch_value(op) in ("chain", "turning_chain"):
                continue
            target = getattr(op, "into_stitch", None)
            count = op.count or 1
            if target == "foundation":
                # Working into the foundation (magic ring / cast-on): the stitches
                # made here are the new count; they consume no previous base loop.
                produced += count
                remaining = count
                continue
            if target == "foundation_chain":
                # The chain establishes the working sites for following
                # each-chain stitches ("ch 36, sc in each ch across"),
                # minus any chains skipped to an ordinal starting point
                # ("sc in 2nd ch from hook" leaves 19 of 20 chains).
                remaining = max(count - _hook_skip(_src), 0)
                continue
            if target in _FOUNDATION_TARGETS:
                continue
            if target in _CONTEXT_TARGETS:
                per = STITCH_PRODUCTION.get(st, 1)
                produced += (remaining or 0) * per
                consumed += remaining or 0
                remaining = 0
                continue
            produced += _op_prod(op)
            _c = _op_cons(op)
            consumed += _c
            remaining -= _c
    return produced, consumed


def _piece_steps(items: list, is_round: bool, construction: str) -> list[TraceStep]:
    steps: list[TraceStep] = []
    prev: int | None = None
    for i, item in enumerate(items):
        produced, consumed = _expand(item.instructions, prev, foundation_context=(i == 0))
        inc, dec = _count_ops(item.instructions, prev, foundation_context=(i == 0))
        stated = _parse_stated(getattr(item, "source_text", "") or "")
        is_foundation = i == 0
        if is_foundation:
            _fsrc = getattr(item, "source_text", "") or ""
            if "foundation" in _fsrc.lower():
                _fm = re.search(r"ch\s+(\d+)", _fsrc, re.IGNORECASE)
                if _fm:
                    produced = int(_fm.group(1))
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
                source_text=((getattr(item, "source_text", "") or "") + " " + " ".join(
                    str(getattr(_si, "source_text", "") or "")
                    for _si in (getattr(item, "instructions", []) or []))).strip(),
            )
        )
        prev = count
    return steps



# --- NS-style markdown handling (mirrors verification.engine translator) ---
_ORDINAL_RANGE_RE = re.compile(
    r"\b(sc|hdc|dc|tr|dtr|inc|dec|invdec)\s+in\s+"
    r"(?:(\d+)\s*(?:st|nd|rd|th)|"
    r"(first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth|eleventh|twelfth))"
    r"\s+(?:ch|chain)\s+and\s+next\s+(\d+)\s+(?:ch|chain)\b",
    re.IGNORECASE)
_ORDINAL_WORDS = {
    "first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5,
    "sixth": 6, "seventh": 7, "eighth": 8, "ninth": 9, "tenth": 10,
    "eleventh": 11, "twelfth": 12,
}
_ORDINAL_CP = {
    "sc": (1, 1), "hdc": (1, 1), "dc": (1, 1), "tr": (1, 1), "dtr": (1, 1),
    "inc": (1, 2), "dec": (2, 1), "invdec": (2, 1),
}
_FOUNDATION_TABLE_RE = re.compile(r"foundation\s*(?:\||:|-)\s*ch\s+(\d+)", re.IGNORECASE)
_EACH_RE = re.compile(
    r"\beach\s+(?:st|ch|stitch|chain)\b.{0,40}\b(?:around|across)\b", re.IGNORECASE)
_INST_START_RE = re.compile(
    r"^(?:\[|\(|\*|\||\d+\s*(?:sc|hdc|dc|tr|dtr|inc|dec|invdec|ch|sl|cc)\b"
    r"|(?:sc|hdc|dc|tr|dtr|inc|dec|invdec|sl|ch|cc|mr|fpdc|bpdc|skip|repeat|rep|work|turn|change)\b)",
    re.IGNORECASE)
_STATED_AT_END_RE = re.compile(r"\(\s*\d+\s*(?:sts?|stitches?)?\s*\)\s*\.?$")
_SENTENCE_BOUNDARY_RE = re.compile(r"\.\s+[A-Z]")
_TURNING_CHAIN_RE = re.compile(r",\s*ch\s+\d+\s*,\s*turn\b", re.IGNORECASE)


def _stitch_value(op) -> str:
    return str(getattr(getattr(op, "stitch_type", None), "value", "") or "")


def _ordinal_range(src: str):
    match = _ORDINAL_RANGE_RE.search(src or "")
    if not match:
        return None
    token = match.group(1).lower()
    if match.group(2):
        skip = max(0, int(match.group(2)) - 1)
    else:
        skip = max(0, _ORDINAL_WORDS[match.group(3).lower()] - 1)
    return (token, skip, 1 + int(match.group(4)))


def _inst_is_prose(inst, foundation_context: bool = False) -> bool:
    """Prose lines absorbed into a round item (finishing notes, fit checks).
    Mirrors verification.engine._inst_is_prose so both engines count the
    same stitches."""
    src = str(getattr(inst, "source_text", "") or "").strip()
    if not src:
        return True
    ops = list(getattr(inst, "operations", []) or [])
    if foundation_context and any(
            _stitch_value(o) == "magic_ring"
            or (_stitch_value(o) == "chain" and int(getattr(o, "count", 0) or 0) >= 2)
            for o in ops):
        return False
    if not foundation_context and _SENTENCE_BOUNDARY_RE.search(src):
        return True
    if getattr(inst, "stated_stitch_count", None) is not None:
        return False
    if _INST_START_RE.match(src) or _EACH_RE.search(src):
        return False
    if _STATED_AT_END_RE.search(src):
        return False
    return True


def _is_foundation_item(item) -> bool:
    src0 = str(getattr(item, "source_text", "") or "").lstrip(" #|*`")
    if src0.lower().startswith("foundation"):
        return True
    insts = list(getattr(item, "instructions", []) or [])
    if not insts:
        return False
    if _FOUNDATION_TABLE_RE.search(str(getattr(insts[0], "source_text", "") or "")):
        return True
    return any(_stitch_value(o) == "magic_ring"
               for o in (getattr(insts[0], "operations", []) or []))


def _split_absorbed_foundation(items):
    """Split a following sub-piece's absorbed "| Foundation | ch N |"
    instruction out of the previous item (mirrors the translator)."""
    from types import SimpleNamespace

    out = []
    for item in items:
        insts = list(getattr(item, "instructions", []) or [])
        cut = None
        for k, inst in enumerate(insts):
            if k > 0 and _FOUNDATION_TABLE_RE.search(
                    str(getattr(inst, "source_text", "") or "")):
                cut = k
                break
        if cut is None:
            out.append(item)
            continue
        head = SimpleNamespace(
            round_number=getattr(item, "round_number", None),
            row_number=getattr(item, "row_number", None),
            instructions=insts[:cut],
            expected_ending_stitch_count=getattr(item, "expected_ending_stitch_count", None),
            source_text=getattr(item, "source_text", ""))
        finst = insts[cut]
        found = SimpleNamespace(
            round_number=1,
            row_number=1,
            instructions=[finst],
            expected_ending_stitch_count=None,
            source_text=str(getattr(finst, "source_text", "") or ""))
        out.append(head)
        out.append(found)
        out.extend(insts[cut + 1:])
    return out


def _piece_is_executable(piece) -> bool:
    """Mirror of verification.engine._segment_is_executable: front-matter
    prose sections and prose-only attachment pieces are not executable
    pattern pieces and must not enter the trace."""
    items = list(getattr(piece, "rounds", None) or []) + list(getattr(piece, "rows", None) or [])
    if not items:
        return False
    first = items[0]
    num = getattr(first, "round_number", None)
    if num is None:
        num = getattr(first, "row_number", None)
    if isinstance(num, int) and num != 1 and len(items) >= 2:
        return True
    src0 = str(getattr(first, "source_text", "") or "")
    if re.match(r"^\s*\d+\.\s+[A-Z]", src0):
        return False
    if "foundation" in src0.lower():
        return True
    has_mr = has_chain2 = has_stated = False
    for inst in getattr(first, "instructions", []) or []:
        if getattr(inst, "stated_stitch_count", None) is not None:
            has_stated = True
        for op in getattr(inst, "operations", []) or []:
            value = _stitch_value(op)
            if value == "magic_ring":
                has_mr = True
            elif value == "chain" and int(getattr(op, "count", 0) or 0) >= 2:
                has_chain2 = True
    if has_chain2:
        return True
    has_marker = bool(re.match(r"^\s*#*\s*(?:round|row|rnd)\s*1\b", src0, re.IGNORECASE))
    return bool((has_marker and has_stated) or (has_mr and (has_marker or has_stated)))


def _segment_items(items, is_round: bool):
    """Split a piece's items at numbering restarts / foundation items so
    each sub-piece traces from its own foundation."""
    segments: list[list] = []
    current: list = []
    prev_num = None
    for idx, item in enumerate(items):
        num = (getattr(item, "round_number", None) if is_round
               else getattr(item, "row_number", None))
        if num is None:
            num = getattr(item, "round_number", None) or getattr(item, "row_number", None)
        restart = idx > 0 and current and prev_num is not None and (
            _is_foundation_item(item) or (num == 1 and prev_num > 1))
        if restart:
            segments.append(current)
            current = []
        current.append(item)
        prev_num = num
    if current:
        segments.append(current)
    return segments


def build_trace(pattern, craft: str = "crochet") -> PatternTrace:
    """Construct a :class:`PatternTrace` from a parsed ``Pattern`` object."""
    pieces: list[PieceTrace] = []
    raw_pieces = getattr(pattern, "pieces", None)
    if raw_pieces:
        for piece in raw_pieces:
            if not _piece_is_executable(piece):
                continue
            items = _split_absorbed_foundation(list(piece.rounds or piece.rows))
            if not items:
                continue
            for seg_i, seg_items in enumerate(_segment_items(items, bool(piece.rounds))):
                if not seg_items:
                    continue
                steps = _piece_steps(seg_items, bool(piece.rounds), "")
                base_name = getattr(piece, "name", "piece")
                name = base_name if seg_i == 0 else f"{base_name} (part {seg_i + 1})"
                pieces.append(PieceTrace(name=name, construction="", steps=steps))
    else:
        items = pattern.rounds or pattern.rows
        if items:
            steps = _piece_steps(items, bool(pattern.rounds), getattr(pattern, "construction", ""))
            pieces.append(PieceTrace(name="main", construction=getattr(pattern, "construction", ""), steps=steps))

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
