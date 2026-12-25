"""Independent reference engine façade (spec §8).

Re-exports the reference verifier's OWN arithmetic implementation. It does not
import or call the production engine to calculate expected answers.
"""

from crochet_checker.verification.reference import (  # noqa: F401
    IndependentResult,
    RefFinding,
    RefRoundExpectation,
    RefStepResult,
    compare_normalized,
    verify_independent,
)

__all__ = [
    "IndependentResult",
    "RefFinding",
    "RefRoundExpectation",
    "RefStepResult",
    "compare_normalized",
    "verify_independent",
]
