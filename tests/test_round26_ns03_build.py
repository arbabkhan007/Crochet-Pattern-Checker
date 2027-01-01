"""Round 26 items 1-8 and 13-16: the NS-03 customer rebuild.

Synthetic fixtures only: every assertion that needs a real pattern reads the
tracked corrected-edition markdown when it is present and skips otherwise, so
no pattern text is embedded here.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "corrections"))

from scripts.md_to_pdf import LETTER, inline  # noqa: E402

from corrections.build_pattern_pdf import (  # noqa: E402
    COVER_MAX_H_MM,
    COVER_MAX_W_MM,
    COVER_MIN_PPI,
    cover_ppi,
    verify_claims,
)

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

## Abbreviations (US terms)

MR - magic ring  ·  sc - single crochet  ·  inc - increase (2 sc in one st)  ·  invdec - invisible decrease  ·  FO - fasten off

## Instructions

### 1. Body - one piece

| Rnd | Instruction | Sts | Note |
|---|---|---|---|
| R1 | 6 sc in MR | (6) | start at top of head |
| R2 | inc in each st around | (12) | - |
| R3 | sc in each st around | (12) | - |

## Finishing & assembly

Feet: sew one foot to each side of the centre front at R2-R3.

## Colorways

Classic pink.
"""

BROKEN_MD = VALID_MD.replace("| R2 | inc in each st around | (12) | - |",
                             "| R2 | inc in each st around | (18) | - |")


# --- Item 1: the repeat-marker stars survive inline rendering ---------------


def test_repeat_marker_stars_survive_inline_rendering():
    line = ("*5 dc in next marked anchor, sl st in next marked anchor; "
            "repeat from * 4 more times. (5 scallops, using all 10 dorsal anchors.)")
    rendered = inline(line)
    assert rendered.startswith("*5 dc in next marked anchor")
    assert "repeat from * 4 more times" in rendered
    assert "<i>" not in rendered


# --- Item 7: the claims line is computed and the build refuses on failure ---


def test_verify_claims_reports_the_verified_round_counts():
    claims, checks = verify_claims(VALID_MD)
    assert claims.startswith("Stitch counts mathematically verified: 3 of 3 rounds")
    # NS-17 pass: the customer PDF never says a physical sample was not
    # tested, and the footer/legend name the verified five-axiom core.
    assert not claims.endswith("Finished item not physically tested.")
    assert "not physically tested" not in claims.lower()
    # The per-axiom A1-A12 table stays out of the printed pattern: the check
    # section is one computed legend line for the five core axioms.
    assert "| Check | Result | Evidence |" not in checks
    assert "| A1 " not in checks
    assert "NOT_APPLICABLE" not in claims
    assert "NOT_VERIFIED" not in claims
    assert checks.startswith("Five-axiom core:")
    assert checks.endswith(".")
    for title in (
        "stitch conservation (PASS)",
        "increase adds exactly 1 stitch (PASS)",
        # VALID_MD has no decrease round, so the legend says so instead of
        # claiming a PASS the engine did not evaluate.
        "decrease removes exactly 1 stitch (no instance in this text)",
        "repeats expand into executed steps (PASS)",
        "declared count equals calculated count (PASS)",
    ):
        assert title in checks


def test_verify_claims_refuses_a_pattern_that_fails_verification():
    with pytest.raises(SystemExit) as excinfo:
        verify_claims(BROKEN_MD)
    assert "build refused" in str(excinfo.value)


# --- Item 15: the cover art is never upscaled below 300 ppi ----------------


def test_cover_ppi_matches_the_printed_box_and_never_upscales():
    png = pytest.importorskip("PIL.Image")
    tmp = Path(pytest.importorskip("tempfile").mkdtemp())
    big = tmp / "cover.png"
    png.new("RGB", (1100, 1467), "white").save(big)
    ppi = cover_ppi(big)
    assert ppi >= COVER_MIN_PPI
    assert ppi == pytest.approx(1100 / (COVER_MAX_W_MM / 25.4), rel=1e-3)
    # A smaller original is reported below the floor, never stretched up.
    small = tmp / "small.png"
    png.new("RGB", (400, 533), "white").save(small)
    assert cover_ppi(small) < COVER_MIN_PPI
    assert COVER_MAX_H_MM > 0


# --- Item 16: decrease round after 36 stitches does not warn ---------------


def test_decrease_round_after_36_stitches_does_not_warn_about_unworked_stitches():
    from crochet_checker.validation import validate_pattern
    from crochet_checker.verification.engine import verify_text

    md = VALID_MD.replace(
        "| R3 | sc in each st around | (12) | - |",
        "| R3 | [sc, inc] x 6 | (18) | - |\n"
        "| R4 | [2 sc, inc] x 6 | (24) | - |\n"
        "| R5 | [3 sc, inc] x 6 | (30) | - |\n"
        "| R6 | [4 sc, inc] x 6 | (36) | - |\n"
        "| R7 | [4 sc, invdec] x 6 | (30) | - |",
    )
    trace = verify_text(md, pid="decrease-round")
    assert trace.status == "VERIFIED_PASS", [f.message for f in trace.findings]
    assert not any("unworked" in f.message for f in trace.findings)
    report = validate_pattern(md)
    assert report.overall_status == "PASS"


# --- Items 2-6, 8: the NS-03 master carries the rebuilt wording ------------


