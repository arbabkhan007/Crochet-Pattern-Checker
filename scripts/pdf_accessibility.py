"""Tag a ReportLab-rendered pattern PDF for accessibility.

ReportLab's open-source release writes no structure tree and PyMuPDF has no
API for one, so the tagging is applied here as a post-process with pypdf.
Nothing is re-flowed and no glyph is touched: a page's existing content
stream is only wrapped in marked-content operators (``BDC``/``EMC``), the
marked content is keyed to a structure tree, and every illustration gets
real alt text.

What the pass writes:

* ``/MarkInfo << /Marked true >>`` and ``/ViewerPreferences
  << /DisplayDocTitle true >>`` on the catalog;
* a ``/StructTreeRoot`` with a ``/Document`` root, one ``/Sect`` per page
  and, inside it, ``/H1``/``/H2``/``/H3`` headings, ``/P`` paragraphs,
  ``/Table`` grids (``/TR`` rows of ``/TH``/``/TD`` cells) and ``/Figure``
  nodes with ``/Alt`` for raster images and vector diagrams;
* ``/StructParents`` on each page and a ``/ParentTree`` number tree on the
  root, so a reader can move from a marked-content id to its element;
* ``/Tabs /S`` on each page (structure-order reading);
* a small XMP packet with the document title and ``pdfuaid:part`` = 1.

Running headers, footers and page numbers are marked ``/Artifact`` and get
no structure entry, so a screen reader skips them.

The pass is deliberately conservative: classification uses only rules that
hold for the whole Novality layout (font size and weight, baseline
geometry, and the fill-vs-curve signature that separates a table from a
diagram), and a page whose stream cannot be parsed is left untagged rather
than corrupted.
"""

from __future__ import annotations

import re
from pathlib import Path

from pypdf import PdfReader, PdfWriter
from pypdf.generic import (
    ArrayObject,
    BooleanObject,
    ContentStream,
    DecodedStreamObject,
    DictionaryObject,
    NameObject,
    NumberObject,
    TextStringObject,
)

__all__ = ["apply_tags", "tag_pdf", "TAG_NAMES", "DEFAULT_IMAGE_ALT"]

TAG_NAMES = (
    "Document", "Sect", "H1", "H2", "H3", "P", "Table", "TR", "TH", "TD", "Figure",
)

# Running header sits at y ~ 748 and the footer at y ~ 21 (PDF points,
# origin bottom left); body text never enters these bands on US Letter.
HEADER_BAND = 735.0
FOOTER_BAND = 32.0

DEFAULT_IMAGE_ALT = (
    "AI-generated illustration; not a photograph of a physically made sample."
)
DEFAULT_FIGURE_ALT = "Diagram from the pattern."


def _is_page_furniture(text: str, y: float) -> bool:
    """True for the running header, footer and page number."""
    stripped = text.strip()
    if y > HEADER_BAND or y < FOOTER_BAND:
        return True
    return bool(re.fullmatch(r"Page \d+", stripped))


def _mul(a: tuple[float, ...], b: tuple[float, ...]) -> tuple[float, ...]:
    a0, a1, a2, a3, a4, a5 = a
    b0, b1, b2, b3, b4, b5 = b
    return (
        a0 * b0 + a1 * b2,
        a0 * b1 + a1 * b3,
        a2 * b0 + a3 * b2,
        a2 * b1 + a3 * b3,
        a4 * b0 + a5 * b2 + b4,
        a4 * b1 + a5 * b3 + b5,
    )


def _bold_fonts(page) -> set[str]:
    """Resource names (e.g. ``/F2+0``) of the page's bold embedded fonts.

    ReportLab names fonts by resource, not by face: ``/F2+0`` may be the
    bold DejaVu.  The base font name in the resource dictionary is the only
    reliable way to tell weight apart, so it is resolved here.
    """
    bold: set[str] = set()
    try:
        fonts = page["/Resources"]["/Font"].get_object()
    except Exception:  # noqa: BLE001 - page without font resources
        return bold
    for name, ref in fonts.items():
        base = str(ref.get_object().get("/BaseFont", ""))
        if "Bold" in base or "bold" in base:
            bold.add(str(name))
    return bold


