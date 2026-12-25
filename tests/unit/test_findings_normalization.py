"""Finding normalization tests (spec §7, §18).

Covers every classification path and source-location conversion:
engine, semantic (advanced), ambiguity classifier and AI findings must each
preserve their original classification, severity, offsets, component/round
ids, values and root-cause relationships.
"""

from __future__ import annotations

from types import SimpleNamespace

from crochet_checker.reporting.findings import (
    AMBIGUITY,
    CONFIRMED_ERROR,
    CONTRADICTION,
    INFORMATION,
    UNSUPPORTED,
    UNDERSPECIFIED,
    WARNING,
    normalize_findings,
    offsets_for_location,
)
from crochet_checker.verification.models import Finding

TEXT = "R1: mr 6\nR2: sc *6\nR3: dec *3\n"


# ---------------------------------------------------------------------------
# Engine findings
# ---------------------------------------------------------------------------

def test_engine_error_preserves_all_fields():
    f = Finding(
        finding_id="F001",
        source_location="R2",
        rule_id="A6-declared",
        severity="error",
        message="declared 10 != actual 6",
        expected=10,
        actual=6,
        root_cause_ids=["R2"],
    )
    [n] = normalize_findings(engine_findings=[f], pattern_text=TEXT)
    assert n.classification == CONFIRMED_ERROR
    assert n.severity == "error"
    assert n.origin == "engine"
    assert n.source_location == "R2"
    assert n.round_or_row == "R2"
    assert n.expected_value == 10
    assert n.actual_value == 6
    assert n.root_cause_ids == ["R2"]
    assert n.explanation == "declared 10 != actual 6"
    # Offsets resolve to the R2 line.
    assert TEXT[n.source_start:n.source_end].startswith("R2:")


def test_engine_warning_is_not_promoted_to_confirmed_error():
    f = Finding(
        finding_id="F002",
        source_location="R3",
        rule_id="A9-unsupported",
        severity="warning",
        message="operation not supported",
    )
    [n] = normalize_findings(engine_findings=[f], pattern_text=TEXT)
    assert n.classification == UNSUPPORTED  # not CONFIRMED_ERROR
    assert n.severity == "warning"


def test_engine_propagation_relationship_preserved():
    downstream = Finding(
        finding_id="F003",
        source_location="R3:op0",
        rule_id="A1-conservation",
        severity="error",
        message="underflow downstream",
        root_cause_ids=["R1"],
    )
    [n] = normalize_findings(engine_findings=[downstream], pattern_text=TEXT)
    assert n.propagated is True
    assert n.root_cause_ids == ["R1"]
    assert n.round_or_row == "R3"

    original = Finding(
        finding_id="F004",
        source_location="R1",
        rule_id="A6-declared",
        severity="error",
        message="original defect",
        root_cause_ids=["R1"],
    )
    [n2] = normalize_findings(engine_findings=[original], pattern_text=TEXT)
    assert n2.propagated is False  # its own round IS the root cause


def test_engine_info_finding_classification():
    f = Finding("F005", "R1", "A12-traceability", "info", "informational")
    [n] = normalize_findings(engine_findings=[f])
    assert n.classification == INFORMATION
    assert n.severity == "info"


# ---------------------------------------------------------------------------
# Semantic (advanced) findings
# ---------------------------------------------------------------------------

def test_semantic_warning_is_warning_not_underspecified():
    adv = SimpleNamespace(code="SeamStretchMismatch",
                          message="seam stretch", severity="warning",
                          line_number=2)
    [n] = normalize_findings(
        advanced_findings=[adv],
        semantic_categories={"SeamStretchMismatch": "construction_assembly"},
        pattern_text=TEXT,
    )
    assert n.classification == WARNING  # NOT auto-UNDERSPECIFIED
    assert n.severity == "warning"
    assert n.origin == "semantic"
    assert n.category == "construction_assembly"
    assert n.source_start > 0  # line 2 offsets resolved
    assert TEXT[n.source_start:n.source_end].startswith("R2:")


def test_semantic_error_is_confirmed_error():
    adv = SimpleNamespace(code="ImplausibleStuffingMass",
                          message="stuffing mass", severity="error",
                          line_number=1)
    [n] = normalize_findings(
        advanced_findings=[adv],
        semantic_categories={"ImplausibleStuffingMass": "materials"},
        pattern_text=TEXT,
    )
    assert n.classification == CONFIRMED_ERROR
    assert n.category == "materials"


def test_semantic_category_from_mapping():
    adv = SimpleNamespace(code="DanglingSectionReference",
                          message="missing section", severity="warning",
                          line_number=3)
    [n] = normalize_findings(
        advanced_findings=[adv],
        semantic_categories={"DanglingSectionReference":
                             "construction_assembly"},
    )
    assert n.category == "construction_assembly"


# ---------------------------------------------------------------------------
# Ambiguity classifier findings
# ---------------------------------------------------------------------------

