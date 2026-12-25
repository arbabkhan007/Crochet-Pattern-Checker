"""Human-readable Markdown report (spec §15, §16).

Renders the same normalized findings and pattern score as the JSON report.
The pattern-review verdict here is NOT the repository release-gate verdict.
"""

from __future__ import annotations

from typing import List

from crochet_checker.reporting.findings import NormalizedFinding
from crochet_checker.reporting.scoring import PatternScore


def build_markdown_report(
    pattern_id: str,
    findings: List[NormalizedFinding],
    score: PatternScore | None = None,
    engine_status: str = "",
) -> str:
    """Build a Markdown report for one pattern."""
    lines: List[str] = []
    lines.append(f"# Crochet Pattern Review — {pattern_id}")
    lines.append("")
    lines.append(f"- Engine status: `{engine_status or 'NOT_ASSESSED'}`")
    if score is not None:
        lines.append(f"- Pattern score: **{score.total}/100** — verdict `{score.verdict}`")
        if getattr(score, "verdict_basis", ""):
            # The verdict basis carries why this verdict was reached (e.g.
            # an incomplete assessment because text extraction failed) —
            # the reason stays visible in the combined report.
            lines.append(f"- Verdict basis: {score.verdict_basis}")
        lines.append(f"- Confidence: {score.confidence} · Coverage: {score.coverage}")
        lines.append("")
        lines.append("## Category scores")
        lines.append("")
        for cat, val in score.category_scores.items():
            assessed = score.category_assessed.get(cat, False)
            lines.append(f"- {cat}: {val} ({'assessed' if assessed else 'NOT assessed'})")
        if score.deductions:
            lines.append("")
            lines.append("## Deductions")
            lines.append("")
            for d in score.deductions:
                lines.append(f"- {d}")
    lines.append("")
    lines.append(f"## Findings ({len(findings)})")
    lines.append("")
    if not findings:
        lines.append("No findings. (Absence of findings is not a claim of correctness.)")
    for f in findings:
        lines.append(
            f"- **[{f.severity}]** `{f.rule_id}` ({f.classification}) — {f.explanation}"
        )
        if f.evidence:
            lines.append(f"  - evidence: {f.evidence}")
        if f.root_cause_ids:
            lines.append(f"  - root causes: {', '.join(f.root_cause_ids)}")
    lines.append("")
    lines.append("_Physical testing was not performed and is excluded from this score._")
    lines.append("")
    return "\n".join(lines)