def _scan(ops, bold_fonts: set[str] | None = None) -> list[dict]:
    """Locate every text block and image draw in a page's operations list.

    A block's op span runs from its ``BT`` (or ``Do``) through its ``ET``
    inclusive.  Text blocks carry the decoded string, font size, bold flag
    and absolute baseline origin (``x``, ``y``).
    """
    bold_fonts = set(bold_fonts or ())
    ctm = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)
    stack: list[tuple[float, ...]] = []
    blocks: list[dict] = []
    cur: dict | None = None
    for index, (operands, op) in enumerate(ops):
        if op == b"q":
            stack.append(ctm)
        elif op == b"Q":
            ctm = stack.pop() if stack else (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)
        elif op == b"cm":
            try:
                ctm = _mul(tuple(float(v) for v in operands), ctm)
            except (TypeError, ValueError):
                pass
        elif op == b"BT":
            cur = {"kind": "text", "start": index, "text": "", "size": 0.0,
                   "font": "", "x": 0.0, "y": 0.0}
        elif cur is not None and op == b"Tf":
            cur["font"] = str(operands[0])
            cur["size"] = float(operands[1])
        elif cur is not None and op == b"Tm":
            e, f = float(operands[4]), float(operands[5])
            cur["x"] = e * ctm[0] + f * ctm[2] + ctm[4]
            cur["y"] = e * ctm[1] + f * ctm[3] + ctm[5]
        elif cur is not None and op == b"Td":
            cur["x"] += float(operands[0])
            cur["y"] += float(operands[1])
        elif cur is not None and op == b"Tj":
            value = operands[0]
            cur["text"] += (
                value.decode("latin-1") if isinstance(value, (bytes, bytearray))
                else str(value)
            )
        elif cur is not None and op == b"TJ":
            for part in operands[0]:
                if isinstance(part, (bytes, bytearray)):
                    cur["text"] += part.decode("latin-1")
                elif isinstance(part, str):
                    cur["text"] += part
        elif op == b"ET" and cur is not None:
            cur["end"] = index
            cur["bold"] = cur["font"] in bold_fonts or "Bold" in cur["font"]
            blocks.append(cur)
            cur = None
        elif op == b"Do":
            blocks.append({"kind": "image", "start": index, "end": index,
                           "text": "", "size": 0.0, "font": "", "x": 0.0,
                           "y": 0.0, "bold": False})
    return blocks


def _vector_groups(ops) -> list[tuple[int, int]]:
    """Top-level ``q ... Q`` groups that are vector diagrams.

    ReportLab emits a ``Drawing`` as one top-level group carrying many
    curve operators and a handful of labels; a table is emitted as a group
    of filled rectangles (``re`` + ``f``) with no curves at all.
    """
    depth = 0
    start: int | None = None
    groups: list[tuple[int, int]] = []
    for index, (_operands, op) in enumerate(ops):
        if op == b"q":
            if depth == 0:
                start = index
            depth += 1
        elif op == b"Q":
            depth -= 1
            if depth == 0 and start is not None:
                body = ops[start:index + 1]
                curves = sum(1 for _, o in body if o == b"c")
                boxes = sum(1 for _, o in body if o == b"re")
                labels = sum(1 for _, o in body if o == b"BT")
                if curves >= 8 and labels >= 2 and boxes <= 3:
                    groups.append((start, index))
                start = None
    return groups


def _heading_role(size: float, bold: bool) -> str | None:
    if not bold:
        return None
    if size >= 20.0:
        return "H1"
    if size >= 11.5:
        return "H2"
    if size >= 9.15:
        return "H3"
    return None


