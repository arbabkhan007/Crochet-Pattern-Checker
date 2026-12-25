"""Canonical verification subsystem (re-exported under crochet_pattern_checker)."""

from __future__ import annotations

from crochet_checker.verification import (
    axioms as axioms_module,
)
from crochet_checker.verification.axioms import (  # noqa: F401  (re-export surface)
    AXIOM_VERSION,
    ENGINE_VERSION,
)
from crochet_checker.verification.engine import execute_pattern, verify_text
from crochet_checker.verification.fixtures import (
    Fixture,
    generate_fixture,
    load_fixture,
    validate_schema,
)
from crochet_checker.verification.models import (
    AxiomResult,
    AxiomStatus,
    FinalVerdict,
    Status,
)
from crochet_checker.verification.operations import get_operation, list_supported
from crochet_checker.verification.reference import verify_independent
from crochet_checker.verification.verify import main, run_gate

__all__ = [
    "AXIOM_VERSION",
    "ENGINE_VERSION",
    "AxiomResult",
    "AxiomStatus",
    "FinalVerdict",
    "Status",
    "Fixture",
    "execute_pattern",
    "verify_text",
    "generate_fixture",
    "load_fixture",
    "validate_schema",
    "get_operation",
    "list_supported",
    "verify_independent",
    "main",
    "run_gate",
    "axioms_module",
]
