"""Semantic and construction validation (spec §9–§11, §18).

Compositional façade over :mod:`crochet_checker.validation.advanced_checks`.
The genuinely new logic in this package is :mod:`semantic.ambiguity`, which
implements the deterministic CONFIRMED_ERROR / CONTRADICTION / UNDERSPECIFIED /
AMBIGUOUS / NOT_ASSESSED / SUPPORTED classification required by spec §9 and §18.
"""

from crochet_checker.semantic.ambiguity import (
    Classification,
    classify_text,
)
from crochet_checker.semantic.assembly import assembly_findings
from crochet_checker.semantic.construction import construction_findings
from crochet_checker.semantic.consistency import consistency_findings
from crochet_checker.semantic.dimensions import dimension_findings
from crochet_checker.semantic.gauge import gauge_findings
from crochet_checker.semantic.materials import materials_findings

__all__ = [
    "Classification",
    "assembly_findings",
    "classify_text",
    "consistency_findings",
    "construction_findings",
    "dimension_findings",
    "gauge_findings",
    "materials_findings",
]
