"""Measure checker accuracy on the labelled example patterns in examples/.

Phase 1.3/1.4 harness, following docs/pattern-collection-kit.md:
target mix of 50 patterns (amigurumi 15, multi-piece 10, flat rows 10,
joined rounds 10, short rows 5; about 30 correct, 20 broken),
permission requested from each designer, true errors marked by a
crocheter before seeing checker output. Private-only patterns stay
outside the repository, patterns are never edited to make the checker
pass, and 15 patterns are kept unseen as a holdout reported separately.
The labelled set below is the small corpus this repository already
ships (README regression examples); new permitted patterns should be
added to LABELS (and examples/) as they are sourced, without changing
the measurement code.

Both engines are scored -- the legacy validator and the canonical
verification engine must agree with the label:

- false-error rate: patterns labelled correct that either engine
  reports as failing (legacy ERROR, or canonical VERIFIED_FAIL /
  EXECUTION_ERROR), over all patterns labelled correct. Target < 2%.
- missed-error rate: patterns labelled broken that are not failed by
  BOTH engines on the expected error lines, over all patterns labelled
  broken. Target < 5%.
- needs-review rate: share of labelled patterns the legacy validator
  can only NEEDS_REVIEW (counts it cannot calculate from the text).
  Reported, not targeted: a high rate means the checker often cannot
  decide, even when it is not wrong.

For broken patterns the expected error lines are the text lines with
the real errors (crocheter-marked style). Downstream cascade errors on
later lines are allowed (a wrong count poisons the rest of the piece),
but every expected line must be flagged by each engine, and neither
engine may flag an error before the first expected line.

Run from the repository root:

    python tools/measure_accuracy.py
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
EXAMPLES = REPO / "examples"
if str(REPO / "src") not in sys.path:
    sys.path.insert(0, str(REPO / "src"))

# expected: "correct" (neither engine may report failure),
#           "broken"  (both engines must report failure, on the
#                      expected error lines),
#           "partial" (text genuinely under-specifies some counts;
#                      the honest answer is NEEDS_REVIEW from the legacy
#                      validator and no clean pass from the canonical
#                      engine)
# third element: text lines carrying the real errors (broken only).
LABELS = {
    "amigurumi.txt": ("correct", "amigurumi", ()),
    "amigurumi_bunny.txt": ("correct", "amigurumi, multi-piece", ()),
    "baby_booties.txt": ("broken", "amigurumi", (8,)),
    "bracket_around_sts.txt": ("correct", "amigurumi", ()),
    "bullet_rounds.txt": ("correct", "amigurumi", ()),
    "basket.txt": ("correct", "joined rounds", ()),
    "decrease_around_forms.txt": ("correct", "amigurumi", ()),
    "fire_goat_2027.txt": ("correct", "amigurumi, multi-piece", ()),
    "flat_coaster.txt": ("correct", "flat rows", ()),
    "group_6x_suffix.txt": ("correct", "amigurumi", ()),
    "hdc_ch1_turn_rows.txt": ("correct", "flat rows", ()),
    "hdc_dec_times.txt": ("correct", "amigurumi", ()),
    "hdc_rows_wrong_count.txt": ("broken", "flat rows", (2,)),
    "gradual_bowl.txt": ("correct", "joined rounds", ()),
    "intentionally_broken_pattern.txt": ("broken", "joined rounds", (3, 5)),
    "mini_sphere.txt": ("broken", "amigurumi", (7,)),
    "numbered_pieces.txt": ("correct", "amigurumi, multi-piece", ()),
    "one_line_wrong_count.txt": ("broken", "amigurumi", (1,)),
    "ns16_mini_stocking.txt": ("partial", "flat rows, short rows, multi-piece", ()),
    "piece_headings.txt": ("correct", "amigurumi, multi-piece", ()),
    "prefix_bracket_count.txt": ("correct", "amigurumi", ()),
    "scarf.txt": ("correct", "flat rows", ()),
    "rep_from_star.txt": ("correct", "amigurumi", ()),
    "rep_from_star_wrong_count.txt": ("broken", "amigurumi", (3,)),
    "simple_hat.txt": ("correct", "joined rounds", ()),
    "tube_cowl.txt": ("correct", "joined rounds", ()),
}

REQUIRED_CATEGORIES = {"amigurumi", "flat rows", "joined rounds", "short rows", "multi-piece"}

_ROUND_HEADER_RE = re.compile(r"\b(?:round|rnd|row)\s*(\d+)", re.IGNORECASE)


def _round_line_map(text: str) -> dict:
    """First text line (1-based) carrying each round/row number.

    Every header on a line is recorded: compact patterns put two rounds
    on one line ("Round 1: ... (6) Round 2: ... (12)"), and an error on
    the second header belongs to that same text line.
    """
    mapping = {}
    for lineno, line in enumerate(text.splitlines(), start=1):
        for match in _ROUND_HEADER_RE.finditer(line):
            mapping.setdefault(int(match.group(1)), lineno)
    return mapping


def _legacy_error_lines(report, line_map: dict) -> tuple:
    """Text lines the legacy validator flagged, from its messages."""
    lines = set()
    for item in getattr(report, "errors", []) or []:
        message = str(getattr(item, "message", item))
        match = re.search(r"\bLine\s+(\d+)\b", message)
        if match:
            lines.add(int(match.group(1)))
            continue
        match = re.search(r"Round/row\s+(\d+)", message)
        if match and int(match.group(1)) in line_map:
            lines.add(line_map[int(match.group(1))])
    return tuple(sorted(lines))


def _canonical_error_lines(result, line_map: dict) -> tuple:
    """Text lines the canonical engine flagged, from finding locations."""
    lines = set()
    for finding in getattr(result, "findings", []) or []:
        location = str(getattr(finding, "source_location", "") or "")
        tail = location.split("/")[-1]
        match = re.match(r"(?:R|Row)(\d+)", tail)
        if match and int(match.group(1)) in line_map:
            lines.add(line_map[int(match.group(1))])
    return tuple(sorted(lines))


def _lines_ok(expected_lines: tuple, legacy_lines: tuple, canonical_lines: tuple) -> bool:
    """Every expected error line flagged by both engines, none earlier."""
    if not expected_lines:
        return True
    for lines in (legacy_lines, canonical_lines):
        if not set(expected_lines) <= set(lines):
            return False
        if lines and min(lines) < min(expected_lines):
            return False
    return True


def measure(examples_dir: Path = EXAMPLES) -> dict:
    """Run both engines over every labelled pattern and score agreement."""
    from crochet_checker.validation.validator import validate_pattern
    from crochet_checker.verification.engine import verify_text

    rows = []
    for name, (expected, category, expected_lines) in sorted(LABELS.items()):
        path = examples_dir / name
        if not path.is_file():
            rows.append((name, expected, category, "MISSING", "MISSING",
                         False, (), (), False))
            continue
        text = path.read_text()
        report = validate_pattern(text)
        legacy_status = str(report.overall_status)
        canonical = verify_text(text)
        canonical_status = str(getattr(canonical, "status", "?"))
        line_map = _round_line_map(text)
        legacy_lines = _legacy_error_lines(report, line_map)
        canonical_lines = _canonical_error_lines(canonical, line_map)
        lines_ok = _lines_ok(expected_lines, legacy_lines, canonical_lines)
        if expected == "correct":
            ok = legacy_status != "ERROR" and canonical_status not in {
                "VERIFIED_FAIL", "EXECUTION_ERROR"}
        elif expected == "broken":
            ok = (legacy_status == "ERROR"
                  and canonical_status == "VERIFIED_FAIL" and lines_ok)
        else:  # partial: honestly undecided, never a clean pass
            ok = (legacy_status in {"NEEDS_REVIEW", "PASS_WITH_WARNINGS"}
                  and canonical_status != "VERIFIED_PASS")
        rows.append((name, expected, category, legacy_status, canonical_status,
                     ok, legacy_lines, canonical_lines, lines_ok))

    correct = [r for r in rows if r[1] == "correct"]
    broken = [r for r in rows if r[1] == "broken"]
    partial = [r for r in rows if r[1] == "partial"]
    false_errors = sum(
        1 for r in correct
        if r[3] == "ERROR" or r[4] in {"VERIFIED_FAIL", "EXECUTION_ERROR"})
    missed = sum(
        1 for r in broken
        if not (r[3] == "ERROR" and r[4] == "VERIFIED_FAIL" and r[8]))
    needs_review = sum(1 for r in rows if r[3] == "NEEDS_REVIEW")
    categories = set()
    for _, _, category, *_ in rows:
        categories.update(part.strip() for part in category.split(","))
    return {
        "rows": rows,
        "false_error_rate": false_errors / len(correct) if correct else 0.0,
        "missed_error_rate": missed / len(broken) if broken else 0.0,
        "needs_review_rate": needs_review / len(rows) if rows else 0.0,
        "n_correct": len(correct),
        "n_broken": len(broken),
        "n_partial": len(partial),
        "n_needs_review": needs_review,
        "all_ok": all(r[5] for r in rows),
        "categories": categories,
    }


def _fmt_lines(lines: tuple) -> str:
    return ",".join(str(n) for n in lines) if lines else "-"


def main() -> int:
    result = measure()
    print(f"{'pattern':36} {'label':8} {'category':34} {'legacy':16} "
          f"{'canonical':16} {'legacy lines':14} {'canon lines':12} "
          f"{'expected':9} ok")
    for (name, expected, category, legacy, canonical, ok,
         legacy_lines, canonical_lines, _lines_ok) in result["rows"]:
        expected_lines = LABELS[name][2]
        print(f"{name:36} {expected:8} {category:34} {legacy:16} "
              f"{canonical:16} {_fmt_lines(legacy_lines):14} "
              f"{_fmt_lines(canonical_lines):12} "
              f"{_fmt_lines(expected_lines):9} {'yes' if ok else 'NO'}")
    print(
        f"\nfalse-error rate: {result['false_error_rate']:.1%} "
        f"(target < 2%, n={result['n_correct']} correct patterns, both engines)"
    )
    print(
        f"missed-error rate: {result['missed_error_rate']:.1%} "
        f"(target < 5%, n={result['n_broken']} broken patterns, both engines "
        f"on the expected lines)"
    )
    print(
        f"needs-review rate: {result['needs_review_rate']:.1%} "
        f"(legacy NEEDS_REVIEW, n={result['n_needs_review']} of "
        f"{len(result['rows'])} labelled patterns)"
    )
    missing_categories = REQUIRED_CATEGORIES - result["categories"]
    if missing_categories:
        print(f"missing categories: {sorted(missing_categories)}")
    within = (result["false_error_rate"] < 0.02
              and result["missed_error_rate"] < 0.05
              and result["all_ok"])
    print("within targets on the labelled set" if within else "OVER TARGET on the labelled set")
    return 0 if within and not missing_categories else 1


if __name__ == "__main__":
    raise SystemExit(main())
