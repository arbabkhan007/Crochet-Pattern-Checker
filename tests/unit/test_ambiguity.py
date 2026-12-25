"""Unit tests for the ambiguity classifier (spec §9, §18).

Core rule: an ambiguous instruction must not become an error; an unsupported
feature must not become a pass.
"""

from crochet_checker.semantic.ambiguity import (
    Classification,
    classify_or_not_assessed,
    classify_text,
)


def test_alternative_wording_is_ambiguous_not_error():
    issues = classify_text("Attach the head with 6 stitches or as desired.")
    classes = {i.classification for i in issues}
    assert Classification.AMBIGUOUS in classes
    assert Classification.CONFIRMED_ERROR not in classes


def test_approximate_is_ambiguous():
    issues = classify_text("Crochet approximately 10 rounds.")
    assert any(i.classification == Classification.AMBIGUOUS for i in issues)


def test_omitted_detail_is_underspecified_not_impossible():
    issues = classify_text("Sew the arms where appropriate, symmetrically.")
    assert any(i.classification == Classification.UNDERSPECIFIED for i in issues)
    assert not any(i.classification == Classification.CONFIRMED_ERROR for i in issues)


def test_unsupported_technique_is_not_passed():
    issues = classify_text("Work the yoke in Tunisian crochet.")
    assert issues, "unsupported technique must be flagged, not silently passed"
    # Spec §18: UNSUPPORTED is its own class — not a confirmed error, and
    # distinct from an underspecified omitted detail.
    assert all(i.classification == Classification.UNSUPPORTED for i in issues)
    assert Classification.UNDERSPECIFIED not in {
        i.classification for i in issues
    }


def test_different_component_totals_not_contradiction():
    text = ("Total of 24 stitches for the body. "
            "Total of 12 stitches for the head.")
    assert classify_or_not_assessed(text) != Classification.CONTRADICTION
    assert not any(i.classification == Classification.CONTRADICTION
                   for i in classify_text(text))


def test_different_units_not_contradiction():
    text = ("The yarn requirement is a total of 200 g. "
            "Work a total of 30 rounds.")
    assert not any(i.classification == Classification.CONTRADICTION
                   for i in classify_text(text))


def test_approximate_totals_stay_ambiguous():
    text = ("Approximately a total of 24 stitches. "
            "Work until a total of 30 stitches.")
    issues = classify_text(text)
    assert not any(i.classification == Classification.CONTRADICTION
                   for i in issues)
    assert any(i.classification == Classification.AMBIGUOUS for i in issues)


def test_same_component_conflicting_totals_caught():
    # False-negative regression: different phrasing, same identity.
    text = ("Altogether 20 stitches are worked. "
            "In total 24 stitches are needed.")
    assert classify_or_not_assessed(text) == Classification.CONTRADICTION


def test_same_component_same_unit_conflict_caught():
    text = ("The body has a total of 24 stitches. "
            "The body needs a total of 30 stitches.")
    issues = [i for i in classify_text(text)
              if i.classification == Classification.CONTRADICTION]
    assert issues
    assert issues[0].evidence


def test_contradiction_detected():
    issues = classify_text("Total of 24 stitches. Work until total of 30 stitches.")
    assert any(i.classification == Classification.CONTRADICTION for i in issues)


def test_no_evidence_is_not_assessed():
    assert classify_or_not_assessed("R1: mr 6") == Classification.NOT_ASSESSED


def test_precedence_contradiction_over_ambiguous():
    text = "Total of 24 stitches or so. Work until total of 30 stitches."
    assert classify_or_not_assessed(text) == Classification.CONTRADICTION
