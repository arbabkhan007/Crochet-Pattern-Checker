"""Error-branch behaviour of the reference parser/verifier and direct
canonical-engine step semantics (rem, skip, multi_into/multi_across,
unsupported operations) that natural-pattern tests do not reach.
"""

import copy
import re

import pytest

from crochet_checker.verification.reference import (
    RefParseError,
    ref_parse_pattern,
    verify_independent,
)


@pytest.mark.parametrize(
    "body, message",
    [
        ("sc $", "unexpected character"),
        ("sc *0", "repeat count must be >= 1"),
        ("* sc", "stray '*'"),
        ("[sc]", "unsupported bracket type"),
        ("sc ]", "unmatched ']'"),
        ("sc }", "unmatched '}'"),
        ("(sc", "unmatched '('"),
        ("sc 3", "does not accept numeric argument"),
        ("3 sc", "number without operation"),
    ],
)
def test_reference_parser_rejects_malformed_bodies(body, message):
    with pytest.raises(RefParseError, match=re.escape(message)):
        ref_parse_pattern(f"R1: {body}\n")


def test_reference_parser_rejects_excessive_nesting():
    deep = "(" * 9 + "sc" + ")" * 9
    with pytest.raises(RefParseError, match="nested groups too deep"):
        ref_parse_pattern(f"R1: {deep}\n")


def test_reference_parser_skips_comments_and_blank_lines():
    pattern = ref_parse_pattern("# heading\n\nR1 end=6: mr 6\n")
    assert [r.rid for r in pattern.rounds] == ["R1"]


def test_reference_parser_rejects_empty_input():
    with pytest.raises(RefParseError, match="no rounds found"):
        ref_parse_pattern("# only a comment\n\n")


def test_reference_parser_sanitizes_piece_names():
    # Non-alphanumeric piece names collapse to underscore separators.
    pattern = ref_parse_pattern("PIECE !!!:\nR1: mr 6\n")
    assert pattern.rounds[0].piece == "_"
    assert pattern.rounds[0].piece_start is True


def test_reference_parser_explicit_and_auto_pieces():
    explicit = ref_parse_pattern(
        "PIECE Alpha:\nR1 end=6: mr 6\nPIECE Beta:\nR1 end=6: mr 6\n"
    )
    assert [r.piece for r in explicit.rounds] == ["ALPHA", "BETA"]
    assert all(r.piece_start for r in explicit.rounds)

    auto = ref_parse_pattern("R1 end=6: mr 6\nR1 end=6: mr 6\n")
    # The first round needs no explicit flag (the verifier treats round 0
    # as a piece start); a repeated R1 starts a new automatic piece.
    assert auto.rounds[0].piece == ""
    assert auto.rounds[1].piece_start is True
    assert auto.rounds[1].piece == "piece2"


@pytest.mark.parametrize(
    "text, message",
    [
        ("R1: mr 0\n", "magic ring needs"),
        ("R1: ch 0\n", "foundation chain needs"),
        ("R1: mr 6\nR2: skip 0\n", "skip needs"),
        ("R1: mr 6\nR2: multi_into 0\n", "multi_into needs"),
        ("R1: mr 6\nR2: multi_across 2 0\n", "multi_across needs"),
    ],
)
def test_reference_semantics_reject_invalid_counts(text, message):
    result = verify_independent(text)
    assert result.status == "EXECUTION_ERROR"
    assert any(message in error for error in result.errors), result.errors


def test_reference_nonfoundation_magic_ring_is_unsupported():
    result = verify_independent("R1: mr 6\nR2: mr 6\n")
    assert result.status == "UNSUPPORTED"
    assert any(f.rule_id == "A9-unsupported" for f in result.findings)


def test_reference_multi_into_and_rem_semantics():
    into = verify_independent("R1: mr 6\nR2: multi_into 3 *2\n")
    assert into.ending_count == 6
    assert into.status != "EXECUTION_ERROR"
    assert all(step.op != "multi_into" or step.produce == 3 for step in into.steps)

    rem = verify_independent("R1 end=6: mr 6\nR2 end=6: rem sc *6\n")
    assert rem.status == "VERIFIED_PASS", rem.errors


def test_compare_normalized_reports_each_difference_kind():
    from crochet_checker.verification.engine import verify_text
    from crochet_checker.verification.reference import RefFinding, compare_normalized

    trace = verify_text("R1 end=6: mr 6\nR2 end=12: inc *6\n")
    independent = verify_independent("R1 end=8: mr 8\n")

    agree, diffs = compare_normalized(trace, independent)
    assert agree is False
    assert any(d.startswith("ending:") for d in diffs)
    assert any(d.startswith("step count:") for d in diffs)
    assert any(d.startswith("round order:") for d in diffs)

    # Declared-consistency and findings differences via mutated copies.
    mutated = copy.deepcopy(verify_independent("R1 end=6: mr 6\nR2 end=12: inc *6\n"))
    mutated.declared["R2"] = 999
    mutated.findings.append(RefFinding(
        source_location="R2", rule_id="A6-declared", severity="error",
        message="injected"))
    mutated.steps[0].op = "zzz"
    _agree, diffs = compare_normalized(trace, mutated)
    assert any(d.startswith("declared consistency R2") for d in diffs)
    assert any(d.startswith("findings missing in engine") for d in diffs)
    assert any("step[0] op:" in d for d in diffs)


