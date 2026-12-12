"""Regression tests for the integrated four-layer release pipeline."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
import sys
import types

import pytest

from crochet_checker.cli import cli
from crochet_checker.validation import (
    FourLayerValidationPipeline,
    LayerStatus,
    verify_report_digest,
)
from crochet_checker.validation.publication_quality import compare_pdf_anchors


COMPLETE_SOURCE = """# Tiny Ornament

## Materials
- Cotton yarn
- 3.5 mm hook

## Gauge
Gauge: 6 sc and 6 rows = 1 in.

## Instructions
Round 1: 6 sc in MR (6)
Round 2: inc in each st around (12)
"""

PDF_TEXT = """R1
6 sc in MR
(6)
R2
inc in each st around
(12)
"""


class _FakePage:
    def extract_text(self):
        return PDF_TEXT


class _FakePdfReader:
    def __init__(self, *_args, **_kwargs):
        self.is_encrypted = False
        self.pages = [_FakePage()]


class _ApprovedAiRunner:
    async def run(self, _source_text):
        return {
            "gate": {
                "approved": True,
                "status": "APPROVED FOR WRITTEN-TEXT CHECKS ONLY",
                "approval_scope": "Written-text review only",
                "blockers": [],
            },
            "ai_consensus": {
                "status": "GROUNDED_FINDINGS_AGREED",
                "grounded_findings": 0,
                "ungrounded_findings": 0,
            },
            "findings": [],
            "telemetry": {"provider_call_count": 2},
        }


class _DisapprovedAiRunner:
    def run(self, _source_text):
        return {
            "gate": {
                "approved": False,
                "status": "NOT APPROVED – HUMAN REVIEW REQUIRED",
                "blockers": [{"code": "human_review", "message": "Review needed"}],
            },
            "ai_consensus": {"status": "DISPUTED_OR_UNRESOLVED"},
            "findings": [],
            "telemetry": {"provider_call_count": 1},
        }


def _mock_pdf_dependencies(monkeypatch, tmp_path: Path) -> Path:
    pdf_path = tmp_path / "tiny-ornament.pdf"
    pdf_path.write_bytes(b"%PDF-1.7\nunit test fixture\n")
    monkeypatch.setitem(
        sys.modules, "PyPDF2", types.SimpleNamespace(PdfReader=_FakePdfReader)
    )
    from crochet_checker.utils import pdf_reader

    monkeypatch.setattr(pdf_reader, "extract_text_from_pdf", lambda _path: PDF_TEXT)
    return pdf_path


def test_pipeline_runs_deterministic_layers_and_marks_optional_ai_not_run():
    report = asyncio.run(FourLayerValidationPipeline().run(COMPLETE_SOURCE))
    data = report.to_dict()

    assert data["layers"]["mathematical"]["status"] == LayerStatus.PASS.value
    assert data["layers"]["construction"]["status"] == LayerStatus.PASS.value
    assert data["layers"]["ai_review"]["status"] == LayerStatus.NOT_RUN.value
    assert data["layers"]["publication"]["status"] == LayerStatus.INCONCLUSIVE.value
    assert not data["ready_for_release"]
    assert data["release_gate"]["status"] == "NEEDS_REVIEW"
    assert "physical sample" in data["layers"]["construction"]["limitations"][0]
    assert verify_report_digest(data)


def test_pipeline_release_gate_passes_only_with_artifact_and_human_signoffs(
    monkeypatch, tmp_path
):
    pdf_path = _mock_pdf_dependencies(monkeypatch, tmp_path)
    pipeline = FourLayerValidationPipeline(ai_runner=_ApprovedAiRunner())
    report = asyncio.run(
        pipeline.run(
            COMPLETE_SOURCE,
            pdf_path=str(pdf_path),
            include_ai_review=True,
            manual_signoffs={
                "physical_sample_review": True,
                "visual_pdf_review": True,
                "safety_review": True,
            },
        )
    )
    data = report.to_dict()

    assert data["layers"]["mathematical"]["status"] == LayerStatus.PASS.value
    assert data["layers"]["construction"]["status"] == LayerStatus.PASS.value
    assert data["layers"]["ai_review"]["status"] == LayerStatus.PASS.value
    assert data["layers"]["publication"]["status"] == LayerStatus.PASS.value
    assert data["ready_for_release"] is True
    assert data["release_gate"]["status"] == "READY"
    assert data["layers"]["publication"]["evidence"]["pdf"]["source_anchor_check"][
        "coverage_complete"
    ]
    assert data["layers"]["publication"]["evidence"]["artifact_identity"]["pair_sha256"]
    assert verify_report_digest(data)


def test_math_failure_blocks_release_without_being_overridden_by_ai():
    broken = """# Broken
