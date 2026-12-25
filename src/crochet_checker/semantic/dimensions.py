"""Finished-dimension validation (spec §10).

Compositional façade over the advanced-checks curvature/insert rules.
Stitch gauge is never used to claim row height (see ``gauge.py``).
"""

from crochet_checker.validation.advanced_checks.curvature import curvature_findings
from crochet_checker.validation.advanced_checks.inserts import insert_findings


def dimension_findings(text: str) -> list:
    """Return deterministic dimension findings for ``text``."""
    return curvature_findings(text) + insert_findings(text)


__all__ = ["curvature_findings", "dimension_findings", "insert_findings"]
