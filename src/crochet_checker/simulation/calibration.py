"""Calibration gates for Etsy-oriented crochet simulation outputs.

This module does not implement a yarn/fabric physics solver. It records whether
measurements are assumptions or sample-derived, applies measured gauge to the
existing geometric estimator, and keeps fit/safety/correctness claims disabled.
Optional adaptive corrections use only reviewed feedback for the same pattern
revision and measured material profile.
"""
from __future__ import annotations

from enum import Enum
import hashlib
import json
import math
from typing import Literal

from pydantic import BaseModel, Field, model_validator

from ..model.pattern import Pattern
from ..visualization.measurements import PatternMeasurements, StitchDimensions, measure_pattern
from .adaptive import (
    AdaptiveCalibrationProfile,
    AdaptiveCalibrationStore,
    AdaptiveMeasurementFeedback,
)
from .assembly_map import written_assembly
from .stitch_sim import simulate_stitches


class MeasurementMode(str, Enum):
    ASSUMED = "assumed"
    MEASURED = "measured"


class CalibrationSample(BaseModel):
    """One measured gauge swatch associated with a particular material setup."""

    sample_id: str = Field(min_length=1)
    pattern_id: str = Field(min_length=1)
    yarn_fibre: str = Field(min_length=1)
    yarn_weight: str = Field(min_length=1)
    hook_size_mm: float = Field(gt=0)
    swatch_stitches: int = Field(gt=0)
    swatch_rows: int = Field(gt=0)
    measured_width_mm: float = Field(gt=0)
    measured_height_mm: float = Field(gt=0)
    sample_mass_g: float = Field(gt=0)
    conditioning: str = Field(min_length=1)
    accepted_dimension_error_mm: float = Field(gt=0)
    yarn_diameter_mm: float | None = Field(default=None, gt=0)
    yarn_linear_density_g_per_m: float | None = Field(default=None, gt=0)
    axial_stiffness_n_per_mm: float | None = Field(default=None, gt=0)
    bending_stiffness_n_mm: float | None = Field(default=None, gt=0)
    tension_n: float | None = Field(default=None, gt=0)

    def stitch_dimensions(self) -> StitchDimensions:
        """Return dimensions measured from this swatch, not from a yarn label."""
        return StitchDimensions(
            width_mm=self.measured_width_mm / self.swatch_stitches,
            height_mm=self.measured_height_mm / self.swatch_rows,
        )


class SimulationInputs(BaseModel):
    """Inputs for the current geometric estimator's assumed/measured modes."""

    mode: MeasurementMode = MeasurementMode.ASSUMED
    calibration: CalibrationSample | None = None
    pattern_id: str | None = None
    pattern_version: str | None = None
    target_measurements_mm: dict[str, float] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_mode(self):
        if self.mode == MeasurementMode.MEASURED and self.calibration is None:
            raise ValueError("measured mode requires a CalibrationSample")
        if self.mode == MeasurementMode.MEASURED and self.pattern_id:
            if self.calibration and self.calibration.pattern_id != self.pattern_id:
                raise ValueError("calibration pattern_id must match the requested pattern_id")
        if self.pattern_id is not None and not self.pattern_id.strip():
            raise ValueError("pattern_id must not be blank")
        if self.pattern_version is not None and not self.pattern_version.strip():
            raise ValueError("pattern_version must not be blank")
        for name, value in self.target_measurements_mm.items():
            if not name.strip() or not math.isfinite(value) or value <= 0:
                raise ValueError("target measurements must have names and finite positive values")
        return self


class SimulationReadiness(BaseModel):
    """Claim gates and diagnostics; not a product-safety or pattern certificate."""

    mode: MeasurementMode
    measurement_basis: str
    geometry_model_available: bool
    physical_solver_available: Literal[False] = False
    dimension_estimates_available: bool = False
    fit_estimate_available: Literal[False] = False
    pattern_correctness_certified: Literal[False] = False
    product_safety_certified: Literal[False] = False
    collection_certified: Literal[False] = False
    independent_validation: Literal[False] = False
    adaptive_learning_enabled: bool = False
    adaptive_correction_applied: bool = False
    adaptive_profile_id: str | None = None
    adaptive_width_observations: int = 0
    adaptive_height_observations: int = 0
    written_stitch_count: int = 0
    written_piece_joins: int = 0
    warnings: list[str] = Field(default_factory=list)


