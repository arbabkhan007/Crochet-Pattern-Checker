"""Python API (spec §16, §19).

All functions route through the single authoritative deterministic engine
(:func:`crochet_checker.verification.engine.verify_text`) via the
``application.py`` orchestrator, so CLI, API, web and PDF entry points share
one calculation path.
"""

from crochet_checker.api.client import check_pattern, check_pattern_sync

__all__ = ["check_pattern", "check_pattern_sync"]
