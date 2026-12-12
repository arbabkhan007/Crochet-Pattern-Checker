"""
Compiler-Grade Validation Package

Provides multi-pass compiler-based validation for crochet patterns:
- Multi-piece & Module AST parsing
- Multi-pass compiler design
- State-machine loop & anchor tracking
- Graph-based assembly validation
- Intermediate representation & syntax warnings

Rules engine (per 4-pattern audit):
- OrphanedStitchAnalyzer    -> exhaustion check per round
- CornerSequenceValidator   -> corner-space queue matching
- TurningChainRulesEngine   -> turning chain count allocation
- AssemblyGraphValidator    -> N neighbor joins + N core joins before closure
"""

from .assembly import AssemblyError, AssemblyGraphValidator
from .chains import ChainAllocation, TurningChainRulesEngine
from .corners import CornerMismatchError, CornerSequenceValidator
from .exhaustion import ExhaustionReport, OrphanedStitchAnalyzer, OrphanedStitchError
from .reporter import PatternReporter
from .audit_rules import (
    GhostMaterialLinter,
    GlossaryLinter,
    ModuloDriftChecker,
    PostStitchFoundationValidator,
    ShortRowPerimeterChecker,
    SpatialFitChecker,
)
from .commercial_linters import (
    AssemblyInterfaceValidator,
    FabricDensityCalculator,
)
from .validator import PatternValidator, ValidationError, ValidationResult

__all__ = [
    # Core pipeline
    "PatternValidator",
    "ValidationResult",
    "ValidationError",
    "PatternReporter",
    # Exhaustion
    "OrphanedStitchAnalyzer",
    "ExhaustionReport",
    "OrphanedStitchError",
    # Corners
    "CornerSequenceValidator",
    "CornerMismatchError",
    # Chains
    "TurningChainRulesEngine",
    "ChainAllocation",
    # Assembly
    "AssemblyGraphValidator",
    "AssemblyError",
    "AssemblyInterfaceValidator",
    "FabricDensityCalculator",
    "GhostMaterialLinter",
    "PostStitchFoundationValidator",
]


# Legacy compatibility exports used by the original test suite.
from enum import Enum as _Enum

from .validator import (
    Severity as CompilerSeverity,
)

# cli.py imports Severity; the compiler enum is the same object.
Severity = CompilerSeverity
from .validator import (
    ValidationReport,
    validate_pattern,
)

try:
    from .stitch_counts import (
        StitchCountReport,
        StitchCountValidator,
        validate_stitch_counts,
    )
    from .text_counts import validate_stitch_counts_text
except ImportError:
    validate_stitch_counts = None
    validate_stitch_counts_text = None
    StitchCountReport = None
    StitchCountValidator = None


class OverallStatus(str, _Enum):
    """String-compatible status labels used by legacy report consumers."""

    PASS = "PASS"
    WARNING = "WARNING"
    PASS_WITH_WARNINGS = "PASS_WITH_WARNINGS"
    FAIL = "FAIL"
    ERROR = "ERROR"
    NEEDS_REVIEW = "NEEDS_REVIEW"


__all__.extend(
    [
        "CompilerSeverity",
        "OverallStatus",
        "StitchCountReport",
        "StitchCountValidator",
        "validate_stitch_counts_text",
        "ValidationReport",
        "validate_pattern",
        "validate_stitch_counts",
    ]
)

from .stitch_counts import ValidationFinding

__all__.append("ValidationFinding")

__all__.append("Severity")
