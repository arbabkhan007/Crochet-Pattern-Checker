#!/usr/bin/env python3
"""Render one verified pattern as its A4 printer-saver companion PDF.

The printer-saver edition is the economical home-printing companion of a
pattern: A4, black on white, no raster artwork, no color, and a printable
``[ ]`` progress box at the start of every construction-table row.

Layout (measured from the NS-17 printer-saver reference, A4 595 x 842 pt):

* cover page framed at x 39.7 .. 555.6, y 39.1 .. 801.6; serif display title,
  ink band, yarn/hook band, boxed named colorway, "about this companion
  file" note, licence line;
* *Pattern profile* page: 4-card profile strip, nine-swatch colorway grid,
  progress-tracking + read-before-making notes, safety and copyright boxes;
* *Contents* page: serif section list with measured page numbers, then
  "How to use this pattern";
* the pattern body at the printer-saver type scale (h1 22 serif, h2 16 serif,
  h3 11.5 sans bold, h4 9.6 sans bold, body 9.2/9.6, cells 7.2, notes 7.2);
* *Finish checklist & notes* page: ``[ ]`` checklist plus ruled note lines.

Build gate: the cleaned Markdown is run through ``crochet-check`` (legacy),
the canonical machine engine and the axiom engine; the build refuses to write
a PDF unless all three pass, and the claims printed on the page are computed
from those runs (never typed in by hand).

Usage::

    python corrections/build_printer_saver_pdf.py NS-17 \\
        --out corrections/pdf/NS-17_Year_of_the_Fire_Goat_2027_Plushie_Set_PRINTER_SAVER.pdf
"""
from __future__ import annotations

import argparse
import atexit
import re
import shutil
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "src"))

from reportlab.lib import colors  # noqa: E402
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT  # noqa: E402
from reportlab.lib.fonts import addMapping  # noqa: E402
from reportlab.lib.pagesizes import A4  # noqa: E402
from reportlab.lib.styles import ParagraphStyle  # noqa: E402
from reportlab.lib.units import mm  # noqa: E402
from reportlab.pdfbase import pdfmetrics  # noqa: E402
from reportlab.pdfbase.ttfonts import TTFont  # noqa: E402
from reportlab.platypus import (  # noqa: E402
    BaseDocTemplate,
    CondPageBreak,
    Frame,
    NextPageTemplate,
    PageBreak,
    PageTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
)

from corrections.build_pattern_pdf import (  # noqa: E402
    customer_markdown,
    find_part,
    five_axiom_legend,
)
from scripts import md_to_pdf  # noqa: E402
from scripts.md_to_pdf import _NoOrphanRowTable  # noqa: E402

# ---------------------------------------------------------------------------
# Geometry.  All measurements are in points on A4 (595.28 x 841.89), taken
# from the measured reference layout; ``_y`` converts a top-origin y to
# reportlab's bottom-left origin.
# ---------------------------------------------------------------------------

PAGE_W, PAGE_H = A4
LM = RM = 51.0
FW = PAGE_W - LM - RM  # 493.28 content width
CONTENT_TOP = 62.0
CONTENT_BOTTOM = 788.9

HEADER_TEXT_TOP = 31.4          # top of the 7.2 pt bold header line
HEADER_RULE_TOP = 45.9
HEADER_TEXT_Y = 36.9            # baseline
FOOTER_RULE_TOP = 806.5
FOOTER_TEXT_TOP = 816.5
FOOTER_BASELINE = 821.5
PAGE_NUMBER_BASELINE = 821.5

INK = colors.black
GREY = colors.HexColor("#777777")        # 0.467: table/rule stroke
BOX_EDGE = colors.HexColor("#666666")    # 0.400: callout boxes
MUTED = colors.HexColor("#444444")       # 0.267: footer / small notes
SOFT = colors.HexColor("#666666")

FONT_DIR = Path("/usr/share/fonts/truetype/dejavu")


def _y(top: float) -> float:
    """Top-origin y to reportlab bottom-origin y."""
    return PAGE_H - top


def register_fonts() -> None:
    """Register the printer-saver faces (DejaVu serif display + sans body)."""
    faces = {
        "PSBody": "DejaVuSans.ttf",
        "PSBold": "DejaVuSans-Bold.ttf",
        "PSMono": "DejaVuSansMono.ttf",
        "PSSerif": "DejaVuSerif.ttf",
        "PSSerifBold": "DejaVuSerif-Bold.ttf",
    }
    for name, filename in faces.items():
        path = FONT_DIR / filename
        if not path.is_file():
            raise SystemExit(f"build refused: required font missing: {path}")
        pdfmetrics.registerFont(TTFont(name, str(path)))
    for base, bold in (("PSBody", "PSBold"), ("PSSerif", "PSSerifBold")):
        addMapping(base, 1, 1, bold)
        addMapping(base, 0, 1, base)
        addMapping(base, 1, 0, bold)
        addMapping(base, 0, 0, base)
    # the renderer's own faces (used by inline() for code spans)
    md_to_pdf.register_fonts()


register_fonts()
BODY, BOLD, MONO = "PSBody", "PSBold", "PSMono"
SERIF, SERIF_BOLD = "PSSerif", "PSSerifBold"

# CJK: DejaVu has no Han glyphs and NS-17 quotes the source term 羊 (yáng).
# pymupdf ships a CJK face; it is registered lazily and only wrapped around
# glyphs no registered face can draw.
CJK_FONT = "PSCJKFallback"
_HAS_CJK = False


def register_cjk_fallback() -> bool:
    global _HAS_CJK
    if _HAS_CJK:
        return True
    try:
        import pymupdf

        buffer = pymupdf.Font("cjk").buffer
    except Exception:  # noqa: BLE001 - optional; ASCII-only output is fine
        return False
    if not buffer:
        return False
    tmp = Path(tempfile.mkdtemp(prefix="ps_cjk_"))
    atexit.register(shutil.rmtree, tmp, True)
    path = tmp / "cjk.ttf"
    path.write_bytes(bytes(buffer))
    pdfmetrics.registerFont(TTFont(CJK_FONT, str(path)))
    _HAS_CJK = True
    return True


