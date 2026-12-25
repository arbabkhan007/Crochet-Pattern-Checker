"""Objective verification scoring (spec section 13).

Subjective engineering scores and human-readiness labels are replaced by
objective, independently computed metrics. These are reported SEPARATELY and are
never combined into a single misleading "accuracy" number. No claim of 100%
crochet-pattern correctness is made merely because axioms pass; axioms verify
defined semantics, not every aspect of crochet construction or physical
feasibility.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Scoring:
    axiom_compliance_pct: float = 0.0
    independent_arithmetic_agreement_pct: float = 0.0
    canonical_regression_pass_rate: float = 0.0
    cross_entry_point_consistency_pct: float = 0.0
    corpus_verification_coverage: float = 0.0
    deterministic_reproducibility_rate: float = 0.0
    # Two DISTINCT metrics (spec P1): supported-op coverage vs unknown-op rejection.
    supported_operation_coverage_pct: float = 0.0
    unknown_operation_rejection_pct: float = 0.0
    execution_reliability: float = 0.0
    # When a required metric category could not be executed, this is NOT_VERIFIED
    # rather than a fabricated 100%.
    metric_completeness: str = "VERIFIED"

    def to_dict(self) -> dict:
        return {
            "axiom_compliance_pct": round(self.axiom_compliance_pct, 2),
            "independent_arithmetic_agreement_pct": round(self.independent_arithmetic_agreement_pct, 2),
            "canonical_regression_pass_rate": round(self.canonical_regression_pass_rate, 2),
            "cross_entry_point_consistency_pct": round(self.cross_entry_point_consistency_pct, 2),
            "corpus_verification_coverage": round(self.corpus_verification_coverage, 2),
            "deterministic_reproducibility_rate": round(self.deterministic_reproducibility_rate, 2),
            "supported_operation_coverage_pct": round(self.supported_operation_coverage_pct, 2),
            "unknown_operation_rejection_pct": round(self.unknown_operation_rejection_pct, 2),
            "execution_reliability": round(self.execution_reliability, 2),
            "metric_completeness": self.metric_completeness,
        }
