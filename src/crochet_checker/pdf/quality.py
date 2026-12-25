"""PDF publication quality inspection — REAL page inspection (V2 P1).

This pipeline is deliberately SEPARATE from text extraction:

* :mod:`crochet_checker.pdf.extraction` answers "what does the text say"
  (a synthetic text -> PDF -> text round-trip is an *extraction* test only);
* this module answers "how does each rendered page actually look" by
  opening the real uploaded PDF and inspecting its pages: text clipping and
  overflow, block overlap, font consistency, readability (font sizes,
  blank pages), image presence/resolution/blur, figure references without
  images, page numbering, header/footer collisions and consistency, broken
  symbols, page-break orphans, table integrity and finished-project image
  presence.

Guarantees:

* No assessed claim is ever made without real page inspection — the report
  carries ``inspection_kind`` and callers must check
  :func:`should_assess_pdf_publication` before treating the publication
  category as assessed.
* When the PDF backend (PyMuPDF) is unavailable the report is INCOMPLETE,
  never PASS and never a guessed score.
* Every check is always present with an explicit PASS/FAIL/INCOMPLETE
  status — a check never silently disappears from the report.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from types import SimpleNamespace
from typing import Any, Dict, List, Optional, Tuple, Union

PASS = "PASS"
FAIL = "FAIL"
INCOMPLETE = "INCOMPLETE"

INSPECTION_KIND = "real-page-inspection"
BACKEND_UNAVAILABLE_KIND = "backend-unavailable"
UNINSPECTABLE_KIND = "not-inspectable"

# Thresholds (documented, deterministic).
MIN_FONT_PT = 7.0
MAX_DISTINCT_FONTS = 5
MIN_IMAGE_PX = 100
MIN_SHARPNESS = 50.0          # mean squared Laplacian of grayscale pixels
HEADER_FOOTER_BAND = 0.08     # fraction of page height
NUMBERING_BAND = 0.92
OVERLAP_AREA_RATIO = 0.40     # of the smaller block
BBOX_TOLERANCE_PT = 1.0

_FIGURE_RE = re.compile(r"\b(?:fig(?:ure)?|photo|image)\s*\d+", re.IGNORECASE)
_FINISHED_RE = re.compile(
    r"\b(?:finished|final|complete(?:d)?)\s+"
    r"(?:object|project|result|piece)\b", re.IGNORECASE)
_PAGE_NUM_RE = re.compile(r"^\s*(?:page\s*)?(\d{1,4})\s*$", re.IGNORECASE)
_BROKEN_RE = re.compile(r"[\ufffd\x00-\x08\x0b\x0c\x0e-\x1f]")


@dataclass
class QualityCheck:
    """One publication-quality check with an explicit status."""

    check_id: str
    title: str
    status: str  # PASS | FAIL | INCOMPLETE
    detail: str = ""
    evidence: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "check_id": self.check_id,
            "title": self.title,
            "status": self.status,
            "detail": self.detail,
            "evidence": list(self.evidence),
        }


@dataclass
class PdfQualityReport:
    """Result of inspecting the REAL pages of one PDF."""

    source: str = ""
    inspection_kind: str = UNINSPECTABLE_KIND
    backend: str = ""
    page_count: int = 0
    checks: List[QualityCheck] = field(default_factory=list)

    @property
    def status(self) -> str:
        if not self.checks:
            return INCOMPLETE
        statuses = {c.status for c in self.checks}
        if FAIL in statuses:
            return FAIL
        if INCOMPLETE in statuses:
            return INCOMPLETE
        return PASS

    @property
    def inspected(self) -> bool:
        """True only when real pages were actually opened and examined."""
        return (self.inspection_kind == INSPECTION_KIND
                and self.page_count > 0)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "source": self.source,
            "inspection_kind": self.inspection_kind,
            "backend": self.backend,
            "page_count": self.page_count,
            "status": self.status,
            "checks": [c.to_dict() for c in self.checks],
        }


def should_assess_pdf_publication(report: Optional[PdfQualityReport]) -> bool:
    """The publication category may only be scored when real pages were
    inspected (backend available, document opened). Extraction round-trips
    and backend failures never qualify."""
    return report is not None and report.inspected


# ---------------------------------------------------------------------------
# Pure detection helpers (unit-testable without a PDF backend)
# ---------------------------------------------------------------------------

def detect_overflow(spans: List[Dict[str, Any]], page_rect: Tuple[float, float, float, float],
                    tol: float = BBOX_TOLERANCE_PT) -> List[str]:
    """Text spans whose bbox leaves the page (clipping/overflow)."""
    x0, y0, x1, y1 = page_rect
    bad = []
    for sp in spans:
        bx0, by0, bx1, by1 = sp.get("bbox", (0, 0, 0, 0))
        if (bx0 < x0 - tol or by0 < y0 - tol
                or bx1 > x1 + tol or by1 > y1 + tol):
            bad.append(f"{sp.get('page')}:{sp.get('text', '')[:40]!r} "
                       f"bbox=({bx0:.1f},{by0:.1f},{bx1:.1f},{by1:.1f})")
    return bad


def detect_overlaps(blocks: List[Dict[str, Any]]) -> List[str]:
    """Pairs of text blocks on one page overlapping by more than 40% of the
    smaller block's area (lines printed on top of each other)."""
    bad = []
    for i in range(len(blocks)):
        for j in range(i + 1, len(blocks)):
            a, b = blocks[i]["bbox"], blocks[j]["bbox"]
            ix0, iy0 = max(a[0], b[0]), max(a[1], b[1])
            ix1, iy1 = min(a[2], b[2]), min(a[3], b[3])
            if ix1 <= ix0 or iy1 <= iy0:
                continue
            inter = (ix1 - ix0) * (iy1 - iy0)
            area_a = max((a[2] - a[0]) * (a[3] - a[1]), 1e-6)
            area_b = max((b[2] - b[0]) * (b[3] - b[1]), 1e-6)
            if inter / min(area_a, area_b) > OVERLAP_AREA_RATIO:
                bad.append(
                    f"page {blocks[i].get('page')}: "
                    f"{blocks[i].get('text', '')[:30]!r} overlaps "
                    f"{blocks[j].get('text', '')[:30]!r}")
    return bad