def _covered() -> set[int]:
    covered: set[int] = set()
    for name in (BODY, BOLD, SERIF, SERIF_BOLD, MONO, "DejaVu", "DejaVu-Bold",
                 "DejaVuMono", "DejaVu-Oblique"):
        try:
            covered.update(pdfmetrics.getFont(name).face.charToGlyph)
        except Exception:  # noqa: BLE001 - face not registered
            continue
    return covered


def escape_html(value: str) -> str:
    return value.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


# ---------------------------------------------------------------------------
# Verification gate: legacy crochet-check + machine engine + axiom engine.
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Verification:
    rounds_verified: int
    rounds_total: int
    legacy_score: int
    canonical_status: str
    canonical_findings: int
    axioms_proved: int
    axioms_ran: int
    claims: str
    legend: str

    @property
    def summary(self) -> str:
        return (
            f"crochet-check {self.rounds_verified}/{self.rounds_total} rounds PASS · "
            f"machine engine {self.canonical_status} ({self.canonical_findings} findings) · "
            f"axiom engine PROVED {self.axioms_proved}/{self.axioms_ran}"
        )


def verify_master(markdown: str) -> Verification:
    """Run all three machine checks; refuse the build unless every one passes."""
    from crochet_checker.axioms import verify_pattern_axioms
    from crochet_checker.validation import validate_pattern
    from crochet_checker.verification.engine import verify_text

    legacy = validate_pattern(markdown)
    if legacy.overall_status != "PASS" or legacy.verified_lines != legacy.total_lines:
        raise SystemExit(
            "build refused: crochet-check did not verify every counted round "
            f"({legacy.overall_status}, {legacy.verified_lines} of {legacy.total_lines})"
        )
    canon = verify_text(markdown)
    if canon.status != "VERIFIED_PASS" or canon.findings:
        first = canon.findings[0] if canon.findings else "none"
        raise SystemExit(
            f"build refused: machine engine status is {canon.status} with "
            f"{len(canon.findings)} finding(s); first: {first}"
        )
    proof = verify_pattern_axioms(markdown)
    if proof.status != "PROVED" or proof.failed or proof.inconclusive:
        failed = [r.axiom_id for r in proof.results if r.status == "failed"]
        raise SystemExit(
            f"build refused: axiom engine status is {proof.status} "
            f"(failed: {failed or 'none'}, inconclusive: {proof.inconclusive})"
        )
    claims = (
        f"Stitch counts mathematically verified: {legacy.verified_lines} of "
        f"{legacy.total_lines} rounds (crochet-check)."
    )
    return Verification(
        rounds_verified=legacy.verified_lines,
        rounds_total=legacy.total_lines,
        legacy_score=int(legacy.score),
        canonical_status=canon.status,
        canonical_findings=len(canon.findings),
        axioms_proved=proof.proved,
        axioms_ran=proof.axioms_ran,
        claims=claims,
        legend=five_axiom_legend(canon),
    )


# ---------------------------------------------------------------------------
# Printer-saver copy.  Every fixed line is checked against the master before
# it is printed, so companion wording can never drift from the pattern.
# ---------------------------------------------------------------------------

PROFILE_SUBTITLE = "Goat + companion lamb"

# (swatch label, role lines) — 9 columns, as in the reference page 2/14 grid
COLORWAY: tuple[tuple[str, str], ...] = (
    ("WARM CREAM", "goat head, body + upper limbs"),
    ("LIGHT TAN", "muzzles, goat inner ears + all hooves"),
    ("ESPRESSO BROWN", "two yarn-only horns"),
    ("SCARLET RED", "fixed sash + lamb collar"),
    ("BURNT ORANGE", "14 flame peaks"),
    ("GOLDEN YELLOW", "flame-tip stitches + flowers"),
    ("WOOL WHITE", "companion lamb main shade"),
    ("PALE PINK", "lamb inner ears + optional blush"),
    ("GREEN", "optional leaves"),
)

COLORWAY_SUPPORT: tuple[tuple[str, ...], ...] = (
    ("warm cream", "upper limbs"),
    ("light tan", "inner ears", "hooves"),
    ("espresso brown", "yarn-only horns"),
    ("scarlet red", "fixed flame sash", "fixed collar"),
    ("burnt orange", "14 burnt-orange peaks"),
    ("golden yellow", "flame", "flowers"),
    ("wool white", "companion lamb"),
    ("pale pink", "inner ears", "blush"),
    ("green for optional leaves",),
)

# (checklist item, support tokens)
FINISH_CHECKLIST: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("Every row and round count confirmed on the table before moving on",
     ("confirm",)),
    ("Both necks left open at 18 stitches; 18 pairs joined with 36 seam passes",
     ("18 open stitches", "18 pairs", "36 seam passes")),
    ("Every eight-stitch limb opening flattened into four pairs before sewing",
     ("eight-stitch opening", "four pairs")),
    ("Eyes, nostrils, mouth and muzzle finished while the opening was still open",
     ("nostril", "mouth", "muzzle")),
    ("Flame sash: 41-stitch strip, 14 burnt-orange peaks, one golden-yellow "
     "stitch per peak",
     ("41-stitch", "14 burnt-orange peaks", "golden-yellow")),
    ("Lamb collar fit checked relaxed against the assembled neck before Row 1",
     ("Before Row 1", "relaxed")),
    ("Gauge and assembled dimensions recorded from a complete animal",
     ("record your gauge", "Measure each assembled")),
    ("All knots and ends buried; no wire, glue-only part or loose tie",
     ("glue-only", "loose tie", "bury")),
)

PROFILE_SUPPORT: tuple[tuple[str, ...], ...] = (
    ("Intermediate",),
    ("5–7 hours",),
    ("17 cm", "6.75 in"),
    ("worsted (#4)",),
    ("3.5 mm",),
)


def _norm(value: str) -> str:
    value = value.lower()
    for dash in ("–", "—", "‑", "−"):
        value = value.replace(dash, "-")
    return re.sub(r"\s+", " ", value)


def require_support(markdown: str, groups, what: str) -> None:
    text = _norm(markdown)
    for group in groups:
        for token in group:
            if _norm(token) not in text:
                raise SystemExit(
                    f"build refused: printer-saver copy for {what} is not supported "
                    f"by the master: {token!r}"
                )


