"""Publication/content QA for customer-facing crochet pattern deliverables.

The checks are conservative: text rules can flag missing content and compare
extractable PDF anchors, but they cannot certify visual legibility, safety,
fit, or the accuracy of a physically made item.
"""

from __future__ import annotations

from collections import Counter
import hashlib
from pathlib import Path
import re
from typing import Any

from .audit_rules import audit_findings
from .pipeline_models import (
    FindingSeverity,
    LayerReport,
    LayerStatus,
    PipelineFinding,
)


_TITLE_LINE = re.compile(r"^\s*(?:#{1,2}\s+\S|title\s*:\s*\S)", re.IGNORECASE)
_MATERIALS_LINE = re.compile(
    r"^\s*(?:#{1,6}\s*)?materials(?:\s+(?:and|&)\s+supplies|\s+list)?\s*:?(?:\s+.+)?\s*$",
    re.IGNORECASE,
)
_MATERIALS_INLINE = re.compile(r"^\s*materials\s*:\s*\S", re.IGNORECASE)
_GAUGE_VALUE = re.compile(
    r"\bgauge\b[^\n]{0,100}\d"
    r"|\b\d+(?:\.\d+)?\s*(?:sc\s*)?(?:sts?|stitches)\s*(?:and|[,/]\s*)"
    r"\d+(?:\.\d+)?\s*(?:rows?|rnds?|rounds?)\b",
    re.IGNORECASE,
)
_SIZE_CLAIM = re.compile(
    r"\b(?:finished\s+(?:size|measurements?|height|width)|size\s+range|"
    r"wearable|fit(?:s|ting)?|sized\s+to\s+fit)\b",
    re.IGNORECASE,
)
_SAFETY_SENSITIVE = re.compile(
    r"\b(?:safety\s+eyes?|buttons?|beads?|snap\s+fasteners?|wire|"
    r"pipe\s+cleaners?|magnets?|small\s+parts|infants?|bab(?:y|ies)|"
    r"children|toddler)\b",
    re.IGNORECASE,
)
_SAFETY_NOTE = re.compile(
    r"\b(?:warning|caution|choking|adult\s+supervision|not\s+suitable\s+for|"
    r"not\s+for\s+children|under\s+3|age\s*\d+|small\s+parts\s+warning)\b",
    re.IGNORECASE,
)
_ROW_HEADER = re.compile(
    r"^(?P<kind>round|rnd|row|r)\s*\.?\s*(?P<number>\d+)\b",
    re.IGNORECASE,
)


def _status(findings: list[PipelineFinding]) -> LayerStatus:
    severities = {
        str(getattr(item.severity, "value", item.severity)) for item in findings
    }
    if FindingSeverity.ERROR.value in severities:
        return LayerStatus.FAIL
    if FindingSeverity.REVIEW.value in severities:
        return LayerStatus.INCONCLUSIVE
    if FindingSeverity.WARNING.value in severities:
        return LayerStatus.PASS_WITH_WARNINGS
    return LayerStatus.PASS


def _has_materials(text: str) -> bool:
    for raw in text.splitlines():
        line = raw.strip().strip("*_`")
        if _MATERIALS_INLINE.match(line) or _MATERIALS_LINE.match(line):
            return True
    return False


def _has_title(text: str) -> bool:
    return any(_TITLE_LINE.match(line) for line in text.splitlines())


def _has_gauge_value(text: str) -> bool:
    return bool(_GAUGE_VALUE.search(text))


def _source_row_anchors(text: str) -> list[dict[str, Any]]:
    """Extract explicit numbered row/round labels and trailing stated totals."""
    anchors: list[dict[str, Any]] = []
    in_fence = False
    for line_number, raw in enumerate(text.splitlines(), start=1):
        stripped = raw.strip()
        if stripped.startswith(("```", "~~~")):
            in_fence = not in_fence
            continue
        if in_fence or not stripped or stripped.startswith(">"):
            continue
        line = re.sub(r"^\s*[-*+]\s+", "", stripped)
        line = line.lstrip("|").strip()
        line = re.sub(r"^[*_`]+|[*_`]+$", "", line).strip()
        match = _ROW_HEADER.match(line)
        if not match:
            continue
        raw_kind = match.group("kind").casefold()
        kind = "row" if raw_kind == "row" else "round"
        totals = re.findall(r"\((\d+)(?:\s+each)?\)", line, re.IGNORECASE)
        anchors.append(
            {
                "kind": kind,
                "number": int(match.group("number")),
                "stated_count": int(totals[-1]) if totals else None,
                "line": line_number,
            }
        )
    return anchors


