#!/usr/bin/env python3
"""Render the corrected NS 14 markdown to a printable PDF with ReportLab.

Pure-Python: no WeasyPrint, no system libraries. Handles the subset of markdown
used by the pattern document - headings, tables, blockquotes, fenced code,
bullet/ordered lists, horizontal rules, and inline bold/italic/code.
"""

from __future__ import annotations

import re
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4, LETTER  # noqa: F401 - A4 kept as a compat re-export
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    BaseDocTemplate,
    CondPageBreak,
    Frame,
    HRFlowable,
    KeepTogether,
    PageBreak,
    PageTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
    Image as RLImage,
)

FONT_DIR = Path("/usr/share/fonts/truetype/dejavu")
INK = colors.HexColor("#111111")
MUTED = colors.HexColor("#5b5b5b")
RULE = colors.HexColor("#c8c8c8")
BAND = colors.HexColor("#DCEFE8")
NOTE_BG = colors.HexColor("#FFF4DD")
ACCENT = colors.HexColor("#1F624E")
GOLD = colors.HexColor("#D69B35")
BERRY = colors.HexColor("#9C4168")
ROW_PALE = colors.HexColor("#FFF9EF")
ROW_MINT = colors.HexColor("#F1F8F4")
COLORWAY_PALETTE = [
    ("Ginger", "#A95434", colors.white),
    ("Caramel", "#D29A59", colors.HexColor("#20170F")),
    ("Highland black", "#302D2B", colors.white),
    ("Cream", "#F1E4C8", colors.HexColor("#29231A")),
    ("Roan red", "#9E4D4C", colors.white),
]


def register_fonts() -> tuple[str, str, str]:
    """Register DejaVu face by face.

    Registration is per-file on purpose: this box ships DejaVuSans.ttf,
    DejaVuSans-Bold.ttf and DejaVuSansMono.ttf but no Oblique. Registering the
    set as one try/except meant a single missing file silently downgraded the
    whole document to Helvetica, which has no U+2610 ballot box and rendered
    every progress checkbox as a filled .notdef block. Italic falls back to the
    regular face rather than taking the document down with it.
    """

    def reg(name: str, filename: str) -> bool:
        path = FONT_DIR / filename
        if not path.is_file():
            return False
        try:
            pdfmetrics.registerFont(TTFont(name, str(path)))
            return True
        except Exception:  # pragma: no cover - unreadable font file
            return False

    if not reg("DejaVu", "DejaVuSans.ttf"):
        return "Helvetica", "Helvetica-Bold", "Courier"

    bold = "DejaVu-Bold" if reg("DejaVu-Bold", "DejaVuSans-Bold.ttf") else "DejaVu"
    mono = "DejaVuMono" if reg("DejaVuMono", "DejaVuSansMono.ttf") else "DejaVu"
    italic = "DejaVu-Oblique" if reg("DejaVu-Oblique", "DejaVuSans-Oblique.ttf") else "DejaVu"

    # registerFontFamily alone leaves ps2tt("DejaVu") == ("dejavu", 1, 1), i.e. the
    # base face is treated as already bold+italic, so <b> resolves back to the
    # regular face and every bold run renders at normal weight. addMapping writes
    # both direction maps, and the (0, 0) call must come last: each call also sets
    # _ps2tt_map[psname], so a later alias for the same file would clobber it.
    from reportlab.lib.fonts import addMapping

    addMapping("DejaVu", 1, 1, bold)
    addMapping("DejaVu", 0, 1, italic)
    addMapping("DejaVu", 1, 0, bold)
    addMapping("DejaVu", 0, 0, "DejaVu")
    return "DejaVu", bold, mono


BODY, BOLD, MONO = register_fonts()


def _hold_repeat_stars(value: str) -> tuple[str, list[str]]:
    """Stash repeat-marker stars so emphasis conversion cannot eat them.

    "*Work 5 dc ... Repeat from * 4 more times" uses bare stars as repeat
    markers, not emphasis. The closing star (after "repeat from") is
    stashed first; an opening star whose segment reaches that stashed
    closer is stashed too. Placeholders are restored by the caller.
    """
    held: list[str] = []

    def placehold(prefix: str) -> str:
        held.append("*")
        return f"{prefix}\uE000{len(held) - 1}\uE001"

    value = re.sub(
        r"(?i)(repeat\s+from\s*)\*",
        lambda m: placehold(m.group(1)),
        value,
    )
    value = re.sub(
        r"(?<!\*)\*(?=[^*\uE000]{0,240}?\uE000)",
        lambda _m: placehold(""),
        value,
    )
    return value, held


def _restore_stars(value: str, held: list[str]) -> str:
    for index, star in enumerate(held):
        value = value.replace(f"\uE000{index}\uE001", star)
    return value


def inline(text: str) -> str:
    """Convert inline Markdown while keeping nested code/emphasis tags balanced."""
    out, held_stars = _hold_repeat_stars(escape(text))
    code_spans: list[str] = []

    def hold_code(match: re.Match[str]) -> str:
        token = f"CPCINLINECODE{len(code_spans)}TOKEN"
        code_spans.append(match.group(1))
        return token

    out = re.sub(r"`([^`]+)`", hold_code, out)
    out = re.sub(r"\*\*([^*]+)\*\*", r"<b>\1</b>", out)
    out = re.sub(r"(?<!\*)\*([^*\n]+)\*(?!\*)", r"<i>\1</i>", out)
    for index, code in enumerate(code_spans):
        token = f"CPCINLINECODE{index}TOKEN"
        out = out.replace(token, f'<font face="{MONO}" size="8.5">{code}</font>')
    out = out.replace("\u2610", f'<font face="{BODY}" size="10.5">&#9744;</font>')
    return _restore_stars(out, held_stars)


