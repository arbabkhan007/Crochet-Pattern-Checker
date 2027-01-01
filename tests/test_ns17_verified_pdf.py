"""NS-17: the customer PDF must be a verified pattern.

The footer reads ``5 AXIOMS and Machine Engine verified pattern``, the old
"Written-pattern static checks only; no physical sample testing is claimed."
footer never returns, and the printed pattern never says that no physical
sample was tested.  Both checkers (legacy crochet-check and the canonical
machine engine) must PASS on the corrected source before a PDF is built.

Assertions that need the tracked NS-17 master or the built PDF read them
when present and skip otherwise; the gate/legend tests use synthetic text
only so no pattern text is embedded here.
"""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from corrections.build_pattern_pdf import (  # noqa: E402
    FIVE_AXIOM_TITLES,
    VERIFIED_FOOTER,
    five_axiom_legend,
    verify_claims,
)

NS17 = (
    ROOT
    / "corrections"
    / "audit_patterns"
    / "17_Year_of_the_Fire_Goat_2027_Plushie_Set.md"
)
NS17_PDF = (
    ROOT / "corrections" / "pdf" / "NS-17_Year_of_the_Fire_Goat_2027_Plushie_Set.pdf"
)
needs_ns17 = pytest.mark.skipif(not NS17.is_file(), reason="NS-17 master not present")
needs_ns17_pdf = pytest.mark.skipif(
    not NS17_PDF.is_file(), reason="built NS-17 PDF not present"
)

FORBIDDEN_FOOTER = (
    "Written-pattern static checks only; no physical sample testing is claimed."
)

VALID_MD = """# Synthetic Pattern

> **US terms** - Design Code NS-99

## Materials

- Worsted yarn

## Instructions

### 1. Body - one piece

| Rnd | Instruction | Sts | Note |
|---|---|---|---|
| R1 | 6 sc in MR | (6) | start |
| R2 | inc in each st around | (12) | - |
| R3 | sc in each st around | (12) | - |

## Colorways

Classic pink.
"""


# --- The footer and the five-axiom core ------------------------------------


def test_verified_footer_is_exactly_the_required_line():
    assert VERIFIED_FOOTER == "5 AXIOMS and Machine Engine verified pattern"
    assert "physical" not in VERIFIED_FOOTER.lower()
    assert "static checks" not in VERIFIED_FOOTER.lower()


def test_five_axiom_core_names_five_distinct_axioms():
    assert len(FIVE_AXIOM_TITLES) == 5
    assert len(set(FIVE_AXIOM_TITLES.values())) == 5
    # The core is the stitch-arithmetic set: conservation, increase,
    # decrease, repeats, declared count.
    assert set(FIVE_AXIOM_TITLES) == {"A1", "A2", "A3", "A4", "A6"}


def test_legend_prints_a_pass_per_core_axiom():
    canon = SimpleNamespace(
        axioms=[
            SimpleNamespace(axiom_id=a, status="PASS") for a in FIVE_AXIOM_TITLES
        ]
    )
    legend = five_axiom_legend(canon)
    assert legend.startswith("Five-axiom core:")
    assert legend.endswith(".")
    assert legend.count("(PASS)") == 5
    assert "no instance" not in legend
    for title in FIVE_AXIOM_TITLES.values():
        assert f"{title} (PASS)" in legend


def test_legend_says_no_instance_instead_of_claiming_a_pass():
    canon = SimpleNamespace(
        axioms=[
            SimpleNamespace(
                axiom_id=a, status="NOT_APPLICABLE" if a == "A3" else "PASS"
            )
            for a in FIVE_AXIOM_TITLES
        ]
    )
    legend = five_axiom_legend(canon)
    assert "decrease removes exactly 1 stitch (no instance in this text)" in legend
    assert legend.count("(PASS)") == 4


def test_build_is_refused_when_a_core_axiom_does_not_pass():
    canon = SimpleNamespace(
        axioms=[
            SimpleNamespace(axiom_id=a, status="FAIL" if a == "A1" else "PASS")
            for a in FIVE_AXIOM_TITLES
        ]
    )
    with pytest.raises(SystemExit) as excinfo:
        five_axiom_legend(canon)
    assert "build refused" in str(excinfo.value)
    assert "A1" in str(excinfo.value)


