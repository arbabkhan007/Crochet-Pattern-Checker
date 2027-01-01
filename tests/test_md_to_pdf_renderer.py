from pathlib import Path

from reportlab.platypus import Paragraph, Spacer, Table

from scripts.md_to_pdf import S, build_colorway_swatches, inline, parse


ROOT = Path(__file__).resolve().parents[1]


def _table(header, rows):
    lines = [
        "| " + " | ".join(header) + " |",
        "|" + "|".join("---" for _ in header) + "|",
    ]
    for row in rows:
        lines.append("| " + " | ".join(row) + " |")
        lines.append("")  # blank line between rows (the regression shape)
    return "\n".join(lines)


def _synthetic_markdown() -> str:
    """Synthetic stand-in for the removed NS01 product master (Round 15).

    Reproduces the structural features under test: blank lines between
    pipe-table rows, 10 pattern tables totalling 94 data rows, a 17-column
    Rnd table, and a single-row colourway swatch table.
    """
    parts = ["# Synthetic pattern", ""]
    data_rows = [16, 10, 10, 10, 10, 10, 10, 8, 8, 2]  # sums to 94
    headers = ["Rnd"] + ["Step / Rnd", "Step / Row"] + ["Rnd"] * 7
    for idx, (header, nrows) in enumerate(zip(headers, data_rows, strict=True)):
        if idx == 0:
            cols = ["Rnd"] + [f"C{c}" for c in range(16)]  # 17 columns
            rows = [[f"R{r + 1}"] + ["x"] * 16 for r in range(nrows)]
        else:
            cols = [header, "Instructions", "Stitches"]
            rows = [[f"R{r + 1}", "6 sc in ring", "6"] for r in range(nrows)]
        parts.append(_table(cols, rows))
        parts.append("")
        parts.append(f"## Section {idx + 1}")
        parts.append("")
    parts.append(_table(
        ["**Ginger**", "**Caramel**", "**Highland black**", "**Cream**", "**Roan red**"],
        [],
    ))
    return "\n".join(parts)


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
    markdown = _synthetic_markdown()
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
    markdown = _synthetic_markdown()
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
    markdown = _synthetic_markdown()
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


def test_parse_figure_hook_fires_after_a_sections_content() -> None:
    """A figure hook is flushed after the heading's own content, not under it."""
    md = "\n".join([
        "# Title", "", "## First", "", "First paragraph.", "",
        "### Sub", "", "Sub paragraph.", "", "## Empty", "", "## Last", "", "Tail.",
    ])
    calls: list[tuple[str, int]] = []

    def hook(text: str, level: int):
        calls.append((text, level))
        return []

    parse(md, 400, figure_hook=hook)
    assert [name for name, _level in calls] == ["Title", "First", "Sub", "Empty", "Last"]


def test_parse_figure_hook_can_emit_flowables() -> None:
    """Whatever the hook returns lands in the story, after its section."""
    md = "\n".join(["## Alpha", "", "Alpha text.", "", "## Beta", "", "Beta text."])
    sentinel = Spacer(1, 7)

    def hook(text: str, level: int):
        return [sentinel] if text == "Alpha" else []

    flow = parse(md, 400, figure_hook=hook)
    assert any(item is sentinel for item in flow)
    alpha_index = next(i for i, item in enumerate(flow) if getattr(item, "text", "") == "Alpha")
    assert alpha_index < flow.index(sentinel)


def test_repeat_marker_stars_survive_inline_markup() -> None:
    text = inline("*Work 5 dc in the next marked anchor. Repeat from * 4 more times.")
    assert text.count("*") == 2
    assert "<i>" not in text
    plain = inline("Work *loosely* here.")
    assert "<i>loosely</i>" in plain
