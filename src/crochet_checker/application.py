"""Application orchestrator (spec §4, §19).

The ONE call path every production entry point uses:

1. Canonical deterministic engine (:func:`verify_text`) — authoritative.
2. Semantic validation (construction / assembly / dimensions / materials /
   gauge / consistency) — compositional façade over ``validation/``.
3. Ambiguity classification — ambiguous ≠ error, unsupported ≠ pass.
4. Finding normalization (classification/severity/offsets/category preserved)
   + transparent 100-point pattern score with per-category deductions.
5. Optional supplementary AI review (never overrides deterministic results).

Physical testing is excluded. No human approval workflow exists here.
Categories whose pipeline did not run (notably PDF publication quality in
this text-only review) are reported as NOT assessed — never full marks.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from crochet_checker.core.results import VerificationResult
from crochet_checker.reporting.findings import normalize_findings
from crochet_checker.reporting.json_report import build_json_report
from crochet_checker.reporting.markdown_report import build_markdown_report
from crochet_checker.reporting.scoring import WEIGHTS, score_pattern
from crochet_checker.semantic.ambiguity import classify_text
from crochet_checker.semantic.consistency import anatomy_findings, turned_row_findings
from crochet_checker.semantic.construction import construction_findings
from crochet_checker.semantic.dimensions import dimension_findings
from crochet_checker.semantic.gauge import gauge_findings
from crochet_checker.semantic.materials import materials_findings
from crochet_checker.verification.engine import verify_text


async def review_pattern(
    pattern_text: str,
    pid: str = "pattern",
    run_ai: bool = False,
    providers: Optional[List[Any]] = None,
    adapters: Optional[Dict[str, Any]] = None,
    min_distinct_models: Optional[int] = None,
    extra_advanced_findings: Optional[List[Any]] = None,
    extra_semantic_categories: Optional[Dict[str, str]] = None,
    extra_assessed_categories: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Review one pattern through every subsystem and return a result dict.

    The deterministic engine runs first and is authoritative. Semantic and
    ambiguity layers add findings but never change engine counts. AI review
    is supplementary and only runs when explicitly requested.

    ``min_distinct_models`` is the application-level diversity requirement:
    it is forwarded to the AI orchestrator and echoed in the result, so the
    configured minimum distinct-model count is visible at this API.

    ``extra_advanced_findings`` / ``extra_semantic_categories`` /
    ``extra_assessed_categories`` let a container workflow (PDF) fold its
    deterministic findings into the SAME normalization + scoring pass —
    used by :func:`review_pdf_pattern`.
    """
    # 1. Authoritative deterministic engine.
    trace = verify_text(pattern_text, pid=pid)
    result = VerificationResult.from_trace(trace)

    # 2. Semantic validation, grouped by scoring category so each finding is
    #    attributed to the bucket it actually belongs to. The cross-section
    #    group is composed from the anatomy + turned-row rules ONLY — the
    #    ambiguity classifier is NOT re-run here (see step 3). classify_text
    #    executes exactly ONCE per review; previously it ran both directly and
    #    inside consistency_findings, duplicating one source issue into two
    #    records (double deduction risk).
    sem_groups: Dict[str, List[Any]] = {
        "construction_assembly": construction_findings(pattern_text),
        "gauge_dimensions": (
            dimension_findings(pattern_text) + gauge_findings(pattern_text)
        ),
        "materials": materials_findings(pattern_text),
        "cross_section": anatomy_findings(pattern_text) + turned_row_findings(pattern_text),
    }
    semantic_categories: Dict[str, str] = {
        getattr(f, "code", ""): cat
        for cat, group in sem_groups.items()
        for f in group
    }
    semantic = [f for group in sem_groups.values() for f in group]
    if extra_semantic_categories:
        semantic_categories.update(extra_semantic_categories)
    if extra_advanced_findings:
        semantic = semantic + list(extra_advanced_findings)

    # 3. Ambiguity classification — the ONE classification pass per review
    #    (ambiguous ≠ error; unsupported ≠ pass).
    classified = classify_text(pattern_text)

    # 4. Optional supplementary AI review (per-role, failure-tolerant).
    ai_summary: Optional[Dict[str, Any]] = None
    ai_findings: List[Any] = []
    if run_ai:
        from crochet_checker.ai_review.orchestrator import run_ai_review

        ai_summary = await run_ai_review(
            pattern_text, trace=trace, semantic_findings=semantic,
            providers=providers, adapters=adapters,
            min_distinct_models=min_distinct_models,
        )
        ai_findings = list(ai_summary.get("ai_findings", []))

    # 5. Normalize + score. Offsets are resolved against the original text.
    findings = normalize_findings(
        engine_findings=list(trace.findings),
        advanced_findings=semantic,
        classified_issues=classified,
        ai_findings=ai_findings,
        semantic_categories=semantic_categories,
        pattern_text=pattern_text,
    )
    # Categories actually executed in THIS review: the engine always runs,
    # semantic groups always run. PDF publication quality is NOT assessed
    # here (no PDF pipeline in the text review) and must score 0/flagged.
    assessed = [
        cat for cat, ran in (
            ("stitch_arithmetic", True),
            ("instruction_clarity", True),
            ("construction_assembly", True),
            ("gauge_dimensions", True),
            ("materials", True),
            ("cross_section", True),
            ("pdf_publication", False),
        )
        if ran and cat in WEIGHTS
    ]
    if extra_assessed_categories:
        assessed = assessed + [
            c for c in extra_assessed_categories
            if c in WEIGHTS and c not in assessed
        ]
    score = score_pattern(
        findings,
        assessed_categories=assessed,
        engine_status=trace.status,
    )

    json_report = build_json_report(
        pattern_id=pid,
        findings=findings,
        score=score,
        engine_status=trace.status,
        engine_version=trace.engine_version,
    )
    markdown_report = build_markdown_report(
        pattern_id=pid,
        findings=findings,
        score=score,
        engine_status=trace.status,
    )

    return {
        "pattern_id": pid,
        "engine_status": trace.status,
        "engine_version": trace.engine_version,
        # Complete normalized engine output for cross-entry-point parity.
        "engine_trace": trace.to_dict(),
        "verification": result.to_dict(),
        "findings": [f.to_dict() for f in findings],
        "pattern_score": score.to_dict(),
        "json_report": json_report,
        "markdown_report": markdown_report,
        "ai_review": ai_summary,
        # Application-level diversity requirement (None = not configured).
        "min_distinct_models": min_distinct_models,
        "physical_testing": "NOT_PERFORMED (excluded from assessment)",
    }