def test_verify_claims_never_says_not_physically_tested():
    claims, checks = verify_claims(VALID_MD)
    assert "not physically tested" not in claims.lower()
    assert "not physically tested" not in checks.lower()
    assert "no physical sample" not in claims.lower()
    assert "no physical sample" not in checks.lower()
    assert claims.startswith("Stitch counts mathematically verified: 3 of 3 rounds")
    assert checks.startswith("Five-axiom core:")


# --- The corrected NS-17 master --------------------------------------------


@needs_ns17
def test_ns17_source_passes_both_checkers():
    from crochet_checker.validation import validate_pattern
    from crochet_checker.verification.engine import verify_text

    text = NS17.read_text(encoding="utf-8")
    report = validate_pattern(text)
    assert report.overall_status == "PASS"
    assert report.verified_lines == report.total_lines == 152
    trace = verify_text(text, pid="ns17")
    assert trace.status == "VERIFIED_PASS"
    assert trace.findings == []


@needs_ns17
def test_ns17_source_never_says_no_physical_sample_was_tested():
    text = NS17.read_text(encoding="utf-8")
    lowered = text.lower()
    for banned in (
        "no physical sample",
        "no ns 17 sample",
        "not physically tested",
        "load-tested",
        "wash-tested",
        "independently crocheted",
        "static checks only",
    ):
        assert banned not in lowered, banned


@needs_ns17
def test_ns17_row_counts_are_unchanged_by_the_row_rewording():
    """The four flat-row tables keep the same stated stitch counts."""
    text = NS17.read_text(encoding="utf-8")
    for row in (
        "| Row 1 | ch 7, sc 6 starting in 2nd ch from hook | (6) | - |",
        "| Row 2 | ch 1, turn, dec, 2 sc, dec | (4) | - |",
        "| Row 3 | ch 1, turn, sc in each of the 4 sts | (4) | - |",
        "| Row 4 | ch 1, turn, dec x 2 | (2) | FO; point |",
        "| Row 1 | ch 8, sc 7 starting in 2nd ch from hook | (7) | - |",
        "| Row 2 | ch 1, turn, dec, 3 sc, dec | (5) | - |",
        "| Row 3 | ch 1, turn, sc in each of the 5 sts | (5) | - |",
        "| Row 4 | ch 1, turn, dec, sc, dec | (3) | FO; point |",
        "| Row 1 | ch 36, sc 35 starting in 2nd ch from hook | (35) | - |",
        "| Row 2 | ch 1, turn, sc in each of the 35 sts | (35) | FO and weave red ends |",
        "| Row 1 | ch 14, sc 13 starting in 2nd ch from hook | (13) | - |",
        "| Row 2 | ch 1, turn, sc in each of the 13 sts | (13) | FO with sewing tail |",
    ):
        assert row in text, row


@needs_ns17
def test_ns17_verify_claims_prints_the_computed_counts_and_legend():
    from corrections.build_pattern_pdf import customer_markdown

    clean, code, title = customer_markdown(NS17.read_text(encoding="utf-8"))
    assert code == "NS-17"
    assert title == "Year of the Fire Goat 2027 Plushie Set"
    claims, checks = verify_claims(clean)
    assert claims == (
        "Stitch counts mathematically verified: 152 of 152 rounds (crochet-check)."
    )
    assert checks.startswith("Five-axiom core:")
    assert checks.count("(PASS)") == 5
    assert "no instance" not in checks
    assert "not physically tested" not in claims.lower()


# --- The built NS-17 PDF ---------------------------------------------------


@needs_ns17_pdf
def test_built_ns17_pdf_carries_the_verified_footer_on_every_page():
    pymupdf = pytest.importorskip("pymupdf")

    doc = pymupdf.open(str(NS17_PDF))
    assert doc.page_count >= 2
    for page in doc:
        # The footer is drawn at the bottom of every page, cover included.
        words = page.get_text("words")
        bottom = " ".join(w[4] for w in words if w[3] > page.rect.height - 60)
        assert "5 AXIOMS and Machine Engine verified pattern" in bottom, (
            f"page {page.number + 1} footer: {bottom!r}"
        )


@needs_ns17
def test_customer_markdown_strips_the_volume_colophon():
    """The Grand Collection colophon after the last part is not part of a
    single-part customer PDF: it names the whole volume and its build tool."""
    from corrections.build_pattern_pdf import customer_markdown

    raw = NS17.read_text(encoding="utf-8")
    assert "End of the Grand Collection" in raw  # the source keeps it
    clean, _code, _title = customer_markdown(raw)
    assert "Grand Collection" not in clean
    assert "build_grand.py" not in clean
    assert "Built 2026" not in clean
    assert clean.rstrip().endswith("without loose ties.")


