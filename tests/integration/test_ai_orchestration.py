"""Multi-AI orchestration tests (spec §12).

Simulates partial provider failures and missing reviewer results and proves:

* each of the ten roles executes independently with its own explicit prompt;
* actual provider/model/execution status/findings/failures are recorded per
  role — one shared runner returning never marks all ten roles completed;
* consensus runs only after every individual review finishes;
* agreements/disagreements are detected by issue type and source location;
* deterministic arithmetic stays authoritative.
"""

from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace

import pytest

from crochet_checker.ai_review.orchestrator import (
    REVIEWER_ROLES,
    ROLE_PROMPTS,
    run_ai_review,
)
from crochet_checker.verification.engine import verify_text

PATTERN = "R1: mr 6\nR2: sc *6"
QUOTE = "R1: mr 6"


def _provider(pid: str, model: str = "model-x") -> SimpleNamespace:
    return SimpleNamespace(provider_id=pid, model=model, role=None)


def _finding(issue_code="arith_count", location="R1", expected=6, actual=6,
             quote=QUOTE):
    return {
        "location": location,
        "line_number": 1,
        "source_instruction": QUOTE,
        "category": "count",
        "issue_code": issue_code,
        "issue": "Synthetic test finding.",
        "expected_count": expected,
        "actual_count": actual,
        "severity": "error",
        "explanation": "Synthetic test finding for orchestration tests.",
        "proposed_correction": "",
        "confidence": 0.9,
        "evidence_quote": quote,
    }


class RecordingAdapter:
    """Valid, grounded, successful adapter."""

    def __init__(self, findings=None, delay=0.0, model_reported="reported-a"):
        self.findings = findings or []
        self.delay = delay
        self.model_reported = model_reported
        self.system_prompts = []
        self.user_prompts = []

    async def generate(self, system_prompt, user_prompt):
        self.system_prompts.append(system_prompt)
        self.user_prompts.append(user_prompt)
        if self.delay:
            await asyncio.sleep(self.delay)
        payload = {
            "summary": "Test review.",
            "coverage": [{
                "scope": "pattern",
                "status": "reviewed",
                "reason": "Test coverage of the cited instruction.",
                "evidence_quote": QUOTE,
            }],
            "findings": self.findings,
            "assessments": [{
                "finding_id": f"reviewer-x-F{i + 1}",
                "position": "agree",
                "reason": "Test assessment of the cited instruction.",
                "evidence_quote": QUOTE,
            } for i in range(len(self.findings))],
            "open_questions": [],
        }
        return SimpleNamespace(
            text=json.dumps(payload),
            reported_model=self.model_reported,
        )


class FailingAdapter:
    def __init__(self, exc):
        self.exc = exc

    async def generate(self, system_prompt, user_prompt):
        raise self.exc


class GarbageAdapter:
    """Returns an unparseable response — must be recorded as a failure."""

    async def generate(self, system_prompt, user_prompt):
        return SimpleNamespace(text="not json at all", reported_model=None)


# ---------------------------------------------------------------------------
# Independent execution per role
# ---------------------------------------------------------------------------

def test_every_role_executes_with_its_own_explicit_prompt():
    adapters = {f"p{i}": RecordingAdapter() for i in range(3)}
    providers = [_provider(f"p{i}") for i in range(3)]
    result = asyncio.run(
        run_ai_review(PATTERN, trace=verify_text(PATTERN),
                      providers=providers, adapters=adapters)
    )
    assert set(result["roles"]) == set(REVIEWER_ROLES)
    assert len(result["roles"]) == 10
    for role, outcome in result["roles"].items():
        assert outcome["status"] == "completed", (role, outcome.get("error"))
        assert outcome["provider_id"].startswith("p")
        assert outcome["model"] == "model-x"
        assert outcome["findings"] == []
    # Each role received its OWN distinct system prompt matching its role.
    all_prompts = [p for a in adapters.values() for p in a.system_prompts]
    assert len(all_prompts) == 10
    assert len(set(all_prompts)) == 10
    for prompt in all_prompts:
        assert prompt in set(ROLE_PROMPTS.values())
    # Prompts were actually paired with the matching responsibility text.
    for a in adapters.values():
        for system, user in zip(a.system_prompts, a.user_prompts, strict=True):
            payload = json.loads(user)
            assert payload["responsibility"] == system
            assert payload["role"] in ROLE_PROMPTS