def styles(print_saver: bool = False) -> dict[str, ParagraphStyle]:
    accent = colors.black if print_saver else ACCENT
    secondary = colors.black if print_saver else BERRY
    muted = colors.HexColor("#555555") if print_saver else MUTED

    def mk(**kw):
        kw.setdefault("fontName", BODY)
        kw.setdefault("textColor", INK)
        return ParagraphStyle(**kw)

    return {
        "title": mk(name="t", fontName=BOLD, fontSize=23, leading=27,
                    spaceAfter=2, textColor=accent),
        "sub": mk(name="s", fontSize=9.5, leading=13, textColor=muted, spaceAfter=10),
        "h1": mk(name="h1", fontName=BOLD, fontSize=15.5, leading=19, spaceBefore=16,
                 spaceAfter=6, textColor=accent, keepWithNext=1),
        "h2": mk(name="h2", fontName=BOLD, fontSize=12, leading=15, spaceBefore=11, spaceAfter=5,
                 textColor=secondary, keepWithNext=1),
        "h3": mk(name="h3", fontName=BOLD, fontSize=10.3, leading=13, spaceBefore=9, spaceAfter=4,
                 textColor=accent, keepWithNext=1),
        "p": mk(name="p", fontSize=9.2, leading=13.2, spaceAfter=5, alignment=TA_LEFT),
        "li": mk(name="li", fontSize=9.2, leading=13.2, spaceAfter=2.5, leftIndent=11,
                 bulletIndent=2),
        "note": mk(name="n", fontSize=8.8, leading=12.6, spaceAfter=4),
        "code": mk(name="c", fontName=MONO, fontSize=7.9, leading=10.2, textColor=INK),
        "cell": mk(name="cell", fontSize=8.0, leading=10.6),
        "cellb": mk(name="cellb", fontName=BOLD, fontSize=8.0, leading=10.6),
    }


PRINT_SAVER = False
S = styles()


def split_row(line: str) -> list[str]:
    return [c.strip() for c in line.strip().strip("|").split("|")]


def is_sep(line: str) -> bool:
    return bool(re.fullmatch(r"\|[\s:\-|]+\|", line.strip()))


def build_colorway_swatches(width: float) -> Table:
    """Render named, illustrative color chips for the manuscript Colorways section."""
    n = len(COLORWAY_PALETTE)
    cells = [[Paragraph(f"<b>{escape(name)}</b>", ParagraphStyle(
        f"colorway_{i}", parent=S["cellb"], fontSize=7.2, leading=9,
        textColor=colors.black if PRINT_SAVER else text_color, alignment=1))
        for i, (name, _hex, text_color) in enumerate(COLORWAY_PALETTE)]]
    table = Table(cells, colWidths=[width / n] * n, rowHeights=[34], hAlign="LEFT")
    style = [("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
             ("LEFTPADDING", (0, 0), (-1, -1), 3),
             ("RIGHTPADDING", (0, 0), (-1, -1), 3),
             ("TOPPADDING", (0, 0), (-1, -1), 4),
             ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
             ("GRID", (0, 0), (-1, -1), 0.7, colors.HexColor("#555555"))]
    for i, (_name, hex_color, _text_color) in enumerate(COLORWAY_PALETTE):
        style.append(("BACKGROUND", (i, 0), (i, 0),
                      colors.white if PRINT_SAVER else colors.HexColor(hex_color)))
    table.setStyle(TableStyle(style))
    return table


class _NoOrphanRowTable(Table):
    """A Table that never splits off a single data row on its own.

    ReportLab's row split leaves whatever fits on the page and pushes the
    remainder on; with a 36-row instruction table that stranded just R36 on
    the next page.  When a split would leave exactly one data row behind, the
    split point moves one row earlier so the last rows travel together.
    """

    @staticmethod
    def _data_rows(part) -> int:
        return len(getattr(part, "_cellvalues", [])) - getattr(part, "repeatRows", 0)

    def split(self, availWidth, availHeight):
        parts = super().split(availWidth, availHeight)
        if len(parts) != 2:
            return parts
        first, second = parts
        head_rows = self._data_rows(first)
        tail_rows = self._data_rows(second)
        stranding = tail_rows == 1
        starving = head_rows < 3 and self._data_rows(self) > head_rows
        if not (stranding or starving):
            return parts
        heights = getattr(first, "_rowHeights", None) or []
        one_row = (heights[-1] if heights else 0) + 0.5
        # Try to move the split point until a narrow head (>=3 rows) has at
        # least one more row and the tail is never a single strand row.
        for step in (one_row, one_row + 6, one_row + 12, one_row + 20,
                     one_row + 30, heights[-2] + heights[-1] + 6 if len(heights) > 1 else one_row + 40):
            retry = super().split(availWidth, availHeight - step)
            if len(retry) == 2:
                retry_head = self._data_rows(retry[0])
                retry_tail = self._data_rows(retry[1])
                if retry_head >= 3 and retry_tail >= 2:
                    return retry
        return []


def _take_table_lead(flow: list) -> list:
    """Pop a piece heading (plus a one-paragraph intro) that introduces a table.

    Returns the popped flowables in order, or ``[]`` leaving ``flow`` alone.
    A heading stranded at a page foot while the table's first row starts the
    next page reads as if the table belonged to the previous section.

    The intro paragraph is returned *unwrapped*: the caller puts the lead and
    the table into one KeepTogether, and reportlab reports a ~16M pt height
    for a KeepTogether nested inside another one -- a block that can never
    fit, so it forces a fresh page and leaves the previous page most blank.
    """
    i = len(flow)
    while i > 0 and type(flow[i - 1]).__name__ == "Spacer":
        i -= 1
    lead: list = []
    if i > 0:
        item = flow[i - 1]
        body = getattr(item, "_content", None)
        if (
            body
            and len(body) == 1
            and isinstance(body[0], Paragraph)
            and getattr(body[0].style, "name", "") == "p"
        ):
            inner = body[0] if type(item).__name__ == "KeepTogether" else item
            lead.insert(0, inner)
            i -= 1
    if i > 0 and isinstance(flow[i - 1], Paragraph) and getattr(
        flow[i - 1].style, "name", ""
    ) in ("h2", "h3"):
        lead.insert(0, flow[i - 1])
        i -= 1
        while i > 0 and type(flow[i - 1]).__name__ == "Spacer":
            i -= 1
        del flow[i:]
        return lead
    return []


def _table_lead_heights(lead: list, table: Table, width: float) -> tuple[float, float]:
    """(height to keep free before the heading, height of the whole block).

    ``need`` is what must be free on the page for the heading, its intro and
    the table's header row plus three data rows: enough that the heading is
    never stranded at a page foot.  ``whole`` is the full block, used to
    decide whether the table can travel unsplit.
    """
    import copy

    need = whole = 3.0  # the Spacer between the lead and the table
    for item in lead:
        _w, h = item.wrap(width, 0xFFFFFF)
        h += item.getSpaceBefore() + item.getSpaceAfter()
        need += h
        whole += h
    # Measuring must not touch the real table: reportlab's wrap() rewrites
    # ``_cellvalues`` in place (each cell becomes an _ExpandedCellTuple), so
    # a parse-time measurement would mutate the flowables the caller renders.
    probe = copy.deepcopy(table)
    probe.wrap(width, 0xFFFFFF)
    rows = list(getattr(probe, "_rowHeights", []) or [])
    whole += sum(rows)
    need += sum(rows[:4])
    return need, whole


def build_table(rows: list[list[str]], width: float) -> Table:
    head, body = rows[0], rows[1:]
    ncols = len(head)
    data = [[Paragraph(inline(c), S["cellb"]) for c in head]]
    for r in body:
        r = (r + [""] * ncols)[:ncols]
        data.append([Paragraph(inline(c), S["cell"]) for c in r])

    # Weight columns by content length so instruction columns get the room.
    weights = []
    for i in range(ncols):
        longest = max((len(r[i]) if i < len(r) else 0) for r in rows)
        weights.append(max(longest, 6) ** 0.72)
    total = sum(weights)
    widths = [max(width * w / total, 13 * mm) for w in weights]
    if sum(widths) > width:  # rescale back down after the minimum clamp
        k = width / sum(widths)
        widths = [w * k for w in widths]

    t = _NoOrphanRowTable(data, colWidths=widths, repeatRows=1, hAlign="LEFT")
    header_fill = colors.HexColor("#EEEEEE") if PRINT_SAVER else BAND
    header_rule = colors.HexColor("#555555") if PRINT_SAVER else GOLD
    grid = colors.HexColor("#888888") if PRINT_SAVER else colors.HexColor("#D8CBAE")
    row_fills = [colors.white, colors.HexColor("#F8F8F8")] if PRINT_SAVER else [ROW_PALE, ROW_MINT]
    t.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), header_fill),
                ("LINEBELOW", (0, 0), (-1, 0), 1.0, header_rule),
                ("GRID", (0, 0), (-1, -1), 0.35, grid),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("TOPPADDING", (0, 0), (-1, -1), 3.2),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3.2),
                ("LEFTPADDING", (0, 0), (-1, -1), 4),
                ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), row_fills),
            ]
        )
    )
    return t


