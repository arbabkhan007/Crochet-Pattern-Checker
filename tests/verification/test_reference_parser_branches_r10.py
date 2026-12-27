"""Round-10 branch tests for the independent reference verifier and the
canonical verification parser.

Covered: explicit-piece segment allocation in the reference parser
(reference.py:223), the reference foundation-chain return (reference.py:313),
per-field divergence reporting in ``compare_normalized``
(reference.py:440/452/456/458/500), and the group-closing return in the
canonical parser body parser (parser.py:175).

Honestly unreachable (documented, not faked):
- parser.py:175 (rparen-kind return): shadowed by the loop-top
  ``if kind in end_types: return`` (line 118) — a ')' inside a group is
  caught there; outside a group it raises at line 176. The group test below
  covers the real 118-119 return path.
- parser.py:183 (loop fallthrough): every token kind the tokenizer can
  produce is dispatched above it.
- parser.py:222 / reference.py:201 (malformed PIECE header): the line is
  stripped before matching and punctuation-only names sanitise to "_", so
  the empty-name guard can never fire.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from crochet_checker.verification.parser import ParseError, parse_pattern
from crochet_checker.verification.reference import (
    RefParseError,
    compare_normalized,
    ref_parse_pattern,
    verify_independent,
)


# ---------------------------------------------------------------------------
# reference parser: explicit-piece segment (reference.py:223)
# ---------------------------------------------------------------------------

def test_reference_explicit_piece_second_r1_gets_new_segment():
    pattern = ref_parse_pattern("PIECE A\nR1: mr 6\nR1: mr 4\n", pid="r10-ref")
    assert [(r.rid, r.piece) for r in pattern.rounds] == [("R1", "A"), ("R1", "A#2")]
    assert all(r.piece_start for r in pattern.rounds)


def test_reference_piece_header_punctuation_name_sanitises():
    # Punctuation-only name sanitises to "_" (truthy), so no RefParseError.
    pattern = ref_parse_pattern("PIECE !!!\nR1: mr 6\n", pid="r10-ref")
    assert pattern.rounds[0].piece == "_"


def test_reference_malformed_header_raises():
    with pytest.raises(RefParseError):
        ref_parse_pattern("bogus line\n", pid="r10-ref")


# ---------------------------------------------------------------------------
# reference foundation chain (reference.py:313)
# ---------------------------------------------------------------------------

def test_reference_foundation_chain():
    result = verify_independent("R1: ch 6\n", pid="r10-ref")
    assert result.status == "VERIFIED_PASS"
    assert result.ending_count == 6


# ---------------------------------------------------------------------------
# canonical parser: group closing returns to the caller (parser.py:118-119;
# the rparen-kind return at 175 is shadowed by the end_types check)
# ---------------------------------------------------------------------------

def test_canonical_parser_group_expands_repeats():
    pattern = parse_pattern("R1: mr 6\nR2: (sc, inc) *2\n", pid="r10-parse")
    names = [s.name for r in pattern.rounds for s in r.steps]
    assert names == ["mr", "sc", "inc", "sc", "inc"]


def test_canonical_parser_unmatched_rparen_raises():
    with pytest.raises(ParseError):
        parse_pattern("R1: mr 6\nR2: sc ) 3\n", pid="r10-parse")


# ---------------------------------------------------------------------------
# compare_normalized divergence reporting (reference.py:440/452/456/458/500)
# ---------------------------------------------------------------------------

def _engine_step(**over):
    base = dict(
        operation="sc", consume=1, produce=1, available_after=5,
        source_location="R1:op0",
    )
    base.update(over)
    return SimpleNamespace(**base)


def _ref_step(**over):
    base = dict(op="sc", consume=1, produce=1, remaining=5, source="R1:op0")
    base.update(over)
    return SimpleNamespace(**base)


def _engine_trace(steps, findings=()):
    return SimpleNamespace(
        status="VERIFIED_PASS", ending_count=6, steps=list(steps),
        findings=[
            SimpleNamespace(source_location=s, rule_id=r, severity="error")
            for s, r in findings
        ],
    )


def _independent(steps, findings=()):
    return SimpleNamespace(
        status="VERIFIED_PASS", ending_count=6, steps=list(steps),
        rounds=[SimpleNamespace(rid="R1", ending=1)],
        declared={}, findings=[
            SimpleNamespace(source_location=s, rule_id=r, severity="error")
            for s, r in findings
        ],
    )


def test_compare_normalized_agrees_on_equal_traces():
    agree, diffs = compare_normalized(
        _engine_trace([_engine_step()]), _independent([_ref_step()])
    )
    assert agree, diffs
    assert diffs == []


def test_compare_normalized_reports_op_mismatch():
    agree, diffs = compare_normalized(
        _engine_trace([_engine_step(operation="dc")]), _independent([_ref_step()])
    )
    assert not agree
    assert any("step[0] op: engine=dc ref=sc" in d for d in diffs), diffs


def test_compare_normalized_reports_produce_mismatch():
    agree, diffs = compare_normalized(
        _engine_trace([_engine_step(produce=2)]), _independent([_ref_step()])
    )
    assert not agree
    assert any("step[0] produce: engine=2 ref=1" in d for d in diffs), diffs


def test_compare_normalized_reports_remaining_mismatch():
    agree, diffs = compare_normalized(
        _engine_trace([_engine_step(available_after=4)]), _independent([_ref_step()])
    )
    assert not agree
    assert any("step[0] remaining: engine=4 ref=5" in d for d in diffs), diffs


def test_compare_normalized_reports_source_mismatch():
    agree, diffs = compare_normalized(
        _engine_trace([_engine_step(source_location="R1:op9")]),
        _independent([_ref_step()]),
    )
    assert not agree
    assert any("step[0] source: engine=R1:op9 ref=R1:op0" in d for d in diffs), diffs


def test_compare_normalized_reports_findings_mismatch():
    eng = _engine_trace([_engine_step()], findings=[])
    ref = _independent([_ref_step()], findings=[("R1:op0", "A1-conservation")])
    agree, diffs = compare_normalized(eng, ref)
    assert not agree
    assert any("findings missing in engine" in d and "A1-conservation" in d for d in diffs), diffs


def test_compare_normalized_reports_status_mismatch():
    eng = _engine_trace([_engine_step()])
    eng.status = "VERIFIED_FAIL"
    agree, diffs = compare_normalized(eng, _independent([_ref_step()]))
    assert not agree
    assert any("status: engine=VERIFIED_FAIL ref=VERIFIED_PASS" in d for d in diffs), diffs


def test_compare_normalized_reports_ending_mismatch():
    ref = _independent([_ref_step()])
    ref.ending_count = 99
    agree, diffs = compare_normalized(_engine_trace([_engine_step()]), ref)
    assert not agree
    assert any("ending: engine=6 ref=99" in d for d in diffs), diffs


def test_compare_normalized_reports_step_count_mismatch():
    agree, diffs = compare_normalized(
        _engine_trace([_engine_step()]),
        _independent([_ref_step(), _ref_step(source="R1:op1")]),
    )
    assert not agree
    assert any("step count: engine=1 ref=2" in d for d in diffs), diffs


def test_compare_normalized_reports_consume_mismatch():
    agree, diffs = compare_normalized(
        _engine_trace([_engine_step(consume=2)]), _independent([_ref_step()])
    )
    assert not agree
    assert any("step[0] consume: engine=2 ref=1" in d for d in diffs), diffs


def test_compare_normalized_reports_findings_missing_in_reference():
    eng = _engine_trace([_engine_step()], findings=[("R1:op0", "A9-unsupported")])
    agree, diffs = compare_normalized(eng, _independent([_ref_step()]))
    assert not agree
    assert any("findings missing in reference" in d and "A9-unsupported" in d
               for d in diffs), diffs
