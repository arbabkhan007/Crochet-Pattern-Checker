"""Count traces separate computed, declared, and explicitly assumed values."""

import json

from crochet_checker.validation.validator import validate_pattern


def test_verified_counts_keep_calculated_and_declared_values_separate():
    text = (
        "Round 1: 6 sc into magic ring (6)\n"
        "Round 2: inc x 6 (12)\n"
        "Round 3: (sc, inc) x 6 (18)\n"
    )
    report = validate_pattern(text)
    trace = report.to_dict()["count_assessments"]

    assert [item["actual_count"] for item in trace] == [6, 12, 18]
    assert [item["declared_count"] for item in trace] == [6, 12, 18]
    assert [item["assumed_count"] for item in trace] == [None, None, None]
    assert {item["calculation_state"] for item in trace} == {"verified"}
    json.dumps(report.to_dict())


def test_declared_mismatch_does_not_seed_a_later_context_count():
    text = (
        "Round 1: 6 sc into magic ring (7)\n"
        "Round 2: inc in each st around (12)\n"
    )
    trace = validate_pattern(text).to_dict()["count_assessments"]

    assert trace[0]["actual_count"] == 6
    assert trace[0]["declared_count"] == 7
    assert trace[0]["assumed_count"] is None
    assert trace[0]["calculation_state"] == "declared_mismatch"
    assert trace[1]["incoming_count"] is None
    assert trace[1]["actual_count"] is None
    assert trace[1]["declared_count"] == 12
    assert trace[1]["assumed_count"] == 12
    assert trace[1]["calculation_state"] == "assumed_from_declaration"


def test_unparsed_declared_count_is_visibly_assumed_and_propagated():
    text = (
        "Round 1: 6 sc into magic ring (6)\n"
        "Round 2: puff stitch in each st around (12)\n"
        "Round 3: sc in each st around (12)\n"
    )
    report = validate_pattern(text)
    trace = report.to_dict()["count_assessments"]

    assert report.overall_status == "NEEDS_REVIEW"
    assert trace[1]["actual_count"] is None
    assert trace[1]["declared_count"] == 12
    assert trace[1]["assumed_count"] == 12
    assert trace[1]["calculation_state"] == "assumed_from_declaration"
    assert trace[2]["incoming_count"] == 12
    assert trace[2]["incoming_count_assumed"] is True
    assert trace[2]["actual_count"] == 12
    assert trace[2]["assumed_count"] == 12
    assert trace[2]["calculation_state"] == "assumed_from_declaration"
    assert any("puff stitch" in note for note in report.not_checked)


def test_context_dependent_count_without_a_basis_is_not_calculated():
    text = "Round 1: inc in each st around\n"
    trace = validate_pattern(text).to_dict()["count_assessments"]

    assert len(trace) == 1
    assert trace[0]["actual_count"] is None
    assert trace[0]["declared_count"] is None
    assert trace[0]["assumed_count"] is None
    assert trace[0]["calculation_state"] == "context_unavailable"


def test_repeated_round_numbers_start_a_new_component_count_context():
    text = (
        "Head\nRound 1: 6 sc into magic ring (6)\n"
        "Body\nRound 1: 6 sc into magic ring (6)\n"
    )
    trace = validate_pattern(text).to_dict()["count_assessments"]

    assert [item["number"] for item in trace] == [1, 1]
    assert [item["incoming_count"] for item in trace] == [None, None]
    assert [item["actual_count"] for item in trace] == [6, 6]
    assert [item["calculation_state"] for item in trace] == ["verified", "verified"]


def test_skipped_round_breaks_context_instead_of_reusing_an_old_count():
    text = (
        "Round 1: 6 sc into magic ring (6)\n"
        "Round 3: inc in each st around (12)\n"
    )
    report = validate_pattern(text)
    trace = report.to_dict()["count_assessments"]

    assert report.overall_status == "NEEDS_REVIEW"
    assert trace[1]["incoming_count"] is None
    assert trace[1]["actual_count"] is None
    assert trace[1]["assumed_count"] == 12
    assert trace[1]["calculation_state"] == "assumed_from_declaration"
    assert any("intervening operations are not inferred" in note for note in trace[1]["notes"])


def test_skipped_round_is_reviewed_even_when_the_current_count_is_literal():
    text = (
        "Round 1: 6 sc into magic ring (6)\n"
        "Round 3: 6 sc (6)\n"
    )
    report = validate_pattern(text)

    assert report.overall_status == "NEEDS_REVIEW"
    assert report.not_checked == [
        "Line 2: numbering skips; intervening row/round operations were not assessed."
    ]
    assert report.findings[0].rule_id == "CPC.COUNT.NUMBERING_GAP_REVIEW"
    assert report.findings[0].severity == "review"


def test_identical_source_lines_keep_distinct_line_attribution():
    text = (
        "Round 1: 6 sc into magic ring (6)\n"
        "Round 1: 6 sc into magic ring (6)\n"
    )
    trace = validate_pattern(text).to_dict()["count_assessments"]

    assert [item["source_line_number"] for item in trace] == [1, 2]
