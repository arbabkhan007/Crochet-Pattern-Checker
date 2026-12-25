"""Integration tests for the application orchestrator and API (spec §16, §19).

Proves every entry point routes through the single authoritative engine and
that the full pipeline (engine → semantic → ambiguity → scoring → reports)
works end to end.
"""

import asyncio

from crochet_checker.api import check_pattern_sync
from crochet_checker.application import review_pattern


def test_review_pattern_positive():
    result = asyncio.run(review_pattern("R1: mr 6\nR2: sc *6", pid="t1"))
    assert result["engine_status"] == "VERIFIED_PASS"
    assert result["pattern_score"]["total"] > 0
    assert "json_report" in result
    assert "markdown_report" in result
    assert result["physical_testing"].startswith("NOT_PERFORMED")


def test_review_pattern_negative():
    result = asyncio.run(review_pattern("R1 end=10: mr 6\nR2: sc*6", pid="t2"))
    assert result["engine_status"] == "VERIFIED_FAIL"
    assert result["pattern_score"]["total"] <= 49


def test_review_pattern_malformed_never_passes():
    result = asyncio.run(review_pattern("R1: mr 6\nR2: (sc, inc *3", pid="t3"))
    assert result["engine_status"] == "EXECUTION_ERROR"
    assert result["pattern_score"]["verdict"] in ("FAIL", "INSUFFICIENT_INFORMATION")


def test_api_client_matches_application():
    via_api = check_pattern_sync("R1: mr 6\nR2: inc *6", pid="t4")
    via_app = asyncio.run(review_pattern("R1: mr 6\nR2: inc *6", pid="t4"))
    assert via_api["engine_status"] == via_app["engine_status"] == "VERIFIED_PASS"
    assert via_api["pattern_score"]["total"] == via_app["pattern_score"]["total"]


def test_ambiguous_text_is_not_an_engine_error():
    # Ambiguous prose is not DSL; the engine must not claim a pass for it.
    result = asyncio.run(
        review_pattern("Attach the head or as desired.", pid="t5")
    )
    assert result["engine_status"] != "VERIFIED_PASS"


# ---- V2 P0-4: single classification pass + canonical collection -----------

def test_review_pattern_classifies_exactly_once(monkeypatch):
    """classify_text must run ONCE per review (previously it ran directly and
    again inside consistency_findings, duplicating one source issue)."""
    import crochet_checker.application as app

    calls = []
    real = app.classify_text

    def counting(text):
        calls.append(text)
        return real(text)

    monkeypatch.setattr(app, "classify_text", counting)
    text = "R1: mr 6\nR2: sc *6\nR3: dec *3 or as desired\n"
    result = asyncio.run(app.review_pattern(text, pid="p-single"))
    assert len(calls) == 1, f"classify_text ran {len(calls)} times"
    # Exactly one record per classified issue in the canonical collection.
    ambiguous = [f for f in result["findings"] if f["rule_id"] == "SEM-AMBIGUOUS"]
    expected = sum(1 for i in real(text) if i.code == "SEM-AMBIGUOUS")
    assert len(ambiguous) == expected >= 1, (len(ambiguous), expected)


def test_review_findings_have_unique_canonical_identity(monkeypatch):
    """One source issue appears once: no duplicate (rule, classification,
    location, evidence, component) identities in a real review."""
    text = "R1: mr 6\nR2: sc *6\nR3: dec *3 or as desired\n"
    result = app_review(text)
    keys = [(f["rule_id"], f["classification"], f["source_location"],
             f["evidence"], f["component"])
            for f in result["findings"]]
    assert len(keys) == len(set(keys)), "duplicate canonical findings"


def app_review(text):
    from crochet_checker.application import review_pattern
    return asyncio.run(review_pattern(text, pid="p-dedup"))


def test_review_classified_issue_deducted_once():
    """A single classified issue produces a single canonical record, and the
    category deduction equals what ONE record earns — never doubled."""
    from crochet_checker.reporting.scoring import WEIGHTS
    text = "R1: mr 6\nR2: sc *6\nR3: dec *3 approximately\n"
    result = app_review(text)
    ambiguous = [f for f in result["findings"] if f["rule_id"] == "SEM-AMBIGUOUS"]
    assert len(ambiguous) == 1, [f["finding_id"] for f in ambiguous]
    # Expected deduction computed FROM THE CANONICAL RECORDS (each record
    # counted exactly once), mirroring the scoring rules:
    def _confirmed(f):
        # Classification is authoritative (defect fix): UNSUPPORTED /
        # AMBIGUITY / AMBIGUOUS / UNDERSPECIFIED / NOT_ASSESSED findings
        # are never confirmed errors, regardless of severity.
        if f["classification"] in ("UNSUPPORTED", "AMBIGUITY",
                                   "AMBIGUOUS", "UNDERSPECIFIED",
                                   "NOT_ASSESSED"):
            return False
        return f["classification"] == "CONFIRMED_ERROR" or f["severity"] == "error"
    bucket = [f for f in result["findings"]
              if f["category"] == "instruction_clarity"
              and not f["propagated"] and not f["supplementary"]]
    errors = [f for f in bucket if _confirmed(f)]
    warnings = [f for f in bucket if not _confirmed(f)
                and f["severity"] == "warning"]
    assert len(warnings) == 1, warnings          # the ambiguity, recorded once
    weight = WEIGHTS["instruction_clarity"]
    units = len(errors) + 0.5 * len(warnings)
    expected = round(weight - min(weight, units * (weight / 4.0)), 2)
    clarity = result["pattern_score"]["category_scores"]["instruction_clarity"]
    assert clarity == expected, (clarity, expected)
