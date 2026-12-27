from pathlib import Path

from reportlab.platypus import Paragraph, Table

from scripts.md_to_pdf import S, build_colorway_swatches, inline, parse


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "products" / "NS17_US_ONLY" / "NS01_Hamish_the_Highland_Cow.md"


def _rendered_tables(markdown: str):
    flow = parse(markdown, 500)
    tables = []
    for item in flow:
        if isinstance(item, Table):
            tables.append(item)
        elif hasattr(item, "_content"):
            tables.extend(child for child in item._content if isinstance(child, Table))
    return tables


def test_ns01_source_tables_render_as_tables_even_with_blank_lines() -> None:
    markdown = SOURCE.read_text(encoding="utf-8")
    # The pattern intentionally has blank lines between pipe-table rows.
    tables = _rendered_tables(markdown)
    pattern_tables = [
        table for table in tables
        if table._cellvalues
        and hasattr(table._cellvalues[0][0], "text")
        and table._cellvalues[0][0].text in {"Rnd", "Step / Rnd", "Step / Row", "Version"}
    ]
    assert len(pattern_tables) == 10
    assert sum(len(table._cellvalues) - 1 for table in pattern_tables) == 94
    assert all(len(table._cellvalues) > 1 for table in pattern_tables)
    headers = {table._cellvalues[0][0].text for table in pattern_tables}
    assert "Step / Rnd" in headers
    assert "Step / Row" in headers


def test_colorways_are_named_colored_swatches() -> None:
    swatches = build_colorway_swatches(500)
    labels = [cell.text for cell in swatches._cellvalues[0]]
    assert labels == ["<b>Ginger</b>", "<b>Caramel</b>", "<b>Highland black</b>",
                      "<b>Cream</b>", "<b>Roan red</b>"]
    backgrounds = [style for style in swatches._bkgrndcmds if style[0] == "BACKGROUND"]
    assert len(backgrounds) == 5


def test_colorway_markup_is_converted_to_one_labeled_swatch_row() -> None:
    markdown = SOURCE.read_text(encoding="utf-8")
    swatch_tables = [
        table for table in _rendered_tables(markdown)
        if len(table._cellvalues) == 1
        and len(table._cellvalues[0]) == 5
        and getattr(table._cellvalues[0][0], "text", "") == "<b>Ginger</b>"
    ]
    assert len(swatch_tables) == 1


def test_inline_emphasis_can_wrap_a_code_span_without_unbalanced_tags() -> None:
    text = inline("*Built from `docs/ns01…ns17/`_corrected.md*.")
    paragraph = Paragraph(text, S["p"])
    assert paragraph is not None


def test_long_table_repeats_header_on_continuation_pages() -> None:
    markdown = SOURCE.read_text(encoding="utf-8")
    flow = parse(markdown, 500)
    head = next(
        item for item in flow
        if isinstance(item, Table)
        and item._cellvalues
        and hasattr(item._cellvalues[0][0], "text")
        and item._cellvalues[0][0].text == "Rnd"
        and len(item._cellvalues) == 17
    )
    assert head.repeatRows == 1
