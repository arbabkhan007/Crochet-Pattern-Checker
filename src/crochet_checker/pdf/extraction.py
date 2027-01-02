"""PDF text-extraction pipeline wired to the canonical engine (spec §16).

Extracts text from an untrusted PDF with strict limits and runs the SAME
authoritative deterministic engine used by every other entry point. Extraction
failures are reported honestly — a failed extraction can never become a pass.

Security (spec §20): size limits, no code execution, all failures captured
as data (never raised into a false verdict).
"""

from __future__ import annotations

import io
import re
from dataclasses import dataclass
from typing import Any

from crochet_checker.verification.engine import verify_text
from crochet_checker.verification.models import EngineTrace

# Spec §20 limits.
MAX_PDF_BYTES = 20 * 1024 * 1024  # 20 MB
MAX_PAGES = 500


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
    engine: dict[str, Any] | None = None
    engine_status: str = "NOT_EXECUTED"
    pipeline: str = "pdf_extraction"
    parity_reference: str | None = None
    note: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "pipeline": self.pipeline,
            "extraction_status": self.extraction.status,
            "extraction_error": self.extraction.error,
            "page_count": self.extraction.page_count,
            "engine_status": self.engine_status,
            "engine_trace": self.engine,
            "note": self.note or (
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


def _extraction_unreliable(text: str, findings: list) -> bool:
    """True when extracted layout prose was glued into pattern pieces.

    PDF extraction drops markdown structure: cover panels and wrapped
    prose can be read as piece headings, after which the "instructions"
    of a whole document cascade into hundreds of underflow findings
    inside one fabricated piece. That signature — at least 100 findings,
    at least half of them in a single piece, and at least 15 findings
    per round header in that piece's segment — means the extracted text
    is not checkable as written pattern text. A genuinely wrong pattern
    (one piece, cascading count errors) produces far fewer findings per
    round header and still fails normally.
    """
    if len(findings) < 100:
        return False
    from collections import Counter

    counts = Counter(
        str(getattr(f, "source_location", "") or "").split("/")[0]
        for f in findings
    )
    top_name, top_count = counts.most_common(1)[0]
    if top_count < 0.5 * len(findings):
        return False
    from crochet_checker.parser.normalizer import sanitize_pattern_text
    from crochet_checker.parser.parser import detect_pattern_pieces

    clean = sanitize_pattern_text(text)
    lines = clean.splitlines()

    def norm(value: str) -> str:
        return re.sub(r"[^A-Z0-9]+", "_", str(value).upper()).strip("_")

    for piece in detect_pattern_pieces(clean):
        if norm(piece.get("name", "")) != norm(top_name):
            continue
        start = max(int(piece.get("start_line", 1)) - 1, 0)
        end = int(piece.get("end_line", len(lines)))
        segment = "\n".join(lines[start:end])
        headers = len(re.findall(r"(?mi)^\s*(?:rounds?|rnds?|r)\s*\d+\b", segment))
        return headers > 0 and top_count / headers >= 15
    return False


def _dropped_round_pieces(text: str) -> list[str]:
    """Names of parsed pieces whose rounds the canonical translator drops.

    The translator only executes segments that look like real pattern
    pieces (``_segment_is_executable``); prose-only pieces synthesized
    from wrapped text are rightly skipped. But a piece carrying real
    round content — at least two numbered round/row items, at least one
    with a written stitch total — that the translator refuses means the
    extraction could not be segmented into checkable pieces: the PDF
    must be reported NEEDS_REVIEW rather than passing on the remaining
    pieces or failing on glued prose.
    """
    try:
        from crochet_checker.parser.parser import CrochetParser
        from crochet_checker.verification.engine import _segment_is_executable

        parsed = CrochetParser().parse(text)
    except Exception:
        return []
    dropped: list[str] = []
    for piece in getattr(parsed, "pieces", None) or []:
        rounds = list(getattr(piece, "rounds", []) or [])
        rows = list(getattr(piece, "rows", []) or [])
        items = rounds + rows
        if not items or _segment_is_executable(rounds, rows):
            continue
        numbered = [
            it
            for it in items
            if isinstance(
                getattr(it, "round_number", getattr(it, "row_number", None)), int
            )
        ]
        has_stated = any(
            getattr(inst, "stated_stitch_count", None) is not None
            for it in numbered
            for inst in (getattr(it, "instructions", []) or [])
        )
        if len(numbered) >= 2 and has_stated:
            dropped.append(str(getattr(piece, "name", "") or "piece"))
    return dropped


def verify_pdf(data: bytes, pid: str = "pdf-pattern") -> PdfVerificationResult:
    """Extract a PDF and run the canonical engine on the extracted text.

    Complete normalized engine output (``EngineTrace.to_dict()``) is returned
    for cross-entry-point parity. When extraction fails, the engine is NOT
    executed and ``engine_status`` stays ``NOT_EXECUTED`` — an unexecuted
    pipeline can never be reported as a pass. When extraction succeeded but
    the layout glued cover/prose text into fabricated pieces (the engine
    trace shows the cascade), the pipeline status is ``NEEDS_REVIEW`` with
    an explanation instead of a false ``VERIFIED_FAIL``; the complete
    engine trace is still returned for parity inspection.
    """
    extraction = extract_text(data)
    if extraction.status != "success":
        return PdfVerificationResult(extraction=extraction)
    trace: EngineTrace = verify_text(extraction.text, pid=pid)
    dropped_pieces = _dropped_round_pieces(extraction.text)
    if dropped_pieces:
        return PdfVerificationResult(
            extraction=extraction,
            engine=trace.to_dict(),
            engine_status="NEEDS_REVIEW",
            note=(
                "Extracted PDF text could not be segmented into checkable "
                f"pieces: {', '.join(dropped_pieces)} carries numbered "
                "rounds the verifier did not execute (page furniture or "
                "wrapped prose was read as piece structure). Check the "
                "pattern source text instead; extracted PDF text cannot "
                "be verified reliably."
            ),
        )
    if trace.status == "EXECUTION_ERROR":
        # The canonical parser could not read the extracted text at all.
        # For the PDF entry point that is an unreadable extraction, never
        # a pattern error: report NEEDS_REVIEW with the trace attached.
        # (verify_text itself still returns EXECUTION_ERROR for direct
        # callers, where a malformed pattern must not pass silently.)
        return PdfVerificationResult(
            extraction=extraction,
            engine=trace.to_dict(),
            engine_status="NEEDS_REVIEW",
            note=(
                "Extracted PDF text could not be parsed into a checkable "
                "pattern (the canonical engine reported EXECUTION_ERROR). "
                "Check the pattern source text instead; extracted PDF "
                "text the parser cannot read is never reported as a "
                "pattern error."
            ),
        )
    if _extraction_unreliable(extraction.text, list(trace.findings or [])):
        return PdfVerificationResult(
            extraction=extraction,
            engine=trace.to_dict(),
            engine_status="NEEDS_REVIEW",
            note=(
                "Extracted PDF text is layout prose, not checkable pattern "
                "text: cover/wrapped prose was read as piece instructions "
                "and cascaded into hundreds of findings in one fabricated "
                "piece. Check the pattern source text instead; extracted "
                "PDF text cannot be verified reliably."
            ),
        )
    return PdfVerificationResult(
        extraction=extraction,
        engine=trace.to_dict(),
        engine_status=trace.status,
    )


__all__ = ["extract_text", "verify_pdf", "ExtractionResult",
           "PdfVerificationResult", "MAX_PDF_BYTES", "MAX_PAGES"]
