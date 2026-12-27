"""Remaining reachable branches: engine adapter helpers, corpus report
verdicts and dimension diffs, production DSL parser errors, and the
unread-instruction notes paths.
"""

import re

import pytest

from crochet_checker.verification.engine import (
    _ordinal_chain_skip,
    _translate_natural_pattern,
    verify_text,
)


def test_ordinal_chain_skip_values():
    assert _ordinal_chain_skip("") is None
    assert _ordinal_chain_skip("sc in next st") is None
    assert _ordinal_chain_skip("sc in 2nd ch from hook") == 1
    assert _ordinal_chain_skip("sc in third ch from hook") == 2
    assert _ordinal_chain_skip("dc in 1st ch from hook") == 0
    assert _ordinal_chain_skip("sc in 4th chain from hook") == 3


def test_translate_natural_pattern_parser_failure_returns_none(monkeypatch):
    from crochet_checker.parser import CrochetParser

    def boom(self, text):
        raise RuntimeError("parser exploded")

    monkeypatch.setattr(CrochetParser, "parse", boom)
    assert _translate_natural_pattern("Round 1: sc (6)\n", pid="x") is None


def test_natural_skip_consumes_without_producing():
    result = verify_text(
        "Round 1: 6 sc into magic ring (6)\nRound 2: skip 2, sc 4 (4)\n"
    )
    assert result.status == "VERIFIED_PASS", [f.message for f in result.findings]
    assert result.ending_count == 4


def test_natural_magic_ring_without_stated_count():
    result = verify_text(
        "Round 1: 6 sc into magic ring\nRound 2: sc in each st around (6)\n"
    )
    assert result.status == "VERIFIED_PASS", [f.message for f in result.findings]
    assert result.ending_count == 6


def test_natural_skip_in_each_st_round_fails_declared_zero():
    result = verify_text(
        "Round 1: 6 sc into magic ring (6)\nRound 2: skip in each st around (0)\n"
    )
    assert result.status == "VERIFIED_FAIL"
    assert any(f.rule_id.startswith("A6") for f in result.findings)


def test_corpus_report_overall_verdict_branches():
    from crochet_checker.verification.corpus import CorpusReport, FixtureResult
    from crochet_checker.verification.models import Status

    assert CorpusReport(present=False).overall == Status.MISSING_INPUT.value
    assert CorpusReport(present=True, readable=False).overall == (
        Status.EXECUTION_ERROR.value)
    assert CorpusReport(present=True, readable=True).overall == (
        Status.EXECUTION_ERROR.value)

    passing = FixtureResult(
        fixture_id="f1", status=Status.VERIFIED_PASS.value,
        expected_status=Status.VERIFIED_PASS.value,
        actual_status=Status.VERIFIED_PASS.value,
        expected_ending=6, actual_ending=6)
    clean = CorpusReport(present=True, readable=True, results=[passing])
    assert clean.overall == Status.VERIFIED_PASS.value
    # Corpus-level errors are mandatory failures even when every
    # individual fixture passes.
    dirty = CorpusReport(
        present=True, readable=True, results=[passing], errors=["duplicate id"])
    assert dirty.overall == Status.VERIFIED_FAIL.value


def test_corpus_reference_dims_and_diff():
    from crochet_checker.verification.corpus import _diff_dims, _reference_dims
    from crochet_checker.verification.reference import verify_independent

    assert _reference_dims(None) is None
    ref = verify_independent("R1 end=6: mr 6\n")
    dims = _reference_dims(ref)
    assert dims["status"] == "VERIFIED_PASS"
    assert dims["ending_count"] == 6
    assert dims["per_round_endings"] == [6]

    assert _diff_dims({"status": "A"}, {"status": "A"}) == []
    assert _diff_dims({"status": "A"}, {"status": "B", "absent": 1}) == [
        "status: exp='B' got='A'"]


@pytest.mark.parametrize(
    "text, message",
    [
        ("R1: 3 sc\n", "number without operation"),
        ("R1: sc )\n", "unmatched ')'"),
        ("R1: sc ]\n", "unmatched ']'"),
        ("R1: sc *0\n", "repeat count must be >= 1"),
        ("R1: mr\n", "'mr' requires a stitch count"),
    ],
)
def test_production_dsl_parser_rejects_malformed_bodies(text, message):
    from crochet_checker.verification.parser import ParseError, parse_pattern

    with pytest.raises(ParseError, match=re.escape(message)):
        parse_pattern(text)


def test_production_dsl_parser_groups_and_commas():
    from crochet_checker.verification.parser import parse_pattern

    grouped = parse_pattern("R1: mr 6\nR2: (sc, inc) *2\n")
    assert len(grouped.rounds[1].steps) == 4
    comma = parse_pattern("R1: mr 6\nR2: sc, inc\n")
    assert [s.name for s in comma.rounds[1].steps] == ["sc", "inc"]


def test_production_dsl_parser_repeated_explicit_piece_restarts():
    from crochet_checker.verification.parser import parse_pattern

    pattern = parse_pattern("PIECE A:\nR1: mr 6\nR1: mr 6\n")
    assert [r.piece for r in pattern.rounds] == ["A", "A#2"]
    assert all(r.piece_start for r in pattern.rounds)


def test_unread_instruction_lines_when_parsing_fails(monkeypatch):
    import crochet_checker.parser.parser as legacy_parser_module
    from crochet_checker.verification.limits import unread_instruction_lines

    def boom(text):
        raise RuntimeError("no parse for you")

    monkeypatch.setattr(legacy_parser_module, "parse_pattern", boom)
    assert unread_instruction_lines("Round 1: sc (6)\n") == []


def test_unread_instruction_lines_reads_cinch_without_digit():
    from crochet_checker.verification.limits import unread_instruction_lines

    text = "Round 1: 6 sc into magic ring (6)\nCinch the sc shut.\n"
    assert unread_instruction_lines(text) == []
