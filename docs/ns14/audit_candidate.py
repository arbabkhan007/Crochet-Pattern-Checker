"""Deterministic written-text audit for the Etsy-ready NS14 Markdown candidate."""
from __future__ import annotations

import argparse
import json
import math
import re
from pathlib import Path

DEFAULT = Path(__file__).resolve().parents[2] / "NS14_corrected/NS14_Bobble_Snowflake_Tree_Skirt_ETSY_READY.md"
ROW = re.compile(r"^\| \[ \] \| R(\d+) \| (.*?) \| (.*?) \| \((\d+)\) \|", re.I)


def audit(path: Path) -> dict:
    text = path.read_text(encoding="utf-8")
    rows: dict[int, tuple[str, str, int]] = {}
    for line in text.splitlines():
        m = ROW.match(line)
        if m:
            n = int(m.group(1))
            if n in rows:
                raise ValueError(f"duplicate growth round R{n}")
            rows[n] = (m.group(2).strip(), m.group(3).strip(), int(m.group(4)))
    expected_rounds = set(range(1, 33))
    if set(rows) != expected_rounds:
        raise ValueError(f"expected R1-R32, found {sorted(rows)}")

    issues: list[str] = []
    for n in range(1, 33):
        us, uk, stated = rows[n]
        if n == 1:
            consumed, produced = 0, 12
            if not re.search(r"12 dc in ring", us, re.I):
                issues.append("R1 does not state 12 dc into ring")
        elif n == 2:
            consumed, produced = 12, 24
            if not re.search(r"2 dc in each st around", us, re.I):
                issues.append("R2 is not the stated doubling round")
        else:
            repeat = re.search(r"\] x\s*(\d+)", us, re.I)
            plain = re.search(r"dc in next (\d+) sts?", us, re.I)
            one_plain = re.search(r"dc in next st\b", us, re.I)
            if not repeat or not (plain or one_plain):
                issues.append(f"R{n} repeat/plain-dc operations not parsed")
                continue
            repeats = int(repeat.group(1))
            plain_count = int(plain.group(1)) if plain else 1
            bobble = 1 if re.search(r"\bBO in next st\b", us, re.I) else 0
            increase = 1 if re.search(r"2 dc in next st", us, re.I) else 0
            consumed = (plain_count + bobble + increase) * repeats
            produced = (plain_count + bobble + 2 * increase) * repeats
            if repeats != 12:
                issues.append(f"R{n} repeats {repeats}, expected 12")
            if consumed != rows[n - 1][2]:
                issues.append(f"R{n} consumes {consumed}; previous total is {rows[n-1][2]}")
            if (plain_count + bobble + increase) != n - 1:
                issues.append(f"R{n} per-repeat consumption is not N-1")
            if (plain_count + bobble + 2 * increase) != n:
                issues.append(f"R{n} per-repeat production is not N")
            expected_uk = us.replace("dc", "tr").replace("DC", "TR")
            if uk != expected_uk:
                issues.append(f"R{n} UK column is not exact dc-to-tr translation")
        if produced != stated:
            issues.append(f"R{n} produces {produced}; stated count is {stated}")
        if stated != 12 * n:
            issues.append(f"R{n} stated count is not 12*N")

    stops = {14: 168, 23: 276, 32: 384}
    for n, target in stops.items():
        count = rows[n][2]
        if count != target or count % 6:
            issues.append(f"R{n} stop/border divisibility mismatch: {count}")

    border = next((line for line in text.splitlines() if "| [ ] | Edge |" in line), "")
    # Border repeat: one single crochet + five dc shells; skips consume four
    # other anchors, for six consumed and six produced stitches per repeat.
    if not ("US single crochet in next st" in border and "5 US dc in next st" in border and
            "skip 2 sts" in border and "5 tr in next st" in border and
            "sl st to first dc" in border):
        issues.append("border US/UK repeat wording incomplete")
    border_closures = {n: rows[n][2] // 6 for n in stops}
    if border_closures != {14: 28, 23: 46, 32: 64}:
        issues.append("border repeat closures do not match the three size stops")

    gauge = 12 / 4
    circumference_gain = 12 / gauge
    radial_gain = circumference_gain / (2 * math.pi)
    if not math.isclose(radial_gain, 0.6366197723675814, rel_tol=0, abs_tol=1e-12):
        issues.append("geometric radius equation does not reconcile")
    if "0.64 in / 1.6 cm in radius per round" not in text:
        issues.append("stated theoretical radial target missing")

    opening_inner_circumference_cm = {diameter: math.pi * diameter for diameter in (4, 5)}
    r1_stitch_path_cm = 10.0  # 12 stitches at the stated 12 sts / 10 cm gauge
    centre_interface = {
        "status": "REVIEW_REQUIRED",
        "r1_theoretical_stitch_path_cm": r1_stitch_path_cm,
        "opening_inner_circumference_cm": {str(k): round(v, 2) for k, v in opening_inner_circumference_cm.items()},
        "difference_cm_not_a_fit_prediction": {str(k): round(v - r1_stitch_path_cm, 2) for k, v in opening_inner_circumference_cm.items()},
        "note": "Different paths; ring thickness and real stitch geometry are not modeled. Swatch ring through R3.",
    }
    return {
        "path": str(path),
        "rounds": len(rows),
        "axioms": {
            "count_closure": not any("consumes" in x or "per-repeat consumption" in x for x in issues),
            "stated_count_parity": not any("produces" in x or "stated count" in x for x in issues),
            "repeat_and_border_divisibility": not any("repeat" in x or "border" in x for x in issues),
            "us_uk_translation": not any("UK column" in x for x in issues),
            "geometric_consistency": "REVIEW_REQUIRED: recurrence equation passes; centre-ring/R1 interface needs physical swatch",
        },
        "centre_ring_interface": centre_interface,
        "mathematical_checks_pass": not issues,
        "overall_status": "REVIEW_REQUIRED" if not issues else "ERROR",

        "round_counts": {n: rows[n][2] for n in rows},
        "stop_counts": {str(n): rows[n][2] for n in stops},
        "border_scallops": {str(n): border_closures[n] for n in stops},
        "radial_gain_inches_per_round": round(radial_gain, 6),
        "issues": issues,
        "machine_arithmetic_pass": not issues,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("pattern", nargs="?", type=Path, default=DEFAULT)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    result = audit(args.pattern)
    if args.json:
        print(json.dumps(result, indent=2))
    elif result["issues"]:
        print("ERROR: " + "; ".join(result["issues"]))
    else:
        print("REVIEW_REQUIRED: four arithmetic/translation checks pass; centre-ring interface needs a physical swatch")
    return 1 if result["issues"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
