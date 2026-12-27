from __future__ import annotations

import math
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools" / "legacy"))
from pattern_2d_visualizer import Pattern2DVisualizer, parse_stated_round_counts  # noqa: E402
from pattern_3d_viewer import DISCLAIMER, Pattern3DViewer  # noqa: E402


PLAIN_ROUNDS = """Round 1: 6 sc into magic ring (6)
Round 2: inc x 6 (12)
Rounds 3-4: sc in each stitch around (12)
Round 5: sc around, count not stated
"""


TABLE_ROUNDS = """| Rnd | Instruction | Sts | Note |
|---|---|---:|---|
| R1 | 6 sc in MR | (6) | tighten ring |
| R2 | inc in each stitch | 12 | - |
| R3 | sc around | - | not stated |
"""


def test_plain_rounds_and_explicit_ranges_are_plotted_only():
    records = parse_stated_round_counts(PLAIN_ROUNDS)
    assert [(row.round_number, row.stitch_count) for row in records] == [
        (1, 6),
        (2, 12),
        (3, 12),
        (4, 12),
    ]
    assert [row.series for row in records] == [1, 1, 1, 1]
    assert records[2].source_line == 3


def test_markdown_table_uses_sts_column_and_parenthesized_counts():
    records = parse_stated_round_counts(TABLE_ROUNDS)
    assert [(row.round_number, row.stitch_count) for row in records] == [(1, 6), (2, 12)]
    assert records[1].source_line == 4


def test_round_number_reset_starts_a_new_series():
    records = parse_stated_round_counts(
        "Round 1: sc around (6)\nRound 2: sc around (12)\n\n"
        "Round 1: sc around (8)\nRound 2: sc around (16)"
    )
    assert [record.series for record in records] == [1, 1, 2, 2]


def test_non_round_lines_and_missing_counts_are_not_guessed():
    text = """The finished object is 12 cm tall.
Round 1: 6 sc into MR
The pattern uses 5 colours.
This note mentions (18) stitches but is not a round.
"""
    assert parse_stated_round_counts(text) == []
    chart = Pattern2DVisualizer().create_svg_chart(text)
    assert "No explicit round counts found" in chart
    assert "stitch count" in chart


def test_flat_rows_are_outside_the_round_count_model():
    text = """Row 1: sc in each stitch across (12)
Rows 2-4: ch 1, turn, sc across (12)
| Row | Instruction | Sts |
|---|---|---:|
| 1 | sc across | 12 |
"""
    assert parse_stated_round_counts(text) == []


def test_chart_has_round_and_stitch_axes_and_tooltips():
    chart = Pattern2DVisualizer().create_svg_chart(PLAIN_ROUNDS)
    assert '<svg xmlns="http://www.w3.org/2000/svg"' in chart
    assert "Round number" in chart
    assert "Stated stitch count" in chart
    assert "round 3" in chart
    assert "12 stitches" in chart
    assert "Missing counts are not inferred" in chart
    assert "pattern safety and correctness are not checked" in chart


def test_ascii_chart_uses_stated_counts_not_source_line_ordinals():
    chart = Pattern2DVisualizer().create_ascii_chart(PLAIN_ROUNDS)
    assert "STATED ROUND-COUNT CHART" in chart
    assert "Round number" in chart
    assert "No explicit round counts" not in chart


def test_grid_rejects_negative_dimensions():
    with pytest.raises(ValueError):
        Pattern2DVisualizer().create_grid_visualization(-1, 4)


def test_svg_chart_validates_dimensions():
    with pytest.raises(ValueError):
        Pattern2DVisualizer().create_svg_chart(PLAIN_ROUNDS, width=300)


def test_wireframe_coordinates_are_finite_and_normalized_by_stated_counts():
    viewer = Pattern3DViewer()
    vertices = viewer.generate_3d_coordinates(PLAIN_ROUNDS, segments=16)
    assert len(vertices) == 4 * 16
    assert {vertex["round_number"] for vertex in vertices} == {1, 2, 3, 4}
    assert {vertex["stitch_count"] for vertex in vertices} == {6, 12}
    assert max(math.hypot(vertex["x"], vertex["z"]) for vertex in vertices) == pytest.approx(1.0)
    assert all(math.isfinite(vertex[axis]) for vertex in vertices for axis in ("x", "y", "z"))
    assert all("source_line" in vertex for vertex in vertices)


def test_wireframe_uses_separate_series_when_round_numbers_reset():
    viewer = Pattern3DViewer()
    vertices = viewer.generate_3d_coordinates(
        "Round 1: sc around (6)\nRound 2: sc around (12)\n"
        "Round 1: sc around (8)",
        segments=12,
    )
    assert {vertex["series"] for vertex in vertices} == {1, 2}


def test_interactive_html_is_self_contained_rotatable_and_disclaimed():
    html = Pattern3DViewer().create_rotation_animation(PLAIN_ROUNDS, segments=16)
    assert "pointerdown" in html and "pointermove" in html
    assert "ArrowLeft" in html
    assert "Start slow rotation" in html
    assert "Partial stitch-count-anchor diagram only" in html
    assert "positions are assumed" in html
    assert "Sixteen numerical table sequences remain unsupported" in html
    assert "Flat rows, assembly instructions, and attachments" in html
    assert "does not verify pattern safety or correctness" in html
    assert "Hypothetical only" in html
    assert "<script src=" not in html
    assert "normalized, unitless profile" in html


def test_empty_wireframe_reports_no_inferred_profile():
    html = Pattern3DViewer().create_rotation_animation("A finished piece might be 10 cm tall.")
    assert "No explicit round counts found" in html
    assert "Sixteen numerical table sequences remain unsupported" in html
    assert "Flat rows, assembly instructions, and attachments" in html
    assert DISCLAIMER in html


def test_segments_are_validated():
    with pytest.raises(ValueError):
        Pattern3DViewer().generate_3d_coordinates(PLAIN_ROUNDS, segments=4)
    with pytest.raises(TypeError):
        Pattern3DViewer().generate_3d_coordinates(PLAIN_ROUNDS, segments=True)