def _pattern(rounds):
    from crochet_checker.verification.parser import Pattern

    return Pattern(pid="unit", rounds=rounds)


def _round(rid, steps, declared=None, kind="joined", piece_start=False):
    from crochet_checker.verification.parser import Round

    return Round(rid=rid, kind=kind, declared_end=declared, steps=steps,
                 piece_start=piece_start)


def _step(name, **args):
    from crochet_checker.verification.parser import Step

    return Step(name=name, args=args, source="")


def test_step_semantics_invalid_counts_report_errors():
    from crochet_checker.verification.engine import _step_semantics

    assert _step_semantics(_step("mr", n=0), True) == (
        0, 0, False, "magic ring must produce >= 1 stitch")
    assert _step_semantics(_step("mr", n=6), True) == (0, 6, False, "")
    assert _step_semantics(_step("ch", n=0), True) == (
        0, 0, False, "foundation chain must produce >= 1 stitch")
    assert _step_semantics(_step("ch", n=4), True) == (0, 4, False, "")
    assert _step_semantics(_step("ch", n=1), False) == (1, 1, False, "")
    assert _step_semantics(_step("skip", n=0), False)[3] == (
        "skip must skip a positive number of stitches")
    assert _step_semantics(_step("multi_into", produce=0), False)[3] == (
        "multi_into must produce >= 1 stitch")
    assert _step_semantics(
        _step("multi_across", consume=0, produce=1), False)[3] == (
        "multi_across requires consume>=1 and produce>=1")
    assert _step_semantics(_step("rem", n=3), False) == (0, 0, False, "")
    consume, produce, unsupported, _err = _step_semantics(_step("frobnicate"), False)
    assert (consume, produce, unsupported) == (0, 0, True)


def test_execute_unsupported_operation_is_reported_not_passed():
    from crochet_checker.verification.engine import execute_pattern

    pattern = _pattern([
        _round("R1", [_step("mr", n=6)], declared=6, piece_start=True),
        _round("R2", [_step("frobnicate")], declared=6),
    ])
    trace = execute_pattern(pattern)
    assert trace.status == "UNSUPPORTED"
    assert any(f.rule_id == "A9-unsupported" for f in trace.findings)
    assert trace.steps[-1].status == "UNSUPPORTED"


def test_execute_rem_assertion_pass_and_fail():
    from crochet_checker.verification.engine import execute_pattern

    ok = _pattern([
        _round("R1", [_step("mr", n=6)], declared=6, piece_start=True),
        _round("R2", [_step("rem", n=6)] + [_step("sc")] * 6, declared=6),
    ])
    assert execute_pattern(ok).status == "VERIFIED_PASS"

    bad = _pattern([
        _round("R1", [_step("mr", n=6)], declared=6, piece_start=True),
        _round("R2", [_step("rem", n=3)] + [_step("sc")] * 6, declared=6),
    ])
    trace = execute_pattern(bad)
    # A failed remaining-stitch assertion is an execution error (the
    # executor cannot proceed as specified), with the expected/actual
    # counts recorded on the finding.
    assert trace.status == "EXECUTION_ERROR"
    remaining = [f for f in trace.findings if f.rule_id == "A5-remaining"]
    assert [(f.expected, f.actual) for f in remaining] == [(3, 6)]


def test_execute_multi_into_and_multi_across_counts():
    from crochet_checker.verification.engine import execute_pattern

    into = _pattern([
        _round("R1", [_step("mr", n=6)], declared=6, piece_start=True),
        _round("R2", [_step("multi_into", produce=3)] * 2,
               declared=6, kind="short_row"),
    ])
    trace = execute_pattern(into)
    assert trace.status == "VERIFIED_PASS", [f.message for f in trace.findings]
    assert trace.ending_count == 6

    across = _pattern([
        _round("R1", [_step("mr", n=6)], declared=6, piece_start=True),
        _round("R2", [_step("multi_across", consume=2, produce=3)] + [_step("sc")] * 4,
               declared=7, kind="short_row"),
    ])
    trace = execute_pattern(across)
    assert trace.status == "VERIFIED_PASS", [f.message for f in trace.findings]
    assert trace.ending_count == 7


def test_execute_skip_consumes_without_producing():
    from crochet_checker.verification.engine import execute_pattern

    pattern = _pattern([
        _round("R1", [_step("mr", n=6)], declared=6, piece_start=True),
        _round("R2", [_step("skip", n=2)] + [_step("sc")] * 4, declared=4),
    ])
    trace = execute_pattern(pattern)
    assert trace.status == "VERIFIED_PASS", [f.message for f in trace.findings]
    assert trace.ending_count == 4


def test_verify_text_unparseable_text_is_needs_review():
    # Work-order item 9: unreadable input returns NEEDS_REVIEW, never a
    # false ERROR.  This replaces the pre-F2 EXECUTION_ERROR expectation
    # (the 'parse' finding is unchanged); pattern-shaped failures still
    # return EXECUTION_ERROR — see the companion test below.
    from crochet_checker.verification.engine import verify_text

    trace = verify_text("just some prose\nwith no instructions at all\n")
    assert trace.status == "NEEDS_REVIEW"
    assert trace.findings[0].rule_id == "parse"


def test_verify_text_pattern_shaped_failure_is_execution_error():
    from crochet_checker.verification.engine import verify_text

    trace = verify_text("Round 1: (sc) x 999999999 (6)\n")
    assert trace.status == "EXECUTION_ERROR"
