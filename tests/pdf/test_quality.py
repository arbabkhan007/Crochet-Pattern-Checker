"""PDF publication-quality pipeline tests (V2 P1).

Proves that quality assessment inspects REAL rendered pages (not an
extraction round-trip), that every check is always present with an explicit
status, that a missing backend yields INCOMPLETE (never PASS), and that the
scoring category is only ever assessed after real page inspection.
"""

from __future__ import annotations

import json
import zlib
import struct
from pathlib import Path

import pytest

from crochet_checker.pdf.quality import (
    BACKEND_UNAVAILABLE_KIND,
    FAIL,
    INCOMPLETE,
    INSPECTION_KIND,
    PASS,
    assess_broken_symbols,
    assess_font_consistency,
    assess_orphan_headings,
    assess_page_numbering,
    assess_readability,
    detect_overflow,
    detect_overlaps,
    inspect_pdf_quality,
    quality_findings,
    should_assess_pdf_publication,
    assessed_categories_for,
)


# ---------------------------------------------------------------------------
# PDF builders (real PDFs via PyMuPDF — the same backend we inspect with)
# ---------------------------------------------------------------------------

def _fitz():
    fitz = pytest.importorskip("fitz")
    return fitz


def _clean_pdf_bytes() -> bytes:
    fitz = _fitz()
    doc = fitz.open()
    for i in range(2):
        page = doc.new_page(width=595, height=842)
        y = 72
        for para in range(6):
            page.insert_text(
                (50, y),
                f"Page {i + 1} paragraph {para}: single crochet stitches "
                "are worked evenly across the round with consistent tension "
                "and the count remains correct throughout the fabric.",
                fontsize=11, fontname="helv")
            y += 40
        page.insert_text((280, 820), str(i + 1), fontsize=9, fontname="helv")
    data = doc.tobytes()
    doc.close()
    return data


def _defect_pdf_bytes() -> bytes:
    fitz = _fitz()
    doc = fitz.open()
    page = doc.new_page(width=595, height=842)
    page.insert_text((50, 72), "Normal heading line", fontsize=14,
                     fontname="helv")
    # Text that runs far past the right page edge (clipping/overflow):
    page.insert_text((540, 110),
                     "This line starts at the right margin and extends far "
                     "beyond the right edge of this page entirely",
                     fontsize=11, fontname="helv")           # overflow
    page.insert_text((50, 150), "tiny five point text", fontsize=5,
                     fontname="helv")                        # readability
    page.insert_text((50, 180), "broken symbol here: \x01 end",
                     fontsize=11, fontname="helv")           # broken symbol
    page.insert_text((50, 820), "1", fontsize=9, fontname="helv")  # page 1 only
    page2 = doc.new_page(width=595, height=842)
    page2.insert_text((50, 72), "Second page without a footer number",
                      fontsize=11, fontname="helv")          # numbering gap
    data = doc.tobytes()
    doc.close()
    return data


def _finished_claim_no_image_pdf() -> bytes:
    fitz = _fitz()
    doc = fitz.open()
    page = doc.new_page(width=595, height=842)
    page.insert_text((50, 72), "Finished object photo coming soon",
                     fontsize=12, fontname="helv")   # claim, no image
    data = doc.tobytes()
    doc.close()
    return data


def _write_png(path: Path, rows) -> None:
    """Minimal RGB PNG writer (stdlib only)."""
    def chunk(tag, payload):
        return (struct.pack(">I", len(payload)) + tag + payload
                + struct.pack(">I", zlib.crc32(tag + payload)))

    height = len(rows)
    width = len(rows[0]) // 3
    raw = b"".join(b"\x00" + bytes(r) for r in rows)
    png = (b"\x89PNG\r\n\x1a\n"
           + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(raw))
           + chunk(b"IEND", b""))
    path.write_bytes(png)


