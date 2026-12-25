"""Materials and yarn validation (spec §11).

Compositional façade over the advanced-checks inventory rule. Exact material
consumption is never calculated when the pattern lacks sufficient data.
"""

from crochet_checker.validation.advanced_checks.inventory import inventory_findings


def materials_findings(text: str) -> list:
    """Return deterministic materials findings for ``text``."""
    return inventory_findings(text)


__all__ = ["inventory_findings", "materials_findings"]
