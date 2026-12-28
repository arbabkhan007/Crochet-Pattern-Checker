"""Integrated four-layer validation and release-gate orchestration.

Layer order is intentional: deterministic arithmetic and written construction
checks run before optional provider review, and the supplied publication artifact
is checked independently at the end. AI never overrides deterministic findings.
"""

from __future__ import annotations

import hashlib
import inspect
import re
from typing import Any
from collections.abc import Mapping

from ..axioms import verify_pattern_axioms
from ..parser.parser import parse_pattern
from ..simulation.assembly_map import written_assembly
from ..simulation.calibration import (
    MeasurementMode,
    SimulationInputs,
    assess_simulation_readiness,
)
from ..model.pattern import Pattern
from ..validation.advanced_checks import (
    find_advanced_findings,
    parse_numbered_assembly_steps,
)
from ..validation.publication_quality import audit_publication_quality
from ..validation.row_transitions import validate_row_transitions
from ..validation.text_counts import validate_stitch_counts_text
from ..verification.limits import (
    assembly_gaps,
    parser_coverage_notes,
    unread_instruction_lines,
)
from .pipeline_models import (
    FindingSeverity,
    FourLayerReport,
    LayerReport,
    LayerStatus,
    PipelineFinding,
    sha256_json,
)


_REQUIRED_SIGNOFFS = {
    "physical_sample_review": "A human reviewed a made sample and any applicable measured gauge/fit.",
    "visual_pdf_review": "A human reviewed the rendered PDF at its intended print/display size.",
    "safety_review": "A human reviewed materials, age/use warnings, and applicable safety guidance.",
}


def _normalized_source_hash(text: str) -> str:
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def _status_from_findings(findings: list[PipelineFinding]) -> LayerStatus:
    severities = {
        str(getattr(finding.severity, "value", finding.severity))
        for finding in findings
    }
    if FindingSeverity.ERROR.value in severities:
        return LayerStatus.FAIL
    if FindingSeverity.REVIEW.value in severities:
        return LayerStatus.INCONCLUSIVE
    if FindingSeverity.WARNING.value in severities:
        return LayerStatus.PASS_WITH_WARNINGS
    return LayerStatus.PASS


def _severity_value(value: Any) -> str:
    return str(getattr(value, "value", value)).casefold()


def _transition_warning_supported(
    message: str,
    location: str,
    component: str,
    count_report: Any | None,
) -> bool | None:
    """Cross-check heuristic transition warnings against executed text counts.

    Returns True for a supported warning, False for a contradicted heuristic,
    and None when the actual counts are unavailable.
    """
    trend = re.search(r"stitch count (drops|increases)", message, re.IGNORECASE)
    if not trend:
        return True  # numbering discontinuities are explicit, not count guesses
    target = re.search(r"\b(?:Round|Row)\s+(\d+)\b", location, re.IGNORECASE)
    if not target or count_report is None:
        return None
    number = int(target.group(1))
    row_kind = "row" if re.search(r"\brow\b", location, re.IGNORECASE) else "round"
    all_rows = [
        item for item in count_report.row_by_row if item.get(row_kind) is not None
    ]
    rows = [
        item
        for item in all_rows
        if str(item.get("component", "")).casefold() == component.casefold()
    ]
    if not rows:
        component_names = {str(item.get("component", "")) for item in all_rows}
        if len(component_names) == 1:
            rows = all_rows
        else:
            return None
    current_indexes = [
        index for index, item in enumerate(rows) if int(item.get(row_kind)) == number
    ]
    if not current_indexes:
        return None
    current_index = current_indexes[-1]
    if current_index == 0:
        return None
    previous = rows[current_index - 1]
    current = rows[current_index]
    previous_count = previous.get("actual_end_count")
    if previous_count is None:
        return None
    if trend.group(1).casefold() == "drops":
        compared_count = current.get("stitches_consumed")
        if compared_count is None:
            return None
        return compared_count < previous_count * 0.5
    current_count = current.get("actual_end_count")
    if current_count is None:
        return None
    return current_count > previous_count * 2


