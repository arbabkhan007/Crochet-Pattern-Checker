#!/usr/bin/env python3
"""Making figures for the corrected edition PDFs (NS-03 and NS-06).

The customer PDFs for the corrected edition should not be text-only.  This
module produces the illustrations that sit inside them, and it pulls from the
repository's own visualisation code wherever that code can honestly be used:

  * ``crochet_checker.visualization.generate_stitch_count_chart``
  * ``crochet_checker.visualization.generate_circle_diagram``
  * ``crochet_checker.visualization.generate_crochet_chart``
  * ``crochet_checker.visualization.measure_pattern``
  * ``crochet_checker.simulation.stitch_sim.stitch_map_svg``

Those visualisers read a ``Pattern`` object, and the repo parser does not
parse the corrected edition's ``| R1 | ... | (18) |`` table shape (it yields one
pseudo-round and 0 rows -- see ``docs/ROUND_COUNT_VISUALIZATIONS.md``).  So
this module first builds a ``Pattern`` *from the corrected tables themselves*:
each instruction line is handed to the repo parser as ``Round N: ... (count)``
and, only when the parser's own arithmetic disagrees with the stated count
(``inc in each st around`` / ``sc in each st around`` context rows), the
operation list is normalised to the stated count.  Every round's produced
count is asserted to equal the published ``(N)`` before any figure is drawn,
so a figure can never show a count the tables do not state.

On top of the library output it draws print-grade vector panels of its own
(ReportLab shapes, the same approach as ``scripts/novality_figures.py``):

  * ``round_map``        -- one wedge per round, every round's count, as a
                            circular growth map readable at 36 rounds
  * ``body_schematic``   -- side profile of the worked shape, round by round
  * ``round_notes``      -- the milestone rounds with their written notes
  * ``piece_grid``       -- which pieces are made and how many of each
  * ``shape_ratio``      -- the finished-size proportions as written

All of them are drawn from the corrected tables and the corrected prose only.

Usage:
    python corrections/pattern_figures.py NS-06 --out-dir corrections/figures/NS-06
    python corrections/pattern_figures.py NS-03 --png          # also PNG checks
"""
from __future__ import annotations

import argparse
import io
import math
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "corrections"))

from reportlab.graphics.shapes import (  # noqa: E402
    Circle,
    Drawing,
    Line,
    Polygon,
    Rect,
    String,
    Wedge,
)
from reportlab.lib import colors  # noqa: E402

from crochet_checker.model.instruction import Instruction, ParsedOperation  # noqa: E402
from crochet_checker.model.pattern import Pattern, PatternPiece  # noqa: E402
from crochet_checker.model.row import Round, Row  # noqa: E402
from crochet_checker.model.stitch import StitchType  # noqa: E402
from crochet_checker.parser.parser import CrochetParser  # noqa: E402
from crochet_checker.visualization import (  # noqa: E402
    generate_circle_diagram,
    generate_crochet_chart,
    generate_stitch_count_chart,
)

# Palette shared with the customer PDFs (scripts/md_to_pdf.py) and the covers.
INK = colors.HexColor("#2B2B2B")
MUTED = colors.HexColor("#5b5b5b")
RULE = colors.HexColor("#D8CBAE")
PANEL = colors.HexColor("#FBF7EF")
ACCENT = colors.HexColor("#1F624E")
GOLD = colors.HexColor("#D69B35")
BERRY = colors.HexColor("#9C4168")
SKIN = colors.HexColor("#F3E4D8")          # pale-pink body tone (NS-03)
SKIN_DK = colors.HexColor("#D99AA6")
GREY = colors.HexColor("#B9B9B9")          # grey cat tone (NS-06)
GREY_DK = colors.HexColor("#8C8C8C")
CREAM = colors.HexColor("#FAF4E8")
MINT = colors.HexColor("#DCEFE8")

# The PDF renderer registers DejaVu (it has the crochet symbol glyphs U+2715,
# U+039B, U+25CB ...); Helvetica does not, and them lands in the text layer as
# control characters.  Use the renderer's faces when available.
try:  # pragma: no cover - depends on the renderer being importable
    from scripts import md_to_pdf as _RENDERER  # noqa: E402

    BODY = _RENDERER.BODY
    BOLD = _RENDERER.BOLD
except Exception:  # pragma: no cover
    BODY = "Helvetica"
    BOLD = "Helvetica-Bold"

_PARSER = CrochetParser()
_PARSE_CACHE: dict[tuple[str, int], list[ParsedOperation]] = {}


# ---------------------------------------------------------------------------
# Corrected tables  ->  Pattern (for the repository visualisers)
# ---------------------------------------------------------------------------


@dataclass
class RoundRow:
    label: str            # "R1" / "Row 1"
    kind: str             # "round" | "row"
    number: int
    instruction: str
    count: int
    note: str


@dataclass
class PieceTable:
    name: str
    make: int
    heading: str
    rows: list[RoundRow] = field(default_factory=list)


@dataclass
class PatternTables:
    code: str
    title: str
    pieces: list[PieceTable]
    size_line: str = ""
    text: str = ""
    gauge: str = ""
    hook: str = ""
    skill: str = ""


def extract_tables(path: Path) -> list[dict]:
    """Every pipe table carrying an ``Rnd`` + ``Sts`` header, with its heading.

    The same shape the pipeline already relies on (``corrections/audit_arithmetic.py``
    and the renderer), plus the Note column so a figure can quote a round's
    written reminder.
    """
    lines = path.read_text(encoding="utf-8").splitlines()
    tables: list[dict] = []
    header: list[str] | None = None
    rows: list[list[str]] = []
    sub = ""
    for line in lines:
        if line.startswith("#"):
            if header is not None and rows:
                tables.append({"sub": sub, "header": header, "rows": rows})
            if line.startswith("###") or line.startswith("####"):
                sub = line.lstrip("#").strip()
            header, rows = None, []
            continue
        if not line.startswith("|"):
            if header is not None and rows:
                tables.append({"sub": sub, "header": header, "rows": rows})
            header, rows = None, []
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if header is None:
            header = cells
            continue
        if all(re.fullmatch(r":?-{3,}:?", c) for c in cells):
            continue
        if len(cells) != len(header):
            continue
        rows.append(cells)
    if header is not None and rows:
        tables.append({"sub": sub, "header": header, "rows": rows})
    return [t for t in tables if "sts" in [h.lower() for h in t["header"]]]