def _heading_with_block(heading, block):
    """Keep a heading with its first figure block, without nesting KeepTogether.

    ReportLab's KeepTogether reports a 0xffffff wrap height; nesting one inside
    another makes the outer block look ~16M pt tall, so it always jumps to a
    fresh page and leaves the previous page mostly blank.  Unwrap a first-level
    KeepTogether block instead.
    """
    inner = getattr(block, "_content", None)
    if inner is not None and type(block).__name__ == "KeepTogether":
        return KeepTogether([heading, *inner])
    return KeepTogether([heading, block])


def parse(
    md: str,
    width: float,
    keep_paragraphs: bool = True,
    figure_hook=None,
) -> list:
    lines = md.split("\n")
    flow: list = []
    i = 0
    first_h1 = True
    pending_heading: tuple[str, int, object] | None = None

    while i < len(lines):
        ln = lines[i]
        st = ln.strip()

        if not st:
            i += 1
            continue

        # fenced code
        if st.startswith("```"):
            i += 1
            buf = []
            while i < len(lines) and not lines[i].strip().startswith("```"):
                buf.append(lines[i])
                i += 1
            i += 1
            txt = "<br/>".join(escape(b) or "&nbsp;" for b in buf)
            box = Table([[Paragraph(txt, S["code"])]], colWidths=[width], hAlign="LEFT")
            box.setStyle(
                TableStyle(
                    [
                        ("BACKGROUND", (0, 0), (-1, -1), colors.white if PRINT_SAVER else NOTE_BG),
                        ("BOX", (0, 0), (-1, -1), 0.4, RULE),
                        ("LEFTPADDING", (0, 0), (-1, -1), 7),
                        ("RIGHTPADDING", (0, 0), (-1, -1), 7),
                        ("TOPPADDING", (0, 0), (-1, -1), 6),
                        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                    ]
                )
            )
            flow += [Spacer(1, 3), box, Spacer(1, 7)]
            continue

        # table: tolerate blank lines used between Markdown table rows.
        if st.startswith("|"):
            sep_i = i + 1
            while sep_i < len(lines) and not lines[sep_i].strip():
                sep_i += 1
            if sep_i < len(lines) and is_sep(lines[sep_i]):
                rows = [split_row(st)]
                i = sep_i + 1
                while i < len(lines):
                    if not lines[i].strip():
                        next_row = i + 1
                        while next_row < len(lines) and not lines[next_row].strip():
                            next_row += 1
                        if next_row < len(lines) and lines[next_row].strip().startswith("|"):
                            i = next_row
                            continue
                        i = next_row
                        break
                    if not lines[i].strip().startswith("|"):
                        break
                    if not is_sep(lines[i]):
                        rows.append(split_row(lines[i]))
                    i += 1
                if rows[0] == ["Colorway swatches"]:
                    flow += [Spacer(1, 3), build_colorway_swatches(width), Spacer(1, 4)]
                    flow.append(Paragraph(
                        "Color chips are visual suggestions, not exact yarn-shade matches.",
                        ParagraphStyle("colorway_caption", parent=S["note"],
                                       fontSize=7.5, leading=9, textColor=MUTED)))
                else:
                    table = build_table(rows, width)
                    if rows[0] and rows[0][0].strip().casefold() == "version":
                        flow.append(KeepTogether([Spacer(1, 3), table, Spacer(1, 8)]))
                    else:
                        # A piece heading (or its one-line intro) must travel
                        # with the table it introduces, not sit at the page
                        # foot while R1 starts alone below it. The lead is
                        # already at the end of ``flow``, so nothing else is
                        # removed here.
                        lead = _take_table_lead(flow)
                        if lead:
                            # The heading, its intro and the table are never
                            # glued into one KeepTogether: reportlab reports an
                            # unbreakable height for that, so a table taller
                            # than half a page jumps to a fresh page and leaves
                            # the page before it most blank.  Instead ask for
                            # room for the heading, the intro, the header row
                            # and the first few rows; the table may then split
                            # and its header row repeats on the next page.
                            need, _whole = _table_lead_heights(lead, table, width)
                            flow.append(CondPageBreak(need))
                            flow += [*lead, Spacer(1, 3), table, Spacer(1, 8)]
                        else:
                            flow += [Spacer(1, 3), table, Spacer(1, 8)]
                continue

        # blockquote (callout)
        if st.startswith(">"):
            buf = []
            while i < len(lines) and lines[i].strip().startswith(">"):
                buf.append(re.sub(r"^\s*>\s?", "", lines[i]))
                i += 1
            inner = parse("\n".join(buf), width - 14 * mm, keep_paragraphs=False)
            box = Table([[inner]], colWidths=[width], hAlign="LEFT")
            box.setStyle(
                TableStyle(
                    [
                        ("BACKGROUND", (0, 0), (-1, -1), colors.white if PRINT_SAVER else NOTE_BG),
                        ("LINEBEFORE", (0, 0), (0, -1), 2.4, colors.black if PRINT_SAVER else ACCENT),
                        ("LEFTPADDING", (0, 0), (-1, -1), 9),
                        ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                        ("TOPPADDING", (0, 0), (-1, -1), 7),
                        ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
                    ]
                )
            )
            flow += [Spacer(1, 4), box, Spacer(1, 9)]
            continue

        # horizontal rule
        if re.fullmatch(r"-{3,}|\*{3,}", st):
            flow += [Spacer(1, 5), HRFlowable(width="100%", thickness=0.5, color=RULE),
                     Spacer(1, 5)]
            i += 1
            continue

        # headings
        m = re.match(r"^(#{1,6})\s+(.*)$", st)
        if m:
            lvl, txt = len(m.group(1)), m.group(2)
            if figure_hook is not None and pending_heading is not None:
                figs = figure_hook(pending_heading[0], pending_heading[1])
                if figs:
                    # if the heading is still the last thing emitted, keep it
                    # with its FIRST figure block only: gluing every block to
                    # the heading makes one oversized KeepTogether that jumps
                    # to the next page and leaves the previous one mostly blank
                    if flow and flow[-1] is pending_heading[2]:
                        flow.pop()
                        flow.append(_heading_with_block(pending_heading[2], figs[0]))
                        flow.extend(figs[1:])
                    else:
                        flow.extend(figs)
            pending_heading = None
            if lvl == 1 and first_h1:
                flow.append(Paragraph(inline(txt), S["title"]))
                first_h1 = False
                if figure_hook is not None:
                    pending_heading = (txt, lvl, flow[-1])
            elif lvl == 1:
                flow += [CondPageBreak(42 * mm), Paragraph(inline(txt), S["h1"])]
                if figure_hook is not None:
                    pending_heading = (txt, lvl, flow[-1])
            elif lvl == 2:
                # Finishing & assembly used to force a new page, which left the
                # page before it two-thirds blank; a conditional break keeps
                # the heading at the top only when it would otherwise orphan.
                min_keep = 55 * mm if txt.strip().casefold() == "three sizes, one pattern" else 34 * mm
                flow += [CondPageBreak(min_keep), Paragraph(inline(txt), S["h2"])]
                if figure_hook is not None:
                    pending_heading = (txt, lvl, flow[-1])
            else:
                flow += [CondPageBreak(26 * mm), Paragraph(inline(txt), S["h3"])]
                if figure_hook is not None:
                    pending_heading = (txt, lvl, flow[-1])
            i += 1
            continue

        # lists
        if re.match(r"^\s*([-*+]|\d+\.)\s+", ln):
            items = []
            while i < len(lines) and re.match(r"^\s*([-*+]|\d+\.)\s+", lines[i]):
                mm_ = re.match(r"^\s*([-*+]|\d+\.)\s+(.*)$", lines[i])
                marker, txt = mm_.group(1), mm_.group(2)
                i += 1
                # absorb wrapped continuation lines
                while (
                    i < len(lines)
                    and lines[i].strip()
                    and not re.match(r"^\s*([-*+]|\d+\.)\s+", lines[i])
                    and not lines[i].strip().startswith(("#", "|", ">", "```"))
                    and not re.fullmatch(r"-{3,}", lines[i].strip())
                ):
                    txt += " " + lines[i].strip()
                    i += 1
                bullet = marker if marker[0].isdigit() else "\u2022"
                # Put the marker in the embedded text run (not ReportLab's
                # private bulletText encoding) so copy/paste and text extraction work.
                items.append(KeepTogether([
                    Paragraph(f"{escape(bullet)}&nbsp;&nbsp;{inline(txt)}", S["li"])
                ]))
            flow += [Spacer(1, 2), *items, Spacer(1, 6)]
            continue

        # paragraph
        buf = [st]
        i += 1
        while (
            i < len(lines)
            and lines[i].strip()
            and not lines[i].strip().startswith(("#", "|", ">", "```", "- ", "* "))
            and not re.fullmatch(r"-{3,}", lines[i].strip())
            and not re.match(r"^\s*\d+\.\s", lines[i])
        ):
            buf.append(lines[i].strip())
            i += 1
        para = " ".join(buf)
        sty = S["sub"] if (len(flow) == 1 and not first_h1) else S["p"]
        paragraph = Paragraph(inline(para), sty)
        flow.append(KeepTogether([paragraph]) if keep_paragraphs else paragraph)

    if figure_hook is not None and pending_heading is not None:
        figs = figure_hook(pending_heading[0], pending_heading[1])
        if figs and flow and flow[-1] is pending_heading[2]:
            flow.pop()
            flow.append(_heading_with_block(pending_heading[2], figs[0]))
            flow.extend(figs[1:])
        else:
            flow.extend(figs)
    return flow