# ---------------------------------------------------------------------------
# Quick facts -> the four profile cards.  Values come from the master table.
# ---------------------------------------------------------------------------


def quick_facts(markdown: str) -> dict[str, str]:
    section = markdown.split("## Quick facts", 1)[1].split("\n## ", 1)[0]
    facts: dict[str, str] = {}
    for line in section.splitlines():
        line = line.strip()
        if not line.startswith("|") or set(line) <= {"|", "-", " ", ":"}:
            continue
        cells = [c.strip() for c in line.strip("|").split("|")]
        if len(cells) >= 2 and cells[0] != "Detail":
            facts[cells[0]] = cells[1]
    return facts


def profile_cards(facts: dict[str, str]) -> list[tuple[str, str]]:
    skill = facts.get("Skill level", "").split(":", 1)[0].strip() or "Intermediate"
    time_match = re.search(r"(\d+\s*[–-]\s*\d+)\s*hours", facts.get("Active time", ""))
    time_text = (
        f"{time_match.group(1)} H PLANNING EST. · VERIFY"
        if time_match else "SEE ACTIVE TIME · VERIFY"
    )
    size = facts.get("Finished size", "").split(";", 1)[0]
    size = re.sub(r"^about\s+", "", size, flags=re.IGNORECASE)
    size = re.sub(r"\s+at the pattern gauge", " at gauge", size, flags=re.IGNORECASE)
    cards = [
        ("FORMAT", "US TERMS"),
        ("SKILL LEVEL", skill.upper()),
        ("ACTIVE TIME", time_text),
        ("FINISHED SIZE", f"{size.upper()} · MEASURE SAMPLE"),
    ]
    return cards


# ---------------------------------------------------------------------------
# Styles at the printer-saver type scale.
# ---------------------------------------------------------------------------


def make_styles() -> dict[str, ParagraphStyle]:
    def mk(**kw):
        kw.setdefault("fontName", BODY)
        kw.setdefault("textColor", INK)
        return ParagraphStyle(**kw)

    return {
        "h1": mk(name="h1", fontName=SERIF_BOLD, fontSize=22, leading=26,
                 spaceBefore=0, spaceAfter=5.5, keepWithNext=1),
        "h2": mk(name="h2", fontName=SERIF_BOLD, fontSize=16, leading=20,
                 spaceBefore=17, spaceAfter=8, keepWithNext=1),
        "h3": mk(name="h3", fontName=BOLD, fontSize=11.5, leading=15,
                 spaceBefore=15, spaceAfter=5, keepWithNext=1),
        "h4": mk(name="h4", fontName=BOLD, fontSize=9.6, leading=13,
                 spaceBefore=16, spaceAfter=6, keepWithNext=1),
        "p": mk(name="p", fontSize=9.6, leading=14.2, spaceAfter=4,
                alignment=TA_LEFT),
        "li": mk(name="li", fontSize=9.2, leading=13.5, spaceBefore=2.8,
                 spaceAfter=0, leftIndent=11.6, bulletIndent=-8.6),
        "note": mk(name="note", fontSize=7.2, leading=9.4, textColor=SOFT),
        "caption": mk(name="caption", fontSize=7.2, leading=9.4, alignment=TA_CENTER,
                      textColor=SOFT, spaceBefore=4),
        "cell": mk(name="cell", fontSize=7.2, leading=9.4),
        "cellb": mk(name="cellb", fontName=BOLD, fontSize=7.2, leading=9.4),
        "box": mk(name="box", fontSize=9.2, leading=13.2),
        "boxserif": mk(name="boxserif", fontName=SERIF_BOLD, fontSize=10.2,
                       leading=14.6),
        "swatch": mk(name="swatch", fontSize=6.5, leading=8.9),
        "card": mk(name="card", fontSize=8.4, leading=11.4),
        "checkitem": mk(name="checkitem", fontSize=8.5, leading=11.6,
                        spaceBefore=0, spaceAfter=13.9, leftIndent=0),
        "noteslabel": mk(name="noteslabel", fontName=BOLD, fontSize=9,
                         leading=12, spaceBefore=45, spaceAfter=8),
        "contentrow": mk(name="contentrow", fontName=SERIF_BOLD, fontSize=10,
                         leading=13),
        "contentnum": mk(name="contentnum", fontName=SERIF_BOLD, fontSize=10,
                         leading=13, alignment=TA_RIGHT),
    }


def ps_inline(text: str) -> str:
    """Markdown inline markup via the renderer, then CJK fallback wrapping."""
    html = md_to_pdf.inline(text)
    if all(ord(ch) < 0x80 for ch in html):
        return html
    # The renderer's mono span tags reference DejaVuMono; re-point them to the
    # printer-saver mono face so no unregistered face leaks into the PDF.
    html = html.replace('<font face="DejaVuMono" size="8.5">',
                        f'<font face="{MONO}">')
    html = html.replace('<font face="DejaVu" size="10.5">',
                        f'<font face="{BODY}" size="10.5">')
    covered = _covered()
    out: list[str] = []
    run: list[str] = []
    in_tag = False

    def flush() -> None:
        if run:
            out.append(f'<font face="{CJK_FONT}">{"".join(run)}</font>')
            run.clear()

    for ch in html:
        if in_tag:
            out.append(ch)
            if ch == ">":
                in_tag = False
            continue
        if ch == "<":
            flush()
            in_tag = True
            out.append(ch)
            continue
        if ord(ch) < 0x80 or ord(ch) in covered:
            flush()
            out.append(ch)
        else:
            if not _HAS_CJK and not register_cjk_fallback():
                out.append(ch)
            else:
                run.append(ch)
    flush()
    return "".join(out)


# ---------------------------------------------------------------------------
# Construction tables with printable [ ] progress boxes.
# ---------------------------------------------------------------------------

PROGRESS_HEADERS = {"rnd", "row"}


def split_row(line: str) -> list[str]:
    return [c.strip() for c in line.strip().strip("|").split("|")]


def is_sep(line: str) -> bool:
    return bool(re.fullmatch(r"\|[\s:\-|]+\|", line.strip()))