async def review_pdf_pattern(
    pdf_data: bytes,
    pid: str = "pattern",
    run_ai: bool = False,
    providers: Optional[List[Any]] = None,
    adapters: Optional[Dict[str, Any]] = None,
    min_distinct_models: Optional[int] = None,
) -> Dict[str, Any]:
    """Review a REAL PDF through extraction + deterministic quality checks.

    Workflow (defect fix: the quality module is connected to the actual PDF
    review path, not just unit-tested):

    1. Validate the input container (non-empty bytes with a ``%PDF-``
       header — invalid input raises, it never silently passes).
    2. Extract the text deterministically (``pdf.extraction.extract_text``).
    3. Run the deterministic page inspector (``pdf.quality
       .inspect_pdf_quality``) on the ACTUAL PDF bytes.
    4. Feed the extracted text plus the normalized PDF quality findings
       through the standard :func:`review_pattern` pipeline, so the
       ``pdf_publication`` category participates in the combined report
       and the transparent score.

    Publication assessment honesty: the category is assessed ONLY when real
    pages were inspected. If inspection cannot run (backend unavailable,
    unopenable document, failed extraction), the category stays
    NOT_ASSESSED and the overall verdict is incomplete — never a silent
    pass. A synthetic round-trip is never proof of publication quality.
    """
    from .pdf.extraction import extract_text
    from .pdf.quality import (
        inspect_pdf_quality,
        quality_findings,
        should_assess_pdf_publication,
    )

    # 1. Validate the container — an invalid input is an explicit error.
    if not isinstance(pdf_data, (bytes, bytearray)):
        raise ValueError("pdf_data must be PDF bytes")
    pdf_bytes = bytes(pdf_data)
    if not pdf_bytes:
        raise ValueError("pdf_data is empty")
    if b"%PDF-" not in pdf_bytes[:1024]:
        raise ValueError("input is not a PDF (missing %PDF- header)")

    # 2. Deterministic text extraction (failures are reported, not passed).
    extraction = extract_text(pdf_bytes)
    text = extraction.text if extraction.status == "success" else ""

    # 3. Deterministic page inspection on the real PDF.
    try:
        report = inspect_pdf_quality(pdf_bytes)
    except Exception as exc:  # noqa: BLE001 - inspection failure is evidence
        report = None
        inspection_error = f"{type(exc).__name__}: {exc}"
    else:
        inspection_error = ""
    inspected = should_assess_pdf_publication(report)
    qfindings = quality_findings(report) if report is not None else []
    pdf_categories = {getattr(f, "code", ""): "pdf_publication"
                      for f in qfindings}

    # 4. Standard review of the extracted text, with the quality findings
    #    folded into the SAME normalization + scoring pass. The category is
    #    added to the assessed set ONLY when real inspection ran.
    result = await review_pattern(
        text,
        pid=pid,
        run_ai=run_ai,
        providers=providers,
        adapters=adapters,
        min_distinct_models=min_distinct_models,
        extra_advanced_findings=list(qfindings),
        extra_semantic_categories=pdf_categories,
        extra_assessed_categories=(["pdf_publication"] if inspected else []),
    )

    result["pdf_quality"] = {
        "extraction_status": extraction.status,
        "extraction_error": extraction.error,
        "extracted_page_count": extraction.page_count,
        "inspection_ran": inspected,
        "quality_status": (report.status if report is not None else "NOT_RUN"),
        "quality_assessment": ("ASSESSED" if inspected else "NOT_ASSESSED"),
        "inspection_error": inspection_error,
        "report": report.to_dict() if report is not None else None,
        "finding_count": len(qfindings),
        "note": (
            "pdf_publication assessed from REAL page inspection."
            if inspected else
            "pdf_publication NOT_ASSESSED (inspection did not run): the "
            "overall verdict is incomplete — a synthetic round-trip is "
            "never publication proof."
        ),
    }
    return result


__all__ = ["review_pattern", "review_pdf_pattern"]
