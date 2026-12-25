"""Python API client (spec §16).

Thin async/sync wrappers over the application orchestrator. Every call uses
the same authoritative engine; there is no alternate calculation path.
"""

from __future__ import annotations

from typing import Any, Dict, Optional

from crochet_checker.application import review_pattern


async def check_pattern(
    pattern_text: str,
    pid: str = "pattern",
    run_ai: bool = False,
    min_distinct_models: Optional[int] = None,
) -> Dict[str, Any]:
    """Asynchronously review one pattern and return the full result dict.

    ``min_distinct_models`` is the application-level AI diversity
    requirement; it is forwarded to the orchestrator and echoed in the
    result (``min_distinct_models`` key) so the effective configured
    minimum is visible to API consumers.
    """
    return await review_pattern(
        pattern_text, pid=pid, run_ai=run_ai,
        min_distinct_models=min_distinct_models,
    )


def check_pattern_sync(
    pattern_text: str,
    pid: str = "pattern",
    run_ai: bool = False,
    min_distinct_models: Optional[int] = None,
) -> Dict[str, Any]:
    """Synchronously review one pattern and return the full result dict."""
    import asyncio

    return asyncio.run(check_pattern(
        pattern_text, pid=pid, run_ai=run_ai,
        min_distinct_models=min_distinct_models,
    ))


__all__ = ["check_pattern", "check_pattern_sync"]