def _col_widths(rows: list[list[str]], ncols: int, width: float) -> list[float]:
    """Column widths measured from the reference's 4-column tables."""
    header = [c.strip().casefold() for c in rows[0]]
    if ncols == 4 and header[:4] == ["rnd", "instruction", "sts", "note"] or (
        ncols == 4 and header[:4] == ["row", "instruction", "sts", "note"]
    ):
        return [69.1, 241.7, 54.2, 128.3]
    if ncols == 4 and header[:2] == ["detail", "original version"]:
        return [271.3, 221.9]
    if ncols == 2 and header[:1] == ["detail"]:
        return [271.3, FW - 271.3]
    weights = []
    for i in range(ncols):
        longest = max((len(r[i]) if i < len(r) else 0) for r in rows)
        weights.append(max(longest, 6) ** 0.62)
    total = sum(weights)
    widths = [max(width * w / total, 13 * mm) for w in weights]
    if sum(widths) > width:
        k = width / sum(widths)
        widths = [w * k for w in widths]
    return widths


def build_ps_table(
    rows: list[list[str]], styles: dict[str, ParagraphStyle]
) -> Table:
    head, body = rows[0], rows[1:]
    ncols = len(head)
    progress = bool(head) and head[0].strip().casefold() in PROGRESS_HEADERS
    detail = bool(head) and head[0].strip().casefold() == "detail"
    data = [[Paragraph(ps_inline(c), styles["cellb"]) for c in head]]
    for r in body:
        r = (r + [""] * ncols)[:ncols]
        cells = []
        for index, cell in enumerate(r):
            text = ps_inline(cell)
            if progress and index == 0 and cell.strip() not in ("", "-", "–"):
                cells.append(Paragraph("[ ] " + text, styles["cellb"]))
            elif detail and index == 0:
                cells.append(Paragraph(text, styles["cellb"]))
            else:
                cells.append(Paragraph(text, styles["cell"]))
        data.append(cells)
    widths = _col_widths(rows, ncols, FW)
    table = _NoOrphanRowTable(data, colWidths=widths, repeatRows=1, hAlign="LEFT")
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), colors.white),
                ("LINEBELOW", (0, 0), (-1, 0), 1.0, INK),
                ("LINEABOVE", (0, 0), (-1, 0), 0.35, GREY),
                ("LINEBELOW", (0, -1), (-1, -1), 0.35, GREY),
                ("LINEBEFORE", (0, 0), (0, -1), 0.35, GREY),
                ("LINEAFTER", (-1, 0), (-1, -1), 0.35, GREY),
                ("INNERGRID", (0, 1), (-1, -1), 0.35, GREY),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("TOPPADDING", (0, 0), (-1, -1), 2.6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5.0),
                ("LEFTPADDING", (0, 0), (-1, -1), 4.0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 4.0),
            ]
        )
    )
    return table


# ---------------------------------------------------------------------------
# Flowable builders.
# ---------------------------------------------------------------------------


def _boxed_sections(paragraphs: list[Paragraph], width: float) -> list:
    """White stack of 0.6 pt #666 boxes, one per paragraph (as the
    reference does for the Safety section): each box opens the same 10 pt
    bleed left and right, so the group reads as one tinted panel."""
    bleed = 10.0
    out: list = []
    for para in paragraphs:
        box = Table([[para]], colWidths=[width + 2 * bleed], hAlign="LEFT")
        box.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, -1), colors.white),
                    ("BOX", (0, 0), (-1, -1), 0.6, BOX_EDGE),
                    ("LEFTPADDING", (0, 0), (-1, -1), bleed + 0.9),
                    ("RIGHTPADDING", (0, 0), (-1, -1), bleed + 0.9),
                    ("TOPPADDING", (0, 0), (-1, -1), 8.4),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 8.4),
                ]
            )
        )
        out.append(box)
    return out


def _bleed_box(paragraphs: list, width: float) -> Table:
    """The reference's 10 pt-bleed callout box (x 41 .. 554.3)."""
    bleed = 10.0
    inner: list = []
    for i, para in enumerate(paragraphs):
        inner.append(para)
        if i != len(paragraphs) - 1:
            inner.append(Spacer(1, 7.5))
    box = Table([[inner]], colWidths=[width + 2 * bleed], hAlign="LEFT")
    box.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), colors.white),
                ("BOX", (0, 0), (-1, -1), 0.6, BOX_EDGE),
                ("LEFTPADDING", (0, 0), (-1, -1), bleed + 0.9),
                ("RIGHTPADDING", (0, 0), (-1, -1), bleed + 0.9),
                ("TOPPADDING", (0, 0), (-1, -1), 8.4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 8.4),
            ]
        )
    )
    return box


