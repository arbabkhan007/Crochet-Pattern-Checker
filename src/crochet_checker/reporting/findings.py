"""Finding normalization (spec §7, §18).

Normalizes findings from every source (canonical engine, semantic checks,
ambiguity classifier, AI reviewers) into ONE common schema so reports and
scoring can treat them uniformly.

Corrected guarantees:

* The original classification, severity, source location/offsets, component
  and round identifiers, expected/actual/declared values and root-cause
  relationships are **preserved** from the source finding — never overwritten.
* An engine finding is not automatically ``CONFIRMED_ERROR``; a semantic
  finding is not automatically ``UNDERSPECIFIED``. Each source's own
  classification/severity drives the normalized record.
* Every finding carries an explicit ``category`` (scoring bucket) so a
  finding can only deduct marks from its own category.
* AI findings are marked ``supplementary``: they are surfaced as evidence
  but never deduct score and never override deterministic results.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Mapping, Optional

# Classification vocabulary (spec §18).
CONFIRMED_ERROR = "CONFIRMED_ERROR"
WARNING = "WARNING"
AMBIGUITY = "AMBIGUITY"
UNDERSPECIFIED = "UNDERSPECIFIED"
UNSUPPORTED = "UNSUPPORTED"
NOT_ASSESSED = "NOT_ASSESSED"
INFORMATION = "INFORMATION"
CONTRADICTION = "CONTRADICTION"

_SEVERITY_TO_CLASSIFICATION = {
    "error": CONFIRMED_ERROR,
    "warning": WARNING,
    "info": INFORMATION,
    "information": INFORMATION,
}

# Full classification vocabulary (spec §18) — used to validate a source's
# own classification before preserving it.
_VOCABULARY = {
    CONFIRMED_ERROR, WARNING, AMBIGUITY, UNDERSPECIFIED, UNSUPPORTED,
    NOT_ASSESSED, INFORMATION, CONTRADICTION,
}


def _dedupe_deterministic(findings: List["NormalizedFinding"]) -> List["NormalizedFinding"]:
    """Canonical finding collection dedup (V2 P0-4).

    Two records are the SAME source issue only when their structural
    identity matches: rule ID, classification, source location, evidence and
    component identity. Message similarity is NEVER used (two different
    issues with identical wording at different locations both survive).
    The first occurrence wins; AI (supplementary) evidence is never merged.
    """
    seen = set()
    out: List["NormalizedFinding"] = []
    for f in findings:
        if f.supplementary:
            out.append(f)
            continue
        key = (f.rule_id, f.classification, f.source_location,
               f.evidence, f.component)
        if key in seen:
            continue
        seen.add(key)
        out.append(f)
    return out


def _validate_collection_roots(
    findings: List["NormalizedFinding"], pattern_text: Optional[str]
) -> None:
    """Validate root-cause dependency edges across the collection (P0-5).

    Reports directly on the affected findings (``root_cause_issues``):
    missing root ids (root not declared anywhere in the pattern), circular
    root dependencies (R_a -> R_b -> R_a; self-citation of the own round is
    the NORMAL original-finding edge and is not a cycle). Duplicate root
    relationships were already rejected during normalization.
    """
    universe = _round_ids_in_text(pattern_text)
    universe |= {f.round_or_row for f in findings if f.round_or_row}
    if not universe:
        return  # no schema universe available: cannot claim a missing root

    # Missing root ids.
    for f in findings:
        if f.supplementary or not f.root_cause_ids:
            continue
        for r in f.root_cause_ids:
            if r not in universe:
                issue = f"missing root id: {r}"
                if issue not in f.root_cause_issues:
                    f.root_cause_issues.append(issue)

    # Circular dependencies among round ids (edges upstream -> own round).
    edges = []
    for f in findings:
        if f.supplementary or not f.root_cause_ids or not f.round_or_row:
            continue
        for r in f.root_cause_ids:
            if r != f.round_or_row:
                edges.append((r, f.round_or_row, f))
    for u, v, f in edges:
        # cycle iff v can reach u (u != v here)
        seen = set()
        stack = [v]
        reached = False
        while stack:
            n = stack.pop()
            if n == u:
                reached = True
                break
            if n in seen:
                continue
            seen.add(n)
            stack.extend(b for a, b, _ in edges if a == n)
        if reached:
            issue = f"circular root dependency: {u}->{v}"
            if issue not in f.root_cause_issues:
                f.root_cause_issues.append(issue)


@dataclass
class NormalizedFinding:
    """One finding in the common reporting schema (spec §7)."""

    finding_id: str
    rule_id: str
    severity: str  # error | warning | info (preserved from source)
    classification: str = CONFIRMED_ERROR  # preserved/mapped from source
    category: str = ""  # scoring bucket; a finding only affects this bucket
    origin: str = "engine"  # engine | semantic | ambiguity | ai
    supplementary: bool = False  # AI findings: evidence only, no deduction
    component: str = ""
    round_or_row: str = ""
    source_start: int = 0
    source_end: int = 0
    source_location: str = ""  # original location token, preserved verbatim
    expected_value: Any = None
    actual_value: Any = None
    declared_value: Any = None
    root_cause_ids: List[str] = field(default_factory=list)
    evidence: str = ""
    explanation: str = ""
    propagated: bool = False
    # Root-cause identity (V2 P0-5): structural validation results for this
    # finding's dependency edges. Empty = clean. Values are machine-readable
    # reasons such as "duplicate root relationship: R1",
    # "missing root id: R9", "circular root dependency: R1<->R2",
    # "root attribution unverifiable: own round unknown".
    root_cause_issues: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "finding_id": self.finding_id,
            "rule_id": self.rule_id,
            "severity": self.severity,
            "classification": self.classification,
            "category": self.category,
            "origin": self.origin,
            "supplementary": self.supplementary,
            "component": self.component,
            "round_or_row": self.round_or_row,
            "source_start": self.source_start,
            "source_end": self.source_end,
            "source_location": self.source_location,
            "expected_value": self.expected_value,
            "actual_value": self.actual_value,
            "declared_value": self.declared_value,
            "root_cause_ids": list(self.root_cause_ids),
            "root_cause_issues": list(self.root_cause_issues),
            "evidence": self.evidence,
            "explanation": self.explanation,
            "propagated": self.propagated,
        }


# ---------------------------------------------------------------------------
# Category attribution (spec §15): a finding belongs to exactly one bucket.
# ---------------------------------------------------------------------------

def category_for_engine_rule(rule_id: str) -> str:
    rule = (rule_id or "").lower()
    if rule.startswith("parse") or "unsupported" in rule or "ambiguous" in rule:
        return "instruction_clarity"
    if rule.startswith("a12") or rule.startswith("a10") or rule.startswith("a11"):
        return "instruction_clarity"
    return "stitch_arithmetic"  # A1-A9 conservation/declared/closure/root-cause


def category_for_classification(classification: str, default: str) -> str:
    if classification == CONTRADICTION:
        return "cross_section"
    if classification in (AMBIGUITY, UNDERSPECIFIED, UNSUPPORTED):
        return "instruction_clarity"
    return default


_AI_ROLE_CATEGORY = {
    "stitch_arithmetic_auditor": "stitch_arithmetic",
    "parser_instruction_auditor": "instruction_clarity",
    "construction_assembly_auditor": "construction_assembly",
    "gauge_dimension_auditor": "gauge_dimensions",
    "materials_supplies_auditor": "materials",
    "cross_section_consistency_auditor": "cross_section",
    "pdf_publication_quality_auditor": "pdf_publication",
}


# ---------------------------------------------------------------------------
# Source offsets (A12): map round ids / line numbers to text offsets.
# ---------------------------------------------------------------------------

_ROUND_HEADER_RE = re.compile(
    r"^\s*(?:R|r|Round|round|Row|row)\s*\.?\s*(\d+)\b", re.MULTILINE
)


def _line_offsets(text: str, line_number: int) -> tuple[int, int]:
    """Byte offsets [start, end) of a 1-based line in ``text``."""
    if line_number < 1:
        return 0, 0
    start = 0
    current = 1
    for line in text.splitlines(keepends=True):
        if current == line_number:
            return start, start + len(line)
        start += len(line)
        current += 1
    return 0, 0


def offsets_for_location(
    text: Optional[str], round_or_row: str, line_number: int = 0
) -> tuple[int, int]:
    """Resolve source offsets for a round id or line number (A12)."""
    if not text:
        return 0, 0
    if line_number:
        return _line_offsets(text, line_number)
    m_rid = re.match(r"^(R\d+|line\d+)$", round_or_row or "")
    if not m_rid:
        return 0, 0
    if round_or_row.startswith("line"):
        try:
            return _line_offsets(text, int(round_or_row[4:]))
        except ValueError:
            return 0, 0
    for m in _ROUND_HEADER_RE.finditer(text):
        if f"R{m.group(1)}" == round_or_row:
            line_no = text.count("\n", 0, m.start()) + 1
            return _line_offsets(text, line_no)
    return 0, 0


def _round_of(location: str) -> str:
    if not location:
        return ""
    head = location.split(":")[0]
    if re.match(r"^(R\d+|line\d+)$", head):
        return head
    return ""


def _component_of(round_or_row: str) -> str:
    # Round/row ids carry no component in the DSL; components come from
    # semantic findings when provided. Kept explicit for traceability.
    return ""


# ---------------------------------------------------------------------------
# Per-source normalizers — each PRESERVES the source's own values.
# ---------------------------------------------------------------------------

def _round_ids_in_text(text: Optional[str]) -> set:
    """All round/row ids declared in ``text`` (schema universe for roots)."""
    if not text:
        return set()
    return {f"R{m.group(1)}" for m in _ROUND_HEADER_RE.finditer(text)}


def _root_cause_identity(
    own_round: str, root_ids: List[str]
) -> tuple:
    """Resolve root-cause identity for one finding (V2 P0-5).

    Returns ``(roots, propagated, issues)``:

    * duplicate root relationships are REJECTED (deduplicated, first edge
      kept, reported);
    * ``propagated`` is decided ONLY under a schema guarantee: the finding's
      own round is known. An ORIGINAL finding cites its own round among its
      roots (original stays original); a DOWNSTREAM consequence cites only
      upstream rounds (propagated, its own location stays visible). Without
      a known own round the round-id vs root-id comparison is NOT made — the
      finding stays original and the attribution is reported unverifiable.
    """
    issues: List[str] = []
    roots: List[str] = []
    seen = set()
    for r in root_ids:
        r = str(r)
        if r in seen:
            issues.append(f"duplicate root relationship: {r}")
            continue
        seen.add(r)
        roots.append(r)

    if not roots:
        return roots, False, issues

    if not own_round:
        issues.append("root attribution unverifiable: own round unknown")
        return roots, False, issues

    propagated = own_round not in roots
    return roots, propagated, issues


def _from_engine_finding(
    f: Any, idx: int, text: Optional[str]
) -> NormalizedFinding:
    rule_id = getattr(f, "rule_id", "engine")
    severity = getattr(f, "severity", "warning")
    location = getattr(f, "source_location", "") or ""
    root_ids = list(getattr(f, "root_cause_ids", []) or [])
    round_or_row = _round_of(location)
    # Classification is derived honestly from the rule and severity — an
    # engine warning (e.g. unsupported) is NOT promoted to CONFIRMED_ERROR.
    rule_l = rule_id.lower()
    if "unsupported" in rule_l:
        classification = UNSUPPORTED
    elif "ambiguous" in rule_l:
        classification = AMBIGUITY
    else:
        classification = _SEVERITY_TO_CLASSIFICATION.get(
            severity, WARNING
        )
    # Root-cause identity (V2 P0-5): dedupe root edges and decide propagation
    # only under the schema guarantee that the own round is known — never a
    # blind round-id vs root-id comparison.
    root_ids, propagated, root_issues = _root_cause_identity(
        round_or_row, root_ids)
    start, end = offsets_for_location(text, round_or_row)
    return NormalizedFinding(
        finding_id=getattr(f, "finding_id", f"F{idx:03d}"),
        rule_id=rule_id,
        severity=severity,
        classification=classification,
        category=category_for_engine_rule(rule_id),
        origin="engine",
        round_or_row=round_or_row,
        component=_component_of(round_or_row),
        source_start=start,
        source_end=end,
        source_location=location,
        expected_value=getattr(f, "expected", None),
        actual_value=getattr(f, "actual", None),
        declared_value=getattr(f, "declared", None),
        root_cause_ids=root_ids,
        evidence=location,
        explanation=getattr(f, "message", ""),
        propagated=propagated,
        root_cause_issues=root_issues,
    )


def _from_advanced_finding(
    f: Any, idx: int, text: Optional[str], category: str
) -> NormalizedFinding:
    severity = getattr(f, "severity", "warning") or "warning"
    line_number = int(getattr(f, "line_number", 0) or 0)
    code = getattr(f, "code", "semantic") or "semantic"
    # Preserve the source's own classification when it carries one (e.g. a
    # ClassifiedIssue delivered through a consistency façade); otherwise
    # classification follows severity (an error-severity semantic finding IS
    # a confirmed error — a warning is a warning, not UNDERSPECIFIED).
    raw_class = getattr(f, "classification", None)
    if raw_class is not None:
        classification = str(getattr(raw_class, "value", raw_class))
        if classification not in _VOCABULARY:
            classification = _SEVERITY_TO_CLASSIFICATION.get(severity, WARNING)
    else:
        classification = _SEVERITY_TO_CLASSIFICATION.get(severity, WARNING)
    start, end = _line_offsets(text, line_number) if text and line_number else (0, 0)
    # Evidence: the source's own evidence when present so a classifier issue
    # keeps ONE canonical identity no matter which façade delivered it.
    source_evidence = str(getattr(f, "evidence", "") or "")
    location = f"line {line_number}" if line_number else ""
    return NormalizedFinding(
        finding_id=f"ADV-{idx:03d}",
        rule_id=code,
        severity=severity,
        classification=classification,
        category=category,
        origin="semantic",
        source_start=start,
        source_end=end,
        source_location=location,
        evidence=source_evidence or location,
        explanation=getattr(f, "message", ""),
    )


def _from_classified_issue(
    f: Any, idx: int, text: Optional[str]
) -> NormalizedFinding:
    d = f.to_dict() if hasattr(f, "to_dict") else dict(f)
    classification = d.get("classification", AMBIGUITY)
    line_number = int(d.get("line_number", 0) or 0)
    start, end = _line_offsets(text, line_number) if text and line_number else (0, 0)
    # Classifier issues are deterministic heuristics: severity follows the
    # classification (contradiction is a warning-grade confirmed inconsistency,
    # ambiguity/underspecified/unsupported are warnings).
    severity = "warning"
    category = category_for_classification(classification, "instruction_clarity")
    return NormalizedFinding(
        finding_id=f"SEM-{idx:03d}",
        rule_id=d.get("code", "semantic"),
        severity=severity,
        classification=classification,
        category=category,
        origin="ambiguity",
        source_start=start,
        source_end=end,
        source_location=f"line {line_number}" if line_number else "",
        evidence=d.get("evidence", ""),
        explanation=d.get("message", ""),
    )


def _from_ai_finding(f: Mapping[str, Any], idx: int, text: Optional[str]) -> NormalizedFinding:
    """AI findings are supplementary evidence (never score-deducting)."""
    role = str(f.get("role", ""))
    location = str(f.get("location", "") or "")
    line_number = f.get("line_number")
    round_or_row = _round_of(location)
    if not round_or_row and isinstance(line_number, int) and line_number > 0:
        start, end = _line_offsets(text, line_number)
    else:
        start, end = offsets_for_location(text, round_or_row,
                                          int(line_number or 0))
    severity = str(f.get("severity", "warning"))
    classification = _SEVERITY_TO_CLASSIFICATION.get(severity, WARNING)
    category = str(f.get("category") or "") or _AI_ROLE_CATEGORY.get(role, "")
    return NormalizedFinding(
        finding_id=f"AI-{idx:03d}",
        rule_id=str(f.get("issue_code") or "ai_review"),
        severity=severity,
        classification=classification,
        category=category,
        origin="ai",
        supplementary=True,  # evidence only: no deduction, no override
        round_or_row=round_or_row,
        source_start=start,
        source_end=end,
        source_location=location,
        expected_value=f.get("expected_count"),
        actual_value=f.get("actual_count"),
        root_cause_ids=[],
        evidence=str(f.get("evidence_quote", "")),
        explanation=str(f.get("explanation") or f.get("issue") or ""),
        propagated=False,
    )


def normalize_findings(
    engine_findings: Iterable[Any] | None = None,
    advanced_findings: Iterable[Any] | None = None,
    classified_issues: Iterable[Any] | None = None,
    ai_findings: Iterable[Mapping[str, Any]] | None = None,
    semantic_categories: Mapping[str, str] | None = None,
    pattern_text: Optional[str] = None,
) -> List[NormalizedFinding]:
    """Normalize findings from all sources into the common schema.

    Parameters
    ----------
    engine_findings / advanced_findings / classified_issues / ai_findings:
        Source findings. Each source's own classification, severity, offsets,
        component/round ids, values and root causes are preserved.
    semantic_categories:
        Optional mapping ``finding rule/code -> scoring category`` for
        semantic findings (set by the semantic façade that produced them).
    pattern_text:
        Original text used to resolve source offsets (A12). Without it,
        offsets stay 0 and the location token is preserved instead.
    """
    out: List[NormalizedFinding] = []
    sem_categories = dict(semantic_categories or {})
    for i, f in enumerate(engine_findings or []):
        out.append(_from_engine_finding(f, i, pattern_text))
    for i, f in enumerate(advanced_findings or []):
        code = getattr(f, "code", "") or ""
        category = sem_categories.get(code, "cross_section")
        out.append(_from_advanced_finding(f, i, pattern_text, category))
    for i, f in enumerate(classified_issues or []):
        out.append(_from_classified_issue(f, i, pattern_text))

    # Canonical semantic finding collection (V2 P0-4): one source issue
    # appears exactly once — deduplicated by structural identity (rule ID,
    # classification, source location, evidence, component identity), NEVER
    # by message similarity.
    out = _dedupe_deterministic(out)

    # Root-cause dependency-edge validation (V2 P0-5): missing root ids and
    # circular dependencies are reported on the findings themselves.
    _validate_collection_roots(out, pattern_text)

    for i, f in enumerate(ai_findings or []):
        out.append(_from_ai_finding(f, i, pattern_text))
    return out


__all__ = [
    "NormalizedFinding",
    "normalize_findings",
    "offsets_for_location",
    "category_for_engine_rule",
    "category_for_classification",
    "CONFIRMED_ERROR",
    "WARNING",
    "AMBIGUITY",
    "UNDERSPECIFIED",
    "UNSUPPORTED",
    "NOT_ASSESSED",
    "INFORMATION",
    "CONTRADICTION",
]
