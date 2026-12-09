"""Adaptive size corrections require repeated, reviewed physical feedback."""

from pathlib import Path

import pytest
from pydantic import ValidationError

from crochet_checker.parser.parser import parse_pattern
from crochet_checker.simulation import (
    AdaptiveCalibrationStore,
    AdaptivePolicy,
    MeasurementMode,
    SimulationInputs,
    calibration_signature,
    estimate_pattern,
    pattern_revision_signature,
    record_measurement_feedback,
)
from crochet_checker.simulation.calibration import CalibrationSample


SIMPLE_PATTERN = "Round 1: 6 sc into magic ring (6)\nRound 2: inc x 6 (12)\n"


def _pattern(text=SIMPLE_PATTERN):
    return parse_pattern(text)


def _sample(**updates):
    values = {
        "sample_id": "swatch-01",
        "pattern_id": "fixture-01",
        "yarn_fibre": "cotton",
        "yarn_weight": "DK #3",
        "hook_size_mm": 4.0,
        "swatch_stitches": 20,
        "swatch_rows": 20,
        "measured_width_mm": 100.0,
        "measured_height_mm": 100.0,
        "sample_mass_g": 3.0,
        "conditioning": "washed, dried flat, rested 24 h",
        "accepted_dimension_error_mm": 5.0,
    }
    values.update(updates)
    return CalibrationSample(**values)


def _inputs(sample=None, **updates):
    values = {
        "mode": MeasurementMode.MEASURED,
        "calibration": sample or _sample(),
        "pattern_id": "fixture-01",
        "pattern_version": "v1",
    }
    values.update(updates)
    return SimulationInputs(**values)


def _record(
    store,
    pattern,
    inputs,
    specimen,
    width_factor=1.1,
    height_factor=0.9,
    protocol="washed, rested 24 h; relaxed tape measure",
):
    baseline = estimate_pattern(pattern, inputs).measurements
    assert baseline is not None
    return record_measurement_feedback(
        pattern,
        inputs,
        store,
        specimen_id=specimen,
        measurement_protocol=protocol,
        confirmed_by_user=True,
        observed_max_width_mm=(baseline.max_radius_mm * 2 * width_factor),
        observed_total_height_mm=(baseline.total_height_mm * height_factor),
    )


def test_feedback_requires_explicit_confirmation_and_measured_mode(tmp_path: Path):
    pattern = _pattern()
    store = AdaptiveCalibrationStore(tmp_path / "adaptive.sqlite3")
    with pytest.raises(ValueError, match="confirmation"):
        record_measurement_feedback(
            pattern,
            _inputs(),
            store,
            specimen_id="piece-1",
            measurement_protocol="relaxed tape measure",
            confirmed_by_user=False,
            observed_max_width_mm=40,
        )
    with pytest.raises(ValueError, match="measured-swatch mode"):
        record_measurement_feedback(
            pattern,
            SimulationInputs(),
            store,
            specimen_id="piece-1",
            measurement_protocol="relaxed tape measure",
            confirmed_by_user=True,
            observed_max_width_mm=40,
        )


def test_three_independent_confirmed_specimens_enable_bounded_adaptation(tmp_path: Path):
    pattern = _pattern()
    inputs = _inputs()
    store = AdaptiveCalibrationStore(tmp_path / "adaptive.sqlite3")
    baseline = estimate_pattern(pattern, inputs).measurements
    assert baseline is not None

    _record(store, pattern, inputs, "piece-1", width_factor=1.08, height_factor=0.88)
    _record(store, pattern, inputs, "piece-2", width_factor=1.10, height_factor=0.90)
    before_threshold = estimate_pattern(pattern, inputs, adaptive_store=store)
    assert before_threshold.adaptation is not None
    assert before_threshold.adaptation.applied_width_factor is None
    assert before_threshold.readiness.adaptive_correction_applied is False

    _record(store, pattern, inputs, "piece-3", width_factor=1.16, height_factor=0.94)
    adapted = estimate_pattern(pattern, inputs, adaptive_store=store)
    assert adapted.measurements is not None
    assert adapted.adaptation is not None
    assert adapted.adaptation.status == "active"
    assert adapted.adaptation.applied_width_factor == pytest.approx(1.10)
    assert adapted.adaptation.applied_height_factor == pytest.approx(0.90)
    assert adapted.measurements.max_radius_mm == pytest.approx(baseline.max_radius_mm * 1.10)
    assert adapted.measurements.max_circumference_mm == pytest.approx(
        baseline.max_circumference_mm * 1.10
    )
    assert adapted.measurements.total_height_mm == pytest.approx(baseline.total_height_mm * 0.90)
    assert adapted.measurements.round_measurements[-1].height_mm == pytest.approx(
        baseline.round_measurements[-1].height_mm * 0.90
    )
    assert adapted.readiness.adaptive_correction_applied is True
    assert adapted.readiness.independent_validation is False
    assert adapted.readiness.fit_estimate_available is False
    assert adapted.adaptation.observation_count == 3
    assert len(store.list_feedback(
        "fixture-01",
        "v1",
        pattern_revision_signature(pattern),
        calibration_signature(inputs.calibration),
    )) == 3