Round 1: 6 sc in MR (6)
Round 2: 12 sc in each st around (12)
"""
    report = asyncio.run(
        FourLayerValidationPipeline(ai_runner=_ApprovedAiRunner()).run(
            broken,
            include_ai_review=True,
            manual_signoffs={
                "physical_sample_review": True,
                "visual_pdf_review": True,
                "safety_review": True,
            },
        )
    )
    data = report.to_dict()
    assert data["layers"]["mathematical"]["status"] == LayerStatus.FAIL.value
    assert data["release_gate"]["status"] == "BLOCKED"
    assert not data["ready_for_release"]


def test_required_ai_review_is_inconclusive_when_provider_gate_does_not_approve():
    report = asyncio.run(
        FourLayerValidationPipeline(ai_runner=_DisapprovedAiRunner()).run(
            COMPLETE_SOURCE,
            include_ai_review=True,
            require_ai_review=True,
        )
    )
    data = report.to_dict()
    assert data["layers"]["ai_review"]["status"] == LayerStatus.INCONCLUSIVE.value
    assert "ai_review" in data["release_gate"]["required_layers"]
    assert not data["ready_for_release"]


def test_pdf_anchor_comparison_reports_missing_labels_and_counts():
    result = compare_pdf_anchors(COMPLETE_SOURCE, "R1 (6)\nR2 (11)")
    assert result["coverage_complete"] is False
    assert result["source_anchor_count"] == 2
    assert result["missing_stated_counts"] == [
        {"kind": "round", "number": 2, "stated_count": 12, "line": 12}
    ]

    absent = compare_pdf_anchors(COMPLETE_SOURCE, "No instructions are printed.")
    assert len(absent["missing_labels"]) == 2


def test_manual_signoffs_reject_unknown_and_non_boolean_values():
    with pytest.raises(ValueError, match="Unknown manual sign-off"):
        asyncio.run(
            FourLayerValidationPipeline().run(
                COMPLETE_SOURCE,
                manual_signoffs={"approve_everything": True},
            )
        )
    with pytest.raises(TypeError, match="must be a boolean"):
        asyncio.run(
            FourLayerValidationPipeline().run(
                COMPLETE_SOURCE,
                manual_signoffs={"physical_sample_review": "yes"},
            )
        )


def test_cli_validate_all_writes_json_even_when_gate_is_incomplete(tmp_path):
    from click.testing import CliRunner

    pattern_path = tmp_path / "tiny.md"
    output_path = tmp_path / "audit.json"
    pattern_path.write_text(COMPLETE_SOURCE, encoding="utf-8")

    result = CliRunner().invoke(
        cli,
        ["validate-all", str(pattern_path), "--json", "--output", str(output_path)],
    )

    assert result.exit_code == 1
    data = json.loads(result.output)
    assert data["release_gate"]["status"] == "NEEDS_REVIEW"
    assert output_path.exists()
    assert (
        json.loads(output_path.read_text(encoding="utf-8"))["source_sha256"]
        == data["source_sha256"]
    )
    assert verify_report_digest(data)


def test_report_digest_detects_mutation():
    report = asyncio.run(FourLayerValidationPipeline().run(COMPLETE_SOURCE)).to_dict()
    report["source_sha256"] = "0" * 64
    assert not verify_report_digest(report)