def assess_simulation_readiness(pattern: Pattern, inputs: SimulationInputs) -> SimulationReadiness:
    """Describe available written geometry and block unsupported claims.

    This is a preflight report. It does not run physical mechanics or replace
    the repository's arithmetic, construction, or safety validators.
    """
    requested_id = inputs.pattern_id or pattern.metadata.pattern_id
    if inputs.mode == MeasurementMode.MEASURED and inputs.calibration and requested_id:
        if inputs.calibration.pattern_id != requested_id:
            raise ValueError("calibration pattern_id must match the requested pattern_id")
    stitch_map = simulate_stitches(pattern)
    assembly = written_assembly(pattern)
    warnings = [
        "The current simulator maps written stitch order and generic shape meshes; it does not solve calibrated yarn/fabric mechanics.",
        "Do not use this report as a product-safety, pattern-correctness, fit, or Etsy certification.",
    ]
    extra_stitch_notes = [note for note in stitch_map.notes if note != stitch_map.notes[0]]
    warnings.extend(extra_stitch_notes)
    if assembly.unnamed:
        warnings.append("Some written assembly lines do not resolve to two named pieces; those joins were not inferred.")
    if inputs.mode == MeasurementMode.ASSUMED:
        warnings.append("Assumed mode is unitless/geometric; it must not be presented as measured dimensions or fit.")
        basis = "assumed worsted defaults"
        dimensions_available = False
    else:
        sample = inputs.calibration
        assert sample is not None  # enforced by SimulationInputs
        basis = f"measured swatch {sample.sample_id} ({sample.conditioning})"
        dimensions_available = True
        warnings.append(
            "Measured mode scales the geometric estimate from one supplied swatch; "
            "the output is not independently validated and does not predict fit."
        )
        warnings.append(
            "The accepted dimension-error value is user-supplied metadata; no comparison against a held-out physical sample was run."
        )
    return SimulationReadiness(
        mode=inputs.mode,
        measurement_basis=basis,
        geometry_model_available=bool(stitch_map.stitches),
        dimension_estimates_available=dimensions_available,
        written_stitch_count=stitch_map.stitch_count,
        written_piece_joins=len(assembly.edges),
        warnings=warnings,
    )


class SimulationEstimate(BaseModel):
    """Measurements paired with provenance and claim limitations."""

    measurements: PatternMeasurements | None = None
    readiness: SimulationReadiness
    adaptation: AdaptiveCalibrationProfile | None = None