def test_partial_provider_failure_is_recorded_per_role():
    # 3 providers round-robin over 10 roles: provider p1 serves roles at
    # index 1, 4, 7 (parser, materials, false-positive challenger).
    adapters = {
        "p0": RecordingAdapter(),
        "p1": FailingAdapter(RuntimeError("provider p1 exploded")),
        "p2": RecordingAdapter(),
    }
    providers = [_provider("p0"), _provider("p1"), _provider("p2")]
    result = asyncio.run(
        run_ai_review(PATTERN, trace=verify_text(PATTERN),
                      providers=providers, adapters=adapters)
    )
    roles = result["roles"]
    statuses = {r: o["status"] for r, o in roles.items()}
    # NOT all ten roles may be completed.
    # Round-robin over 3 providers: indices 1, 4, 7 -> parser, materials,
    # adversarial are served by the failing provider p1.
    assert statuses["parser_instruction_auditor"] == "failed"
    assert statuses["materials_supplies_auditor"] == "failed"
    assert statuses["adversarial_reviewer"] == "failed"
    completed = [r for r, s in statuses.items() if s == "completed"]
    assert len(completed) == 7
    # The actual provider error is recorded, not hidden.
    failed_outcome = roles["parser_instruction_auditor"]
    assert failed_outcome["provider_id"] == "p1"
    assert "provider p1 exploded" in failed_outcome["error"]
    assert failed_outcome["findings"] == []
    # Consensus reflects only the roles that actually executed.
    consensus = result["consensus"]
    assert set(consensus["executed_roles"]) == set(completed)
    failed_names = {f["role"] for f in consensus["failed_roles"]}
    assert failed_names == {
        "parser_instruction_auditor",
        "materials_supplies_auditor",
        "adversarial_reviewer",
    }
    assert all("provider p1 exploded" in f["error"]
               for f in consensus["failed_roles"])
    assert consensus["roles_executed_count"] == 7
    assert consensus["roles_expected"] == 10


def test_no_providers_marks_every_role_unavailable():
    result = asyncio.run(run_ai_review(PATTERN, trace=verify_text(PATTERN)))
    assert all(o["status"] == "unavailable" for o in result["roles"].values())
    assert len(result["roles"]) == 10
    consensus = result["consensus"]
    assert consensus["executed_roles"] == []
    assert consensus["status"] == "no_roles_executed"
    assert len(consensus["unavailable_roles"]) == 10
    assert result["deterministic_authority_preserved"] is True


def test_unparseable_response_is_recorded_as_failure():
    adapters = {"p0": GarbageAdapter()}
    providers = [_provider("p0")]
    result = asyncio.run(
        run_ai_review(PATTERN, trace=verify_text(PATTERN),
                      providers=providers, adapters=adapters)
    )
    statuses = {o["status"] for o in result["roles"].values()}
    assert statuses == {"failed"}
    for outcome in result["roles"].values():
        assert outcome["error"]
        assert outcome["findings"] == []


def test_consensus_runs_only_after_slow_reviews_finish():
    # One adapter is slow; consensus must still contain its role (i.e.
    # consensus was computed after all individual reviews finished).
    adapters = {
        "p0": RecordingAdapter(delay=0.05),
        "p1": RecordingAdapter(),
    }
    providers = [_provider("p0"), _provider("p1")]
    result = asyncio.run(
        run_ai_review(PATTERN, trace=verify_text(PATTERN),
                      providers=providers, adapters=adapters)
    )
    consensus = result["consensus"]
    assert consensus["computed_after_all_reviews"] is True
    assert len(consensus["executed_roles"]) == 10
    assert consensus["roles_executed_count"] == 10


# ---------------------------------------------------------------------------
# Agreement / disagreement by evidence and source location
# ---------------------------------------------------------------------------

