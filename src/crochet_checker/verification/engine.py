"""Canonical deterministic stitch-count engine.

This is the SINGLE authoritative execution model for deterministic stitch-count
validation (spec section 3). It consumes a parsed :class:`Pattern`, executes the
authoritative operation semantics from :mod:`operations`, propagates counts
round-to-round using the *actual* ending count (never a declared count after a
mismatch -- Axiom A7), records a fully traceable step trace, evaluates the
executable axioms A1-A12, and emits machine findings with root-cause identifiers.

Legacy/other engines in the repository may remain as compatibility adapters but
must not independently determine production stitch-count verdicts; this module is
the authority. Production entry points that are not yet wired to it are reported
explicitly as unverified (never claimed unified).
"""

from __future__ import annotations

import re

from .models import (
    ENGINE_VERSION,
    AxiomResult,
    AxiomStatus,
    EngineTrace,
    Finding,
    Status,
    TraceStep,
)
from .operations import get_operation
from .parser import MAX_EXPANDED_STEPS, ParseError, Pattern, Round, Step, parse_pattern


# Operations that, at the very start of round 1, establish the working set
# (a magic ring or foundation chain) rather than consuming it.
_FOUNDATION_OPS = {"mr", "ch"}


class EngineError(Exception):
    """Raised only for irrecoverable engine faults (never masked as success)."""


def _step_semantics(step: Step, is_foundation: bool):
    """Return (consume, produce, unsupported, error_msg) for a step."""
    spec = get_operation(step.name)
    if spec is None:
        return (0, 0, True, f"unsupported operation: {step.name!r}")
    if is_foundation:
        if step.name == "mr":
            n = step.args.get("n", 0)
            if n < 1:
                return (0, 0, False, "magic ring must produce >= 1 stitch")
            return (0, n, False, "")
        if step.name == "ch":
            n = step.args.get("n", 1)
            if n < 1:
                return (0, 0, False, "foundation chain must produce >= 1 stitch")
            return (0, n, False, "")
    if step.name == "skip":
        n = step.args.get("n", 1)
        if n < 1:
            return (0, 0, False, "skip must skip a positive number of stitches")
        return (n, 0, False, "")
    if step.name == "ch":
        if is_foundation:
            n = step.args.get("n", 1)
            if n < 1:
                return (0, 0, False, "foundation chain must produce >= 1 stitch")
            return (0, n, False, "")
        # A non-foundation chain stitch counts as a worked stitch: consumes one,
        # produces one (e.g. a turning chain that counts as the first stitch).
        return (1, 1, False, "")
    if step.name == "multi_into":
        k = step.args.get("produce", 1)
        if k < 1:
            return (0, 0, False, "multi_into must produce >= 1 stitch")
        return (1, k, False, "")
    if step.name == "multi_across":
        m = step.args.get("consume", 1)
        k = step.args.get("produce", m)
        if m < 1 or k < 1:
            return (0, 0, False, "multi_across requires consume>=1 and produce>=1")
        return (m, k, False, "")
    if step.name == "rem":
        # assertion only; consume/produce are resolved by the caller
        return (0, 0, False, "")
    return (spec.consume, spec.produce, False, "")


def _round_key(rnd) -> str:
    """Unique per-round identity: piece-qualified for multipiece patterns,
    the bare rid for the implicit single piece (legacy-compatible)."""
    piece = getattr(rnd, "piece", "") or ""
    return f"{piece}/{rnd.rid}" if piece else rnd.rid


def execute_pattern(pattern: Pattern, engine_version: str = ENGINE_VERSION) -> EngineTrace:
    findings: list[Finding] = []
    all_steps: list[TraceStep] = []
    round_summaries: list[dict] = []
    prev_ending = 0
    fid = 0
    deficient: set = set()  # round keys that have produced an error finding (root-cause sources)

    for ri, rnd in enumerate(pattern.rounds):
        rkey = _round_key(rnd)
        # Stitch state resets at every piece boundary: a new piece starts with
        # an empty working set and its own foundation round, never inheriting
        # the previous piece's ending count.
        is_piece_start = (ri == 0) or bool(getattr(rnd, "piece_start", False))
        available = 0 if is_piece_start else prev_ending
        start_available = available
        produced = 0
        round_steps: list[TraceStep] = []
        parsed_count = len(rnd.steps)
        consume_total = 0
        underflow = False
        unsupported_in_round = False

        for i, step in enumerate(rnd.steps):
            is_foundation = is_piece_start and i == 0 and step.name in _FOUNDATION_OPS
            consume, produce, unsupported, err = _step_semantics(step, is_foundation)
            source = f"{rkey}:op{i}"
            status = "OK"

            if unsupported:
                unsupported_in_round = True
                status = "UNSUPPORTED"
                fid += 1
                deficient.add(rkey)
                findings.append(Finding(
                    finding_id=f"F{fid:03d}", source_location=source, rule_id="A9-unsupported",
                    severity="error",
                    message=f"Operation {step.name!r} is not a supported stitch operation; "
                            f"validation must not pass it silently.",
                    expected="UNSUPPORTED", actual="UNSUPPORTED",
                    root_cause_ids=[rkey],
                ))
                ts = TraceStep(index=len(all_steps), source_location=source, operation=step.name,
                               consume=0, produce=0, net=0,
                               available_before=available, available_after=available,
                               status="UNSUPPORTED", root_cause_ids=[rkey])
                round_steps.append(ts)
                all_steps.append(ts)
                continue

            if step.name == "rem":
                n = step.args.get("n", 0)
                if available != n:
                    underflow = True
                    fid += 1
                    findings.append(Finding(
                        finding_id=f"F{fid:03d}", source_location=source, rule_id="A5-remaining",
                        severity="error",
                        message=f"Remaining-stitch assertion failed: available={available}, declared remaining={n}.",
                        expected=n, actual=available, root_cause_ids=[rkey],
                    ))
                    deficient.add(rkey)
                    status = "ERROR"
                ts = TraceStep(index=len(all_steps), source_location=source, operation="rem",
                               consume=0, produce=0, net=0,
                               available_before=available, available_after=available,
                               status=status, root_cause_ids=[rkey])
                round_steps.append(ts)
                all_steps.append(ts)
                continue

            # Execution-failure guard (Axiom A11): never silently proceed past underflow.
            actual_consume = consume
            actual_produce = produce
            if available < consume:
                underflow = True
                actual_consume = available
                actual_produce = 0
                available = 0
                fid += 1
                # Root cause: any upstream round that is itself deficient (under-produced
                # or mismatched) is a source of this shortage; cite them explicitly.
                upstream_roots = [rk for rk in deficient if rk != rkey
                                  and ("/" not in rk or rk.split("/", 1)[0] == (getattr(rnd, "piece", "") or ""))]
                root_cause_ids = upstream_roots + [rkey]
                deficient.add(rkey)
                findings.append(Finding(
                    finding_id=f"F{fid:03d}", source_location=source, rule_id="A1-conservation",
                    severity="error",
                    message=f"Stitch underflow at {source}: operation {step.name!r} requires "
                            f"{consume} stitch{'' if consume == 1 else 'es'} but only "
                            f"{available + actual_consume} "
                            f"{'was' if available + actual_consume == 1 else 'were'} available.",
                    expected=consume, actual=available + actual_consume, root_cause_ids=root_cause_ids,
                ))
                status = "ERROR"
            else:
                available -= consume
                produced += produce

            consume_total += actual_consume
            net = actual_produce - actual_consume
            ts = TraceStep(index=len(all_steps), source_location=source, operation=step.name,
                           consume=actual_consume, produce=actual_produce, net=net,
                           available_before=(available + actual_consume),
                           available_after=available, status=status,
                           intended_consume=consume, intended_produce=produce,
                           root_cause_ids=[rkey])
            round_steps.append(ts)
            all_steps.append(ts)

        ending = produced
        # Axiom A5 (round closure) for joined/spiral: all working stitches consumed.
        # The foundation round of each piece (which establishes the working set) is
        # exempt: its stitches are established and consumed by subsequent rounds.
        if is_piece_start:
            closure_ok = True
        elif unsupported_in_round:
            # Cannot verify closure for a round containing unsupported operations.
            closure_ok = True
        else:
            closure_ok = (available == 0) if rnd.kind in ("joined", "spiral") else True
        # Axiom A6 (declared consistency)
        declared_ok = True
        if rnd.declared_end is not None:
            declared_ok = (ending == rnd.declared_end)

        if not closure_ok:
            fid += 1
            deficient.add(rkey)
            findings.append(Finding(
                finding_id=f"F{fid:03d}", source_location=rkey, rule_id="A5-round-closure",
                severity="error",
                message=f"Round {rkey} ({rnd.kind}) ended with {available} unworked "
                        f"stitch{'' if available == 1 else 'es'}; "
                        f"a closed round must consume all available stitches.",
                expected=0, actual=available, root_cause_ids=[rkey],
            ))
        if not declared_ok:
            fid += 1
            deficient.add(rkey)
            findings.append(Finding(
                finding_id=f"F{fid:03d}", source_location=rkey, rule_id="A6-declared",
                severity="error",
                message=f"Round {rkey} declared ending count {rnd.declared_end} but actual "
                        f"calculated ending count is {ending}.",
                expected=rnd.declared_end, actual=ending, root_cause_ids=[rkey],
            ))

        round_summaries.append({
            "rid": rkey, "kind": rnd.kind, "start": start_available,
            "piece": getattr(rnd, "piece", "") or "",
            "piece_start": is_piece_start,
            "ending": ending, "declared": rnd.declared_end,
            "parsed": parsed_count, "executed": len(round_steps),
            "consume_total": consume_total, "closure_ok": closure_ok,
            "declared_ok": declared_ok, "underflow": underflow,
            "unsupported": unsupported_in_round,
        })
        prev_ending = ending  # Axiom A7: downstream uses ACTUAL ending, not declared.

    trace = EngineTrace(
        pattern_id=pattern.pid, starting_count=round_summaries[0]["start"] if round_summaries else 0,
        ending_count=prev_ending, steps=all_steps, findings=findings,
        engine_version=engine_version,
    )
    # Set a base status (from findings/underflow/unsupported only) BEFORE evaluating
    # axioms, so axioms such as A11 can read a meaningful status instead of the default.
    trace.status = _base_status(trace, round_summaries)
    trace.axioms = _evaluate_axioms(trace, round_summaries, pattern)
    trace.status = _derive_status(trace, round_summaries)
    return trace


