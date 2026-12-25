"""Machine-readable JSON report (spec §15, §16).

Renders the same normalized findings and pattern score that the Markdown and
PDF reports use, so all three formats agree on verdict and evidence.
"""

from __future__ import annotations

import json
from typing import Any, Dict, List

from crochet_checker.reporting.findings import NormalizedFinding
from crochet_checker.reporting.scoring import PatternScore


def build_json_report(
    pattern_id: str,
    findings: List[NormalizedFinding],
    score: PatternScore | None = None,
    engine_status: str = "",
    engine_version: str = "",
) -> Dict[str, Any]:
    """Build the JSON report dict for one pattern."""
    return {
        "pattern_id": pattern_id,
        "engine_status": engine_status,
        "engine_version": engine_version,
        "findings": [f.to_dict() for f in findings],
        "finding_count": len(findings),
        "pattern_score": score.to_dict() if score is not None else None,
        "physical_testing": "NOT_PERFORMED (excluded from assessment)",
    }


def dump_json_report(report: Dict[str, Any]) -> str:
    """Serialize a JSON report dict to a stable string."""
    return json.dumps(report, indent=2, sort_keys=True)
