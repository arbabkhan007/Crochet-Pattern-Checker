"""Independent reviewer roles (spec §12).

The ten roles from the spec. Each role receives the same structured evidence
package and produces independent findings; consensus is calculated only after
all independent reviews complete.
"""

REVIEWER_ROLES = (
    "stitch_arithmetic_auditor",
    "parser_instruction_auditor",
    "construction_assembly_auditor",
    "gauge_dimension_auditor",
    "materials_supplies_auditor",
    "cross_section_consistency_auditor",
    "pdf_publication_quality_auditor",
    "adversarial_reviewer",
    "false_positive_challenger",
    "final_evidence_consensus_reviewer",
)

__all__ = ["REVIEWER_ROLES"]
