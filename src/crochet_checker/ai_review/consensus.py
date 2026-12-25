"""Consensus calculation (spec §12).

Consensus is computed only from roles that actually executed. Findings are
matched by **issue type and source location**:

* ``agreements`` — the same issue code reported at the same location by two
  or more independent roles.
* ``disagreements`` — different issue codes, or conflicting expected/actual
  values, reported at the same location by different roles.

Unavailable and failed roles are excluded from both (their absence is
recorded, never counted as agreement). AI agreement is never presented as
proof of correctness, and the deterministic engine remains authoritative.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Tuple

_LOC_RE = re.compile(r"\b(r\d+|row\s*\d+|line\s*\d+)\b", re.IGNORECASE)


def _location_key(finding: Dict[str, Any]) -> str:
    """Normalize a finding's source location for matching."""
    location = str(finding.get("location") or "")
    line = finding.get("line_number")
    m = _LOC_RE.search(location)
    if m:
        return m.group(1).lower().replace(" ", "")
    if line:
        return f"line{int(line)}"
    instruction = str(finding.get("source_instruction") or "").strip()
    if instruction:
        return instruction.lower()[:80]
    return location.lower()[:80] or "document"


def _issue_key(finding: Dict[str, Any]) -> str:
    code = finding.get("issue_code") or finding.get("category") or ""
    return str(code).strip().lower() or "unspecified"


def _value_claim(finding: Dict[str, Any]) -> Tuple[Any, Any]:
    return (finding.get("expected_count"), finding.get("actual_count"))


def build_consensus(role_outcomes: Dict[str, Any]) -> Dict[str, Any]:
    """Build a consensus summary from per-role outcomes.

    Only roles with ``status == "completed"`` contribute findings. Roles that
    failed or were unavailable are listed with their actual status and error.
    """
    executed: Dict[str, Any] = {}
    failed: List[Dict[str, str]] = []
    unavailable: List[Dict[str, str]] = []
    for role, outcome in role_outcomes.items():
        if not isinstance(outcome, dict):
            continue
        status = outcome.get("status")
        if status == "completed":
            executed[role] = outcome
        elif status == "failed":
            failed.append(
                {"role": role,
                 "error": str(outcome.get("error") or "unknown error")}
            )
        else:
            unavailable.append(
                {"role": role,
                 "error": str(outcome.get("error") or "not executed")}
            )

    # --- Match findings by (issue type, source location) -------------------
    clusters: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
    for role, outcome in executed.items():
        for finding in outcome.get("findings", []):
            if not isinstance(finding, dict):
                continue
            key = (_issue_key(finding), _location_key(finding))
            clusters.setdefault(key, []).append(
                {"role": role, **finding}
            )

    agreements: List[Dict[str, Any]] = []
    disagreements: List[Dict[str, Any]] = []
    for (issue, location), members in sorted(clusters.items()):
        roles = sorted({m["role"] for m in members})
        if len(roles) >= 2:
            agreements.append(
                {"issue_code": issue, "location": location,
                 "roles": roles, "support": len(roles)}
            )
    # Same location claimed with DIFFERENT issue codes by different roles.
    issues_by_loc: Dict[str, set] = {}
    roles_by_loc: Dict[str, set] = {}
    for (issue, location), members in clusters.items():
        issues_by_loc.setdefault(location, set()).add(issue)
        roles_by_loc.setdefault(location, set()).update(
            m["role"] for m in members
        )
    for location, issues in sorted(issues_by_loc.items()):
        if len(issues) > 1:
            disagreements.append(
                {"location": location,
                 "kind": "conflicting_issue_codes",
                 "issue_codes": sorted(issues),
                 "roles": sorted(roles_by_loc[location])}
            )
    # Same location, same issue, conflicting value claims.
    loc_values: Dict[str, Dict[str, set]] = {}
    for role, outcome in executed.items():
        for finding in outcome.get("findings", []):
            if not isinstance(finding, dict):
                continue
            exp, act = _value_claim(finding)
            if exp is None and act is None:
                continue
            loc = _location_key(finding)
            loc_values.setdefault(loc, {}).setdefault(
                _issue_key(finding), set()
            ).add((str(exp), str(act), role))
    for loc, issues in loc_values.items():
        for issue, claims in issues.items():
            values = {(c[0], c[1]) for c in claims}
            if len(values) > 1:
                disagreements.append(
                    {"location": loc, "kind": "conflicting_values",
                     "issue_code": issue,
                     "claims": sorted(
                         [{"expected": c[0], "actual": c[1], "role": c[2]}
                          for c in claims],
                         key=lambda c: c["role"],
                     )}
                )

    executed_roles = sorted(executed)
    return {
        "status": (
            "completed" if executed_roles else "no_roles_executed"
        ),
        "executed_roles": executed_roles,
        "failed_roles": failed,
        "unavailable_roles": unavailable,
        "roles_executed_count": len(executed_roles),
        "roles_expected": len(role_outcomes),
        "agreements": agreements,
        "disagreements": disagreements,
        "findings_matched_by": "issue_code_and_source_location",
        "agreement_is_not_proof": True,
        "deterministic_engine_authoritative": True,
    }


__all__ = ["build_consensus"]