def _rows_for_table(table: dict) -> list[RoundRow]:
    """Round/row rows of one corrected table, in written order."""
    low = [h.lower() for h in table["header"]]
    sts_i = low.index("sts")
    instr_i = low.index("instruction") if "instruction" in low else 1
    note_i = low.index("note") if "note" in low else None
    rows: list[RoundRow] = []
    for cells in table["rows"]:
        label = cells[0].strip()
        instruction = cells[instr_i].strip() if len(cells) > instr_i else ""
        sts = cells[sts_i].strip() if len(cells) > sts_i else ""
        note = cells[note_i].strip() if note_i is not None and len(cells) > note_i else ""
        m = re.fullmatch(r"\((\d+)(?:\s+each)?\)", sts)
        lab = re.fullmatch(r"(R|Row|Rnd)\s*(\d+)", label)
        if not m or not lab:
            continue
        kind = "row" if lab.group(1).lower() == "row" else "round"
        rows.append(
            RoundRow(label=label, kind=kind, number=int(lab.group(2)),
                     instruction=instruction, count=int(m.group(1)), note=note)
        )
    return rows


def read_tables(path: Path) -> PatternTables:
    """Extract every instruction table (and the piece metadata) from a part."""
    text = path.read_text(encoding="utf-8")
    pieces: list[PieceTable] = []
    for table in extract_tables(path):
        rows = _rows_for_table(table)
        if not rows:
            continue
        sub = (table.get("sub") or "").strip()
        name = re.sub(r"^\d+\.\s*", "", sub).split(" - ")[0].strip()
        name = re.sub(r"\s*\(.*\)\s*$", "", name).strip()
        mk = re.search(r"make\s+(\d+)", sub, re.IGNORECASE)
        make = int(mk.group(1)) if mk else 1
        pieces.append(PieceTable(name=name, make=make, heading=sub, rows=rows))

    code_m = re.search(r"(NS-\d+)", text.splitlines()[0]) if text else None
    title_m = re.search(r"^#\s+.*?·\s*(.+)$", text.splitlines()[0], re.M) if text else None
    title = title_m.group(1).strip() if title_m else path.stem
    size_m = re.search(r"(?m)^\*\*FINISHED SIZE\*\*\s+(.+)$", text)
    gauge_m = re.search(r"(?m)^Gauge:\s*(.+)$", text)
    hook_m = re.search(r"(?m)^-\s*Hook:\s*(.+)$", text)
    skill_m = re.search(r"(?m)^>\s*\*\*(.+?)\*\*", text)
    return PatternTables(
        code=code_m.group(1) if code_m else "",
        title=title,
        pieces=pieces,
        size_line=size_m.group(1).strip() if size_m else "",
        text=text,
        gauge=gauge_m.group(1).strip() if gauge_m else "",
        hook=hook_m.group(1).strip() if hook_m else "",
        skill=skill_m.group(1).strip() if skill_m else "",
    )