def _classified(classification, line=1, evidence="e", message="m"):
    return SimpleNamespace(
        to_dict=lambda: {
            "classification": classification,
            "code": "SEM-TEST",
            "line_number": line,
            "evidence": evidence,
            "message": message,
        }
    )


def test_classified_issue_classification_preserved():
    for classification, expected_category in [
        (AMBIGUITY, "instruction_clarity"),
        (UNDERSPECIFIED, "instruction_clarity"),
        (UNSUPPORTED, "instruction_clarity"),
        (CONTRADICTION, "cross_section"),
    ]:
        [n] = normalize_findings(
            classified_issues=[_classified(classification)],
            pattern_text=TEXT,
        )
        assert n.classification == classification
        assert n.origin == "ambiguity"
        assert n.category == expected_category
        assert n.evidence == "e"
        assert n.explanation == "m"


def test_classified_issue_offsets_from_line_number():
    [n] = normalize_findings(
        classified_issues=[_classified(AMBIGUITY, line=3)],
        pattern_text=TEXT,
    )
    assert TEXT[n.source_start:n.source_end].startswith("R3:")


# ---------------------------------------------------------------------------
# AI findings
# ---------------------------------------------------------------------------

def test_ai_finding_is_supplementary_and_preserved():
    ai = {
        "role": "stitch_arithmetic_auditor",
        "issue_code": "declared_mismatch",
        "location": "R1",
        "line_number": 1,
        "expected_count": 10,
        "actual_count": 6,
        "severity": "error",
        "explanation": "AI claims a mismatch",
        "evidence_quote": "R1: mr 6",
    }
    [n] = normalize_findings(ai_findings=[ai], pattern_text=TEXT)
    assert n.origin == "ai"
    assert n.supplementary is True  # never deducts, never overrides
    assert n.expected_value == 10
    assert n.actual_value == 6
    assert n.source_location == "R1"
    assert n.category == "stitch_arithmetic"  # role-attributed


# ---------------------------------------------------------------------------
# Source-location conversion
# ---------------------------------------------------------------------------

def test_offsets_for_round_location():
    start, end = offsets_for_location(TEXT, "R2")
    assert TEXT[start:end].startswith("R2:")


def test_offsets_for_line_number():
    start, end = offsets_for_location(TEXT, "", line_number=3)
    assert TEXT[start:end].startswith("R3:")


def test_offsets_without_text_are_zero():
    assert offsets_for_location(None, "R2") == (0, 0)
    assert offsets_for_location(TEXT, "R99") == (0, 0)


def test_to_dict_round_trips_all_fields():
    f = Finding("F1", "R1", "A6-declared", "error", "msg", 10, 6, ["R1"])
    [n] = normalize_findings(engine_findings=[f], pattern_text=TEXT)
    d = n.to_dict()
    for key in ("finding_id", "rule_id", "severity", "classification",
                "category", "origin", "supplementary", "component",
                "round_or_row", "source_start", "source_end",
                "source_location", "expected_value", "actual_value",
                "declared_value", "root_cause_ids", "evidence",
                "explanation", "propagated"):
        assert key in d


# ---------------------------------------------------------------------------
# V2 P0-4: canonical finding dedup (structural identity, never message-based)
# ---------------------------------------------------------------------------

def _classified_ns(classification, line=1, evidence="e", message="m",
                  code="SEM-TEST"):
    """ClassifiedIssue-like object usable via BOTH façades (advanced + direct)."""
    return SimpleNamespace(
        to_dict=lambda: {
            "classification": classification,
            "code": code,
            "line_number": line,
            "evidence": evidence,
            "message": message,
        },
        code=code,
        message=message,
        severity="warning",
        line_number=line,
        evidence=evidence,
        classification=SimpleNamespace(value=classification),
    )


def test_same_source_issue_via_two_facades_appears_once():
    """One classifier issue delivered through the consistency façade (advanced)
    AND through classified_issues must collapse to ONE canonical record."""
    issue = _classified_ns(CONTRADICTION, line=1, evidence="6 vs 10",
                           message="conflicting totals")
    findings = normalize_findings(
        advanced_findings=[issue],
        classified_issues=[issue],
        semantic_categories={"SEM-TEST": "cross_section"},
        pattern_text=TEXT,
    )
    assert len(findings) == 1, [f.to_dict() for f in findings]
    n = findings[0]
    assert n.rule_id == "SEM-TEST"
    assert n.classification == CONTRADICTION
    assert n.source_location == "line 1"
    assert n.evidence == "6 vs 10"
    # deducted exactly once: one record -> one deduction
    from crochet_checker.reporting.scoring import WEIGHTS, score_pattern
    ALL7 = list(WEIGHTS)
    score = score_pattern(findings, assessed_categories=ALL7)
    single = score_pattern(findings[:1], assessed_categories=ALL7)
    assert score.category_scores == single.category_scores


