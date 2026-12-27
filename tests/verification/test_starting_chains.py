"""Canonical-engine handling of starting (foundation) chains.

Regression tests for the disagreement where the legacy validator passed
``examples/scarf.txt`` and ``examples/tube_cowl.txt`` but ``verify_text``
reported VERIFIED_FAIL: a foundation chain in the same line as the first
worked stitches (``ch 20, sc in 2nd ch from hook, sc in each ch across``)
or joined straight into a ring (``ch 40, sl st to join``) was dropped or
counted as a single worked stitch, so every following row/round cascaded
to a wrong ending count.

Broken variants (wrong stated counts) are included on purpose: the fix
must calculate the real count and still fail those, with the actual
calculated number in the finding.
"""

from pathlib import Path

from crochet_checker.verification.engine import verify_text

EXAMPLES = Path(__file__).resolve().parents[2] / "examples"


def _findings(result, rule_prefix=None):
    return [
        f for f in result.findings
        if rule_prefix is None or f.rule_id.startswith(rule_prefix)
    ]


def test_scarf_example_verifies():
    result = verify_text((EXAMPLES / "scarf.txt").read_text())
    assert result.status == "VERIFIED_PASS", [f.message for f in result.findings]
    assert result.ending_count == 19


def test_tube_cowl_example_verifies():
    result = verify_text((EXAMPLES / "tube_cowl.txt").read_text())
    assert result.status == "VERIFIED_PASS", [f.message for f in result.findings]
    assert result.ending_count == 40


def test_second_chain_from_hook_skips_one():
    text = (
        "Row 1: ch 15, sc in 2nd ch from hook, sc in each ch across (14)\n"
        "Row 2: ch 1, turn, sc in each st across (14)\n"
    )
    result = verify_text(text)
    assert result.status == "VERIFIED_PASS", [f.message for f in result.findings]


def test_third_chain_from_hook_skips_two():
    text = (
        "Row 1: ch 21, sc in 3rd ch from hook, sc in each ch across (19)\n"
        "Row 2: ch 1, turn, sc in each st across (19)\n"
    )
    result = verify_text(text)
    assert result.status == "VERIFIED_PASS", [f.message for f in result.findings]


def test_third_chain_from_hook_word_form():
    text = "Row 1: ch 21, sc in third ch from hook, sc in each ch across (19)\n"
    result = verify_text(text)
    assert result.status == "VERIFIED_PASS", [f.message for f in result.findings]


def test_second_chain_wrong_declared_count_still_fails_with_actual():
    text = "Row 1: ch 20, sc in 2nd ch from hook, sc in each ch across (20)\n"
    result = verify_text(text)
    assert result.status == "VERIFIED_FAIL"
    declared = _findings(result, "A6")
    assert [(f.expected, f.actual) for f in declared] == [(20, 19)]


def test_third_chain_wrong_declared_count_still_fails_with_actual():
    text = "Row 1: ch 21, sc in 3rd ch from hook, sc in each ch across (18)\n"
    result = verify_text(text)
    assert result.status == "VERIFIED_FAIL"
    declared = _findings(result, "A6")
    assert [(f.expected, f.actual) for f in declared] == [(18, 19)]


def test_foundation_chain_joined_into_ring():
    text = (
        "Round 1: ch 32, sl st to join (32)\n"
        "Round 2: sc in each st around (32)\n"
        "Round 3: sc in each st around (32)\n"
    )
    result = verify_text(text)
    assert result.status == "VERIFIED_PASS", [f.message for f in result.findings]
    assert result.ending_count == 32


def test_foundation_chain_joined_into_ring_wrong_count_still_fails():
    text = "Round 1: ch 32, sl st to join (31)\nRound 2: sc in each st around (32)\n"
    result = verify_text(text)
    assert result.status == "VERIFIED_FAIL"
    declared = _findings(result, "A6")
    assert declared[0].expected == 31
    assert declared[0].actual == 32


def test_foundation_line_before_round_1_unheaded():
    text = (
        "Foundation: Ch 20 loosely. Join with sl st to first ch to form a ring. (20 sts)\n"
        "Round 1: sc in each st around (20)\n"
        "Round 2: sc in each st around (20)\n"
    )
    result = verify_text(text)
    assert result.status == "VERIFIED_PASS", [f.message for f in result.findings]


def test_foundation_line_under_a_heading_is_not_double_counted():
    text = (
        "## Cuff\n"
        "Foundation: Ch 20 loosely. Join with sl st to first ch to form a ring. (20 sts)\n"
        "Round 1: sc in each st around (20)\n"
        "Round 2: sc in each st around (20)\n"
    )
    result = verify_text(text)
    assert result.status == "VERIFIED_PASS", [f.message for f in result.findings]
    assert result.ending_count == 20


def test_foundation_line_with_wrong_stated_count_fails():
    text = (
        "Foundation: Ch 20. Join with sl st to first ch to form a ring. (19 sts)\n"
        "Round 1: sc in each st around (20)\n"
    )
    result = verify_text(text)
    assert result.status == "VERIFIED_FAIL"
    declared = _findings(result, "A6")
    assert (declared[0].expected, declared[0].actual) == (19, 20)
    assert declared[0].source_location == "Foundation"


def test_turning_chain_is_not_a_foundation_chain():
    # Row 2 starts with a ch-1 turning chain; it must be consumed as part
    # of row 2 (which still ends with 11), not treated as a new foundation
    # chain that resets the count.
    text = (
        "Row 1: ch 12, sc in 2nd ch from hook, sc in each ch across (11)\n"
        "Row 2: ch 1, turn, sc in each st across (11)\n"
        "Row 3: ch 1, turn, sc in each st across (11)\n"
    )
    result = verify_text(text)
    assert result.status == "VERIFIED_PASS", [f.message for f in result.findings]


def test_turning_chain_row_with_wrong_declared_count_still_fails():
    text = (
        "Row 1: ch 12, sc in 2nd ch from hook, sc in each ch across (11)\n"
        "Row 2: ch 1, turn, sc in each st across (10)\n"
    )
    result = verify_text(text)
    assert result.status == "VERIFIED_FAIL"
    declared = _findings(result, "A6")
    assert any(f.expected == 10 and f.actual == 11 for f in declared)


def test_split_sentence_foundation_row():
    # Same construction as the scarf, written as separate sentences.
    text = (
        "Row 1: ch 20. Sc in 2nd ch from hook. Sc in each ch across. (19)\n"
        "Row 2: ch 1, turn, sc in each st across (19)\n"
    )
    result = verify_text(text)
    assert result.status == "VERIFIED_PASS", [f.message for f in result.findings]