def build_profile_page(design_code: str, markdown: str, facts: dict[str, str],
                       styles: dict[str, ParagraphStyle]) -> list:
    require_support(markdown, PROFILE_SUPPORT, "the pattern profile")
    require_support(markdown, COLORWAY_SUPPORT, "the colorway swatches")
    code_text = design_code.replace("-", " ")
    flow: list = [
        Paragraph("Pattern profile", styles["h1"]),
        Paragraph(
            f"{code_text} is the permanent identity of this pattern. Keep it "
            "with every revision, tester note, photograph and support message.",
            styles["p"],
        ),
        Spacer(1, 9),
    ]
    cards = profile_cards(facts)
    cells = [
        [Paragraph(f"{escape_html(label)}<br/>{escape_html(value)}", styles["card"])
         for label, value in cards]
    ]
    card_widths = [120.4, 120.4, 120.5, 132.0][:len(cards)]
    if len(cards) != 4:
        card_widths = [FW / len(cards)] * len(cards)
    card_table = Table(cells, colWidths=card_widths, hAlign="LEFT")
    card_table.setStyle(TableStyle([
        ("BOX", (0, 0), (-1, -1), 0.7, GREY),
        ("LINEAFTER", (0, 0), (-2, -1), 0.4, GREY),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 8.3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 8.3),
        ("LEFTPADDING", (0, 0), (-1, -1), 7),
        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
    ]))
    flow += [card_table, Spacer(1, 13)]

    flow.append(Paragraph("Named original colorway", styles["h3"]))
    n = len(COLORWAY)  # 9
    col_w = FW / n
    inner = col_w - 12.6  # cell padding 5 left + 5.6 right
    swatch_cells = []
    for name, role in COLORWAY:
        lines = wrap_words(name, BODY, 6.5, inner)
        lines += wrap_words(role, BODY, 6.5, inner)
        swatch_cells.append(
            Paragraph("<br/>".join(escape_html(x) for x in lines), styles["swatch"])
        )
    swatches = Table([swatch_cells], colWidths=[col_w] * n, hAlign="LEFT")
    swatches.setStyle(TableStyle([
        ("BOX", (0, 0), (-1, -1), 0.7, GREY),
        ("LINEAFTER", (0, 0), (-2, -1), 0.45, GREY),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 6.5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6.5),
        ("LEFTPADDING", (0, 0), (-1, -1), 5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
    ]))
    flow += [
        swatches,
        Paragraph(
            "Use the written color names and material roles when selecting yarn; "
            "screen and printer appearance varies.",
            styles["caption"],
        ),
    ]

    flow.append(Paragraph("Progress tracking", styles["h2"]))
    flow.append(Paragraph(
        "Every construction-table row begins with a printable [ ] box. Tick it only "
        "after completing the row and confirming the stated count.",
        styles["p"],
    ))
    flow.append(Paragraph("Read before making", styles["h2"]))
    flow.append(Paragraph(
        "Read every component and finishing note before beginning. Mark completed "
        "rows, confirm the count at each row end, and stop immediately if your "
        "count differs. Complete the eyes, embroidery, knots and joins while the "
        "relevant opening is still accessible.",
        styles["p"],
    ))
    flow += [
        Spacer(1, 4),
        _bleed_box([Paragraph(
            "Safety: this PDF does not claim that a finished item meets any toy or "
            "consumer-product standard. Follow the full Safety section and obtain "
            "every assessment required for the finished item's intended market and use.",
            styles["box"],
        )], FW),
        Spacer(1, 5),
        _bleed_box([
            Paragraph("Copyright notice", styles["boxserif"]),
            Paragraph(
                "© 2026 Novality Crochet Studio. All rights reserved. Licensed to the "
                "purchaser under the Terms of Use in this document. Visuals are "
                "illustrative; the written materials, counts and construction "
                "directions control.",
                styles["boxserif"],
            ),
        ], FW),
    ]
    return flow


def build_contents_page(headings: list[str], pages: dict[str, int],
                        styles: dict[str, ParagraphStyle]) -> list:
    flow: list = [
        Paragraph("Contents", styles["h1"]),
        Paragraph(
            "Major sections are listed below; all component headings are bookmarked. "
            "Table headers repeat after page breaks, and the design code appears on "
            "every page.",
            styles["p"],
        ),
        Spacer(1, 12),
    ]
    rows = []
    for heading in headings:
        number = str(pages.get(heading, ""))
        rows.append([
            Paragraph(ps_inline(heading), styles["contentrow"]),
            Paragraph(number, styles["contentnum"]),
        ])
    contents = Table(rows, colWidths=[FW - 24, 24], hAlign="LEFT")
    contents.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "BOTTOM"),
        ("TOPPADDING", (0, 0), (-1, -1), 7.5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 7.5),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (-1, -1), 0),
        ("LINEBELOW", (0, -1), (-1, -1), 0.8, GREY),
    ]))
    flow += [contents, Spacer(1, 14)]
    flow += [
        Paragraph("How to use this pattern", styles["h2"]),
        _bleed_box([Paragraph(
            "Read the complete component before beginning it. Move the marker at the "
            "start of every crochet round unless the master says otherwise. Diagrams "
            "and illustrations support orientation only; the numbered written "
            "directions control construction.",
            styles["box"],
        )], FW),
    ]
    return flow


def build_checklist_page(markdown: str, design_code: str,
                         styles: dict[str, ParagraphStyle]) -> list:
    require_support(
        markdown,
        [support for _item, support in FINISH_CHECKLIST],
        "the finish checklist",
    )
    flow: list = [Spacer(1, 26), Paragraph("Finish checklist &amp; notes", styles["h1"]),
                  Spacer(1, 19)]
    for item, _support in FINISH_CHECKLIST:
        flow.append(Paragraph(f"[ ] {escape_html(item)}", styles["checkitem"]))
    flow.append(Paragraph("PROJECT NOTES", styles["noteslabel"]))
    flow += _ruled_lines(12)
    code_text = design_code.replace("-", " ")
    flow += [
        Spacer(1, 22),
        Table(
            [[
                Paragraph(
                    f"Novality Crochet Studio · {code_text} · printer-saver companion",
                    styles["note"],
                ),
                Paragraph(
                    "Keep this page with your project notes",
                    ParagraphStyle("rn", parent=styles["note"], alignment=TA_RIGHT),
                ),
            ]],
            colWidths=[FW * 0.62, FW * 0.38],
            hAlign="LEFT",
        ),
    ]
    return flow


class _RuledLines:
    """A run of ruled writing lines (the PROJECT NOTES block)."""

    def __init__(self, count: int, width: float, pitch: float = 25.5):
        self.count = count
        self.width = width
        self.pitch = pitch
        self.height = pitch * count

    def wrap(self, avail_width, avail_height):
        return (self.width, self.height)

    def getKeepWithNext(self):  # noqa: N802 - reportlab flowable protocol
        return False

    def getSpaceBefore(self):  # noqa: N802
        return 0

    def getSpaceAfter(self):  # noqa: N802
        return 0

    def split(self, avail_width, avail_height):
        return []

    def drawOn(self, canvas, x, y, _sW=0):
        canvas.saveState()
        canvas.setStrokeColor(GREY)
        canvas.setLineWidth(0.45)
        for i in range(self.count):
            line_y = y + self.height - self.pitch * (i + 1)
            canvas.line(x, line_y, x + self.width, line_y)
        canvas.restoreState()


def _ruled_lines(count: int) -> list:
    return [_RuledLines(count, FW)]


# ---------------------------------------------------------------------------
# Markdown body -> flowables at the printer-saver type scale.
# ---------------------------------------------------------------------------


