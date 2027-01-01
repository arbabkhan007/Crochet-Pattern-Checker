"""NS-03 polish pass: the 12 items the customer asked for.

Each test names the numbered item it covers.  Synthetic fixtures are used
wherever possible; assertions that need the real NS-03 master read the
tracked corrected-edition markdown and skip when it is absent.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "corrections"))

from scripts import md_to_pdf  # noqa: E402
from scripts import pdf_accessibility  # noqa: E402

NS03 = ROOT / "corrections" / "audit_patterns" / "03_Axel_the_Axolotl.md"
needs_ns03 = pytest.mark.skipif(not NS03.is_file(), reason="NS-03 master not present")

VALID_MD = """# Synthetic Pattern

> **US terms** - Design Code NS-99

A synthetic cover summary.

## Safety - read this first

Lock the washers firmly.

## Materials

- Worsted yarn
- 5 mm hook

## Gauge & size

Gauge: stated, not tested.

## Instructions

### 1. Body - one piece

| Rnd | Instruction | Sts | Note |
|---|---|---|---|
| R1 | 6 sc in MR | (6) | start |
| R2 | inc in each st around | (12) | - |
| R3 | sc in each st around | (12) | - |
| R4 | sc in each st around | (12) | - |
| R5 | sc in each st around | (12) | - |
| R6 | sc in each st around | (12) | - |
| R7 | sc in each st around | (12) | - |
| R8 | sc in each st around | (12) | - |
| R9 | sc in each st around | (12) | - |
| R10 | sc in each st around | (12) | - |

## Finishing & assembly

Feet: sew one foot to each side of the center front at R2-R3.

## Colorways

