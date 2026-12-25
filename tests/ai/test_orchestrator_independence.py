"""AI orchestrator independence accounting tests (V2 P1).

Proves the report tells the truth about independence: roles executed, distinct
providers/models, provider failures, missing roles, unavailable reviewers,
actual model IDs, individual input+result hashes — and that ONE model doing
ten roles is reported as one distinct model with ten executions, never as
"ten independent AI systems". Configured minimum model diversity is enforced
and recorded, and AI never overrides deterministic results.
"""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from crochet_checker.ai_review.orchestrator import (
    REVIEWER_ROLES,
    run_ai_review,
)

PATTERN = "Round 1: 6 sc into magic ring (6)"


def _payload() -> str:
    return json.dumps({
        "summary": "Reviewed the written instruction.",
        "coverage": [{
            "scope": "stitch arithmetic",
            "status": "reviewed",
            "reason": "The line states six stitches.",
            "evidence_quote": PATTERN,
        }],
        "findings": [],
        "assessments": [],
        "open_questions": [],
    })


class _FakeAdapter:
    def __init__(self, fail: bool = False):
        self.fail = fail
        self.calls = 0

    async def generate(self, system_prompt: str, user_prompt: str):
        self.calls += 1
        if self.fail:
            raise RuntimeError("simulated provider outage")
        return SimpleNamespace(text=_payload(), reported_model=None)


def _provider(pid: str, model: str):
    return SimpleNamespace(provider_id=pid, model=model)


def _run(**kwargs):
    import asyncio
    return asyncio.run(run_ai_review(PATTERN, **kwargs))


def test_single_model_doing_ten_roles_reports_one_distinct_model():
    adapter = _FakeAdapter()
    result = _run(providers=[_provider("p1", "model-x")],
                  adapters={"p1": adapter})
    ind = result["independence"]
    assert ind["roles_executed"] == len(REVIEWER_ROLES) == 10
    assert ind["roles_completed"] == 10
    assert ind["total_role_executions"] == 10
    assert ind["distinct_model_count"] == 1
    assert ind["distinct_model_ids"] == ["model-x"]
    assert ind["distinct_provider_count"] == 1
    assert ind["missing_roles"] == []
    assert ind["roles_failed"] == []
    # the honesty statement: one model, never ten independent AI systems
    assert "ONE distinct model" in ind["statement"]
    assert "never multiple independent AI systems" in ind["statement"]
    assert result["consensus"]["independence_statement"] == ind["statement"]
    assert result["consensus"]["distinct_model_count"] == 1
    # and it really made ten separate calls (ten executions, not one shared)
    assert adapter.calls == 10


def test_two_providers_reported_as_two_distinct_models():
    result = _run(
        providers=[_provider("p1", "model-a"), _provider("p2", "model-b")],
        adapters={"p1": _FakeAdapter(), "p2": _FakeAdapter()})
    ind = result["independence"]
    assert ind["distinct_provider_count"] == 2
    assert ind["distinct_model_count"] == 2
    assert ind["distinct_provider_model_pairs"] == [
        "p1::model-a", "p2::model-b"]


def test_individual_input_and_result_hashes_present():
    result = _run(providers=[_provider("p1", "model-x")],
                  adapters={"p1": _FakeAdapter()})
    ind = result["independence"]
    assert len(ind["individual_input_hashes"]) == 10
    assert len(ind["individual_result_hashes"]) == 10
    def _is_hash(value) -> bool:
        return bool(value) and (
            str(value).startswith("sha256:") or len(str(value)) == 64)

    for role in REVIEWER_ROLES:
        assert _is_hash(ind["individual_input_hashes"][role]), role
        assert _is_hash(ind["individual_result_hashes"][role]), role
    # each role outcome itself carries the hashes
    for outcome in result["roles"].values():
        assert _is_hash(outcome["input_hash"])
        assert _is_hash(outcome["result_hash"])


def test_provider_failure_recorded_not_hidden():
    result = _run(providers=[_provider("p1", "model-x")],
                  adapters={"p1": _FakeAdapter(fail=True)})
    ind = result["independence"]
    assert ind["roles_completed"] == 0
    assert len(ind["roles_failed"]) == 10
    assert all("simulated provider outage" in f["error"]
               for f in ind["roles_failed"])
    assert ind["statement"]


def test_no_providers_reports_all_unavailable():
    result = _run(providers=None)
    ind = result["independence"]
    assert ind["roles_executed"] == 0
    assert len(ind["roles_unavailable"]) == len(REVIEWER_ROLES)
    assert ind["distinct_model_count"] == 0
    assert ind["missing_roles"] == []
    assert result["overrides_deterministic"] is False


def test_min_distinct_models_enforced_when_met():
    result = _run(providers=[_provider("p1", "model-a"),
                             _provider("p2", "model-b")],
                  adapters={"p1": _FakeAdapter(), "p2": _FakeAdapter()},
                  min_distinct_models=2)
    req = result["independence"]["diversity_requirement"]
    assert req["enforced"] is True
    assert req["met"] is True
    assert req["result"] == "OK"
    assert req["actual_distinct_models"] == 2


def test_min_distinct_models_enforced_when_not_met():
    result = _run(providers=[_provider("p1", "model-x")],
                  adapters={"p1": _FakeAdapter()},
                  min_distinct_models=3)
    ind = result["independence"]
    req = ind["diversity_requirement"]
    assert req["enforced"] is True
    assert req["met"] is False
    assert req["result"] == "INSUFFICIENT_DIVERSITY"
    assert req["actual_distinct_models"] == 1
    assert "DIVERSITY REQUIREMENT NOT MET" in ind["statement"]
    # enforcement is visible in consensus too
    assert result["consensus"]["diversity_requirement"]["result"] == \
        "INSUFFICIENT_DIVERSITY"


def test_diversity_not_configured_is_explicit():
    result = _run(providers=[_provider("p1", "model-x")],
                  adapters={"p1": _FakeAdapter()})
    req = result["independence"]["diversity_requirement"]
    assert req["enforced"] is False
    assert req["result"] == "NOT_CONFIGURED"
    assert req["actual_distinct_models"] == 1


def test_ai_never_overrides_deterministic():
    result = _run(providers=[_provider("p1", "model-x")],
                  adapters={"p1": _FakeAdapter()})
    assert result["deterministic_authority_preserved"] is True
    assert result["overrides_deterministic"] is False
    assert result["consensus"]["overrides_deterministic"] is False
    assert result["engine_status"] is None or isinstance(result["engine_status"], str)