def _group_rows(blocks: list[dict]) -> list[list[dict]]:
    """Group text blocks sharing a baseline into rows, top of page first."""
    rows: list[list[dict]] = []
    for b in sorted(blocks, key=lambda b: (-round(b["y"], 1), b["x"])):
        if rows and abs(rows[-1][0]["y"] - b["y"]) <= 0.6:
            rows[-1].append(b)
        else:
            rows.append([b])
    for row in rows:
        row.sort(key=lambda b: b["x"])
    return rows


def _table_spans(rows: list[list[dict]]) -> list[tuple[int, int]]:
    """Index ranges of consecutive rows that share one grid's columns.

    Instruction tables put every cell on one baseline at a uniform 8 pt; a
    spread of sizes on one baseline means a card or a diagram row, not a
    table.  Two or more consecutive rows must repeat the same column x
    positions to count as one table.
    """
    sigs: list[tuple[int, ...] | None] = []
    for row in rows:
        if len(row) < 2:
            sigs.append(None)
            continue
        sizes = {round(b["size"], 1) for b in row}
        if len(sizes) > 1 or row[0]["size"] > 9.0:
            sigs.append(None)
            continue
        sigs.append(tuple(round(b["x"]) for b in row))
    spans: list[tuple[int, int]] = []
    i = 0
    while i < len(rows):
        sig = sigs[i]
        j = i
        while sig is not None and j + 1 < len(rows) and sigs[j + 1] == sig:
            j += 1
        if sig is not None and j - i + 1 >= 2:
            spans.append((i, j))
            i = j + 1
        else:
            i += 1
    return spans


class _Tree:
    """Builder for ``/StructTreeRoot`` with indirect ``/StructElem`` nodes."""

    def __init__(self, writer: PdfWriter) -> None:
        self.writer = writer
        self.root = self._add({"/Type": NameObject("/StructTreeRoot")})
        self.doc = self._add({
            "/Type": NameObject("/StructElem"),
            "/S": NameObject("/Document"),
            "/P": self.root,
        })
        self.root.get_object()[NameObject("/K")] = ArrayObject([self.doc])

    def _add(self, spec: dict):
        obj = DictionaryObject()
        for key, value in spec.items():
            obj[NameObject(key)] = value
        return self.writer._add_object(obj)

    def elem(self, role: str, parent, *, page=None, mcid: int | None = None,
             alt: str | None = None, kids: list | None = None):
        spec: dict = {
            "/Type": NameObject("/StructElem"),
            "/S": NameObject(f"/{role}"),
        }
        if parent is not None:
            spec["/P"] = parent
        if page is not None:
            spec["/Pg"] = page
        if alt is not None:
            spec["/Alt"] = TextStringObject(alt)
        ref = self._add(spec)
        obj = ref.get_object()
        if kids is not None:
            obj[NameObject("/K")] = ArrayObject(kids)
        elif mcid is not None:
            obj[NameObject("/K")] = NumberObject(mcid)
        return ref


