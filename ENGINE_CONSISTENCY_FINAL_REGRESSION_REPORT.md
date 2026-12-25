# Engine Consistency — Final Regression Report

**Report type:** repository-corpus consistency measurement (NOT benchmark accuracy)
**Corpus:** `patterns`, `examples`, `learning_pairs`
**Commit:** unknown (local measurement on working tree)
**Generated:** 2026-12-11
**Baseline:** `ENGINE_CONSISTENCY_BASELINE.json` (7 divergences, all `UNREVIEWED` — automated analysis only)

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
| New divergences (unreviewed → gate fails) | **0** |
| Resolved divergences (improvements) | **0** |
| Regressions (clean→divergent or engine now failing) | **0** |
| Status changes (direction changes; gate fails) | **0** |
| Unreviewed active divergences | **7** |
| Corpus root errors (missing/inaccessible) | **0** |
| Empty corpus | **False** |
| Corpus size reduced vs baseline (`corpus_size: 57`) | **False** |
| Baseline patterns missing from corpus | **0** |
| Baseline structurally valid | yes |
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

This asymmetry is intentional and documented. It is the reason the 7 divergences are
policy-dependent, not absolute.

---

## Finding comparison (P2 — one-to-one, with counts)

Each pattern's comparison now reports one-to-one matched/unmatched counts rather than a single
boolean. A single finding can never match multiple findings from the other engine; a partial
correspondence is explicitly **not** reported as a complete match (`complete_match=False`).

Example (per-pattern JSON `finding_comparison`):
```json
{
  "total_legacy": 2, "total_canonical": 2,
  "matched_findings": 1, "unmatched_legacy": 1, "unmatched_canonical": 1,
  "complete_match": false
}
```

## Known divergences (documented in baseline — gate FAILS until human review)

| Path | Class | Legacy findings | Canonical findings |
|------|-------|-----------------|--------------------|
| `patterns/duck_v1_as_received.txt` | CANONICAL_ONLY | — | `ERROR UNWORKED_INPUT` "Pattern 2: Round 4" (0→6) |
| `patterns/duck_v2_validated.txt` | CANONICAL_ONLY | — | `ERROR UNWORKED_INPUT` "Pattern 2: Round 4" (0→6) |
| `patterns/willow_bunny_lovey_v1_original.txt` | CANONICAL_ONLY | — | `ERROR OVERCONSUMPTION` R4 (12→18); `ERROR STATED_COUNT_MISMATCH` P2R4 (12→9); `ERROR OVERCONSUMPTION` P2R9 (9→12) |
| `learning_pairs/08_repeat_fit/wrong.txt` | CANONICAL_ONLY | — | `ERROR UNWORKED_INPUT` Round 2 (0→2) |
| `patterns/hamish_v1_as_received.txt` | LEGACY_ONLY | `WARNING LARGE_INCREASE_REVIEW` Line 110 (8→60) | — |
| `patterns/hamish_v2_validated.txt` | LEGACY_ONLY | `WARNING LARGE_INCREASE_REVIEW` Line 110 (8→60) | — |
| `examples/ns16_mini_stocking.txt` | LEGACY_ONLY | `ERROR REPEAT_OVERCONSUMPTION` L9 (3→5); L13 (2→3) | — (only derivative WARNING) |

All 7 are **`UNREVIEWED`** (automated analysis only, `human_adjudicated: false`). The remaining 50
files are agreements (12 both-flag, 38 both-clear). `fire_goat_2027.txt` and `03_flat_row/wrong.txt`
are **not** divergences — both engines flag them with different rule ids/specifics (classified
`AGREEMENT_BOTH_FLAG`, demonstrating finding-level one-to-one comparison).

---

## Corpus protection (P0 — verified)

- Every configured corpus root (`patterns`, `examples`, `learning_pairs`) exists and is readable:
  `corpus_errors = []`.
- Corpus size (57) equals the baseline's `corpus_size: 57` → `corpus_size_reduced = False`.
- No baseline pattern is missing from the corpus → `missing_baseline_patterns = []`.
- An empty corpus would fail the gate unless `--allow-empty-corpus` is set (diagnostic-only).

## Reproducibility

Running the harness twice on the same working tree yields byte-identical `classifications` and
time-stripped `per_pattern` structures (verified by `test_reproducible_output`). Paths in
`per_pattern` and the baseline are repository-relative.

---

## Gate semantics (final)

The gate fails (non-zero exit) when **any** of the following hold:
- `corpus_errors` — a configured corpus root is missing or inaccessible.
- `empty_corpus` — no pattern files found (unless `--allow-empty-corpus` is given).
- `corpus_size_reduced` — the live corpus is smaller than the baseline `corpus_size`.
- `missing_baseline_patterns` — a baseline entry's path is absent from the live corpus (never
  silently dropped from regression monitoring).
- `missing_baseline` — no baseline present (does **not** silently disable the gate).
- `baseline_validation.errors` — duplicate paths, unknown classification, missing explanation,
  invalid review state, or approved-without-human.
- `unreviewed_baseline_entries` — a divergence is `UNREVIEWED` (automated analysis only).
- `new_divergences` — a divergence absent from the baseline.
- `regressions` — clean→divergent, new engine error, or a direction change
  (`LEGACY_ONLY` ↔ `CANONICAL_ONLY`).
- `engine_execution_failures` — any engine `ERROR`/`TIMEOUT`.

A divergence present with `review_state` in {`HUMAN_APPROVED`, `APPROVED_WITH_NOTE`} (a real human
reviewer identity + written justification) and unchanged classification is **not** a failure.

---

## How to reproduce

```bash
python tools/engine_consistency.py --json            # JSON report
python tools/engine_consistency.py                   # Markdown report
python tools/engine_consistency.py --allow-empty-corpus   # diagnostic empty-corpus pass
python -m pytest tests/validation/test_engine_consistency_corpus.py -q   # 74 passed
```

Expected: corpus=57, agreement=87.72%, new_divergences=[], regressions=[], status_changes=[],
corpus_errors=[], corpus_size_reduced=False, missing_baseline_patterns=[], unreviewed_active=7;
targeted tests **74 passed**.

## Coverage note (platforms)

Tests were executed on **Linux** (CPython 3.13). No Windows CI runner was available, so the
Windows-compatible `spawn` multiprocessing path was validated by forcing the spawn context on Linux
(`test_timeout_terminates_under_spawn_method`, `test_isolated_engine_success_under_spawn`). This
exercises the identical serialization and process-lifecycle code Windows uses.
