"""Opt-in, bounded learning from reviewed physical measurement feedback.

The model learns only numerical size residuals for the exact pattern revision
and measured material profile. It never changes parser rules, source code,
pattern instructions, safety checks, or certification status.
"""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import sqlite3
import statistics
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, Field, field_validator, model_validator

# Bump if either the baseline measurement engine or correction formula changes.
ADAPTIVE_ALGORITHM_VERSION = "written-size-median-ratio-v1"
MIN_INDEPENDENT_SPECIMENS = 3
MIN_CORRECTION_FACTOR = 0.8
MAX_CORRECTION_FACTOR = 1.2


class AdaptivePolicy(BaseModel):
    """User-adjustable heuristic gates; defaults are not validated standards."""

    minimum_independent_specimens: int = Field(
        default=MIN_INDEPENDENT_SPECIMENS,
        ge=MIN_INDEPENDENT_SPECIMENS,
    )
    min_correction_factor: float = Field(
        default=MIN_CORRECTION_FACTOR,
        gt=0,
        allow_inf_nan=False,
    )
    max_correction_factor: float = Field(
        default=MAX_CORRECTION_FACTOR,
        gt=0,
        allow_inf_nan=False,
    )

    @model_validator(mode="after")
    def validate_factor_range(self):
        if self.min_correction_factor >= self.max_correction_factor:
            raise ValueError("min_correction_factor must be less than max_correction_factor")
        if not self.min_correction_factor < 1.0 < self.max_correction_factor:
            raise ValueError("correction-factor limits must bracket 1.0")
        return self


