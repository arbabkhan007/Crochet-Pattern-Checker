"""Independent cross-check for the NS14 bobble snowflake tree skirt.

Shares no code with verify.py: this implementation expands each round's
written unit into an explicit stitch-symbol list (``S`` = single crochet,
``I`` = increase) by tokenizing the unit text, then walks the list
sector by sector. An increase is on-column only when it is the last
symbol of its sector; the expected column of the j-th increase is
sector j of 12.

Exit 0 with ``CROSS-CHECK PASSED`` when no round slips a column,
1 when any increase sits off-column.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ARMS = 12
ROUND_RE = re.compile(r"^R(\d+):\s*(.*?)\s*\(\d+\)\s*$")


def expand_round(body: str, previous_len: int) -> list[str]:
    """Expand one round body into a stitch-symbol list ('S'/'I')."""
    body = body.strip()
    if "magic ring" in body:
        count = int(re.match(r"(\d+)", body).group(1))
        return ["S"] * count
    unit_match = re.search(r"\(([^)]*)\)\s*x(\d+)", body)
    if unit_match:
        symbols: list[str] = []
        for token in unit_match.group(1).split(","):
            token = token.strip()
            if token == "inc":
                symbols.append("I")
            else:
                count_match = re.match(r"(\d+)\s*sc$", token)
                if not count_match:
                    raise ValueError(f"unrecognized unit token {token!r}")
                symbols.extend("S" * int(count_match.group(1)))
        return symbols * int(unit_match.group(2))
    plain_match = re.match(r"(\d+)\s+sc$", body)
    if plain_match:
        return ["S"] * int(plain_match.group(1))
    raise ValueError(f"unrecognized round body {body!r}")


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: crosscheck.py <pattern.md>", file=sys.stderr)
        return 2
    text = Path(argv[1]).read_text(encoding="utf-8")

    total_inc = 0
    off_column = 0
    slipped_rounds = 0
    previous_len = 0

    for line in text.splitlines():
        match = ROUND_RE.match(line.strip())
        if not match:
            continue
        number = int(match.group(1))
        body = match.group(2).strip()
        symbols = expand_round(body, previous_len)
        previous_len = len(symbols) + symbols.count("I")
        if len(symbols) % ARMS:
            continue
        sector = len(symbols) // ARMS
        if sector == 0:
            continue
        round_off = 0
        inc_index = 0
        for position, symbol in enumerate(symbols, start=1):
            if symbol != "I":
                continue
            total_inc += 1
            inc_index += 1
            # On-column: closes its own sector (position a multiple of the
            # sector size) and is the j-th increase in sector j.
            expected_sector = (position - 1) // sector + 1
            if position % sector != 0 or expected_sector != inc_index:
                round_off += 1
        off_column += round_off
        if round_off:
            slipped_rounds += 1
            print(f"R{number} slipped col: {round_off} increase(s) off-column")

    print(f"{'increases off-column':<25}: {off_column} of {total_inc}")
    print(f"rounds with a slipped col: {slipped_rounds}")
    if off_column:
        print("CROSS-CHECK FAILED")
        return 1
    print("CROSS-CHECK PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
