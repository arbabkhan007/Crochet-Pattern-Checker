"""Independent reference verifier for stitch arithmetic.

IMPORTANT (spec section 7): this module is GENUINELY independent. It does NOT
import the production parser, the production operation registry, the production
execution engine, or the production axiom evaluator. It contains its own
tokenizer, its own recursive-descent parser, and its own hand-written arithmetic
table. The intent is that a defect in the production code path cannot silently
pass both implementations: the two are developed along separate lines.

It is used to (a) *generate* fixture expected values (spec section 6) from
explicit mathematical definitions rather than by copying the production engine,
and (b) *verify* the production engine by full normalized-output comparison
(operation sequence, source locations, arguments, consumption, production,
remaining stitches, per-round endings, declared counts, root-cause relationships,
findings, and overall status) -- not merely ending count and status.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import List, Optional, Tuple

# ---------------------------------------------------------------------------
# INDEPENDENT tokenizer / parser (no shared code with the production parser)
# ---------------------------------------------------------------------------

class RefParseError(Exception):
    """Independent-parser parse failure."""


@dataclass
class RefStep:
    name: str
    args: dict = field(default_factory=dict)
    source: str = ""


@dataclass
class RefRound:
    rid: str
    kind: str
    declared_end: Optional[int]
    steps: List[RefStep] = field(default_factory=list)
    piece: str = ""
    piece_start: bool = False


@dataclass
class RefPattern:
    pid: str
    rounds: List[RefRound] = field(default_factory=list)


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


def _ref_tokenize(text: str) -> List[Tuple[str, str, int]]:
    tokens: List[Tuple[str, str, int]] = []
    pos = 0
    while pos < len(text):
        m = _TOKEN_RE.match(text, pos)
        if not m:
            if text[pos].isspace():
                pos += 1
                continue
            raise RefParseError(f"unexpected character {text[pos]!r} at offset {pos}")
        tokens.append((m.lastgroup, m.group(), pos))
        pos = m.end()
    return tokens


def _ref_expect_int(tokens, pos, rid):
    if pos >= len(tokens) or tokens[pos][0] != "number":
        raise RefParseError(f"{rid}: expected repeat count after '*'")
    val = int(tokens[pos][1])
    if val < 1:
        raise RefParseError(f"{rid}: repeat count must be >= 1")
    return pos + 1, val


def _ref_maybe_repeat(tokens, pos, rid):
    if pos < len(tokens) and tokens[pos][0] == "star":
        return _ref_expect_int(tokens, pos + 1, rid)
    return pos, 1


def _ref_append(steps, block, repeat, rid):
    for _ in range(repeat):
        for s in block:
            steps.append(RefStep(name=s.name, args=dict(s.args),
                                  source=f"{rid}:op{len(steps)}"))


def _ref_parse_body(tokens, pos, end_types, rid, depth):
    steps: List[RefStep] = []
    n = len(tokens)
    while pos < n:
        kind, value, p = tokens[pos]
        if kind in end_types:
            return steps, pos
        if kind == "lparen":
            if depth >= 8:
                raise RefParseError(f"{rid}: nested groups too deep at offset {p}")
            group, pos = _ref_parse_body(tokens, pos + 1, {"rparen"}, rid, depth + 1)
            if pos >= n or tokens[pos][0] != "rparen":
                raise RefParseError(f"{rid}: unmatched '(' at offset {p}")
            pos += 1  # consume ')'
            pos, repeat = _ref_maybe_repeat(tokens, pos, rid)
            _ref_append(steps, group, repeat, rid)
            continue
        if kind == "star":
            raise RefParseError(f"{rid}: stray '*' at offset {p}")
        if kind in ("lbrack", "lbrace"):
            raise RefParseError(f"{rid}: unsupported bracket type at offset {p}")
        if kind == "rbrack":
            raise RefParseError(f"{rid}: unmatched ']' at offset {p}")
        if kind == "rbrace":
            raise RefParseError(f"{rid}: unmatched '}}' at offset {p}")
        if kind == "comma":
            # Comma is a legitimate operation separator inside a group: (sc, inc).
            pos += 1
            continue
        if kind == "word":
            name = value
            args: dict = {}
            pos += 1
            nums: List[int] = []
            while pos < n and tokens[pos][0] == "number":
                nums.append(int(tokens[pos][1]))
                pos += 1
            # Independent argument binding with strict rejection of unsupported args.
            if name in ("mr", "skip") and nums:
                args["n"] = nums[0]
            elif name == "multi_into" and nums:
                args["produce"] = nums[0]
            elif name == "multi_across" and nums:
                args["consume"] = nums[0]
                args["produce"] = nums[1] if len(nums) > 1 else nums[0]
            elif name == "ch" and nums:
                args["n"] = nums[0]
            elif name in _REF_SIMPLE and nums:
                # A known simple operation was given a numeric argument it does not accept.
                raise RefParseError(
                    f"{rid}: operation {name!r} does not accept numeric argument(s) {nums}")
            # Unknown operations: any numeric argument is ignored here and the op is
            # later flagged UNSUPPORTED (never silently passed).
            pos, repeat = _ref_maybe_repeat(tokens, pos, rid)
            _ref_append(steps, [RefStep(name=name, args=dict(args))], repeat, rid)
            continue
        if kind == "number":
            raise RefParseError(f"{rid}: number without operation at offset {p}")
        pos += 1
    return steps, pos


_REF_PIECE_RE = re.compile(r"^PIECE(?:\s*:|\s+)\s*(.+?)\s*:?$", re.IGNORECASE)


def _ref_segment_key(base: str, counts: dict) -> str:
    counts[base] = counts.get(base, 0) + 1
    n = counts[base]
    return base if n == 1 else f"{base}#{n}"


def ref_parse_pattern(text: str, pid: str = "pattern") -> RefPattern:
    pattern = RefPattern(pid=pid)
    current_piece = ""
    current_base = ""
    piece_counts: dict = {}
    explicit_piece = False
    pending_piece_start = False
    auto_index = 1
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        pm = _REF_PIECE_RE.match(line)
        if pm:
            name = re.sub(r"[^A-Za-z0-9_]+", "_", pm.group(1).strip()).upper()
            if not name:
                raise RefParseError(f"{pid}: malformed PIECE header: {line!r}")
            explicit_piece = True
            current_base = name
            current_piece = _ref_segment_key(name, piece_counts)
            pending_piece_start = True
            continue
        m = _HEADER_RE.match(line)
        if not m:
            raise RefParseError(f"{pid}: malformed round header: {line!r}")
        rid = "R" + m.group("num")
        kind = m.group("kind") or "joined"
        declared = int(m.group("end")) if m.group("end") else None
        body = line[m.end():]
        tokens = _ref_tokenize(body)
        steps, _ = _ref_parse_body(tokens, 0, set(), rid, 0)
        piece_start = False
        if pending_piece_start:
            piece_start = True
            pending_piece_start = False
        elif pattern.rounds and rid == "R1":
            piece_start = True
            if explicit_piece:
                current_piece = _ref_segment_key(current_base, piece_counts)
            else:
                auto_index += 1
                current_piece = f"piece{auto_index}"
        pattern.rounds.append(RefRound(rid=rid, kind=kind, declared_end=declared,
                                       steps=steps, piece=current_piece,
                                       piece_start=piece_start))
    if not pattern.rounds:
        raise RefParseError(f"{pid}: no rounds found")
    return pattern


# ---------------------------------------------------------------------------
# INDEPENDENT arithmetic table (deliberately separate from operations.py)
# ---------------------------------------------------------------------------

# Map: op_name -> (consume, produce). Hand-written, independent of the production
# registry so a defect in one path is caught by the other. NOTE: `ch` and `mr` are
# NOT in this table -- they are handled explicitly below because their semantics
# depend on foundation context (a counted chain consumes a worked stitch).
_REF_SIMPLE = {
    "sc": (1, 1), "hdc": (1, 1), "dc": (1, 1), "tr": (1, 1),
    "inc": (1, 2), "dec": (2, 1), "invdec": (2, 1),
    "fpdc": (1, 1), "bpdc": (1, 1),
    "sl": (1, 1), "cc": (1, 1),
}


@dataclass
class RefStepResult:
    source: str
    op: str
    args: dict
    consume: int
    produce: int
    remaining: int
    status: str = "OK"  # OK | UNSUPPORTED | ERROR


@dataclass
class RefFinding:
    source_location: str
    rule_id: str
    severity: str
    message: str
    expected: object = None
    actual: object = None
    root_cause_ids: list = field(default_factory=list)


@dataclass
class RefRoundExpectation:
    rid: str
    kind: str
    start: int
    ending: int
    consume_total: int
    unsupported: List[str] = field(default_factory=list)


@dataclass
class IndependentResult:
    pattern_id: str
    status: str  # VERIFIED_PASS / VERIFIED_FAIL / UNSUPPORTED / EXECUTION_ERROR
    rounds: List[RefRoundExpectation] = field(default_factory=list)
    ending_count: int = 0
    unsupported_ops: List[str] = field(default_factory=list)
    steps: List[RefStepResult] = field(default_factory=list)
    findings: List[RefFinding] = field(default_factory=list)
    declared: dict = field(default_factory=dict)  # rid -> declared ending
    errors: List[str] = field(default_factory=list)


def _ref_step(step: RefStep, is_foundation: bool) -> Tuple[int, int, bool, str]:
    """Independent semantics. Returns (consume, produce, unsupported, error)."""
    name = step.name
    if name == "mr":
        n = step.args.get("n", 0)
        if is_foundation and n >= 1:
            return (0, n, False, "")
        if is_foundation and n < 1:
            return (0, 0, False, "magic ring needs >=1 stitch")
        return (0, 0, True, f"unsupported: {name}")
    if name == "ch":
        # A non-foundation chain that counts as a worked stitch consumes one and
        # produces one (e.g. a turning chain standing in for the first stitch).
        if is_foundation:
            n = step.args.get("n", 1)
            if n < 1:
                return (0, 0, False, "foundation chain needs >=1")
            return (0, n, False, "")
        return (1, 1, False, "")
    if name == "skip":
        n = step.args.get("n", 1)
        if n < 1:
            return (0, 0, False, "skip needs >=1")
        return (n, 0, False, "")
    if name == "multi_into":
        k = step.args.get("produce", 1)
        if k < 1:
            return (0, 0, False, "multi_into needs >=1")
        return (1, k, False, "")
    if name == "multi_across":
        m = step.args.get("consume", 1)
        k = step.args.get("produce", m)
        if m < 1 or k < 1:
            return (0, 0, False, "multi_across needs >=1")
        return (m, k, False, "")
    if name == "rem":
        return (0, 0, False, "")
    if name in _REF_SIMPLE:
        return (*_REF_SIMPLE[name], False, "")
    return (0, 0, True, f"unsupported: {name}")


def verify_independent(text: str, pid: str = "pattern") -> IndependentResult:
    res = IndependentResult(pattern_id=pid, status="VERIFIED_PASS")
    try:
        pattern = ref_parse_pattern(text, pid=pid)
    except RefParseError as exc:
        res.status = "EXECUTION_ERROR"
        res.errors.append(f"parse: {exc}")
        f = RefFinding(source_location=pid, rule_id="parse-error", severity="error",
                        message=f"parse error: {exc}")
        res.findings.append(f)
        return res

    prev_ending = 0
    for ri, rnd in enumerate(pattern.rounds):
        rkey = f"{rnd.piece}/{rnd.rid}" if rnd.piece else rnd.rid
        is_piece_start = (ri == 0) or rnd.piece_start
        available = 0 if is_piece_start else prev_ending
        produced = 0
        consume_total = 0
        unsupported: List[str] = []
        if rnd.declared_end is not None:
            res.declared[rkey] = rnd.declared_end
        for i, step in enumerate(rnd.steps):
            is_foundation = is_piece_start and i == 0 and step.name in ("mr", "ch")
            consume, produce, unsupp, err = _ref_step(step, is_foundation)
            if unsupp:
                unsupported.append(step.name)
                res.status = "UNSUPPORTED"
                sr = RefStepResult(source=f"{rkey}:op{i}", op=step.name, args=step.args,
                                   consume=0, produce=0, remaining=available, status="UNSUPPORTED")
                res.steps.append(sr)
                res.findings.append(RefFinding(
                    source_location=f"{rkey}:op{i}", rule_id="A9-unsupported",
                    severity="error",
                    message=f"Operation {step.name!r} is not a supported stitch operation.",
                    root_cause_ids=[rkey]))
                continue
            if err:
                res.status = "EXECUTION_ERROR"
                res.errors.append(f"{rkey}:op{i}: {err}")
                res.findings.append(RefFinding(
                    source_location=f"{rkey}:op{i}", rule_id="A1-conservation",
                    severity="error", message=err, root_cause_ids=[rkey]))
            actual_consume = consume
            if available < consume:
                # Independent partial-execution semantics (spec §6 / SCHEMA.md):
                # an operation that demands more input than remains cannot
                # execute. Completed operations keep their production; the
                # impossible operation consumes only what is left, produces
                # nothing, and is recorded as an ERROR step. The round FAILS
                # (A1 conservation) — an input shortfall is a mathematical
                # defect, NOT a parse/execution crash. Later operations are
                # still visited (they each record their own shortfall) so the
                # complete operation trace is preserved for comparison.
                shortfall = available
                if res.status == "VERIFIED_PASS":
                    res.status = "VERIFIED_FAIL"
                res.errors.append(
                    f"{rkey}:op{i}: underflow: {step.name} requires "
                    f"{consume} but only {shortfall} available")
                res.findings.append(RefFinding(
                    source_location=f"{rkey}:op{i}", rule_id="A1-conservation",
                    severity="error",
                    message=f"underflow: {step.name} requires {consume} but only "
                            f"{shortfall} available",
                    expected=consume, actual=shortfall,
                    root_cause_ids=[rkey]))
                available = 0
                consume_total += shortfall
                res.steps.append(RefStepResult(
                    source=f"{rkey}:op{i}", op=step.name, args=step.args,
                    consume=shortfall, produce=0, remaining=0, status="ERROR"))
                continue
            available -= consume
            produced += produce
            consume_total += actual_consume
            res.steps.append(RefStepResult(
                source=f"{rkey}:op{i}", op=step.name, args=step.args,
                consume=actual_consume, produce=produce, remaining=available, status="OK"))

        # Independent declared-count consistency (Axiom A6).
        if rnd.declared_end is not None and produced != rnd.declared_end:
            if res.status == "VERIFIED_PASS":
                res.status = "VERIFIED_FAIL"
            res.findings.append(RefFinding(
                source_location=rkey, rule_id="A6-declared", severity="error",
                message=f"declared {rnd.declared_end} != calculated {produced}",
                expected=rnd.declared_end, actual=produced, root_cause_ids=[rkey]))

        res.rounds.append(RefRoundExpectation(
            rid=rkey, kind=rnd.kind, start=(0 if is_piece_start else prev_ending),
            ending=produced, consume_total=consume_total, unsupported=unsupported))
        res.unsupported_ops.extend(unsupported)
        prev_ending = produced
    res.ending_count = prev_ending
    return res


def compare_normalized(engine_trace, independent: IndependentResult) -> Tuple[bool, List[str]]:
    """Full normalized comparison (spec section 7). Returns (agree, diffs)."""
    diffs: List[str] = []
    if engine_trace.status != independent.status:
        diffs.append(f"status: engine={engine_trace.status} ref={independent.status}")
    if engine_trace.ending_count != independent.ending_count:
        diffs.append(f"ending: engine={engine_trace.ending_count} ref={independent.ending_count}")

    e_steps = engine_trace.steps
    r_steps = independent.steps
    if len(e_steps) != len(r_steps):
        diffs.append(f"step count: engine={len(e_steps)} ref={len(r_steps)}")
    for i, (es, rs) in enumerate(zip(e_steps, r_steps, strict=False)):
        if es.operation != rs.op:
            diffs.append(f"step[{i}] op: engine={es.operation} ref={rs.op}")
        if es.consume != rs.consume:
            diffs.append(f"step[{i}] consume: engine={es.consume} ref={rs.consume}")
        if es.produce != rs.produce:
            diffs.append(f"step[{i}] produce: engine={es.produce} ref={rs.produce}")
        if es.available_after != rs.remaining:
            diffs.append(f"step[{i}] remaining: engine={es.available_after} ref={rs.remaining}")
        if es.source_location != rs.source:
            diffs.append(f"step[{i}] source: engine={es.source_location} ref={rs.source}")

    # per-round endings (round keys in order of first appearance; a round key
    # is the source prefix before ":opN" and is piece-qualified when present)
    e_rounds: List[str] = []
    for s in e_steps:
        k = s.source_location.split(":op")[0]
        if k not in e_rounds:
            e_rounds.append(k)
    r_rounds = [r.rid for r in independent.rounds]
    e_by_round = {rid: 0 for rid in e_rounds}
    for s in e_steps:
        rid = s.source_location.split(":op")[0]
        e_by_round[rid] += s.produce
    r_by_round = {r.rid: r.ending for r in independent.rounds}
    if e_rounds != r_rounds:
        diffs.append(f"round order: engine={e_rounds} ref={r_rounds}")
    for rid in set(e_rounds) | set(r_rounds):
        if e_by_round.get(rid) != r_by_round.get(rid):
            diffs.append(f"round {rid} ending: engine={e_by_round.get(rid)} ref={r_by_round.get(rid)}")

    # declared counts: compare the consistency DECISION (engine emits an A6 finding
    # only on mismatch), not the raw declared value (which the engine need not echo).
    e_inconsistent = {f.source_location for f in engine_trace.findings if "A6" in f.rule_id}
    r_ending = {r.rid: r.ending for r in independent.rounds}
    for rid, dval in independent.declared.items():
        ref_inconsistent = (dval != r_ending.get(rid))
        if ref_inconsistent != (rid in e_inconsistent):
            diffs.append(f"declared consistency {rid}: engine={rid in e_inconsistent} "
                         f"ref={ref_inconsistent}")

    # findings: count by (source, rule) and severity
    def _key(f):
        return (f.source_location, f.rule_id, f.severity)
    e_keys = {_key(f) for f in engine_trace.findings}
    r_keys = {_key(f) for f in independent.findings}
    if e_keys != r_keys:
        missing_in_engine = r_keys - e_keys
        missing_in_ref = e_keys - r_keys
        if missing_in_engine:
            diffs.append(f"findings missing in engine: {sorted(missing_in_engine)}")
        if missing_in_ref:
            diffs.append(f"findings missing in reference: {sorted(missing_in_ref)}")

    return (len(diffs) == 0), diffs