def _base_status(trace: EngineTrace, summaries: list[dict]) -> str:
    """Status derived from execution evidence only (no axioms yet)."""
    if any(s.get("unsupported") for s in summaries):
        return Status.UNSUPPORTED.value
    if any(s.get("underflow") for s in summaries) or any(
        f.severity == "error" for f in trace.findings
    ):
        return Status.EXECUTION_ERROR.value
    return Status.VERIFIED_PASS.value


def _derive_status(trace: EngineTrace, summaries: list[dict]) -> str:
    base = _base_status(trace, summaries)
    if base != Status.VERIFIED_PASS.value:
        # Execution failure: a base error that also violates an axiom is reported as
        # VERIFIED_FAIL; otherwise keep the base status (e.g. UNSUPPORTED).
        if base == Status.EXECUTION_ERROR.value and any(
            a.status == AxiomStatus.FAIL.value for a in trace.axioms
        ):
            return Status.VERIFIED_FAIL.value
        return base
    if any(a.status == AxiomStatus.FAIL.value for a in trace.axioms):
        return Status.VERIFIED_FAIL.value
    return Status.VERIFIED_PASS.value


def _evaluate_axioms(trace: EngineTrace, summaries: list[dict], pattern: Pattern) -> list[AxiomResult]:
    results: list[AxiomResult] = []
    av = ENGINE_VERSION

    def add(aid, status, evidence="", **kw):
        results.append(AxiomResult(axiom_id=aid, axiom_version="1.0.0", status=status,
                                    evidence=evidence, engine_version=av, **kw))

    # A1 — Stitch conservation with explicitly separated quantities (spec A1):
    #   remaining_input_before : unworked stitches available before the operation
    #   consumed_input        : stitches the operation consumes
    #   produced_output       : stitches the operation produces (sum of op outputs)
    #   remaining_input_after : remaining_input_before - consumed_input
    #   next_round_working_count = produced_output  (never remaining_after + produced)
    # Because we assert remaining_after == remaining_before - consumed, a produced
    # stitch can never be folded back into the unconsumed pool; production is kept
    # separate as next_round_working_count in the trace and corpus comparison.
    bad = []
    for s in trace.steps:
        if s.status == "UNSUPPORTED":
            continue
        remaining_input_before = s.available_before
        consumed_input = s.consume
        produced_output = s.produce
        remaining_input_after = s.available_after
        if s.intended_consume != consumed_input or s.intended_produce != produced_output:
            bad.append((s.source_location, "operation_not_applied_as_specified"))
            continue
        if remaining_input_after != remaining_input_before - consumed_input:
            bad.append((s.source_location, "remaining_input_not_conserved"))
    add("A1", AxiomStatus.PASS.value if not bad else AxiomStatus.FAIL.value,
        f"{len(trace.steps)} steps checked; {len(bad)} violate A1 conservation.",
        calculated_state={"violations": bad}, actual_state={"steps": len(trace.steps)})

    # A2 — Increase semantics (net +1).
    inc = [s for s in trace.steps if s.operation == "inc"]
    bad_inc = [s.source_location for s in inc if s.net != 1]
    add("A2", (AxiomStatus.NOT_APPLICABLE.value if not inc else
               (AxiomStatus.PASS.value if not bad_inc else AxiomStatus.FAIL.value)),
        f"{len(inc)} increase steps; net must be +1.",
        calculated_state={"bad": bad_inc})

    # A3 — Decrease semantics (net -1).
    dec = [s for s in trace.steps if s.operation in ("dec", "invdec")]
    bad_dec = [s.source_location for s in dec if s.net != -1]
    add("A3", (AxiomStatus.NOT_APPLICABLE.value if not dec else
               (AxiomStatus.PASS.value if not bad_dec else AxiomStatus.FAIL.value)),
        f"{len(dec)} decrease steps; net must be -1.",
        calculated_state={"bad": bad_dec})

    # A4 — Repeat semantics: no step dropped during expansion/execution,
    # and no round/row header repeated within a piece (the written
    # sequence cannot be followed as numbered when a number repeats).
    # The header scan runs on the source text, shared with the main
    # validator, so both engines reject the same repetitions.
    dropped = [s["rid"] for s in summaries if s["parsed"] != s["executed"]]
    repeated_headers: list[str] = []
    reversed_ranges: list[str] = []
    zero_chain_lines: list[int] = []
    source_text = getattr(pattern, "source_text", "") or ""
    if source_text:
        try:
            from ..parser.sequence_scan import (
                find_repeated_numbered_headers,
                find_reversed_ranges,
                find_zero_chains,
            )

            repeats, _header_count = find_repeated_numbered_headers(source_text)
            repeated_headers = [f"{kind} {number}" for kind, number in repeats]
            reversed_ranges = [
                f"{kind} {start}-{end}"
                for kind, start, end in find_reversed_ranges(source_text)
            ]
            zero_chain_lines = find_zero_chains(source_text)
        except Exception:
            repeated_headers = []
            reversed_ranges = []
            zero_chain_lines = []
    # A round declaring 0 stitches while working no steps is degenerate:
    # nothing is made, so the count is vacuous rather than verified.
    # Rounds with no declared count are not flagged here (foundation and
    # turning rows legitimately parse to zero steps in the canonical
    # model); the validator reports those itself.
    empty_zero_rounds = [
        s2["rid"] for s2 in summaries if s2["parsed"] == 0 and s2["declared"] == 0
    ]
    sequence_bad = (
        dropped or repeated_headers or reversed_ranges
        or zero_chain_lines or empty_zero_rounds
    )
    a4_evidence = "Parser expands repeats/groups fully; every parsed step is executed."
    if repeated_headers:
        a4_evidence += f" Repeated headers within a piece: {repeated_headers}."
    if reversed_ranges:
        a4_evidence += f" Reversed ranges run backwards: {reversed_ranges}."
    if zero_chain_lines:
        a4_evidence += f" ch 0 makes no chain (source lines {zero_chain_lines})."
    if empty_zero_rounds:
        a4_evidence += f" Rounds declare 0 and work no steps: {empty_zero_rounds}."
    add("A4", AxiomStatus.PASS.value if not sequence_bad else AxiomStatus.FAIL.value,
        a4_evidence,
        calculated_state={
            "dropped_rounds": dropped,
            "repeated_headers": repeated_headers,
            "reversed_ranges": reversed_ranges,
            "zero_chain_lines": zero_chain_lines,
            "empty_zero_rounds": empty_zero_rounds,
        },
        input_state={"parsed": sum(s["parsed"] for s in summaries)},
        actual_state={"executed": sum(s["executed"] for s in summaries)})

    # A5 — Round closure for joined/spiral.
    closed = [s for s in summaries if s["kind"] in ("joined", "spiral")]
    bad_close = [s["rid"] for s in closed if not s["closure_ok"]]
    add("A5", (AxiomStatus.NOT_APPLICABLE.value if not closed else
               (AxiomStatus.PASS.value if not bad_close else AxiomStatus.FAIL.value)),
        "Closed rounds must consume all available stitches.",
        calculated_state={"bad": bad_close})

    # A6 — Declared count consistency.
    decl = [s for s in summaries if s["declared"] is not None]
    bad_decl = [s["rid"] for s in decl if not s["declared_ok"]]
    add("A6", (AxiomStatus.NOT_APPLICABLE.value if not decl else
               (AxiomStatus.PASS.value if not bad_decl else AxiomStatus.FAIL.value)),
        "Declared ending count must equal calculated ending count.",
        calculated_state={"bad": bad_decl})

    # A7 — Dependency integrity: downstream round starts from ACTUAL prior ending.
    # Piece boundaries reset the dependency: a piece's first round starts from
    # an empty working set, never from the previous piece's ending count.
    dep_ok = True
    for i in range(1, len(summaries)):
        if summaries[i].get("piece_start"):
            if summaries[i]["start"] != 0:
                dep_ok = False
                break
        elif summaries[i]["start"] != summaries[i - 1]["ending"]:
            dep_ok = False
            break
    add("A7", AxiomStatus.PASS.value if dep_ok else AxiomStatus.FAIL.value,
        "Each downstream round receives the actual ending count of its predecessor (within its piece).",
        input_state={"starts": [s["start"] for s in summaries]},
        expected_state={"from_actual": [s["ending"] for s in summaries[:-1]]})

    # A8 — Root-cause integrity: derived mismatches carry upstream root ids.
    mismatch_findings = [f for f in trace.findings if "mismatch" in f.rule_id or "declared" in f.rule_id
                         or "closure" in f.rule_id]
    bad_rc = [f.finding_id for f in mismatch_findings if not f.root_cause_ids]
    add("A8", AxiomStatus.PASS.value if not bad_rc else AxiomStatus.FAIL.value,
        "Derived errors retain upstream root-cause identifiers.",
        calculated_state={"missing_root_cause": bad_rc})

    # A9 — Unsupported-operation safety.
    unsupp = [s.source_location for s in trace.steps if s.status == "UNSUPPORTED"]
    if unsupp:
        add("A9", AxiomStatus.PASS.value,
            f"{len(unsupp)} unsupported operations correctly reported, not passed.",
            calculated_state={"unsupported": unsupp})
    else:
        add("A9", AxiomStatus.NOT_APPLICABLE.value, "No unsupported operations encountered.")

    # A10 — Determinism: verified by the determinism module; recorded here as deferred.
    add("A10", AxiomStatus.NOT_VERIFIED.value,
        "Determinism verified by crochet_checker.verification.determinism (run twice, compare).")

    # A11 — No false success on execution failure.
    has_error = any(s.get("underflow") for s in summaries) or any(
        f.severity == "error" for f in trace.findings)
    no_false = (not has_error) or (trace.status != Status.VERIFIED_PASS.value)
    add("A11", AxiomStatus.PASS.value if no_false else AxiomStatus.FAIL.value,
        "Execution failures are never represented as a successful clean pattern.",
        actual_state={"status": trace.status, "has_error": has_error})

    # A12 — Source traceability.
    bad_trace = [f.finding_id for f in trace.findings
                 if not f.source_location or not f.rule_id or not f.message]
    add("A12", AxiomStatus.PASS.value if not bad_trace else AxiomStatus.FAIL.value,
        "Every finding carries source location, rule id, evidence, and a reproducible calculation.",
        calculated_state={"incomplete": bad_trace})

    return results


