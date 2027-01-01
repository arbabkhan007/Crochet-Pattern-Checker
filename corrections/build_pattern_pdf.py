#!/usr/bin/env python3
"""Render one corrected pattern part to a customer-facing PDF.

The corrected edition parts in ``corrections/audit_patterns/`` (or
``corrections/parts/``) are *working* copies: they start with the volume's
internal part header and the audit strap-line.  Neither belongs on a printed
pattern, so this script strips those two lines and then hands the cleaned
Markdown to the repository's own renderer, ``scripts/md_to_pdf.py``, with an
optional cover illustration.

Usage:
    python corrections/build_pattern_pdf.py NS-06 \
        --cover-image corrections/covers/NS-06_cover.png \
        --out corrections/pdf/NS-06_Momo_the_Loaf_Cat.pdf
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts import md_to_pdf  # noqa: E402

PART_HEADER_RE = re.compile(r"^#\s*Part\s+\d+\s+of\s+\d+\s*[—–-]\s*(NS-\d+)\s*·\s*(.+)$", re.M)
STRAP_RE = re.compile(r"^\*Corrected master\b.*\*\s*$", re.M)


def find_part(code: str) -> Path:
    """Locate the corrected Markdown for NS-NN.

    ``corrections/parts/`` holds ``NS-NN_Title.md`` files; the git-tracked
    ``corrections/audit_patterns/`` copies use the release-audit names
    (``01_....md``), so match on the part header rather than the filename.
    """
    for folder in ("corrections/parts", "corrections/audit_patterns"):
        root = ROOT / folder
        if not root.is_dir():
            continue
        for path in sorted(root.glob("*.md")):
            head = path.read_text().splitlines()[:1]
            if head and PART_HEADER_RE.search(head[0]) and PART_HEADER_RE.search(head[0]).group(1) == code:
                return path
    raise SystemExit(f"no corrected Markdown found for {code}")


def customer_markdown(text: str) -> tuple[str, str, str]:
    """Strip the volume's internal header/strap-line.

    Returns (clean_markdown, design_code, title).
    """
    header = PART_HEADER_RE.search(text)
    if not header:
        raise SystemExit("input does not start with a '# Part N of 17 — NS-NN · Title' header")
    code, title = header.group(1), header.group(2).strip()
    # replace the volume part header with a plain pattern title (the design
    # code is passed to the renderer separately, so it appears on the cover
    # as the "DESIGN CODE NS-NN" label rather than inside the title)
    text = PART_HEADER_RE.sub(f"# {title}", text, count=1)
    # drop the audit strap-line (engine/audit counts, internal report paths)
    text = STRAP_RE.sub("", text)
    # drop the now-duplicated '## Title' line that follows the volume header
    text = re.sub(rf"(?m)^##\s+{re.escape(title)}\s*\n", "", text, count=1)
    # collapse the blank run left behind
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text, code, title


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("code", help="design code, e.g. NS-06")
    ap.add_argument("--cover-image", type=Path, default=None, help="cover illustration (PNG/JPG)")
    ap.add_argument("--out", type=Path, default=None, help="output PDF path")
    ap.add_argument("--figures-dir", type=Path, default=None,
                    help="folder of repository SVG figures (kept for export)")
    ap.add_argument("--making-dir", type=Path, default=None,
                    help="folder of making-step illustrations for this code")
    ap.add_argument("--no-figures", action="store_true",
                    help="render the written pattern only, with no in-body figures")
    ap.add_argument("--header", default="Novality Store  |  US Terms Edition")
    ap.add_argument("--footer", default="Written-pattern static checks only; no physical sample testing is claimed.")
    args = ap.parse_args()

    part = find_part(args.code)
    clean, code, title = customer_markdown(part.read_text())
    slug = part.stem

    out = args.out or (ROOT / "corrections" / "pdf" / f"{slug}.pdf")
    out.parent.mkdir(parents=True, exist_ok=True)

    # In-body figures: the repository visualisers plus the making illustrations.
    figure_hook = None
    if not args.no_figures:
        sys.path.insert(0, str(ROOT / "corrections"))
        import pattern_figures as pfig

        tables = pfig.read_tables(part)
        pattern = pfig.build_pattern(tables)
        making_dir = args.making_dir or (ROOT / "corrections" / "making")
        plan = pfig.figure_flowables(
            tables, pattern, md_to_pdf.A4[0] - 32 * md_to_pdf.mm,
            making_dir=making_dir, code=code,
        )
        figure_hook = pfig.make_hook(plan)
        print(f"figures: {sum(len(v) for v in plan.values())} blocks at "
              f"{len(plan)} anchors")

    # md_to_pdf.render needs a markdown file on disk
    tmp = out.with_suffix(".customer.md")
    tmp.write_text(clean)
    try:
        md_to_pdf.render(
            tmp, out,
            args.header, args.footer,
            cover_image=args.cover_image,
            cover_page=True,
            design_code=code,
            figure_hook=figure_hook,
        )
    finally:
        tmp.unlink(missing_ok=True)
    print(f"wrote {out}  ({out.stat().st_size:,} bytes)  from {part.relative_to(ROOT)}")
    print(f"design code {code} · title {title!r}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