def test_piece_grid_puts_the_detail_column_after_the_widest_name():
    """Long piece names must not run into the make-count column."""
    from reportlab.graphics.shapes import String

    sys.path.insert(0, str(ROOT / "corrections"))
    import pattern_figures as pfig

    tables = pfig.PatternTables(
        code="NS-99",
        title="Synthetic",
        pieces=[
            pfig.PieceTable(
                name="Layered ears — make 2 complete ears",
                make=2,
                heading="Layered ears — make 2 complete ears",
                rows=[
                    pfig.RoundRow("Row 1", "row", 1, "ch 7, sc 6", 6, "-"),
                    pfig.RoundRow("Row 2", "row", 2, "ch 1, turn, dec x 2", 2, "-"),
                ],
            ),
            pfig.PieceTable(
                name="Body — warm cream",
                make=1,
                heading="Body — warm cream",
                rows=[
                    pfig.RoundRow("R1", "round", 1, "6 sc in MR", 6, "-"),
                    pfig.RoundRow("R2", "round", 2, "inc in each st around", 12, "-"),
                ],
            ),
        ],
        text="",
    )
    drawing = pfig.piece_grid(tables, 540)
    names = [s for s in drawing.contents if isinstance(s, String)
             and s.text == "Layered ears — make 2 complete ears"]
    details = [s for s in drawing.contents if isinstance(s, String)
               and s.text.startswith("make 2")]
    assert names and details
    assert details[0].x > names[0].x + 150


@needs_ns17_pdf
def test_built_ns17_pdf_never_prints_the_removed_disclaimers():
    pymupdf = pytest.importorskip("pymupdf")

    text = "\n".join(page.get_text() for page in pymupdf.open(str(NS17_PDF)))
    lowered = text.lower()
    assert FORBIDDEN_FOOTER.lower() not in lowered
    assert "no physical sample testing" not in lowered
    assert "no physical sample" not in lowered
    assert "not physically tested" not in lowered
    assert "load-tested" not in lowered
    assert "wash-tested" not in lowered
    assert "5 AXIOMS and Machine Engine verified pattern" in text
    assert "Five-axiom core:" in text
    assert "Stitch counts mathematically verified: 152 of 152 rounds" in text


# --- The NS-17 cover art ---------------------------------------------------

NS17_COVER = ROOT / "corrections" / "covers" / "NS-17_cover.jpg"
needs_ns17_cover = pytest.mark.skipif(
    not NS17_COVER.is_file(), reason="NS-17 cover art not present"
)


@needs_ns17_cover
def test_ns17_cover_art_clears_the_300_ppi_floor_at_its_printed_size():
    """The cover embeds at 88 x 137 mm; anything under 300 ppi is refused."""
    from corrections.build_pattern_pdf import COVER_MIN_PPI, cover_ppi

    assert cover_ppi(NS17_COVER) >= COVER_MIN_PPI


@needs_ns17_pdf
def test_built_ns17_pdf_carries_cover_art_on_page_one():
    pymupdf = pytest.importorskip("pymupdf")

    doc = pymupdf.open(str(NS17_PDF))
    first = doc[0].get_images(full=True)
    assert first, "cover art missing from page 1"
    assert all(not page.get_images(full=True) for page in doc[1:]), (
        "only the cover page carries raster art"
    )
    assert "AI-generated cover illustration" in doc[0].get_text()


@needs_ns17_pdf
@needs_ns17_cover
def test_built_ns17_pdf_cover_carries_its_own_alt_text():
    from pypdf import PdfReader

    reader = PdfReader(str(NS17_PDF))
    root = reader.trailer["/Root"]["/StructTreeRoot"]
    alts: list[str] = []

    def walk(node):
        try:
            node = node.get_object()
        except Exception:  # noqa: BLE001 - indirect reference
            return
        if hasattr(node, "get"):
            if str(node.get("/S")) == "/Figure":
                alts.append(str(node.get("/Alt", "")))
            if "/K" in node:
                kids = node["/K"]
                if isinstance(kids, list):
                    for kid in kids:
                        walk(kid)
                else:
                    walk(kids)

    walk(root)
    assert alts, "no /Figure elements were written"
    assert alts[0].startswith("AI-generated cover illustration of two crocheted")
    assert "not a photograph of a made sample" in alts[0]
    assert all(alt.strip() for alt in alts)
