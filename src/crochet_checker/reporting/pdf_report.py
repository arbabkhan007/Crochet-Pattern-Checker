"""Printable PDF report (spec §19).

Compositional: renders the Markdown report through the existing PDF pipeline
when available, otherwise returns the Markdown source. Never fabricates a PDF.
"""

from __future__ import annotations

from typing import List

from crochet_checker.reporting.findings import NormalizedFinding
from crochet_checker.reporting.markdown_report import build_markdown_report
from crochet_checker.reporting.scoring import PatternScore


def build_pdf_report(
    pattern_id: str,
    findings: List[NormalizedFinding],
    score: PatternScore | None = None,
    engine_status: str = "",
) -> bytes | str:
    """Build a printable PDF report, or Markdown source if PDF is unavailable.

    Returns ``bytes`` when the PDF pipeline succeeds, otherwise the Markdown
    string (so the caller can see that PDF generation was not possible rather
    than receiving a fabricated document).
    """
    markdown = build_markdown_report(pattern_id, findings, score, engine_status)
    try:
        from crochet_checker.pdf.generator import generate_pdf  # type: ignore

        result = generate_pdf(markdown)  # type: ignore[arg-type]
        if isinstance(result, (bytes, bytearray)):
            return bytes(result)
    except Exception:
        pass
    return markdown
