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

Rates:
- false-error rate: patterns labelled correct that the checker reports
  as ERROR, over all patterns labelled correct. Target: under 2%.
- missed-error rate: patterns labelled broken that the checker does
  not report as ERROR, over all patterns labelled broken. Target:
  under 5%.

Run from the repository root:

    python tools/measure_accuracy.py
"""

from __future__ import annotations

import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
EXAMPLES = REPO / "examples"
if str(REPO / "src") not in sys.path:
    sys.path.insert(0, str(REPO / "src"))

# expected: "correct" (checker must not report ERROR),
#           "broken"  (checker must report ERROR),
#           "partial" (text genuinely under-specifies some counts;
#                      NEEDS_REVIEW/VERIFIED_FAIL is the honest answer)
LABELS = {
    "amigurumi.txt": ("correct", "amigurumi"),
    "amigurumi_bunny.txt": ("correct", "amigurumi, multi-piece"),
    "baby_booties.txt": ("broken", "amigurumi"),
    "basket.txt": ("correct", "joined rounds"),
    "fire_goat_2027.txt": ("correct", "amigurumi, multi-piece"),
    "flat_coaster.txt": ("correct", "flat rows"),
    "gradual_bowl.txt": ("correct", "joined rounds"),
    "intentionally_broken_pattern.txt": ("broken", "joined rounds"),
    "mini_sphere.txt": ("broken", "amigurumi"),
    "ns16_mini_stocking.txt": ("partial", "flat rows, short rows, multi-piece"),
    "scarf.txt": ("correct", "flat rows"),
    "simple_hat.txt": ("correct", "joined rounds"),
    "tube_cowl.txt": ("correct", "joined rounds"),
}

REQUIRED_CATEGORIES = {"amigurumi", "flat rows", "joined rounds", "short rows", "multi-piece"}


def measure(examples_dir: Path = EXAMPLES) -> dict:
    """Run the legacy validator over every labelled pattern and score it."""
    from crochet_checker.validation.validator import validate_pattern
    from crochet_checker.verification.engine import verify_text

    rows = []
    for name, (expected, category) in sorted(LABELS.items()):
        path = examples_dir / name
        if not path.is_file():
            rows.append((name, expected, category, "MISSING", "MISSING", False))
            continue
        text = path.read_text()
        legacy_status = str(validate_pattern(text).overall_status)
        canonical_status = str(getattr(verify_text(text), "status", "?"))
        if expected == "correct":
            ok = legacy_status != "ERROR"
        elif expected == "broken":
            ok = legacy_status == "ERROR"
        else:  # partial: honest non-pass is acceptable, ERROR is not ideal
            ok = legacy_status in {"NEEDS_REVIEW", "PASS_WITH_WARNINGS"}
        rows.append((name, expected, category, legacy_status, canonical_status, ok))

    correct = [r for r in rows if r[1] == "correct"]
    broken = [r for r in rows if r[1] == "broken"]
    false_errors = sum(1 for r in correct if r[3] == "ERROR")
    missed = sum(1 for r in broken if r[3] != "ERROR")
    categories = set()
    for _, _, category, *_ in rows:
        categories.update(part.strip() for part in category.split(","))
    return {
        "rows": rows,
        "false_error_rate": false_errors / len(correct) if correct else 0.0,
        "missed_error_rate": missed / len(broken) if broken else 0.0,
        "categories": categories,
        "n_correct": len(correct),
        "n_broken": len(broken),
    }


def main() -> int:
    result = measure()
    print(f"{'pattern':36} {'label':8} {'category':34} {'legacy':16} {'canonical':16} ok")
    for name, expected, category, legacy, canonical, ok in result["rows"]:
        print(f"{name:36} {expected:8} {category:34} {legacy:16} {canonical:16} {'yes' if ok else 'NO'}")
    print(
        f"\nfalse-error rate: {result['false_error_rate']:.1%} "
        f"(target < 2%, n={result['n_correct']} correct patterns)"
    )
    print(
        f"missed-error rate: {result['missed_error_rate']:.1%} "
        f"(target < 5%, n={result['n_broken']} broken patterns)"
    )
    missing_categories = REQUIRED_CATEGORIES - result["categories"]
    if missing_categories:
        print(f"missing categories: {sorted(missing_categories)}")
    within = result["false_error_rate"] < 0.02 and result["missed_error_rate"] < 0.05
    print("within targets on the labelled set" if within else "OVER TARGET on the labelled set")
    return 0 if within and not missing_categories else 1


if __name__ == "__main__":
    raise SystemExit(main())