def test_duplicate_specimen_and_unconfirmed_rows_cannot_train(tmp_path: Path):
    pattern = _pattern()
    inputs = _inputs()
    store = AdaptiveCalibrationStore(tmp_path / "adaptive.sqlite3")
    row = _record(store, pattern, inputs, "same-piece")
    with pytest.raises(ValueError, match="duplicate"):
        store.record(row.model_copy(update={"observation_id": "another-id"}))
    with pytest.raises(ValueError, match="user-confirmed"):
        store.record(row.model_copy(update={"observation_id": "unconfirmed", "confirmed_by_user": False}))


def test_out_of_range_candidate_is_reported_but_never_applied(tmp_path: Path):
    pattern = _pattern()
    inputs = _inputs()
    store = AdaptiveCalibrationStore(tmp_path / "adaptive.sqlite3")
    for index in range(3):
        _record(store, pattern, inputs, f"large-error-{index}", width_factor=1.25, height_factor=0.9)
    result = estimate_pattern(pattern, inputs, adaptive_store=store)
    assert result.adaptation is not None
    assert result.adaptation.status == "partial"
    assert result.adaptation.candidate_width_factor == pytest.approx(1.25)
    assert result.adaptation.applied_width_factor is None
    assert result.adaptation.applied_height_factor == pytest.approx(0.9)
    assert result.readiness.adaptive_correction_applied is True
    assert any("outside the permitted" in warning for warning in result.adaptation.warnings)


def test_feedback_is_isolated_by_source_revision_version_and_material_profile(tmp_path: Path):
    pattern = _pattern()
    inputs = _inputs()
    store = AdaptiveCalibrationStore(tmp_path / "adaptive.sqlite3")
    for index in range(3):
        _record(store, pattern, inputs, f"piece-{index}")

    same_id_new_source = _pattern(SIMPLE_PATTERN + "Round 3: sc around (12)\n")
    changed_version = estimate_pattern(
        pattern,
        inputs.model_copy(update={"pattern_version": "v2"}),
        adaptive_store=store,
    )
    changed_source = estimate_pattern(same_id_new_source, inputs, adaptive_store=store)
    changed_material = estimate_pattern(
        pattern,
        _inputs(_sample(hook_size_mm=5.0)),
        adaptive_store=store,
    )
    assert changed_version.adaptation is None
    assert changed_source.adaptation is None
    assert changed_material.adaptation is None


def test_assumed_mode_never_uses_adaptive_measurements(tmp_path: Path):
    pattern = _pattern()
    measured = _inputs()
    store = AdaptiveCalibrationStore(tmp_path / "adaptive.sqlite3")
    for index in range(3):
        _record(store, pattern, measured, f"piece-{index}")
    result = estimate_pattern(pattern, SimulationInputs(), adaptive_store=store)
    assert result.measurements is None
    assert result.adaptation is None
    assert result.readiness.adaptive_learning_enabled is True
    assert result.readiness.adaptive_correction_applied is False
    assert any("disabled in assumed mode" in warning for warning in result.readiness.warnings)


def test_observations_need_matched_pairs_and_finite_positive_values():
    with pytest.raises(ValidationError, match="supplied together"):
        from crochet_checker.simulation import AdaptiveMeasurementFeedback

        AdaptiveMeasurementFeedback(
            specimen_id="piece-1",
            pattern_id="fixture-01",
            pattern_version="v1",
            pattern_revision_signature="a" * 64,
            calibration_signature="b" * 64,
            predicted_max_width_mm=20,
            measurement_protocol="relaxed tape measure",
            confirmed_by_user=True,
        )


def test_forgetting_a_profile_removes_the_adaptation(tmp_path: Path):
    pattern = _pattern()
    inputs = _inputs()
    store = AdaptiveCalibrationStore(tmp_path / "adaptive.sqlite3")
    for index in range(3):
        _record(store, pattern, inputs, f"piece-{index}")
    assert estimate_pattern(pattern, inputs, adaptive_store=store).readiness.adaptive_correction_applied
    deleted = store.forget_profile(
        "fixture-01",
        "v1",
        pattern_revision_signature(pattern),
        calibration_signature(inputs.calibration),
    )
    assert deleted == 3
    assert store.profile(
        "fixture-01",
        "v1",
        pattern_revision_signature(pattern),
        calibration_signature(inputs.calibration),
    ) is None