def _table_need(lead: list, table: Table) -> float:
    """Height to keep free for the heading, its intro, the header row and
    the first few data rows.  The table is measured on a copy: reportlab's
    ``wrap`` rewrites ``_cellvalues`` in place, so measuring the real table
    at parse time would mutate the flowables the caller renders."""
    import copy

    need = 4.0
    for item in lead:
        _w, h = item.wrap(FW, 0xFFFFFF)
        need += h
        need += getattr(item, "getSpaceBefore", lambda: 0)()
        need += getattr(item, "getSpaceAfter", lambda: 0)()
    probe = copy.deepcopy(table)
    probe.wrap(FW, 0xFFFFFF)
    rows = list(getattr(probe, "_rowHeights", []) or [])
    need += sum(rows[:6])
    return need


def parse_body(markdown: str, styles: dict[str, ParagraphStyle]) -> list:
    """Parse the pattern body into flowables."""
    lines = markdown.split("\n")
    flow: list = []
    i = 0
    boxed_section = False
    while i < len(lines):
        st = lines[i].strip()
        if not st:
            i += 1
            continue

        m_heading = re.match(r"^(#{1,6})\s+(.*)$", st)
        if m_heading:
            level = len(m_heading.group(1))
            # only the top-level Safety section is boxed; the "Safety reminder"
            # subsection inside Terms of Use stays plain, as in the reference
            boxed_section = (
                level <= 2 and m_heading.group(2).strip().lower().startswith("safety")
            )

        if st.startswith("```"):
            i += 1
            buf = []
            while i < len(lines) and not lines[i].strip().startswith("```"):
                buf.append(lines[i])
                i += 1
            i += 1
            text = "<br/>".join(escape_html(b) for b in buf)
            box = Table([[Paragraph(text, styles["cell"])]], colWidths=[FW], hAlign="LEFT")
            box.setStyle(TableStyle([
                ("BOX", (0, 0), (-1, -1), 0.4, GREY),
                ("LEFTPADDING", (0, 0), (-1, -1), 7),
                ("RIGHTPADDING", (0, 0), (-1, -1), 7),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ]))
            flow += [Spacer(1, 4), box, Spacer(1, 6)]
            continue

        if st.startswith("|"):
            sep_i = i + 1
            while sep_i < len(lines) and not lines[sep_i].strip():
                sep_i += 1
            if sep_i < len(lines) and is_sep(lines[sep_i]):
                rows = [split_row(st)]
                i = sep_i + 1
                while i < len(lines):
                    if not lines[i].strip():
                        nxt = i + 1
                        while nxt < len(lines) and not lines[nxt].strip():
                            nxt += 1
                        if nxt < len(lines) and lines[nxt].strip().startswith("|"):
                            i = nxt
                            continue
                        i = nxt
                        break
                    if not lines[i].strip().startswith("|"):
                        break
                    if not is_sep(lines[i]):
                        rows.append(split_row(lines[i]))
                    i += 1
                table = build_ps_table(rows, styles)
                _prepend_table(flow, table)
                continue

        if st.startswith(">"):
            buf = []
            while i < len(lines) and lines[i].strip().startswith(">"):
                buf.append(re.sub(r"^\s*>\s?", "", lines[i]))
                i += 1
            parts = [" ".join(b.strip() for b in buf if b.strip())]
            # the one-line deck summary directly after the quote belongs to it
            while i < len(lines) and not lines[i].strip():
                i += 1
            if i < len(lines) and not lines[i].strip().startswith(("#", "|", ">", "-", "*")):
                parts.append(lines[i].strip())
                i += 1
            deck = " ".join(part for part in parts if part)
            flow += [_bleed_box([Paragraph(ps_inline(deck), styles["boxserif"])], FW),
                     Spacer(1, 13)]
            continue

        if re.fullmatch(r"-{3,}|\*{3,}", st):
            i += 1
            continue

        m = re.match(r"^(#{1,6})\s+(.*)$", st)
        if m:
            level, text = len(m.group(1)), m.group(2).strip()
            style_name = "h2" if level <= 2 else ("h3" if level == 3 else "h4")
            flow.append(Paragraph(ps_inline(text), styles[style_name]))
            i += 1
            continue

        if re.match(r"^\s*([-*+]|\d+\.)\s+", lines[i]):
            while i < len(lines) and re.match(r"^\s*([-*+]|\d+\.)\s+", lines[i]):
                mm_ = re.match(r"^\s*([-*+]|\d+\.)\s+(.*)$", lines[i])
                marker, text = mm_.group(1), mm_.group(2)
                i += 1
                while (
                    i < len(lines)
                    and lines[i].strip()
                    and not re.match(r"^\s*([-*+]|\d+\.)\s+", lines[i])
                    and not lines[i].strip().startswith(("#", "|", ">", "```"))
                ):
                    text += " " + lines[i].strip()
                    i += 1
                bullet = marker if marker[0].isdigit() else "•"
                flow.append(
                    Paragraph(
                        f"{escape_html(bullet)}&nbsp;&nbsp;{ps_inline(text)}",
                        styles["li"],
                    )
                )
            continue

        buf = [st]
        i += 1
        while (
            i < len(lines)
            and lines[i].strip()
            and not lines[i].strip().startswith(("#", "|", ">", "```"))
            and not re.fullmatch(r"-{3,}", lines[i].strip())
            and not re.match(r"^\s*([-*+]|\d+\.)\s+", lines[i])
        ):
            buf.append(lines[i].strip())
            i += 1
        para = Paragraph(ps_inline(" ".join(buf)), styles["p"])
        flow.append(_bleed_box([para], FW) if boxed_section else para)
    return flow


def _prepend_table(flow: list, table: Table) -> None:
    """Insert a table after its lead (heading and/or intro sentence), keeping
    the lead with the header row so it cannot be orphaned at a page foot."""
    lead: list = []
    if flow and isinstance(flow[-1], Paragraph) and flow[-1].style.name in ("p",):
        lead.insert(0, flow.pop())
    headings = 0
    while (
        flow
        and isinstance(flow[-1], Paragraph)
        and flow[-1].style.name in ("h2", "h3", "h4")
    ):
        lead.insert(0, flow.pop())
        headings += 1
    if headings:
        flow.append(CondPageBreak(_table_need(lead, table)))
        flow += lead
    elif lead:
        flow.append(Spacer(1, 12))
        flow += lead
    flow.append(table)
    flow.append(Spacer(1, 12))


