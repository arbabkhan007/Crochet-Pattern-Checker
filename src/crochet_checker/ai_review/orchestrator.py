"""AI review orchestrator (spec §12).

Corrected design (per review findings):

* Every one of the ten reviewer roles is executed **independently** with its
  own explicit system prompt and responsibility. One shared runner returning
  never marks all ten roles completed.
* Each role records the actual provider, model, execution status, error
  (when any), and its own individual findings.
* Consensus is computed only after every individual review has finished, and
  only executed roles contribute to agreement/disagreement detection.
* Findings are matched by issue type and source location; agreements and
  disagreements are reported explicitly.
* The deterministic engine stays authoritative: AI findings are
  supplementary evidence and can never change a stitch count or override a
  verified arithmetic result.
* Provider failures are recorded accurately — never fabricated.
"""

from __future__ import annotations

import asyncio
import json
import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Sequence

from crochet_checker.ai_review.consensus import build_consensus
from crochet_checker.ai_review.evidence_schema import build_evidence_package
from crochet_checker.ai_review.reviewer_roles import REVIEWER_ROLES
from crochet_checker.verification.models import EngineTrace

PROMPT_VERSION = "ai-review-prompt-v1"

# Each role gets its own explicit prompt and responsibility (spec §12).
ROLE_PROMPTS: Dict[str, str] = {
    "stitch_arithmetic_auditor": (
        "You are the Stitch Arithmetic Auditor. Independently audit every "
        "stitch count, repeat expansion, increase/decrease calculation and "
        "declared-vs-actual total in the evidence package. You may only "
        "report arithmetic issues you can tie to a specific source "
        "instruction. You may not change any deterministic count."
    ),
    "parser_instruction_auditor": (
        "You are the Parser and Instruction Auditor. Independently examine "
        "the pattern text for malformed instructions, unsupported "
        "operations, ambiguous wording and parsing gaps. Report each issue "
        "with its exact source line."
    ),
    "construction_assembly_auditor": (
        "You are the Construction and Assembly Auditor. Independently check "
        "component continuity, assembly steps, attachment references and "
        "missing construction sections. Omitted detail is underspecified, "
        "not impossible."
    ),
    "gauge_dimension_auditor": (
        "You are the Gauge and Dimension Auditor. Independently check gauge "
        "statements, hook sizes, finished-size claims and whether the "
        "stated information actually supports the claimed dimensions. Do "
        "not invent dimensions."
    ),
    "materials_supplies_auditor": (
        "You are the Materials and Supplies Auditor. Independently check "
        "yarn, colors, hooks, stuffing, safety eyes and fasteners against "
        "what the instructions actually use. Separate contradictions from "
        "recommendations."
    ),
    "cross_section_consistency_auditor": (
        "You are the Cross-Section Consistency Auditor. Independently look "
        "for contradictions between totals, gauges or quantities stated in "
        "different places in the pattern, matching by source location."
    ),
    "pdf_publication_quality_auditor": (
        "You are the PDF Publication Quality Auditor. Independently assess "
        "publication-quality issues visible in the provided evidence. If "
        "no PDF evidence is present, record that the area could not be "
        "assessed — never invent publication findings."
    ),
    "adversarial_reviewer": (
        "You are the Adversarial Reviewer. Independently try to find "
        "defects the other checks would miss: wrong repeat multipliers, "
        "missing rounds, duplicate rounds, conflicting component "
        "references. Cite exact source evidence for every claim."
    ),
    "false_positive_challenger": (
        "You are the False-Positive Challenger. Independently challenge "
        "reported issues: stuffing instructions, intentionally open "
        "components, chains not counted as stitches and valid alternative "
        "conventions must not be treated as errors. Report challenges with "
        "source evidence."
    ),
    "final_evidence_consensus_reviewer": (
        "You are the Final Evidence and Consensus Reviewer. Independently "
        "review the evidence package for completeness and consistency. "
        "Report only evidence-grounded observations; agreement between "
        "reviewers is not proof of correctness."
    ),
}

