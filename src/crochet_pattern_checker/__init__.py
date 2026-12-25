"""Compatibility namespace.

The production package is ``crochet_checker``. This shim exposes the
authoritative engine-verification subsystem under the canonical
``crochet_pattern_checker`` name required by the spec so that::

    python -m crochet_pattern_checker.verify --strict

runs the same strict machine-verification gate as
``crochet_checker.verification.verify``.
"""

from __future__ import annotations

__version__ = "1.0.0-machine-verified"