def test_agreement_detected_by_issue_and_location():
    shared = _finding(issue_code="declared_mismatch", location="R1",
                      expected=10, actual=6)
    adapters = {
        "p0": RecordingAdapter(findings=[shared]),
        "p1": RecordingAdapter(findings=[dict(shared)]),
    }
    providers = [_provider("p0"), _provider("p1")]
    result = asyncio.run(
        run_ai_review(PATTERN, trace=verify_text(PATTERN),
                      providers=providers, adapters=adapters)
    )
    consensus = result["consensus"]
    agreements = [a for a in consensus["agreements"]
                  if a["issue_code"] == "declared_mismatch"]
    assert agreements, consensus["agreements"]
    assert agreements[0]["location"] == "r1"
    assert agreements[0]["support"] >= 2
    assert len(agreements[0]["roles"]) >= 2


def test_disagreement_detected_for_conflicting_values():
    claim_a = _finding(issue_code="count_claim", location="R2",
                       expected=12, actual=12, quote="R2: sc *6")
    claim_b = _finding(issue_code="count_claim", location="R2",
                       expected=14, actual=14, quote="R2: sc *6")
    adapters = {
        "p0": RecordingAdapter(findings=[claim_a]),
        "p1": RecordingAdapter(findings=[claim_b]),
    }
    providers = [_provider("p0"), _provider("p1")]
    result = asyncio.run(
        run_ai_review(PATTERN, trace=verify_text(PATTERN),
                      providers=providers, adapters=adapters)
    )
    disagreements = result["consensus"]["disagreements"]
    value_conflicts = [d for d in disagreements
                       if d["kind"] == "conflicting_values"]
    assert value_conflicts, disagreements
    assert value_conflicts[0]["location"] == "r2"
    assert len(value_conflicts[0]["claims"]) >= 2
    values = {(c["expected"], c["actual"])
              for c in value_conflicts[0]["claims"]}
    assert len(values) >= 2  # both12 and 14 claims are present


def test_disagreement_detected_for_conflicting_issue_codes():
    claim_a = _finding(issue_code="missing_round", location="R1")
    claim_b = _finding(issue_code="wrong_repeat", location="R1")
    adapters = {
        "p0": RecordingAdapter(findings=[claim_a]),
        "p1": RecordingAdapter(findings=[claim_b]),
    }
    providers = [_provider("p0"), _provider("p1")]
    result = asyncio.run(
        run_ai_review(PATTERN, trace=verify_text(PATTERN),
                      providers=providers, adapters=adapters)
    )
    kinds = {d["kind"] for d in result["consensus"]["disagreements"]}
    assert "conflicting_issue_codes" in kinds


# ---------------------------------------------------------------------------
# Deterministic authority
# ---------------------------------------------------------------------------

def test_deterministic_arithmetic_stays_authoritative():
    trace = verify_text(PATTERN)
    adapters = {"p0": RecordingAdapter(
        findings=[_finding(expected=999, actual=999)])}
    providers = [_provider("p0")]
    result = asyncio.run(
        run_ai_review(PATTERN, trace=trace,
                      providers=providers, adapters=adapters)
    )
    # The engine status is carried through unchanged and AI cannot override.
    assert result["engine_status"] == trace.status == "VERIFIED_PASS"
    assert result["consensus"]["engine_status"] == "VERIFIED_PASS"
    assert result["consensus"]["overrides_deterministic"] is False
    assert result["deterministic_authority_preserved"] is True
    # AI claims of 999 did not alter any deterministic value.
    assert trace.ending_count == 6


def test_ai_findings_are_supplementary_with_role_attribution():
    adapters = {"p0": RecordingAdapter(findings=[_finding()])}
    providers = [_provider("p0")]
    result = asyncio.run(
        run_ai_review(PATTERN, trace=verify_text(PATTERN),
                      providers=providers, adapters=adapters)
    )
    assert result["ai_findings"], "AI findings must be surfaced"
    for f in result["ai_findings"]:
        assert f["role"] in REVIEWER_ROLES
        assert "category" in f


def test_prompt_version_recorded_for_every_role():
    adapters = {"p0": RecordingAdapter()}
    providers = [_provider("p0")]
    result = asyncio.run(
        run_ai_review(PATTERN, trace=verify_text(PATTERN),
                      providers=providers, adapters=adapters,
                      prompt_version="test-prompt-v9")
    )
    for outcome in result["roles"].values():
        assert outcome["prompt_version"] == "test-prompt-v9"
        assert outcome["input_hash"]
        assert outcome["status"] in {"completed", "failed", "unavailable"}


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