def pattern_revision_signature(pattern: Pattern) -> str:
    """Hash the parsed source revision without storing its text in feedback."""
    source = pattern.source_text.replace("\r\n", "\n").replace("\r", "\n")
    if source.strip():
        canonical = "\n".join(line.rstrip() for line in source.splitlines()).strip()
    else:
        payload = pattern.model_dump(mode="json")
        metadata = payload.get("metadata", {})
        metadata.pop("created_at", None)
        metadata.pop("updated_at", None)
        canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def calibration_signature(sample: CalibrationSample) -> str:
    """Hash the measured material/gauge setup without retaining its sample ID."""
    dimensions = sample.stitch_dimensions()
    profile = {
        "yarn_fibre": " ".join(sample.yarn_fibre.casefold().split()),
        "yarn_weight": " ".join(sample.yarn_weight.casefold().split()),
        "hook_size_mm": round(sample.hook_size_mm, 6),
        "stitch_width_mm": round(dimensions.width_mm, 6),
        "stitch_height_mm": round(dimensions.height_mm, 6),
        "swatch_stitches": sample.swatch_stitches,
        "swatch_rows": sample.swatch_rows,
        "measured_width_mm": round(sample.measured_width_mm, 6),
        "measured_height_mm": round(sample.measured_height_mm, 6),
        "sample_mass_g": round(sample.sample_mass_g, 6),
        "conditioning": " ".join(sample.conditioning.casefold().split()),
        "yarn_diameter_mm": sample.yarn_diameter_mm,
        "yarn_linear_density_g_per_m": sample.yarn_linear_density_g_per_m,
        "axial_stiffness_n_per_mm": sample.axial_stiffness_n_per_mm,
        "bending_stiffness_n_mm": sample.bending_stiffness_n_mm,
        "tension_n": sample.tension_n,
    }
    canonical = json.dumps(profile, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _apply_adaptive_correction(
    measurements: PatternMeasurements,
    profile: AdaptiveCalibrationProfile,
) -> PatternMeasurements:
    """Apply profile factors consistently to the existing geometry estimate."""
    width_factor = profile.applied_width_factor
    height_factor = profile.applied_height_factor
    updated_rounds = []
    for round_measurement in measurements.round_measurements:
        updates: dict[str, float] = {}
        if width_factor is not None:
            updates["radius_mm"] = round_measurement.radius_mm * width_factor
            updates["circumference_mm"] = round_measurement.circumference_mm * width_factor
        if height_factor is not None:
            updates["height_mm"] = round_measurement.height_mm * height_factor
        updated_rounds.append(round_measurement.model_copy(update=updates))
    updates = {"round_measurements": updated_rounds}
    if width_factor is not None:
        updates.update(
            max_radius_mm=measurements.max_radius_mm * width_factor,
            max_circumference_mm=measurements.max_circumference_mm * width_factor,
            max_diameter_inches=measurements.max_diameter_inches * width_factor,
        )
    if height_factor is not None:
        updates.update(
            total_height_mm=measurements.total_height_mm * height_factor,
            total_height_inches=measurements.total_height_inches * height_factor,
        )
    return measurements.model_copy(update=updates)


def estimate_pattern(
    pattern: Pattern,
    inputs: SimulationInputs | None = None,
    *,
    adaptive_store: AdaptiveCalibrationStore | None = None,
) -> SimulationEstimate:
    """Estimate geometry from a swatch, optionally applying reviewed feedback.

    Adaptive corrections are opt-in and only match the exact pattern ID,
    pattern version, and measured material/gauge profile. Assumed mode never
    uses learned numerical adjustments.
    """
    inputs = inputs or SimulationInputs()
    requested_id = inputs.pattern_id or pattern.metadata.pattern_id
    requested_version = inputs.pattern_version or pattern.metadata.version
    measurements = None
    if inputs.mode == MeasurementMode.MEASURED:
        sample = inputs.calibration
        assert sample is not None
        if requested_id and sample.pattern_id != requested_id:
            raise ValueError("calibration pattern_id must match the requested pattern_id")
        measurements = measure_pattern(pattern, sample.stitch_dimensions())
    readiness = assess_simulation_readiness(pattern, inputs)
    adaptation = None

    if adaptive_store is not None:
        readiness_updates: dict[str, object] = {"adaptive_learning_enabled": True}
        if inputs.mode != MeasurementMode.MEASURED:
            readiness_updates["warnings"] = readiness.warnings + [
                "Adaptive size corrections are disabled in assumed mode; provide a measured swatch and stable pattern ID."
            ]
        elif not requested_id:
            readiness_updates["warnings"] = readiness.warnings + [
                "Adaptive size corrections require an explicit stable pattern_id; no profile was loaded."
            ]
        else:
            assert inputs.calibration is not None and measurements is not None
            signature = calibration_signature(inputs.calibration)
            adaptation = adaptive_store.profile(
                requested_id,
                requested_version,
                pattern_revision_signature(pattern),
                signature,
            )
            if adaptation is None:
                readiness_updates["warnings"] = readiness.warnings + [
                    "No confirmed adaptive feedback exists for this exact pattern revision and material profile."
                ]
            else:
                readiness_updates.update(
                    adaptive_profile_id=adaptation.profile_id,
                    adaptive_width_observations=adaptation.width_observation_count,
                    adaptive_height_observations=adaptation.height_observation_count,
                    warnings=readiness.warnings + adaptation.warnings,
                )
                if adaptation.is_active:
                    measurements = _apply_adaptive_correction(measurements, adaptation)
                    readiness_updates["adaptive_correction_applied"] = True
        readiness = readiness.model_copy(update=readiness_updates)

    return SimulationEstimate(
        measurements=measurements,
        readiness=readiness,
        adaptation=adaptation,
    )


def record_measurement_feedback(
    pattern: Pattern,
    inputs: SimulationInputs,
    store: AdaptiveCalibrationStore,
    *,
    specimen_id: str,
    measurement_protocol: str,
    confirmed_by_user: bool,
    observed_max_width_mm: float | None = None,
    observed_total_height_mm: float | None = None,
) -> AdaptiveMeasurementFeedback:
    """Record a completed item's measured dimensions for future bounded updates.

    `observed_max_width_mm` is the finished sample's maximum width/diameter;
    `observed_total_height_mm` is its relaxed total height. At least one is
    required. The source prediction is recomputed without an existing adaptive
    factor so repeated updates do not compound or drift.
    """
    if not confirmed_by_user:
        raise ValueError("recording adaptive feedback requires explicit user confirmation")
    if inputs.mode != MeasurementMode.MEASURED or inputs.calibration is None:
        raise ValueError("adaptive feedback requires measured-swatch mode")
    pattern_id = inputs.pattern_id or pattern.metadata.pattern_id
    if not pattern_id:
        raise ValueError("adaptive feedback requires a stable pattern_id")
    pattern_version = inputs.pattern_version or pattern.metadata.version
    baseline = estimate_pattern(pattern, inputs)
    if baseline.measurements is None:
        raise ValueError("a baseline dimensional estimate is unavailable for this pattern")

    return store.record(
        AdaptiveMeasurementFeedback(
            specimen_id=specimen_id,
            pattern_id=pattern_id,
            pattern_version=pattern_version,
            pattern_revision_signature=pattern_revision_signature(pattern),
            calibration_signature=calibration_signature(inputs.calibration),
            predicted_max_width_mm=(
                baseline.measurements.max_radius_mm * 2
                if observed_max_width_mm is not None
                else None
            ),
            observed_max_width_mm=observed_max_width_mm,
            predicted_total_height_mm=(
                baseline.measurements.total_height_mm
                if observed_total_height_mm is not None
                else None
            ),
            observed_total_height_mm=observed_total_height_mm,
            measurement_protocol=measurement_protocol,
            confirmed_by_user=True,
        )
    )