def test_user_policy_is_recorded_and_changes_the_adaptation_gate(tmp_path: Path):
    pattern = _pattern()
    inputs = _inputs()
    policy = AdaptivePolicy(
        minimum_independent_specimens=3,
        min_correction_factor=0.95,
        max_correction_factor=1.05,
    )
    store = AdaptiveCalibrationStore(tmp_path / "adaptive.sqlite3", policy=policy)
    for index in range(3):
        _record(store, pattern, inputs, f"piece-{index}", width_factor=1.1, height_factor=0.9)
    result = estimate_pattern(pattern, inputs, adaptive_store=store)
    assert result.adaptation is not None
    assert result.adaptation.minimum_independent_specimens == 3
    assert result.adaptation.min_correction_factor == pytest.approx(0.95)
    assert result.adaptation.max_correction_factor == pytest.approx(1.05)
    assert result.adaptation.applied_width_factor is None
    assert result.adaptation.applied_height_factor is None
    assert result.adaptation.status == "review_required"


def test_mixed_measurement_protocols_block_adaptive_corrections(tmp_path: Path):
    pattern = _pattern()
    inputs = _inputs()
    store = AdaptiveCalibrationStore(tmp_path / "adaptive.sqlite3")
    for index in range(3):
        _record(
            store,
            pattern,
            inputs,
            f"piece-{index}",
            protocol=f"protocol-{index}",
        )
    result = estimate_pattern(pattern, inputs, adaptive_store=store)
    assert result.adaptation is not None
    assert result.adaptation.status == "review_required"
    assert result.adaptation.applied_width_factor is None
    assert result.adaptation.applied_height_factor is None
    assert result.readiness.adaptive_correction_applied is False
    assert any("inconsistent measurement protocols" in warning for warning in result.adaptation.warnings)


def test_adaptive_cli_records_measurements_and_emits_corrected_estimate(tmp_path: Path):
    import json

    from click.testing import CliRunner

    from crochet_checker.cli import cli

    pattern_file = tmp_path / "pattern.txt"
    pattern_file.write_text(SIMPLE_PATTERN, encoding="utf-8")
    sample = _sample()
    calibration_file = tmp_path / "calibration.json"
    calibration_file.write_text(
        json.dumps(sample.model_dump(mode="json")),
        encoding="utf-8",
    )
    pattern = _pattern()
    inputs = _inputs(sample, pattern_version=pattern.metadata.version)
    baseline = estimate_pattern(pattern, inputs).measurements
    assert baseline is not None
    store_path = tmp_path / "adaptive.sqlite3"
    runner = CliRunner()

    missing_confirmation = runner.invoke(
        cli,
        [
            "adaptive", "record", str(pattern_file), str(calibration_file),
            "--specimen-id", "cli-piece-1", "--protocol", "washed and rested",
            "--actual-width-mm", str(baseline.max_radius_mm * 2 * 1.1),
            "--store", str(store_path),
        ],
    )
    assert missing_confirmation.exit_code != 0

    for index in range(3):
        result = runner.invoke(
            cli,
            [
                "adaptive", "record", str(pattern_file), str(calibration_file),
                "--specimen-id", f"cli-piece-{index}", "--protocol", "washed and rested",
                "--actual-width-mm", str(baseline.max_radius_mm * 2 * 1.1),
                "--actual-height-mm", str(baseline.total_height_mm * 0.9),
                "--confirm", "--store", str(store_path),
            ],
        )
        assert result.exit_code == 0, result.output

    estimate = runner.invoke(
        cli,
        ["adaptive", "estimate", str(pattern_file), str(calibration_file), "--store", str(store_path)],
    )
    assert estimate.exit_code == 0, estimate.output
    payload = json.loads(estimate.output)
    assert payload["adaptation"]["status"] == "active"
    assert payload["readiness"]["adaptive_correction_applied"] is True


def test_measured_written_views_export_provenance_and_adaptation(tmp_path: Path):
    import json

    from crochet_checker.simulation.written_views import write_written_views

    pattern = _pattern()
    inputs = _inputs()
    store = AdaptiveCalibrationStore(tmp_path / "adaptive.sqlite3")
    for index in range(3):
        _record(store, pattern, inputs, f"piece-{index}")
    output = tmp_path / "views"
    views = write_written_views(
        pattern,
        output,
        "fixture",
        simulation_inputs=inputs,
        adaptive_store=store,
    )
    measurements = json.loads((output / "simulation_measurements.json").read_text())
    readiness = json.loads((output / "simulation_readiness.json").read_text())
    assert measurements["adaptive_profile"]["status"] == "active"
    assert readiness["adaptive_correction_applied"] is True
    assert readiness["adaptive_profile_id"] == views["estimate"].adaptation.profile_id
    assert (output / "shape_mesh.obj").is_file()