Classic pink.
"""


# --- Item 2: never strand one table row alone on the previous page ---------


def test_no_orphan_row_table_refuses_a_one_row_tail():
    """A split that leaves one data row behind must be rebalanced or refused."""
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.platypus import Paragraph

    from scripts.md_to_pdf import S, _NoOrphanRowTable, build_table

    rows = [["Rnd", "Instruction", "Sts", "Note"]] + [
        [f"R{n}", "sc in each st around", "(12)", "-"] for n in range(1, 40)
    ]
    table = build_table(rows, 400)
    assert isinstance(table, _NoOrphanRowTable)
    table.wrap(400, 10000)

    # Height for the header plus exactly one data row: the default split
    # would strand 38 rows on the next page; the class must return no split
    # (moving the whole table on) rather than accept a stray row.
    head = table._rowHeights[0]
    data = table._rowHeights[1]
    parts = table.split(400, head + data + 0.2)
    assert parts == [] or all(
        len(getattr(p, "_cellvalues", [])) - getattr(p, "repeatRows", 0) >= 2
        for p in parts
    )


def test_no_orphan_row_table_keeps_a_healthy_split():
    from scripts.md_to_pdf import _NoOrphanRowTable, build_table

    rows = [["Rnd", "Instruction", "Sts", "Note"]] + [
        [f"R{n}", "sc in each st around", "(12)", "-"] for n in range(1, 40)
    ]
    table = build_table(rows, 400)
    assert isinstance(table, _NoOrphanRowTable)
    table.wrap(400, 10000)
    height = table._rowHeights[0] + sum(table._rowHeights[1:11])
    parts = table.split(400, height)
    assert len(parts) == 2
    first, second = parts
    assert len(first._cellvalues) - first.repeatRows >= 3
    assert len(second._cellvalues) - second.repeatRows >= 2


# --- Item 4: the stitch-symbol box is gone --------------------------------


def test_symbol_key_box_is_not_drawn_any_more():
    import pattern_figures as pfig

    source = Path(pfig.__file__).read_text(encoding="utf-8")
    # Item 4: the symbol key is gone entirely - the drawing function and the
    # panel that placed it - because the tables are written in words, not
    # chart symbols.
    assert "def symbol_key" not in source
    assert "Stitch symbols used in this pattern" not in source
    assert "Instructions key" not in source


@needs_ns03
def test_ns03_figure_plan_draws_no_symbol_box():
    import pattern_figures as pfig

    width = md_to_pdf.LETTER[0] - 32 * md_to_pdf.mm
    tables = pfig.read_tables(NS03)
    pattern = pfig.build_pattern(tables)
    plan = pfig.figure_flowables(tables, pattern, width,
                                 making_dir=ROOT / "corrections" / "making",
                                 code="NS-03")

    def texts(node, out=None):
        if out is None:
            out = []
        for child in getattr(node, "contents", []):
            text = getattr(child, "text", None)
            if text:
                out.append(text)
            texts(child, out)
        return out

    joined: list[str] = []
    for blocks in plan.values():
        for block in blocks:
            joined.append(getattr(block, "text", "") or "")
            for child in getattr(block, "_content", []):
                joined.append(getattr(child, "text", "") or "")
                joined.extend(texts(child))
    blob = " ".join(joined)
    assert "Stitch count per round" in blob  # sanity: we did collect text
    assert "Symbol key" not in blob
    assert "stitch symbol" not in blob.lower()
    assert "symbols used" not in blob.lower()


# --- Item 5: the count chart explains every bar colour ---------------------


@needs_ns03
def test_chart_caption_names_every_bar_colour():
    import pattern_figures as pfig

    width = md_to_pdf.LETTER[0] - 32 * md_to_pdf.mm
    tables = pfig.read_tables(NS03)
    pattern = pfig.build_pattern(tables)
    plan = pfig.figure_flowables(tables, pattern, width,
                                 making_dir=ROOT / "corrections" / "making",
                                 code="NS-03")
    captions = []
    for blocks in plan.values():
        for block in blocks:
            for child in getattr(block, "_content", []):
                text = getattr(child, "text", "")
                if text:
                    captions.append(text)
    caption = next(c for c in captions if "Each bar is the stitch count" in c)
    for colour in ("Orange", "Green", "Red", "Blue"):
        assert colour in caption, colour
    assert "magic ring" in caption


# --- Item 6: the pieces box wording ---------------------------------------


@needs_ns03
def test_piece_grid_uses_plain_stitch_wording():
    import pattern_figures as pfig

    width = md_to_pdf.LETTER[0] - 32 * md_to_pdf.mm
    tables = pfig.read_tables(NS03)
    grid = pfig.piece_grid(tables, width)

    def strings(node, out=None):
        if out is None:
            out = []
        for child in getattr(node, "contents", []):
            text = getattr(child, "text", None)
            if text:
                out.append(text)
            strings(child, out)
        return out

    joined = " | ".join(strings(grid))
    assert "sts per round" in joined.lower()
    assert "6-36 sts per round" in joined
    # A single-count piece says "6 sts per round", not a degenerate "6-6 sts".
    assert "6 sts per round" in joined
    assert "6-6 sts" not in joined
    assert "prose rows only" not in joined.lower()
    assert "written check line" not in joined.lower()

    # The caption under the panel (a separate flowable in the plan).
    plan = pfig.figure_flowables(
        tables, pfig.build_pattern(tables), width,
        making_dir=ROOT / "corrections" / "making", code="NS-03",
    )
    captions = [
        child.text
        for blocks in plan.values() for block in blocks
        for child in getattr(block, "_content", [])
        if getattr(child, "text", "")
    ]
    assert "Every piece the pattern makes, with its make count." in captions
    assert not any("written check line" in c.lower() for c in captions)


# --- Item 7: one computed claims line, no axiom table ---------------------


@needs_ns03
def test_rendered_ns03_pdf_prints_one_claims_line_and_no_axiom_table(tmp_path: Path):
    pymupdf = pytest.importorskip("pymupdf")
    from corrections.build_pattern_pdf import customer_markdown, verify_claims

    clean, _code, _title = customer_markdown(NS03.read_text(encoding="utf-8"))
    claims, checks = verify_claims(clean)
    assert "52 of 52 rounds" in claims
    # NS-17 pass: the printed check section is the five-axiom legend line,
    # never an A1-A12 table, and the claims line never says the item was not
    # physically tested.
    assert "not physically tested" not in claims.lower()
    assert checks.startswith("Five-axiom core:")
    assert "not physically tested" not in checks.lower()

    section = "## How this pattern was checked\n\n" + claims + "\n\n" + checks + "\n\n"
    md = clean.replace("## Colorways", section + "## Colorways", 1)
    src = tmp_path / "ns03.md"
    src.write_text(md, encoding="utf-8")
    out = tmp_path / "ns03.pdf"
    md_to_pdf.render(src, out, cover_page=False)

    text = "\n".join(page.get_text() for page in pymupdf.open(str(out)))
    assert "Stitch counts mathematically verified: 52 of 52 rounds" in text
    # The per-axiom A1-A12 table is gone from the printed pattern.
    assert "| Check | Result | Evidence |" not in text
    assert "A1 " not in text and "A12" not in text
    assert "Five-axiom core:" in text


# --- Item 8: the printed-copies ban has its exception clause --------------


@needs_ns03
def test_ns03_terms_exception_clause_and_safety_wording():
    text = NS03.read_text(encoding="utf-8")
    # item 8: the ban points forward to the permission block below it
    assert "except as allowed below" in text
    # item 11: buyer-friendly safety wording, safety instruction kept
    assert "please set the item aside" in text
    assert "do not supply or use" not in text
    assert "eye is repaired or replaced" in text
    # item 1: the smile is stitched in dark pink floss, not black
    assert "dark pink floss" in text
    assert "black floss" not in text


# --- Item 9: a gap between the title stack and the picture frame ----------


def test_cover_grid_has_a_spacer_column_between_title_and_image():
    import inspect

    source = inspect.getsource(md_to_pdf.render)
    assert "colWidths=[77 * mm, 6 * mm, 98 * mm]" in source
    assert '[[left_stack, "", image_card]]' in source


# --- Item 10: US spelling throughout the NS-03 text -----------------------


@needs_ns03
def test_ns03_uses_us_spellings_only():
    text = NS03.read_text(encoding="utf-8").lower()
    for uk in ("centred", "centre", "fibre", "labelling", "labelled",
               "colour", "colourway", "grey", "organised", "realise"):
        assert uk not in text, uk
    assert "centered" in text
    assert "fibers" in text
    assert "labeling" in text


def test_ns03_rendered_pdf_has_no_uk_spelling():
    pymupdf = pytest.importorskip("pymupdf")
    pdf = ROOT / "corrections" / "pdf" / "NS-03_Axel_the_Axolotl.pdf"
    if not pdf.is_file():
        pytest.skip("built NS-03 PDF not present")
    text = "\n".join(page.get_text() for page in pymupdf.open(str(pdf))).lower()
    for uk in ("centred", "fibre", "labelling", "colourway"):
        assert uk not in text, uk


# --- Item 12: the rendered PDF is tagged with alt text --------------------


def test_accessibility_pass_tags_structure_tree_and_alt_text(tmp_path: Path):
    pymupdf = pytest.importorskip("pymupdf")
    from pypdf import PdfReader
    from pypdf.generic import ArrayObject, DictionaryObject, IndirectObject

    src = tmp_path / "synthetic.md"
    src.write_text(VALID_MD, encoding="utf-8")
    out = tmp_path / "synthetic.pdf"
    md_to_pdf.render(src, out, cover_page=False)

    reader = PdfReader(str(out))
    root = reader.trailer["/Root"]
    assert bool(root["/MarkInfo"]["/Marked"]) is True
    assert "/StructTreeRoot" in root
    assert root["/Lang"] == "en-US"

    kinds: list[str] = []

    def walk(node) -> None:
        obj = node.get_object() if hasattr(node, "get_object") else node
        if not isinstance(obj, dict):
            return
        role = obj.get("/S")
        if role:
            kinds.append(str(role))
        kids = obj.get("/K")
        if isinstance(kids, ArrayObject):
            for kid in kids:
                if isinstance(kid, (IndirectObject, DictionaryObject)):
                    walk(kid)

    walk(root["/StructTreeRoot"].get_object())
    assert "/Document" in kinds
    assert "/Sect" in kinds
    assert "/Table" in kinds
    assert "/TR" in kinds
    assert "/TD" in kinds

    # Every page carries StructParents, and every BDC MCID is sequential.
    from pypdf.generic import ContentStream

    for page_no, page in enumerate(reader.pages):
        assert int(page["/StructParents"]) == page_no
        assert str(page["/Tabs"]) == "/S"
        stream = ContentStream(page.get_contents(), reader)
        mcids = [
            int(operands[1]["/MCID"])
            for operands, op in stream.operations
            if op == b"BDC" and "/MCID" in operands[1]
        ]
        assert sorted(mcids) == list(range(len(mcids)))

    doc = pymupdf.open(str(out))
    assert doc.page_count >= 1


def test_accessibility_pass_attaches_alt_text_to_every_figure(tmp_path: Path):
    pymupdf = pytest.importorskip("pymupdf")
    from pypdf import PdfReader
    from pypdf.generic import ArrayObject, DictionaryObject, IndirectObject

    png = pytest.importorskip("PIL.Image")
    cover = tmp_path / "cover.png"
    png.new("RGB", (1100, 1467), "pink").save(cover)

    src = tmp_path / "synthetic.md"
    src.write_text(VALID_MD, encoding="utf-8")
    out = tmp_path / "synthetic.pdf"
    md_to_pdf.render(
        src, out, cover_page=True, design_code="NS-99",
        cover_image=cover,
        image_alts=["Cover alt text here.", "Step alt text here."],
    )

    reader = PdfReader(str(out))
    root = reader.trailer["/Root"]
    alts: list[str] = []

    def walk(node) -> None:
        obj = node.get_object() if hasattr(node, "get_object") else node
        if not isinstance(obj, dict):
            return
        if str(obj.get("/S")) == "/Figure":
            alts.append(str(obj.get("/Alt", "")))
        kids = obj.get("/K")
        if isinstance(kids, ArrayObject):
            for kid in kids:
                if isinstance(kid, (IndirectObject, DictionaryObject)):
                    walk(kid)

    walk(root["/StructTreeRoot"].get_object())
    assert alts, "no /Figure elements were written"
    assert any("Cover alt text here." in alt for alt in alts)
    assert all(alt.strip() for alt in alts), "every figure needs alt text"
    assert pymupdf.open(str(out)).page_count >= 2


def test_accessibility_pass_refuses_to_double_tag(tmp_path: Path):
    from pypdf import PdfReader

    src = tmp_path / "synthetic.md"
    src.write_text(VALID_MD, encoding="utf-8")
    out = tmp_path / "synthetic.pdf"
    md_to_pdf.render(src, out, cover_page=False)

    first = out.read_bytes()
    stats = pdf_accessibility.tag_pdf(out)
    assert stats.get("skipped") == "already tagged"
    assert out.read_bytes() == first
    reader = PdfReader(str(out))
    assert "/StructTreeRoot" in reader.trailer["/Root"]
