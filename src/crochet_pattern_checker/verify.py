"""Strict machine-verification release gate (canonical command entry point).

Run with::

    python -m crochet_pattern_checker.verify --strict

This delegates to the authoritative implementation in
``crochet_checker.verification.verify``.
"""

from __future__ import annotations

from crochet_checker.verification.verify import (
    FinalVerdict,
    VerificationRun,
    main,
    run_gate,
)

__all__ = ["main", "run_gate", "VerificationRun", "FinalVerdict"]


if __name__ == "__main__":
    raise SystemExit(main())
