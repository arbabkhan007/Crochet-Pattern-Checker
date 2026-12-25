"""PDF text-extraction pipeline wired to the canonical engine (spec §16).

Extracts text from an untrusted PDF with strict limits and runs the SAME
authoritative deterministic engine used by every other entry point. Extraction
failures are reported honestly — a failed extraction can never become a pass.

Security (spec §20): size limits, no code execution, all failures captured
as data (never raised into a false verdict).
"""

from __future__ import annotations

import io
from dataclasses import dataclass, field
from typing import Any, Dict, Optional

# Spec §20 limits.
MAX_PDF_BYTES = 20 * 1024 * 1024  # 20 MB
MAX_PAGES = 500

from crochet_checker.verification.engine import verify_text
from crochet_checker.verification.models import EngineTrace


@dataclass
class ExtractionResult:
    """Outcome of a PDF text extraction attempt."""

    status: str = "failed"  # success | failed
    text: str = ""
    page_count: int = 0
    error: str = ""
    truncated: bool = False


@dataclass
class PdfVerificationResult:
    """Full PDF-pipeline result: extraction status + canonical engine output."""

    extraction: ExtractionResult
    engine: Optional[Dict[str, Any]] = None
    engine_status: str = "NOT_EXECUTED"
    pipeline: str = "pdf_extraction"
    parity_reference: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "pipeline": self.pipeline,
            "extraction_status": self.extraction.status,
            "extraction_error": self.extraction.error,
            "page_count": self.extraction.page_count,
            "engine_status": self.engine_status,
            "engine_trace": self.engine,
            "note": (
                "Extraction failure is reported, never converted into a pass."
            ),
        }


def extract_text(data: bytes) -> ExtractionResult:
    """Extract text from PDF bytes under strict limits.

    Never raises: every failure is returned as ``status="failed"`` with the
    error recorded (spec §14: extraction failures must be reported).
    """
    if not isinstance(data, (bytes, bytearray)):
        return ExtractionResult(status="failed",
                                error="input must be PDF bytes")
    data = bytes(data)
    if not data:
        return ExtractionResult(status="failed", error="empty input")
    if len(data) > MAX_PDF_BYTES:
        return ExtractionResult(
            status="failed",
            error=f"file exceeds {MAX_PDF_BYTES} byte limit",
        )
    if not data.startswith(b"%PDF"):
        return ExtractionResult(status="failed",
                                error="missing %PDF header")
    try:
        from pypdf import PdfReader
    except Exception as exc:  # noqa: BLE001 - missing dependency is a report
        return ExtractionResult(
            status="failed",
            error=f"PDF library unavailable: {type(exc).__name__}",
        )
    try:
        reader = PdfReader(io.BytesIO(data))
        if len(reader.pages) > MAX_PAGES:
            return ExtractionResult(
                status="failed",
                error=f"document exceeds {MAX_PAGES} pages",
            )
        parts = []
        for page in reader.pages:
            parts.append(page.extract_text() or "")
        text = "\n".join(parts)
        if not text.strip():
            return ExtractionResult(
                status="failed",
                page_count=len(reader.pages),
                error="no extractable text (image-only or protected PDF)",
            )
        return ExtractionResult(
            status="success",
            text=text,
            page_count=len(reader.pages),
        )
    except Exception as exc:  # noqa: BLE001 - malformed PDF must not crash
        return ExtractionResult(
            status="failed",
            error=f"{type(exc).__name__}: {exc}",
        )


def verify_pdf(data: bytes, pid: str = "pdf-pattern") -> PdfVerificationResult:
    """Extract a PDF and run the canonical engine on the extracted text.

    Complete normalized engine output (``EngineTrace.to_dict()``) is returned
    for cross-entry-point parity. When extraction fails, the engine is NOT
    executed and ``engine_status`` stays ``NOT_EXECUTED`` — an unexecuted
    pipeline can never be reported as a pass.
    """
    extraction = extract_text(data)
    if extraction.status != "success":
        return PdfVerificationResult(extraction=extraction)
    trace: EngineTrace = verify_text(extraction.text, pid=pid)
    return PdfVerificationResult(
        extraction=extraction,
        engine=trace.to_dict(),
        engine_status=trace.status,
    )


__all__ = ["extract_text", "verify_pdf", "ExtractionResult",
           "PdfVerificationResult", "MAX_PDF_BYTES", "MAX_PAGES"]
