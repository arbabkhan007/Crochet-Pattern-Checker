"""Calibration gates distinguish measured swatches from geometric assumptions."""

import pytest
from pydantic import ValidationError

from crochet_checker.parser.parser import parse_pattern
from crochet_checker.simulation.calibration import (
    CalibrationSample,
    MeasurementMode,
    SimulationInputs,
    assess_simulation_readiness,
    estimate_pattern,
)


SIMPLE_PATTERN = "Round 1: 6 sc into magic ring (6)\nRound 2: inc x 6 (12)\n"


def _sample(pattern_id="fixture-01"):
    return CalibrationSample(
        sample_id="swatch-01",
        pattern_id=pattern_id,
        yarn_fibre="cotton",
        yarn_weight="DK #3",
        hook_size_mm=4.0,
        swatch_stitches=20,
        swatch_rows=20,
        measured_width_mm=100.0,
        measured_height_mm=100.0,
        sample_mass_g=3.0,
        conditioning="washed, dried flat, rested 24 h",
        accepted_dimension_error_mm=5.0,
        yarn_diameter_mm=1.1,
    )


def test_assumed_mode_is_not_reported_as_physical_dimensions_or_fit():
    pattern = parse_pattern(SIMPLE_PATTERN)
    estimate = estimate_pattern(pattern, SimulationInputs(mode=MeasurementMode.ASSUMED))
    assert estimate.readiness.mode == MeasurementMode.ASSUMED
    assert estimate.measurements is None
    assert estimate.readiness.measurement_basis == "assumed worsted defaults"
    assert estimate.readiness.dimension_estimates_available is False
    assert estimate.readiness.fit_estimate_available is False
    assert estimate.readiness.product_safety_certified is False
    assert estimate.readiness.pattern_correctness_certified is False
    assert estimate.readiness.independent_validation is False
    assert estimate.readiness.written_stitch_count > 0
    assert any("unitless/geometric" in warning for warning in estimate.readiness.warnings)


def test_measured_mode_requires_sample_and_uses_its_swatch_dimensions():
    with pytest.raises(ValidationError, match="requires a CalibrationSample"):
        SimulationInputs(mode=MeasurementMode.MEASURED)
    pattern = parse_pattern(SIMPLE_PATTERN)
    estimate = estimate_pattern(
        pattern,
        SimulationInputs(mode=MeasurementMode.MEASURED, calibration=_sample()),
    )
    assert estimate.readiness.measurement_basis.startswith("measured swatch swatch-01")
    assert estimate.readiness.dimension_estimates_available is True
    assert estimate.readiness.fit_estimate_available is False
    assert estimate.readiness.independent_validation is False
    assert estimate.measurements.total_height_mm == pytest.approx(10.0)
    assert estimate.measurements.max_circumference_mm == pytest.approx(60.0)
    assert any("not independently validated" in warning for warning in estimate.readiness.warnings)


def test_measured_profile_must_match_requested_pattern_id():
    with pytest.raises(ValidationError, match="must match"):
        SimulationInputs(
            mode=MeasurementMode.MEASURED,
            pattern_id="NS16",
            calibration=_sample("NS09"),
        )


def test_readiness_does_not_turn_arithmetic_spot_checks_into_certification():
    pattern = parse_pattern(SIMPLE_PATTERN)
    report = assess_simulation_readiness(
        pattern,
        SimulationInputs(mode=MeasurementMode.MEASURED, calibration=_sample()),
    )
    assert report.physical_solver_available is False
    assert report.fit_estimate_available is False
    assert report.product_safety_certified is False
    assert report.collection_certified is False
    assert report.independent_validation is False
    assert any("does not solve calibrated yarn/fabric mechanics" in warning for warning in report.warnings)
