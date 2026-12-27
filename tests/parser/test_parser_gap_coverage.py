"""Behaviour tests for parser modules that had little coverage."""

import pytest

from crochet_checker.parser.ast_builder import ASTBuilder, ConstructionMode
from crochet_checker.parser.glossary import GlossaryPrePassExtractor
from crochet_checker.parser.lexer import Lexer
from crochet_checker.parser.sanitizer import MarkdownFrontmatterSanitizer as Sanitizer
from crochet_checker.parser.unroller import RecursiveLoopUnroller, Unroller
from crochet_checker.verification.axioms import AXIOMS, list_axioms

DOC = """# Toy

## Abbreviations
sc: single crochet
inc - increase

## Rounds
Piece 1 worked in rows
Row 1: 6 sc in next st, 2 dc (8 sts)
Piece 2
Round 1: 6 sc into magic ring (6)
"""


def test_ast_builds_pieces_rounds_and_counts():
    ast = ASTBuilder().build(DOC)
    assert len(ast.pieces) == 2
    first = ast.get_piece(ast.pieces[0].name.upper())
    assert first.construction_mode == ConstructionMode.ROWS
    row = first.get_round(1)
    assert row.stitch_count == 8
    assert [(i.stitch_type, i.count) for i in row.instructions] == [("sc", 6), ("dc", 2)]
    assert row.instructions[0].target == "next st"
    assert first.get_round(99) is None
    assert ast.get_piece("missing") is None


def test_ast_uses_a_default_piece_without_headers():
    ast = ASTBuilder().build("## Instructions\nRound 1: 6 sc (6)\n")
    assert [p.name for p in ast.pieces] == ["Main"]
    assert ast.pieces[0].get_round(1).stitch_count == 6


@pytest.mark.parametrize(
    "text, total",
    [
        ("*1 sc, 2 sc* repeat 3 times", 9),
        ("*1 sc* rep 2 times", 2),
        ("*2 dc* around", 12),
    ],
)
def test_unroller_counts_star_repeats(text, total):
    assert Unroller().calculate_stitch_count(text) == total


def test_unroller_tree_and_corner_checks():
    unroller = Unroller()
    nodes = unroller.parse_repeat_tree("*1 sc* repeat 4 times")
    assert [(n.count, n.content, n.children) for n in nodes] == [(4, "1 sc", [])]
    text = "sc in ch-2 sp, sc in ch-3 sp"
    assert unroller.validate_corners(text, ["ch_sp_2", "ch_sp_3"]) == []
    assert "CornerMismatchError" in unroller.validate_corners(text, ["ch_sp_2", "ch_sp_1"])[0]
    assert "canvas ended" in unroller.validate_corners(text, ["ch_sp_2"])[0]


@pytest.mark.parametrize(
    "text, total",
    [
        ("*sc, dc* repeat 3 times", 6),
        ("[2 sc, dc] twice", 6),
        ("(sc) thrice", 3),
        ("2 sc and 3 dc", 5),
        ("sc 4, ch 2", 4),
        ("sc twice", 2),
    ],
)
def test_recursive_unroller_totals(text, total):
    unroller = RecursiveLoopUnroller()
    ops = unroller.unroll(text)
    assert unroller.count_total_stitches(ops) == total
    assert unroller.validate_unrolling(text, ops) == []


def test_recursive_unroller_warnings_and_depth_limit():
    unroller = RecursiveLoopUnroller()
    assert unroller.validate_unrolling("", []) == ["No operations found after unrolling"]
    ops = unroller.unroll("12 sc")
    assert "Large repeat count" in unroller.validate_unrolling("12 sc", ops)[0]
    assert unroller.to_flat_string(ops) == "12 sc"
    unroller.max_recursion_depth = 0
    with pytest.raises(RecursionError):
        unroller.unroll("(sc) twice")


def test_glossary_extracts_and_reports_undefined():
    glossary = GlossaryPrePassExtractor()
    table = glossary.extract("Special Stitches\nbob: 3 dc together\npc - 5 dc popcorn\n")
    assert set(table) == {"bob", "pc"}
    assert glossary.is_defined("bob")
    assert glossary.lookup("pc").definition == "5 dc popcorn"
    assert glossary.lookup("zz") is None
    assert "xyz" in glossary.validate_pattern_references("xyz in next st")
    assert "bob" not in glossary.validate_pattern_references("bob in next st")


def test_lexer_and_sanitizer_keep_instructions():
    lexer = Lexer()
    sections = lexer.tokenize(DOC)
    assert lexer.isolate_glossary(sections)["sc"] == "single crochet"
    assert len(lexer.isolate_instructions(sections)) == 2
    sanitizer = Sanitizer()
    assert len(sanitizer.extract_round_markers("Round 1: sc\nhello\nRow 2: dc")) == 2
    clean, removed = sanitizer.sanitize("```\ncode\n```\nRound 1: 6 sc (6)\n")
    assert "Round 1" in clean and "code" not in clean
    assert any("code" in block for block in removed)


def test_axioms_are_complete_and_copied():
    listed = list_axioms()
    assert [a.axiom_id for a in listed] == [f"A{i}" for i in range(1, 13)]
    listed.clear()
    assert len(AXIOMS) == 12


def test_instructions_heading_is_an_instructions_section():
    sections = Lexer().tokenize("## Instructions\nPiece 1\nRound 1: 6 sc (6)\n")
    assert sections[0].section_type == "instructions"
