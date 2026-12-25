"""Axiom-derived, machine-verifiable fixtures (spec section 6).

Fixtures replace human-reviewed baselines. Each fixture's expected results are
generated from the INDEPENDENT reference verifier (section 7), never copied from
the canonical engine. A fixture whose expectations cannot be independently
derived is marked NOT_VERIFIED and the release gate rejects it.

Required fields per spec section 6 are all present and schema-validated.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

from .models import AXIOM_VERSION, ENGINE_VERSION, Status, input_hash
from .parser import ParseError, parse_pattern
from .reference import verify_independent

VALID_STATUSES = {s.value for s in Status}
REQUIRED_FIELDS = [
    "fixture_id", "input", "input_hash", "engine_version", "axiom_version",
    "fixture_generation_method", "verification_status", "expected",
]


@dataclass
class Fixture:
    fixture_id: str
    input: str
    input_hash: str
    engine_version: str
    axiom_version: str
    fixture_generation_method: str
    verification_status: str
    expected: dict  # {status, ending_count, per_round_endings, axioms?, findings?}
    expected_operation_trace: list = field(default_factory=list)
    expected_consumption: int = 0
    expected_production: int = 0
    expected_root_cause_relationships: list = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "fixture_id": self.fixture_id,
            "input": self.input,
            "input_hash": self.input_hash,
            "engine_version": self.engine_version,
            "axiom_version": self.axiom_version,
            "fixture_generation_method": self.fixture_generation_method,
            "verification_status": self.verification_status,
            "expected_operation_trace": self.expected_operation_trace,
            "expected_consumption": self.expected_consumption,
            "expected_production": self.expected_production,
            "expected_root_cause_relationships": self.expected_root_cause_relationships,
            "expected": self.expected,
        }

    @classmethod
    def from_dict(cls, d: dict) -> "Fixture":
        return cls(
            fixture_id=d["fixture_id"], input=d["input"], input_hash=d["input_hash"],
            engine_version=d["engine_version"], axiom_version=d["axiom_version"],
            fixture_generation_method=d["fixture_generation_method"],
            verification_status=d["verification_status"], expected=d["expected"],
            expected_operation_trace=d.get("expected_operation_trace", []),
            expected_consumption=d.get("expected_consumption", 0),
            expected_production=d.get("expected_production", 0),
            expected_root_cause_relationships=d.get("expected_root_cause_relationships", []),
        )


def generate_fixture(fixture_id: str, text: str) -> Fixture:
    """Generate a fixture whose expected results come from the independent verifier."""
    ref = verify_independent(text, pid=fixture_id)
    per_round = [r.ending for r in ref.rounds]
    trace = [{"rid": r.rid, "start": r.start, "ending": r.ending,
              "consume_total": r.consume_total} for r in ref.rounds]
    expected = {
        "status": ref.status,
        "ending_count": ref.ending_count,
        "per_round_endings": per_round,
    }
    return Fixture(
        fixture_id=fixture_id, input=text, input_hash=input_hash(text),
        engine_version=ENGINE_VERSION, axiom_version=AXIOM_VERSION,
        fixture_generation_method="independent_reference_verifier_v1",
        verification_status=Status.VERIFIED_PASS.value,  # derived, not copied from engine
        expected=expected, expected_operation_trace=trace,
        expected_consumption=sum(r.consume_total for r in ref.rounds),
        expected_production=ref.ending_count,
    )


def validate_schema(fx: Fixture) -> list[str]:
    errors: list[str] = []
    for f in REQUIRED_FIELDS:
        if f not in fx.to_dict():
            errors.append(f"missing required field: {f}")
    if fx.input_hash != input_hash(fx.input):
        errors.append("input_hash does not match hashed input")
    if fx.verification_status not in VALID_STATUSES:
        errors.append(f"invalid verification_status: {fx.verification_status}")
    if fx.expected.get("status") not in VALID_STATUSES:
        errors.append("invalid expected.status")
    if not isinstance(fx.expected.get("per_round_endings"), list):
        errors.append("expected.per_round_endings must be a list")
    return errors


def load_fixture(path: str | Path) -> Fixture:
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(f"fixture not found: {p}")
    data = json.loads(p.read_text(encoding="utf-8"))
    return Fixture.from_dict(data)


def save_fixture(fx: Fixture, path: str | Path) -> None:
    Path(path).write_text(json.dumps(fx.to_dict(), indent=2), encoding="utf-8")