def _math_layer(source_text: str) -> LayerReport:
    findings: list[PipelineFinding] = []
    engines: list[str] = []
    evidence: dict[str, Any] = {}

    try:
        count_report = validate_stitch_counts_text(source_text)
        engines.append("construction-aware stitch-count execution")
        evidence["stitch_count_report"] = count_report.to_dict()
        for item in count_report.findings:
            severity = _severity_value(item.severity)
            if item.rule_id in {
                "CPC.STITCH.UNRESOLVED_COUNT",
                "CPC.STITCH.SEQUENCE_BLOCKED",
                "CPC.STITCH.BRIDGE_DEPENDENT_BRANCH",
                "CPC.STITCH.NO_INSTRUCTIONS",
            }:
                severity = FindingSeverity.REVIEW.value
            findings.append(
                PipelineFinding(
                    code=item.rule_id,
                    severity=severity,
                    message=item.message,
                    location=item.location or None,
                    evidence={
                        key: value
                        for key, value in {
                            "expected": item.expected,
                            "actual": item.actual,
                            "finding_id": item.finding_id or None,
                            "root_error_id": item.root_error_id,
                        }.items()
                        if value is not None
                    },
                )
            )
        if count_report.total_rows_checked == 0:
            findings.append(
                PipelineFinding(
                    code="CPC.MATH.NO_COUNTED_STEPS",
                    severity=FindingSeverity.REVIEW,
                    message="No numbered rows or rounds were available for deterministic stitch-count execution.",
                )
            )
        for note in count_report.parser_coverage_caveats:
            findings.append(
                PipelineFinding(
                    code="CPC.MATH.PARSER_COVERAGE",
                    severity=FindingSeverity.REVIEW,
                    message=note,
                )
            )
    except Exception:
        count_report = None
        findings.append(
            PipelineFinding(
                code="CPC.MATH.COUNT_ENGINE_UNAVAILABLE",
                severity=FindingSeverity.REVIEW,
                message="The stitch-count engine did not complete; manually verify every instruction and stated total.",
            )
        )
        evidence["stitch_count_report"] = {"status": "unavailable"}

    try:
        parsed = parse_pattern(source_text)
        transition_targets = (
            [
                (
                    piece.name,
                    Pattern(
                        metadata=parsed.metadata,
                        source_text=parsed.source_text,
                        construction=parsed.construction,
                        rounds=piece.rounds,
                        rows=piece.rows,
                    ),
                )
                for piece in parsed.pieces
                if piece.rounds or piece.rows
            ]
            if parsed.pieces
            else [("Pattern", parsed)]
        )
        transition_evidence = []
        for component, transition_pattern in transition_targets:
            transition = validate_row_transitions(transition_pattern)
            transition_record = {
                "component": component,
                "transitions_checked": transition.total_transitions_checked,
                "findings": [
                    item.model_dump(mode="json") for item in transition.findings
                ],
                "count_backing": [],
            }
            transition_evidence.append(transition_record)
            for item in transition.findings:
                supported = _transition_warning_supported(
                    item.message,
                    item.location,
                    component,
                    count_report,
                )
                transition_record["count_backing"].append(
                    {"location": item.location, "supported_by_actual_counts": supported}
                )
                if supported is False:
                    continue
                severity = (
                    FindingSeverity.REVIEW
                    if supported is None
                    else _severity_value(item.severity)
                )
                findings.append(
                    PipelineFinding(
                        code="CPC.MATH.ROW_TRANSITION.WARNING",
                        severity=severity,
                        message=item.message,
                        location=(
                            f"{component}: {item.location}"
                            if component != "Pattern"
                            else item.location
                        )
                        or None,
                    )
                )
        engines.append("row/round transition checks")
        evidence["row_transitions"] = transition_evidence
    except Exception:
        findings.append(
            PipelineFinding(
                code="CPC.MATH.ROW_TRANSITIONS_UNAVAILABLE",
                severity=FindingSeverity.REVIEW,
                message="Row/round transition checks could not build a structured pattern; numbering and transition assumptions need manual review.",
            )
        )
        evidence["row_transitions"] = {"status": "unavailable"}

    try:
        proof = verify_pattern_axioms(source_text)
        engines.append("virtual-hook axiom proof")
        evidence["axiom_proof"] = proof.to_dict()
        for result in proof.results:
            status = _severity_value(result.status)
            severity = _severity_value(result.severity)
            if status == "failed":
                finding_severity = (
                    FindingSeverity.ERROR
                    if severity == "error"
                    else FindingSeverity.WARNING
                )
                derivation = "; ".join(result.derivation)
                findings.append(
                    PipelineFinding(
                        code=result.axiom_id,
                        severity=finding_severity,
                        message=derivation or result.description or result.title,
                        location=result.location,
                        evidence={
                            "axiom_status": result.status,
                            "axiom_severity": result.severity,
                        },
                    )
                )
            elif status == "inconclusive":
                findings.append(
                    PipelineFinding(
                        code=result.axiom_id,
                        severity=FindingSeverity.REVIEW,
                        message=(
                            "; ".join(result.derivation)
                            or result.description
                            or "The axiom result is inconclusive."
                        ),
                        location=result.location,
                        evidence={"axiom_status": result.status},
                    )
                )
        if proof.status == "NO_AXIOMS":
            findings.append(
                PipelineFinding(
                    code="CPC.MATH.NO_AXIOM_EVIDENCE",
                    severity=FindingSeverity.REVIEW,
                    message="The axiom engine evaluated no applicable axioms; no constructibility conclusion can be drawn.",
                )
            )
        elif proof.status == "FAILED" and not any(
            _severity_value(item.status) == "failed" for item in proof.results
        ):
            # The current axiom API uses FAILED for a parse error as well as a
            # failed proof. A parse failure is lack of evidence, not proof of a
            # mathematical defect.
            findings.append(
                PipelineFinding(
                    code="CPC.MATH.AXIOM_PARSE_INCOMPLETE",
                    severity=FindingSeverity.REVIEW,
                    message="The pattern could not be fully converted into an axiom trace; a mathematical failure was not established.",
                )
            )
        if proof.status == "INCONCLUSIVE" and not any(
            _severity_value(item.status) == "inconclusive" for item in proof.results
        ):
            findings.append(
                PipelineFinding(
                    code="CPC.MATH.AXIOM_INCONCLUSIVE",
                    severity=FindingSeverity.REVIEW,
                    message="The axiom engine could not establish a written-pattern proof.",
                )
            )
    except Exception:
        proof = None
        findings.append(
            PipelineFinding(
                code="CPC.MATH.AXIOM_ENGINE_UNAVAILABLE",
                severity=FindingSeverity.REVIEW,
                message="The axiom proof did not complete; a written constructibility conclusion is unavailable.",
            )
        )
        evidence["axiom_proof"] = {"status": "unavailable"}

    limitations = [
        "A passing result means the written stitch/count rules evaluated here passed; it does not prove a physical object, gauge, finished size, fit, appearance, durability, or safety.",
        "Parser coverage is reported separately. Any unparsed or ambiguous instruction keeps this layer inconclusive rather than being inferred from a declared total.",
    ]
    evidence["rules"] = {
        "stitch_count_rows_checked": (
            count_report.total_rows_checked if count_report is not None else None
        ),
        "axiom_proof_status": getattr(proof, "status", "unavailable"),
        "count_report_consistent": (
            count_report.is_consistent if count_report is not None else None
        ),
    }
    return LayerReport(
        layer_id="mathematical",
        title="Mathematical and written-count validation",
        status=_status_from_findings(findings),
        engines_run=engines,
        findings=findings,
        evidence=evidence,
        limitations=limitations,
    )


