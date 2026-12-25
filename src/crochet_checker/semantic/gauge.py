"""Gauge validation (spec §10).

Compositional façade. Gauge consistency is checked against construction
counts; stitch gauge is never used to make unsupported claims about row
height, and finished dimensions are never invented.
"""

from crochet_checker.validation.advanced_checks.curvature import curvature_findings
from crochet_checker.validation.advanced_checks.inventory import inventory_findings


def gauge_findings(text: str) -> list:
    """Return deterministic gauge/dimension findings for ``text``."""
    return curvature_findings(text) + inventory_findings(text)


__all__ = ["curvature_findings", "gauge_findings", "inventory_findings"]
