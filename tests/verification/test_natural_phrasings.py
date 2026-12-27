"""Regression tests for natural-pattern phrasings that used to false-error.

Covers, end to end (canonical engine + legacy validator):

* "Inc in each st" means the same as "Inc in each st around";
* bracketed round labels ("Rnd 2-4 (ribbed cuff):") and join sentences
  ("Join with sl st to first sc.") neither consume stitches nor register
  as undefined abbreviations;
* piece headings with bracketed notes ("HEAD (cream)") start pieces;
* a repeat that needs more stitches than exist says so, instead of
  claiming the leftover modulo remainder is left unworked;
* user-facing count messages agree grammatically ("only 1 is available",
  "requires 1 stitch"), the CLI summary table is never empty, and empty
  finding locations are not rendered as "[]".
"""

import pytest

from crochet_checker.cli import _display, _finding_location
from crochet_checker.parser import CrochetParser
from crochet_checker.validation import validate_pattern
from crochet_checker.validation.audit_rules import audit_findings
from crochet_checker.verification.engine import verify_text
from crochet_checker.verification.timeout import run_isolated_engine_many


def _legacy_errors(text):
    return [str(getattr(e, "message", e)) for e in validate_pattern(text).errors]


# --- "Inc in each st" == "Inc in each st around" ----------------------------

@pytest.mark.parametrize(
    "phrase",
    ["Inc in each st", "Inc in each st around", "inc in each stitch"],
)
def test_inc_in_each_st_phrasings_agree(phrase):
    text = f"HEAD\nRnd 1: 6 sc in MR [6]\nRnd 2: {phrase} [12]\n"
    trace = verify_text(text, pid="inc-each")
    assert trace.status == "VERIFIED_PASS", trace.findings
    assert trace.ending_count == 12
    assert _legacy_errors(text) == []


# --- bracketed labels, join sentences, abbreviation audit -------------------

CUFF_TEXT = """\
CUFF (Cuff Color)
Foundation: Ch 20 loosely. Join with sl st to first ch to form a ring. (20 sts)
Rnd 1 (setup): Ch 1, sc in each ch around. Join with sl st to first sc. (20)
Rnd 2-4 (ribbed cuff): Ch 1, working in BLO, sc in each st around. Join with sl st to first sc. (20)
"""


def test_bracketed_labels_and_join_sentences_do_not_consume():
    trace = verify_text(CUFF_TEXT, pid="cuff")
    assert trace.status == "VERIFIED_PASS", trace.findings
    assert trace.ending_count == 20
    assert _legacy_errors(CUFF_TEXT) == []


def test_bracketed_label_words_are_not_undefined_abbreviations():
    errors, _warnings = audit_findings(CUFF_TEXT)
    for word in ("setup", "ribbed", "cuff"):
        assert not any(f"'{word}'" in e for e in errors), errors


def test_continuation_section_inherits_previous_count():
    text = CUFF_TEXT + """
LEG (Main Color)
Rnd 5: Ch 1, sc in each st around. Join with sl st. (20)
Rnd 6-10: Ch 1, sc in each st around. Join with sl st. (20)
"""
    trace = verify_text(text, pid="cuff-leg")
    assert trace.status == "VERIFIED_PASS", trace.findings
    assert trace.ending_count == 20


# --- piece headings with bracketed notes ------------------------------------

HEAD_TEXT = """\
HEAD (cream)
Rnd 1: 6 sc in MR [6]
Rnd 2: Inc in each st around [12]

BODY (cream)
Rnd 1: 6 sc in MR [6]
Rnd 2: Inc in each st around [12]

Sew head to body.
"""


def test_piece_heading_with_note_starts_the_piece():
    trace = verify_text(HEAD_TEXT, pid="head-note")
    assert trace.status == "VERIFIED_PASS", trace.findings
    errors = _legacy_errors(HEAD_TEXT)
    assert errors == [], errors
    names = [piece.name for piece in CrochetParser().parse(HEAD_TEXT).pieces]
    assert "HEAD" in names and "BODY" in names