def _instruction_audit_text(source_text: str) -> str:
    """Exclude front-matter/material/gauge prose from stitch-line coverage scans."""
    metadata_headings = re.compile(
        r"^(?:materials?(?:\s+(?:and|&)\s+supplies|\s+list)?|gauge|glossary|"
        r"abbreviations|yarn|hook|care|notes?|difficulty|category|description|"
        r"title|sizes?|finished\s+measurements?)$",
        re.IGNORECASE,
    )
    metadata_label = re.compile(
        r"^\s*(?:materials?|gauge|yarn|hook|care|difficulty|category|"
        r"title|designer|finished\s+(?:size|measurements?))\s*:",
        re.IGNORECASE,
    )
    lines: list[str] = []
    skip_section = False
    fence_marker: str | None = None
    for raw in source_text.splitlines():
        stripped = raw.strip()
        if stripped.startswith(("```", "~~~")):
            marker = stripped[:3]
            fence_marker = None if fence_marker == marker else marker
            lines.append("")
            continue
        if fence_marker is not None or stripped.startswith(">"):
            lines.append("")
            continue
        heading = re.match(r"^\s*#{1,6}\s+(.+?)\s*#*\s*$", raw)
        if heading:
            skip_section = bool(
                metadata_headings.fullmatch(heading.group(1).strip().strip(" :"))
            )
            lines.append("" if skip_section else raw)
            continue
        if skip_section or metadata_label.match(raw):
            lines.append("")
        else:
            lines.append(raw)
    return "\n".join(lines)