def assess_font_consistency(fonts: List[str]) -> Tuple[str, str]:
    """Fewer than MAX_DISTINCT_FONTS distinct families = consistent."""
    distinct = sorted({f for f in fonts if f})
    if len(distinct) > MAX_DISTINCT_FONTS:
        return FAIL, (f"{len(distinct)} distinct fonts (>{MAX_DISTINCT_FONTS}): "
                      f"{', '.join(distinct[:8])}")
    return PASS, f"{len(distinct)} distinct font(s): {', '.join(distinct) or 'n/a'}"


def assess_readability(sizes: List[float], blank_pages: List[int]) -> Tuple[str, str]:
    problems = []
    if sizes and min(sizes) < MIN_FONT_PT:
        problems.append(f"minimum font size {min(sizes):.1f}pt "
                        f"< {MIN_FONT_PT}pt")
    if blank_pages:
        problems.append(f"blank page(s) with no text and no images: "
                        f"{blank_pages}")
    if problems:
        return FAIL, "; ".join(problems)
    return PASS, (f"min font {min(sizes):.1f}pt" if sizes
                  else "no text present (image-only pages)")


def assess_page_numbering(page_texts: List[str]) -> Tuple[str, str]:
    """Consistent footer numbering, or none at all (never partial)."""
    numbered = []
    for i, text in enumerate(page_texts, 1):
        lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
        footer = lines[-3:] if lines else []
        has = any(_PAGE_NUM_RE.match(ln) and int(_PAGE_NUM_RE.match(ln).group(1)) == i
                  for ln in footer)
        numbered.append(has)
    count = sum(numbered)
    if count == 0:
        return PASS, "no page numbering present (nothing inconsistent)"
    if count == len(page_texts):
        return PASS, f"page numbers present on all {len(page_texts)} pages"
    missing = [i + 1 for i, has in enumerate(numbered) if not has]
    return FAIL, f"inconsistent page numbering; missing on page(s) {missing}"


