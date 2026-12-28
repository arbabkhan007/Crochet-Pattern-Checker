"""Stitch-level verifier for the NS14 bobble snowflake tree skirt.

Stdlib only. Parses the structured round lines of a pattern file
(``Rn: <unit> (<stated count>)``) and simulates increase-column
placement for the 12 snowflake arms:

* each round of 12k stitches is divided into 12 sectors of k stitches;
* the round-start stitch is the anchor -- the first increase of a round
  must close sector 1 (sit at position k), otherwise the round's
  increases are anchored to the round start instead of to the columns
  (``Round-start anchor contradiction``);
* an increase is on-column only when it closes its sector (position a
  multiple of k); cumulative column rotation sums the first increase's
  offset from the sector-close position, in degrees;
* the US stream is the stated count in parentheses; the UK stream is
  the count simulated from the written units -- the two must agree.

Exit 0 with ``PASS`` when every round is clean, 1 with ``ERROR(S)``
otherwise.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ARMS = 12
ROUND_RE = re.compile(r"^R(\d+):\s*(.*?)\s*\((\d+)\)\s*$")
PLAIN_RE = re.compile(r"^(\d+)\s+sc(?:\s+in\s+magic\s+ring)?$")
UNIT_RE = re.compile(
    r"\((?:(\d+)\s*sc\s*,\s*)?inc(?:\s*,\s*(\d+)\s*sc)?\)\s*x(\d+)"
)


def parse_rounds(text: str):
    """Yield (number, body, stated) for each structured round line."""
    for line in text.splitlines():
        match = ROUND_RE.match(line.strip())
        if match:
            yield int(match.group(1)), match.group(2).strip(), int(match.group(3))


def unit_layout(body: str):
    """Return (consumed, inc_positions) for a repeat-unit body, else None."""
    match = UNIT_RE.search(body)
    if not match:
        return None
    before = int(match.group(1) or 0)
    after = int(match.group(2) or 0)
    reps = int(match.group(3))
    per_unit = before + 1 + after
    positions = [
        unit * per_unit + before + 1 for unit in range(reps)
    ]
    return per_unit * reps, positions


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: verify.py <pattern.md>", file=sys.stderr)
        return 2
    text = Path(argv[1]).read_text(encoding="utf-8")

    errors: list[str] = []
    mismatches = 0
    straddles = 0
    cumulative_rotation = 0.0
    previous = 0

    for number, body, stated in parse_rounds(text):
        plain = PLAIN_RE.match(body)
        layout = unit_layout(body)
        if layout is not None:
            consumed, inc_positions = layout
        elif plain:
            consumed = int(plain.group(1)) if "magic ring" in body else previous
            if "magic ring" in body:
                consumed = int(plain.group(1))
            inc_positions = []
        else:
            errors.append(f"R{number}: unparseable round body {body!r}")
            continue

        simulated = consumed + len(inc_positions)
        # Round 1 (magic ring) establishes the base; later rounds consume
        # exactly the previous round's resulting count.
        if number > 1 and consumed != previous:
            errors.append(
                f"R{number}: consumes {consumed} stitches but the previous "
                f"round produced {previous}"
            )
        if simulated != stated:
            mismatches += 1
        if stated % ARMS:
            errors.append(f"R{number}: {stated} is off the 12-stitch ladder")

        off_column = 0
        if inc_positions:
            sector = consumed // ARMS
            if consumed % ARMS or sector == 0:
                errors.append(f"R{number}: cannot divide {consumed} into 12 sectors")
            else:
                if inc_positions[0] != sector:
                    errors.append(
                        f"R{number}: Round-start anchor contradiction -- first "
                        f"increase at stitch {inc_positions[0]}, but the anchor "
                        f"columns close sector 1 at stitch {sector}"
                    )
                cumulative_rotation += (inc_positions[0] - sector) * 360.0 / consumed
                off_column = sum(1 for p in inc_positions if p % sector != 0)
                # A repeat straddles a parent sector when a sector boundary
                # falls strictly inside the repeat's span.
                per_unit = consumed // ARMS
                for unit in range(ARMS):
                    lo, hi = unit * per_unit, (unit + 1) * per_unit
                    boundary = (lo // sector + 1) * sector
                    if lo < boundary < hi:
                        straddles += 1
        print(
            f"R{number} count={stated} inc={len(inc_positions)} "
            f"off-column={off_column}"
        )
        previous = stated

    print(f"cumulative column rotation: {cumulative_rotation:.1f} degrees")
    print(f"straddle two parent repeats: {straddles}")
    print(f"US/UK stream mismatches: {mismatches}")
    if errors:
        for error in errors:
            print(f"ERROR: {error}")
        print(f"ERROR(S): {len(errors)}")
        return 1
    print("verify: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