def _construction_layer(source_text: str) -> LayerReport:
    findings: list[PipelineFinding] = []
    engines = ["advanced written-construction checks"]
    limitations = [
        "Construction checks reason from explicit written instructions and declared counts; they do not inspect a physical sample or prove yarn/fabric mechanics.",
        "Schematic stitch, geometry, and assembly maps are written-evidence maps, not photographs, measured dimensions, or full loop-accessibility proofs.",
        "Missing placement, turn, seam, gauge, or assembly information remains unknown and is sent for review rather than guessed.",
    ]
    evidence: dict[str, Any] = {}

    try:
        advanced = find_advanced_findings(source_text)
        evidence["advanced_findings"] = [
            {
                "code": item.code,
                "severity": item.severity,
                "message": item.message,
                "line_number": item.line_number,
            }
            for item in advanced
        ]
        for item in advanced:
            severity = (
                FindingSeverity.ERROR
                if item.severity == "error"
                else FindingSeverity.WARNING
                if item.severity == "warning"
                else FindingSeverity.INFO
            )
            findings.append(
                PipelineFinding(
                    code=f"CPC.CONSTRUCTION.{item.code}",
                    severity=severity,
                    message=item.message,
                    location=f"Line {item.line_number}" if item.line_number else None,
                )
            )
    except Exception:
        evidence["advanced_findings"] = {"status": "unavailable"}
        findings.append(
            PipelineFinding(
                code="CPC.CONSTRUCTION.CHECKS_UNAVAILABLE",
                severity=FindingSeverity.REVIEW,
                message="Advanced written-construction checks did not complete.",
            )
        )

    coverage: dict[str, list[str]] = {}
    for name, checker, check_text in (
        ("parser_coverage", parser_coverage_notes, source_text),
        (
            "unread_instruction_lines",
            unread_instruction_lines,
            _instruction_audit_text(source_text),
        ),
        ("assembly_gaps", assembly_gaps, source_text),
    ):
        try:
            notes = list(dict.fromkeys(checker(check_text)))
        except Exception:
            notes = [f"The {name.replace('_', ' ')} scan did not complete."]
        coverage[name] = notes
        for note in notes:
            findings.append(
                PipelineFinding(
                    code=f"CPC.CONSTRUCTION.{name.upper()}",
                    severity=FindingSeverity.REVIEW,
                    message=note,
                )
            )
    evidence["coverage"] = coverage

    try:
        pattern = parse_pattern(source_text)
        engines.extend(
            [
                "structured pattern parser",
                "written assembly map",
                "assumed-mode simulation readiness gate",
            ]
        )
        step_count = (
            sum(len(piece.rounds) + len(piece.rows) for piece in pattern.pieces)
            if pattern.pieces
            else len(pattern.rounds) + len(pattern.rows)
        )
        if step_count == 0:
            findings.append(
                PipelineFinding(
                    code="CPC.CONSTRUCTION.NO_PARSED_STEPS",
                    severity=FindingSeverity.REVIEW,
                    message="The structured parser found no row/round steps for construction analysis.",
                )
            )
        assembly = written_assembly(pattern)
        evidence["written_assembly"] = assembly.model_dump(mode="json")
        numbered_steps = parse_numbered_assembly_steps(source_text)
        evidence["numbered_assembly_steps"] = [
            {
                "number": item.number,
                "piece_name": item.piece_name,
                "target_parent": item.target_parent,
                "target_round_min": item.target_round_min,
                "target_round_max": item.target_round_max,
                "line_number": item.line_number,
            }
            for item in numbered_steps
        ]
        if assembly.unnamed:
            for line in assembly.unnamed:
                findings.append(
                    PipelineFinding(
                        code="CPC.CONSTRUCTION.UNRESOLVED_ASSEMBLY_LINE",
                        severity=FindingSeverity.REVIEW,
                        message="An assembly line did not identify a complete pair of written pieces; the join was not inferred.",
                        evidence={"source_excerpt": line[:240]},
                    )
                )
        assembly_section_present = bool(
            re.search(
                r"^\s*(?:#{1,6}\s*)?(?:final\s+)?assembly(?:\s+(?:steps|instructions))?\s*:?\s*$",
                source_text,
                re.IGNORECASE | re.MULTILINE,
            )
        )
        if len(pattern.pieces) > 1 and not assembly_section_present:
            findings.append(
                PipelineFinding(
                    code="CPC.CONSTRUCTION.MULTIPIECE_ASSEMBLY_MISSING",
                    severity=FindingSeverity.REVIEW,
                    message="Multiple crochet pieces were parsed but no explicit Assembly section was found.",
                )
            )
        elif len(pattern.pieces) > 1 and not assembly.edges:
            findings.append(
                PipelineFinding(
                    code="CPC.CONSTRUCTION.ASSEMBLY_INTERFACE_UNRESOLVED",
                    severity=FindingSeverity.REVIEW,
                    message="Multiple pieces were parsed, but no explicit named piece-to-piece join could be built into the written assembly map.",
                )
            )
        readiness = assess_simulation_readiness(
            pattern,
            SimulationInputs(mode=MeasurementMode.ASSUMED),
        )
        evidence["simulation_readiness"] = readiness.model_dump(mode="json")
        evidence["parsed_step_count"] = step_count
        evidence["parsed_piece_count"] = len(pattern.pieces)
        if not readiness.geometry_model_available:
            findings.append(
                PipelineFinding(
                    code="CPC.CONSTRUCTION.NO_WRITTEN_GEOMETRY",
                    severity=FindingSeverity.REVIEW,
                    message="No written stitch geometry was available to map.",
                )
            )
    except Exception:
        evidence["structured_pattern"] = {"status": "unavailable"}
        findings.append(
            PipelineFinding(
                code="CPC.CONSTRUCTION.STRUCTURED_PARSE_UNAVAILABLE",
                severity=FindingSeverity.REVIEW,
                message="The structured pattern/assembly model could not be built; construction interfaces need manual review.",
            )
        )

    return LayerReport(
        layer_id="construction",
        title="Crochet construction and assembly checks",
        status=_status_from_findings(findings),
        engines_run=engines,
        findings=findings,
        evidence=evidence,
        limitations=limitations,
    )


