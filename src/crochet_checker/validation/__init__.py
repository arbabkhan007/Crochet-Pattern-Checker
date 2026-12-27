"""Compiler-grade and four-layer validation APIs for crochet patterns."""

from enum import Enum as _Enum

from .assembly import AssemblyError, AssemblyGraphValidator
from .audit_rules import (
    GhostMaterialLinter,
    GlossaryLinter,
    ModuloDriftChecker,
    PostStitchFoundationValidator,
    ShortRowPerimeterChecker,
    SpatialFitChecker,
)
from .chains import ChainAllocation, TurningChainRulesEngine
from .commercial_linters import AssemblyInterfaceValidator, FabricDensityCalculator
from .corners import CornerMismatchError, CornerSequenceValidator
from .exhaustion import ExhaustionReport, OrphanedStitchAnalyzer, OrphanedStitchError
from .four_layer import FourLayerValidationPipeline, validate_four_layers
from .pipeline_models import (
    FindingSeverity,
    FourLayerReport,
    LayerReport,
    LayerStatus,
    PipelineFinding,
    verify_report_digest,
)
from .publication_quality import audit_publication_quality, compare_pdf_anchors
from .reporter import PatternReporter
from .validator import (
    FindingRecord,
    PatternValidator,
    RULESET_ID,
    Severity as CompilerSeverity,
    ValidationError,
    ValidationReport,
    ValidationResult,
    apply_empty_pattern_verdict,
    validate_pattern,
)

# Preserve the enum identity used by legacy CLI consumers.
Severity = CompilerSeverity

try:
    from .stitch_counts import (
        StitchCountReport,
        StitchCountValidator,
        ValidationFinding,
        validate_stitch_counts,
    )
    from .text_counts import validate_stitch_counts_text
except ImportError:
    StitchCountReport = None
    StitchCountValidator = None
    ValidationFinding = None
    validate_stitch_counts = None
    validate_stitch_counts_text = None


class OverallStatus(str, _Enum):
    """String-compatible status labels used by legacy report consumers."""

    PASS = "PASS"
    WARNING = "WARNING"
    PASS_WITH_WARNINGS = "PASS_WITH_WARNINGS"
    FAIL = "FAIL"
    ERROR = "ERROR"
    NEEDS_REVIEW = "NEEDS_REVIEW"


__all__ = [
    "AssemblyError",
    "AssemblyGraphValidator",
    "AssemblyInterfaceValidator",
    "ChainAllocation",
    "CompilerSeverity",
    "CornerMismatchError",
    "CornerSequenceValidator",
    "ExhaustionReport",
    "FabricDensityCalculator",
    "FindingRecord",
    "FindingSeverity",
    "FourLayerReport",
    "FourLayerValidationPipeline",
    "GhostMaterialLinter",
    "GlossaryLinter",
    "LayerReport",
    "LayerStatus",
    "ModuloDriftChecker",
    "OrphanedStitchAnalyzer",
    "OrphanedStitchError",
    "OverallStatus",
    "PatternReporter",
    "PatternValidator",
    "PipelineFinding",
    "PostStitchFoundationValidator",
    "RULESET_ID",
    "Severity",
    "ShortRowPerimeterChecker",
    "SpatialFitChecker",
    "StitchCountReport",
    "StitchCountValidator",
    "TurningChainRulesEngine",
    "ValidationError",
    "ValidationFinding",
    "ValidationReport",
    "ValidationResult",
    "apply_empty_pattern_verdict",
    "audit_publication_quality",
    "compare_pdf_anchors",
    "validate_four_layers",
    "validate_pattern",
    "validate_stitch_counts",
    "validate_stitch_counts_text",
    "verify_report_digest",
]
