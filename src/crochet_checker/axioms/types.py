"""
Core data types for the Axiom Engine.

The engine turns a parsed crochet (or other textile) pattern into a *trace* -- a
sequence of construction steps -- and then proves a set of declarative *axioms*
over that trace. Every axiom yields an ``AxiomResult`` carrying a human-readable
derivation, so verification is explainable rather than a black box. That is what
lets a pattern be proven constructible without physically making it.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from collections.abc import Callable


class AxiomSeverity(str, Enum):
    ERROR = "error"
    WARNING = "warning"
    INFO = "info"


class AxiomStatus(str, Enum):
    PROVED = "proved"
    FAILED = "failed"
    SKIPPED = "skipped"
    INCONCLUSIVE = "inconclusive"


@dataclass
class TraceStep:
    """One construction step (a round or a row) in the verification trace."""

    index: int
    label: str  # "Round 1" / "Row 2"
    is_round: bool
    prev: int | None  # base loops available from the previous step (None for a foundation)
    produced: int  # stitches this step produces / the resulting stitch count
    consumed: int  # base loops this step works into
    net: int  # produced - consumed
    count: int  # stitch count carried forward (prev + net for non-foundation)
    increases: int  # number of increase operations in the step
    decreases: int  # number of decrease operations in the step
    stated: int | None = None  # stated stitch count, if the pattern wrote one
    is_foundation: bool = False
    source_text: str = ""

    @property
    def reachable(self) -> bool:
        """A step is executable on the virtual hook iff it never needs more
        base loops than exist and never drives the count below zero."""
        if self.is_foundation:
            return self.produced >= 0
        if self.prev is None:
            return True
        return self.consumed <= self.prev and self.count >= 0


@dataclass
class PieceTrace:
    name: str
    construction: str
    steps: list[TraceStep] = field(default_factory=list)

    @property
    def foundation_count(self) -> int:
        return self.steps[0].count if self.steps else 0

    @property
    def final_count(self) -> int:
        return self.steps[-1].count if self.steps else 0

    @property
    def min_count(self) -> int:
        return min((s.count for s in self.steps), default=0)

    @property
    def max_count(self) -> int:
        return max((s.count for s in self.steps), default=0)

    @property
    def total_increases(self) -> int:
        return sum(s.increases for s in self.steps)

    @property
    def total_decreases(self) -> int:
        return sum(s.decreases for s in self.steps)


@dataclass
class PatternTrace:
    craft: str
    pieces: list[PieceTrace] = field(default_factory=list)
    # Original written text, when available, for source-level invariants
    # (e.g. repeated round headers) that parsed steps cannot express.
    source_text: str = ""

    @property
    def all_steps(self) -> list[TraceStep]:
        out: list[TraceStep] = []
        for piece in self.pieces:
            out.extend(piece.steps)
        return out

    @property
    def num_steps(self) -> int:
        return len(self.all_steps)

    def min_count(self) -> int:
        return min((s.count for s in self.all_steps), default=0)

    def max_count(self) -> int:
        return max((s.count for s in self.all_steps), default=0)

    def final_count(self) -> int:
        return self.pieces[-1].final_count if self.pieces else 0

    def foundation_count(self) -> int:
        return self.pieces[0].foundation_count if self.pieces else 0

    def total_increases(self) -> int:
        return sum(p.total_increases for p in self.pieces)

    def total_decreases(self) -> int:
        return sum(p.total_decreases for p in self.pieces)


@dataclass
class AxiomResult:
    axiom_id: str
    title: str
    severity: str
    status: str  # AxiomStatus value
    description: str
    derivation: list[str] = field(default_factory=list)
    location: str | None = None

    def to_dict(self) -> dict:
        return {
            "axiom_id": self.axiom_id,
            "title": self.title,
            "severity": self.severity,
            "status": self.status,
            "description": self.description,
            "location": self.location,
            "derivation": list(self.derivation),
        }


@dataclass
class Axiom:
    """A built-in axiom: an id, metadata, and a check over a PatternTrace."""

    id: str
    title: str
    description: str
    severity: AxiomSeverity
    kind: str  # "property" | "step" | "dsl"
    check: Callable[[PatternTrace], list[AxiomResult]]


@dataclass
class ProofResult:
    craft: str
    status: str  # PROVED | FAILED | PROVED_WITH_WARNINGS | INCONCLUSIVE | NO_AXIOMS
    axioms_ran: int = 0
    proved: int = 0
    failed: int = 0
    skipped: int = 0
    inconclusive: int = 0
    results: list[AxiomResult] = field(default_factory=list)
    machine_log: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    duration_ms: float = 0.0

    def to_dict(self) -> dict:
        return {
            "craft": self.craft,
            "status": self.status,
            "axioms_ran": self.axioms_ran,
            "proved": self.proved,
            "failed": self.failed,
            "skipped": self.skipped,
            "inconclusive": self.inconclusive,
            "errors": list(self.errors),
            "machine_log": list(self.machine_log),
            "results": [r.to_dict() for r in self.results],
            "duration_ms": round(self.duration_ms, 3),
        }
