"""Core data models for the axiom-based engine verification subsystem.

These types are shared by the canonical engine, the independent reference
verifier, the fixture loader, the corpus integrity checker, the release gate,
and the report generators. No manual sign-off fields exist anywhere: every
status below is derived from executable rules and machine evidence.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any

ENGINE_VERSION = "1.0.0-machine-verified"
AXIOM_VERSION = "1.0.0"
SUBSYSTEM_NAME = "engine-consistency"


class Status(str, Enum):
    """Machine-readable verification statuses (spec section 9)."""

    VERIFIED_PASS = "VERIFIED_PASS"
    VERIFIED_FAIL = "VERIFIED_FAIL"
    NEEDS_REVIEW = "NEEDS_REVIEW"
    NOT_VERIFIED = "NOT_VERIFIED"
    UNSUPPORTED = "UNSUPPORTED"
    EXECUTION_ERROR = "EXECUTION_ERROR"
    TIMEOUT = "TIMEOUT"
    INVALID_FIXTURE = "INVALID_FIXTURE"
    MISSING_INPUT = "MISSING_INPUT"


class FinalVerdict(str, Enum):
    """Final machine verdicts (spec section 15). No manual sign-off can change these."""

    MACHINE_VERIFIED_PASS = "MACHINE_VERIFIED_PASS"
    MACHINE_VERIFIED_FAIL = "MACHINE_VERIFIED_FAIL"
    MACHINE_VERIFICATION_INCOMPLETE = "MACHINE_VERIFICATION_INCOMPLETE"


# Axiom evaluation outcomes (distinct from the broader Status enum).
class AxiomStatus(str, Enum):
    PASS = "PASS"
    FAIL = "FAIL"
    NOT_APPLICABLE = "NOT_APPLICABLE"
    NOT_VERIFIED = "NOT_VERIFIED"


@dataclass
class AxiomResult:
    """One executable axiom evaluation (spec section 2)."""

    axiom_id: str
    axiom_version: str
    status: str  # AxiomStatus value
    source_location: str = ""
    input_state: dict[str, Any] = field(default_factory=dict)
    calculated_state: dict[str, Any] = field(default_factory=dict)
    expected_state: dict[str, Any] = field(default_factory=dict)
    actual_state: dict[str, Any] = field(default_factory=dict)
    evidence: str = ""
    root_cause_ids: list[str] = field(default_factory=list)
    engine_version: str = ENGINE_VERSION

    def to_dict(self) -> dict[str, Any]:
        return {
            "axiom_id": self.axiom_id,
            "axiom_version": self.axiom_version,
            "status": self.status,
            "source_location": self.source_location,
            "input_state": self.input_state,
            "calculated_state": self.calculated_state,
            "expected_state": self.expected_state,
            "actual_state": self.actual_state,
            "evidence": self.evidence,
            "root_cause_ids": list(self.root_cause_ids),
            "engine_version": self.engine_version,
        }


@dataclass
class TraceStep:
    """One executed operation in a deterministic verification trace."""

    index: int
    source_location: str
    operation: str
    consume: int
    produce: int
    net: int
    available_before: int
    available_after: int
    status: str = "OK"  # OK | UNSUPPORTED | ERROR
    intended_consume: int = 0  # semantics-specified consumption (pre-clamp)
    intended_produce: int = 0  # semantics-specified production (pre-clamp)
    root_cause_ids: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "index": self.index,
            "source_location": self.source_location,
            "operation": self.operation,
            "consume": self.consume,
            "produce": self.produce,
            "net": self.net,
            "available_before": self.available_before,
            "available_after": self.available_after,
            "status": self.status,
            "root_cause_ids": list(self.root_cause_ids),
        }


@dataclass
class Finding:
    """A machine-generated finding with full traceability (spec A12)."""

    finding_id: str
    source_location: str
    rule_id: str
    severity: str  # error | warning | info
    message: str
    expected: Any = None
    actual: Any = None
    root_cause_ids: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "finding_id": self.finding_id,
            "source_location": self.source_location,
            "rule_id": self.rule_id,
            "severity": self.severity,
            "message": self.message,
            "expected": self.expected,
            "actual": self.actual,
            "root_cause_ids": list(self.root_cause_ids),
        }


@dataclass
class EngineTrace:
    """Result of executing a pattern with the canonical engine."""

    pattern_id: str
    status: str = Status.VERIFIED_PASS.value  # Status value
    starting_count: int = 0
    ending_count: int = 0
    steps: list[TraceStep] = field(default_factory=list)
    axioms: list[AxiomResult] = field(default_factory=list)
    findings: list[Finding] = field(default_factory=list)
    engine_version: str = ENGINE_VERSION

    def to_dict(self) -> dict[str, Any]:
        return {
            "pattern_id": self.pattern_id,
            "status": self.status,
            "starting_count": self.starting_count,
            "ending_count": self.ending_count,
            "steps": [s.to_dict() for s in self.steps],
            "axioms": [a.to_dict() for a in self.axioms],
            "findings": [f.to_dict() for f in self.findings],
            "engine_version": self.engine_version,
        }


def input_hash(text: str) -> str:
    """Stable, environment-independent hash of a pattern input."""
    import hashlib

    return "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()
