"""Benchmark integrity: independent recalculation of every fixture (spec §13).

This module contains a SECOND, independent implementation of the benchmark DSL
subset — written from crochet arithmetic first principles. It imports NOTHING
from ``crochet_checker`` (no production parser, no production engine, no
reference verifier). Every arithmetic fixture's expected values must be
reproduced by this calculator before the corpus is accepted.

Independence rule: expected answers are hand-authored on paper (see
``hand_derivation`` inside each fixture and ``benchmarks/manifests/SCHEMA.md``);
this calculator re-derives them mechanically so a transcription error or an
engine-derived expectation cannot slip through.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
BENCH = REPO / "benchmarks"


# ---------------------------------------------------------------------------
# Independent tokenizer / parser (benchmark DSL subset only)
# ---------------------------------------------------------------------------

class IndParseError(Exception):
    """Malformed input in the independent calculator."""


_TOKEN_RE = re.compile(r"\d+|[(),*]|[^\s(),*]+")
_HEADER_RE = re.compile(r"^R(\d+)(?:\s+end=(\d+))?\s*:\s*(.*)$")


def _tokenize(text: str) -> list[str]:
    return _TOKEN_RE.findall(text)


class _Parser:
    def __init__(self, tokens: list[str]):
        self.toks = tokens
        self.pos = 0

    def peek(self) -> str | None:
        return self.toks[self.pos] if self.pos < len(self.toks) else None

    def next(self) -> str:
        tok = self.peek()
        if tok is None:
            raise IndParseError("unexpected end of input")
        self.pos += 1
        return tok

    def parse_seq(self, in_group: bool) -> list:
        items: list = []
        while True:
            tok = self.peek()
            if tok is None:
                if in_group:
                    raise IndParseError("unmatched '('")
                return items
            if tok == ")":
                if in_group:
                    return items
                raise IndParseError("unmatched ')'")
            if tok == ",":
                self.next()
                continue
            if tok == "*":
                raise IndParseError("stray '*'")
            items.append(self.parse_item())

    def parse_item(self):
        tok = self.next()
        if tok == "(":
            group = self.parse_seq(in_group=True)
            if self.peek() != ")":
                raise IndParseError("unmatched '('")
            self.next()
            return self._maybe_repeat(("group", group))
        if tok == ")":
            raise IndParseError("unmatched ')'")
        if tok == "*" or tok.isdigit():
            raise IndParseError(f"unexpected token {tok!r}")
        nums: list[int] = []
        while self.peek() is not None and self.peek().isdigit():
            nums.append(int(self.next()))
        return self._maybe_repeat(("op", tok, nums))

    def _maybe_repeat(self, node):
        if self.peek() == "*":
            self.next()
            n_tok = self.peek()
            if n_tok is None or not n_tok.isdigit():
                raise IndParseError("repeat '*' requires a count")
            self.next()
            return ("rep", node, int(n_tok))
        return node


def _expand(node) -> list[tuple[str, tuple[int, ...]]]:
    """Fully expand repeats into a flat operation list."""
    kind = node[0]
    if kind == "op":
        return [(node[1], tuple(node[2]))]
    if kind == "group":
        out: list[tuple[str, tuple[int, ...]]] = []
        for child in node[1]:
            out.extend(_expand(child))
        return out
    if kind == "rep":
        out = []
        for _ in range(node[2]):
            out.extend(_expand(node[1]))
        return out
    raise IndParseError(f"unknown node {kind!r}")


# ---------------------------------------------------------------------------
# Independent arithmetic semantics
# ---------------------------------------------------------------------------

def _semantics(op: str, nums: tuple[int, ...]) -> tuple[int, int]:
    """(consume, produce) for one expanded operation — hand-derived table."""
    if op == "mr":
        if not nums:
            raise IndParseError("'mr' requires a stitch count")
        return 0, nums[0]
    if op == "sc":
        return 1, 1
    if op == "inc":
        return 1, 2
    if op == "dec":
        return 2, 1
    if op == "multi_into":
        if not nums:
            raise IndParseError("'multi_into' requires a stitch count")
        return 1, nums[0]
    if op == "ch":
        return 0, nums[0] if nums else 1
    raise IndParseError(f"unsupported operation {op!r}")


# ---------------------------------------------------------------------------
# Independent pattern execution
# ---------------------------------------------------------------------------

def independent_verify(text: str) -> dict:
    """Run the independent calculator. Returns a result dict:

    ``status``, ``ending_count``, ``per_round_endings``,
    ``operation_trace`` (rid/start/ending/consume_total),
    ``consumption``, ``production``, ``root_causes``.
    """
    rounds: list[dict] = []
    roots: list[dict] = []
    available = 0
    total_consume = 0
    status = "VERIFIED_PASS"

    for line_no, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        m = _HEADER_RE.match(line)
        if not m:
            # Malformed header: EXECUTION_ERROR per SCHEMA — prior rounds keep
            # their computed values, this line contributes 0, execution stops.
            status = "EXECUTION_ERROR"
            rounds.append({"rid": f"line{line_no}", "start": available,
                           "ending": 0, "consume_total": 0})
            roots.append({"location": f"line{line_no}", "rule": "parse",
                          "relationship": "original",
                          "evidence": f"malformed round header: {line!r}"})
            break
        rid = f"R{m.group(1)}"
        declared = int(m.group(2)) if m.group(2) else None
        body = m.group(3)

        try:
            items = _Parser(_tokenize(body)).parse_seq(in_group=False)
            steps: list[tuple[str, tuple[int, ...]]] = []
            for item in items:
                steps.extend(_expand(item))
        except IndParseError as exc:
            status = "EXECUTION_ERROR"
            rounds.append({"rid": rid, "start": available, "ending": 0,
                           "consume_total": 0})
            roots.append({"location": rid, "rule": "parse",
                          "relationship": "original",
                          "evidence": f"{exc} in {line!r}"})
            break

        start = available
        consumed = 0
        produced = 0
        round_failed = False
        for name, nums in steps:
            try:
                need, make = _semantics(name, nums)
            except IndParseError as exc:
                status = "UNSUPPORTED"
                roots.append({"location": rid, "rule": "A9-unsupported",
                              "relationship": "original", "evidence": str(exc)})
                round_failed = True
                break
            if need > available - consumed:
                # Input shortfall: stop at the first impossible operation.
                status = "VERIFIED_FAIL"
                roots.append({
                    "location": rid, "rule": "A1-conservation",
                    "relationship": "original",
                    "evidence": (
                        f"{name} requires {need} input stitch(es); only "
                        f"{available - consumed} available"),
                })
                round_failed = True
                break
            consumed += need
            produced += make

        if declared is not None and declared != produced:
            status = "VERIFIED_FAIL"
            roots.append({
                "location": rid, "rule": "A6-declared",
                "relationship": "original",
                "evidence": (f"declared end={declared} but actual production "
                             f"is {produced}"),
            })
            round_failed = True

        rounds.append({"rid": rid, "start": start, "ending": produced,
                       "consume_total": consumed})
        total_consume += consumed
        available = produced  # A7: downstream uses the ACTUAL count
        del round_failed

    endings = [r["ending"] for r in rounds]
    if status == "EXECUTION_ERROR":
        # Nothing executed: consumption/production are zeroed; per-round values
        # follow the SCHEMA convention (prior rounds + failed round 0).
        return {
            "status": status,
            "ending_count": 0,
            "per_round_endings": endings,
            "operation_trace": rounds,
            "consumption": 0,
            "production": 0,
            "root_causes": roots,
        }
    return {
        "status": status,
        "ending_count": endings[-1] if endings else 0,
        "per_round_endings": endings,
        "operation_trace": rounds,
        "consumption": total_consume,
        "production": endings[-1] if endings else 0,
        "root_causes": roots,
    }


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

def _arithmetic_fixtures() -> list[Path]:
    return sorted(
        list((BENCH / "positive").glob("*.json"))
        + list((BENCH / "negative").glob("*.json"))
    )


@pytest.mark.parametrize(
    "path", _arithmetic_fixtures(), ids=lambda p: p.stem
)
def test_independent_recalculation_matches_fixture(path: Path) -> None:
    fx = json.loads(path.read_text())
    result = independent_verify(fx["input"])

    # 1. Input hash is correct.
    expected_hash = "sha256:" + hashlib.sha256(fx["input"].encode()).hexdigest()
    assert fx["input_hash"] == expected_hash

    # 2. Independent trace == fixture's expected_operation_trace.
    assert result["operation_trace"] == fx["expected_operation_trace"], (
        f"{fx['fixture_id']}: trace mismatch\n"
        f"  independent={result['operation_trace']}\n"
        f"  fixture    ={fx['expected_operation_trace']}"
    )

    # 3. Totals.
    assert result["consumption"] == fx["expected_consumption"]
    assert result["production"] == fx["expected_production"]

    # 4. Status block.
    assert result["status"] == fx["expected"]["status"]
    assert result["ending_count"] == fx["expected"]["ending_count"]
    assert result["per_round_endings"] == fx["expected"]["per_round_endings"]

    # 5. Root-cause relationships (location + rule + relationship).
    def key(r):
        return (r["location"], r["rule"], r["relationship"])

    assert sorted(map(key, result["root_causes"])) == sorted(
        map(key, fx["expected_root_cause_relationships"])
    ), (
        f"{fx['fixture_id']}: root causes mismatch\n"
        f"  independent={result['root_causes']}\n"
        f"  fixture    ={fx['expected_root_cause_relationships']}"
    )

    # 6. The on-paper hand derivation must agree with the trace it documents.
    derivation = fx.get("hand_derivation")
    assert derivation, f"{fx['fixture_id']}: missing hand_derivation"
    by_rid = {r["rid"]: r for r in fx["expected_operation_trace"]}
    for rnd in derivation["rounds"]:
        trace_r = by_rid[rnd["rid"]]
        assert rnd["available"] == trace_r["start"]
        assert rnd["consumed"] == trace_r["consume_total"]
        assert rnd["produced"] == trace_r["ending"]
        assert rnd["ending"] == trace_r["ending"]


def test_independent_calculator_rejects_malformed() -> None:
    result = independent_verify("R1: mr 6\nR2: (sc, inc *3")
    assert result["status"] == "EXECUTION_ERROR"
    assert result["ending_count"] == 0
    assert result["root_causes"][0]["rule"] == "parse"


def test_independent_calculator_detects_shortfall() -> None:
    # Hand math: 6 available, dec*4 needs 8 -> fail; 3 decs complete -> ending 3.
    result = independent_verify("R1: mr 6\nR2: dec*4")
    assert result["status"] == "VERIFIED_FAIL"
    assert result["per_round_endings"] == [6, 3]
    assert result["consumption"] == 6
    assert result["production"] == 3
    assert result["root_causes"] == [{
        "location": "R2", "rule": "A1-conservation",
        "relationship": "original",
        "evidence": "dec requires 2 input stitch(es); only 0 available",
    }]


def test_independent_calculator_nested_repeat_math() -> None:
    # ((sc,inc)*2, sc)*2 from 10: per outer = (c5,p7); total (c10,p14).
    result = independent_verify("R1: mr 10\nR2: ((sc,inc)*2, sc)*2")
    assert result["status"] == "VERIFIED_PASS"
    assert result["per_round_endings"] == [10, 14]
    assert result["consumption"] == 10


def test_manifest_hashes_match_files() -> None:
    manifest = json.loads((BENCH / "manifests" / "manifest.json").read_text())
    on_disk = {
        json.loads(p.read_text())["fixture_id"]: p
        for p in BENCH.rglob("*.json")
        if "manifest" not in p.name
    }
    assert manifest["fixture_count"] == len(on_disk)
    for entry in manifest["fixtures"]:
        path = on_disk[entry["fixture_id"]]
        raw = path.read_bytes()
        data = json.loads(raw)
        assert entry["file_sha256"] == hashlib.sha256(raw).hexdigest(), (
            f"{entry['fixture_id']}: stale file_sha256 in manifest"
        )
        assert entry["input_sha256"] == hashlib.sha256(
            data["input"].encode()
        ).hexdigest()
        assert data["input_hash"] == "sha256:" + hashlib.sha256(
            data["input"].encode()
        ).hexdigest()


def test_corpus_not_accepted_without_integrity() -> None:
    """Every arithmetic fixture must pass independent recalculation."""
    failures = []
    for path in _arithmetic_fixtures():
        fx = json.loads(path.read_text())
        result = independent_verify(fx["input"])
        if result["status"] != fx["expected"]["status"]:
            failures.append(fx["fixture_id"])
        if result["per_round_endings"] != fx["expected"]["per_round_endings"]:
            failures.append(fx["fixture_id"])
    assert not failures, f"fixtures failing independent recalculation: {failures}"
