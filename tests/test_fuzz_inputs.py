"""Random-input robustness (Phase 5.3): bad text must never crash the
parsers or either checker. Seeded generation keeps runs reproducible.
"""

import random

from crochet_checker.parser.parser import CrochetParser
from crochet_checker.validation.validator import validate_pattern
from crochet_checker.verification.engine import verify_text

TOKENS = [
    "sc", "dc", "hdc", "tr", "ch", "sl st", "inc", "dec", "sc2tog",
    "1", "2", "6", "12", "0", "99", "x", "(", ")", "[", "]", "*",
    ",", ".", ":", "turn", "DO NOT TURN", "join", "BLO", "each st",
    "around", "MR", "Rnd", "Row", "the", "banana", "🧶", "{", "}",
    "-", "make", "2", "sts", "surface", "crochet",
]

EDGE_INPUTS = [
    "",
    "   \n\n  ",
    "((((((",
    "))))))",
    "sc " * 200,
    "Rnd 1: " + "sc " * 100,
    "\x00\x01\x02 binary-ish",
    "🧶🧶🧶",
    "Row 999: dec x 50 (1)",
    "(sc,) x",
    "x x x x",
    "DO NOT TURN DO NOT TURN DO NOT TURN",
    "Rnd 0: (sc 999999, inc) x 2 (3)",  # large counts, small repeat
    "* * *\n[ [ [\n] ] ]",
]


def _random_text(rng: random.Random) -> str:
    lines = []
    for _ in range(rng.randint(1, 6)):
        lines.append(" ".join(rng.choice(TOKENS) for _ in range(rng.randint(1, 12))))
    return "\n".join(lines)


def test_edge_inputs_do_not_crash():
    for text in EDGE_INPUTS:
        CrochetParser().parse(text)
        validate_pattern(text)


def test_random_inputs_do_not_crash_parsers_and_validator():
    rng = random.Random(20261227)
    for _ in range(100):
        text = _random_text(rng)
        CrochetParser().parse(text)
        validate_pattern(text)


def test_random_inputs_do_not_crash_canonical_engine():
    rng = random.Random(424242)
    for _ in range(30):
        verify_text(_random_text(rng))
