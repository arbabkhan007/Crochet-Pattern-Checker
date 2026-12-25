# Engine Consistency Regression Report

**Report type:** repository-corpus consistency measurement (NOT benchmark accuracy)
**Corpus:** `patterns`, `examples`, `learning_pairs`
**Commit:** unknown (local measurement on working tree)
**Generated:** 2026-12-11
**Baseline:** `ENGINE_CONSISTENCY_BASELINE.json` (7 documented divergences, all `UNREVIEWED` — automated analysis only)

---

## Headline numbers

| Metric | Value |
|--------|-------|
| Corpus size | 57 |
| Successful comparisons | 50 |
| Failed comparisons (engine error/timeout) | 0 |
| Agreement % | **87.72%** |
| `AGREEMENT_BOTH_FLAG` | 12 |
| `AGREEMENT_BOTH_CLEAR` | 38 |
| `LEGACY_ONLY` | 3 |
| `CANONICAL_ONLY` | 4 |
| `LEGACY_ERROR` / `CANONICAL_ERROR` / `BOTH_ERROR` | 0 / 0 / 0 |
| **New divergences** (unreviewed → gate fails) | **0** |
| **Resolved divergences** (improvements) | **0** |
| **Regressions** (clean→divergent or engine now failing) | **0** |
| **Status changes** (direction changes; gate fails) | **0** |
| **Unreviewed active divergences** | **7** |
| **Baseline structurally valid** | yes |
| **Release gate** | **FAIL (by design — 7 divergences are UNREVIEWED)** |

> **Disclaimer:** These are repository-corpus stitch-count *consistency* measurements
> between the legacy and canonical engines. They are **NOT** precision, recall, F1, or
> benchmark accuracy. The adversarial benchmark patterns (Abyssal / Chrono-Titan / Perfect
> Deception) are not in this repository and were not measured. The 87.72% figure measures how
> often the two engines agree on *detection* under the stated detection policy, not whether
> either engine is correct.

---

## Detection policy (this run)

- **Legacy**: structured `CPC.STITCH.*` findings at any severity, including `WARNING`-level
  review findings (`LARGE_INCREASE_REVIEW`), counted as primary.
- **Canonical**: structured `CPC.STITCH.*` findings at severity `ERROR` / `CRITICAL` / `REVIEW`
  only; derivative `WARNING` (`SEQUENCE_BLOCKED`, `UNRESOLVED_COUNT`) excluded.

This asymmetry is intentional and documented in `tools/engine_consistency.py`. It is the reason
the 7 divergences are policy-dependent, not absolute.

---

## Known divergences (all documented in baseline — gate FAILS until human review)

| Path | Class | Legacy findings | Canonical findings |
|------|-------|-----------------|--------------------|
| `patterns/duck_v1_as_received.txt` | CANONICAL_ONLY | — | `ERROR UNWORKED_INPUT` "Pattern 2: Round 4" (0→6) |
| `patterns/duck_v2_validated.txt` | CANONICAL_ONLY | — | `ERROR UNWORKED_INPUT` "Pattern 2: Round 4" (0→6) |
| `patterns/willow_bunny_lovey_v1_original.txt` | CANONICAL_ONLY | — | `ERROR OVERCONSUMPTION` R4 (12→18); `ERROR STATED_COUNT_MISMATCH` P2R4 (12→9); `ERROR OVERCONSUMPTION` P2R9 (9→12) |
| `learning_pairs/08_repeat_fit/wrong.txt` | CANONICAL_ONLY | — | `ERROR UNWORKED_INPUT` Round 2 (0→2) |
| `patterns/hamish_v1_as_received.txt` | LEGACY_ONLY | `WARNING LARGE_INCREASE_REVIEW` Line 110 (8→60) | — |
| `patterns/hamish_v2_validated.txt` | LEGACY_ONLY | `WARNING LARGE_INCREASE_REVIEW` Line 110 (8→60) | — |
| `examples/ns16_mini_stocking.txt` | LEGACY_ONLY | `ERROR REPEAT_OVERCONSUMPTION` L9 (3→5); L13 (2→3) | — (only derivative WARNING) |

The remaining 50 files are agreements (12 both flag, 38 both clear). `fire_goat_2027.txt`
and `03_flat_row/wrong.txt` are **not** divergences — both engines flag them, with different
rule ids / specifics (classified `AGREEMENT_BOTH_FLAG`, demonstrating finding-level comparison).

---

## Reproducibility

Running the harness twice on the same working tree yields byte-identical `classifications` and
`per_pattern` structures (verified by `test_reproducible_output`). Paths in `per_pattern` and in
the baseline are repository-relative and contain no machine-specific absolute components.

---

## How to reproduce

```bash
python tools/engine_consistency.py --json            # JSON report
python tools/engine_consistency.py                   # Markdown report
python tools/engine_consistency.py --baseline ENGINE_CONSISTENCY_BASELINE.json
python -m pytest tests/validation/test_engine_consistency_corpus.py -q
```

Expected: corpus=57, agreement=87.72%, new_divergences=[], regressions=[], status_changes=[],
unreviewed_active=7; targeted tests 58 passed.
targeted tests **58 passed**.

---

## Gate semantics

- A divergence present in the baseline with `review_state` in {`HUMAN_APPROVED`, `APPROVED_WITH_NOTE`}
  (a real human reviewer identity + written justification) and unchanged classification is **not** a failure.
- A divergence present with `review_state = UNREVIEWED` (automated analysis only) is an **unreviewed
  active divergence** → the gate **fails** until a human promotes it. This is by design: automated
  analysis must never be presented as human approval.
- A divergence **absent** from the baseline is **new** → gate fails until reviewed and added to the
  baseline with an explanation.
- A direction change (`LEGACY_ONLY` ↔ `CANONICAL_ONLY`) is a **regression** (also reported as a
  `status_change`) → gate fails until reviewed.
- A baseline entry whose path now classifies as an agreement is **resolved** (improvement), never
  a failure.
- A previously-clean file now diverging, or either engine now erroring, is a **regression**.
- A **missing** or **structurally invalid** baseline (duplicate paths, unknown classification, missing
  explanation, invalid review state, approved-without-human) → gate fails. A missing baseline does
  **not** silently disable the gate.
- The command returns a **non-zero exit code** whenever any of the above holds.
