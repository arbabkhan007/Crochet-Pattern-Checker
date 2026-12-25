"""Reporting: findings, scoring, JSON / Markdown / PDF reports (spec §15).

Compositional package. ``findings.py`` normalizes findings from every source
into one schema; ``scoring.py`` implements the transparent 100-point pattern
quality score; the report modules render the same normalized data.
"""

from crochet_checker.reporting.findings import NormalizedFinding, normalize_findings
from crochet_checker.reporting.json_report import build_json_report
from crochet_checker.reporting.markdown_report import build_markdown_report
from crochet_checker.reporting.pdf_report import build_pdf_report
from crochet_checker.reporting.scoring import PatternScore, score_pattern

__all__ = [
    "NormalizedFinding",
    "PatternScore",
    "build_json_report",
    "build_markdown_report",
    "build_pdf_report",
    "normalize_findings",
    "score_pattern",
]
