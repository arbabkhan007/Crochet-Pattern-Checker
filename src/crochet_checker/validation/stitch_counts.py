"""Deterministic stitch-count validation with explicit count-state propagation."""

from __future__ import annotations

import hashlib
import re
from dataclasses import replace
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field

from ..model.pattern import Pattern
from ..model.row import Round, Row
from .execution import ExecutionIssue, PropagationStatus, interpret_item


class Severity(str, Enum):
    INFO = "INFO"
    WARNING = "WARNING"
    ERROR = "ERROR"
    CRITICAL = "CRITICAL"


class ValidationFinding(BaseModel):
    """Machine-readable finding with stable identity and root-cause lineage."""

    validator: str
    severity: Severity
    location: str = ""
    message: str
    original_instruction: str | None = None
    expected: int | None = None
    actual: int | None = None
    suggested_fix: str | None = None
    confidence: float = 1.0
    rule_id: str = "CPC.STITCH.UNCLASSIFIED"
    finding_id: str = ""
    root_error_id: str | None = None
    impacted_locations: list[str] = Field(default_factory=list)
    is_primary: bool = True
    counts_toward_score: bool = True
    evidence_type: str = "deterministic_count"


class StitchCountReport(BaseModel):
    """Report of actual counts, declared counts, and verification status."""

    pattern_title: str = ""
    is_consistent: bool = True
    total_rows_checked: int = 0
    findings: list[ValidationFinding] = Field(default_factory=list)
    row_by_row: list[dict] = Field(default_factory=list)
    parser_coverage_caveats: list[str] = Field(default_factory=list)

    @property
    def errors(self) -> list[ValidationFinding]:
        return [f for f in self.findings if f.severity in (Severity.ERROR, Severity.CRITICAL)]

    @property
    def warnings(self) -> list[ValidationFinding]:
        return [f for f in self.findings if f.severity == Severity.WARNING]

    @property
    def has_errors(self) -> bool:
        return bool(self.errors)

    def to_dict(self) -> dict[str, Any]:
        return {
            "pattern_title": self.pattern_title,
            "is_consistent": self.is_consistent,
            "total_rows_checked": self.total_rows_checked,
            "findings": [item.model_dump(mode="json") for item in self.findings],
            "row_by_row": self.row_by_row,
            "parser_coverage_caveats": list(self.parser_coverage_caveats),
        }