# ---------------------------------------------------------------------------
# Page furniture.
# ---------------------------------------------------------------------------


def draw_running_furniture(canvas, design_code: str) -> None:
    canvas.saveState()
    canvas.setStrokeColor(GREY)
    canvas.setLineWidth(0.5)
    canvas.line(LM, _y(HEADER_RULE_TOP), PAGE_W - RM, _y(HEADER_RULE_TOP))
    canvas.line(LM, _y(FOOTER_RULE_TOP), PAGE_W - RM, _y(FOOTER_RULE_TOP))
    canvas.setFillColor(INK)
    canvas.setFont(BOLD, 7.2)
    canvas.drawString(LM, _y(HEADER_TEXT_Y), "NOVALITY CROCHET STUDIO")
    canvas.drawRightString(PAGE_W - RM, _y(HEADER_TEXT_Y),
                           f"DESIGN CODE {design_code.replace('-', ' ')} · PRINTER SAVER")
    canvas.setFillColor(MUTED)
    canvas.setFont(BODY, 6.6)
    canvas.drawString(LM, _y(FOOTER_BASELINE),
                      "© 2026 Novality Crochet Studio · All rights reserved")
    canvas.drawCentredString(PAGE_W / 2, _y(FOOTER_BASELINE),
                             "PERSONAL LICENSE · SEE TERMS")
    canvas.setFillColor(MUTED)
    canvas.setFont(BOLD, 7.0)
    canvas.drawRightString(PAGE_W - RM, _y(PAGE_NUMBER_BASELINE),
                           f"{design_code.replace('-', ' ')}   ·   {canvas.getPageNumber()}")
    canvas.restoreState()


def wrap_words(text: str, font: str, size: float, max_width: float) -> list[str]:
    words = text.split()
    lines: list[str] = []
    current = ""
    for word in words:
        trial = f"{current} {word}".strip()
        if current and pdfmetrics.stringWidth(trial, font, size) > max_width:
            lines.append(current)
            current = word
        else:
            current = trial
    if current:
        lines.append(current)
    return lines


def draw_cover(canvas, *, design_code: str, title_lines: list[str], subtitle: str,
               colorway_names: list[str]) -> None:
    """The framed printer-saver cover page (measured from the reference)."""
    canvas.saveState()
    left, right = 56.7, PAGE_W - 56.7
    # white page background + outer frame
    canvas.setFillColor(colors.white)
    canvas.rect(-1, -1, PAGE_W + 2, PAGE_H + 2, stroke=0, fill=1)
    canvas.setStrokeColor(INK)
    canvas.setLineWidth(0.8)
    canvas.rect(39.7, _y(801.6), 515.9, 762.5, stroke=1, fill=0)
    canvas.line(left, _y(87.3), right, _y(87.3))

    canvas.setFillColor(INK)
    canvas.setFont(BOLD, 9.0)
    canvas.drawString(left, _y(70.3), "NOVALITY CROCHET STUDIO")
    canvas.setFont(BODY, 8.0)
    canvas.drawRightString(right, _y(70.3), "PRINTER-SAVER EDITION")

    canvas.setFont(BOLD, 11.0)
    canvas.drawString(left, _y(175.2), f"DESIGN CODE {design_code.replace('-', ' ')}")

    # serif display title.  31 pt when it fits in two lines, smaller otherwise.
    size = 31.0
    baselines = [237.5, 277.2, 316.9]
    if len(title_lines) == 2:
        for line, base in zip(title_lines, baselines, strict=False):
            canvas.setFont(SERIF_BOLD, size)
            canvas.drawString(left, _y(base), line)
        subtitle_base = 316.9
    else:
        size = 24.0
        base = 226.0
        for line in title_lines:
            canvas.setFont(SERIF_BOLD, size)
            canvas.drawString(left, _y(base), line)
            base += 30.0
        subtitle_base = base + 8.0
    canvas.setFont(SERIF, 19.0)
    canvas.drawString(left, _y(subtitle_base), subtitle)

    canvas.setLineWidth(0.8)
    canvas.line(left, _y(345.3), 283.5, _y(345.3))

    canvas.setFillColor(INK)
    canvas.setFont(BOLD, 9.5)
    canvas.drawString(left, _y(416.1),
                      "BLACK + WHITE · WHITE BACKGROUNDS · PROGRESS BOXES")
    canvas.setFont(BODY, 8.5)
    canvas.drawString(
        left, _y(447.3),
        "US TERMS · INTERMEDIATE · 5–7 H PLANNING EST. · "
        "ESTIMATED 17 CM / 6.75 IN SEATED · MEASURE SAMPLE",
    )
    canvas.drawString(left, _y(470.0), "WORSTED · 3.5 MM HOOK")

    # Named original colorway box
    canvas.setLineWidth(0.8)
    canvas.rect(left, _y(583.4), right - left, _y(506.8) - _y(583.4), stroke=1, fill=0)
    canvas.setFont(BOLD, 8.3)
    canvas.drawString(70.9, _y(532.3), "NAMED ORIGINAL COLORWAY")
    canvas.setFont(BODY, 7.6)
    joined = " · ".join(colorway_names)
    y = _y(557.9)
    for line in wrap_words(joined, BODY, 7.6, 465.0):
        canvas.drawString(70.9, y, line)
        y -= 17.0

    canvas.setFont(BOLD, 8.3)
    canvas.drawString(left, _y(637.2), "ABOUT THIS COMPANION FILE")
    canvas.setFont(BODY, 8.0)
    canvas.drawString(left, _y(665.6),
                      "Designed for economical home printing and progress tracking.")
    canvas.drawString(left, _y(688.3),
                      "Large artwork is omitted; the written directions match the "
                      "full-color edition.")

    canvas.setLineWidth(0.8)
    canvas.line(left, _y(722.3), right, _y(722.3))
    canvas.setFont(BODY, 7.0)
    canvas.drawString(left, _y(747.8),
                      "© 2026 Novality Crochet Studio · All rights reserved")
    canvas.drawRightString(right, _y(747.8), "PERSONAL LICENSE · SEE TERMS")
    canvas.setFont(BOLD, 7.0)
    canvas.drawCentredString(
        PAGE_W / 2, _y(776.1),
        f"{design_code.replace('-', ' ')} · PRINTER-SAVER CROCHET PATTERN",
    )
    canvas.restoreState()


