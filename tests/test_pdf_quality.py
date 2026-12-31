"""PDF quality gates for the shared ReportLab builder (Round 25, items 7/8/10/11).

Renders a synthetic pattern through ``scripts/md_to_pdf.render`` and checks
the physical PDF: every font embedded, bookmarks for the main sections,
document language en-US, table headers repeating across pages, no text
outside the margins, and no heading orphaned at a page bottom.
Unaffected by any paid pattern content: the fixture is synthetic.
"""

from __future__ import annotations

from pathlib import Path

import pytest

pymupdf = pytest.importorskip("pymupdf", reason="PDF quality checks need PyMuPDF")

from scripts.md_to_pdf import render  # noqa: E402

MARGIN_PT = 16 * 72 / 25.4  # render() uses 16 mm left/right margins


def _synthetic_markdown(*, filler_paragraphs: int = 0) -> str:
    rows = "\n".join(
        f"| R{r} | 6 sc in ring | ({6 * r}) | note{r} |" for r in range(1, 41)
    )
    filler = "\n\n".join(
        f"Filler paragraph number {i} with modest synthetic prose."
        for i in range(filler_paragraphs)
    )
    return f"""# Synthetic Axolotl Pattern

> **US terms** - Design Code NS-99

A synthetic cover summary used only to exercise the PDF builder.

## Safety

Lock the washers firmly. Check each eye by hand.

## Materials

- Worsted yarn
- 5 mm hook

## Instructions

| Rnd | Instruction | Sts | Note |
|---|---|---|---|
{rows}

{filler}

## Late Section Heading

This paragraph follows the late heading and must stay on its page.

### Sub Detail

Closing synthetic prose.
"""


def _render(tmp_path: Path, markdown: str) -> Path:
    src = tmp_path / "synthetic.md"
    src.write_text(markdown, encoding="utf-8")
    out = tmp_path / "synthetic.pdf"
    render(
        src,
        out,
        "Novality Store | US Terms",
        "Synthetic footer;",
        cover_page=True,
        design_code="NS-99",
    )
    return out


@pytest.fixture(scope="module")
def rendered_pdf(tmp_path_factory) -> Path:
    tmp = tmp_path_factory.mktemp("pdfquality")
    return _render(tmp, _synthetic_markdown())


def test_page_count_and_text_present(rendered_pdf: Path) -> None:
    doc = pymupdf.open(str(rendered_pdf))
    assert doc.page_count >= 3  # cover + content spanning the long table
    text = "".join(page.get_text() for page in doc)
    assert "Safety" in text and "Instruction" in text


def test_all_fonts_embedded(rendered_pdf: Path) -> None:
    doc = pymupdf.open(str(rendered_pdf))
    fonts = {}
    for page in doc:
        for font in page.get_fonts(full=True):
            fonts[font[4]] = font  # resource name -> font tuple
    assert fonts, "expected at least one font"
    unembedded = [
        name for name, font in fonts.items() if font[1] in ("", "n/a")
    ]
    assert unembedded == [], f"unembedded font resources: {unembedded}"


def test_bookmarks_for_main_sections(rendered_pdf: Path) -> None:
    doc = pymupdf.open(str(rendered_pdf))
    toc = doc.get_toc()
    titles = [entry[1] for entry in toc]
    assert "Safety" in titles
    assert "Instructions" in titles
    assert "Materials" in titles
    levels = {entry[1]: entry[0] for entry in toc}
    # Cover mode strips the H1, so the first H2 anchors outline level 1
    # (PyMuPDF levels are 1-based) and no level is skipped to reach H3.
    assert levels["Safety"] == 1
    assert levels["Sub Detail"] == 2


def test_document_language_is_en_us(rendered_pdf: Path) -> None:
    doc = pymupdf.open(str(rendered_pdf))
    catalog = doc.xref_object(doc.pdf_catalog(), compressed=False)
    assert "/Lang (en-US)" in catalog


def test_table_header_repeats_on_continuation_page(rendered_pdf: Path) -> None:
    doc = pymupdf.open(str(rendered_pdf))
    header_pages = [
        page.number
        for page in doc
        if "Instruction" in page.get_text() and "6 sc in ring" in page.get_text()
    ]
    assert len(header_pages) >= 2


def test_no_text_outside_margins(rendered_pdf: Path) -> None:
    doc = pymupdf.open(str(rendered_pdf))
    for page in doc:
        width = page.rect.width
        for block in page.get_text("dict")["blocks"]:
            for line in block.get("lines", []):
                for span in line["spans"]:
                    x0, _y0, x1, _y1 = span["bbox"]
                    assert x0 >= MARGIN_PT - 2, (page.number, span["text"], x0)
                    assert x1 <= width - MARGIN_PT + 2, (page.number, span["text"], x1)


def test_heading_not_orphaned_at_page_bottom(tmp_path: Path) -> None:
    # Enough filler that the H2 would land in the last 34 mm of the frame
    # unless the builder breaks the page first.
    out = _render(tmp_path, _synthetic_markdown(filler_paragraphs=37))
    doc = pymupdf.open(str(out))
    heading_page = None
    body_page = None
    for page in doc:
        text = page.get_text()
        if "Late Section Heading" in text:
            heading_page = page.number
        if "must stay on its page" in text:
            body_page = page.number
    assert heading_page is not None and body_page is not None
    assert heading_page == body_page


def test_font_resources_are_dictionaries(rendered_pdf: Path) -> None:
    """Item 15: every /Font resource entry must be a font dictionary.

    PyMuPDF's xref_set_key(..., "null") leaves the literal placeholder
    string 'fitz: replace me!' in the font dict, which strict readers
    (pdftoppm/poppler) reject with "font resource is not a dictionary".
    """
    from pypdf import PdfReader
    from pypdf.generic import DictionaryObject

    reader = PdfReader(str(rendered_pdf))
    for page in reader.pages:
        fonts = page["/Resources"]["/Font"].get_object()
        for name, ref in fonts.items():
            obj = ref.get_object()
            assert isinstance(obj, DictionaryObject), (name, type(obj).__name__)
            assert obj.get("/BaseFont") is not None, name