@needs_ns03
def test_ns03_tail_fin_wording_is_the_required_two_row_version():
    text = NS03.read_text(encoding="utf-8")
    # item 1: exact repeat line
    assert "*5 dc in next marked anchor, sl st in next marked anchor; repeat from * 4 more times." in text
    # item 2: both rows required, no optional wording left
    assert "**Dorsal row.**" in text
    assert "**Underside row (required).**" in text
    assert "For a fuller paddle" not in text
    assert "4 scallops on a shorter marked path" not in text
    # item 3: recalculated fin yarn, labelled an estimate
    fin_line = next(line for line in text.splitlines() if line.startswith("- Fin yarn:"))
    assert "about 2 g" in fin_line and "estimate" in fin_line
    # item 4: design code spelled NS-03 everywhere
    assert "NS 03" not in text
    # item 5: no photography wording, one personal print copy allowed
    assert "photography" not in text.lower()
    assert "Print one copy of this pattern for your own personal use." in text
    # item 8: gauge stated, not tested; 12 pieces spelled out
    assert "stated, not tested" in text
    assert "12 pieces: 1 body" in text and "6 gills, 1 fin" in text


@needs_ns03
def test_ns03_still_passes_both_checkers():
    from crochet_checker.validation import validate_pattern
    from crochet_checker.verification.engine import verify_text

    text = NS03.read_text(encoding="utf-8")
    report = validate_pattern(text)
    assert report.overall_status == "PASS"
    assert report.verified_lines == report.total_lines == 52
    trace = verify_text(text, pid="ns03")
    assert trace.status == "VERIFIED_PASS"
    assert trace.findings == []


# --- Items 9-12, 13: the figure plan and the rendered page -----------------


def _synthetic_figure_sources(tmp_path: Path) -> tuple[Path, Path]:
    """A tiny synthetic part plus making images (1: uses only step 1)."""
    md = tmp_path / "synthetic_part.md"
    md.write_text(
        "# Part 03 of 17 — NS-99 · Synthetic\n\n"
        "*Corrected master · synthetic*\n\n"
        "## Synthetic\n\n"
        + VALID_MD.split("\n", 1)[1],
        encoding="utf-8",
    )
    making = tmp_path / "making"
    making.mkdir()
    png = pytest.importorskip("PIL.Image")
    for n in (1, 2, 3):
        png.new("RGB", (64, 64), "white").save(making / f"NS-99_step{n}.jpg")
    return md, making


def test_figure_plan_keeps_one_chart_one_anchor_map_and_only_step_one(tmp_path: Path):
    import pattern_figures as pfig
    from scripts import md_to_pdf

    md, making = _synthetic_figure_sources(tmp_path)
    tables = pfig.read_tables(md)
    pattern = pfig.build_pattern(tables)
    width = LETTER[0] - 32 * md_to_pdf.mm
    plan = pfig.figure_flowables(tables, pattern, width, making_dir=making, code="NS-99")

    flat: list = []
    for blocks in plan.values():
        for block in blocks:
            flat.extend(getattr(block, "_content", [block]))

    def texts(items) -> str:
        out = []
        for item in items:
            out.append(getattr(item, "text", "") or "")
            out.extend(getattr(child, "text", "") or ""
                       for child in getattr(item, "_content", []))
        return " ".join(out)

    joined = texts(flat)
    assert "Stitch count per round" in joined          # the one chart
    assert "Where each piece is attached" in joined    # the one anchor diagram
    # Removed figures and internal captions stay out of the plan.
    for banned in ("circle diagram", "repository generator", "Stitch map",
                   "How the written size compares", "worked silhouette",
                   "Round diagram", "Making it: step 2", "Making it: step 3"):
        assert banned.lower() not in joined.lower(), banned
    # Only the step-1 making image is placed.
    assert "Making it: step 1" in joined


def test_rendered_pdf_is_us_letter_with_bookmarks_lang_and_embedded_fonts(tmp_path: Path):
    pymupdf = pytest.importorskip("pymupdf")
    from scripts.md_to_pdf import render

    src = tmp_path / "synthetic.md"
    src.write_text(VALID_MD, encoding="utf-8")
    out = tmp_path / "synthetic.pdf"
    render(src, out, "Novality Store | US Terms", "Synthetic footer;",
           cover_page=True, design_code="NS-99")
    doc = pymupdf.open(str(out))
    assert doc[0].rect.width == pytest.approx(612) and doc[0].rect.height == pytest.approx(792)
    toc = [entry[1] for entry in doc.get_toc()]
    assert "Instructions" in toc and "Safety - read this first" in toc
    catalog = doc.xref_object(doc.pdf_catalog(), compressed=False)
    assert "/Lang (en-US)" in catalog
    assert "/Outlines" in catalog
    fonts = {}
    for page in doc:
        for font in page.get_fonts(full=True):
            fonts[font[4]] = font
    assert fonts and all(f[1] not in ("", "n/a") for f in fonts.values())


def test_renderer_keeps_a_heading_with_only_its_first_figure_block(tmp_path: Path):
    pymupdf = pytest.importorskip("pymupdf")
    from scripts import md_to_pdf

    src = tmp_path / "synthetic.md"
    src.write_text(VALID_MD, encoding="utf-8")
    out = tmp_path / "synthetic.pdf"

    def hook(text, level):
        if text.strip() == "Instructions":
            return [md_to_pdf.Paragraph("first figure block"),
                    md_to_pdf.Paragraph("second figure block")]
        return []

    md_to_pdf.render(src, out, cover_page=False, figure_hook=hook)
    text = "\n".join(page.get_text() for page in pymupdf.open(str(out)))
    assert "Instructions" in text and "first figure block" in text
    assert "second figure block" in text


def test_renderer_no_longer_forces_a_page_break_before_finishing_and_assembly():
    """Item 13: a forced break left the page before it two-thirds blank."""
    import inspect

    from scripts import md_to_pdf

    source = inspect.getsource(md_to_pdf.parse)
    assert "CondPageBreak(min_keep)" in source  # headings still keep with content
    assert "flow.append(PageBreak())" not in source
