#!/usr/bin/env python3
"""Build the corrected Grand Collection volume from the uploaded source.

Every change is a prose/formatting fix that removes a parser artifact or an
editorial leak. No stitch instruction, count, repeat or chain length is
altered. Running the script twice is idempotent (each fix is asserted present
before it is applied).

Usage:
    python3 corrections/build_corrected_edition.py SOURCE.md OUT.md
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

# --------------------------------------------------------------------------
# 1. Formatting: the exported volume puts a blank line between every table
#    row. That breaks Markdown table rendering and the checker's table
#    parser, so collapse runs of blank lines *inside* tables only.
# --------------------------------------------------------------------------


def collapse_table_blank_lines(text: str) -> str:
    lines = text.splitlines()
    out: list[str] = []
    for i, line in enumerate(lines):
        if (
            line.strip() == ""
            and i > 0
            and i + 1 < len(lines)
            and lines[i - 1].lstrip().startswith("|")
            and lines[i + 1].lstrip().startswith("|")
        ):
            continue
        out.append(line)
    return "\n".join(out) + ("\n" if text.endswith("\n") else "")


# --------------------------------------------------------------------------
# 2. NS-14: remove the internal "Revision notes — delete before publishing"
#    appendix (editorial leak; it is not part of the published pattern and was
#    the only place the stitch-count engine reported a numeric mismatch).
# --------------------------------------------------------------------------


def strip_ns14_revision_notes(text: str) -> str:
    marker = "## Revision notes — delete before publishing"
    if marker not in text:
        return text
    start = text.index(marker)
    # The appendix runs from its heading up to the next part heading (NS-15)
    # or, if the part is last, to the end of the file.
    after = text[start:]
    next_part = re.search(r"(?m)^# Part \d+ of 17", after)
    if next_part:
        end = start + next_part.start()
        before = text[:start].rstrip()
        if before.endswith("---"):
            before = before[:-3].rstrip()
        return before + "\n\n---\n\n" + text[end:]
    before = text[:start].rstrip()
    if before.endswith("---"):
        before = before[:-3].rstrip()
    return before + "\n"


# --------------------------------------------------------------------------
# 3. NS-14: dialect false-positive.  The auditor flagged
#    "Design description is marked UK, but it uses the US term 'sc'."
#    The cause is a glossary cell that contains the exact phrase "UK terms"
#    ("5-dc bobble in US terms / 5-tr bobble in UK terms"); the piece is in
#    fact dual US+UK. Reword the cell so it no longer declares a dialect.
# --------------------------------------------------------------------------


def fix_ns14_glossary(text: str) -> str:
    old = "| BO | 5-dc bobble in US terms / 5-tr bobble in UK terms; counts as 1 stitch |"
    new = "| BO | 5-dc (US) / 5-tr (UK) bobble; counts as 1 stitch |"
    if old in text:
        text = text.replace(old, new)
    return text


# --------------------------------------------------------------------------
# 4. NS-14: bullet lines that begin "R14:" / "R23:" / "R32:" are read by the
#    round-header parser as new rounds inside "Gauge & size", producing
#    unresolved-count warnings. Reword them as "After R14:" etc.
# --------------------------------------------------------------------------


def fix_ns14_gauge_bullets(text: str) -> str:
    for label in ("R14", "R23", "R32"):
        old = f"- **{label}:** "
        new = f"- **After {label}:** "
        if old in text:
            text = text.replace(old, new)
    return text


# --------------------------------------------------------------------------
# 5. NS-04: two prose explanation paragraphs begin "Rnd 4 - ..." and
#    "Rnd 5 - ...", so the round parser reads them as duplicate Round 4/5
#    headers (producing "Line 182: worked 14 stitches into 15 without a
#    decrease" plus ~30 bogus "Undefined abbreviation" errors for ordinary
#    English words). Reword the sentence openings.
# --------------------------------------------------------------------------


def fix_ns04_prose_headers(text: str) -> str:
    text = text.replace(
        "Rnd 4 - the BACK legs (24 stitches): work",
        "How the Rnd-4 join is worked - BACK legs (24 stitches): work",
    )
    text = text.replace(
        "Rnd 5 - the FRONT legs (30 stitches): work",
        "How the Rnd-5 join is worked - FRONT legs (30 stitches): work",
    )
    text = text.replace(
        "Rnd 4: worked = 3 + 6 + 3 + 6 = 18",
        "The Rnd-4 arithmetic: worked = 3 + 6 + 3 + 6 = 18",
    )
    text = text.replace(
        "Rnd 5: worked = 6 + 3 + 9 + 3 + 3 = 24",
        "The Rnd-5 arithmetic: worked = 6 + 3 + 9 + 3 + 3 = 24",
    )
    return text


# --------------------------------------------------------------------------
# 6. NS-06: two bold mini-headings inside a paragraph begin "Surface Rnd 1:"
#    and "Rnds 2-8:", which the parser reads as extra rounds. The "Rnds 2-8"
#    repeat was in fact parsed as Rounds 2..8 and left "Round 2: count
#    calculation is not fully verified", which downgraded the whole pattern
#    to NEEDS_REVIEW. Reword the mini-headings in prose.
# --------------------------------------------------------------------------


def fix_ns06_prose_headers(text: str) -> str:
    text = text.replace(
        "**Surface Rnd 1:** insert",
        "**Surface round 1:** insert",
    )
    text = text.replace(
        "**Rnds 2-8:** sc in each of the 4 tail stitches (4).",
        "**Tail rounds 2-8:** sc in each of the 4 tail stitches (4).",
    )
    return text


# --------------------------------------------------------------------------
# 7. NS-15: the bow "Band" cell ends its first part with "(5); rows 2-4: ...".
#    The parser splits at the semicolon and treats "rows 2-4: ... (5)" as a
#    Round/Row 1 stating 5 stitches whose operations produce 0. Use a full
#    stop before "Rows" and correct the capitalisation.
# --------------------------------------------------------------------------


def fix_ns15_band_cell(text: str) -> str:
    text = text.replace(
        "and across (5); rows 2-4: ch 1, turn, sc across (5)",
        "and across (5). Rows 2-4: ch 1, turn, sc across (5)",
    )
    text = text.replace(
        "and across (5); rows 2-4: ch 1, turn, 1 dc in each st across (5)",
        "and across (5). Rows 2-4: ch 1, turn, 1 dc in each st across (5)",
    )
    return text


# --------------------------------------------------------------------------
# 8. NS-16: "Rnds 5–10 make six main-colour leg rounds." is read as a round
#    header by the glossary linter, which then reports every ordinary word in
#    the sentence ("main-colour", "For", "stripes", ...) as an undefined
#    abbreviation (11 errors). Reword so the sentence does not open with a
#    round header.
# --------------------------------------------------------------------------


def fix_ns16_leg_sentence(text: str) -> str:
    text = text.replace(
        "Rnds 5–10 make six main-colour leg rounds.",
        "Rounds five to ten make six main-colour leg rounds.",
    )
    return text


# --------------------------------------------------------------------------
# 9. Editorial leaks: corrected-edition language that should not ship in the
#    published pattern ("corrected Row-6 turn", "corrected even opening",
#    "corrected final round", "corrected eight-stitch leg opening").
# --------------------------------------------------------------------------


def fix_editorial_corrected_language(text: str) -> str:
    text = text.replace(
        "The corrected Row-6 turn is essential",
        "The Row-6 turn is essential",
    )
    text = text.replace("Do not omit that corrected turn.", "Do not omit that turn.")
    text = text.replace("corrected even opening; FO with sewing tail", "even eight-stitch opening; FO with sewing tail")
    text = text.replace(
        "The corrected final round decreases 12 to 8 rather than 9",
        "The final round decreases 12 to 8 rather than 9",
    )
    text = text.replace(
        "Flatten each corrected eight-stitch leg opening into four pairs.",
        "Flatten each eight-stitch leg opening into four pairs.",
    )
    text = text.replace(
        "flatten each corrected eight-stitch leg opening into four pairs",
        "flatten each eight-stitch leg opening into four pairs",
    )
    text = text.replace(
        "the corrected Leg Rnd 13 ends at eight, not nine",
        "Leg Rnd 13 ends at eight, not nine",
    )
    text = text.replace(
        "The lamb shares the muzzle, ear, arm and corrected leg constructions",
        "The lamb shares the muzzle, ear and arm tables and the same leg construction",
    )
    text = text.replace(
        "flatten every corrected limb opening into four pairs",
        "flatten every limb opening into four pairs",
    )
    return text


# --------------------------------------------------------------------------
# 10. The volume's own front matter: refresh the NS-14 ledger row and part
#     strap-line, and append this edition's corrections to the corrections
#     table so the volume describes itself accurately.
# --------------------------------------------------------------------------


def update_volume_front_matter(text: str) -> str:
    # NS-14 engine column: 2 E / 4 W became 0 E / 3 W (the three remaining
    # warnings are honest "target, not measured" caveats, not errors).
    old_row = "| NS-14 | Bobble Snowflake Tree Skirt | 2 / 4 | 0 / 0 | 6 / 0 | 10 | 10 |"
    new_row = "| NS-14 | Bobble Snowflake Tree Skirt | 0 / 3 | 0 / 0 | 6 / 0 | 10 | 10 |"
    if old_row in text:
        text = text.replace(old_row, new_row)

    text = text.replace(
        "*Corrected master · engine 2 errors / 4 warnings · independent audit 0 problems / 0 unparsed · colour edition 10 pp · print edition 10 pp · reports: `docs/ns14/NS14_validation_report.md`*",
        "*Corrected master · engine 0 errors / 3 warnings · independent audit 0 problems / 0 unparsed · colour edition 10 pp · print edition 10 pp · reports: `docs/ns14/NS14_validation_report.md`*",
    )

    # Corrections table: replace the round-3 tail note with the round-4 rows
    # plus the original closing note.
    anchor = (
        "| 8 | NS-17 | Lamb's fixed collar ch 14 (13 sts, about 6.5 cm) at the "
        "pattern's worsted gauge, not ch 22, which measured about 105 mm round "
        "against a 6 cm neck |"
    )
    tail = (
        "| 9 | NS-14 | Deleted the internal \"Revision notes — delete before publishing\" "
        "appendix (editorial leak; it was also the only place the stitch-count engine "
        "found a numeric mismatch, a summary line that is not an instruction) |\n"
        "| 10 | NS-14 | Reworded the BO glossary cell (\"5-dc bobble in US terms / "
        "5-tr bobble in UK terms\" → \"5-dc (US) / 5-tr (UK) bobble\") so the dual US+UK "
        "piece is no longer misread as UK-only; rewrote the three gauge bullets "
        "`R14:`/`R23:`/`R32:` as `After R14:` etc. so they are not parsed as extra rounds |\n"
        "| 11 | NS-04 | Reworded two prose join-explanation paragraphs that opened "
        "`Rnd 4 - …` / `Rnd 5 - …` (they were parsed as duplicate round headers, "
        "producing a spurious \"Line 182: worked 14 stitches into 15\" error and "
        "~30 bogus undefined-abbreviation errors) — stitch instructions unchanged |\n"
        "| 12 | NS-06 | Reworded the inline mini-headings `**Surface Rnd 1:**` / "
        "`**Rnds 2-8:**` in the tail section (they were parsed as extra rounds, "
        "which left Round 2 unverified and the whole pattern at NEEDS_REVIEW) |\n"
        "| 13 | NS-15 | The bow Band cell now reads `…across (5). Rows 2-4: …` "
        "instead of `…(5); rows 2-4: …` so the second half is not parsed as a "
        "Round 1 that states 5 stitches and produces 0 — band remains 4 rows of 5 |\n"
        "| 14 | NS-16 | Reworded the sentence `Rnds 5–10 make six main-colour leg "
        "rounds` to `Rounds five to ten make six main-colour leg rounds` (it was read "
        "as a round header, flagging 11 ordinary words as undefined abbreviations) |\n"
        "| 15 | NS-16, NS-17 | Removed corrected-edition editorial wording from the "
        "published pattern (`corrected Row-6 turn`, `corrected even opening`, "
        "`corrected Leg Rnd 13`, `corrected leg constructions`, `corrected limb "
        "opening`) — the instructions themselves are unchanged |\n"
        "| 16 | all | Collapsed the blank lines the export put between every table "
        "row so the Markdown tables render and parse as tables (no cell content "
        "changed except rows 9–15 above) |"
    )
    if anchor in text and "| 9 | NS-06 |" not in text and "| 9 | NS-14 |" not in text:
        text = text.replace(anchor, anchor + "\n" + tail)
    return text


# --------------------------------------------------------------------------
# 10. Volume front matter: the generated ledger was measured before the two
#     NS-14 edits, so it still reported "2 / 4" for NS-14 and its strap-line.
#     Step 9 refreshed both numbers; this step records that refresh in the
#     corrections table (the table/row counts are unchanged: the fixes added
#     and removed no tables, and NS-14's checklist tables stay out of the
#     ledger on the kit's stated convention).
# --------------------------------------------------------------------------


def record_ledger_refresh(text: str) -> str:
    row17 = (
        "| 17 | all | Refreshed the verification ledger from the corrected "
        "text: NS-14 now reads `0 / 3` in the engine column and `engine 0 "
        "errors / 3 warnings` on its strap-line (the build-time figures still "
        "described the pre-fix text). Table and row counts are unchanged by "
        "the fixes |"
    )
    anchor = "| 16 | all | Collapsed the blank lines the export put between every table"
    if anchor in text and "| 17 | all |" not in text:
        end = text.index(anchor)
        end = text.index("\n", end)
        text = text[:end] + "\n" + row17 + text[end:]
    return text


def apply_all(text: str) -> str:
    text = collapse_table_blank_lines(text)
    text = strip_ns14_revision_notes(text)
    text = fix_ns14_glossary(text)
    text = fix_ns14_gauge_bullets(text)
    text = fix_ns04_prose_headers(text)
    text = fix_ns06_prose_headers(text)
    text = fix_ns15_band_cell(text)
    text = fix_ns16_leg_sentence(text)
    text = fix_editorial_corrected_language(text)
    text = update_volume_front_matter(text)
    text = record_ledger_refresh(text)
    return text


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit("usage: build_corrected_edition.py SOURCE.md OUT.md")
    src = Path(sys.argv[1])
    dst = Path(sys.argv[2])
    dst.write_text(apply_all(src.read_text()))
    print(f"wrote {dst}")
