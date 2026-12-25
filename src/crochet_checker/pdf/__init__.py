"""PDF generation + real page-quality inspection package."""

from .generator import TEMPLATES, PDFConfig, PDFGenerator, generate_pdf_html
from .quality import (
    PdfQualityReport,
    QualityCheck,
    assessed_categories_for,
    inspect_pdf_quality,
    quality_findings,
    should_assess_pdf_publication,
)


def generate_pdf(pattern, output_path: str, format: str = "modern") -> str:
    """
    Backward-compatible PDF generation entry point.

    The current generator writes PDF-ready HTML or a PDF depending on the
    configured backend. The output path is returned for legacy callers.
    """
    template = format if format in TEMPLATES else "minimal"
    PDFGenerator(PDFConfig(template=template)).save(output_path, pattern)
    return output_path


__all__ = [
    "TEMPLATES",
    "PDFConfig",
    "PDFGenerator",
    "generate_pdf",
    "generate_pdf_html",
    # Real page-quality inspection (separate from extraction)
    "PdfQualityReport",
    "QualityCheck",
    "inspect_pdf_quality",
    "should_assess_pdf_publication",
    "quality_findings",
    "assessed_categories_for",
]