def _has_round_structure(text: str) -> bool:
    """True when the text carries round/piece structure the translator can
    engage with: natural Round/Row headers, table rows, a Foundation line,
    DSL headers or PIECE lines. Empty, gibberish and prose-only text has
    none of these, so it is unreadable input rather than a malformed
    pattern."""
    from ..parser.grammar import is_row_header
    from .parser import _HEADER_RE, _PIECE_RE

    for raw in text.splitlines():
        ln = raw.strip()
        if not ln or ln.startswith("#"):
            continue
        if _HEADER_RE.match(ln) or _PIECE_RE.match(ln):
            return True
        if is_row_header(ln)[0]:
            return True
        if re.match(r"^\|\s*(?:R\d+|Round|Row|Rnd|Found\.?)\b", ln, re.IGNORECASE):
            return True
        if re.match(r"^Foundation\b", ln, re.IGNORECASE):
            return True
    return False


def _needs_review_trace(pid: str) -> EngineTrace:
    """Trace for unreadable input: nothing countable was read, so nothing
    was verified. NEEDS_REVIEW, never a false pass or a pattern error."""
    return EngineTrace(
        pattern_id=pid, status=Status.NEEDS_REVIEW.value, starting_count=0, ending_count=0,
        findings=[Finding(finding_id="F000", source_location=pid, rule_id="parse",
                          severity="warning",
                          message="No countable rounds could be read from the input; nothing was verified.",
                          root_cause_ids=[pid])],
    )