class AdaptiveMeasurementFeedback(BaseModel):
    """A user-confirmed, independently made physical specimen measurement.

    Pattern text is intentionally not stored. The calibration signature is a
    one-way digest of the measured material/gauge setup.
    """

    observation_id: str = Field(default_factory=lambda: uuid4().hex, min_length=1)
    specimen_id: str = Field(min_length=1)
    pattern_id: str = Field(min_length=1)
    pattern_version: str = Field(min_length=1)
    pattern_revision_signature: str = Field(pattern=r"^[0-9a-f]{64}$")
    calibration_signature: str = Field(pattern=r"^[0-9a-f]{64}$")
    predicted_max_width_mm: float | None = None
    observed_max_width_mm: float | None = None
    predicted_total_height_mm: float | None = None
    observed_total_height_mm: float | None = None
    measurement_protocol: str = Field(min_length=5)
    confirmed_by_user: bool = False
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    algorithm_version: str = ADAPTIVE_ALGORITHM_VERSION

    @field_validator(
        "predicted_max_width_mm",
        "observed_max_width_mm",
        "predicted_total_height_mm",
        "observed_total_height_mm",
        mode="before",
    )
    @classmethod
    def dimensions_must_be_finite_and_positive(cls, value):
        if value is None:
            return value
        try:
            number = float(value)
        except (TypeError, ValueError) as exc:
            raise ValueError("measurement dimensions must be finite positive numbers") from exc
        if not math.isfinite(number) or number <= 0:
            raise ValueError("measurement dimensions must be finite positive numbers")
        return number

    @field_validator("specimen_id", "pattern_id", "pattern_version", "measurement_protocol")
    @classmethod
    def text_fields_must_not_be_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("value must not be blank")
        return value

    @field_validator("created_at")
    @classmethod
    def timestamp_must_be_timezone_aware(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("created_at must include a timezone")
        return value.astimezone(timezone.utc)

    @model_validator(mode="after")
    def validate_dimension_pairs(self):
        width_pair = (self.predicted_max_width_mm, self.observed_max_width_mm)
        height_pair = (self.predicted_total_height_mm, self.observed_total_height_mm)
        if (width_pair[0] is None) != (width_pair[1] is None):
            raise ValueError("max-width prediction and observation must be supplied together")
        if (height_pair[0] is None) != (height_pair[1] is None):
            raise ValueError("height prediction and observation must be supplied together")
        if width_pair[0] is None and height_pair[0] is None:
            raise ValueError("at least one observed dimension pair is required")
        if self.algorithm_version != ADAPTIVE_ALGORITHM_VERSION:
            raise ValueError("unsupported adaptive algorithm version")
        return self


class AdaptiveCalibrationProfile(BaseModel):
    """Auditable robust correction factors for one exact pattern/material key."""

    profile_id: str
    pattern_id: str
    pattern_version: str
    pattern_revision_signature: str
    calibration_signature: str
    algorithm_version: str = ADAPTIVE_ALGORITHM_VERSION
    minimum_independent_specimens: int = MIN_INDEPENDENT_SPECIMENS
    min_correction_factor: float = MIN_CORRECTION_FACTOR
    max_correction_factor: float = MAX_CORRECTION_FACTOR
    status: Literal["insufficient_data", "active", "partial", "review_required"]
    observation_count: int = 0
    width_observation_count: int = 0
    height_observation_count: int = 0
    candidate_width_factor: float | None = None
    applied_width_factor: float | None = None
    candidate_height_factor: float | None = None
    applied_height_factor: float | None = None
    warnings: list[str] = Field(default_factory=list)

    @property
    def is_active(self) -> bool:
        return self.applied_width_factor is not None or self.applied_height_factor is not None


class AdaptiveCalibrationStore:
    """Local SQLite store for opt-in, user-confirmed measurement feedback.

    Only reviewed measurements are accepted. Adaptation is recalculated from
    the stored examples on each query, so deleting feedback is immediately
    reflected. No network access or model training service is used.
    """

    def __init__(
        self,
        path: str | Path = ".crochet_learning/adaptive_measurements.sqlite3",
        *,
        policy: AdaptivePolicy | None = None,
    ):
        self.path = Path(path)
        self.policy = policy or AdaptivePolicy()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        connection = self._connect()
        try:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS adaptive_measurements (
                    observation_id TEXT PRIMARY KEY,
                    specimen_id TEXT NOT NULL,
                    pattern_id TEXT NOT NULL,
                    pattern_version TEXT NOT NULL,
                    pattern_revision_signature TEXT NOT NULL,
                    calibration_signature TEXT NOT NULL,
                    predicted_max_width_mm REAL,
                    observed_max_width_mm REAL,
                    predicted_total_height_mm REAL,
                    observed_total_height_mm REAL,
                    measurement_protocol TEXT NOT NULL,
                    confirmed_by_user INTEGER NOT NULL CHECK (confirmed_by_user = 1),
                    created_at TEXT NOT NULL,
                    algorithm_version TEXT NOT NULL,
                    UNIQUE(pattern_id, pattern_version, pattern_revision_signature, calibration_signature, algorithm_version, specimen_id)
                )
                """
            )
            connection.execute(
                """
                CREATE INDEX IF NOT EXISTS adaptive_profile_lookup
                ON adaptive_measurements(pattern_id, pattern_version, pattern_revision_signature, calibration_signature, algorithm_version)
                """
            )
            connection.commit()
        finally:
            connection.close()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path, timeout=10.0)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA busy_timeout = 10000")
        return connection

    def record(self, feedback: AdaptiveMeasurementFeedback) -> AdaptiveMeasurementFeedback:
        """Persist one independent physical specimen after explicit review."""
        if not feedback.confirmed_by_user:
            raise ValueError("only user-confirmed physical measurements can train adaptations")
        if feedback.algorithm_version != ADAPTIVE_ALGORITHM_VERSION:
            raise ValueError("unsupported adaptive algorithm version")
        values = feedback.model_dump(mode="json")
        connection = self._connect()
        try:
            connection.execute(
                """
                INSERT INTO adaptive_measurements (
                    observation_id, specimen_id, pattern_id, pattern_version,
                    pattern_revision_signature, calibration_signature,
                    predicted_max_width_mm, observed_max_width_mm,
                    predicted_total_height_mm, observed_total_height_mm,
                    measurement_protocol, confirmed_by_user, created_at, algorithm_version
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    values["observation_id"],
                    values["specimen_id"],
                    values["pattern_id"],
                    values["pattern_version"],
                    values["pattern_revision_signature"],
                    values["calibration_signature"],
                    values["predicted_max_width_mm"],
                    values["observed_max_width_mm"],
                    values["predicted_total_height_mm"],
                    values["observed_total_height_mm"],
                    values["measurement_protocol"],
                    int(values["confirmed_by_user"]),
                    values["created_at"],
                    values["algorithm_version"],
                ),
            )
            connection.commit()
        except sqlite3.IntegrityError as exc:
            connection.rollback()
            raise ValueError(
                "duplicate observation or specimen ID for this pattern/material profile"
            ) from exc
        finally:
            connection.close()
        return feedback

    def profile(
        self,
        pattern_id: str,
        pattern_version: str,
        pattern_revision_signature: str,
        calibration_signature: str,
    ) -> AdaptiveCalibrationProfile | None:
        """Return a bounded median-ratio model, or None when no feedback exists."""
        connection = self._connect()
        try:
            rows = connection.execute(
                """
                SELECT * FROM adaptive_measurements
                WHERE pattern_id = ? AND pattern_version = ? AND pattern_revision_signature = ? AND calibration_signature = ? AND algorithm_version = ?
                ORDER BY created_at, observation_id
                """,
                (
                    pattern_id,
                    pattern_version,
                    pattern_revision_signature,
                    calibration_signature,
                    ADAPTIVE_ALGORITHM_VERSION,
                ),
            ).fetchall()
        finally:
            connection.close()
        if not rows:
            return None

        width_ratios, invalid_width = self._ratios(
            rows, "observed_max_width_mm", "predicted_max_width_mm"
        )
        height_ratios, invalid_height = self._ratios(
            rows, "observed_total_height_mm", "predicted_total_height_mm"
        )
        protocols = {
            " ".join(row["measurement_protocol"].casefold().split()) for row in rows
        }
        protocol_consistent = len(protocols) == 1

        candidate_width = statistics.median(width_ratios) if width_ratios else None
        candidate_height = statistics.median(height_ratios) if height_ratios else None
        applied_width = self._eligible_factor(candidate_width, len(width_ratios))
        applied_height = self._eligible_factor(candidate_height, len(height_ratios))
        warnings: list[str] = []
        if invalid_width:
            warnings.append(f"Ignored {invalid_width} non-finite max-width ratio(s).")
        if invalid_height:
            warnings.append(f"Ignored {invalid_height} non-finite height ratio(s).")
        if not protocol_consistent:
            applied_width = None
            applied_height = None
            warnings.append(
                "Feedback uses inconsistent measurement protocols; no adaptive factor was applied. Use one protocol or forget and re-record this profile."
            )
        self._add_axis_warnings("width", candidate_width, len(width_ratios), warnings)
        self._add_axis_warnings("height", candidate_height, len(height_ratios), warnings)
        warnings.append(
            "Adaptive corrections are bounded empirical size adjustments, not a physics solver, fit estimate, or independent validation."
        )

        any_applied = applied_width is not None or applied_height is not None
        any_review = (
            not protocol_consistent
            or self._out_of_bounds(candidate_width, len(width_ratios))
            or self._out_of_bounds(candidate_height, len(height_ratios))
        )
        any_pending = (
            len(width_ratios) < self.policy.minimum_independent_specimens
            or len(height_ratios) < self.policy.minimum_independent_specimens
        )
        if any_applied and (any_review or any_pending):
            status = "partial"
        elif any_applied:
            status = "active"
        elif any_review:
            status = "review_required"
        else:
            status = "insufficient_data"

        model_material = {
            "algorithm_version": ADAPTIVE_ALGORITHM_VERSION,
            "policy": self.policy.model_dump(mode="json"),
            "profile": [pattern_id, pattern_version, pattern_revision_signature, calibration_signature],
            "observations": [row["observation_id"] for row in rows],
            "width_ratios": width_ratios,
            "height_ratios": height_ratios,
        }
        profile_id = hashlib.sha256(
            json.dumps(model_material, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest()[:16]
        return AdaptiveCalibrationProfile(
            profile_id=profile_id,
            pattern_id=pattern_id,
            pattern_version=pattern_version,
            pattern_revision_signature=pattern_revision_signature,
            calibration_signature=calibration_signature,
            algorithm_version=ADAPTIVE_ALGORITHM_VERSION,
            minimum_independent_specimens=self.policy.minimum_independent_specimens,
            min_correction_factor=self.policy.min_correction_factor,
            max_correction_factor=self.policy.max_correction_factor,
            status=status,
            observation_count=len(rows),
            width_observation_count=len(width_ratios),
            height_observation_count=len(height_ratios),
            candidate_width_factor=candidate_width,
            applied_width_factor=applied_width,
            candidate_height_factor=candidate_height,
            applied_height_factor=applied_height,
            warnings=warnings,
        )

    @staticmethod
    def _ratios(rows, observed_key: str, predicted_key: str) -> tuple[list[float], int]:
        ratios: list[float] = []
        invalid = 0
        for row in rows:
            observed = row[observed_key]
            predicted = row[predicted_key]
            if observed is None or predicted is None:
                continue
            ratio = observed / predicted
            if math.isfinite(ratio):
                ratios.append(ratio)
            else:
                invalid += 1
        return ratios, invalid

    def _eligible_factor(self, candidate: float | None, count: int) -> float | None:
        if candidate is None or count < self.policy.minimum_independent_specimens:
            return None
        if not self.policy.min_correction_factor <= candidate <= self.policy.max_correction_factor:
            return None
        return candidate

    def _out_of_bounds(self, candidate: float | None, count: int) -> bool:
        return (
            candidate is not None
            and count >= self.policy.minimum_independent_specimens
            and not self.policy.min_correction_factor <= candidate <= self.policy.max_correction_factor
        )

    def _add_axis_warnings(
        self, axis: str, candidate: float | None, count: int, warnings: list[str]
    ) -> None:
        if count < self.policy.minimum_independent_specimens:
            warnings.append(
                f"Adaptive {axis} correction needs {self.policy.minimum_independent_specimens} independent confirmed specimens; {count} available."
            )
        elif self._out_of_bounds(candidate, count):
            warnings.append(
                f"Adaptive {axis} factor is outside the permitted {self.policy.min_correction_factor:.2f}–{self.policy.max_correction_factor:.2f} range; it was not applied and needs review."
            )

    def list_feedback(
        self,
        pattern_id: str,
        pattern_version: str,
        pattern_revision_signature: str,
        calibration_signature: str,
    ) -> list[AdaptiveMeasurementFeedback]:
        """List stored examples for review; pattern text is never retained."""
        connection = self._connect()
        try:
            rows = connection.execute(
                """
                SELECT * FROM adaptive_measurements
                WHERE pattern_id = ? AND pattern_version = ? AND pattern_revision_signature = ? AND calibration_signature = ? AND algorithm_version = ?
                ORDER BY created_at, observation_id
                """,
                (
                    pattern_id,
                    pattern_version,
                    pattern_revision_signature,
                    calibration_signature,
                    ADAPTIVE_ALGORITHM_VERSION,
                ),
            ).fetchall()
        finally:
            connection.close()
        return [
            AdaptiveMeasurementFeedback(
                **{
                    **dict(row),
                    "created_at": row["created_at"],
                    "confirmed_by_user": bool(row["confirmed_by_user"]),
                }
            )
            for row in rows
        ]

    def forget_profile(
        self,
        pattern_id: str,
        pattern_version: str,
        pattern_revision_signature: str,
        calibration_signature: str,
    ) -> int:
        """Delete every feedback row for an exact pattern/material profile."""
        connection = self._connect()
        try:
            cursor = connection.execute(
                """
                DELETE FROM adaptive_measurements
                WHERE pattern_id = ? AND pattern_version = ? AND pattern_revision_signature = ? AND calibration_signature = ?
                """,
                (pattern_id, pattern_version, pattern_revision_signature, calibration_signature),
            )
            connection.commit()
            return cursor.rowcount
        finally:
            connection.close()