# Role -> scoring category for attributing AI findings (supplementary only).
ROLE_CATEGORY: Dict[str, str] = {
    "stitch_arithmetic_auditor": "stitch_arithmetic",
    "parser_instruction_auditor": "instruction_clarity",
    "construction_assembly_auditor": "construction_assembly",
    "gauge_dimension_auditor": "gauge_dimensions",
    "materials_supplies_auditor": "materials",
    "cross_section_consistency_auditor": "cross_section",
    "pdf_publication_quality_auditor": "pdf_publication",
    "adversarial_reviewer": "",
    "false_positive_challenger": "",
    "final_evidence_consensus_reviewer": "",
}


async def _run_single_role(
    role: str,
    provider: Any,
    adapter: Any,
    evidence: Dict[str, Any],
    pattern_text: str,
    prompt_version: str,
) -> Dict[str, Any]:
    """Execute ONE reviewer role independently and record the actual result."""
    provider_id = getattr(provider, "provider_id", "unknown-provider")
    model = getattr(provider, "model", None) or "unknown-model"
    outcome: Dict[str, Any] = {
        "role": role,
        "provider_id": provider_id,
        "model": model,
        "prompt_version": prompt_version,
        "input_hash": evidence.get("input_hash"),
        "started_at": datetime.now(timezone.utc).isoformat(),
        "status": "failed",
        "error": None,
        "findings": [],
        "summary": None,
        "reported_model": None,
    }
    if adapter is None:
        outcome["status"] = "unavailable"
        outcome["error"] = "no adapter available for provider"
        return outcome
    user_payload = json.dumps(
        {"role": role, "responsibility": ROLE_PROMPTS[role], **evidence}
    )
    started = time.perf_counter()
    try:
        response = await adapter.generate(
            system_prompt=ROLE_PROMPTS[role], user_prompt=user_payload
        )
        text = getattr(response, "text", None)
        if not isinstance(text, str) or not text.strip():
            outcome["status"] = "failed"
            outcome["error"] = "provider returned an empty response"
            return outcome
        from crochet_checker.ai_providers.review import parse_review_response

        parsed = parse_review_response(
            text,
            provider_id=provider_id,
            model=model,
            phase="independent",
            role=role,
            reviewer_alias=f"reviewer-{role}",
            pattern_text=pattern_text,
        )
        outcome["status"] = "completed"
        outcome["summary"] = parsed.summary
        outcome["findings"] = [f.to_dict() for f in parsed.findings]
        outcome["reported_model"] = getattr(response, "reported_model", None)
        # Individual RESULT hash: every role's outcome is independently
        # verifiable (input_hash covers the evidence, result_hash the reply).
        import hashlib
        outcome["result_hash"] = "sha256:" + hashlib.sha256(
            json.dumps({"summary": outcome["summary"],
                        "findings": outcome["findings"]},
                       sort_keys=True, default=str).encode()
        ).hexdigest()
    except Exception as exc:  # noqa: BLE001 - failures are recorded, never hidden
        outcome["status"] = "failed"
        outcome["error"] = f"{type(exc).__name__}: {exc}"
        outcome["result_hash"] = None
    outcome["duration_ms"] = int((time.perf_counter() - started) * 1000)
    outcome["finished_at"] = datetime.now(timezone.utc).isoformat()
    return outcome


