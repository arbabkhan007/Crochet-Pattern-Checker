"""Multi-AI review system (spec §12).

Compositional façade over :mod:`crochet_checker.ai_providers`. The AI layer is
supplementary: it never changes deterministic stitch counts, never overrides a
verified arithmetic error, and never fabricates results. If a provider is
unavailable it is recorded as unavailable.
"""

from crochet_checker.ai_review.consensus import build_consensus
from crochet_checker.ai_review.evidence_schema import build_evidence_package
from crochet_checker.ai_review.orchestrator import run_ai_review
from crochet_checker.ai_review.reviewer_roles import REVIEWER_ROLES
from crochet_checker.ai_review.challenge import challenge_findings

__all__ = [
    "REVIEWER_ROLES",
    "build_consensus",
    "build_evidence_package",
    "challenge_findings",
    "run_ai_review",
]