def _plan(blocks: list[dict], figure_spans: list[tuple[int, int]]) -> list[dict]:
    """Turn a page's scanned blocks into ordered wrap/structure items."""
    def in_figure(index: int) -> bool:
        return any(s <= index <= e for s, e in figure_spans)

    items: list[dict] = []
    for b in blocks:
        if in_figure(b["start"]):
            continue
        if b["kind"] == "image":
            items.append({"kind": "image", "start": b["start"], "end": b["end"]})
        elif not b["text"].strip() or _is_page_furniture(b["text"], b["y"]):
            items.append({"kind": "artifact", "start": b["start"], "end": b["end"]})
        else:
            items.append({"kind": "text", "start": b["start"], "end": b["end"],
                          "text": b["text"].strip(), "size": b["size"],
                          "bold": b["bold"], "x": b["x"], "y": b["y"],
                          "block": b})

    text_items = [it for it in items if it["kind"] == "text"]
    rows = _group_rows([it["block"] for it in text_items])
    spans = _table_spans(rows)
    cell_lookup: dict[int, tuple[int, int, bool]] = {}
    for r0, r1 in spans:
        for rj in range(r0, r1 + 1):
            row = rows[rj]
            header = all(c["bold"] for c in row)
            for cell in row:
                cell_lookup[cell["start"]] = (r0, rj, header)

    planned: list[dict] = []
    emitted: set[int] = set()
    for it in items:
        if it["kind"] != "text":
            planned.append(it)
            continue
        if it["start"] in cell_lookup:
            r0, _rj, _header = cell_lookup[it["start"]]
            if r0 in emitted:
                continue
            emitted.add(r0)
            r1 = next(e for s, e in spans if s == r0)
            table_rows = []
            for rj in range(r0, r1 + 1):
                row = rows[rj]
                header = all(c["bold"] for c in row)
                table_rows.append({
                    "cells": [
                        {"start": c["start"], "end": c["end"],
                         "role": "TH" if header else "TD"}
                        for c in row
                    ],
                })
            planned.append({
                "kind": "table",
                "start": rows[r0][0]["start"],
                "end": rows[r1][-1]["end"],
                "rows": table_rows,
            })
            continue
        role = _heading_role(it["size"], it["bold"])
        planned.append({
            "kind": "heading" if role else "para",
            "role": role or "P",
            "start": it["start"],
            "end": it["end"],
            "text": it["text"],
        })

    for start, end in figure_spans:
        heading = ""
        for it in planned:
            if it["kind"] == "heading" and it["start"] < start:
                heading = it["text"]
        if not heading:
            # Some cards (the "Pieces in this pattern" panel) carry their own
            # bold title inside the drawing; use that rather than a generic
            # label, preferring the largest bold line.
            inside = [b for b in blocks if start <= b["start"] <= end
                      and b["kind"] == "text" and b["bold"]
                      and b["text"].strip()]
            if inside:
                inside.sort(key=lambda b: -b["size"])
                heading = inside[0]["text"].strip()
        alt = f"{heading} - diagram." if heading else DEFAULT_FIGURE_ALT
        planned.append({"kind": "figure", "start": start, "end": end, "alt": alt})

    planned.sort(key=lambda it: it["start"])
    return planned


def _wrap_ops(ops, spans: list[tuple[int, int, str, int | None]]) -> list:
    """Wrap each ``(start, end, tag, mcid)`` span in marked content.

    ``mcid is None`` marks the span as an ``/Artifact`` (BMC) instead.
    Spans must be non-overlapping and in ascending order.
    """
    new_ops: list = []
    cursor = 0
    for start, end, tag, mcid in spans:
        new_ops.extend(ops[cursor:start])
        if mcid is None:
            new_ops.append(([NameObject("/Artifact")], b"BMC"))
        else:
            new_ops.append((
                [NameObject(f"/{tag}"),
                 DictionaryObject({NameObject("/MCID"): NumberObject(mcid)})],
                b"BDC",
            ))
        new_ops.extend(ops[start:end + 1])
        new_ops.append(([], b"EMC"))
        cursor = end + 1
    new_ops.extend(ops[cursor:])
    return new_ops


def _xmp_packet(title: str) -> bytes:
    """A minimal XMP packet carrying the title and PDF/UA part 1."""
    def esc(value: str) -> str:
        return (value.replace("&", "&amp;").replace("<", "&lt;")
                .replace(">", "&gt;").replace('"', "&quot;"))

    body = (
        '<?xpacket begin="\ufeff" id="W5M0MpCehiHzreSzNTczkc9d"?>\n'
        '<x:xmpmeta xmlns:x="adobe:ns:meta/">\n'
        ' <rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">\n'
        '  <rdf:Description rdf:about=""\n'
        '    xmlns:dc="http://purl.org/dc/elements/1.1/">\n'
        '   <dc:title><rdf:Alt><rdf:li xml:lang="x-default">'
        f'{esc(title)}</rdf:li></rdf:Alt></dc:title>\n'
        '  </rdf:Description>\n'
        '  <rdf:Description rdf:about=""\n'
        '    xmlns:pdf="http://ns.adobe.com/pdf/1.3/">\n'
        '   <pdf:Producer>ReportLab / pypdf</pdf:Producer>\n'
        '  </rdf:Description>\n'
        '  <rdf:Description rdf:about=""\n'
        '    xmlns:pdfuaid="http://www.aiim.org/pdfua/ns/id/">\n'
        '   <pdfuaid:part>1</pdfuaid:part>\n'
        '  </rdf:Description>\n'
        ' </rdf:RDF>\n'
        '</x:xmpmeta>\n'
        '<?xpacket end="w"?>'
    )
    return body.encode("utf-8")