class _BookmarkDoc(BaseDocTemplate):
    """BaseDocTemplate that outlines every heading as a PDF bookmark."""

    _LEVELS = {"t": 0, "h1": 0, "h2": 1, "h3": 2}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._bookmark_counter = 0
        self._last_level = -1
        self._seen_top = False

    def afterFlowable(self, flowable):
        style = getattr(flowable, "style", None)
        name = getattr(style, "name", "")
        if name not in self._LEVELS:
            return
        text = re.sub(r"\s+", " ", flowable.getPlainText()).strip()
        if not text:
            return
        key = f"bm{self._bookmark_counter}"
        self._bookmark_counter += 1
        # ReportLab outline levels must not skip. Headings are mapped
        # under a title/H1 anchor when one exists; in cover mode the H1
        # is stripped from the content story, so H2s anchor level 0.
        if name in ("t", "h1"):
            self._seen_top = True
        requested = self._LEVELS[name] if self._seen_top else max(self._LEVELS[name] - 1, 0)
        level = min(requested, self._last_level + 1)
        self._last_level = level
        self.canv.bookmarkPage(key)
        self.canv.addOutlineEntry(text, key, level=level, closed=False)


def _finalise_pdf(pdf_path: Path, image_alts: list[str] | None = None) -> None:
    """Embed-check the ReportLab output: drop dead font resources, set /Lang.

    ReportLab always emits its default base-14 Helvetica (F1) resource plus
    empty ``BT /F1 .. Tf .. TL ET`` blocks, even when every glyph is set in
    an embedded face. Those empty blocks draw nothing, so they are stripped
    and the resource entry *deleted* from each page's font dictionary when
    the font is referenced nowhere else; a font that does draw glyphs (the
    no-DejaVu fallback) is kept. Deletion must be real: writing a null
    placeholder (PyMuPDF ``xref_set_key(..., "null")`` leaves the literal
    text 'fitz: replace me!') makes strict readers such as pdftoppm reject
    the file with "font resource is not a dictionary". Bookmarks come from
    ReportLab itself and survive the pypdf clone; /Lang has no ReportLab
    API, so it is set on the catalog here. Skipped silently without pypdf.
    """
    try:
        from pypdf import PdfWriter
        from pypdf.generic import ContentStream, DecodedStreamObject, NameObject, TextStringObject
    except ImportError:  # pragma: no cover - pypdf is a core dependency
        return
    writer = PdfWriter(clone_from=str(pdf_path))

    def font_dict(page):
        try:
            return page["/Resources"]["/Font"].get_object()
        except Exception:  # noqa: BLE001 - page without font resources
            return None

    def unembedded_names(fonts) -> set[str]:
        names = set()
        for name, ref in fonts.items():
            if ref.get_object().get("/FontDescriptor") is None:
                names.add(str(name).lstrip("/"))
        return names

    referenced: set[str] = set()
    page_fonts = []
    for page in writer.pages:
        fonts = font_dict(page)
        page_fonts.append(fonts)
        contents = page.get_contents()
        if contents is None or fonts is None:
            continue
        data = contents.get_data() or b""
        new = data
        for name in unembedded_names(fonts):
            pattern = (
                rb"BT\s*/" + re.escape(name.encode())
                + rb"\s+[\d.]+\s+Tf\s+[\d.]+\s+TL\s+ET"
            )
            new = re.sub(pattern, b"", new)
        if new != data:
            stream = DecodedStreamObject()
            stream.set_data(new)
            page.replace_contents(ContentStream(stream, writer))
            data = new
        referenced.update(
            m.group(1).decode("latin-1")
            for m in re.finditer(rb"/([A-Za-z0-9+._-]+)", data)
        )
    for fonts in page_fonts:
        if fonts is None:
            continue
        for name in unembedded_names(fonts):
            if name not in referenced and f"/{name}" in fonts:
                del fonts[NameObject(f"/{name}")]
    writer.root_object[NameObject("/Lang")] = TextStringObject("en-US")
    # Accessibility tagging (item 12): ReportLab cannot write a structure
    # tree, so the same writer that sets /Lang also wraps each page's
    # content in marked content, keys it to a /StructTreeRoot, and gives
    # the cover art and the making-step illustration alt text.
    try:
        from scripts import pdf_accessibility as _pdf_a11y
    except ImportError:  # pragma: no cover - module is part of this repo
        _pdf_a11y = None
    if _pdf_a11y is not None:
        try:
            _pdf_a11y.apply_tags(writer, image_alts)
        except Exception:  # noqa: BLE001 - never lose the PDF to tagging
            pass
    tmp_path = pdf_path.with_suffix(".finalised.pdf")
    with open(tmp_path, "wb") as fh:
        writer.write(fh)
    tmp_path.replace(pdf_path)

