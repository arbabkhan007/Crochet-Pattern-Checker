"""Release gate verdict wrapper (spec §16).

Wraps :func:`crochet_checker.verification.verify.run_gate` and enforces the
machine-only verdict model: exactly ``MACHINE_VERIFIED_PASS``,
``MACHINE_VERIFIED_FAIL``, or ``MACHINE_VERIFICATION_INCOMPLETE``. No human
approval, adjudication, or sign-off exists here. A failed executed check is
never hidden by an incomplete check.
"""

from __future__ import annotations

from typing import Optional

from crochet_checker.verification.models import FinalVerdict
from crochet_checker.verification.verify import run_gate


def release_gate(
    corpus_dir: str,
    out_dir: str,
    strict: bool = True,
    artifacts_dir: Optional[str] = None,
    self_platform: bool = False,
) -> FinalVerdict:
    """Run the verification gate and return the final machine verdict.

    The verdict is calculated by the gate before any report is generated.
    """
    run = run_gate(
        corpus_dir=corpus_dir,
        out_dir=out_dir,
        strict=strict,
        artifacts_dir=artifacts_dir,
        self_platform=self_platform,
    )
    verdict = getattr(run, "verdict", None)
    if verdict is None:
        # Defensive: if the run object does not carry a verdict, treat the
        # gate as incomplete rather than guessing a pass.
        return FinalVerdict.MACHINE_VERIFICATION_INCOMPLETE
    if isinstance(verdict, FinalVerdict):
        return verdict
    return FinalVerdict(str(verdict))


__all__ = ["FinalVerdict", "release_gate", "run_gate"]