# ---------------------------------------------------------------------------
# Document template: bookmarks + measured contents numbers.
# ---------------------------------------------------------------------------


class _PrinterSaverDoc(BaseDocTemplate):
    _LEVELS = {"h1": 0, "h2": 1, "h3": 2, "h4": 3}

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self._bookmark_counter = 0
        self.heading_pages: dict[str, int] = {}
        self._last_level = -1

    def afterFlowable(self, flowable) -> None:
        if not isinstance(flowable, Paragraph):
            return
        name = getattr(getattr(flowable, "style", None), "name", "")
        if name not in self._LEVELS:
            return
        text = re.sub(r"\s+", " ", flowable.getPlainText()).strip()
        if not text:
            return
        key = f"bm{self._bookmark_counter}"
        self._bookmark_counter += 1
        requested = self._LEVELS[name]
        # outline levels may not skip: a page opening on an h3 anchors one
        # level below its last seen parent instead of crashing the build
        level = min(requested, self._last_level + 1)
        self._last_level = level
        self.canv.bookmarkPage(key)
        self.canv.addOutlineEntry(text, key, level=level, closed=False)
        self.heading_pages[text] = self.canv.getPageNumber()


def _content_frame() -> Frame:
    top = PAGE_H - CONTENT_TOP
    bottom = PAGE_H - CONTENT_BOTTOM
    return Frame(LM, bottom, FW, top - bottom, id="body",
                 leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0)


def _contents_headings(markdown: str) -> list[str]:
    return [m.group(1).strip() for line in markdown.splitlines()
            if (m := re.match(r"^##\s+(.*)$", line))]


def _body_markdown(clean: str) -> str:
    """Strip the H1 title; the lead blockquote + summary become the deck."""
    body = clean.split("\n", 1)[1] if clean.startswith("# ") else clean
    return body.lstrip("\n")


def _content_story(design_code: str, clean: str, verification: Verification,
                   styles: dict[str, ParagraphStyle],
                   contents_pages: dict[str, int] | None,
                   headings: list[str]) -> list:
    facts = quick_facts(clean)
    story: list = [NextPageTemplate("body"), PageBreak()]
    story += build_profile_page(design_code, clean, facts, styles)
    story.append(PageBreak())
    story += build_contents_page(headings, contents_pages or {}, styles)
    story.append(PageBreak())
    story += parse_body(_body_markdown(clean).strip(), styles)
    story.append(PageBreak())
    story += build_checklist_page(clean, design_code, styles)
    return story


def _finalise(pdf_path: Path) -> None:
    """Embed-check + /Lang via the renderer's own post-process."""
    md_to_pdf._finalise_pdf(pdf_path, None)


def _page_count(path: Path) -> int:
    import pymupdf

    with pymupdf.open(str(path)) as doc:
        return doc.page_count


def render_printer_saver(part_path: Path, out: Path) -> dict:
    raw = part_path.read_text(encoding="utf-8")
    clean, code, title = customer_markdown(raw)
    verification = verify_master(clean)
    styles = make_styles()

    headings = _contents_headings(clean)
    title_lines = wrap_words(title.upper(), SERIF_BOLD, 31.0, 480.0)
    if len(title_lines) > 2:
        title_lines = wrap_words(title.upper(), SERIF_BOLD, 24.0, 480.0)
    colorway_names = [name for name, _role in COLORWAY]

    def make_doc(path: Path) -> _PrinterSaverDoc:
        doc = _PrinterSaverDoc(
            str(path),
            pagesize=A4,
            leftMargin=LM,
            rightMargin=RM,
            topMargin=0,
            bottomMargin=0,
            title=f"{code.replace('-', ' ')} — {title}",
            author="Novality Crochet Studio",
            subject=f"Printer-saver crochet pattern · {code.replace('-', ' ')}",
            keywords=f"crochet, pattern, {code.replace('-', ' ')}, {title}, "
                     "Novality Crochet Studio",
            creator="Novality Crochet Studio",
        )

        def cover_page(canvas, _doc):
            draw_cover(canvas, design_code=code, title_lines=title_lines,
                       subtitle=PROFILE_SUBTITLE, colorway_names=colorway_names)

        def content_page(canvas, _doc):
            draw_running_furniture(canvas, code)

        doc.addPageTemplates([
            PageTemplate(id="cover", frames=[_content_frame()], onPage=cover_page),
            PageTemplate(id="body", frames=[_content_frame()], onPage=content_page),
        ])
        return doc

    # Pass 1 measures where each heading lands; pass 2 prints the numbers.
    pass1 = out.with_name(out.stem + ".pass1.pdf")
    first = make_doc(pass1)
    first.build(_content_story(code, clean, verification, styles, None, headings))
    measured = dict(first.heading_pages)
    pass1.unlink(missing_ok=True)

    final = make_doc(out)
    final.build(_content_story(code, clean, verification, styles, measured, headings))
    final_pages = dict(final.heading_pages)
    _finalise(out)
    return {
        "code": code,
        "title": title,
        "pages": _page_count(out),
        "heading_pages": final_pages,
        "verification": verification,
        "bytes": out.stat().st_size,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("code", help="design code, e.g. NS-17")
    ap.add_argument("--out", type=Path, required=True, help="output PDF path")
    args = ap.parse_args()
    part = find_part(args.code)
    out = args.out
    out.parent.mkdir(parents=True, exist_ok=True)
    info = render_printer_saver(part, out)
    verification = info["verification"]
    print(f"wrote {out}  ({out.stat().st_size:,} bytes, {info['pages']} pages)")
    print(f"design code {info['code']} · title {info['title']!r}")
    print(verification.summary)
    print(verification.claims)
    print(verification.legend)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