def _generate_cover_image(prompt, *, provider, model, preset, output):
    """Generate cover artwork via crochet_checker.imaging (lazy import)."""
    from crochet_checker.imaging import generate_and_save

    result = generate_and_save(
        prompt, output, provider=provider, model=model, preset=preset, overwrite=True
    )
    return result.saved_paths[0]


def render(
    md_path: Path,
    pdf_path: Path,
    header: str = "",
    footer: str = "",
    cover_image: Path | None = None,
    verification_text: str = "",
    print_saver: bool = False,
    cover_page: bool = True,
    design_code: str = "",
    figure_hook=None,
    cover_prompt: str = "",
    cover_provider: str = "google",
    cover_model: str | None = None,
    cover_preset: str = "cover",
    cover_image_output: Path | None = None,
    image_alts: list[str] | None = None,
) -> None:
    global S, PRINT_SAVER
    PRINT_SAVER = print_saver
    S = styles(print_saver)
    md = md_path.read_text(encoding="utf-8")
    if not design_code:
        code_match = re.search(r"NS[- ]?(\d{2})", f"{header} {md_path.stem}", re.I)
        design_code = f"NS-{code_match.group(1)}" if code_match else ""
    if cover_prompt:
        if cover_image is not None:
            raise ValueError("Pass only one of cover_image and cover_prompt")
        if print_saver:
            raise ValueError(
                "cover_prompt cannot be used with print_saver "
                "(the monochrome edition has no cover artwork)"
            )
        generated_cover = cover_image_output or pdf_path.with_name(
            f"{pdf_path.stem}_cover.png"
        )
        cover_image = _generate_cover_image(
            cover_prompt,
            provider=cover_provider,
            model=cover_model,
            preset=cover_preset,
            output=generated_cover,
        )
    # Customer patterns are printed on US Letter (8.5 x 11 in), the size the
    # Novality Store edition is laid out for. A4 stays importable for older
    # callers that still measure against it.
    page = LETTER
    lm = rm = 16 * mm
    tm = 21 * mm if header else 15 * mm
    bm = 16 * mm
    fw = page[0] - lm - rm

    title_match = re.search(r"(?m)^#\s+(.+)$", md)
    document_title = title_match.group(1).strip() if title_match else md_path.stem
    doc = _BookmarkDoc(
        str(pdf_path),
        pagesize=page,
        leftMargin=lm,
        rightMargin=rm,
        topMargin=tm,
        bottomMargin=bm,
        title=document_title,
        author=header.split("|")[0].strip() or "Novality Store",
        subject="US-terms crochet pattern; machine-verified written stitch counts",
    )
    frame = Frame(lm, bm, fw, page[1] - tm - bm, id="body",
                  leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0)

    def furniture(canvas, _doc):
        canvas.saveState()
        canvas.setStrokeColor(RULE)
        canvas.setLineWidth(0.4)

        head_ink = colors.black if print_saver else ACCENT
        foot_ink = colors.HexColor("#555555") if print_saver else MUTED
        is_cover = cover_page and canvas.getPageNumber() == 1
        if is_cover:
            band = colors.HexColor("#20382F") if not print_saver else colors.black
            canvas.setFillColor(band)
            canvas.rect(0, page[1] - 14 * mm, page[0], 14 * mm, stroke=0, fill=1)
            canvas.rect(0, 0, page[0], 11 * mm, stroke=0, fill=1)
            canvas.setFont(BOLD, 7.2)
            canvas.setFillColor(colors.white)
            canvas.drawString(lm, page[1] - 8.7 * mm, header or "NOVALITY STORE")
            canvas.setFont(BODY, 6.8)
            canvas.drawRightString(page[0] - rm, page[1] - 8.7 * mm,
                                   "US TERMS  ·  PRINT-SAVER" if print_saver else "US TERMS  ·  COLOR EDITION")
            canvas.setFont(BODY, 6.1)
            canvas.drawString(lm, 4.2 * mm, footer)
            canvas.drawRightString(page[0] - rm, 4.2 * mm, f"Page {canvas.getPageNumber()}")
        else:
            if header:
                hy = page[1] - tm + 5.5 * mm
                canvas.setFont(BOLD, 7.4)
                canvas.setFillColor(head_ink)
                canvas.drawString(lm, hy, header)
                canvas.line(lm, hy - 2.6 * mm, page[0] - rm, hy - 2.6 * mm)

            canvas.setFont(BODY, 7.0)
            canvas.setFillColor(foot_ink)
            canvas.drawString(lm, bm - 8.5 * mm, footer)
            canvas.drawRightString(page[0] - rm, bm - 8.5 * mm, f"Page {canvas.getPageNumber()}")
            canvas.line(lm, bm - 5.5 * mm, page[0] - rm, bm - 5.5 * mm)
        canvas.restoreState()

    doc.addPageTemplates([PageTemplate(id="main", frames=[frame], onPage=furniture)])
    story = []
    if cover_page:
        accent_ink = colors.black if print_saver else ACCENT
        brand_ink = colors.black if print_saver else GOLD
        sub_ink = colors.black if print_saver else BERRY
        metadata_match = re.search(r"(?m)^>\s*(.+)$", md)
        cover_meta = metadata_match.group(1).strip() if metadata_match else "US terms edition"
        cover_meta = re.sub(r"\*\*(.*?)\*\*", r"\1", cover_meta)
        cover_meta = re.sub(r"\s*[—-]\s*Design Code.*$", "", cover_meta, flags=re.I)
        summary_match = re.search(r"(?m)^(?!#|>|\s*$)(.+)$", md)
        cover_summary = summary_match.group(1).strip() if summary_match else "A carefully written crochet pattern in US terminology."
        cover_summary = re.sub(r"\*\*(.*?)\*\*", r"\1", cover_summary)
        cover_summary = re.sub(r"\s+", " ", cover_summary)
        size_match = re.search(r"(?m)^\*\*ESTIMATED FINISHED SIZE\*\*\s+(.+)$", md)
        size_text = re.sub(r"\*\*(.*?)\*\*", r"\1", size_match.group(1).strip()) if size_match else ""
        if len(cover_summary) > 250:
            cover_summary = cover_summary[:247].rsplit(" ", 1)[0] + "…"
        story.append(Spacer(1, 7 * mm))
        story.append(Paragraph("NOVALITY STORE  ·  CROCHET PATTERN", ParagraphStyle(
            "cover_brand", parent=S["h3"], fontSize=8.5, leading=11,
            textColor=brand_ink, alignment=1, spaceAfter=7 * mm)))

        if cover_image is not None and not print_saver:
            if not cover_image.is_file():
                raise FileNotFoundError(f"Cover image not found: {cover_image}")
            img = RLImage(str(cover_image))
            max_w, max_h = 88 * mm, 137 * mm
            scale = min(max_w / img.imageWidth, max_h / img.imageHeight)
            img.drawWidth = img.imageWidth * scale
            img.drawHeight = img.imageHeight * scale
            image_card = Table([[img]], colWidths=[94 * mm], rowHeights=[143 * mm], hAlign="CENTER")
            image_card.setStyle(TableStyle([
                ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#F5F0E6")),
                ("BOX", (0, 0), (-1, -1), 1.1, GOLD),
                ("LEFTPADDING", (0, 0), (-1, -1), 3),
                ("RIGHTPADDING", (0, 0), (-1, -1), 3),
                ("TOPPADDING", (0, 0), (-1, -1), 3),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
            ]))
            label = Paragraph(f"DESIGN CODE  {escape(design_code)}", ParagraphStyle(
                "cover_code", parent=S["h3"], fontSize=8, leading=11,
                textColor=sub_ink, spaceAfter=5 * mm))
            cover_title_size = 24 if len(document_title) < 24 else 19 if len(document_title) < 38 else 16.5
            title = Paragraph(inline(document_title), ParagraphStyle(
                "cover_title", parent=S["title"], fontSize=cover_title_size,
                leading=cover_title_size * 1.15, alignment=0, spaceAfter=4 * mm))
            summary = Paragraph(inline(cover_summary), ParagraphStyle(
                "cover_summary", parent=S["p"], fontSize=9.2, leading=13,
                textColor=MUTED, spaceAfter=5 * mm))
            meta = Paragraph(inline(cover_meta), ParagraphStyle(
                "cover_meta", parent=S["h3"], fontSize=8.2, leading=11,
                textColor=accent_ink, spaceAfter=5 * mm))
            size_info = Paragraph(f"<b>ESTIMATED FINISHED SIZE</b><br/>{inline(size_text)}", ParagraphStyle(
                "cover_size", parent=S["p"], fontSize=7.8, leading=10.5,
                textColor=MUTED, spaceAfter=4 * mm)) if size_text else Spacer(1, 1)
            edition = Paragraph("US TERMS  ·  WRITTEN PATTERN", ParagraphStyle(
                "cover_edition", parent=S["h3"], fontSize=7.5, leading=10,
                textColor=accent_ink, spaceBefore=2 * mm))
            left_stack = [label, title, HRFlowable(width="72%", thickness=1.1,
                          color=GOLD, spaceBefore=1, spaceAfter=5 * mm), summary, size_info, meta, edition]
            # A middle spacer column keeps clear space between the title
            # block and the picture frame: the title used to end within ~2 pt
            # of the frame's rule.
            cover_grid = Table([[left_stack, "", image_card]],
                               colWidths=[77 * mm, 6 * mm, 98 * mm], hAlign="CENTER")
            cover_grid.setStyle(TableStyle([
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("LEFTPADDING", (0, 0), (-1, -1), 2),
                ("RIGHTPADDING", (0, 0), (-1, -1), 2),
                ("TOPPADDING", (0, 0), (-1, -1), 3),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
            ]))
            story.append(cover_grid)
            if design_code == "NS-01":
                story.extend([
                    Spacer(1, 5 * mm),
                    Paragraph("SUGGESTED COLOURWAY", ParagraphStyle(
                        "cover_palette_label", parent=S["h3"], fontSize=7.5, leading=9,
                        textColor=accent_ink, alignment=1, spaceAfter=2 * mm)),
                    build_colorway_swatches(fw),
                    Paragraph("Color chips are visual suggestions, not exact yarn-shade matches.",
                        ParagraphStyle("cover_palette_note", parent=S["note"], fontSize=6.8,
                                       leading=8, alignment=1, textColor=MUTED, spaceBefore=1 * mm)),
                ])
            story.append(Spacer(1, 3 * mm))
            review_text = Table([[Paragraph(
                "<b>READ BEFORE STARTING</b><br/>Review the safety and materials sections. Finished dimensions and yarn quantities are written estimates.",
                ParagraphStyle("cover_review_note", parent=S["note"], fontSize=7.3, leading=9.5,
                               textColor=INK, alignment=1))]], colWidths=[fw - 18 * mm], hAlign="CENTER")
            review_text.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (-1, -1), colors.white if print_saver else NOTE_BG),
                ("BOX", (0, 0), (-1, -1), 0.6, accent_ink),
                ("LEFTPADDING", (0, 0), (-1, -1), 5),
                ("RIGHTPADDING", (0, 0), (-1, -1), 5),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ]))
            story.append(review_text)
            story.append(Spacer(1, 2 * mm))
            story.append(Paragraph(
                "AI-generated cover illustration; not a photograph of a physically made sample.",
                ParagraphStyle("cover_note", parent=S["note"], alignment=1,
                               textColor=MUTED, fontSize=7.3, leading=9)))
        else:
            story.append(Paragraph(f"DESIGN CODE  {escape(design_code)}", ParagraphStyle(
                "cover_code_plain", parent=S["h3"], fontSize=8.5, leading=11,
                textColor=sub_ink, alignment=1, spaceAfter=5 * mm)))
            story.append(Paragraph(inline(document_title), ParagraphStyle(
                "cover_title_plain", parent=S["title"], fontSize=30, leading=35,
                alignment=1, spaceAfter=3 * mm)))
            story.append(Paragraph("US TERMS  ·  PRINT-SAVER EDITION" if print_saver else "US TERMS EDITION",
                ParagraphStyle("cover_subtitle", parent=S["h3"], fontSize=9, leading=12,
                               textColor=sub_ink, alignment=1, spaceAfter=8 * mm)))
            summary_box = Table([[Paragraph(inline(cover_summary), ParagraphStyle(
                "cover_summary_plain", parent=S["p"], fontSize=10, leading=15,
                alignment=TA_LEFT, textColor=INK))]], colWidths=[150 * mm], hAlign="CENTER")
            summary_box.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (-1, -1), colors.white if print_saver else NOTE_BG),
                ("BOX", (0, 0), (-1, -1), 0.8, accent_ink),
                ("LEFTPADDING", (0, 0), (-1, -1), 8),
                ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                ("TOPPADDING", (0, 0), (-1, -1), 10),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 10),
            ]))
            story.extend([Spacer(1, 8 * mm), summary_box, Spacer(1, 7 * mm)])
            if size_text:
                size_box = Table([[Paragraph(
                    f"<b>ESTIMATED FINISHED SIZE</b><br/>{inline(size_text)}",
                    ParagraphStyle("cover_size_plain", parent=S["p"], fontSize=9, leading=13,
                                   alignment=1, textColor=INK))]], colWidths=[150 * mm], hAlign="CENTER")
                size_box.setStyle(TableStyle([
                    ("BACKGROUND", (0, 0), (-1, -1), colors.white if print_saver else BAND),
                    ("BOX", (0, 0), (-1, -1), 0.8, accent_ink),
                    ("TOPPADDING", (0, 0), (-1, -1), 8),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
                ]))
                story.extend([size_box, Spacer(1, 7 * mm)])
            details = Table([[Paragraph(inline(cover_meta), ParagraphStyle(
                "cover_meta_plain", parent=S["h3"], fontSize=9, leading=13,
                alignment=1, textColor=accent_ink))]], colWidths=[150 * mm], hAlign="CENTER")
            details.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (-1, -1), colors.white if print_saver else BAND),
                ("BOX", (0, 0), (-1, -1), 0.8, accent_ink),
                ("TOPPADDING", (0, 0), (-1, -1), 8),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
            ]))
            story.extend([details])
            if print_saver:
                story.extend([
                    Spacer(1, 4 * mm),
                    Paragraph("Large cover art is omitted to reduce ink use; written pattern content is unchanged.",
                        ParagraphStyle("print_cover_note", parent=S["note"], fontSize=8,
                                       leading=11, alignment=1, textColor=MUTED)),
                    Spacer(1, 5 * mm),
                ])
                print_review = Table([[Paragraph(
                    "<b>READ BEFORE STARTING</b><br/>Review the safety and materials sections. Finished dimensions and yarn quantities are written estimates.",
                    ParagraphStyle("print_review_note", parent=S["note"], fontSize=8.2,
                                   leading=12, textColor=INK, alignment=1))]],
                    colWidths=[150 * mm], hAlign="CENTER")
                print_review.setStyle(TableStyle([
                    ("BACKGROUND", (0, 0), (-1, -1), colors.white),
                    ("BOX", (0, 0), (-1, -1), 0.8, accent_ink),
                    ("LEFTPADDING", (0, 0), (-1, -1), 7),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 7),
                    ("TOPPADDING", (0, 0), (-1, -1), 7),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
                ]))
                story.append(print_review)
            story.append(Spacer(1, 12 * mm))
        if verification_text:
            badge = Table([[Paragraph(f"<b>{inline(verification_text)}</b>", ParagraphStyle(
                "verify_badge", parent=S["cellb"], fontSize=8, leading=11,
                textColor=accent_ink, alignment=1))]], colWidths=[150 * mm], hAlign="CENTER")
            badge.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (-1, -1), colors.white if print_saver else BAND),
                ("BOX", (0, 0), (-1, -1), 0.8, accent_ink),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ]))
            story.append(badge)
        story.append(PageBreak())
        md = re.sub(r"(?m)^#\s+.+$\n?", "", md, count=1)
    story.extend(parse(md, fw, figure_hook=figure_hook))
    doc.build(story)
    _finalise_pdf(pdf_path, image_alts)


