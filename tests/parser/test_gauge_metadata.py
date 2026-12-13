"""Gauge metadata parsing must be non-fatal and retain supported values."""

from crochet_checker.parser.parser import parse_pattern


def test_sc_gauge_in_inches_is_parsed_without_a_pydantic_construction_error():
    pattern = parse_pattern(
        "Gauge: 12 sc = 4 inches\n"
        "Round 1: 6 sc into magic ring (6)\n"
    )

    assert pattern.gauge is not None
    assert pattern.gauge.stitches_per_unit == 12
    assert pattern.gauge.rows_per_unit == 1
    assert pattern.gauge.unit_size == 4
    assert pattern.gauge.unit == "in"


def test_stitch_and_row_gauge_in_centimeters_is_parsed():
    pattern = parse_pattern(
        "Gauge: 18 stitches x 20 rows = 10 cm\n"
        "Round 1: 6 sc into magic ring (6)\n"
    )

    assert pattern.gauge is not None
    assert pattern.gauge.stitches_per_unit == 18
    assert pattern.gauge.rows_per_unit == 20
    assert pattern.gauge.unit_size == 10
    assert pattern.gauge.unit == "cm"


def test_unsupported_gauge_text_does_not_crash_pattern_parsing():
    pattern = parse_pattern(
        "Gauge: follow the designer's swatch notes\n"
        "Round 1: 6 sc into magic ring (6)\n"
    )

    assert pattern.gauge is None
    assert len(pattern.rounds) == 1
