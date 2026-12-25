"""Interactive visualizer export wired to the canonical engine (spec §16).

The export payload embeds the COMPLETE normalized engine output so the
visualizer can never display counts that disagree with the authoritative
deterministic engine.
"""

from __future__ import annotations

from typing import Any, Dict

from crochet_checker.verification.engine import verify_text


def export_visualization(
    pattern_text: str, pid: str = "pattern"
) -> Dict[str, Any]:
    """Build a visualizer export payload for one pattern.

    Returns the full ``EngineTrace.to_dict()`` under ``engine_trace`` —
    callers compare it byte-for-byte with the in-process API result.
    """
    trace = verify_text(pattern_text, pid=pid)
    steps = [s.to_dict() for s in trace.steps]
    return {
        "format": "crochet-visualization-export/1",
        "pattern_id": pid,
        "engine_status": trace.status,
        "engine_trace": trace.to_dict(),
        "nodes": [
            {
                "index": s.index,
                "label": s.operation,
                "location": s.source_location,
                "consume": s.consume,
                "produce": s.produce,
                "available_before": s.available_before,
                "available_after": s.available_after,
                "status": s.status,
            }
            for s in trace.steps
        ],
        "edges": [
            {"from": i, "to": i + 1}
            for i in range(max(0, len(steps) - 1))
        ],
        "counts": {
            "starting": trace.starting_count,
            "ending": trace.ending_count,
        },
    }


__all__ = ["export_visualization"]
