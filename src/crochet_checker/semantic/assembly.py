"""Assembly / attachment-topology validation (spec §9).

Compositional façade over the advanced-checks assembly and spatial rules.
"""

from crochet_checker.validation.advanced_checks.assembly import assembly_findings
from crochet_checker.validation.advanced_checks.spatial import spatial_findings


def assembly_topology_findings(text: str) -> list:
    """Return deterministic assembly/attachment findings for ``text``."""
    return assembly_findings(text) + spatial_findings(text)


__all__ = ["assembly_findings", "assembly_topology_findings", "spatial_findings"]
