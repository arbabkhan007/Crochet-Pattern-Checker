from pathlib import Path

from reportlab.platypus import Table

from scripts.md_to_pdf import parse


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "NS17_US_ONLY" / "NS01_Hamish_the_Highland_Cow.md"


def test_ns01_source_tables_render_as_tables_even_with_blank_lines() -> None:
    markdown = SOURCE.read_text(encoding="utf-8")
    # The pattern intentionally has blank lines between pipe-table rows.
    flow = parse(markdown, 500)
    tables = [item for item in flow if isinstance(item, Table)]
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