def _image_pdf_bytes(tmp_path: Path, *, blurry: bool, size: int = 300) -> bytes:
    fitz = _fitz()
    import numpy as np
    if blurry:
        arr = np.full((size, size, 3), 128, dtype="uint8")   # flat = no edges
    else:
        rng = np.random.default_rng(7)
        arr = rng.integers(0, 255, (size, size, 3), dtype="uint8")
    tmp_path.mkdir(parents=True, exist_ok=True)
    png = tmp_path / ("blurry.png" if blurry else "sharp.png")
    _write_png(png, [row.tobytes() for row in arr])
    doc = fitz.open()
    page = doc.new_page(width=595, height=842)
    page.insert_text((50, 72), "Object with photo", fontsize=12,
                     fontname="helv")
    page.insert_image(fitz.Rect(50, 100, 350, 400), filename=str(png))
    data = doc.tobytes()
    doc.close()
    return data


# ---------------------------------------------------------------------------
# Pure helper tests
# ---------------------------------------------------------------------------

def test_detect_overflow_flags_off_page_spans():
    spans = [{"page": 1, "text": "ok", "bbox": (50, 50, 200, 62)},
             {"page": 1, "text": "bad", "bbox": (-20, 50, 180, 62)}]
    bad = detect_overflow(spans, (0, 0, 595, 842))
    assert len(bad) == 1 and "bad" in bad[0]


def test_detect_overlaps_flags_same_area_blocks():
    blocks = [
        {"page": 1, "text": "first line printed here",
         "bbox": (50, 100, 400, 115)},
        {"page": 1, "text": "second line on top",
         "bbox": (50, 101, 400, 116)},
        {"page": 1, "text": "far below", "bbox": (50, 500, 400, 515)},
    ]
    bad = detect_overlaps(blocks)
    assert len(bad) == 1 and "overlaps" in bad[0]


def test_font_consistency_threshold():
    st, _ = assess_font_consistency(["helv"] * 10)
    assert st == PASS
    st, detail = assess_font_consistency([f"f{i}" for i in range(7)])
    assert st == FAIL and "7 distinct" in detail


def test_readability_flags_tiny_fonts_and_blank_pages():
    st, detail = assess_readability([11.0, 5.0], [])
    assert st == FAIL and "5.0pt" in detail
    st, _ = assess_readability([11.0], [2])
    assert st == FAIL
    st, _ = assess_readability([11.0], [])
    assert st == PASS


def test_page_numbering_consistent_or_absent_never_partial():
    st, _ = assess_page_numbering(["body\n1", "body\n2"])
    assert st == PASS
    st, _ = assess_page_numbering(["body", "body"])
    assert st == PASS          # absent is fine (never claimed)
    st, detail = assess_page_numbering(["body\n1", "body"])
    assert st == FAIL and "missing on page(s) [2]" in detail


def test_broken_symbols_detection():
    st, detail = assess_broken_symbols(["clean text", "bad \ufffd here"])
    assert st == FAIL and "page 2" in detail
    st, _ = assess_broken_symbols(["nothing wrong"])
    assert st == PASS


def test_orphan_heading_detection():
    page1 = [{"text": "The Body Section", "bbox": (50, 780, 300, 800)}]
    page2 = [{"text": "This long paragraph continues immediately with the "
                      "rest of the instructions for the next rounds.",
              "bbox": (50, 60, 500, 160)}]
    st, detail = assess_orphan_headings([page1, page2])
    assert st == FAIL and "heading" in detail
    st, _ = assess_orphan_headings([[{"text": "Ends with a full line of "
                                               "instructions that is long.",
                                      "bbox": (50, 780, 500, 800)}],
                                    page2])
    assert st == PASS


# ---------------------------------------------------------------------------
# Real page inspection
# ---------------------------------------------------------------------------

def test_clean_pdf_passes_real_inspection():
    data = _clean_pdf_bytes()
    report = inspect_pdf_quality(data)
    assert report.inspection_kind == INSPECTION_KIND
    assert report.page_count == 2
    # every required check present, explicitly
    ids = {c.check_id for c in report.checks}
    for required in ("document_structure", "page_overflow", "text_overlap",
                     "font_consistency", "readability", "image_resolution",
                     "image_blur", "images_missing", "page_numbering",
                     "headers_footers", "broken_symbols", "tables",
                     "page_breaks", "finished_project_image"):
        assert required in ids, required
    assert all(c.status in (PASS, FAIL, INCOMPLETE) for c in report.checks)
    assert report.status == PASS, [
        (c.check_id, c.detail) for c in report.checks if c.status != PASS]
    assert should_assess_pdf_publication(report) is True
    assert assessed_categories_for(report) == ["pdf_publication"]