def _pdf_label_pattern(kind: str, number: int) -> re.Pattern[str]:
    value = re.escape(str(number))
    if kind == "row":
        return re.compile(rf"\brow\s*\.?\s*{value}\b", re.IGNORECASE)
    # The HTML/PDF generator prints rounds as R1; other publishers often use
    # Round 1 or Rnd 1. These are accepted without treating R10 as R1.
    return re.compile(
        rf"\b(?:round|rnd)\s*\.?\s*{value}\b|\br\s*{value}\b", re.IGNORECASE
    )


def compare_pdf_anchors(source_text: str, pdf_text: str) -> dict[str, Any]:
    """Compare explicit source row labels and declared totals with PDF text.

    This is an anchor-coverage check, not a proof that every sentence or chart
    in the source was reproduced correctly.
    """
    anchors = _source_row_anchors(source_text)
    normalized_pdf = re.sub(r"[ \t]+", " ", pdf_text or "")
    missing_labels: list[dict[str, Any]] = []
    missing_counts: list[dict[str, Any]] = []
    found_labels = 0

    for anchor in anchors:
        matches = list(
            _pdf_label_pattern(anchor["kind"], anchor["number"]).finditer(
                normalized_pdf
            )
        )
        if not matches:
            missing_labels.append(anchor)
            continue
        found_labels += 1
        count = anchor["stated_count"]
        if count is None:
            continue
        count_pattern = re.compile(
            rf"\(\s*{count}\s*(?:stitches?|sts?)?\s*\)|"
            rf"\b{count}\s+stitches?\b",
            re.IGNORECASE,
        )
        nearby = False
        for match in matches:
            start = max(0, match.start() - 180)
            end = min(len(normalized_pdf), match.end() + 500)
            if count_pattern.search(normalized_pdf[start:end]):
                nearby = True
                break
        if not nearby:
            missing_counts.append(anchor)

    return {
        "source_anchor_count": len(anchors),
        "source_anchors_found": found_labels,
        "missing_labels": missing_labels,
        "missing_stated_counts": missing_counts,
        "coverage_complete": bool(anchors)
        and not missing_labels
        and not missing_counts,
        "comparison_scope": "Explicit numbered row/round labels and stated totals only; not a full semantic diff.",
    }