class StitchCountValidator:
    """Execute each row/round against actual—not declared—preceding output.

    Local count defects are primary findings. Consequences of an unknown count
    state retain their root lineage and do not become duplicate score penalties.
    """

    def __init__(self) -> None:
        self.findings: list[ValidationFinding] = []
        self._finding_index: dict[tuple, ValidationFinding] = {}
        self._root_index: dict[str, ValidationFinding] = {}
        self._propagated_index: dict[tuple, ValidationFinding] = {}

    def _detect_pieces(self, rounds: list) -> list[tuple[int, int]]:
        """Compatibility helper: return flattened offsets at numbering resets."""
        groups = _split_at_resets(rounds)
        offsets: list[tuple[int, int]] = []
        start = 0
        for group in groups:
            offsets.append((start, start + len(group)))
            start += len(group)
        return offsets

    def validate(self, pattern: Pattern) -> StitchCountReport:
        report = StitchCountReport(pattern_title=pattern.metadata.title or "Untitled Pattern")
        sequences = _pattern_sequences(pattern)
        return self.validate_sequences(
            [(component, items) for component, items, _is_round in sequences],
            pattern_title=report.pattern_title,
            report=report,
        )

    def validate_sequences(
        self,
        sequences: list[tuple[str, list[Round | Row]]],
        pattern_title: str = "",
        report: StitchCountReport | None = None,
    ) -> StitchCountReport:
        """Validate explicitly ordered mixed row/round sequences."""
        self.findings = []
        self._finding_index = {}
        self._root_index = {}
        self._propagated_index = {}
        result = report or StitchCountReport(pattern_title=pattern_title or "Untitled Pattern")
        result.row_by_row = []
        result.findings = []
        result.total_rows_checked = 0
        if not sequences:
            self._record(
                rule_id="CPC.STITCH.NO_INSTRUCTIONS",
                severity=Severity.WARNING,
                component="Pattern",
                location="",
                source="",
                message="Pattern has no rows or rounds to validate.",
                primary=False,
                counts_toward_score=False,
            )
        else:
            for component, items in sequences:
                for index, subset in enumerate(_split_at_resets(items), start=1):
                    name = component if index == 1 else f"{component} {index}"
                    self._validate_sequence(name, subset, result)
        result.findings = self.findings
        result.is_consistent = not result.has_errors
        return result

    def _validate_sequence(
        self, component: str, items: list[Round | Row], report: StitchCountReport
    ) -> None:
        previous_actual: int | None = None
        previous_count_location: str | None = None
        active_roots: list[str] = []
        conditional_bridge_pending = False
        completed_rows = 0

        for item in items:
            is_round = isinstance(item, Round) or hasattr(item, "round_number")
            _label, location = _item_location(item, is_round)
            source = str(getattr(item, "source_text", "") or "")
            inherited_roots = list(active_roots)
            row_end_sites = completed_rows if isinstance(item, Row) or hasattr(item, "row_number") else None
            trace = interpret_item(item, previous_actual, row_end_sites=row_end_sites)
            row_finding_ids: list[str] = []

            if trace.unresolved and not any(
                issue.rule_id == "CPC.STITCH.UNRESOLVED_COUNT" for issue in trace.issues
            ):
                trace.issues.append(
                    ExecutionIssue(
                        "CPC.STITCH.UNRESOLVED_COUNT",
                        "The complete stitch sequence is not deterministically interpretable; the declared total was not used as a substitute.",
                        severity="WARNING",
                    )
                )

            if previous_actual is None and inherited_roots and not trace.has_foundation_anchor:
                trace.blocked = True
                trace.actual_end_count = None
                trace.actual_stitches_produced = None
                trace.issues.append(
                    ExecutionIssue(
                        "CPC.STITCH.SEQUENCE_BLOCKED",
                        "This row/round is blocked because its preceding actual stitch count is unknown; a declared total cannot restore execution state.",
                        severity="WARNING",
                    )
                )

            if (
                conditional_bridge_pending
                and previous_actual is None
                and not trace.has_foundation_anchor
                and not trace.chain_bridge_explained
            ):
                self._record(
                    rule_id="CPC.STITCH.BRIDGE_DEPENDENT_BRANCH",
                    severity=Severity.WARNING,
                    component=component,
                    location=location,
                    source=source,
                    message=(
                        "This branch follows a fork whose chain-bridge count is conditional; "
                        "its explicit base/bridge sites are countable, but the branch interface needs manual review."
                    ),
                    primary=False,
                    counts_toward_score=False,
                )
            if trace.count_convention_ambiguous:
                conditional_bridge_pending = not trace.chain_bridge_explained
            elif conditional_bridge_pending:
                conditional_bridge_pending = False

            for issue in trace.issues:
                if issue.rule_id == "CPC.STITCH.OVERCONSUMPTION" and previous_count_location:
                    issue = replace(
                        issue,
                        message=(
                            f"{location} consumes {issue.actual} "
                            f"{'stitch' if issue.actual == 1 else 'stitches'} but "
                            f"{previous_count_location} produced {issue.expected} "
                            f"{'stitch' if issue.expected == 1 else 'stitches'}."
                        ),
                    )
                propagated = bool(previous_actual is None and inherited_roots) and issue.rule_id in {
                    "CPC.STITCH.OVERCONSUMPTION",
                    "CPC.STITCH.UNWORKED_INPUT",
                    "CPC.STITCH.SEQUENCE_BLOCKED",
                    "CPC.STITCH.UNRESOLVED_COUNT",
                }
                finding = self._record_issue(
                    issue=issue,
                    component=component,
                    location=location,
                    source=source,
                    inherited_roots=inherited_roots,
                    propagated=propagated,
                )
                root_id = finding.root_error_id or (finding.finding_id if finding.is_primary else None)
                if root_id:
                    row_finding_ids.append(root_id)
                if propagated and finding.root_error_id:
                    self._add_impact(finding.root_error_id, _format_location(component, location))
            row_finding_ids = list(dict.fromkeys(item for item in row_finding_ids if item))

            if trace.blocked or (
                trace.actual_end_count is None and not trace.count_convention_ambiguous
            ):
                status = PropagationStatus.BLOCKED
            elif trace.count_convention_ambiguous:
                status = PropagationStatus.CONDITIONAL
            elif trace.has_foundation_anchor and previous_actual is None:
                status = PropagationStatus.INDEPENDENT
            elif (
                trace.unresolved
                or trace.issues
                or (trace.unworked_input_stitches and not trace.intentional_partial)
            ):
                status = PropagationStatus.CONDITIONAL
            elif previous_actual is None:
                status = PropagationStatus.CONDITIONAL
            else:
                status = PropagationStatus.VERIFIED

            stated_matches: bool | None = None
            if trace.declared_count is not None and trace.actual_stitches_produced is not None:
                stated_matches = trace.declared_count == trace.actual_stitches_produced
                if trace.count_convention_ambiguous and not stated_matches:
                    stated_matches = None

            start_matches: bool | None = None
            if trace.actual_start_count is not None and trace.stitches_consumed is not None:
                start_matches = trace.stitches_consumed == trace.actual_start_count
            elif trace.has_foundation_anchor:
                start_matches = True

            number = getattr(item, "round_number", getattr(item, "row_number", None))
            row_data = {
                "component": component,
                "round" if is_round else "row": number,
                "source_text": source,
                # Keep the historical field as the operation-derived total;
                # the new actual_* field is None when execution itself blocks.
                "stitches_produced": trace.computed_stitches_produced,
                "computed_stitches_produced": trace.computed_stitches_produced,
                "stitches_consumed": trace.stitches_consumed,
                "expected_start": trace.actual_start_count,
                "expected_end": trace.actual_end_count,
                "actual_start_count": trace.actual_start_count,
                "declared_start_count": trace.declared_start_count,
                "actual_stitches_produced": trace.actual_stitches_produced,
                "actual_end_count": trace.actual_end_count,
                "declared_count": trace.declared_count,
                "stated_count": trace.declared_count,
                "stated_count_matches": stated_matches,
                "start_matches": start_matches,
                "unworked_input_stitches": trace.unworked_input_stitches,
                "chain_stitches": trace.chain_stitches,
                "skipped_input_stitches": trace.skipped_input_stitches,
                "held_input_stitches": trace.held_input_stitches,
                "held_sites_worked": trace.held_sites_worked,
                "edge_stitches_produced": trace.edge_stitches_produced,
                "raw_edge_stitches_produced": trace.raw_edge_stitches_produced,
                "foundation_anchor": trace.has_foundation_anchor,
                "external_site_only": trace.external_site_only,
                "intentional_partial": trace.intentional_partial,
                "propagation_status": status.value,
                "root_error_ids": row_finding_ids,
                "notes": list(dict.fromkeys(trace.notes)),
            }
            report.row_by_row.append(row_data)
            report.total_rows_checked += 1

            if trace.actual_end_count is None:
                active_roots = list(dict.fromkeys(row_finding_ids or inherited_roots))
                previous_actual = None
            else:
                previous_actual = trace.actual_end_count
                previous_count_location = location
                active_roots = [
                    finding.finding_id
                    for finding in self.findings
                    if finding.location == _format_location(component, location) and finding.is_primary
                ]
            if isinstance(item, Row) or hasattr(item, "row_number"):
                completed_rows += 1

    def _record_issue(
        self,
        issue: ExecutionIssue,
        component: str,
        location: str,
        source: str,
        inherited_roots: list[str],
        propagated: bool,
    ) -> ValidationFinding:
        severity = Severity(issue.severity)
        inherited_root = inherited_roots[0] if propagated and inherited_roots else None
        primary = inherited_root is None and issue.rule_id not in {
            "CPC.STITCH.CHAIN_BRIDGE_AMBIGUOUS",
            "CPC.STITCH.BRIDGE_DEPENDENT_BRANCH",
        }
        score_eligible = severity in (Severity.ERROR, Severity.CRITICAL) and primary
        message = issue.message
        propagated_key = None
        if inherited_root:
            message = f"Propagated consequence of {inherited_root}: {message}"
            propagated_key = (issue.rule_id, inherited_root, component.casefold())
            if propagated_key in self._propagated_index:
                return self._propagated_index[propagated_key]
        finding = self._record(
            rule_id=issue.rule_id,
            severity=severity,
            component=component,
            location=location,
            source=source,
            message=message,
            expected=issue.expected,
            actual=issue.actual,
            primary=primary,
            root_error_id=inherited_root,
            counts_toward_score=score_eligible,
        )
        if propagated_key is not None:
            self._propagated_index[propagated_key] = finding
        return finding

    def _record(
        self,
        rule_id: str,
        severity: Severity | str,
        component: str,
        location: str,
        source: str,
        message: str,
        expected: int | None = None,
        actual: int | None = None,
        primary: bool = True,
        root_error_id: str | None = None,
        counts_toward_score: bool = True,
    ) -> ValidationFinding:
        severity_value = Severity(severity)
        normalized_source = re.sub(r"\s+", " ", source.strip()).casefold()
        key = (rule_id, component.casefold(), location.casefold(), expected, actual, normalized_source)
        if key in self._finding_index:
            return self._finding_index[key]
        identity = "|".join(
            (rule_id, component.casefold(), location.casefold(), str(expected), str(actual), normalized_source)
        )
        finding_id = f"{rule_id}:{hashlib.sha256(identity.encode('utf-8')).hexdigest()[:16]}"
        if root_error_id is None and primary:
            root_error_id = finding_id
        finding = ValidationFinding(
            validator="stitch_counts",
            severity=severity_value,
            location=_format_location(component, location),
            message=message,
            original_instruction=source or None,
            expected=expected,
            actual=actual,
            rule_id=rule_id,
            finding_id=finding_id,
            root_error_id=root_error_id,
            impacted_locations=[_format_location(component, location)] if primary and location else [],
            is_primary=primary,
            counts_toward_score=counts_toward_score,
            evidence_type="deterministic_count" if severity_value in (Severity.ERROR, Severity.CRITICAL) else "count_review",
        )
        self._finding_index[key] = finding
        self.findings.append(finding)
        if primary:
            self._root_index[finding_id] = finding
        return finding

    def _add_impact(self, root_error_id: str, location: str) -> None:
        root = self._root_index.get(root_error_id)
        if root is not None and location not in root.impacted_locations:
            root.impacted_locations.append(location)