def test_defect_pdf_fails_specific_checks():
    data = _defect_pdf_bytes()
    report = inspect_pdf_quality(data)
    assert report.inspection_kind == INSPECTION_KIND
    by_id = {c.check_id: c for c in report.checks}
    assert by_id["page_overflow"].status == FAIL
    assert by_id["readability"].status == FAIL      # 5pt text
    assert by_id["broken_symbols"].status == FAIL   # replacement char
    assert by_id["page_numbering"].status == FAIL   # page 2 unnumbered
    assert report.status == FAIL
    # failed checks produce publication findings (scored only in their bucket)
    findings = quality_findings(report)
    assert findings, "failed inspection must yield findings"
    assert all(f.severity == "warning" for f in findings)
    assert all(f.code.startswith("PDF-") for f in findings)


def test_finished_claim_without_image_fails():
    report = inspect_pdf_quality(_finished_claim_no_image_pdf())
    by_id = {c.check_id: c for c in report.checks}
    assert by_id["finished_project_image"].status == FAIL
    assert report.status == FAIL


def test_blurry_and_small_images_fail_image_checks(tmp_path):
    report = inspect_pdf_quality(_image_pdf_bytes(tmp_path, blurry=True,
                                                  size=300))
    by_id = {c.check_id: c for c in report.checks}
    assert by_id["image_blur"].status == FAIL

    small = inspect_pdf_quality(
        _image_pdf_bytes(tmp_path / "s", blurry=False, size=60))
    by_id = {c.check_id: c for c in small.checks}
    assert by_id["image_resolution"].status == FAIL


def test_sharp_large_image_passes_image_checks(tmp_path):
    report = inspect_pdf_quality(_image_pdf_bytes(tmp_path, blurry=False,
                                                  size=300))
    by_id = {c.check_id: c for c in report.checks}
    assert by_id["image_blur"].status == PASS
    assert by_id["image_resolution"].status == PASS
    assert by_id["images_missing"].status == PASS


def test_missing_backend_is_incomplete_never_pass(monkeypatch):
    import crochet_checker.pdf.quality as q

    monkeypatch.setattr(q, "_load_fitz",
                        lambda: (None, "ImportError: simulated missing fitz"))
    report = q.inspect_pdf_quality(_clean_pdf_bytes())
    assert report.status == INCOMPLETE
    assert report.inspection_kind == BACKEND_UNAVAILABLE_KIND
    assert should_assess_pdf_publication(report) is False
    assert assessed_categories_for(report) == []
    assert quality_findings(report) == []
    assert report.checks and all(c.status == INCOMPLETE for c in report.checks)


def test_unreadable_file_is_incomplete_not_assessed(tmp_path):
    missing = tmp_path / "nope.pdf"
    report = inspect_pdf_quality(str(missing))
    assert report.status == INCOMPLETE
    assert should_assess_pdf_publication(report) is False

    junk = tmp_path / "junk.pdf"
    junk.write_bytes(b"this is not a pdf at all")
    report2 = inspect_pdf_quality(str(junk))
    assert report2.status == INCOMPLETE
    assert should_assess_pdf_publication(report2) is False


def test_extraction_roundtrip_is_not_quality_assessment(tmp_path):
    """A synthetic text -> PDF -> text round-trip proves extraction only;
    publication quality is claimed solely from real page inspection."""
    fitz = _fitz()
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 72), "R1: mr 6\nR2: sc *6")
    pdf_path = tmp_path / "roundtrip.pdf"
    doc.save(str(pdf_path))
    doc.close()

    # extraction of the text works...
    from crochet_checker.pdf.extraction import extract_text
    extracted = extract_text(pdf_path.read_bytes())
    assert extracted.status == "success"
    assert "mr 6" in extracted.text

    # ...but quality comes only from inspecting the real pages:
    report = inspect_pdf_quality(str(pdf_path))
    assert report.inspection_kind == INSPECTION_KIND
    assert should_assess_pdf_publication(report) is True