def _independence_report(
    roles: Dict[str, Dict[str, Any]],
    min_distinct_models: Optional[int] = None,
) -> Dict[str, Any]:
    """Honest multi-model independence accounting (V2 P1).

    A single model that performs ten roles is reported as ONE distinct model
    with ten executions — never as "ten independent AI systems". Provider
    failures, unavailable reviewers and missing roles are listed explicitly,
    and a configured minimum distinct-model diversity requirement is
    evaluated and recorded (met or INSUFFICIENT_DIVERSITY) — never assumed.
    """
    outcomes = list(roles.values())
    completed = [o for o in outcomes if o.get("status") == "completed"]
    failed_outcomes = [o for o in outcomes if o.get("status") == "failed"]
    failed = [{"role": o.get("role"), "error": o.get("error")}
              for o in failed_outcomes]
    unavailable = [o.get("role") for o in outcomes
                   if o.get("status") == "unavailable"]
    missing = [role for role in REVIEWER_ROLES if role not in roles]

    # A reviewer counts as ATTEMPTED only when a call was genuinely made
    # (completed or failed AFTER dispatch). Unavailable reviewers (no
    # provider / missing adapter) never executed.
    attempted = [o for o in outcomes
                 if o.get("status") in ("completed", "failed")]

    # Placeholder identities are never real configuration: they must not
    # inflate reported provider/model diversity.
    _PLACEHOLDER_MODELS = {"", "unknown-model", "none", "null"}
    _PLACEHOLDER_PROVIDERS = {"", "unknown-provider", "none", "null"}

    def _real_model(o) -> bool:
        m = str(o.get("model") or "").strip().lower()
        return bool(m) and m not in _PLACEHOLDER_MODELS

    def _real_provider(o) -> bool:
        p = str(o.get("provider_id") or "").strip().lower()
        return bool(p) and p not in _PLACEHOLDER_PROVIDERS

    counted = [o for o in attempted if _real_provider(o) and _real_model(o)]
    provider_ids = sorted({str(o.get("provider_id")) for o in counted})
    model_ids = sorted({str(o.get("model")) for o in counted})
    provider_model_pairs = sorted(
        {f"{o.get('provider_id')}::{o.get('model')}" for o in counted})

    # An unavailable reviewer never executed: executions are actual calls.
    executions_per_role = {
        o.get("role"): (1 if o.get("status") in ("completed", "failed") else 0)
        for o in outcomes
    }
    distinct_models = len(model_ids)

    statement = (
        f"{distinct_models} distinct model(s) executed "
        f"{len(attempted)} role execution(s) across "
        f"{len(provider_ids)} provider(s); a single model performing "
        "multiple roles is ONE distinct model with multiple executions — "
        "never multiple independent AI systems."
    )
    report: Dict[str, Any] = {
        "roles_total": len(REVIEWER_ROLES),
        "roles_executed": len(attempted),
        "roles_completed": len(completed),
        "roles_failed": failed,
        "roles_unavailable": unavailable,
        "missing_roles": missing,
        # Explicit reviewer lifecycle counts: configured vs actually attempted
        # vs successful vs unavailable — diversity reflects EXECUTION, not
        # configuration.
        "reviewers_configured": len(REVIEWER_ROLES),
        "reviewers_attempted": len(attempted),
        "reviewers_successful": len(completed),
        "reviewers_unavailable": len(unavailable),
        "reviewers_missing": len(missing),
        "provider_failures": failed,
        "distinct_provider_count": len(provider_ids),
        "distinct_provider_ids": provider_ids,
        "distinct_model_count": distinct_models,
        "distinct_model_ids": model_ids,
        "distinct_provider_model_pairs": provider_model_pairs,
        "total_role_executions": len(attempted),
        "executions_per_role": executions_per_role,
        # Hashes exist only for roles whose calls were genuinely attempted.
        "individual_input_hashes": {
            o.get("role"): o.get("input_hash") for o in attempted},
        "individual_result_hashes": {
            o.get("role"): o.get("result_hash") for o in attempted},
        "statement": statement,
    }
    if min_distinct_models is not None:
        met = distinct_models >= min_distinct_models
        report["diversity_requirement"] = {
            "min_distinct_models": min_distinct_models,
            "actual_distinct_models": distinct_models,
            "enforced": True,
            "met": met,
            "result": "OK" if met else "INSUFFICIENT_DIVERSITY",
        }
        if not met:
            report["statement"] += (
                " DIVERSITY REQUIREMENT NOT MET: configured minimum "
                f"{min_distinct_models} distinct model(s), actual "
                f"{distinct_models} (INSUFFICIENT_DIVERSITY).")
    else:
        report["diversity_requirement"] = {
            "enforced": False,
            "result": "NOT_CONFIGURED",
            "actual_distinct_models": distinct_models,
        }
    return report


