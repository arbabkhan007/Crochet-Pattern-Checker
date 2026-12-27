"""Behaviour tests for the small verification façades and registries.

These modules (differential comparison, the independent reference
façades, the release-gate wrapper, axiom fixtures, the operation
registry, and the verdict score label) previously had little or no
direct coverage even though production entry points expose them.
"""

from types import SimpleNamespace

import pytest

PASSING_DSL = "R1 end=6: mr 6\nR2 end=12: inc *6\n"


def test_differential_check_agrees_on_passing_pattern():
    from crochet_checker.verification.differential import differential_check

    agree, differences = differential_check(PASSING_DSL)
    assert agree is True
    assert differences == []


def test_differential_check_agrees_on_failing_pattern():
    # Both implementations must fail identically on a wrong declared
    # count -- agreement means same status, steps, and findings.
    from crochet_checker.verification.differential import differential_check

    agree, _differences = differential_check("R1 end=6: mr 6\nR2 end=99: inc *6\n")
    assert agree is True


def test_reference_engine_facade_reexports_reference_verifier():
    from crochet_checker.verification import reference, reference_engine

    assert reference_engine.verify_independent is reference.verify_independent
    assert reference_engine.compare_normalized is reference.compare_normalized
    result = reference_engine.verify_independent(PASSING_DSL)
    assert result.status == "VERIFIED_PASS"
    assert result.ending_count == 12


def test_independent_parser_facade_parses_and_rejects():
    from crochet_checker.verification import independent_parser
    from crochet_checker.verification.reference import RefParseError

    pattern = independent_parser.ref_parse_pattern("R1 end=6: mr 6\n")
    assert len(pattern.rounds) == 1
    assert pattern.rounds[0].steps[0].name == "mr"
    assert pattern.rounds[0].steps[0].args["n"] == 6
    with pytest.raises(RefParseError):
        independent_parser.ref_parse_pattern("this is not a round\n")


def test_release_gate_none_verdict_is_incomplete_not_pass(monkeypatch):
    import crochet_checker.verification.release_gate as gate

    monkeypatch.setattr(
        gate, "run_gate",
        lambda **kwargs: SimpleNamespace(verdict=None),
    )
    assert gate.release_gate("corpus", "out") is gate.FinalVerdict.MACHINE_VERIFICATION_INCOMPLETE


def test_release_gate_string_and_enum_verdicts_pass_through(monkeypatch):
    import crochet_checker.verification.release_gate as gate

    monkeypatch.setattr(
        gate, "run_gate",
        lambda **kwargs: SimpleNamespace(verdict="MACHINE_VERIFIED_PASS"),
    )
    assert gate.release_gate("corpus", "out") is gate.FinalVerdict.MACHINE_VERIFIED_PASS

    monkeypatch.setattr(
        gate, "run_gate",
        lambda **kwargs: SimpleNamespace(verdict=gate.FinalVerdict.MACHINE_VERIFIED_FAIL),
    )
    assert gate.release_gate("corpus", "out") is gate.FinalVerdict.MACHINE_VERIFIED_FAIL


def test_generate_fixture_derives_expectations_from_reference():
    from crochet_checker.verification.fixtures import generate_fixture, validate_schema

    fx = generate_fixture("fx_pass", PASSING_DSL)
    assert fx.expected["status"] == "VERIFIED_PASS"
    assert fx.expected["per_round_endings"] == [6, 12]
    assert fx.expected_consumption == 6
    assert fx.expected_production == 12
    assert validate_schema(fx) == []


def test_validate_schema_reports_each_tampered_field():
    from crochet_checker.verification.fixtures import Fixture, generate_fixture, validate_schema

    base = generate_fixture("fx_pass", PASSING_DSL).to_dict()

    def errors_for(**changes):
        data = dict(base)
        data.update(changes)
        return validate_schema(Fixture.from_dict(data))

    assert any("input_hash" in e for e in errors_for(input_hash="0" * 64))
    assert any("verification_status" in e for e in errors_for(verification_status="BOGUS"))
    tampered = dict(base["expected"], status="BOGUS")
    assert any("expected.status" in e for e in errors_for(expected=tampered))
    tampered = dict(base["expected"], per_round_endings="six")
    assert any("per_round_endings" in e for e in errors_for(expected=tampered))


def test_fixture_save_load_roundtrip_and_missing_file(tmp_path):
    from crochet_checker.verification.fixtures import (
        generate_fixture,
        load_fixture,
        save_fixture,
    )

    fx = generate_fixture("fx_pass", PASSING_DSL)
    path = tmp_path / "fx.json"
    save_fixture(fx, path)
    loaded = load_fixture(path)
    assert loaded.fixture_id == "fx_pass"
    assert loaded.expected == fx.expected
    assert loaded.input_hash == fx.input_hash

    with pytest.raises(FileNotFoundError):
        load_fixture(tmp_path / "missing.json")


def test_operation_registry_lookup_aliases_and_leaf():
    from crochet_checker.verification.operations import (
        get_operation,
        is_supported,
        list_supported,
        normalize_name,
        registry_snapshot,
    )

    assert normalize_name("sc") == "sc"
    assert normalize_name("  SC ") == "sc"
    assert normalize_name("single crochet") == "sc"
    assert normalize_name("not_an_operation") is None
    assert get_operation("sc").name == "sc"
    assert get_operation("not_an_operation") is None
    assert is_supported("inc") is True
    assert is_supported("not_an_operation") is False
    assert "sc" in list_supported()
    assert get_operation("sc").is_leaf() is True
    # Structural operations (repeat/group) are not leaf stitch operations;
    # the remaining-stitch assertion (rem) is a leaf.
    assert get_operation("group").is_leaf() is False
    assert get_operation("rem").is_leaf() is True
    snapshot = registry_snapshot()
    assert snapshot["sc"]["consume"] == 1
    assert snapshot["sc"]["produce"] == 1
    assert snapshot["inc"]["produce"] == 2


def test_verdict_score_text_without_any_lines():
    from crochet_checker.verification.verdict import Verdict

    verdict = Verdict(status="NEEDS_REVIEW", score=None)
    assert verdict.score_text == "not scored"
    assert Verdict(status="PASS", score=100).score_text == "100/100"