def _not_run_ai_layer() -> LayerReport:
    return LayerReport(
        layer_id="ai_review",
        title="Optional AI review and consensus",
        status=LayerStatus.NOT_RUN,
        engines_run=[],
        findings=[
            PipelineFinding(
                code="CPC.AI_REVIEW.NOT_REQUESTED",
                severity=FindingSeverity.INFO,
                message="AI review was not requested. No provider was contacted and no pattern text was sent externally.",
            )
        ],
        evidence={"provider_calls": 0},
        limitations=[
            "AI review is advisory and cannot override a deterministic mathematical or construction failure.",
            "Provider participation, consensus, and approval apply only to the configured written-text review; they do not verify a physical sample or certify safety.",
        ],
    )


async def _ai_layer(source_text: str, runner: Any | None = None) -> LayerReport:
    limitations = [
        "AI findings are advisory and do not override deterministic count or axiom results.",
        "A provider approval is limited to configured, source-grounded written-text checks; it is not physical construction, gauge, fit, visual, or safety certification.",
    ]
    try:
        if runner is None:
            from ..ai_providers.orchestrator import ConsensusRunner
            from ..ai_providers.provider_adapters import ProviderCatalog

            runner = ConsensusRunner(catalog=ProviderCatalog.from_env())
        result = runner.run(source_text)
        if inspect.isawaitable(result):
            result = await result
        if not isinstance(result, dict):
            raise TypeError("AI reviewer returned an unsupported report")
    except Exception:
        return LayerReport(
            layer_id="ai_review",
            title="Optional AI review and consensus",
            status=LayerStatus.INCONCLUSIVE,
            engines_run=["configured AI review orchestrator"],
            findings=[
                PipelineFinding(
                    code="CPC.AI_REVIEW.EXECUTION_UNAVAILABLE",
                    severity=FindingSeverity.REVIEW,
                    message="AI review did not return a complete report; no approval is inferred.",
                )
            ],
            evidence={"status": "unavailable"},
            limitations=limitations,
        )

    gate = result.get("gate") if isinstance(result.get("gate"), dict) else {}
    consensus = (
        result.get("ai_consensus")
        if isinstance(result.get("ai_consensus"), dict)
        else {}
    )
    raw_findings = (
        result.get("findings") if isinstance(result.get("findings"), list) else []
    )
    blockers = gate.get("blockers") if isinstance(gate.get("blockers"), list) else []
    findings: list[PipelineFinding] = []

    for item in raw_findings:
        if not isinstance(item, dict):
            continue
        message = str(item.get("message") or item.get("summary") or "AI review finding")
        if item.get("evidence_status") != "grounded_text":
            severity = FindingSeverity.REVIEW
        else:
            severity = FindingSeverity.WARNING
        findings.append(
            PipelineFinding(
                code=str(
                    item.get("finding_id")
                    or item.get("issue_id")
                    or "CPC.AI_REVIEW.FINDING"
                ),
                severity=severity,
                message=message,
                location=str(item.get("source_location") or item.get("location") or "")
                or None,
                evidence={
                    key: item[key]
                    for key in ("evidence_status", "severity", "category", "quote")
                    if key in item
                },
            )
        )

    approved = gate.get("approved") is True
    if not approved:
        findings.append(
            PipelineFinding(
                code="CPC.AI_REVIEW.GATE_NOT_APPROVED",
                severity=FindingSeverity.REVIEW,
                message="The configured AI review gate did not approve this written-text review; inspect its blockers and resolve or waive them through the established human process.",
                evidence={"blocker_count": len(blockers)},
            )
        )
    if approved:
        status = _status_from_findings(findings)
        if status == LayerStatus.PASS_WITH_WARNINGS:
            # AI observations are advisory; retain them without making the
            # deterministic written-pattern result look like a hard failure.
            status = LayerStatus.PASS_WITH_WARNINGS
    else:
        status = LayerStatus.INCONCLUSIVE

    safe_evidence = {
        "approved": approved,
        "approval_status": gate.get("status"),
        "approval_scope": gate.get("approval_scope"),
        "blockers": blockers,
        "consensus_status": consensus.get("status"),
        "grounded_findings": consensus.get("grounded_findings"),
        "ungrounded_findings": consensus.get("ungrounded_findings"),
        "finding_count": len(raw_findings),
        "provider_call_count": (result.get("telemetry") or {}).get(
            "provider_call_count"
        )
        if isinstance(result.get("telemetry"), dict)
        else None,
        "report_sha256": sha256_json(result),
        "full_report": result,
    }
    return LayerReport(
        layer_id="ai_review",
        title="Optional AI review and consensus",
        status=status,
        engines_run=["configured AI review orchestrator"],
        findings=findings,
        evidence=safe_evidence,
        limitations=limitations,
    )


