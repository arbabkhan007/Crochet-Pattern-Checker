"""Round-10 corpus branch tests (corpus.py).

Covers: location-in-message parse validation (266-267), programming-error
rejection (319-320), reference-exception fallback (339-340), production and
reference mismatch verdicts (351-355), non-directory corpus path (371-373),
empty required corpus (378-379), and both INVALID_FIXTURE paths (409 load
error, 413 schema error).

Two guards are exercised with patched collaborators and say so: the
production parser only raises ParseError from real input, so 319-320 patches
``parse_pattern`` to raise a programming error; likewise ``verify_independent``
never raises on real input, so 339-340 patches it to raise. Both pin the
documented fail-closed contract. Everything else uses real fixtures on disk.
"""

from __future__ import annotations

import json

import pytest

from crochet_checker.verification import corpus as corpus_module
from crochet_checker.verification.corpus import _compare, _production_dims, verify_corpus
from crochet_checker.verification.engine import verify_text
from crochet_checker.verification.fixtures import Fixture, generate_fixture, input_hash
from crochet_checker.verification.models import Status


def _fixture(fixture_id, text, expected, roots=None):
    return Fixture(
        fixture_id=fixture_id,
        input=text,
        input_hash=input_hash(text),
        engine_version="test",
        axiom_version="test",
        fixture_generation_method="independent_reference_verifier_v1",
        verification_status=Status.VERIFIED_PASS.value,
        expected=expected,
        expected_root_cause_relationships=roots or [],
    )


# ---------------------------------------------------------------------------
# ParseError location validation: declared location in message (266-267)
# ---------------------------------------------------------------------------

def test_compare_parse_error_location_in_message_passes():
    # fixture_id "aXR9b" puts "R9" inside the ParseError message text
    # ("aXR9b: malformed round header: ...") without a word-boundary round
    # token, exercising the in-message location evidence path.
    fx = _fixture(
        "aXR9b",
        "bogus line\n",
        {"status": "EXECUTION_ERROR", "per_round_endings": []},
        roots=[{"rule": "parse", "location": "R9"}],
    )
    result = _compare(fx)
    assert result.status == Status.VERIFIED_PASS.value, result.detail
    assert "(in message)" in result.detail


# ---------------------------------------------------------------------------
# Programming errors never satisfy an expected EXECUTION_ERROR (319-320)
# ---------------------------------------------------------------------------

def test_compare_programming_error_is_verified_fail(monkeypatch):
    def raising_parse(text, pid="pattern"):
        raise RuntimeError("synthetic programming error")

    monkeypatch.setattr(corpus_module, "parse_pattern", raising_parse)
    fx = _fixture(
        "fx-prog",
        "R1: mr 6\n",
        {"status": "EXECUTION_ERROR", "per_round_endings": []},
    )
    result = _compare(fx)
    assert result.status == Status.VERIFIED_FAIL.value
    assert result.actual_status == "UNEXPECTED_RUNTIMEERROR"
    assert "programming error" in result.detail


def test_compare_unclassified_exception_is_verified_fail(monkeypatch):
    class _UnclassifiedInputError(Exception):
        pass

    def raising_parse(text, pid="pattern"):
        raise _UnclassifiedInputError("synthetic unclassified failure")

    monkeypatch.setattr(corpus_module, "parse_pattern", raising_parse)
    fx = _fixture(
        "fx-unclassified",
        "R1: mr 6\n",
        {"status": "EXECUTION_ERROR", "per_round_endings": []},
    )
    result = _compare(fx)
    assert result.status == Status.VERIFIED_FAIL.value
    assert result.actual_status == "UNEXPECTED__UNCLASSIFIEDINPUTERROR"
    assert "not a controlled" in result.detail


# ---------------------------------------------------------------------------
# Reference exception -> guard skipped (339-340)
# ---------------------------------------------------------------------------

