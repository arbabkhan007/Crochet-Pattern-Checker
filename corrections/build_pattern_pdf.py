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
sys.path.insert(0, str(ROOT / "src"))

from scripts import md_to_pdf  # noqa: E402

PART_HEADER_RE = re.compile(r"^#\s*Part\s+\d+\s+of\s+\d+\s*[—–-]\s*(NS-\d+)\s*·\s*(.+)$", re.M)
STRAP_RE = re.compile(r"^\*Corrected master\b.*\*\s*$", re.M)
# Volume-level colophon that follows the last part in the Grand Collection:
# it names the whole volume and its build script, neither of which belongs in
# a single-part customer PDF.
VOLUME_TAIL_RE = re.compile(
    r"\n---\s*\n+\*End of the Grand Collection\b.*?\n\n\*Built [^\n]*\*\s*$",
    re.S,
)

# The printed cover box: scripts/md_to_pdf.py fits the cover art into this box
# without ever scaling it up.  88 mm wide = 3.4646 in, so a 1100 px artwork is
# 317.5 ppi there; the 300 ppi floor is checked against the placed size.
COVER_MAX_W_MM = 88
COVER_MAX_H_MM = 137
COVER_MIN_PPI = 300

# One-line titles for the canonical engine's executable axioms.  Only the
# axioms whose status is PASS actually ran against this pattern; the others
# are left out of the printed table.
AXIOM_TITLES = {
    "A1": "stitch conservation across every step",
    "A2": "each increase nets exactly +1 stitch",
    "A3": "each decrease nets exactly -1 stitch",
    "A4": "repeats and groups expand into executed steps",
    "A5": "closed rounds work every available stitch",
    "A6": "declared ending count equals the calculated one",
    "A7": "each round starts from its predecessor's ending count",
    "A8": "root causes survive to the findings",
    "A9": "no operation needed an unsupported rule",
    "A11": "a failed execution is never shown as clean",
    "A12": "every finding carries location and evidence",
}

# The running footer every customer build prints.  "Machine Engine" is the
# canonical verification engine (engine 1.0.0-machine-verified); the five
# axioms are its stitch-arithmetic core, named in the legend below.
VERIFIED_FOOTER = "5 AXIOMS and Machine Engine verified pattern"

# The five executable axioms the printed legend names, with a one-line plain
# wording for each.  The full set still runs; these five are the
# stitch-arithmetic core the customer footer names.
FIVE_AXIOM_TITLES = {
    "A1": "stitch conservation",
    "A2": "increase adds exactly 1 stitch",
    "A3": "decrease removes exactly 1 stitch",
    "A4": "repeats expand into executed steps",
    "A6": "declared count equals calculated count",
}


def cover_ppi(path: Path) -> float:
    """Effective resolution of the cover art at its printed size."""
    from PIL import Image

    with Image.open(path) as im:
        px_w, px_h = im.size
    scale_to_print = min(
        (COVER_MAX_W_MM / 25.4) / px_w,
        (COVER_MAX_H_MM / 25.4) / px_h,
    )
    # drawWidth in inches == px_w * scale_to_print; ppi is px per printed inch
    return 1.0 / scale_to_print


def five_axiom_legend(canon) -> str:
    """One printed line naming the five core axioms and their verdicts.

    The footer ``5 AXIOMS and Machine Engine verified pattern`` names this
    core set.  Every core axiom must PASS (or have no instance in the text,
    which is said explicitly) for the build to proceed, so the line never
    overclaims.  No A-numbers or per-axiom table are printed.
    """
    items: list[str] = []
    for axiom_id, title in FIVE_AXIOM_TITLES.items():
        status = next(
            (a.status for a in canon.axioms if a.axiom_id == axiom_id), None
        )
        if status == "PASS":
            items.append(f"{title} (PASS)")
        elif status == "NOT_APPLICABLE":
            items.append(f"{title} (no instance in this text)")
        else:
            raise SystemExit(
                "build refused: core axiom "
                f"{axiom_id} did not pass (status {status})"
            )
    return "Five-axiom core: " + "; ".join(items) + "."