def assess_header_footer(header_texts: List[str],
                         collisions: List[str]) -> Tuple[str, str]:
    if collisions:
        return FAIL, ("header/footer collides with page content: "
                      + "; ".join(collisions[:3]))
    running = [t for t in header_texts if t]
    if len(running) > 1 and len(set(running)) > 2:
        return FAIL, (f"inconsistent running headers: "
                      f"{sorted(set(running))[:4]}")
    return PASS, "no header/footer collisions; running elements consistent"


def assess_broken_symbols(page_texts: List[str]) -> Tuple[str, str]:
    bad = []
    for i, text in enumerate(page_texts, 1):
        for m in _BROKEN_RE.finditer(text):
            bad.append(f"page {i}: {m.group(0)!r} at offset {m.start()}")
    if bad:
        return FAIL, f"broken/replacement symbols: {'; '.join(bad[:5])}"
    return PASS, "no replacement/control characters in extracted text"


def assess_orphan_headings(page_blocks: List[List[Dict[str, Any]]]) -> Tuple[str, str]:
    """A short heading-like block alone at the bottom of a page, with a long
    paragraph opening the next page, is an orphaned heading at a page break."""
    orphans = []
    for i in range(len(page_blocks) - 1):
        cur = page_blocks[i]
        nxt = page_blocks[i + 1]
        if not cur or not nxt:
            continue
        last = max(cur, key=lambda b: b["bbox"][1])
        first = min(nxt, key=lambda b: b["bbox"][1])
        last_text = last.get("text", "").strip()
        first_text = first.get("text", "").strip()
        if _PAGE_NUM_RE.match(last_text):
            # A footer page number is not a heading: look at the block above.
            rest = [b for b in cur if b is not last]
            if not rest:
                continue
            last = max(rest, key=lambda b: b["bbox"][1])
            last_text = last.get("text", "").strip()
        if (0 < len(last_text) <= 40 and len(first_text) > 60
                and not last_text.endswith((".", ":", ";"))):
            orphans.append(f"page {i + 1}: heading {last_text!r} separated "
                           f"from its paragraph")
    if orphans:
        return FAIL, "; ".join(orphans[:3])
    return PASS, "no orphaned headings at page breaks"


def assess_sharpness(gray: Any) -> float:
    """Mean squared Laplacian of a grayscale numpy array (blur metric)."""
    import numpy as np  # local import: optional dependency

    g = gray.astype("float64")
    if g.shape[0] < 3 or g.shape[1] < 3:
        return float("inf")  # too small to blur: treat as sharp
    lap = (4 * g[1:-1, 1:-1] - g[:-2, 1:-1] - g[2:, 1:-1]
           - g[1:-1, :-2] - g[1:-1, 2:])
    return float((lap ** 2).mean())


# ---------------------------------------------------------------------------
# Real page inspection
# ---------------------------------------------------------------------------

def _load_fitz():
    try:
        import fitz  # PyMuPDF
        return fitz, None
    except Exception as exc:  # noqa: BLE001 - backend availability is env state
        return None, f"{type(exc).__name__}: {exc}"