def test_make_count_heading_with_note_starts_the_piece():
    text = (
        "HORNS make 2 (dark brown/gray)\n"
        "Rnd 1: 4 sc in MR [4]\n"
        "Rnd 2: (sc 1, inc) x 2 [6]\n"
    )
    from crochet_checker.parser.parser import detect_pattern_pieces
    assert [b["name"] for b in detect_pattern_pieces(text)] == ["HORNS"]
    trace = verify_text(text, pid="horns")
    assert trace.status == "VERIFIED_PASS", trace.findings


def test_foundation_chain_then_worked_row_in_one_line():
    text = (
        "EARS make 2 (worked flat)\n"
        "Row 1: ch 7, sc 6 starting in 2nd ch from hook [6]\n"
        "Row 2: ch 1, turn, dec, sc 2, dec [4]\n"
        "Row 3: ch 1, turn, sc in each of the 4 sts [4]\n"
        "Row 4: ch 1, turn, dec, dec [2]\n"
    )
    trace = verify_text(text, pid="ears")
    assert trace.status == "VERIFIED_PASS", trace.findings


# --- repeat over-consumption wording -----------------------------------------

def test_repeat_needing_more_stitches_says_so():
    text = "Round 1: 18 sc in MR (18)\nRound 2: (2 sc, dec) x 6 (18)\n"
    _errors, warnings = audit_findings(text)
    assert any(
        "Repeat over-consumption" in w and "needs 6 more" in w for w in warnings
    ), warnings
    assert not any("left unworked" in w for w in warnings), warnings
    # The pattern itself still fails closed everywhere.
    assert verify_text(text, pid="over").status == "VERIFIED_FAIL"


def test_repeat_leaving_a_remainder_still_warns_unworked():
    text = "Round 1: 20 sc in MR (20)\nRound 2: (sc, dec) x 6 (12)\n"
    _errors, warnings = audit_findings(text)
    assert any("left unworked" in w for w in warnings), warnings


# --- message grammar + CLI tidiness -------------------------------------------

def test_only_one_is_available_grammar():
    errors = _legacy_errors(
        "Round 1: 1 sc in MR (1)\nRound 2: (sc, dec) x 2 (2)\n")
    assert any("only 1 is available" in e for e in errors), errors
    assert not any("1 are available" in e for e in errors), errors


def test_engine_requires_one_stitch_grammar():
    trace = verify_text("R1 end=1: mr 1\nR2 end=1: sc sc", pid="grammar")
    messages = [f.message for f in trace.findings]
    assert any("requires 1 stitch but only 0 were available" in m
               for m in messages), messages


class _FakeFinding:
    def __init__(self, location):
        self.location = location


def test_finding_location_omits_empty_brackets():
    assert _finding_location(_FakeFinding("")) == ""
    assert _finding_location(_FakeFinding([])) == ""
    assert _finding_location(_FakeFinding(None)) == ""
    assert _finding_location(_FakeFinding(["Line 3"])) == "[Line 3] "
    assert _finding_location(_FakeFinding("Line 3")) == "[Line 3] "


def test_cli_summary_table_is_never_empty(capsys):
    report = validate_pattern(
        "HEAD\nRnd 1: 18 sc in MR [18]\nRnd 2: (2 sc, dec) x 6 [18]\n")
    _display(report)
    out = capsys.readouterr().out
    assert "Summary" in out
    assert ("Transitions" in out or "Stitch Counts" in out or "Overall" in out)
    assert "[]" not in out


# --- batched isolated engine ---------------------------------------------------

def test_run_isolated_engine_many_agrees_with_api():
    texts = [
        "R1: mr 6\nR2: inc *6",
        "R1: mr 6\nR2: sc *6",
        "R1: mr 8\nR2: dec *4",
    ]
    results = run_isolated_engine_many(texts, exec_timeout=10.0, spawn=True)
    assert [r.status for r in results] == ["SUCCESS"] * len(texts)
    for text, result in zip(texts, results, strict=True):
        api = verify_text(text, pid="many")
        assert result.verdict == api.status
        assert result.payload == api.ending_count
        assert result.trace == [s.to_dict() for s in api.steps]
        assert result.orphan_processes == 0
