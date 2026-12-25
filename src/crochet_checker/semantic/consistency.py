"""Cross-section consistency validation (spec §9, §12).

Compositional façade over the advanced-checks anatomy and turned-row rules,
plus the deterministic ambiguity classifier. Instructions and assembly
descriptions are checked for agreement; missing detail is classified
underspecified, never impossible.
"""

from crochet_checker.semantic.ambiguity import classify_text
from crochet_checker.validation.advanced_checks.anatomy import anatomy_findings
from crochet_checker.validation.advanced_checks.turned_rows import (
    turned_row_findings,
)


def consistency_findings(text: str) -> list:
    """Return deterministic cross-section consistency findings for ``text``."""
    return anatomy_findings(text) + turned_row_findings(text) + classify_text(text)


__all__ = ["anatomy_findings", "classify_text", "consistency_findings", "turned_row_findings"]