def inspect_pdf_quality(pdf: Union[str, bytes]) -> PdfQualityReport:
    """Inspect the REAL pages of an uploaded PDF for publication quality.

    ``pdf`` is a filesystem path or the raw bytes of the file. Returns a
    report whose ``status`` is PASS / FAIL / INCOMPLETE; a missing backend
    or an unopenable document yields INCOMPLETE (inspection did not happen —
    never a pass, never a guessed assessment).
    """
    if isinstance(pdf, (bytes, bytearray)):
        source = "<bytes>"
        data = bytes(pdf)
    else:
        source = str(pdf)
        try:
            with open(pdf, "rb") as fh:
                data = fh.read()
        except OSError as exc:
            return PdfQualityReport(
                source=source, inspection_kind=UNINSPECTABLE_KIND,
                checks=[QualityCheck(
                    "document_readable", "Document readable", INCOMPLETE,
                    f"cannot read file: {type(exc).__name__}: {exc}")])

    fitz, err = _load_fitz()
    if fitz is None:
        return PdfQualityReport(
            source=source, inspection_kind=BACKEND_UNAVAILABLE_KIND,
            backend="",
            checks=[QualityCheck(
                "backend_available", "PDF inspection backend available",
                INCOMPLETE,
                f"PyMuPDF unavailable: {err}. Publication quality was NOT "
                "assessed (INCOMPLETE) — never inferred from extraction.")])

    try:
        doc = fitz.open(stream=data, filetype="pdf")
    except Exception as exc:  # noqa: BLE001 - corrupt upload
        return PdfQualityReport(
            source=source, inspection_kind=UNINSPECTABLE_KIND,
            backend="PyMuPDF",
            checks=[QualityCheck(
                "document_readable", "Document readable", INCOMPLETE,
                f"cannot open PDF: {type(exc).__name__}: {exc}")])

    report = PdfQualityReport(source=source, inspection_kind=INSPECTION_KIND,
                              backend="PyMuPDF", page_count=doc.page_count)
    if doc.page_count == 0:
        report.checks.append(QualityCheck(
            "document_structure", "Document structure", FAIL,
            "document has zero pages"))
        doc.close()
        return report

    overflow: List[str] = []
    overlaps: List[str] = []
    fonts: List[str] = []
    sizes: List[float] = []
    page_texts: List[str] = []
    page_blocks: List[List[Dict[str, Any]]] = []
    header_texts: List[str] = []
    header_collisions: List[str] = []
    broken_span_pages: set = set()
    blank_pages: List[int] = []
    figure_pages_missing_image: List[int] = []
    table_pages: set = set()
    image_problems: List[str] = []
    image_count = 0
    sharpness_values: List[Tuple[int, float]] = []
    sharpness_error: Optional[str] = None

    for pno in range(doc.page_count):
        page = doc.load_page(pno)
        rect = page.rect
        d = page.get_text("dict")
        spans = []
        blocks = []
        page_text_parts = []
        for b in d.get("blocks", []):
            if b.get("type") != 0:
                continue
            btext = ""
            for line in b.get("lines", []):
                for sp in line.get("spans", []):
                    txt = sp.get("text", "")
                    btext += txt
                    spans.append({"page": pno + 1, "text": txt,
                                  "bbox": tuple(sp.get("bbox", (0, 0, 0, 0)))})
                    fonts.append(sp.get("font", ""))
                    sizes.append(float(sp.get("size", 0) or 0))
                    if _BROKEN_RE.search(txt):
                        broken_span_pages.add(pno + 1)
            if btext.strip():
                blocks.append({"page": pno + 1, "text": btext.strip(),
                               "bbox": tuple(b.get("bbox", (0, 0, 0, 0)))})
                page_text_parts.append(btext)
        page_blocks.append(blocks)
        page_texts.append("\n".join(page_text_parts))

        overflow.extend(detect_overflow(
            [{"page": pno + 1, "text": s["text"], "bbox": s["bbox"]}
             for s in spans], (rect.x0, rect.y0, rect.x1, rect.y1)))
        overlaps.extend(detect_overlaps(blocks))

        # header/footer bands + collisions with body content
        for blk in blocks:
            x0, y0, x1, y1 = blk["bbox"]
            if y1 <= rect.y0 + rect.height * HEADER_FOOTER_BAND and y0 < \
                    rect.y0 + rect.height * HEADER_FOOTER_BAND:
                header_texts.append(re.sub(r"\s+", " ", blk["text"])[:60])
                for body in blocks:
                    if body is blk:
                        continue
                    bx0, by0, bx1, by1 = body["bbox"]
                    if by0 > rect.y0 + rect.height * HEADER_FOOTER_BAND and \
                            not (bx1 <= x0 or bx0 >= x1 or by1 <= y0 or by0 >= y1):
                        header_collisions.append(
                            f"page {pno + 1}: header {blk['text'][:30]!r} "
                            f"overlaps body {body['text'][:30]!r}")

        # images on this page
        images = page.get_images(full=True)
        if not images and not page_text_parts:
            blank_pages.append(pno + 1)
        for img in images:
            xref = img[0]
            image_count += 1
            try:
                info = doc.extract_image(xref)
                w, h = info.get("width", 0), info.get("height", 0)
                if min(w, h) < MIN_IMAGE_PX:
                    image_problems.append(
                        f"page {pno + 1}: image {w}x{h}px "
                        f"< {MIN_IMAGE_PX}px")
                try:
                    pix = fitz.Pixmap(doc, xref)
                    if pix.n != 1:
                        pix = fitz.Pixmap(fitz.csGRAY, pix)
                    import numpy as np
                    gray = np.frombuffer(pix.samples, dtype="uint8").reshape(
                        pix.height, pix.width)
                    sharpness_values.append(
                        (pno + 1, assess_sharpness(gray)))
                except ImportError as exc:
                    sharpness_error = f"numpy unavailable: {exc}"
                except Exception as exc:  # noqa: BLE001
                    sharpness_error = f"{type(exc).__name__}: {exc}"
            except Exception as exc:  # noqa: BLE001
                image_problems.append(
                    f"page {pno + 1}: unreadable image ({type(exc).__name__})")

        # figure references without any image on that page
        if _FIGURE_RE.search(page_texts[pno]) and not images:
            figure_pages_missing_image.append(pno + 1)

        # table-like grid detection (many stroked rectangles)
        try:
            drawings = page.get_drawings()
            rects = [dr for dr in drawings if dr.get("type") in ("re", "qu")]
            if len(rects) >= 8:
                table_pages.add(pno + 1)
        except Exception:  # noqa: BLE001 - detection is best effort
            pass

    # ---- build the checks (every check always present) ----
    checks: List[QualityCheck] = []
    checks.append(QualityCheck(
        "document_structure", "Document structure", PASS,
        f"{doc.page_count} page(s), opened with PyMuPDF"))
    checks.append(QualityCheck(
        "page_overflow", "Text clipping / overflow", FAIL if overflow else PASS,
        f"{len(overflow)} span(s) outside the page" if overflow
        else "all text inside page bounds",
        overflow[:10]))
    checks.append(QualityCheck(
        "text_overlap", "Overlapping text blocks", FAIL if overlaps else PASS,
        f"{len(overlaps)} overlapping block pair(s)" if overlaps
        else "no overlapping blocks", overlaps[:10]))
    st, detail = assess_font_consistency(fonts)
    checks.append(QualityCheck("font_consistency", "Font consistency", st, detail))
    st, detail = assess_readability(sizes, blank_pages)
    checks.append(QualityCheck("readability", "Readability", st, detail))

    if image_problems:
        checks.append(QualityCheck(
            "image_resolution", "Image resolution", FAIL,
            "; ".join(image_problems[:5]), image_problems[:10]))
    else:
        checks.append(QualityCheck(
            "image_resolution", "Image resolution", PASS,
            f"{image_count} image(s) at ≥{MIN_IMAGE_PX}px"
            if image_count else "no raster images present"))

    blurry = [f"page {p}: sharpness {v:.1f} < {MIN_SHARPNESS}"
              for p, v in sharpness_values if v < MIN_SHARPNESS]
    if blurry:
        checks.append(QualityCheck(
            "image_blur", "Image sharpness", FAIL,
            f"{len(blurry)} blurry image(s): " + "; ".join(blurry[:3]),
            blurry[:10]))
    elif image_count and sharpness_error:
        # Images exist but sharpness could not be computed: honest INCOMPLETE,
        # never a silent PASS.
        checks.append(QualityCheck(
            "image_blur", "Image sharpness", INCOMPLETE,
            f"could not compute sharpness for {image_count} image(s): "
            f"{sharpness_error}"))
    else:
        checked = len(sharpness_values)
        checks.append(QualityCheck(
            "image_blur", "Image sharpness", PASS,
            f"{checked} image(s) checked" if checked
            else "no raster images present"))

    if figure_pages_missing_image:
        checks.append(QualityCheck(
            "images_missing", "Referenced figures present", FAIL,
            f"figure reference(s) without an image on page(s) "
            f"{figure_pages_missing_image}", []))
    else:
        checks.append(QualityCheck(
            "images_missing", "Referenced figures present", PASS,
            "every figure reference has an image on its page"
            if image_count else "no figure references present"))

    st, detail = assess_page_numbering(page_texts)
    checks.append(QualityCheck("page_numbering", "Page numbering", st, detail))
    st, detail = assess_header_footer(header_texts, header_collisions)
    checks.append(QualityCheck("headers_footers", "Headers / footers", st, detail))
    st, detail = assess_broken_symbols(page_texts)
    checks.append(QualityCheck("broken_symbols", "Broken symbols", st, detail))

    overflow_by_page = {int(e.split(":", 1)[0].split()[-1])
                        for e in overflow if ":" in e}
    table_bad = sorted(table_pages & overflow_by_page)
    checks.append(QualityCheck(
        "tables", "Table integrity",
        FAIL if table_bad else PASS,
        f"clipped table content on page(s) {table_bad}" if table_bad
        else (f"{len(table_pages)} table-like region(s) intact"
              if table_pages else "no table-like regions detected")))

    st, detail = assess_orphan_headings(page_blocks)
    checks.append(QualityCheck("page_breaks", "Page-break orphans", st, detail))

    first_text = page_texts[0] if page_texts else ""
    claimed = bool(_FINISHED_RE.search(first_text))
    if claimed and image_count == 0:
        checks.append(QualityCheck(
            "finished_project_image", "Finished-project image", FAIL,
            "document claims a finished/final project but contains no images"))
    else:
        checks.append(QualityCheck(
            "finished_project_image", "Finished-project image", PASS,
            "finished-project image present" if (claimed and image_count)
            else "no finished-project claim on the cover page"))

    report.checks = checks
    doc.close()
    return report


