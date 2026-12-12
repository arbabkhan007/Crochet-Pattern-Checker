"""Regression tests for actual-count execution and additive reporting."""

import json

from crochet_checker.parser.parser import parse_instruction
from crochet_checker.validation.reporter import PatternReporter
from crochet_checker.validation.text_counts import validate_stitch_counts_text
from crochet_checker.validation.validator import PatternValidator, validate_pattern


def _row(report, label, number, component="Pattern"):
    key = "row" if label.lower() == "row" else "round"
    return next(
        item
        for item in report.row_by_row
        if item["component"] == component and item.get(key) == number
    )


def test_second_chain_from_hook_forms_are_contextual_without_warnings():
    for text in (
        "sc in 2nd ch from hook and across",
        "sc in second chain from hook and each chain across",
    ):
        instruction = parse_instruction(text)
        assert len(instruction.operations) == 1
        operation = instruction.operations[0]
        assert operation.stitch_type.value == "single_crochet"
        assert operation.count == 1
        assert operation.into_stitch == "each_chain"
        assert instruction.parse_warnings == []
        assert instruction.is_ambiguous is False


def test_foundation_chain_and_contextual_instructions_produce_actual_count():
    text = "Row 1: ch 11, sc in 2nd chain from hook and each chain across (10 sts)"
    report = validate_stitch_counts_text(text)
    row = _row(report, "row", 1)
    assert row["foundation_anchor"] is True
    assert row["actual_stitches_produced"] == 10
    assert row["declared_count"] == 10
    assert row["stated_count_matches"] is True
    assert row["propagation_status"] == "Independently verifiable"
    assert report.findings == []


def test_repeat_and_context_sensitive_operations_use_actual_previous_count():
    text = "\n".join(
        (
            "Round 1: magic ring 6 sc (6)",
            "Round 2: [inc] around (12)",
            "Round 3: (sc 1, inc) x 6 (18)",
            "Round 4: (sc 1, dec) x 6 (12)",
        )
    )
    report = validate_stitch_counts_text(text)
    assert [item["actual_stitches_produced"] for item in report.row_by_row] == [6, 12, 18, 12]
    assert [item["actual_start_count"] for item in report.row_by_row] == [None, 6, 12, 18]
    assert report.findings == []


def test_declared_total_never_repairs_overconsumption_or_blocked_execution():
    text = "\n".join(
        (
            "Round 1: magic ring 6 sc (6)",
            "Round 2: sc 7 (7)",
            "Round 3: sc in each st around (99)",
        )
    )
    report = validate_stitch_counts_text(text)
    round_two = _row(report, "round", 2)
    round_three = _row(report, "round", 3)
    overconsumption = [
        finding for finding in report.errors
        if finding.rule_id == "CPC.STITCH.OVERCONSUMPTION"
    ]
    assert len(overconsumption) == 1
    assert overconsumption[0].expected == 6
    assert overconsumption[0].actual == 7
    assert round_two["declared_count"] == 7
    assert round_two["actual_stitches_produced"] is None
    assert round_two["actual_end_count"] is None
    assert round_three["declared_count"] == 99
    assert round_three["actual_start_count"] is None
    assert round_three["actual_stitches_produced"] is None
    assert round_three["propagation_status"] == "Blocked"


def test_short_row_holds_and_external_edge_sites_are_counted_separately():
    text = "\n".join(
        (
            "Round 1: magic ring 12 sc (12)",
            "Row 2: sc 6, turn (6)",
            "Row 3: dec, sc 2, dec, turn (4)",
            "Round 4: sc 4 across Row 3, sc 2 down raw row-end edge, "
            "sc 8 across the unworked Round 1 sts, sc 2 up raw row-end edge (16)",
        )
    )
    report = validate_stitch_counts_text(text)
    short_row = _row(report, "row", 2)
    rejoin = _row(report, "round", 4)
    assert short_row["intentional_partial"] is True
    assert short_row["unworked_input_stitches"] == 6
    assert short_row["actual_stitches_produced"] == 6
    assert rejoin["actual_start_count"] == 4
    assert rejoin["stitches_consumed"] == 4
    assert rejoin["held_sites_worked"] == 8
    assert rejoin["raw_edge_stitches_produced"] == 4
    assert rejoin["edge_stitches_produced"] == 12
    assert rejoin["actual_stitches_produced"] == 16
    assert rejoin["stated_count_matches"] is True
    assert report.errors == []


def test_chain_bridge_is_conditional_and_does_not_seed_next_round_from_total():
    text = "\n".join(
        (
            "Round 1: magic ring 8 sc (8)",
            "Round 2: sc 6, ch 2, skip 2 sts (8)",
            "Round 3: sc in each st around (88)",
        )
    )
    report = validate_stitch_counts_text(text)
    fork = _row(report, "round", 2)
    next_round = _row(report, "round", 3)
    assert fork["skipped_input_stitches"] == 2
    assert fork["chain_stitches"] == 2
    assert fork["propagation_status"] == "Conditional"
    assert fork["actual_end_count"] is None
    assert fork["stated_count_matches"] is None
    assert any("chain bridge" in note for note in fork["notes"])
    assert next_round["actual_start_count"] is None
    assert next_round["actual_stitches_produced"] is None
    assert next_round["propagation_status"] == "Blocked"


def test_detailed_count_report_is_additive_to_compatibility_and_json_reports():
    text = "Round 1: magic ring 6 sc (6)\nRound 2: [inc] around (12)"
    compatibility = validate_pattern(text)
    assert compatibility.overall_status == "PASS"
    assert compatibility.score == 100
    assert compatibility.errors == []
    detailed = compatibility.to_dict()["stitch_count_report"]
    assert detailed["total_rows_checked"] == 2
    assert detailed["findings"] == []

    compiled = PatternValidator().validate(text)
    payload = json.loads(PatternReporter().generate_report(compiled, "json"))
    assert payload["stitch_count_report"]["total_rows_checked"] == 2
    assert payload["summary"]["error_count"] == 0