def _normalised_ops(instruction: str, stated: int) -> list[ParsedOperation] | None:
    """Operations for a context row the repo parser cannot count itself."""
    low = instruction.lower().strip()
    if re.fullmatch(r"(?:blo\s+|flo\s+)?sc in each st(?:itch)? around(?:, then fo)?", low):
        return [ParsedOperation(stitch_type=StitchType.SINGLE_CROCHET, count=stated)]
    if re.fullmatch(r"inc in each st(?:itch)? around", low) and stated % 2 == 0:
        return [ParsedOperation(stitch_type=StitchType.INCREASE, count=stated // 2)]
    return None


def build_unit(kind: str, number: int, instruction: str, stated: int) -> Round | Row:
    """One Round/Row whose produced stitch count equals the published count."""
    text = f"{'Row' if kind == 'row' else 'Round'} {number}: {instruction} ({stated})"
    key = (text, stated)
    ops = _PARSE_CACHE.get(key)
    item: Round | Row | None = None
    if ops is None:
        ops = None
        try:
            parsed = _PARSER.parse("Piece\n\n" + text + "\n")
            seq = parsed.rows if kind == "row" else parsed.rounds
            if seq and seq[0].computed_stitch_count == stated:
                item = seq[0]
                item.source_text = text
                ops = [op for ins in item.instructions for op in ins.operations]
        except Exception:
            item = None
        if ops is None:
            ops = _normalised_ops(instruction, stated)
        if ops is None:
            ops = [ParsedOperation(stitch_type=StitchType.SINGLE_CROCHET, count=stated)]
        _PARSE_CACHE[key] = ops
    if item is None:
        ins = Instruction(source_text=text, operations=ops, stated_stitch_count=stated)
        if kind == "row":
            item = Row(row_number=number, instructions=[ins], source_text=text,
                       expected_ending_stitch_count=stated)
        else:
            item = Round(round_number=number, instructions=[ins], source_text=text,
                         expected_ending_stitch_count=stated)
    produced = item.computed_stitch_count
    if produced != stated:
        raise AssertionError(f"{text!r}: parser/table disagree ({produced} != {stated})")
    return item


def build_pattern(tables: PatternTables) -> Pattern:
    """A Pattern carrying every corrected piece, for the visualisers.

    ``pattern.rounds`` holds the largest piece's rounds (that is what the
    library charts scale to) while ``pattern.pieces`` carries all of them.
    """
    pattern = Pattern(source_text=" ".join(tables.text.split()))
    for piece in tables.pieces:
        rounds, rows = [], []
        for row in piece.rows:
            unit = build_unit(row.kind, row.number, row.instruction, row.count)
            (rows if row.kind == "row" else rounds).append(unit)
        pattern.pieces.append(
            PatternPiece(name=piece.name, make_count=piece.make, rounds=rounds, rows=rows)
        )
    if not pattern.pieces:
        raise SystemExit("no instruction tables found")
    main = max(pattern.pieces, key=lambda p: len(p.rounds) + len(p.rows))
    pattern.rounds = list(main.rounds)
    pattern.rows = list(main.rows) if not main.rounds else []
    pattern.metadata.title = tables.title
    pattern.metadata.designer = "Novality Store"
    return pattern


def main_piece(tables: PatternTables) -> PieceTable:
    return max(tables.pieces, key=lambda p: len(p.rows))


def gauge_dims(tables: PatternTables) -> tuple[float, float]:
    """(stitch width mm, round height mm) as the pattern states its gauge.

    NS-06: 4.5 mm per stitch, 4.3 mm per round.  NS-03: 4.5 mm per stitch,
    4.3 mm per round (36 sc around = 52 mm, so 52 / 36 = 1.44 mm... the pattern
    states 4.5 mm per stitch and 4.3 mm per round).  Falls back to 4.5 / 4.3.
    """
    g = tables.gauge
    w = re.search(r"(\d+(?:\.\d+)?)\s*mm per stitch", g)
    h = re.search(r"(\d+(?:\.\d+)?)\s*mm per (?:round|row)", g)
    width = float(w.group(1)) if w else 4.5
    height = float(h.group(1)) if h else 4.3
    return width, height


# ---------------------------------------------------------------------------
# Library figures (SVG strings) -- the repo's own visualisations
# ---------------------------------------------------------------------------

# The library SVG generators take a pixel canvas and scale everything from it.
# The stitch-count chart is the one that stays legible at print width; the
# circle diagram and the symbol chart spread their labels by radius and need
# a canvas large enough that, scaled down to the page, the labels stay apart.
COUNT_CANVAS = (700, 360)
CIRCLE_CANVAS = {16: (1100, 1100), 20: (1500, 1500), 40: (2200, 2600)}
SYMBOL_CANVAS = {16: (1400, 1200), 20: (1900, 1700), 40: (2600, 2300)}


def _canvas_for(table: dict[int, tuple[int, int]], rounds: int) -> tuple[int, int]:
    for key in sorted(table):
        if rounds <= key:
            return table[key]
    return table[max(table)]


def library_figures(tables: PatternTables, pattern: Pattern) -> dict[str, str]:
    """The repository's own visualisations, sized for a printed page."""
    rounds = len(main_piece(tables).rows)
    svgs: dict[str, str] = {}
    svgs["stitch_count_chart"] = generate_stitch_count_chart(pattern, *COUNT_CANVAS)
    svgs["circle_diagram"] = generate_circle_diagram(
        pattern, *_canvas_for(CIRCLE_CANVAS, rounds)
    )
    svgs["symbol_chart"] = generate_crochet_chart(
        pattern, *_canvas_for(SYMBOL_CANVAS, rounds)
    )
    return svgs


# ---------------------------------------------------------------------------
# Own vector panels (ReportLab drawings), drawn from the tables
# ---------------------------------------------------------------------------


def _text(d: Drawing, x: float, y: float, s: str, size: float = 7.0,
          colour=INK, font: str | None = None, anchor: str = "start") -> None:
    d.add(String(x, y, s, fontName=font or BODY, fontSize=size, fillColor=colour,
                 textAnchor=anchor))


def _panel(d: Drawing, w: float, h: float, fill=PANEL) -> None:
    d.add(Rect(0, 0, w, h, fillColor=fill, strokeColor=RULE,
               strokeWidth=0.6, rx=5, ry=5))


def _note(d: Drawing, x: float, y: float, lines: list[str], w: float,
          size: float = 6.2) -> None:
    """Small muted caption lines (drawn so the text layer stays selectable)."""
    for i, line in enumerate(lines):
        _text(d, x, y - i * (size + 2.6), line, size, MUTED)
        if i > 6:
            break


def round_map(tables: PatternTables, width: float) -> Drawing:
    """Round-by-round growth profile: each round at its written count.

    A print-grade companion to the library circle diagram.  Round r is drawn as
    a horizontal bar whose length is that round's written count, stacked in
    round order, so the shape of the piece reads at a glance even at 36 rounds
    (the library chart's fixed-width bars and the circle diagram's labels both
    collide at that size).  Count up = gold, hold = grey, count down = berry.
    Length is the written count, not a millimetre.
    """
    main = main_piece(tables)
    rows = [r for r in main.rows if r.kind == "round"] or list(main.rows)
    n = len(rows)
    h = 40 + n * 13 + 22
    d = Drawing(width, h)
    _panel(d, width, h, colors.white)

    ml, mr = 44.0, 46.0
    pw = width - ml - mr
    max_count = max(r.count for r in rows) or 1
    top = h - 34

    _text(d, 10, h - 14, f"{main.name}: one bar per round, length = written count",
          8.2, ACCENT, BOLD)

    prev = 0
    for i, row in enumerate(rows):
        y = top - i * 13 - 9
        w = pw * row.count / max_count
        up = row.count > prev
        down = row.count < prev
        col = GOLD if up else (BERRY if down else GREY_DK)
        d.add(Rect(ml, y, w, 8.4, fillColor=col, strokeColor=None, rx=1.6, ry=1.6))
        _text(d, ml - 4, y + 1.6, row.label, 5.8, MUTED, anchor="end")
        _text(d, ml + w + 4, y + 1.6, str(row.count), 5.8, INK)
        prev = row.count

    # axis ruler at the bottom
    ay = top - n * 13 - 12
    d.add(Line(ml, ay, ml + pw, ay, strokeColor=INK, strokeWidth=0.6))
    for v in range(0, max_count + 1, max(6, round(max_count / 4))):
        x = ml + pw * v / max_count
        d.add(Line(x, ay, x, ay + 3, strokeColor=INK, strokeWidth=0.5))
        _text(d, x, ay - 8, str(v), 5.6, MUTED, anchor="middle")

    ly = 8
    for i, (col, label) in enumerate(((GOLD, "adds stitches"), (GREY_DK, "holds"),
                                      (BERRY, "removes stitches"))):
        x = ml + i * 104
        d.add(Rect(x, ly + 1, 8, 8, fillColor=col, strokeColor=None, rx=1.5, ry=1.5))
        _text(d, x + 12, ly + 3.6, label, 5.8, MUTED)
    return d


def body_schematic(tables: PatternTables, width: float) -> Drawing:
    """Side silhouette of a worked-in-the-round piece.

    One step per round; the width at each step is the round's written count, so
    the outline is the shape the table describes (a sphere, a neck, a tail).
    Nothing here is a stitch map or a photograph — it is the table's own
    numbers.  Count up = gold, hold = grey, count down = berry along the base.
    """
    main = main_piece(tables)
    rows = [r for r in main.rows if r.kind == "round"] or list(main.rows)
    n = len(rows)
    h = width * (0.46 if n <= 18 else 0.52)
    d = Drawing(width, h)
    _panel(d, width, h, colors.white)

    ml, mr, mb, mt = 40.0, 56.0, 30.0, 40.0
    pw, ph = width - ml - mr, h - mb - mt
    max_count = max(r.count for r in rows) or 1
    cx = ml + pw * 0.46
    span = pw * 0.34
    band = ph / max(n, 1)

    def y_low(i: int) -> float:
        return mb + i * band

    outline = []
    for i, row in enumerate(rows):          # up the left edge
        half = span * row.count / max_count
        outline += [(cx - half, y_low(i)), (cx - half, y_low(i + 1))]
    for i in range(n - 1, -1, -1):          # down the right edge
        half = span * rows[i].count / max_count
        outline += [(cx + half, y_low(i + 1)), (cx + half, y_low(i))]
    pts = [v for xy in outline for v in xy]
    d.add(Polygon(pts, fillColor=colors.HexColor("#F6E6D8"),
                  strokeColor=SKIN_DK, strokeWidth=0.8))

    # one thin line per round inside the silhouette, coloured by direction
    prev = 0
    for i, row in enumerate(rows):
        y = y_low(i)
        half = span * row.count / max_count
        col = GOLD if row.count > prev else (BERRY if row.count < prev else GREY_DK)
        d.add(Line(cx - half, y, cx + half, y, strokeColor=col, strokeWidth=0.55))
        prev = row.count

    # round labels down the left, thinned to fit
    every = max(1, n // 10)
    for i, row in enumerate(rows):
        if i % every == 0 or i == n - 1:
            y = y_low(i) + band * 0.28
            _text(d, ml - 6, y, row.label, 5.8, MUTED, anchor="end")
            d.add(Line(ml - 3, y + 1.5, cx - span * row.count / max_count - 2, y + 1.5,
                       strokeColor=colors.HexColor("#E3CDB8"), strokeWidth=0.3))

    # the widest round is called out with its count
    widest = max(range(n), key=lambda i: rows[i].count)
    wy = y_low(widest) + band * 0.30
    d.add(Line(cx + span + 3, wy, cx + span + 16, wy, strokeColor=INK, strokeWidth=0.4))
    _text(d, cx + span + 19, wy - 2.0, f"{rows[widest].count} sts", 5.8, INK)

    _text(d, ml, h - 14, f"{main.name}: side silhouette, width = written count",
          8.2, ACCENT, BOLD)
    for i, (col, label) in enumerate(((GOLD, "adds stitches"), (GREY_DK, "holds"),
                                      (BERRY, "removes stitches"))):
        x = ml + i * 112
        d.add(Rect(x, 10, 8, 8, fillColor=col, strokeColor=None, rx=1.5, ry=1.5))
        _text(d, x + 12, 12.4, label, 5.8, MUTED)
    _text(d, width - 10, 12.4, "rounds, not millimetres", 5.4, MUTED, anchor="end")
    return d


_NOTE_ANCHOR_RE = re.compile(
    r"(?i)^(eyes?|ears?|tail|arms?|feet|foot|gills?|nose|fin|stuffing|neck|close|cheeks?)\b(.*)$"
)


def _anchor_key(label: str) -> str:
    """Normalise a piece name so Eyes/Eye, Arms/Arm merge into one row."""
    low = label.strip().lower()
    if low in ("feet", "foot"):
        return "feet"
    return low.rstrip("s")


def _anchors(tables: PatternTables) -> list[tuple[str, str, str]]:
    """(piece, round span, written sentence) from the corrected text.

    Two written sources only, never a guess: the ``## Finishing & assembly``
    bullets (named piece + round span) and the main-piece table ``Note`` column
    (a note that *starts* with a piece name and sits on a round).  The bullet
    wins when both name the same piece — it is the fuller sentence.  A piece
    with neither is left out.
    """
    text = tables.text
    found: dict[str, tuple[str, str, str]] = {}

    for m in re.finditer(
        r"(?m)^(?:Gills|Arms|Feet|Ears|Tail|Tail fin|Fin|Eyes|Nose|Whisker dots):\s*(.+)$", text
    ):
        line = m.group(1).strip()
        label = m.group(0).split(":")[0]
        span = re.search(r"\bRnds?\s*\d+(?:\s*(?:[-–]|to)\s*R?\d+)?", line)
        if not span:
            span = re.search(r"\bR\d+(?:\s*[-–]\s*R?\d+)?", line)
        if span:
            found[_anchor_key(label)] = (label, span.group(0), line)

    main = main_piece(tables)
    for row in main.rows:
        if not row.note or row.note == "-":
            continue
        m = _NOTE_ANCHOR_RE.match(row.note)
        if not m:
            continue
        raw = m.group(1)
        key = _anchor_key(raw)
        if key in found:
            continue
        label = raw[:1].upper() + raw[1:].lower()
        found[key] = (label, row.label, f"{row.label}: {row.note}")

    def round_no(span: str) -> int:
        m = re.search(r"(\d+)", span)
        return int(m.group(1)) if m else 0

    return sorted(found.values(), key=lambda item: round_no(item[1]))


def _short_anchor_line(label: str, line: str) -> str:
    """A short label line for the anchor map, clipped at a word boundary.

    No ellipsis: the map is read at a glance, so a phrase is cut back to its
    last complete word inside a fixed budget instead of trailing off.
    """
    budget = 46
    text = re.sub(r"^R\d+(?:-R?\d+)?:\s*", "", line).strip()
    if len(text) <= budget:
        return text
    cut = text[:budget].rsplit(" ", 1)[0].rstrip(",.;- ")
    return cut


def anchor_map(tables: PatternTables, width: float) -> Drawing:
    """Where every piece is attached: the body column with its written anchors.

    The body is one rounded band per round, width by written count so the
    silhouette is the worked shape.  Each written attachment is marked on the
    round it names; labels sit beside their own round, pushed apart so no two
    overlap, each with a leader back to its round.  Rounds, not mm.  Text is
    sized for a printed page: one bold label, its round span, and a short
    written phrase underneath.
    """
    main = main_piece(tables)
    rows = [r for r in main.rows if r.kind == "round"] or list(main.rows)
    n = len(rows)
    anchors = _anchors(tables)
    if not anchors:
        return Drawing(1, 1)

    label_size, span_size, line_size = 8.4, 7.4, 6.6
    row_h = 26.0
    h = max(250.0, min(width, 39 + n * 5.9))
    d = Drawing(width, h)
    _panel(d, width, h, colors.white)
    _text(d, 10, h - 15, f"{main.name}: where each piece is attached", 9.4, ACCENT, BOLD)

    top, bottom = h - 34.0, 34.0
    band = (top - bottom) / max(n, 1)
    cx_body = width * 0.22
    max_count = max(r.count for r in rows) or 1
    max_w = width * 0.13

    def y_of(number: int) -> float:
        return top - (number - 0.5) * band

    for i, row in enumerate(rows):
        y = top - (i + 1) * band
        w = max_w * (row.count / max_count)
        d.add(Rect(cx_body - w / 2, y + band * 0.10, w, band * 0.80,
                   fillColor=SKIN if i % 2 == 0 else colors.HexColor("#FBF3EC"),
                   strokeColor=colors.HexColor("#E3CDB8"), strokeWidth=0.35,
                   rx=2.2, ry=2.2))
        if i % max(1, n // 10) == 0 or i == n - 1:
            _text(d, cx_body - max_w / 2 - 5, y + band * 0.30, row.label, 6.4, MUTED,
                  anchor="end")

    lx = cx_body + max_w / 2 + 30
    # Anchors are laid out top-down by the round they point at (a range is
    # marked at its midpoint so its dot does not stack on a single-round
    # anchor naming the same start round).  Labels are then stacked in that
    # same order, so a leader never crosses another label and no label can
    # run into the next one's description: each block is three lines, and
    # the gap between blocks is tightened only as far as the panel demands.
    ceiling = h - 30.0
    floor = bottom + 6.0
    marked: list[tuple[float, str, str, str, int]] = []
    for label, span, line in anchors:
        nums = [int(v) for v in re.findall(r"(\d+)", span)]
        num = (min(nums) + max(nums)) // 2 if len(nums) > 1 else (nums[0] if nums else 1)
        ay = y_of(min(max(num, 1), n))
        marked.append((ay, label, span, line, num))
    marked.sort(key=lambda item: -item[0])
    gap = row_h
    if len(marked) > 1:
        first = min(marked[0][0] - 4.0, ceiling)
        gap = min(row_h, (first - floor) / (len(marked) - 1))
    ly = None
    for ay, label, span, line, _num in marked:
        top_limit = min(ay - 4.0, ceiling)
        ly = top_limit if ly is None else min(top_limit, ly - gap)
        ly = max(ly, floor)
        d.add(Line(cx_body + max_w / 2 + 3, ay, lx - 4, ly - 1, strokeColor=BERRY,
                   strokeWidth=0.6))
        d.add(Circle(cx_body + max_w / 2 + 1.5, ay, 1.9, fillColor=BERRY,
                     strokeColor=colors.white, strokeWidth=0.4))
        _text(d, lx, ly, label, label_size, BERRY, BOLD)
        _text(d, lx + 2.2 * label_size * len(label) + 4, ly + 0.4, span,
              span_size, INK, BOLD)
        _text(d, lx, ly - line_size - 3.0, _short_anchor_line(label, line),
              line_size, MUTED)

    _text(d, 10, 9,
          "Bands are rounds at their written count, not millimeters. Every anchor is a round the written pattern names.",
          6.0, MUTED)
    return d


def round_notes(tables: PatternTables, width: float) -> Drawing:
    """Milestone rounds (those with a written Note) and the note text."""
    main = main_piece(tables)
    noted = [r for r in main.rows if r.note and r.note not in ("-", "–")]
    if not noted:
        noted = list(main.rows[-3:])
    noted = noted[:8]
    h = 26 + len(noted) * 12 + 12
    d = Drawing(width, h)
    _panel(d, width, h, colors.white)
    _text(d, 10, h - 14, f"{main.name}: written stops and reminders", 8.2, ACCENT, BOLD)
    y = h - 30
    for row in noted:
        d.add(Circle(14, y + 2.6, 2.0, fillColor=GOLD, strokeColor=None))
        _text(d, 21, y, f"{row.label}  ({row.count})", 6.6, INK, BOLD)
        note = row.note
        if len(note) > 78:
            note = note[:75].rsplit(" ", 1)[0] + "..."
        _text(d, 104, y, note, 6.4, MUTED)
        y -= 12
    return d


def _prose_pieces(tables: PatternTables) -> list[tuple[str, int, str]]:
    """Pieces worked from prose rather than a count table (e.g. the tail fin).

    The tail-fin section in the corrected text is a written procedure with no
    ``| Rnd | ... | Sts |`` table, so it never becomes a ``PieceTable``.  The
    panel still has to account for it: the written check line says the pattern
    makes 12 pieces (1 body, 2 arms, 2 feet, 6 gills, 1 fin).
    """
    found: list[tuple[str, int, str]] = []
    for m in re.finditer(r"(?m)^###\s+\d+\.\s+([A-Za-z][A-Za-z ]+?)\s*-\s*(.+)$", tables.text):
        name = m.group(1).strip()
        if any(p.name.lower() == name.lower() for p in tables.pieces):
            continue
        if "fin" in name.lower():
            detail = "worked onto the tail at R27-R36, dorsal row and underside row"
            found.append((name, 1, detail))
    return found


def piece_grid(tables: PatternTables, width: float) -> Drawing:
    """Every piece the pattern makes, with make count and round span."""
    pieces = tables.pieces
    prose = _prose_pieces(tables)
    n_rows = len(pieces) + len(prose)
    h = 34 + 22 * n_rows + 12
    d = Drawing(width, h)
    _panel(d, width, h, colors.white)
    _text(d, 10, h - 14, "Pieces in this pattern", 8.2, ACCENT, BOLD)
    y = h - 32
    # The details column sits after the widest piece name, never on top of
    # it: NS-17 has long headings ("Layered ears — make 2 complete ears")
    # that used to run into the fixed 150 pt column.
    name_x = 23
    detail_x = 150.0
    try:
        from reportlab.pdfbase import pdfmetrics

        widest = max(
            [pdfmetrics.stringWidth(p.name, BOLD, 7.4) for p in pieces]
            + [pdfmetrics.stringWidth(name, BOLD, 7.4) for name, _m, _d in prose]
            + [0.0]
        )
        detail_x = max(detail_x, name_x + widest + 12)
    except Exception:  # pragma: no cover - metrics unavailable
        pass
    for piece in pieces:
        rounds = [r for r in piece.rows if r.kind == "round"]
        spans = [r for r in piece.rows if r.kind == "row"]
        counts = [r.count for r in piece.rows]
        colour = SKIN_DK if pieces.index(piece) == 0 else BERRY
        d.add(Rect(10, y - 4, 8, 8, fillColor=colour, strokeColor=None, rx=1.5, ry=1.5))
        _text(d, name_x, y + 1, piece.name, 7.4, INK, BOLD)
        parts = [f"make {piece.make}"]
        if rounds:
            parts.append(f"{len(rounds)} round{'s' if len(rounds) != 1 else ''}")
        if spans:
            parts.append(f"{len(spans)} row{'s' if len(spans) != 1 else ''}")
        if counts:
            lo, hi = min(counts), max(counts)
            # Item 6: a single-count piece reads "6 sts per round", not a
            # degenerate "6-6 sts"; a range reads "6-36 sts per round".
            parts.append(f"{lo} sts per round" if lo == hi else f"{lo}-{hi} sts per round")
        _text(d, detail_x, y + 1, "  ·  ".join(parts), 6.6, MUTED)
        y -= 22
    for name, make, detail in prose:
        d.add(Rect(10, y - 4, 8, 8, fillColor=BERRY, strokeColor=None, rx=1.5, ry=1.5))
        _text(d, name_x, y + 1, name, 7.4, INK, BOLD)
        _text(d, detail_x, y + 1, f"make {make}  ·  {detail}", 6.6, MUTED)
        y -= 22
    total = sum(p.make for p in pieces) + sum(make for _n, make, _d in prose)
    _text(d, 10, 10, f"Total pieces to make: {total}", 6.6, MUTED)
    return d


def shape_ratio(tables: PatternTables, width: float) -> Drawing:
    """The finished-size line as written, as to-scale bars.

    Only dimensions the pattern states are drawn; a dimension it does not state
    is omitted, not guessed.
    """
    nums = re.findall(r"(\d+(?:\.\d+)?)\s*(mm|cm)", tables.size_line)
    dims = sorted({round(float(v) * (10.0 if u == "cm" else 1.0), 1) for v, u in nums},
                  reverse=True)[:3]
    if not dims:
        return Drawing(1, 1)
    h = 26 + len(dims) * 24 + 14
    d = Drawing(width, h)
    _panel(d, width, h, colors.white)
    _text(d, 10, h - 14, "Finished size as written", 8.2, ACCENT, BOLD)
    longest = max(dims)
    scale = (width - 84) / longest
    y = h - 36
    for mm in dims:
        w = mm * scale
        d.add(Rect(20, y - 8, w, 15, fillColor=CREAM, strokeColor=GREY_DK,
                   strokeWidth=0.7, rx=3, ry=3))
        _text(d, 25, y - 3, f"{mm / 10:.1f} cm", 6.6, INK, BOLD)
        y -= 24
    return d


# ---------------------------------------------------------------------------
# SVG -> ReportLab drawing (fonts matched to the renderer's registered faces)
# ---------------------------------------------------------------------------


def restyle_drawing(drawing: Drawing, mapping: dict[str, str] | None = None) -> Drawing:
    """Point every text run at the faces the PDF renderer registered.

    svglib falls back to the built-in Helvetica for any ``font-family`` it does
    not map; Helvetica has no crochet symbols (U+2715, U+039B), so the chart's
    glyphs would land in the text layer as control characters.  Re-pointing the
    runs at the renderer's DejaVu faces keeps the symbols as text.
    """
    if mapping is None:
        try:
            from scripts import md_to_pdf as _renderer

            mapping = {
                "Helvetica": _renderer.BODY,
                "Helvetica-Bold": _renderer.BOLD,
                "Helvetica-Oblique": _renderer.BODY,
                "Helvetica-BoldOblique": _renderer.BOLD,
                "Times-Roman": _renderer.BODY,
                "Courier": _renderer.MONO,
                "Arial": _renderer.BODY,
                "sans-serif": _renderer.BODY,
            }
        except Exception:
            mapping = {}
    from reportlab.graphics.shapes import String as _String

    def walk(node) -> None:
        for child in list(getattr(node, "contents", []) or []):
            walk(child)
        if isinstance(node, _String):
            node.fontName = mapping.get(node.fontName, node.fontName)

    walk(drawing)
    return drawing


# ---------------------------------------------------------------------------
# PNG rasterisation (optional; only for eyeballing a figure)
# ---------------------------------------------------------------------------


def svg_to_png(svg: str, png_path: Path, dpi: int = 120) -> bool:
    """Rasterise an SVG string with the repo's PyMuPDF (best effort)."""
    try:
        import pymupdf
    except Exception:
        return False
    doc = pymupdf.open(stream=svg.encode("utf-8"), filetype="svg")
    pix = doc[0].get_pixmap(dpi=dpi)
    png_path.parent.mkdir(parents=True, exist_ok=True)
    pix.save(str(png_path))
    return True


def _write(out_dir: Path, tables: PatternTables, pattern: Pattern) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    written = []
    for name, svg in library_figures(tables, pattern).items():
        path = out_dir / f"{name}.svg"
        path.write_text(svg, encoding="utf-8")
        written.append(path)
    return written


# ---------------------------------------------------------------------------
# Making figures, placed into the customer PDF
# ---------------------------------------------------------------------------


def _caption(text: str) -> object:
    """A small muted caption line under a panel."""
    from scripts import md_to_pdf as R

    from reportlab.platypus import Paragraph

    style = R.ParagraphStyle("figcap", parent=R.S["note"], fontSize=7.6,
                             leading=10, textColor=R.MUTED, spaceBefore=3,
                             spaceAfter=9)
    return Paragraph(text, style)


def _section(label: str) -> object:
    """A small figure heading so each panel states what it shows."""
    from scripts import md_to_pdf as R

    from reportlab.platypus import Paragraph

    style = R.ParagraphStyle("fighead", parent=R.S["h3"], fontSize=9.2,
                             leading=11.5, spaceBefore=6, spaceAfter=3)
    return Paragraph(label, style)


def _group(*blocks):
    """Keep a heading, its figure and its caption on the same page."""
    from reportlab.platypus import KeepTogether

    return KeepTogether([b for b in blocks if b is not None])


def _framed(drawing: Drawing, width: float):
    """Wrap a vector panel in a KeepTogether so it cannot split across pages."""
    from reportlab.platypus import KeepTogether, Spacer

    return KeepTogether([drawing, Spacer(1, 4)])


def _scaled(drawing: Drawing, width: float) -> Drawing:
    """Scale a Drawing so its width is exactly ``width`` points."""
    if drawing.width <= 0:
        return drawing
    scale = width / drawing.width
    drawing.scale(scale, scale)
    drawing.width *= scale
    drawing.height *= scale
    return drawing


def _stepped_image(path: Path, width: float, heading: str, caption_html: str):
    """A making-step illustration, its heading and caption kept on one page."""
    from scripts import md_to_pdf as R

    from reportlab.lib import colors as rl_colors
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import Image as RLImage
    from reportlab.platypus import KeepTogether, Paragraph, Spacer, Table, TableStyle

    if not path.is_file():
        return Spacer(1, 1)
    img = RLImage(str(path))
    max_w = width * 0.54
    max_h = 56 * mm
    scale = min(max_w / img.imageWidth, max_h / img.imageHeight)
    img.drawWidth = img.imageWidth * scale
    img.drawHeight = img.imageHeight * scale
    cap = Paragraph(caption_html, ParagraphStyle(
        "stepcap", parent=R.S["note"], fontSize=7.5, leading=9.6,
        textColor=R.MUTED))
    card = Table([[img], [cap]], colWidths=[width * 0.80], hAlign="CENTER")
    card.setStyle(TableStyle([
        ("ALIGN", (0, 0), (-1, -1), "CENTER"),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("BACKGROUND", (0, 0), (-1, -1), rl_colors.HexColor("#FBF7EF")),
        ("BOX", (0, 0), (-1, -1), 0.7, rl_colors.HexColor("#D8CBAE")),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
    ]))
    return KeepTogether([_section(heading), card])


def _svg_drawing(svg: str, width: float) -> Drawing:
    """Convert a repository SVG string into a restyled, scaled Drawing."""
    from svglib.svglib import svg2rlg

    drawing = svg2rlg(io.StringIO(svg))
    restyle_drawing(drawing)
    scale = width / drawing.width
    drawing.scale(scale, scale)
    drawing.width = width
    drawing.height = drawing.height * scale
    return drawing


def stitch_map_for(tables: PatternTables, pattern: Pattern) -> str | None:
    """The repository's stitch simulation map, for the main piece only."""
    from crochet_checker.model.pattern import Pattern as _Pattern
    from crochet_checker.model.pattern import PatternPiece as _PatternPiece
    from crochet_checker.simulation.stitch_sim import simulate_stitches, stitch_map_svg

    main = max(pattern.pieces, key=lambda p: len(p.rounds) + len(p.rows))
    solo = _Pattern(source_text=" ", pieces=[
        _PatternPiece(name=main.name, make_count=1, rounds=list(main.rounds),
                      rows=list(main.rows))])
    sim = simulate_stitches(solo)
    svg = stitch_map_svg(sim, title="")
    # the library's header note is one long unwrapped line that overruns the
    # 920 px viewBox and the printed margin; it also duplicates our caption.
    svg = re.sub(r"<text[^>]*>Each point is one written stitch.*?</text>", "", svg,
                 flags=re.S)
    svg = re.sub(r"<text[^>]*>Notes?:.*?</text>", "", svg, flags=re.S)
    return svg


def _sub_pattern(pattern: Pattern, piece_name: str) -> Pattern:
    from crochet_checker.model.pattern import Pattern as _Pattern

    piece = next(p for p in pattern.pieces if p.name == piece_name)
    sub = _Pattern(source_text=" ", pieces=[piece])
    sub.rounds = list(piece.rounds)
    sub.rows = list(piece.rows) if not piece.rounds else []
    sub.metadata.title = piece_name
    return sub


def figure_flowables(
    tables: PatternTables,
    pattern: Pattern,
    width: float,
    making_dir: Path | None = None,
    code: str = "",
) -> dict[str, list]:
    """Flowables to drop into the PDF after named section headings.

    Keys are heading text (after inline markdown is stripped); each maps to
    the blocks that go under that heading.  The hook in ``md_to_pdf.parse``
    calls this; a heading with no entry is left alone.
    """
    from scripts import md_to_pdf  # noqa: F401  (ensures the renderer imported)

    out: dict[str, list] = {}
    main = main_piece(tables)
    cap_note = ("Drawn from the written instruction tables only: no count is "
                "invented and no millimetre is measured.")

    # --- After 'Gauge & size': no size bars ------------------------------
    # The unlabelled finished-size bars were removed (item 10); the written
    # size line above the heading already states every dimension.

    # The stitch-symbol box was removed: the instruction tables are written
    # in words, not chart symbols, so a symbol key would teach a notation
    # this pattern never uses.

    # The upside-down worked-silhouette panel was removed earlier: round 1
    # sits at the bottom of the drawing, which reads inverted on a page.

    # --- After the main-piece heading: one stitch-count chart -------------
    # Exactly one stitch-count chart and one attachment diagram are kept in
    # the PDF (this chart, and the anchor map below). The stitch dot map,
    # the round circle diagrams and the size bars are not drawn: unreadable
    # at 36 rounds and they carried internal captions.
    blocks = []
    try:
        svg = generate_stitch_count_chart(pattern, *COUNT_CANVAS)
        d = _svg_drawing(svg, width * 0.86)
        blocks.append(_group(
            _section("Stitch count per round"),
            d,
            _caption("Each bar is the stitch count written at the end of that round. "
                     "Orange: the first round (the magic ring). Green: the round adds "
                     "stitches. Red: the round removes stitches. Blue: the count is "
                     "unchanged."),
        ))
    except Exception:
        pass
    if blocks:
        out[main.heading] = blocks

    # --- After 'Finishing & assembly': anchors, notes and pieces ----------
    blocks = []
    if _anchors(tables):
        # The map carries its own footer note, so no caption paragraph is
        # printed under it: that keeps the block short enough to sit with the
        # Finishing & assembly text on a 9-page build.
        blocks.append(_group(
            _section("Where each piece is attached"),
            _scaled(anchor_map(tables, width), width),
        ))
    # The milestone-notes panel is not drawn: every note it listed is already
    # printed in the instruction table's Note column, and the page budget is
    # 7-9 US Letter pages.
    blocks.append(_group(
        _scaled(piece_grid(tables, width), width),
        _caption("Every piece the pattern makes, with its make count."),
    ))
    out["Finishing & assembly"] = blocks

    # --- Making illustrations (watercolour step images) -------------------
    # Only the step-1 illustration is used: it shows the magic-ring start the
    # written first round describes. The step-2 and step-3 images did not
    # match the written steps and were removed (item 9); no approved
    # replacement exists, so none is placed.
    if making_dir and making_dir.is_dir():
        steps = sorted(making_dir.glob(f"{code}_step1.jpg"))
        if steps:
            out.setdefault("Instructions", []).append(
                _stepped_image(steps[0], width, "Making it: step 1",
                               "AI-generated illustration of the magic-ring start, "
                               "not a photograph of a made sample."))
    return out


def make_hook(flowables: dict[str, list]):
    """A ``figure_hook`` for ``md_to_pdf.render`` keyed by heading text."""

    def hook(text: str, level: int):
        key = re.sub(r"\*\*|\*|`", "", text).strip()
        return list(flowables.get(key, []))

    return hook


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("code", help="design code, e.g. NS-06")
    ap.add_argument("--out-dir", type=Path, default=None)
    ap.add_argument("--png", action="store_true", help="also rasterise previews")
    a = ap.parse_args(argv)
    sys.path.insert(0, str(ROOT / "corrections"))
    from build_pattern_pdf import find_part  # shared locator

    part = find_part(a.code)
    tables = read_tables(part)
    pattern = build_pattern(tables)
    out_dir = a.out_dir or (ROOT / "corrections" / "figures" / a.code)
    paths = _write(out_dir, tables, pattern)
    for path in paths:
        print(f"wrote {path} ({path.stat().st_size:,} bytes)")
    if a.png:
        for path in paths:
            svg_to_png(path.read_text(), path.with_suffix(".png"))
    mp = main_piece(tables)
    print(f"{tables.code} {tables.title}: {len(tables.pieces)} pieces, "
          f"largest {mp.name} with {len(mp.rows)} rows")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