def _validate_signoffs(signoffs: Mapping[str, bool] | None) -> dict[str, bool]:
    supplied = dict(signoffs or {})
    unknown = sorted(set(supplied) - set(_REQUIRED_SIGNOFFS))
    if unknown:
        raise ValueError("Unknown manual sign-off key(s): " + ", ".join(unknown))
    for key, value in supplied.items():
        if not isinstance(value, bool):
            raise TypeError(f"Manual sign-off {key!r} must be a boolean")
    return {key: supplied.get(key, False) for key in _REQUIRED_SIGNOFFS}


def _overall_status(layers: Mapping[str, LayerReport]) -> LayerStatus:
    statuses = {
        str(getattr(layer.status, "value", layer.status)) for layer in layers.values()
    }
    if LayerStatus.FAIL.value in statuses:
        return LayerStatus.FAIL
    if (
        LayerStatus.INCONCLUSIVE.value in statuses
        or LayerStatus.NOT_RUN.value in statuses
    ):
        return LayerStatus.INCONCLUSIVE
    if LayerStatus.PASS_WITH_WARNINGS.value in statuses:
        return LayerStatus.PASS_WITH_WARNINGS
    return LayerStatus.PASS


def _release_gate(
    layers: Mapping[str, LayerReport],
    signoffs: Mapping[str, bool],
    *,
    require_ai_review: bool,
) -> dict[str, Any]:
    required_layers = ["mathematical", "construction", "publication"]
    if require_ai_review:
        required_layers.append("ai_review")

    failed = [
        name
        for name in required_layers
        if str(getattr(layers[name].status, "value", layers[name].status))
        == LayerStatus.FAIL.value
    ]
    not_passed = [
        {
            "layer": name,
            "status": str(getattr(layers[name].status, "value", layers[name].status)),
        }
        for name in required_layers
        if str(getattr(layers[name].status, "value", layers[name].status))
        != LayerStatus.PASS.value
    ]
    missing_signoffs = [key for key, value in signoffs.items() if not value]
    if failed:
        status = "BLOCKED"
    elif not_passed or missing_signoffs:
        status = "NEEDS_REVIEW"
    else:
        status = "READY"

    return {
        "status": status,
        "ready": status == "READY",
        "required_layers": required_layers,
        "layers_not_passing": not_passed,
        "failed_layers": failed,
        "human_signoffs": {
            key: {
                "provided": value,
                "scope": _REQUIRED_SIGNOFFS[key],
                "is_human_attestation_not_machine_proof": True,
            }
            for key, value in signoffs.items()
        },
        "missing_human_signoffs": missing_signoffs,
        "ai_review_required": require_ai_review,
        "scope": "A software release gate over written-pattern checks, the supplied PDF, and declared human sign-offs. It is not a product-safety certificate or proof of physical correctness.",
        "limitations": [
            "The gate does not establish product safety, legal compliance, fit, gauge accuracy, durability, or workmanship.",
            "Human sign-offs record review activity only; they do not turn unknown physical properties into machine-verified facts.",
        ],
    }


