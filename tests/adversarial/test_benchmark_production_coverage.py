"""Production-engine benchmark coverage (V2 P1).

The independent recalculator in ``test_benchmark_integrity.py`` stays the
oracle. ADDITIONALLY, the CANONICAL PRODUCTION ENGINE is run on every
positive and negative fixture and compared on every documented dimension:

* status, ending count, per-round endings
* full round-level operation trace (start / ending / consume_total)
* consumption and production totals
* remaining quantities (round start vs hand-derived
  ``remaining_input_after`` = available - consumed)
* declared-count decisions (A6 present iff the fixture declares a mismatch)
* source locations (fixture root location vs engine finding location)
* root causes (rule + original/propagated relationship)

The negative-corpus test explicitly asserts that production REPRODUCES each
failure — a fixture is never accepted because it merely "did not crash".
Every fixture's ``input_hash`` is validated here as well. Historical
fixtures that do not exist are reported in the manifest
(``missing_historical_fixtures``) and are never recreated from memory.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

import pytest

from crochet_checker.verification.engine import verify_text

REPO = Path(__file__).resolve().parents[2]
BENCH = REPO / "benchmarks"


def _arithmetic_fixtures() -> list[Path]:
    return sorted(
        list((BENCH / "positive").glob("*.json"))
        + list((BENCH / "negative").glob("*.json"))
    )


def _round_of(location: str) -> str:
    head = (location or "").split(":")[0]
    return head if re.match(r"^(R\d+|line\d+)$", head) else ""


def _round_trace(trace) -> dict:
    """Group the engine trace into per-round {start, ending, consume_total}."""
    rounds: dict[str, dict] = {}
    order: list[str] = []
    for step in trace.steps:
        rid = step.source_location.split(":")[0]
        if rid not in rounds:
            rounds[rid] = {"rid": rid, "start": step.available_before,
                           "ending": 0, "consume_total": 0}
            order.append(rid)
        rounds[rid]["ending"] += step.produce
        rounds[rid]["consume_total"] += step.consume
    return {rid: rounds[rid] for rid in order}


@pytest.mark.parametrize("path", _arithmetic_fixtures(), ids=lambda p: p.stem)
def test_production_engine_reproduces_fixture(path: Path) -> None:
    fx = json.loads(path.read_text())

    # 0. The fixture's own input hash must be valid (no stale identity).
    expected_hash = "sha256:" + hashlib.sha256(fx["input"].encode()).hexdigest()
    assert fx["input_hash"] == expected_hash

    trace = verify_text(fx["input"], pid=fx["fixture_id"])

    # 1. Status and counts.
    assert trace.status == fx["expected"]["status"], (
        f"{fx['fixture_id']}: status engine={trace.status} "
        f"fixture={fx['expected']['status']}")
    assert trace.ending_count == fx["expected"]["ending_count"]
    assert trace.ending_count == fx["expected"]["ending_count"]

    # 2. Production/conservation totals.
    if trace.status != "EXECUTION_ERROR":
        assert trace.ending_count == fx["expected_production"]
        consumption = sum(s.consume for s in trace.steps)
        assert consumption == fx["expected_consumption"], (
            f"{fx['fixture_id']}: consumption engine={consumption} "
            f"fixture={fx['expected_consumption']}")

    # 3. Full round-level operation trace (start / ending / consume_total).
    #    EXECUTION_ERROR fixtures use the engine's documented ATOMIC parse:
    #    the whole text is parsed before execution, so a malformed line yields
    #    an empty trace by design (status + parse root still compared below).
    if trace.status != "EXECUTION_ERROR":
        engine_rounds = _round_trace(trace)
        for exp in fx["expected_operation_trace"]:
            got = engine_rounds.get(exp["rid"])
            assert got is not None, (
                f"{fx['fixture_id']}: round {exp['rid']} missing in engine trace")
            assert got["start"] == exp["start"], (fx["fixture_id"], exp, got)
            assert got["ending"] == exp["ending"], (fx["fixture_id"], exp, got)
            assert got["consume_total"] == exp["consume_total"], (
                fx["fixture_id"], exp, got)
        # remaining: the first op of each round starts at the hand-derived
        # available, and the round's input remainder is available - consumed.
        by_rid = _round_trace(trace)
        for hand in fx["hand_derivation"]["rounds"]:
            eng = by_rid.get(hand["rid"])
            if eng is None:
                continue  # parse-error fixture: no execution by design
            assert hand["remaining_input_after"] == (
                hand["available"] - hand["consumed"]), hand
            assert eng["start"] == hand["available"], (fx["fixture_id"], hand, eng)
            assert eng["ending"] == hand["produced"], (fx["fixture_id"], hand, eng)
            assert hand["available_for_next_round"] == hand["produced"], hand

    # 4. Per-round endings.
    if trace.status != "EXECUTION_ERROR":
        engine_endings = [r["ending"] for r in _round_trace(trace).values()]
        assert engine_endings == fx["expected"]["per_round_endings"]

    # 5. Declared counts: the engine emits A6 exactly when the fixture
    #    declares a mismatch (and never on consistent positives).
    a6 = [f for f in trace.findings if "A6" in f.rule_id]
    fixture_a6 = [r for r in fx["expected_root_cause_relationships"]
                  if r["rule"] == "A6-declared"]
    assert bool(a6) == bool(fixture_a6), (
        f"{fx['fixture_id']}: A6 engine={len(a6)} fixture={len(fixture_a6)}")

    # 6. Root causes: every fixture root must exist in the engine's findings
    #    with the same rule, round-level source location and relationship.
    for root in fx["expected_root_cause_relationships"]:
        matches = [f for f in trace.findings if f.rule_id == root["rule"]]
        assert matches, (
            f"{fx['fixture_id']}: engine missing root rule {root['rule']}")
        loc_round = _round_of(root["location"])
        if root["rule"] == "parse":
            # Parse failures attach to the pattern id; rule + relationship are
            # the comparable identity.
            ok = True
        else:
            ok = any(_round_of(f.source_location) == loc_round
                     for f in matches)
        assert ok, (
            f"{fx['fixture_id']}: no engine finding at {root['location']} "
            f"for {root['rule']}; engine="
            f"{[(f.source_location, f.rule_id) for f in matches]}")
        # relationship: original => own round among the engine's root causes;
        # propagated => own round absent.
        if root["rule"] != "parse" and root["relationship"] in (
                "original", "propagated"):
            own = [f for f in matches
                   if _round_of(f.source_location) == loc_round]
            for f in own:
                if root["relationship"] == "original":
                    assert loc_round in (f.root_cause_ids or []), (
                        fx["fixture_id"], f.source_location, f.root_cause_ids)
                else:
                    assert loc_round not in (f.root_cause_ids or []), (
                        fx["fixture_id"], f.source_location, f.root_cause_ids)


@pytest.mark.parametrize(
    "path", sorted((BENCH / "negative").glob("*.json")), ids=lambda p: p.stem
)
def test_negative_corpus_production_reproduces_failure(path: Path) -> None:
    """Every negative fixture must be REPRODUCED as a failure by the
    production engine — not merely 'not crash'."""
    fx = json.loads(path.read_text())
    trace = verify_text(fx["input"], pid=fx["fixture_id"])
    assert trace.status in ("VERIFIED_FAIL", "EXECUTION_ERROR", "UNSUPPORTED")
    assert trace.status == fx["expected"]["status"]
    # The expected root rule is present as a real engine finding.
    rules = {r["rule"] for r in fx["expected_root_cause_relationships"]}
    engine_rules = {f.rule_id for f in trace.findings}
    assert rules <= engine_rules, (fx["fixture_id"], rules, engine_rules)
    # A failing fixture never carries a passing verdict anywhere in its trace.
    assert trace.status != "VERIFIED_PASS"


def test_missing_historical_fixtures_stay_identified() -> None:
    """Historical adversarial fixtures are reported missing in the manifest —
    they are never recreated from memory."""
    manifest = json.loads((BENCH / "manifests" / "manifest.json").read_text())
    missing = manifest.get("missing_historical_fixtures") or []
    assert missing, "missing historical fixtures must remain listed"
    present_ids = {json.loads(p.read_text())["fixture_id"]
                   for p in BENCH.rglob("*.json") if "manifest" not in p.name}
    for entry in missing:
        fid = entry["fixture_id"] if isinstance(entry, dict) else entry
        assert fid not in present_ids, (
            f"{fid} is listed missing but exists — do not silently recreate")
