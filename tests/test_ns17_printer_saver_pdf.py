"""NS-17 printer-saver companion: the printed build is gated and A4 ink-friendly.

Checks the tracked PDF when present, and uses synthetic markdown for the
gate/refusal tests so no pattern text is embedded here.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from corrections import build_printer_saver_pdf as ps  # noqa: E402

NS17 = ROOT / "corrections" / "audit_patterns" / "17_Year_of_the_Fire_Goat_2027_Plushie_Set.md"
PS_PDF = (
    ROOT
    / "corrections"
    / "pdf"
    / "NS-17_Year_of_the_Fire_Goat_2027_Plushie_Set_PRINTER_SAVER.pdf"
)
needs_ps_pdf = pytest.mark.skipif(not PS_PDF.is_file(), reason="printer-saver PDF absent")
needs_ns17 = pytest.mark.skipif(not NS17.is_file(), reason="NS-17 master absent")

BROKEN = """# Synthetic Pattern

> Design Code NS-99 · Novality Crochet Studio · US crochet terms

A synthetic summary.

## Instructions

### 1. Body — one piece

| Rnd | Instruction | Sts | Note |
|---|---|---|---|
| R1 | 6 sc in MR | (6) | - |
| R2 | inc in each st around | (99) | wrong |
"""


def test_build_is_refused_when_the_source_breaks_an_axiom():
    with pytest.raises(SystemExit) as excinfo:
        ps.verify_master(BROKEN)
    assert "build refused" in str(excinfo.value)


@needs_ns17
def test_ns17_master_passes_all_three_machines_and_reports_147_rounds():
    text = NS17.read_text(encoding="utf-8")
    verdict = ps.verify_master(text)
    assert verdict.rounds_verified == verdict.rounds_total == 147
    assert verdict.canonical_status == "VERIFIED_PASS"
    assert verdict.canonical_findings == 0
    assert verdict.axioms_proved == verdict.axioms_ran >= 1
    assert verdict.claims == (
        "Stitch counts mathematically verified: 147 of 147 rounds (crochet-check)."
    )
    assert verdict.legend.startswith("Five-axiom core:")


@needs_ps_pdf
def test_printer_saver_pdf_is_a4_monochrome_and_image_free():
    pymupdf = pytest.importorskip("pymupdf")

    doc = pymupdf.open(str(PS_PDF))
    assert doc.page_count >= 10
    for page in doc:
        assert abs(page.rect.width - 595.28) < 1.0, "printer-saver is A4"
        assert abs(page.rect.height - 841.89) < 1.0
        assert not page.get_images(full=True), "no raster art in the printer edition"
    for page in doc:
        for drawing in page.get_drawings():
            for key in ("color", "fill"):
                colour = drawing.get(key)
                if colour and not (
                    abs(colour[0] - colour[1]) < 1e-6 and abs(colour[1] - colour[2]) < 1e-6
                ):
                    raise AssertionError(f"non-grey drawing: {colour}")


@needs_ps_pdf
def test_printer_saver_pdf_has_a_row_checkbox_for_every_construction_row():
    pymupdf = pytest.importorskip("pymupdf")

    doc = pymupdf.open(str(PS_PDF))
    text = "\n".join(page.get_text() for page in doc)
    # 147 counted rows + the finish-checklist boxes
    assert text.count("[ ]") >= 147
    assert "[ ] R1" in text
    assert "[ ] Row 1" in text


@needs_ps_pdf
def test_printer_saver_pdf_is_bookmarked_paginated_and_labelled():
    from pypdf import PdfReader

    pymupdf = pytest.importorskip("pymupdf")

    doc = pymupdf.open(str(PS_PDF))
    toc = doc.get_toc()
    assert len(toc) >= 20
    titles = {title for _level, title, _page in toc}
    for expected in (
        "Safety — read this first",
        "Materials",
        "Instructions",
        "Finishing & assembly",
        "Terms of Use",
    ):
        assert expected in titles, expected
    for page in doc:
        words = page.get_text("words")
        assert any(w[4] == "NOVALITY" for w in words), "running header on every page"
    reader = PdfReader(str(PS_PDF))
    assert reader.trailer["/Root"].get("/Lang") == "en-US"


@needs_ps_pdf
def test_printer_saver_contents_page_numbers_match_the_bookmarks():
    pymupdf = pytest.importorskip("pymupdf")

    doc = pymupdf.open(str(PS_PDF))
    contents = doc[2].get_text()
    assert "Contents" in contents
    toc = {title.strip(): page for _lvl, title, page in doc.get_toc()}
    # every listed section heading is a bookmark and the printed number is
    # the bookmark's own page
    page_lines = [line.strip() for line in contents.splitlines() if line.strip()]
    for i, line in enumerate(page_lines):
        if line.isdigit() and i > 0:
            heading = page_lines[i - 1]
            assert toc.get(heading) == int(line), (heading, line)


@needs_ps_pdf
def test_printer_saver_pdf_carries_the_companion_front_matter():
    pymupdf = pytest.importorskip("pymupdf")

    doc = pymupdf.open(str(PS_PDF))
    cover = doc[0].get_text()
    assert "DESIGN CODE NS 17" in cover
    assert "PRINTER-SAVER EDITION" in cover
    assert "BLACK + WHITE · WHITE BACKGROUNDS · PROGRESS BOXES" in cover
    assert "ABOUT THIS COMPANION FILE" in cover
    profile = doc[1].get_text()
    assert "Pattern profile" in profile
    assert "US TERMS" in profile and "INTERMEDIATE" in profile
    assert "Progress tracking" in profile and "Read before making" in profile
    last = doc[doc.page_count - 1].get_text()
    assert "Finish checklist & notes" in last
    assert "PROJECT NOTES" in last


@needs_ns17
def test_printer_saver_copy_is_supported_by_the_master():
    text = NS17.read_text(encoding="utf-8")
    ps.require_support(text, ps.PROFILE_SUPPORT, "the pattern profile")
    ps.require_support(text, ps.COLORWAY_SUPPORT, "the colorway swatches")
    ps.require_support(
        text, [support for _item, support in ps.FINISH_CHECKLIST], "the finish checklist"
    )
    facts = ps.quick_facts(text)
    cards = ps.profile_cards(facts)
    assert [label for label, _value in cards] == [
        "FORMAT",
        "SKILL LEVEL",
        "ACTIVE TIME",
        "FINISHED SIZE",
    ]
    assert dict(cards)["FORMAT"] == "US TERMS"
    assert dict(cards)["SKILL LEVEL"] == "INTERMEDIATE"
