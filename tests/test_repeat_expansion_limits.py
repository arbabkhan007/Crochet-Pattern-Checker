"""Audit C1/H3 regressions (Round 14).

C1: a short crafted input such as ``(sc) x 999999999`` used to expand
without bound and exhaust memory in both parsers and the canonical
engine. Repeat counts and total expanded steps are now capped before
expansion, and exceeding a cap is a clear, fast parse error.

H3: text with no countable stitches used to return PASS with a score of
100 from the web checker, while the canonical engine reported a parse
failure. The full-pattern surfaces (web, verdict API) now downgrade that
empty PASS to NEEDS_REVIEW with no score; ``validate_pattern`` keeps its
single-sentence fragment contract for the phrase-rule harness.
"""

import time

import pytest
from fastapi.testclient import TestClient

from crochet_checker.parser.parser import CrochetParser
from crochet_checker.parser.parser import ParseError as MainParseError
from crochet_checker.validation import validate_pattern
from crochet_checker.verification.engine import verify_text
from crochet_checker.verification.parser import ParseError as DslParseError
from crochet_checker.verification.parser import parse_pattern
from crochet_checker.web.app import app

client = TestClient(app)

STRESS_MAIN = "Round 1: (sc) x 999999999 (6)"
STRESS_MAIN_STAR = "Round 1: *sc, inc* 999999999 times (18)"
STRESS_DSL = "R1 end=6: (sc) * 999999999"


# --- C1: verification DSL parser -------------------------------------------


def test_dsl_huge_repeat_is_rejected_fast():
    start = time.monotonic()
    with pytest.raises(DslParseError, match="exceeds maximum"):
        parse_pattern(STRESS_DSL)
    assert time.monotonic() - start < 5


def test_dsl_nested_repeat_blowup_is_rejected():
    with pytest.raises(DslParseError, match="would exceed maximum"):
        parse_pattern("R1 end=1000000: ((sc) * 1000) * 1000")


def test_dsl_pattern_total_steps_cap():
    text = "\n".join(
        f"R{i} end={10000 * i}: (sc) * 10000" for i in range(1, 13)
    )
    with pytest.raises(DslParseError, match="more than 100000 steps"):
        parse_pattern(text)


def test_dsl_legit_repeats_still_parse():
    pattern = parse_pattern("R1 end=12: (sc) * 12")
    assert len(pattern.rounds[0].steps) == 12
    nested = parse_pattern("R1 end=24: ((sc, inc) * 6) * 2")
    assert len(nested.rounds[0].steps) == 24


# --- C1: main (legacy) parser ----------------------------------------------


def test_main_parser_huge_repeat_is_rejected_fast():
    start = time.monotonic()
    with pytest.raises(MainParseError, match="exceeds maximum"):
        CrochetParser().parse(STRESS_MAIN)
    assert time.monotonic() - start < 5


def test_main_parser_star_repeat_is_rejected():
    with pytest.raises(MainParseError, match="exceeds maximum"):
        CrochetParser().parse(STRESS_MAIN_STAR)


def test_main_parser_legit_repeat_still_expands():
    parsed = CrochetParser().parse("Round 1: (sc, inc) x 6 (18)")
    assert len(parsed.rounds[0].instructions[0].operations) == 12


# --- C1: canonical engine ---------------------------------------------------


def test_canonical_stress_input_is_fast_execution_error():
    start = time.monotonic()
    trace = verify_text(STRESS_MAIN)
    assert time.monotonic() - start < 5
    assert trace.status == "EXECUTION_ERROR"
    assert any("exceeds maximum" in f.message for f in trace.findings)


def test_canonical_legit_pattern_still_passes():
    trace = verify_text(
        "Round 1: 6 sc into magic ring (6)\n"
        "Round 2: inc x 6 (12)\n"
        "Round 3: (sc, inc) x 6 (18)\n"
    )
    assert trace.status == "VERIFIED_PASS"


# --- C1: web API ------------------------------------------------------------


def test_api_check_stress_input_is_fast_client_error():
    start = time.monotonic()
    response = client.post("/api/check", json={"pattern_text": STRESS_MAIN})
    assert time.monotonic() - start < 5
    assert response.status_code == 400
    assert "exceeds maximum" in response.json()["detail"]


# --- H3: nothing counted means NEEDS_REVIEW, never PASS/100 -----------------
# validate_pattern itself keeps its fragment contract (single-sentence
# phrase-rule checks rely on PASS-when-no-rule-fires); the empty-pattern
# downgrade is applied by the full-pattern surfaces: verdict and web.


def test_verdict_non_pattern_text_needs_review_without_score():
    from crochet_checker.verification.verdict import verify_pattern

    verdict = verify_pattern("hello this is not a pattern")
    assert verdict.status == "NEEDS_REVIEW"
    assert verdict.score is None
    assert any("No pattern instructions found" in w for w in verdict.warnings)


def test_verdict_legit_pattern_unchanged():
    from crochet_checker.verification.verdict import verify_pattern

    verdict = verify_pattern("Round 1: 6 sc in magic ring (6)")
    assert verdict.status == "PASS"
    assert verdict.score == 100


def test_validate_fragment_contract_unchanged():
    # The phrase-rule harness feeds single sentences through
    # validate_pattern; a corrected fragment still reports PASS there.
    report = validate_pattern("Hook: 5 mm.\n")
    assert report.overall_status == "PASS"


def test_api_check_non_pattern_text_needs_review_without_score():
    response = client.post(
        "/api/check", json={"pattern_text": "hello this is not a pattern"}
    )
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "NEEDS_REVIEW"
    assert body["score"] is None
    assert body["rounds"] == 0
