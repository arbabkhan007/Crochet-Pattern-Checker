"""Shared, serializable types for the four-layer validation pipeline."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field, is_dataclass
from datetime import datetime, timezone
from enum import Enum
import hashlib
import json
from pathlib import Path
from typing import Any


class LayerStatus(str, Enum):
    """Evidence state for one validation layer."""

    PASS = "PASS"
    PASS_WITH_WARNINGS = "PASS_WITH_WARNINGS"
    FAIL = "FAIL"
    INCONCLUSIVE = "INCONCLUSIVE"
    NOT_RUN = "NOT_RUN"


class FindingSeverity(str, Enum):
    ERROR = "error"
    WARNING = "warning"
    REVIEW = "review"
    INFO = "info"


def _json_safe(value: Any) -> Any:
    """Convert nested report evidence to strict JSON-compatible values."""
    if isinstance(value, Enum):
        return value.value
    if is_dataclass(value):
        return _json_safe(asdict(value))
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, dict):
        return {str(key): _json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_json_safe(item) for item in value]
    if isinstance(value, (str, int, bool)) or value is None:
        return value
    if isinstance(value, float):
        return value if value == value and abs(value) != float("inf") else None
    return str(value)


@dataclass
class PipelineFinding:
    """A finding with stable code, severity, location, and supporting evidence."""

    code: str
    severity: FindingSeverity | str
    message: str
    location: str | None = None
    evidence: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return _json_safe(
            {
                "code": self.code,
                "severity": self.severity,
                "message": self.message,
                "location": self.location,
                "evidence": self.evidence,
            }
        )


@dataclass
class LayerReport:
    """One auditable layer result."""

    layer_id: str
    title: str
    status: LayerStatus | str
    engines_run: list[str] = field(default_factory=list)
    findings: list[PipelineFinding] = field(default_factory=list)
    evidence: dict[str, Any] = field(default_factory=dict)
    limitations: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return _json_safe(
            {
                "layer_id": self.layer_id,
                "title": self.title,
                "status": self.status,
                "engines_run": self.engines_run,
                "findings": [finding.to_dict() for finding in self.findings],
                "evidence": self.evidence,
                "limitations": self.limitations,
            }
        )


@dataclass
class FourLayerReport:
    """Complete report and strict release-gate decision for one source revision."""

    status: LayerStatus | str
    ready_for_release: bool
    source_sha256: str
    layers: dict[str, LayerReport]
    release_gate: dict[str, Any]
    generated_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )
    schema_version: str = "1.0"
    ruleset_id: str = "CPC-FOUR-LAYER-1"

    def to_dict(self) -> dict[str, Any]:
        payload = _json_safe(
            {
                "schema_version": self.schema_version,
                "ruleset_id": self.ruleset_id,
                "generated_at": self.generated_at,
                "status": self.status,
                "ready_for_release": self.ready_for_release,
                "source_sha256": self.source_sha256,
                "layers": {
                    name: layer.to_dict() for name, layer in self.layers.items()
                },
                "release_gate": self.release_gate,
            }
        )
        payload["report_sha256"] = sha256_json(payload)
        return payload


def sha256_json(value: Any) -> str:
    """Hash a JSON value canonically (the digest field must be omitted first)."""
    encoded = json.dumps(
        _json_safe(value),
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def verify_report_digest(report: dict[str, Any]) -> bool:
    """Return whether ``report_sha256`` matches the rest of a serialized report."""
    if not isinstance(report, dict):
        return False
    digest = report.get("report_sha256")
    if not isinstance(digest, str) or len(digest) != 64:
        return False
    unsigned = {key: value for key, value in report.items() if key != "report_sha256"}
    return (
        hashlib.sha256(
            json.dumps(
                _json_safe(unsigned),
                sort_keys=True,
                separators=(",", ":"),
                ensure_ascii=False,
                allow_nan=False,
            ).encode("utf-8")
        ).hexdigest()
        == digest
    )