def test_compare_reference_exception_falls_back_to_production(monkeypatch):
    def raising_ref(text, pid="pattern"):
        raise RuntimeError("synthetic reference failure")

    monkeypatch.setattr(corpus_module, "verify_independent", raising_ref)
    fx = generate_fixture("fx-refraise", "R1: mr 6\nR2: sc *6\n")
    result = _compare(fx)
    assert result.status == Status.VERIFIED_PASS.value, result.detail


# ---------------------------------------------------------------------------
# Production mismatch -> VERIFIED_FAIL (351-352)
# ---------------------------------------------------------------------------

def test_compare_production_mismatch_is_verified_fail():
    fx = generate_fixture("fx-prodmismatch", "R1: mr 6\nR2: sc *6\n")
    fx.expected["ending_count"] = 999
    result = _compare(fx)
    assert result.status == Status.VERIFIED_FAIL.value
    assert result.detail.startswith("production mismatch:"), result.detail
    assert "ending_count" in result.detail


# ---------------------------------------------------------------------------
# Reference mismatch (production matches) -> NOT_VERIFIED (354-355)
#
# The productions and reference step dims genuinely differ in
# remaining_before semantics (the reference "remaining" is not the engine's
# available_before). A fixture whose expected steps carry the PRODUCTION
# values therefore matches production exactly but is not reproduced by the
# independent verifier -> NOT_VERIFIED, exactly as designed.
# ---------------------------------------------------------------------------

def test_compare_reference_mismatch_is_not_verified():
    text = "R1 end=6: mr 5\nR2: sc *5\n"
    fx = generate_fixture("fx-refmismatch", text)
    prod_steps = _production_dims(verify_text(text, pid="fx-refmismatch"))["steps"]
    fx.expected["steps"] = prod_steps
    result = _compare(fx)
    assert result.status == Status.NOT_VERIFIED.value, result.detail
    assert result.detail.startswith("expected block not validated"), result.detail


# ---------------------------------------------------------------------------
# verify_corpus: non-directory path (371-373), empty required (378-379),
# load-error INVALID_FIXTURE (409), schema-error INVALID_FIXTURE (413)
# ---------------------------------------------------------------------------

def test_verify_corpus_rejects_file_path(tmp_path):
    a_file = tmp_path / "not-a-dir.json"
    a_file.write_text("{}", encoding="utf-8")
    report = verify_corpus(a_file)
    assert report.present is True
    assert report.readable is False
    assert any("not a directory" in e for e in report.errors), report.errors
    assert report.statuses.get(Status.EXECUTION_ERROR.value) == 1


def test_verify_corpus_empty_required(tmp_path):
    report = verify_corpus(tmp_path)
    assert report.fixture_count == 0
    assert any("required corpus is empty" in e for e in report.errors), report.errors


def test_verify_corpus_load_error_is_invalid_fixture(tmp_path):
    (tmp_path / "broken.json").write_text("{not json", encoding="utf-8")
    report = verify_corpus(tmp_path)
    assert report.fixture_count == 1
    assert len(report.results) == 1
    result = report.results[0]
    assert result.fixture_id == "broken.json"
    assert result.status == Status.INVALID_FIXTURE.value
    assert result.detail.startswith("load error:"), result.detail


def test_verify_corpus_schema_error_is_invalid_fixture(tmp_path):
    fx = generate_fixture("fx-badschema", "R1: mr 6\n")
    data = fx.to_dict()
    data["input_hash"] = "0" * 64  # schema validation must reject this
    (tmp_path / "fx-badschema.json").write_text(
        json.dumps(data), encoding="utf-8"
    )
    report = verify_corpus(tmp_path)
    assert len(report.results) == 1
    result = report.results[0]
    assert result.fixture_id == "fx-badschema"
    assert result.status == Status.INVALID_FIXTURE.value
    assert "input_hash does not match" in result.detail, result.detail
    assert report.overall == Status.VERIFIED_FAIL.value


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(pytest.main([__file__, "-q"]))
