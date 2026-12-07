"""Calibration gates for Etsy-oriented crochet simulation outputs.

This module does not implement a yarn/fabric physics solver. It records whether
measurements are assumptions or sample-derived, applies measured gauge to the
existing geometric estimator, and keeps fit/safety/correctness claims disabled.
"""
from __future__ import annotations

from enum import Enum
import math
from typing import Literal

from pydantic import BaseModel, Field, model_validator

from ..model.pattern import Pattern
from ..visualization.measurements import PatternMeasurements, StitchDimensions, measure_pattern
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
    target_measurements_mm: dict[str, float] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_mode(self):
        if self.mode == MeasurementMode.MEASURED and self.calibration is None:
            raise ValueError("measured mode requires a CalibrationSample")
        if self.mode == MeasurementMode.MEASURED and self.pattern_id:
            if self.calibration and self.calibration.pattern_id != self.pattern_id:
                raise ValueError("calibration pattern_id must match the requested pattern_id")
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


def estimate_pattern(pattern: Pattern, inputs: SimulationInputs | None = None) -> SimulationEstimate:
    """Estimate geometry using assumptions or an explicit measured swatch.

    This wraps the existing measurement engine. It does not simulate fabric
    mechanics, deformation, stuffing, contact, or fit.
    """
    inputs = inputs or SimulationInputs()
    requested_id = inputs.pattern_id or pattern.metadata.pattern_id
    measurements = None
    if inputs.mode == MeasurementMode.MEASURED:
        sample = inputs.calibration
        assert sample is not None
        if requested_id and sample.pattern_id != requested_id:
            raise ValueError("calibration pattern_id must match the requested pattern_id")
        measurements = measure_pattern(pattern, sample.stitch_dimensions())
    return SimulationEstimate(
        measurements=measurements,
        readiness=assess_simulation_readiness(pattern, inputs),
    )
