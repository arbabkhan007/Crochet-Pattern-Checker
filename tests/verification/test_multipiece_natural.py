"""Multipiece regression tests.

A multipiece pattern stopped failing badly only when the checker stopped
treating concatenated pieces as one continuous piece:

* the canonical DSL engine resets stitch state at each piece boundary
  (explicit ``PIECE`` headers, or an R1 restart in concatenated DSL), and
  the independent reference verifier agrees;
* natural-language multipiece text is translated piece-by-piece into the
  canonical engine instead of aborting the DSL parser on the first prose
  line;
* ordinary pattern wording that used to false-positive is classified
  correctly: spatial "around", the scarf phrase "second ch from hook",
  abbreviation definition lines, plural assembly names ("ears"/"arms"
  for EAR/ARM headings), and the tool "yarn needle".
"""

from crochet_checker.api.client import check_pattern_sync
from crochet_checker.parser.parser import parse_instruction
from crochet_checker.semantic.ambiguity import classify_text
from crochet_checker.validation import validate_pattern
from crochet_checker.validation.audit_rules import GlossaryLinter
from crochet_checker.verification.engine import verify_text
from crochet_checker.verification.reference import (
    compare_normalized,
    verify_independent,
)
from crochet_checker.verification.stages import references

AUTO_RESET_DSL = (
    "R1 end=6: mr 6\n"
    "R2 end=12: inc *6\n"
    "R1 end=6: mr 6\n"
    "R2 end=12: inc *6\n"
)

EXPLICIT_PIECES_DSL = (
    "PIECE HEAD\n"
    "R1 end=6: mr 6\n"
    "R2 end=12: inc *6\n"
    "PIECE EAR\n"
    "R1 end=6: mr 6\n"
    "R2 end=12: inc *6\n"
)

# Synthetic multipiece pattern carrying every trigger from a real failure:
# title/materials/abbreviations prose, singular piece headings with plural
# assembly references, "each st around" rounds, a yarn-needle material, and
# a foundation-chain scarf worked "in second ch from hook".
MINI_PATTERN = """\
MINI BEAR
US terms. Worked in continuous rounds unless stated.

MATERIALS
Worsted weight yarn: brown (50 yd)
Fiberfill, yarn needle

ABBREVIATIONS
sc = single crochet
inc = increase (2 sc in one stitch)
dec = invisible decrease
st = stitch

HEAD
Round 1: 6 sc into magic ring (6)
Round 2: inc x 6 (12)
Round 3: sc in each st around (12)

EAR
Round 1: 6 sc into magic ring (6)
Round 2: inc x 6 (12)
Round 3: sc in each st around (12)

SCARF
Ch 5.
Row 1: sc in second ch from hook and in each ch across (4)
Row 2-3: ch 1, turn, sc in each st across (4)

MAKING UP
Make 1 head and 2 ears and 1 scarf.
Sew ears to the top of the head.
Tie the scarf around the neck.
"""


def test_concatenated_pieces_reset_state_in_canonical_engine():
    trace = verify_text(AUTO_RESET_DSL, pid="auto-reset")
    assert trace.status == "VERIFIED_PASS", trace.findings
    assert trace.ending_count == 12
    sources = [s.source_location for s in trace.steps]
    assert "piece2/R1:op0" in sources


def test_explicit_piece_headers_reset_state_in_canonical_engine():
    trace = verify_text(EXPLICIT_PIECES_DSL, pid="explicit-pieces")
    assert trace.status == "VERIFIED_PASS", trace.findings
    assert trace.ending_count == 12
    sources = [s.source_location for s in trace.steps]
    assert "EAR/R1:op0" in sources


def test_reference_verifier_agrees_on_multipiece_dsl():
    for dsl, pid in ((AUTO_RESET_DSL, "auto-reset"), (EXPLICIT_PIECES_DSL, "explicit")):
        agree, diffs = compare_normalized(
            verify_text(dsl, pid=pid), verify_independent(dsl, pid=pid))
        assert agree, diffs


def test_malformed_dsl_still_execution_error_not_reinterpreted():
    trace = verify_text("R1: mr 6\nR2: (sc, inc *3", pid="bad-dsl")
    assert trace.status == "EXECUTION_ERROR"


def test_natural_multipiece_pattern_executes_in_canonical_engine():
    trace = verify_text(MINI_PATTERN, pid="mini-bear")
    assert trace.status == "VERIFIED_PASS", trace.findings
    assert trace.ending_count == 4  # scarf's final row


def test_natural_multipiece_pattern_via_python_api_is_not_parse_failure():
    result = check_pattern_sync(MINI_PATTERN, pid="mini-bear")
    assert result["engine_status"] == "VERIFIED_PASS"
    rule_ids = [f.get("rule_id") for f in result["findings"] if isinstance(f, dict)]
    assert "parse" not in rule_ids
    assert "SEM-AMBIGUOUS" not in rule_ids


def test_legacy_validator_accepts_synthetic_multipiece_pattern():
    from crochet_checker.parser import CrochetParser

    report = validate_pattern(CrochetParser().parse(MINI_PATTERN))
    assert report.valid, (report.errors, report.not_checked)
    assert report.errors == []


def test_second_chain_abbreviated_form_parses_cleanly():
    instruction = parse_instruction(
        "sc in second ch from hook and in each ch across")
    assert instruction.operations
    assert instruction.operations[0].into_stitch == "each_chain"
    assert instruction.parse_warnings == []
    assert instruction.is_ambiguous is False


def test_glossary_linter_does_not_flag_ordinal_words():
    text = MINI_PATTERN
    findings = GlossaryLinter().lint(text)
    assert not any("'second'" in f for f in findings), findings


def test_assembly_references_match_plural_names_to_singular_headings():
    assert references(MINI_PATTERN) == []
    text = "EAR\nRound 1: 6 sc into magic ring (6)\n\nMAKING UP\nSew ears to the top.\n"
    assert references(text) == []


def test_spatial_around_is_not_ambiguous_but_approximate_around_is():
    spatial = "Round 3: sc in each st around (12)"
    assert not [i for i in classify_text(spatial) if i.code == "SEM-AMBIGUOUS"]
    approximate = "Crochet around 10 rounds."
    assert any(i.code == "SEM-AMBIGUOUS" for i in classify_text(approximate))