def _looks_like_dsl(text: str) -> bool:
    """True when most content lines are canonical DSL headers. Such text is
    held to the strict DSL parser (a malformed DSL pattern is an error, never
    silently re-interpreted); prose/natural pattern text is not DSL."""
    from .parser import _HEADER_RE, _PIECE_RE

    lines = [ln.strip() for ln in text.splitlines()
             if ln.strip() and not ln.strip().startswith("#")]
    if not lines:
        return False
    hits = sum(1 for ln in lines if _HEADER_RE.match(ln) or _PIECE_RE.match(ln))
    return hits >= max(1, len(lines) // 2)


_CANON_OP = {
    "single_crochet": "sc", "half_double_crochet": "hdc",
    "double_crochet": "dc", "treble_crochet": "tr",
    "increase": "inc", "decrease": "dec", "chain": "ch",
    "slip_stitch": "sl", "magic_ring": "mr", "skip": "skip",
    "color_change": "cc", "front_post": "fpdc", "back_post": "bpdc",
    "bobble": "bobble", "popcorn": "popcorn", "cluster": "cluster",
    "shell": "shell",
}
_CANON_CP = {
    "sc": (1, 1), "hdc": (1, 1), "dc": (1, 1), "tr": (1, 1),
    "inc": (1, 2), "dec": (2, 1), "invdec": (2, 1), "sl": (1, 1),
    "cc": (1, 1), "ch": (1, 1),
    "bobble": (1, 1), "popcorn": (1, 1),
    "cluster": (1, 1), "shell": (1, 1),
}
_TURN_RE = re.compile(r"^\s*ch\s+\d+\s*,?\s*turn\b", re.IGNORECASE)
_EACH_RE = re.compile(
    r"\beach\s+(?:st|ch|stitch|chain)\b.{0,40}\b(?:around|across)\b", re.IGNORECASE)
_ORDINAL_WORDS = {
    "first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5,
    "sixth": 6, "seventh": 7, "eighth": 8, "ninth": 9, "tenth": 10,
    "eleventh": 11, "twelfth": 12,
}
_FOUNDATION_LINE_RE = re.compile(
    r"^foundation(?:\s+(?:chain|row|round))?\s*[:\-]?\s*ch\s*(\d+)\b", re.IGNORECASE)


def _ordinal_chain_skip(src: str) -> int | None:
    """Chains skipped before the first worked stitch, from an ordinal
    target such as "2nd ch from hook" or "third ch from hook".

    Returns the number of foundation chains that stay unworked before the
    first stitch ("in 2nd ch" -> 1), or None when src names no ordinal
    chain target.
    """
    if not src:
        return None
    match = re.search(r"\b(\d+)\s*(?:st|nd|rd|th)\s+(?:ch|chain)\b", src, re.IGNORECASE)
    if match:
        return max(0, int(match.group(1)) - 1)
    match = re.search(
        r"\b(first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth|eleventh|twelfth)"
        r"\s+(?:ch|chain)\b",
        src, re.IGNORECASE)
    if match:
        return max(0, _ORDINAL_WORDS[match.group(1).lower()] - 1)
    return None


def _foundation_preamble(text: str) -> tuple | None:
    """A standalone "Foundation: Ch N ..." line before Round/Row 1.

    Returns (chain count, stated count) or None. The legacy parser drops
    such a line when it appears before any piece/round context, so the
    adapter synthesises the foundation round itself; when the parser did
    keep it (a headed piece), the caller detects that and skips this.
    """
    for raw in text.splitlines():
        line = raw.strip().strip("#").strip(" *`").strip()
        match = _FOUNDATION_LINE_RE.match(line)
        if match:
            n = int(match.group(1))
            stated = re.search(r"\(\s*(\d+)(?:\s*sts?)?\s*\)", line)
            return (n, int(stated.group(1)) if stated else n)
    return None


_ORDINAL_RANGE_RE = re.compile(
    r"\b(sc|hdc|dc|tr|dtr|inc|dec|invdec)\s+in\s+"
    r"(?:(\d+)\s*(?:st|nd|rd|th)|"
    r"(first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth|eleventh|twelfth))"
    r"\s+(?:ch|chain)\s+and\s+next\s+(\d+)\s+(?:ch|chain)\b",
    re.IGNORECASE)
_ORDINAL_TOKEN_CANON = {
    "sc": "sc", "hdc": "hdc", "dc": "dc", "tr": "tr", "dtr": "tr",
    "inc": "inc", "dec": "dec", "invdec": "invdec",
}
_FOUNDATION_TABLE_RE = re.compile(r"foundation\s*(?:\||:|-)\s*ch\s+(\d+)", re.IGNORECASE)
_INST_START_RE = re.compile(
    r"^(?:\[|\(|\*|\||\d+\s*(?:sc|hdc|dc|tr|dtr|inc|dec|invdec|ch|sl|cc)\b"
    r"|(?:sc|hdc|dc|tr|dtr|inc|dec|invdec|sl|ch|cc|mr|fpdc|bpdc|skip|repeat|rep|work|turn|change)\b)",
    re.IGNORECASE)
_STATED_AT_END_RE = re.compile(r"\(\s*\d+\s*(?:sts?|stitches?)?\s*\)\s*\.?$")


def _stitch_value(op) -> str:
    return str(getattr(getattr(op, "stitch_type", None), "value", "") or "")


def _ordinal_range(src: str):
    """("sc in 2nd ch and next 5 ch") -> (canon_op, skipped_chains, stitches_worked)."""
    match = _ORDINAL_RANGE_RE.search(src or "")
    if not match:
        return None
    canon = _ORDINAL_TOKEN_CANON.get(match.group(1).lower())
    if canon is None:
        return None
    if match.group(2):
        skip = max(0, int(match.group(2)) - 1)
    else:
        skip = max(0, _ORDINAL_WORDS[match.group(3).lower()] - 1)
    return (canon, skip, 1 + int(match.group(4)))


_SENTENCE_BOUNDARY_RE = re.compile(r"\.\s+[A-Z]")


def _inst_is_prose(inst, foundation_context: bool = False) -> bool:
    """True for prose lines the legacy parser absorbed into a round item
    (finishing notes, fit checks, edge-numbering reminders). Genuine stitch
    instructions, stated-count lines, and foundation-establishing
    instructions are never prose. The magic-ring / foundation-chain
    exception only applies in foundation context (piece start): a stray
    "chain 3" harvested from mid-round prose is not a foundation."""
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
        # Two-sentence absorbed prose ("... and FO. This anchors peaks ...")
        # is finishing direction, not round stitches, even when its first
        # clause happens to start with a stitch token.
        return True
    if getattr(inst, "stated_stitch_count", None) is not None:
        return False
    if re.match(r"\s*repeat\b", src, re.IGNORECASE) and not re.search(
        r"\baround\b", src, re.IGNORECASE
    ):
        # A wrapped-prose fragment ("repeat from * 4 more times (5
        # scallops in total, using all") is not a round repeat: genuine
        # repeat-from instructions tile around the round or carry a
        # stated total (handled above).
        return True
    if _INST_START_RE.match(src) or _EACH_RE.search(src):
        return False
    if _STATED_AT_END_RE.search(src):
        return False
    return True


def _segment_is_executable(rounds, rows) -> bool:
    """True when a parser piece is a real executable pattern piece.

    Front-matter sections (techniques lists, gauge prose, troubleshooting)
    and prose-only attachment pieces (worked onto another piece's anchors)
    synthesize a single unnumbered "round" of prose instructions; executing
    them from an empty working set can only underflow. A real piece either
    continues previous numbering, starts from a foundation (magic ring /
    foundation chain / foundation table), or opens with a numbered round
    carrying a stated count.
    """
    items = list(rounds or []) + list(rows or [])
    if not items:
        return False
    # PDF glue can head a real piece with a non-round line (abbreviations
    # row, page header) synthesized as a numbered item before the real
    # Round 1. Judge the piece by its first genuine round/row item (or
    # foundation item) instead of the glue; pieces with no genuine item
    # keep the first-item checks below (prose pieces stay excluded).
    first = items[0]
    for _candidate in items:
        _src_c = str(getattr(_candidate, "source_text", "") or "")
        if _is_foundation_item(_candidate) or re.match(
            r"\s*(?:[•\-*]\s*|\d{1,3}[.)]\s*|\[[ xX]?\]\s*)?"
            r"(?:round|rnd|row|rows|r)\.?\s*\d+\b",
            _src_c,
            re.IGNORECASE,
        ):
            first = _candidate
            break
    num = getattr(first, "round_number", None)
    if num is None:
        num = getattr(first, "row_number", None)
    if isinstance(num, int) and num != 1 and len(items) >= 2:
        # A multi-item piece continuing previous numbering (LEG after
        # CUFF). A lone high-numbered prose line (e.g. a troubleshooting
        # note referencing "R15 onward") is not a piece.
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



def _is_foundation_item(item) -> bool:
    """True when this parsed item *is* a foundation item (its primary
    content), as opposed to a genuine round that merely absorbed a
    following foundation table line as a trailing instruction."""
    src0 = str(getattr(item, "source_text", "") or "").lstrip(" #|*`")
    if src0.lower().startswith("foundation"):
        return True
    insts = list(getattr(item, "instructions", []) or [])
    if not insts:
        return False
    first_src = str(getattr(insts[0], "source_text", "") or "")
    if _FOUNDATION_TABLE_RE.search(first_src):
        return True
    return any(_stitch_value(o) == "magic_ring"
               for o in (getattr(insts[0], "operations", []) or []))


def _split_absorbed_foundation(items):
    """Split items at foundation-table instructions absorbed into the
    previous round (a second sub-piece's "| Foundation | ch N |" line
    trailing the last round of the first). Returns a new (item, is_round)
    list where the absorbed foundation becomes its own item, truncated
    items keep only their genuine instructions."""
    from types import SimpleNamespace

    out = []
    for item, is_round in items:
        insts = list(getattr(item, "instructions", []) or [])
        cut = None
        for k, inst in enumerate(insts):
            if k > 0 and _FOUNDATION_TABLE_RE.search(
                    str(getattr(inst, "source_text", "") or "")):
                cut = k
                break
        if cut is None:
            out.append((item, is_round))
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
        out.append((head, is_round))
        out.append((found, is_round))
        out.extend((inst, is_round) for inst in insts[cut + 1:])
    return out


def _translate_natural_pattern(text: str, pid: str) -> Pattern | None:
    """Translate a natural-language pattern (parsed by the legacy CrochetParser)
    into a piece-aware canonical Pattern for this engine.

    Returns None when the text carries no round/row instructions at all.
    Contextual instructions ('sc in each st around/across') are expanded
    against the simulated available count; untranslatable operations are
    passed through under their own names so the canonical executor reports
    them UNSUPPORTED instead of silently dropping them.
    """
    try:
        from crochet_checker.parser import CrochetParser
        from crochet_checker.parser.grammar import is_row_header

        parsed = CrochetParser().parse(text)
    except Exception as exc:
        # Resource-limit errors (audit C1) must surface as a clear parse
        # failure, not be swallowed into a generic translation failure.
        if getattr(exc, "is_resource_limit", False):
            raise ParseError(str(exc)) from exc
        return None
    usable = [p for p in (getattr(parsed, "pieces", None) or [])
              if getattr(p, "rounds", None) or getattr(p, "rows", None)]
    if usable:
        segments = [(getattr(p, "name", "") or "",
                     list(getattr(p, "rounds", []) or []),
                     list(getattr(p, "rows", []) or [])) for p in usable]
        single_top = False
    else:
        segments = [("", list(getattr(parsed, "rounds", []) or []),
                     list(getattr(parsed, "rows", []) or []))]
        single_top = True
    if not single_top:
        segments = [seg for seg in segments if _segment_is_executable(seg[1], seg[2])]
        if not segments:
            return None
    # A standalone foundation line the legacy parser dropped (no piece
    # heading before it) still establishes the first piece's working set.
    # If the parser kept it as an instruction (headed pieces), that item
    # establishes the chain itself and synthesis must not double-count it.
    preamble = _foundation_preamble(text)
    kept_foundation_at: tuple[int, int] | None = None
    kept_foundation_declared = None
    if preamble is not None:
        for _seg_i, (_name, _rounds, _rows) in enumerate(segments):
            _combined = list(_rounds) + list(_rows)
            for _item_i, _item in enumerate(_combined):
                for _inst in getattr(_item, "instructions", []) or []:
                    _src = str(getattr(_inst, "source_text", "") or "").strip()
                    if _FOUNDATION_LINE_RE.match(_src.strip("#").strip(" *`").strip()):
                        kept_foundation_at = (_seg_i, _item_i)
                        kept_foundation_declared = preamble[1]
                        preamble = None
                        break
                if preamble is None:
                    break
            if preamble is None:
                break
    pattern = Pattern(pid=pid, source_text=text)
    counts: dict = {}
    prev_available = 0
    emitted_any = False
    emitted_total = 0

    def seg_key(name: str) -> str:
        if single_top:
            return ""
        base = re.sub(r"[^A-Za-z0-9_]+", "_", str(name).strip()).upper().strip("_") or "PIECE"
        counts[base] = counts.get(base, 0) + 1
        n = counts[base]
        return base if n == 1 else f"{base}#{n}"

    for seg_i, (name, rounds, rows) in enumerate(segments):
        items = _split_absorbed_foundation(
            [(r, True) for r in rounds] + [(r, False) for r in rows])
        if not items:
            continue
        # PDF glue can head a piece with a non-round line (an abbreviations
        # row, a page header) synthesized as a numbered item before the
        # real Round 1. It carries no stated count and no foundation
        # anchor, so executing it only underflows the empty working set.
        # Skip leading items until the first genuine round/row header or
        # foundation item; an unnumbered genuine opener (stated count or
        # magic ring) is never skipped.
        while len(items) > 1:
            _first = items[0][0]
            if _is_foundation_item(_first):
                break
            _hdr0, *_ = is_row_header(str(getattr(_first, "source_text", "") or ""))
            if _hdr0:
                break
            if any(
                getattr(_i0, "stated_stitch_count", None) is not None
                or any(
                    _stitch_value(_o0) == "magic_ring"
                    or (
                        _stitch_value(_o0) == "chain"
                        and int(getattr(_o0, "count", 0) or 0) >= 2
                    )
                    for _o0 in (getattr(_i0, "operations", []) or [])
                )
                for _i0 in (getattr(_first, "instructions", []) or [])
            ):
                break
            _nxt = items[1][0]
            _nhdr, *_ = is_row_header(str(getattr(_nxt, "source_text", "") or ""))
            if not _nhdr and not _is_foundation_item(_nxt):
                break
            items = items[1:]
        pkey = seg_key(name)
        preamble_n = 0
        if preamble is not None and not emitted_any:
            preamble_n, preamble_declared = preamble
            pattern.rounds.append(Round(
                rid="Foundation", kind="joined", declared_end=preamble_declared,
                steps=[Step(name="ch", args={"n": preamble_n}, source="")],
                piece=pkey, piece_start=True))
        first_item, first_is_round = items[0]
        first_num = (getattr(first_item, "round_number", None) if first_is_round
                     else getattr(first_item, "row_number", None))
        # A section whose numbering continues the previous section (the LEG
        # of a stocking starting at Rnd 5 after CUFF) inherits its stitch
        # count; a section restarting at 1 is a new independent piece.
        continuation = bool(emitted_any and isinstance(first_num, int)
                            and first_num != 1)
        available = prev_available if continuation else preamble_n
        prev_num: int | None = None
        for idx, (item, is_round) in enumerate(items):
            num = (getattr(item, "round_number", None) if is_round
                   else getattr(item, "row_number", None))
            _found_item = _is_foundation_item(item)
            restarted = idx > 0 and prev_num is not None and (
                _found_item or (num == 1 and prev_num > 1))
            if restarted:
                # Numbering restarted at 1 with no heading between: a new
                # piece begins here (the validator's restart convention),
                # so the working set resets under a fresh piece key
                # instead of continuing the previous piece's count.
                pkey = seg_key(name)
                available = 0
                piece_start = True
            else:
                piece_start = idx == 0 and not continuation and not preamble_n
            # First-item handling (magic ring / foundation chain) applies
            # to a restart item exactly as to a segment's first item.
            seg_first = idx == 0 or restarted
            prev_num = num
            rid = f"R{num}" if is_round else f"Row{num}"
            declared = getattr(item, "expected_ending_stitch_count", None)
            insts = list(getattr(item, "instructions", []) or [])
            if declared is None:
                for inst in insts:
                    if getattr(inst, "stated_stitch_count", None) is not None:
                        declared = inst.stated_stitch_count
                        break
            if kept_foundation_at == (seg_i, idx):
                rid = "Foundation"
                if declared is None:
                    declared = kept_foundation_declared
            steps: list[Step] = []
            produced = 0
            sim_available = available
            foundation_round = None
            foundation_n_item = 0

            def emit(opname, args=None, cons=0, prod=0):
                # B023: emit is called only within this iteration, before
                # steps/sim_available are rebound for the next round.
                nonlocal produced, sim_available, emitted_total
                emitted_total += 1
                if emitted_total > MAX_EXPANDED_STEPS:
                    # Audit C1: stated counts can drive the emit loops far
                    # beyond what the repeat caps anticipated. Fail loudly
                    # instead of expanding without bound.
                    err = ParseError(
                        f"pattern expands to more than {MAX_EXPANDED_STEPS} steps"
                    )
                    err.is_resource_limit = True
                    raise err
                steps.append(Step(name=opname, args=dict(args or {}), source=""))  # noqa: B023
                sim_available -= cons
                produced += prod

            def emit_op(op):
                st = str(getattr(getattr(op, "stitch_type", None), "value", "unknown"))
                count = max(0, int(getattr(op, "count", 1) or 0))
                if st == "skip":
                    if count:
                        emit("skip", {"n": count}, cons=count, prod=0)
                    return
                if str(getattr(op, "into_stitch", "") or "") == "next_multi":
                    # N stitches worked into the single next stitch.
                    if count > 0:
                        emit("multi_into", {"produce": count}, cons=1, prod=count)
                    return
                cname = _CANON_OP.get(st)
                if cname is None:
                    for _ in range(max(1, count)):
                        emit(st or "unknown", {}, cons=0, prod=0)
                    return
                cons, prod = _CANON_CP.get(cname, (0, 0))
                for _ in range(count):
                    emit(cname, {}, cons=cons, prod=prod)

            def _produced_of(op_list):
                """Stitches a plain operation list produces (no consumption)."""
                total = 0
                for _o in op_list:
                    _st = str(getattr(getattr(_o, "stitch_type", None), "value", ""))
                    _cnt = max(0, int(getattr(_o, "count", 1) or 0))
                    if _st == "skip":
                        continue
                    if str(getattr(_o, "into_stitch", "") or "") == "next_multi":
                        total += _cnt
                        continue
                    _cname = _CANON_OP.get(_st)
                    if _cname is None:
                        continue
                    total += _cnt * _CANON_CP.get(_cname, (0, 0))[1]
                return total

            def emit_foundation_chain(n, _rid=rid, _is_round=is_round, _piece=pkey):
                # Emit a foundation chain as its own foundation round (the
                # executor's piece-start round establishes the working set;
                # worked stitches in the current round consume from it).
                # Loop variables are bound as defaults: this is only ever
                # called within the current iteration, before rebinding.
                nonlocal foundation_round, foundation_n_item, piece_start, sim_available
                foundation_round = Round(
                    rid=_rid, kind="joined" if _is_round else "short_row",
                    declared_end=None,
                    steps=[Step(name="ch", args={"n": n}, source="")],
                    piece=_piece, piece_start=True)
                pattern.rounds.append(foundation_round)
                foundation_n_item = n
                sim_available += n
                piece_start = False

            # Audit H1c: "*sc, inc; repeat from * around" arrives as two
            # instructions (the starred unit, then the repeat-from clause).
            # Mark the unit as a fill instruction and skip the clause.
            _skip_insts: set = set()
            _fill_insts: set = set()
            for _j, _candidate in enumerate(insts):
                _csrc = str(getattr(_candidate, "source_text", "") or "")
                if _csrc.strip().startswith("*") and _j + 1 < len(insts):
                    _nsrc = str(getattr(insts[_j + 1], "source_text", "") or "")
                    if re.search(r"(?:repeat|rep)\s+from\s+\*", _nsrc) and "around" in _nsrc:
                        _fill_insts.add(_j)
                        _skip_insts.add(_j + 1)

            for inst_i, inst in enumerate(insts):
                if inst_i in _skip_insts:
                    continue
                src = str(getattr(inst, "source_text", "") or "")
                if re.match(
                    r"\s*(?:FO\b|fasten\s+off\b|cinch\b|sew\b|join\b|"
                    r"weave\b|attach\b|stuff\b|insert\b)",
                    src,
                    re.IGNORECASE,
                ):
                    # A fasten-off/cinch closing line absorbed into the
                    # previous round carries no stitches to emit ("cinch"
                    # must not be read for the "inc" inside it).
                    continue
                if _inst_is_prose(inst, foundation_context=piece_start):
                    # Prose absorbed into this round (fit checks, edge
                    # numbering, finishing reminders) carries no stitches
                    # to work; its incidental stitch words ("sc" in a
                    # sentence) must not be executed.
                    continue
                ops = list(getattr(inst, "operations", []) or [])
                repeat_unit = getattr(inst, "repeat_unit", None)
                # A piece whose first round carries no foundation anchor at
                # all ("Round 1: 36 sc (36)") declares its own base: the
                # legacy validator and the axiom engine both accept the
                # round as foundation-establishing, so the engine must not
                # report a stitch underflow against an empty working set.
                # The instruction's production becomes one foundation step
                # (as in the magic-ring branch below); the declared-total
                # check still compares it against the written count, and
                # later rounds consume from it normally.
                _declared_base = (
                    piece_start
                    and seg_first
                    and foundation_round is None
                    and sim_available == 0
                    and produced == 0
                )
                if (getattr(inst, "is_repeat_block", False) and repeat_unit
                        and getattr(inst, "repeat_count", None)):
                    if _declared_base and all(
                        _stitch_value(o) not in ("chain", "turning_chain", "magic_ring")
                        for o in repeat_unit
                    ):
                        _rep_n = int(inst.repeat_count) * _produced_of(repeat_unit)
                        if _rep_n >= 1:
                            emit("mr", {"n": _rep_n}, cons=0, prod=_rep_n)
                            continue
                    for _ in range(int(inst.repeat_count)):
                        for op in repeat_unit:
                            emit_op(op)
                    continue
                # Audit H1b/H1c: "(sc, inc) around" and "*sc, inc; repeat from
                # * around" repeat the unit until the available stitches are
                # consumed (any remainder stays unworked for the executor to
                # report), instead of emitting the unit exactly once.
                _is_fill = inst_i in _fill_insts or bool(
                    re.search(r"(?:[\]\)]|(?:repeat|rep)\s+from\s+\*)\s*around(?:\s*[\(\[]\d+(?:\s*(?:sts?|stitches?))?[\]\)])?\s*\.?\s*$", src.strip())
                ) or (
                    getattr(inst, "is_repeat_block", False)
                    and getattr(inst, "repeat_count", None) is None
                    and repeat_unit
                )
                if _is_fill and ops:
                    _unit_consume = 0
                    for _op in ops:
                        _st = str(getattr(getattr(_op, "stitch_type", None), "value", ""))
                        if str(getattr(_op, "into_stitch", "") or "") == "next_multi":
                            _unit_consume += 1
                            continue
                        _unit_consume += _CANON_CP.get(_CANON_OP.get(_st), (0, 0))[0] * max(
                            1, int(getattr(_op, "count", 1) or 1))
                    if _unit_consume > 0:
                        for _ in range(sim_available // _unit_consume):
                            for _op in ops:
                                emit_op(_op)
                        continue
                stypes = {str(getattr(getattr(o, "stitch_type", None), "value", ""))
                          for o in ops}
                _ftable = _FOUNDATION_TABLE_RE.search(src)
                if _ftable and piece_start and ops and stypes <= {"chain", "turning_chain"}:
                    emit_foundation_chain(int(_ftable.group(1)))
                    continue
                _ord_range = _ordinal_range(src)
                if _ord_range is not None:
                    _canon_op, _skip_n, _work_n = _ord_range
                    _already = any(_CANON_OP.get(_stitch_value(o)) == _canon_op for o in ops)
                    if not _already:
                        # "sc in 2nd ch and next 5 ch, ch 1, turn": the parser
                        # keeps only the turning chain, so synthesise the
                        # worked stitches (and the chains skipped to reach
                        # the ordinal target) from the written range.
                        _cons, _prod = _CANON_CP.get(_canon_op, (1, 1))
                        if _skip_n:
                            emit("skip", {"n": _skip_n}, cons=_skip_n, prod=0)
                        for _ in range(_work_n):
                            emit(_canon_op, {}, cons=_cons, prod=_prod)
                        continue
                if piece_start and seg_first and "magic_ring" in stypes:
                    # Produce what the written stitches make, not the
                    # stated count: "6 sc into magic ring (999999999999)"
                    # must fail the declared-count check, not inherit
                    # the inflated number as its own production.
                    work = sum(int(getattr(o, "count", 0) or 0) for o in ops
                               if str(getattr(getattr(o, "stitch_type", None), "value", "")) != "magic_ring")
                    n = work or getattr(inst, "stated_stitch_count", None) or 0
                    emit("mr", {"n": int(n)}, cons=0, prod=int(n))
                    continue
                if piece_start and seg_first and ops and stypes <= {"chain", "turning_chain"}:
                    n = sum(int(getattr(o, "count", 0) or 0) for o in ops)
                    if n > 0:
                        emit_foundation_chain(n)
                    continue
                into_vals = {str(getattr(o, "into_stitch", "") or "") for o in ops}
                if _EACH_RE.search(src) or (into_vals & {"each_stitch_around",
                                                         "each_stitch_across", "remaining"}):
                    main_op = None
                    for o in ops:
                        st = str(getattr(getattr(o, "stitch_type", None), "value", ""))
                        if _CANON_OP.get(st) in _CANON_CP and st not in (
                                "chain", "turning_chain", "magic_ring"):
                            main_op = o
                            break
                    if main_op is None and ops:
                        main_op = ops[0]
                    if main_op is not None:
                        if piece_start:
                            # A foundation chain merged into this instruction
                            # ("ch 20, sc in 2nd ch from hook, sc in each ch
                            # across") precedes the each-stitch clause: emit
                            # it as its own foundation round first so the
                            # each-expansion below counts from the chain,
                            # minus the chains skipped to the ordinal target.
                            for pre_op in ops:
                                if pre_op is main_op:
                                    break
                                pst = str(getattr(getattr(pre_op, "stitch_type", None), "value", ""))
                                if pst == "chain" and int(getattr(pre_op, "count", 0) or 0) > 0:
                                    emit_foundation_chain(int(getattr(pre_op, "count", 0) or 0))
                                    break
                        st = str(getattr(getattr(main_op, "stitch_type", None), "value", ""))
                        cname = _CANON_OP.get(st, st or "unknown")
                        cons, prod = _CANON_CP.get(cname, (0, 0))
                        skip_one = _ordinal_chain_skip(src) or 0
                        repeats = max(0, sim_available - skip_one)
                        if skip_one:
                            # Audit H2 rule: the chains skipped to the ordinal
                            # target ("dc in 4th ch from hook") are consumed by
                            # the turning chain. Round totals count worked
                            # stitches only, turning chains excluded — the
                            # same convention as ordinary row turns.
                            emit("skip", {"n": skip_one}, cons=skip_one, prod=0)
                        if st == "skip":
                            emit("skip", {"n": repeats}, cons=repeats, prod=0)
                        else:
                            # Audit H1a: "2 sc in each st around" works the
                            # stitch `count` times into every available stitch
                            # (one consume, count-times produce: multi_into).
                            op_count = max(1, int(getattr(main_op, "count", 1) or 1))
                            if op_count > 1 and cons == 1:
                                for _ in range(repeats):
                                    emit("multi_into", {"produce": prod * op_count},
                                         cons=1, prod=prod * op_count)
                            else:
                                for _ in range(repeats):
                                    for _ in range(op_count):
                                        emit(cname, {}, cons=cons, prod=prod)
                    continue
                if _declared_base and ops and all(
                    _stitch_value(o) not in ("chain", "turning_chain", "magic_ring")
                    and not (
                        _stitch_value(o) == "slip_stitch"
                        and str(getattr(o, "into_stitch", "") or "") == "join"
                    )
                    for o in ops
                ):
                    # Plain worked stitches only: instructions carrying a
                    # chain, magic ring or joining slip stitch keep their
                    # existing foundation handling in the generic loop.
                    _base_n = _produced_of(ops)
                    if _base_n >= 1:
                        emit("mr", {"n": _base_n}, cons=0, prod=_base_n)
                        continue
                turning = bool(_TURN_RE.search(src)) or bool(
                    re.search(r",\s*ch\s+\d+\s*,\s*turn\b", src, re.IGNORECASE))
                for op_idx, op in enumerate(ops):
                    st = str(getattr(getattr(op, "stitch_type", None), "value", ""))
                    if turning and st in ("chain", "turning_chain"):
                        continue
                    if st == "slip_stitch" and str(getattr(op, "into_stitch", "") or "") == "join":
                        # "sl st to join" closes the foundation ring into
                        # itself: it neither consumes a chain stitch nor
                        # produces a new one (the chain count stands).
                        continue
                    ordinal_skip = _ordinal_chain_skip(src)
                    if (st in ("chain", "turning_chain") and op_idx > 0
                            and ordinal_skip is not None):
                        # The ordinal chain named as a target after the first
                        # worked stitch ("Sc in 2nd ch from hook") is a
                        # reference to a foundation chain, not an extra
                        # worked chain stitch.
                        continue
                    if (piece_start and op_idx == 0 and st == "chain"
                            and int(getattr(op, "count", 0) or 0) > 0
                            and len(ops) > 1 and not steps):
                        # "Row 1: ch 7, sc 6 starting in 2nd ch from hook" is
                        # the one-line form of a foundation chain followed by
                        # a worked row: emit the chain as its own foundation
                        # round so the worked stitches consume from it.
                        emit_foundation_chain(int(getattr(op, "count", 0) or 0))
                        continue
                    apply_ordinal_skip = (
                        ordinal_skip is not None and foundation_n_item > 0
                        and produced == 0 and sim_available > 0)
                    emit_op(op)
                    if apply_ordinal_skip:
                        # First stitch worked into the Nth foundation chain:
                        # the skipped chains before it stay unworked.
                        sim_available -= ordinal_skip
            if not steps and foundation_round is not None:
                # The item was only a foundation chain (plus a joining slip
                # stitch): the foundation round IS this round, so it carries
                # the declared count and the next round works into the chain.
                if declared is not None:
                    foundation_round.declared_end = declared
                available = foundation_n_item
            else:
                pattern.rounds.append(Round(
                    rid=rid, kind="joined" if is_round else "short_row",
                    declared_end=declared, steps=steps, piece=pkey,
                    piece_start=piece_start))
                available = produced
        prev_available = available
        emitted_any = True
    return pattern if pattern.rounds else None


def verify_text(text: str, pid: str = "pattern") -> EngineTrace:
    """Parse and execute a pattern.

    Canonical DSL text is parsed strictly. Natural-language pattern text
    (prose/Markdown with Round/Row instructions, possibly multipiece) is
    translated to a piece-aware canonical Pattern and executed by this same
    engine — never by a competing counter. Text that is neither yields the
    Axiom A11 EXECUTION_ERROR trace (parser failure is never a false pass).
    """
    try:
        pattern = parse_pattern(text, pid=pid)
    except ParseError as exc:
        translated = None
        if not _looks_like_dsl(text):
            try:
                translated = _translate_natural_pattern(text, pid)
            except ParseError as limit_exc:
                if not _has_round_structure(text):
                    # Unreadable input (empty / gibberish / prose-only): there
                    # is nothing to verify, so the honest status is
                    # NEEDS_REVIEW, never a parse-error masquerading as a
                    # pattern failure. Pattern-shaped text keeps the
                    # EXECUTION_ERROR contract above.
                    return _needs_review_trace(pid)
                return EngineTrace(
                    pattern_id=pid, status=Status.EXECUTION_ERROR.value, starting_count=0, ending_count=0,
                    findings=[Finding(finding_id="F000", source_location=pid, rule_id="parse",
                                      severity="error", message=f"Parse failure: {limit_exc}",
                                      root_cause_ids=[pid])],
                )
        if translated is None:
            if not _has_round_structure(text):
                # Neither DSL nor natural pattern structure: unreadable
                # input is NEEDS_REVIEW, not a pattern failure.
                return _needs_review_trace(pid)
            # Axiom A11: parser failure must not become a false success.
            return EngineTrace(
                pattern_id=pid, status=Status.EXECUTION_ERROR.value, starting_count=0, ending_count=0,
                findings=[Finding(finding_id="F000", source_location=pid, rule_id="parse",
                                  severity="error", message=f"Parse failure: {exc}",
                                  root_cause_ids=[pid])],
            )
        trace = execute_pattern(translated)
        if trace.status == Status.EXECUTION_ERROR.value and not _has_round_structure(text):
            # The translator engaged but read nothing countable (empty /
            # gibberish / prose-only input): NEEDS_REVIEW, not an error.
            return _needs_review_trace(pid)
        return trace
    return execute_pattern(pattern)