DEFAULT_HEADER = "Novality Store  |  US Terms Edition"
DEFAULT_FOOTER = "5 AXIOMS and Machine Engine verified pattern"


if __name__ == "__main__":
    import argparse

    ap = argparse.ArgumentParser(description="Render a pattern markdown file to PDF.")
    ap.add_argument("source")
    ap.add_argument("dest")
    ap.add_argument("--header", default=DEFAULT_HEADER, help="running header text")
    ap.add_argument("--footer", default=DEFAULT_FOOTER, help="running footer text")
    ap.add_argument("--no-header", action="store_true", help="omit the running header")
    ap.add_argument("--cover-image", type=Path, help="optional cover image file")
    ap.add_argument("--cover-prompt", default="", help="generate cover artwork from this prompt via crochet_checker.imaging (needs the provider API key in the environment)")
    ap.add_argument("--cover-provider", default="google", choices=["google", "openai", "gemini", "gpt", "auto"], help="image provider for --cover-prompt (default: google)")
    ap.add_argument("--cover-model", default=None, help="image model id or alias for --cover-prompt (provider best-quality default if omitted)")
    ap.add_argument("--cover-preset", default="cover", help="image preset for --cover-prompt (default: cover)")
    ap.add_argument("--cover-image-output", type=Path, default=None, help="where generated cover art is saved (default: <dest>_cover.png)")
    ap.add_argument("--verification-text", default="", help="evidence-based verification badge")
    ap.add_argument("--print-saver", action="store_true", help="render monochrome, low-ink edition without cover artwork")
    ap.add_argument("--no-cover", action="store_true", help="omit the dedicated cover page")
    a = ap.parse_args()

    dst = Path(a.dest)
    dst.parent.mkdir(parents=True, exist_ok=True)
    render(
        Path(a.source), dst, "" if a.no_header else a.header, a.footer,
        cover_image=a.cover_image, verification_text=a.verification_text,
        print_saver=a.print_saver, cover_page=not a.no_cover,
        cover_prompt=a.cover_prompt, cover_provider=a.cover_provider,
        cover_model=a.cover_model, cover_preset=a.cover_preset,
        cover_image_output=a.cover_image_output,
    )
    print(f"wrote {dst}  ({dst.stat().st_size:,} bytes)")