# ---------------------------------------------------------------------------
# Scoring integration
# ---------------------------------------------------------------------------

def quality_findings(report: PdfQualityReport) -> List[SimpleNamespace]:
    """Failed publication checks as finding objects for normalization.

    Only real, inspected reports yield findings; an INCOMPLETE/backend
    report yields none (the category stays unassessed instead).
    """
    if not should_assess_pdf_publication(report):
        return []
    out: List[SimpleNamespace] = []
    for c in report.checks:
        if c.status != FAIL:
            continue
        out.append(SimpleNamespace(
            code=f"PDF-{c.check_id}",
            message=f"{c.title}: {c.detail}",
            severity="warning",      # publication defects deduct only from
            line_number=0,           # the pdf_publication bucket
            evidence="; ".join(c.evidence[:3]) or c.detail,
            classification=None,
        ))
    return out


def assessed_categories_for(report: Optional[PdfQualityReport]) -> List[str]:
    """The publication category is assessed ONLY after real page inspection."""
    if should_assess_pdf_publication(report):
        return ["pdf_publication"]
    return []


__all__ = [
    "PASS", "FAIL", "INCOMPLETE",
    "INSPECTION_KIND", "BACKEND_UNAVAILABLE_KIND",
    "QualityCheck", "PdfQualityReport",
    "inspect_pdf_quality", "should_assess_pdf_publication",
    "quality_findings", "assessed_categories_for",
    "detect_overflow", "detect_overlaps", "assess_font_consistency",
    "assess_readability", "assess_page_numbering", "assess_header_footer",
    "assess_broken_symbols", "assess_orphan_headings", "assess_sharpness",
]