class FourLayerValidationPipeline:
    """Run the mathematical, construction, optional AI, and publication layers."""

    def __init__(self, *, ai_runner: Any | None = None) -> None:
        self.ai_runner = ai_runner

    async def run(
        self,
        source_text: str,
        *,
        pdf_path: str | None = None,
        include_ai_review: bool = False,
        require_ai_review: bool = False,
        manual_signoffs: Mapping[str, bool] | None = None,
        require_materials: bool = True,
        require_title: bool = True,
    ) -> FourLayerReport:
        """Run all requested layers and return one stable, JSON-ready report.

        AI review is opt-in. When enabled, configured provider adapters may send
        the complete pattern text to external services. A PDF is never inferred
        from source text; publication checks need an explicit ``pdf_path``.
        """
        if not isinstance(source_text, str) or not source_text.strip():
            raise ValueError("source_text must be a non-empty string")
        if require_ai_review:
            include_ai_review = True

        normalized_source = source_text.replace("\r\n", "\n").replace("\r", "\n")
        source_sha256 = _normalized_source_hash(source_text)
        signoffs = _validate_signoffs(manual_signoffs)

        layers: dict[str, LayerReport] = {
            "mathematical": _math_layer(normalized_source),
            "construction": _construction_layer(normalized_source),
            "ai_review": (
                await _ai_layer(normalized_source, self.ai_runner)
                if include_ai_review
                else _not_run_ai_layer()
            ),
            "publication": audit_publication_quality(
                normalized_source,
                pdf_path,
                require_materials=require_materials,
                require_title=require_title,
            ),
        }
        gate = _release_gate(layers, signoffs, require_ai_review=require_ai_review)
        return FourLayerReport(
            status=_overall_status(layers),
            ready_for_release=bool(gate["ready"]),
            source_sha256=source_sha256,
            layers=layers,
            release_gate=gate,
        )


async def validate_four_layers(
    source_text: str,
    **options: Any,
) -> FourLayerReport:
    """Convenience coroutine for running the integrated four-layer pipeline."""
    runner = options.pop("ai_runner", None)
    return await FourLayerValidationPipeline(ai_runner=runner).run(
        source_text,
        **options,
    )
