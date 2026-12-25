"""Construction continuity validation (spec §9).

Compositional façade over the advanced-checks assembly/anatomy/loop-occupancy
rules. Reuses the proven deterministic implementation; adds no new heuristics.
"""

from crochet_checker.validation.advanced_checks.assembly import assembly_findings
from crochet_checker.validation.advanced_checks.loop_occupancy import (
    loop_occupancy_findings,
)


def construction_findings(text: str) -> list:
    """Return deterministic construction-continuity findings for ``text``."""
    return assembly_findings(text) + loop_occupancy_findings(text)


__all__ = ["assembly_findings", "construction_findings", "loop_occupancy_findings"]