def _split_at_resets(items: list[Round | Row]) -> list[list[Round | Row]]:
    if not items:
        return []
    sequences: list[list[Round | Row]] = []
    current: list[Round | Row] = []
    previous_number: int | None = None
    previous_suffix = ""
    for item in items:
        number = getattr(item, "round_number", getattr(item, "row_number", None))
        source = str(getattr(item, "source_text", "") or "")
        suffix = _number_suffix(source)
        same_alpha_branch = bool(
            number is not None and previous_number == number and suffix and previous_suffix and suffix != previous_suffix
        )
        if current and number is not None and previous_number is not None and number <= previous_number and not same_alpha_branch:
            sequences.append(current)
            current = []
        current.append(item)
        previous_number = number
        previous_suffix = suffix
    if current:
        sequences.append(current)
    return sequences


def _number_suffix(source: str) -> str:
    match = re.search(r"\b(?:round|rnd|row|r)\s*\d+\s*([a-z])\b", source, re.IGNORECASE)
    return match.group(1).casefold() if match else ""


def _pattern_sequences(pattern: Pattern) -> list[tuple[str, list[Round | Row], bool]]:
    sequences: list[tuple[str, list[Round | Row], bool]] = []
    if pattern.rounds:
        groups = _split_at_resets(list(pattern.rounds))
        for index, items in enumerate(groups, start=1):
            name = "Pattern" if len(groups) == 1 else f"Piece {index}"
            sequences.append((name, items, True))
    elif pattern.rows:
        groups = _split_at_resets(list(pattern.rows))
        for index, items in enumerate(groups, start=1):
            name = "Pattern" if len(groups) == 1 else f"Piece {index}"
            sequences.append((name, items, False))
    else:
        for piece in pattern.pieces:
            items = piece.rounds or piece.rows
            for index, subset in enumerate(_split_at_resets(list(items)), start=1):
                name = piece.name if index == 1 else f"{piece.name} {index}"
                sequences.append((name, subset, bool(piece.rounds)))
    return sequences


def _format_location(component: str, location: str) -> str:
    """Keep the legacy single-pattern location while qualifying real pieces."""
    if not component or component == "Pattern":
        return location or component
    return f"{component}: {location}" if location else component


def _item_location(item: Round | Row, is_round: bool) -> tuple[str, str]:
    source = str(getattr(item, "source_text", "") or "")
    label = "Round" if is_round else "Row"
    match = re.search(r"\b(?:round|rnd|row|r)\s*(\d+\s*[a-z]?)", source, re.IGNORECASE)
    if match:
        matched_number = re.sub(r"\s+", "", match.group(1))
        return label, f"{label} {matched_number}"
    number = getattr(item, "round_number", getattr(item, "row_number", "?"))
    return label, f"{label} {number}"


def validate_stitch_counts(pattern: Pattern) -> StitchCountReport:
    """Convenience function to validate stitch counts in a parsed Pattern."""
    return StitchCountValidator().validate(pattern)
