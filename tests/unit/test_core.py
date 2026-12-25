"""Unit tests for the core package (spec §4)."""

from crochet_checker.core import (
    EngineTrace,
    FinalVerdict,
    Finding,
    Status,
    VerificationResult,
    input_hash,
)


def test_core_reexports_canonical_models():
    from crochet_checker.verification.models import EngineTrace as CanonicalTrace

    assert EngineTrace is CanonicalTrace


def test_verdicts_are_exactly_three():
    values = {v.value for v in FinalVerdict}
    assert values == {
        "MACHINE_VERIFIED_PASS",
        "MACHINE_VERIFIED_FAIL",
        "MACHINE_VERIFICATION_INCOMPLETE",
    }


def test_verification_result_from_trace():
    trace = EngineTrace(
        pattern_id="p1",
        status=Status.VERIFIED_PASS.value,
        starting_count=0,
        ending_count=6,
        findings=[Finding("F1", "R1", "rule", "error", "msg")],
    )
    result = VerificationResult.from_trace(trace)
    assert result.passed is True
    assert result.pattern_id == "p1"
    assert len(result.findings) == 1
    d = result.to_dict()
    assert d["status"] == "VERIFIED_PASS"


def test_verification_result_not_passed_on_incomplete():
    trace = EngineTrace(pattern_id="p2", status=Status.NOT_VERIFIED.value)
    result = VerificationResult.from_trace(trace)
    assert result.passed is False


def test_input_hash_is_stable():
    assert input_hash("R1: mr 6") == input_hash("R1: mr 6")
    assert input_hash("R1: mr 6") != input_hash("R1: mr 7")