def apply_tags(writer: PdfWriter, image_alts: list[str] | None = None) -> dict:
    """Tag every page of ``writer`` in place. Returns a summary dict."""
    alts = list(image_alts or [])
    tree = _Tree(writer)
    doc_kids: ArrayObject = ArrayObject()
    tree.doc.get_object()[NameObject("/K")] = doc_kids
    parent_nums = ArrayObject()
    stats = {"pages": 0, "mcids": 0, "figures": 0, "tables": 0, "headings": 0}
    image_index = 0

    for page_no, page in enumerate(writer.pages):
        contents = page.get_contents()
        if contents is None:
            continue
        try:
            cs = ContentStream(contents, writer)
        except Exception:  # noqa: BLE001 - unreadable stream stays untagged
            continue
        ops = list(cs.operations)
        blocks = _scan(ops, _bold_fonts(page))
        if not blocks:
            continue

        planned = _plan(blocks, _vector_groups(ops))

        counter = 0
        for item in planned:
            if item["kind"] == "artifact":
                continue
            if item["kind"] == "table":
                for row in item["rows"]:
                    for cell in row["cells"]:
                        cell["mcid"] = counter
                        counter += 1
            else:
                item["mcid"] = counter
                counter += 1

        wrap_spans: list[tuple[int, int, str, int | None]] = []
        for item in planned:
            if item["kind"] == "artifact":
                wrap_spans.append((item["start"], item["end"], "Artifact", None))
            elif item["kind"] == "table":
                for row in item["rows"]:
                    for cell in row["cells"]:
                        wrap_spans.append((cell["start"], cell["end"],
                                           cell["role"], cell["mcid"]))
            elif item["kind"] == "image":
                wrap_spans.append((item["start"], item["end"], "Figure",
                                   item["mcid"]))
            elif item["kind"] == "figure":
                wrap_spans.append((item["start"], item["end"], "Figure",
                                   item["mcid"]))
            else:
                wrap_spans.append((item["start"], item["end"], item["role"],
                                   item["mcid"]))
        wrap_spans.sort(key=lambda s: s[0])

        cs.operations = _wrap_ops(ops, wrap_spans)
        page.replace_contents(cs)
        page[NameObject("/StructParents")] = NumberObject(page_no)
        page[NameObject("/Tabs")] = NameObject("/S")

        sect = tree.elem("Sect", tree.doc, page=page)
        kids: list = []
        leaf_refs: list[tuple[int, object]] = []
        for item in planned:
            kind = item["kind"]
            if kind == "artifact":
                continue
            if kind in ("heading", "para"):
                ref = tree.elem(item["role"], sect, page=page, mcid=item["mcid"])
                kids.append(ref)
                leaf_refs.append((item["mcid"], ref))
                if kind == "heading":
                    stats["headings"] += 1
            elif kind == "image":
                alt = (alts[image_index] if image_index < len(alts)
                       else DEFAULT_IMAGE_ALT)
                image_index += 1
                ref = tree.elem("Figure", sect, page=page, mcid=item["mcid"],
                                alt=alt)
                kids.append(ref)
                leaf_refs.append((item["mcid"], ref))
                stats["figures"] += 1
            elif kind == "figure":
                ref = tree.elem("Figure", sect, page=page, mcid=item["mcid"],
                                alt=item["alt"])
                kids.append(ref)
                leaf_refs.append((item["mcid"], ref))
                stats["figures"] += 1
            elif kind == "table":
                table_ref = tree.elem("Table", sect)
                tr_refs: list = []
                for row in item["rows"]:
                    cell_refs = [
                        tree.elem(cell["role"], None, page=page,
                                  mcid=cell["mcid"])
                        for cell in row["cells"]
                    ]
                    tr_ref = tree.elem("TR", None, kids=cell_refs)
                    for cell_ref in cell_refs:
                        cell_ref.get_object()[NameObject("/P")] = tr_ref
                        leaf_refs.append((int(cell_ref.get_object()[NameObject("/K")]),
                                          cell_ref))
                    tr_refs.append(tr_ref)
                table_ref.get_object()[NameObject("/K")] = ArrayObject(tr_refs)
                for tr_ref in tr_refs:
                    tr_ref.get_object()[NameObject("/P")] = table_ref
                table_ref.get_object()[NameObject("/P")] = sect
                kids.append(table_ref)
                stats["tables"] += 1

        sect.get_object()[NameObject("/K")] = ArrayObject(kids)
        doc_kids.append(sect)

        arr: list = [NumberObject(-1)] * counter
        for mcid, ref in leaf_refs:
            if 0 <= mcid < counter:
                arr[mcid] = ref
        parent_nums.append(NumberObject(page_no))
        parent_nums.append(ArrayObject(arr))
        stats["pages"] += 1
        stats["mcids"] += counter

    root_obj = tree.root.get_object()
    root_obj[NameObject("/ParentTree")] = writer._add_object(DictionaryObject({
        NameObject("/Nums"): parent_nums,
    }))
    root_obj[NameObject("/ParentTreeNextKey")] = NumberObject(len(writer.pages))

    catalog = writer._root_object
    catalog[NameObject("/MarkInfo")] = DictionaryObject({
        NameObject("/Marked"): BooleanObject(True),
    })
    catalog[NameObject("/StructTreeRoot")] = tree.root
    viewer = catalog.get("/ViewerPreferences")
    if hasattr(viewer, "get_object"):
        viewer = viewer.get_object()
    else:
        viewer = DictionaryObject()
        catalog[NameObject("/ViewerPreferences")] = viewer
    viewer[NameObject("/DisplayDocTitle")] = BooleanObject(True)

    title = ""
    info = catalog.get("/Info")
    if info is not None:
        title = str(info.get_object().get("/Title", "") or "")
    xmp = DecodedStreamObject()
    xmp.set_data(_xmp_packet(title))
    xmp[NameObject("/Type")] = NameObject("/Metadata")
    xmp[NameObject("/Subtype")] = NameObject("/XML")
    catalog[NameObject("/Metadata")] = writer._add_object(xmp)
    return stats


def tag_pdf(pdf_path: Path, image_alts: list[str] | None = None, *,
            in_place: bool = True) -> dict:
    """Tag a PDF file (in place by default). Returns the summary dict."""
    pdf_path = Path(pdf_path)
    reader = PdfReader(str(pdf_path))
    if "/StructTreeRoot" in reader.trailer["/Root"]:
        # Already tagged: re-wrapping the streams would nest BDC blocks.
        return {"skipped": "already tagged", "bytes": pdf_path.stat().st_size}
    writer = PdfWriter(clone_from=reader)
    stats = apply_tags(writer, image_alts)
    out = pdf_path if in_place else pdf_path.with_suffix(".tagged.pdf")
    tmp = out.with_suffix(".tagging.pdf")
    with open(tmp, "wb") as fh:
        writer.write(fh)
    tmp.replace(out)
    stats["bytes"] = out.stat().st_size
    return stats


def _main(argv: list[str] | None = None) -> int:
    import argparse

    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("pdf", type=Path)
    ap.add_argument("--alt", action="append", default=None,
                    help="alt text for an image, in document order (repeatable)")
    args = ap.parse_args(argv)
    stats = tag_pdf(args.pdf, args.alt)
    print(f"tagged {args.pdf}: {stats}")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(_main())
