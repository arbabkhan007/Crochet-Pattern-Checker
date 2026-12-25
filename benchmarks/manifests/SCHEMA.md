# Benchmark Fixture Schema & Derivation Rules

**Rule: every expected value in this corpus is hand-derived from crochet
arithmetic on paper. The production engine is never used to generate or
"confirm" expected answers.** An independent calculator
(`tests/adversarial/test_benchmark_integrity.py`) re-derives every value from
first principles and must reproduce each fixture before the corpus is accepted.

## Per-round trace (`expected_operation_trace[]`)

| Field | Meaning |
|---|---|
| `rid` | Round identifier (`R1`, `R2`, …) |
| `start` | Actual input stitches available at round start (= previous round's `ending`, 0 for the first round) |
| `ending` | Actual output stitches the round produces. On a failed round this is the **partial** production of the operations that completed before the failing operation |
| `consume_total` | Actual input stitches consumed by **completed** operations in the round |

## Pattern totals

| Field | Meaning |
|---|---|
| `expected_consumption` | Σ `consume_total` over all rounds (actual, not nominal) |
| `expected_production` | Final `ending` — the output count of the last attempted round |
| `expected.status` | `VERIFIED_PASS` / `VERIFIED_FAIL` / `EXECUTION_ERROR`, derived by hand |
| `expected.ending_count` | Same as final `ending` |
| `expected.per_round_endings` | `ending` of each round in order. For `EXECUTION_ERROR` caused by a malformed line: rounds parsed before the failure keep their computed value, the malformed round contributes `0`, later rounds are not listed |

## Operation semantics used for hand derivation

| Operation | Consumes | Produces |
|---|---:|---:|
| `mr N` | 0 existing stitches | N (foundation ring) |
| `sc` | 1 | 1 |
| `inc` | 1 | 2 |
| `dec` | 2 | 1 |
| `multi_into N` | 1 | N |
| `(a, b) *k` | k × (a+b consumed) | k × (a+b produced) |

## Status derivation (by hand)

1. Any line that fails to parse → `EXECUTION_ERROR` (nothing is executed).
2. Any round whose declared end (`end=N`) ≠ actual `ending` → `VERIFIED_FAIL`
   (axiom A6). Downstream rounds start from the **actual count (A7)**.
3. Any round whose operations require more input than available →
   `VERIFIED_FAIL` (axiom A1). Execution stops at the first impossible
   operation; completed operations keep their production.
4. Otherwise → `VERIFIED_PASS`.

## Root-cause relationships (`expected_root_cause_relationships[]`)

```json
{"location": "R2", "rule": "A1-conservation",
 "relationship": "original" | "propagated",
 "evidence": "hand-derived reason"}
```

Rule ids align with the engine's vocabulary: `A1-conservation` (input
shortfall), `A5-round-closure`, `A6-declared` (declared ≠ actual), `parse`
(malformed input). `relationship` is `original` when the defect originates at
`location`; `propagated` when the consequence is downstream of a different
original root cause. A downstream round that correctly uses the *actual* count
and still fails for its own arithmetic reasons carries its **own original**
root cause — it is not propagation.

## Hashes

- `input_hash` (inside fixture) = `sha256:` + sha256 of the `input` string.
- Manifest `file_sha256` / `input_sha256` are recomputed over the fixture
  files; `tests/adversarial/test_benchmark_integrity.py` verifies both.

## What the corpus gate compares

`verification/corpus.py::_compare` diffs `expected.status`,
`expected.ending_count`, `expected.per_round_endings` (and deeper dims when
present) against the production engine and against the independent reference
verifier. The round-level trace, totals and root causes are verified by the
integrity test's independent calculator — not by the engine.

## Hand derivation (`hand_derivation.rounds[]`)

Each round of the on-paper derivation records the spec §6 quantities:

```json
{"rid": "R1", "available": 0, "consumed": 0, "produced": 8,
 "remaining_input_after": 0, "available_for_next_round": 8,
 "ending": 8, "declared": null, "note": "mr 8 creates 8 stitches from nothing"}
```

- `available` — input stitches present when the round starts.
- `consumed` — input stitches actually consumed by the round's operations.
- `produced` — output stitches the round produces (partial production when a
  shortfall stops execution).
- `remaining_input_after` = `available - consumed` (spec §6
  `remaining_input_after = remaining_input_before - consumed_input`). For a
  foundation `mr` row this is **0** — the magic ring creates stitches from
  nothing and consumes no input; it is NOT the produced count.
- `available_for_next_round` = `produced` — the output the next round will
  consume (spec §7 downstream hand-off).
- `ending` — the round's closing count (`produced`).
- `declared` — the round's declared `end=` value, when present.

These fields are hand-authored and independently re-checked by
`tests/adversarial/test_benchmark_integrity.py` (derivation vs trace) and by
`tests/adversarial/test_benchmark_production_coverage.py` (production engine
reproduces every fixture dimension).