def test_identical_messages_at_different_locations_both_kept():
    """Dedup is NEVER by message similarity: two distinct issues with the
    same wording at different locations both survive."""
    a = _classified_ns(AMBIGUITY, line=1, evidence="x", message="same wording")
    b = _classified_ns(AMBIGUITY, line=3, evidence="x", message="same wording")
    findings = normalize_findings(classified_issues=[a, b], pattern_text=TEXT)
    assert len(findings) == 2
    assert {f.source_location for f in findings} == {"line 1", "line 3"}


def test_different_rules_same_location_both_kept():
    a = _classified_ns(AMBIGUITY, line=1, evidence="x", message="m", code="SEM-A")
    b = _classified_ns(AMBIGUITY, line=1, evidence="x", message="m", code="SEM-B")
    findings = normalize_findings(classified_issues=[a, b], pattern_text=TEXT)
    assert len(findings) == 2


def test_stable_unique_finding_ids():
    f = Finding("F001", "R2", "A6-declared", "error", "m", 10, 6, ["R2"])
    a = normalize_findings(engine_findings=[f], pattern_text=TEXT)
    b = normalize_findings(engine_findings=[f], pattern_text=TEXT)
    # stable across runs, unique within one report
    assert [x.finding_id for x in a] == [x.finding_id for x in b]
    ids = [x.finding_id for x in a]
    assert len(ids) == len(set(ids))


# ---------------------------------------------------------------------------
# V2 P0-5: root-cause identity (schema-guaranteed propagation, validation)
# ---------------------------------------------------------------------------

def test_multiple_roots_identifiable_and_downstream_propagated():
    f = Finding("F010", "R3:op0", "A1-conservation", "error", "down",
                root_cause_ids=["R1", "R2"])
    [n] = normalize_findings(engine_findings=[f], pattern_text=TEXT)
    assert n.root_cause_ids == ["R1", "R2"]
    assert n.propagated is True          # own round R3 is not a root
    assert n.round_or_row == "R3"        # downstream location stays visible
    assert n.source_location == "R3:op0"
    assert n.root_cause_issues == []


def test_original_finding_citing_own_round_stays_original():
    f = Finding("F011", "R2:op1", "A5-remaining", "error", "orig",
                root_cause_ids=["R1", "R2"])
    [n] = normalize_findings(engine_findings=[f], pattern_text=TEXT)
    assert n.propagated is False         # original stays original
    assert n.root_cause_issues == []


def test_missing_root_id_reported():
    f = Finding("F012", "R2:op0", "A1-conservation", "error", "bad root",
                root_cause_ids=["R1", "R9"])
    [n] = normalize_findings(engine_findings=[f], pattern_text=TEXT)
    assert "missing root id: R9" in n.root_cause_issues
    assert n.root_cause_ids == ["R1", "R9"]  # preserved, reported not erased


def test_duplicate_root_relationship_rejected():
    f = Finding("F013", "R1:op0", "A6-declared", "error", "dup",
                root_cause_ids=["R1", "R1", "R2"])
    [n] = normalize_findings(engine_findings=[f], pattern_text=TEXT)
    assert n.root_cause_ids == ["R1", "R2"]  # first edge kept, dup removed
    assert "duplicate root relationship: R1" in n.root_cause_issues


def test_circular_root_dependency_rejected():
    f1 = Finding("F014", "R1:op0", "A1-conservation", "error", "cyc",
                 root_cause_ids=["R2"])
    f2 = Finding("F015", "R2:op0", "A1-conservation", "error", "cyc",
                 root_cause_ids=["R1"])
    out = normalize_findings(engine_findings=[f1, f2], pattern_text=TEXT)
    assert any("circular root dependency: R2->R1" in x.root_cause_issues
               for x in out), [x.root_cause_issues for x in out]
    assert any("circular root dependency: R1->R2" in x.root_cause_issues
               for x in out), [x.root_cause_issues for x in out]


def test_no_schema_guarantee_means_no_blind_round_vs_root_comparison():
    """A finding whose own round cannot be derived from its location must NOT
    be declared propagated by comparing '' against root ids — the attribution
    is reported unverifiable instead."""
    f = Finding("F016", "pattern", "A1-conservation", "error", "no round",
                root_cause_ids=["R1"])
    [n] = normalize_findings(engine_findings=[f], pattern_text=TEXT)
    assert n.propagated is False
    assert "root attribution unverifiable: own round unknown" in \
        n.root_cause_issues


def test_root_cause_issues_are_reported_in_to_dict():
    f = Finding("F017", "R2:op0", "A1-conservation", "error", "m",
                root_cause_ids=["R9"])
    [n] = normalize_findings(engine_findings=[f], pattern_text=TEXT)
    d = n.to_dict()
    assert "root_cause_issues" in d
    assert any("missing root id" in x for x in d["root_cause_issues"])