async def run_ai_review(
    pattern_text: str,
    trace: EngineTrace | None = None,
    semantic_findings: List[Any] | None = None,
    providers: Optional[Sequence[Any]] = None,
    adapters: Optional[Dict[str, Any]] = None,
    prompt_version: str = PROMPT_VERSION,
    min_distinct_models: Optional[int] = None,
) -> Dict[str, Any]:
    """Run the multi-AI review workflow for one pattern.

    All ten roles execute independently (own prompt, own provider call, own
    recorded result). Consensus runs only after every individual review has
    finished. Provider failures are recorded per role; missing providers are
    marked ``unavailable``. When no providers are configured, every role is
    ``unavailable`` and the deterministic result stands alone.

    ``min_distinct_models`` (optional) enforces a configured minimum model
    diversity: the actual distinct-model count is measured and recorded
    (``INSUFFICIENT_DIVERSITY`` when unmet) — diversity is never assumed.
    """
    evidence = build_evidence_package(pattern_text, trace, semantic_findings)
    provider_list = list(providers or [])

    if not provider_list:
        roles = {
            role: {
                "role": role,
                "status": "unavailable",
                "provider_id": None,
                "model": None,
                "error": "no AI providers configured",
                "findings": [],
            }
            for role in REVIEWER_ROLES
        }
        independence = _independence_report(roles, min_distinct_models)
        consensus = build_consensus(roles)
        consensus["independence_statement"] = independence["statement"]
        return {
            "evidence": evidence,
            "roles": roles,
            "consensus": consensus,
            "independence": independence,
            "deterministic_authority_preserved": True,
            "overrides_deterministic": False,
            "engine_status": trace.status if trace is not None else None,
        }

    adapters = dict(adapters or {})

    def _adapter_for(provider: Any) -> Any:
        pid = getattr(provider, "provider_id", None)
        if pid in adapters:
            return adapters[pid]
        try:
            from crochet_checker.ai_providers.provider_adapters import (
                create_adapter,
            )

            return create_adapter(provider)
        except Exception:  # noqa: BLE001 - unavailable adapter is honest failure
            return None

    # Execute every role independently; roles are distributed round-robin
    # across configured providers so each role gets its own explicit call.
    tasks = []
    for index, role in enumerate(REVIEWER_ROLES):
        provider = provider_list[index % len(provider_list)]
        tasks.append(
            _run_single_role(
                role,
                provider,
                _adapter_for(provider),
                evidence,
                pattern_text,
                prompt_version,
            )
        )
    # All individual reviews must finish before consensus is calculated.
    role_list = await asyncio.gather(*tasks)
    roles = {outcome["role"]: outcome for outcome in role_list}

    # Independence accounting BEFORE consensus is surfaced: one model doing
    # ten roles = one distinct model with ten executions, never "ten
    # independent AI systems".
    independence = _independence_report(roles, min_distinct_models)

    consensus = build_consensus(roles)
    consensus["engine_status"] = (
        trace.status if trace is not None else None
    )
    consensus["computed_after_all_reviews"] = True
    consensus["agreement_is_not_proof"] = True
    consensus["overrides_deterministic"] = False
    consensus["independence_statement"] = independence["statement"]
    consensus["distinct_model_count"] = independence["distinct_model_count"]
    consensus["distinct_provider_count"] = independence["distinct_provider_count"]
    if "diversity_requirement" in independence:
        consensus["diversity_requirement"] = independence["diversity_requirement"]

    ai_findings = []
    for role, outcome in roles.items():
        for finding in outcome.get("findings", []):
            ai_findings.append(
                {"role": role, "category": ROLE_CATEGORY.get(role, ""),
                 **finding}
            )

    return {
        "evidence": evidence,
        "roles": roles,
        "ai_findings": ai_findings,
        "consensus": consensus,
        "independence": independence,
        "deterministic_authority_preserved": True,
        "overrides_deterministic": False,
        "engine_status": trace.status if trace is not None else None,
    }


def run_ai_review_sync(
    pattern_text: str,
    trace: EngineTrace | None = None,
    semantic_findings: List[Any] | None = None,
    providers: Optional[Sequence[Any]] = None,
    adapters: Optional[Dict[str, Any]] = None,
    prompt_version: str = PROMPT_VERSION,
    min_distinct_models: Optional[int] = None,
) -> Dict[str, Any]:
    """Synchronous wrapper around :func:`run_ai_review`."""
    return asyncio.run(
        run_ai_review(
            pattern_text,
            trace,
            semantic_findings,
            providers,
            adapters,
            prompt_version,
            min_distinct_models,
        )
    )


__all__ = [
    "run_ai_review",
    "run_ai_review_sync",
    "ROLE_PROMPTS",
    "ROLE_CATEGORY",
    "PROMPT_VERSION",
]