def _hash_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def audit_publication_quality(
    source_text: str,
    pdf_path: str | Path | None = None,
    *,
    require_materials: bool = True,
    require_title: bool = True,
) -> LayerReport:
    """Run content audits and, when supplied, text-extractable PDF checks."""
    findings: list[PipelineFinding] = []
    limitations = [
        "Automated text extraction cannot verify visual legibility, contrast, line breaks, page balance, or print behavior; review the rendered PDF manually.",
        "This audit does not certify product safety, age suitability, fit, gauge accuracy, or a physically made sample.",
    ]
    engines = ["commercial text linters", "publication completeness checks"]
    evidence: dict[str, Any] = {"source_row_anchors": _source_row_anchors(source_text)}

    try:
        text_errors, text_warnings = audit_findings(source_text)
        findings.extend(
            PipelineFinding(
                code="PUB.TEXT.LINTER_ERROR",
                severity=FindingSeverity.ERROR,
                message=message,
            )
            for message in text_errors
        )
        findings.extend(
            PipelineFinding(
                code="PUB.TEXT.LINTER_WARNING",
                severity=FindingSeverity.WARNING,
                message=message,
            )
            for message in text_warnings
        )
        evidence["text_lint"] = {
            "errors": len(text_errors),
            "warnings": len(text_warnings),
        }
    except Exception:
        findings.append(
            PipelineFinding(
                code="PUB.TEXT.LINTER_UNAVAILABLE",
                severity=FindingSeverity.REVIEW,
                message="The commercial text-linter pass did not complete; publication content needs manual review.",
            )
        )
        evidence["text_lint"] = {"status": "unavailable"}

    if require_title and not _has_title(source_text):
        findings.append(
            PipelineFinding(
                code="PUB.METADATA.TITLE_MISSING",
                severity=FindingSeverity.REVIEW,
                message="No clear title heading or Title: field was detected in the source.",
            )
        )
    materials_present = _has_materials(source_text)
    if require_materials and not materials_present:
        findings.append(
            PipelineFinding(
                code="PUB.MATERIALS.SECTION_MISSING",
                severity=FindingSeverity.REVIEW,
                message="No Materials section or Materials: line was detected. Confirm yarn, hook, notions, and quantities before publication.",
            )
        )

    gauge_present = _has_gauge_value(source_text)
    size_claim_present = bool(_SIZE_CLAIM.search(source_text))
    if size_claim_present and not gauge_present:
        findings.append(
            PipelineFinding(
                code="PUB.GAUGE.MISSING_FOR_SIZE_CLAIM",
                severity=FindingSeverity.REVIEW,
                message="The source makes a size/fit claim but no numeric gauge was detected; size reproducibility cannot be assessed.",
            )
        )
    elif not gauge_present:
        findings.append(
            PipelineFinding(
                code="PUB.GAUGE.NOT_STATED",
                severity=FindingSeverity.INFO,
                message="No numeric gauge was detected. Do not treat any simulated dimensions as measured size.",
            )
        )

    safety_sensitive = bool(_SAFETY_SENSITIVE.search(source_text))
    safety_note_present = bool(_SAFETY_NOTE.search(source_text))
    if safety_sensitive and not safety_note_present:
        findings.append(
            PipelineFinding(
                code="PUB.SAFETY.HUMAN_REVIEW_REQUIRED",
                severity=FindingSeverity.REVIEW,
                message="The text mentions hardware, small parts, or a child/infant use case but no clear safety/age warning was detected; a qualified human review is required.",
            )
        )
    elif safety_sensitive:
        findings.append(
            PipelineFinding(
                code="PUB.SAFETY.HUMAN_REVIEW_REQUIRED",
                severity=FindingSeverity.REVIEW,
                message="Safety-sensitive materials or use are present. A written warning does not establish product safety; complete the human safety sign-off.",
            )
        )

    anchors = evidence["source_row_anchors"]
    if not anchors:
        findings.append(
            PipelineFinding(
                code="PUB.CONTENT.NO_NUMBERED_INSTRUCTIONS",
                severity=FindingSeverity.REVIEW,
                message="No numbered row/round instructions were detected for source-to-PDF anchor comparison.",
            )
        )

    if pdf_path is None:
        findings.append(
            PipelineFinding(
                code="PUB.PDF.NOT_PROVIDED",
                severity=FindingSeverity.REVIEW,
                message="No final PDF was supplied; PDF extraction, source/PDF consistency, and artifact identity were not checked.",
            )
        )
        evidence["pdf"] = {"status": "not_provided"}
    else:
        path = Path(pdf_path).expanduser()
        engines.append("PDF structure and text extraction")
        if not path.is_file():
            findings.append(
                PipelineFinding(
                    code="PUB.PDF.FILE_MISSING",
                    severity=FindingSeverity.ERROR,
                    message="The supplied PDF path does not refer to a readable file.",
                )
            )
            evidence["pdf"] = {"status": "missing"}
        else:
            file_size = path.stat().st_size
            pdf_evidence: dict[str, Any] = {
                "filename": path.name,
                "size_bytes": file_size,
                "sha256": _hash_file(path),
            }
            if file_size < 8:
                findings.append(
                    PipelineFinding(
                        code="PUB.PDF.INVALID_FILE",
                        severity=FindingSeverity.ERROR,
                        message="The supplied file is too small to be a valid PDF deliverable.",
                    )
                )
                pdf_evidence["status"] = "invalid"
            elif file_size > 50 * 1024 * 1024:
                findings.append(
                    PipelineFinding(
                        code="PUB.PDF.SIZE_REVIEW",
                        severity=FindingSeverity.REVIEW,
                        message="The PDF exceeds the 50 MiB automated-inspection limit; review its structure and rendering manually.",
                    )
                )
                pdf_evidence["status"] = "not_inspected_size_limit"
            else:
                try:
                    with path.open("rb") as stream:
                        header = stream.read(5)
                    if header != b"%PDF-":
                        raise ValueError("PDF header is missing")
                    from PyPDF2 import PdfReader

                    reader = PdfReader(str(path))
                    if reader.is_encrypted:
                        raise ValueError("encrypted PDFs cannot be inspected")
                    page_texts = [page.extract_text() or "" for page in reader.pages]
                    page_count = len(page_texts)
                    pdf_text = "\n".join(page_texts)
                    pdf_evidence.update(
                        status="inspected",
                        page_count=page_count,
                        pages_with_extractable_text=sum(
                            bool(page.strip()) for page in page_texts
                        ),
                        extracted_characters=len(pdf_text),
                    )
                    if page_count == 0:
                        findings.append(
                            PipelineFinding(
                                code="PUB.PDF.NO_PAGES",
                                severity=FindingSeverity.ERROR,
                                message="The supplied PDF contains no pages.",
                            )
                        )
                    elif not pdf_text.strip():
                        findings.append(
                            PipelineFinding(
                                code="PUB.PDF.NO_EXTRACTABLE_TEXT",
                                severity=FindingSeverity.REVIEW,
                                message="No selectable text could be extracted. The PDF may be image-only; visually verify every page and its source correspondence.",
                            )
                        )
                    else:
                        try:
                            from ..utils.pdf_reader import extract_text_from_pdf

                            extracted = extract_text_from_pdf(str(path))
                        except Exception:
                            extracted = pdf_text
                        anchors_result = compare_pdf_anchors(source_text, extracted)
                        pdf_evidence["source_anchor_check"] = anchors_result
                        if anchors_result["source_anchor_count"] == 0:
                            # The earlier source finding explains why no
                            # comparison could be made; do not report twice.
                            pass
                        elif not anchors_result["coverage_complete"]:
                            findings.append(
                                PipelineFinding(
                                    code="PUB.PDF.SOURCE_ANCHOR_REVIEW",
                                    severity=FindingSeverity.REVIEW,
                                    message="One or more numbered source rows/rounds or stated totals could not be confirmed in nearby extracted PDF text. Review the PDF against the source; this is an anchor check, not a full semantic diff.",
                                    evidence={
                                        "missing_labels": anchors_result[
                                            "missing_labels"
                                        ],
                                        "missing_stated_counts": anchors_result[
                                            "missing_stated_counts"
                                        ],
                                    },
                                )
                            )
                    if page_count and any(not item.strip() for item in page_texts):
                        findings.append(
                            PipelineFinding(
                                code="PUB.PDF.PARTIAL_TEXT_EXTRACTION",
                                severity=FindingSeverity.REVIEW,
                                message="At least one PDF page has no extractable text; check for missing, image-only, or inaccessible content.",
                            )
                        )
                    if page_count == 0:
                        pdf_evidence["status"] = "invalid"
                except Exception:
                    findings.append(
                        PipelineFinding(
                            code="PUB.PDF.UNREADABLE",
                            severity=FindingSeverity.REVIEW,
                            message="The PDF could not be safely inspected (for example, it may be encrypted, malformed, or missing a supported reader).",
                        )
                    )
                    pdf_evidence["status"] = "unreadable"
            evidence["pdf"] = pdf_evidence

    pdf_sha256 = (evidence.get("pdf") or {}).get("sha256")
    source_sha256 = hashlib.sha256(
        source_text.replace("\r\n", "\n").replace("\r", "\n").encode("utf-8")
    ).hexdigest()
    evidence["artifact_identity"] = {
        "source_sha256": source_sha256,
        "pdf_sha256": pdf_sha256,
        "pair_sha256": (
            hashlib.sha256(
                f"{source_sha256}\0{pdf_sha256}\0CPC-FOUR-LAYER-1".encode("utf-8")
            ).hexdigest()
            if pdf_sha256
            else None
        ),
        "identity_scope": "Hashes bind this report to the supplied source/PDF bytes; they are not a digital signature or proof that the PDF was generated from that source.",
    }

    return LayerReport(
        layer_id="publication",
        title="Publication quality and source/PDF integrity",
        status=_status(findings),
        engines_run=engines,
        findings=findings,
        evidence=evidence,
        limitations=limitations,
    )
