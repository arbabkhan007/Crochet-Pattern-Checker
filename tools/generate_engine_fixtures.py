"""Generate axiom-derived engine verification fixtures.

Run once to (re)create tests/verification/fixtures/*.json. Expected values come
from the INDEPENDENT reference verifier, never from the canonical engine.
"""

from __future__ import annotations

import os
from pathlib import Path

from crochet_checker.verification.fixtures import generate_fixture, save_fixture

FIXTURES = [
    ("fx_01_basic_ring", "R1: mr 6\nR2: sc *6\nR3: sc *6"),
    ("fx_02_increase", "R1: mr 6\nR2: inc *6"),
    ("fx_03_increase_group", "R1: mr 6\nR2: (sc, inc) *3"),
    ("fx_04_decrease", "R1: mr 12\nR2: (sc, dec) *4"),
    ("fx_05_spiral", "R1: mr 8\nR2[spiral]: sc *8\nR3[spiral]: inc *8"),
    ("fx_06_post", "R1: mr 4\nR2: fpdc *4"),
    ("fx_07_multi_into", "R1: mr 6\nR2: multi_into 3 *6"),
    ("fx_08_multi_across", "R1: mr 6\nR2: multi_across 3 5 *2"),
    ("fx_09_skip", "R1: mr 8\nR2: skip 2, sc *6"),
    ("fx_10_chain", "R1: mr 6\nR2: ch 1, sc *5"),
    ("fx_11_color", "R1: mr 6\nR2: cc, sc *5"),
    ("fx_12_invdec", "R1: mr 8\nR2: (sc *2, invdec) *2"),
    ("fx_13_nested_repeat", "R1: mr 10\nR2: ((sc, inc) *2, sc) *2"),
    ("fx_14_declared_ok", "R1 end=6: mr 6\nR2 end=6: sc *6"),
    ("fx_15_short_row", "R1: mr 6\nR2[short_row]: sc *3"),
    # Negative fixtures (engine MUST detect them); their expectations are still
    # independently derived, so verification_status stays VERIFIED_PASS.
    ("fx_16_unsupported", "R1: mr 6\nR2: frobnicate 3"),
    ("fx_17_declared_mismatch", "R1 end=99: mr 6\nR2: sc *6"),
]


def main() -> None:
    out = Path(__file__).resolve().parent.parent / "tests" / "verification" / "fixtures"
    out.mkdir(parents=True, exist_ok=True)
    for fid, text in FIXTURES:
        fx = generate_fixture(fid, text)
        save_fixture(fx, out / f"{fid}.json")
        print(f"{fid}: status={fx.expected.get('status')} ending={fx.expected.get('ending_count')} "
              f"verification={fx.verification_status}")


if __name__ == "__main__":
    main()
