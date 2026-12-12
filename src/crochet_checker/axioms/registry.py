"""
Axiom-set registry.

The ``generic`` invariants always run. Craft-specific sets are looked up here;
callers may also register their own set for a craft (e.g. knitting) so the engine
verifies it without any code changes.
"""

from __future__ import annotations

from typing import Optional

from .axioms import CROCHET, GENERIC
from .types import Axiom


_REGISTRY: dict[str, list[Axiom]] = {"crochet": list(CROCHET)}


def register_axiom_set(craft: str, axioms: list[Axiom]) -> None:
    """Register (or replace) the axiom set used for ``craft``."""
    _REGISTRY[craft] = list(axioms)


def get_builtin_set(craft: str) -> list[Axiom]:
    return list(_REGISTRY.get(craft, []))


def list_crafts() -> list[str]:
    return sorted(_REGISTRY.keys())


def get_axiom_set(craft: str, dsl_axioms: Optional[list[Axiom]] = None) -> list[Axiom]:
    """Return the axioms to run: generic (always) + craft set + any DSL axioms."""
    axioms: list[Axiom] = list(GENERIC) + get_builtin_set(craft)
    if dsl_axioms:
        axioms = axioms + list(dsl_axioms)
    return axioms