def verify_claims(markdown: str) -> tuple[str, str]:
    """Check the cleaned markdown and return (claims_line, checks_section).

    Fails the build when the legacy checker is not PASS with every counted
    round verified, or the canonical engine is not VERIFIED_PASS.  Raises
    ``SystemExit`` so a failed check can never reach a printed PDF.
    """
    from crochet_checker.validation import validate_pattern
    from crochet_checker.verification.engine import verify_text

    legacy = validate_pattern(markdown)
    canon = verify_text(markdown)

    if legacy.overall_status != "PASS" or legacy.verified_lines != legacy.total_lines:
        raise SystemExit(
            "build refused: crochet-check did not verify every counted round "
            f"({legacy.overall_status}, {legacy.verified_lines} of "
            f"{legacy.total_lines})"
        )
    if canon.status != "VERIFIED_PASS":
        raise SystemExit(
            f"build refused: canonical engine status is {canon.status} "
            f"with {len(canon.findings)} finding(s)"
        )
    if canon.findings:
        raise SystemExit(
            f"build refused: canonical engine reported {len(canon.findings)} finding(s)"
        )

    claims = (
        f"Stitch counts mathematically verified: {legacy.verified_lines} of "
        f"{legacy.total_lines} rounds (crochet-check)."
    )
    # The printed check section is the computed claims line plus one short
    # legend naming the five-axiom core the footer refers to.  The per-axiom
    # A1-A12 table stays out of the customer PDF.
    return claims, five_axiom_legend(canon)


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
    # drop the volume colophon that follows the last part (Grand Collection)
    text = VOLUME_TAIL_RE.sub("\n", text)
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
    ap.add_argument("--footer", default=VERIFIED_FOOTER)
    args = ap.parse_args()

    part = find_part(args.code)
    clean, code, title = customer_markdown(part.read_text())
    slug = part.stem

    out = args.out or (ROOT / "corrections" / "pdf" / f"{slug}.pdf")
    out.parent.mkdir(parents=True, exist_ok=True)

    if args.cover_image is not None:
        if not args.cover_image.is_file():
            raise SystemExit(f"cover image not found: {args.cover_image}")
        ppi = cover_ppi(args.cover_image)
        if ppi < COVER_MIN_PPI:
            raise SystemExit(
                f"build refused: cover art is {ppi:.0f} ppi at its printed size "
                f"({COVER_MAX_W_MM} mm wide); {COVER_MIN_PPI} ppi is required and "
                "the cover is never upscaled"
            )
        print(f"cover: {ppi:.0f} ppi at {COVER_MAX_W_MM} mm wide")

    # Item 7: the claims line is computed here (52 of 52 is not typed in), and
    # the build refuses to produce a PDF when either checker fails. The
    # customer PDF prints just this one line: the per-axiom table was removed.
    claims, checks_section = verify_claims(clean)
    section = "## How this pattern was checked\n\n" + claims + "\n\n"
    if checks_section:
        section += checks_section + "\n\n"
    clean = clean.replace("## Colorways", section + "## Colorways", 1)

    # In-body figures: the repository visualisers plus the making illustrations.
    figure_hook = None
    if not args.no_figures:
        sys.path.insert(0, str(ROOT / "corrections"))
        import pattern_figures as pfig

        tables = pfig.read_tables(part)
        pattern = pfig.build_pattern(tables)
        making_dir = args.making_dir or (ROOT / "corrections" / "making")
        plan = pfig.figure_flowables(
            tables, pattern, md_to_pdf.LETTER[0] - 32 * md_to_pdf.mm,
            making_dir=making_dir, code=code,
        )
        figure_hook = pfig.make_hook(plan)
        print(f"figures: {sum(len(v) for v in plan.values())} blocks at "
              f"{len(plan)} anchors")

    # Alt text for the raster illustrations, in document order.  Each says
    # what the picture shows and that it is AI-generated, so a screen reader
    # hears the same disclosure the printed caption makes.  NS-03 and NS-17
    # have their own wording; any other part falls back to the generic
    # disclosure in scripts/pdf_accessibility.DEFAULT_IMAGE_ALT rather than
    # borrowing another design's description.
    if code == "NS-03":
        image_alts = [
            "AI-generated cover illustration of a pastel pink crocheted axolotl with six "
            "fluffy gills, seated, on a cream background; not a photograph of a made sample.",
            "AI-generated illustration of the magic ring: yarn looped around the fingers "
            "with a crochet hook; not a photograph of a made sample.",
        ]
    elif code == "NS-17":
        image_alts = [
            "AI-generated cover illustration of two crocheted plush toys seated side by "
            "side: a warm-cream Fire Goat with espresso-brown horns, light-tan muzzle and "
            "hooves and a scarlet flame sash, and a wool-white companion lamb with a red "
            "collar; watercolour style on cream paper; not a photograph of a made sample.",
        ]
    else:
        image_alts = None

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
            image_alts=image_alts,
        )
    finally:
        tmp.unlink(missing_ok=True)
    print(f"wrote {out}  ({out.stat().st_size:,} bytes)  from {part.relative_to(ROOT)}")
    print(f"design code {code} · title {title!r}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
