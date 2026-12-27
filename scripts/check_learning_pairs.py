#!/usr/bin/env python3
"""Prove each learning pair: wrong must fail, corrected must pass."""
from pathlib import Path
import sys

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root / "src"))


def main() -> int:
    from crochet_checker.validation.validator import validate_pattern

    pairs_dir = root / "learning_pairs"
    if not pairs_dir.is_dir():
        print("learning_pairs/ not present in this checkout; skipping (Round 15).")
        return 0
    pairs = sorted(path for path in pairs_dir.iterdir() if path.is_dir())
    if not pairs:
        sys.exit("No learning pairs found.")

    failed = False
    for folder in pairs:
        wrong = validate_pattern((folder / "wrong.txt").read_text())
        fixed = validate_pattern((folder / "corrected.txt").read_text())
        wrong_clean = str(wrong.overall_status).lower() == "pass" and not wrong.errors and not wrong.warnings
        fixed_clean = str(fixed.overall_status).lower() == "pass" and not fixed.errors and not fixed.warnings
        print(
            folder.name,
            "wrong", wrong.overall_status, "err", len(wrong.errors), "warn", len(wrong.warnings),
            "| corrected", fixed.overall_status, "err", len(fixed.errors), "warn", len(fixed.warnings),
        )
        if wrong_clean or not fixed_clean:
            failed = True
            print("  PAIR_FAILED", folder.name)
    if failed:
        sys.exit("LEARNING_PAIRS_FAILED")
    print("LEARNING_PAIRS_OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
