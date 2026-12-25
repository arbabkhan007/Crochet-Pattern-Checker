# Dual-Engine Consistency — Migration Plan

**Goal:** Eventually route production validation through **one** authoritative stitch-count
engine, eliminating the legacy/canonical split. **Hard constraint:** no production verdict may
change without green regression evidence, and the engines are not "unified" until production
validation paths actually use one implementation. The harness (`engine_consistency.py`,
`ENGINE_CONSISTENCY_BASELINE.json`) is the guardrail for every step below.

---

## Current state (verified)

Two engines run in production-adjacent paths:

- **Legacy** `validation/validator.py::validate_pattern` → `ValidationReport` with structured
  `findings: list[FindingRecord]` (`rule_id`/`severity`/`expected`/`actual`/`location`).
- **Canonical** `validation/text_counts.py::validate_stitch_counts_text` → `StitchCountReport`
  with `findings: list[ValidationFinding]` (`rule_id`/`severity`/`expected`/`actual`/`location`/
  `root_error_id`/`evidence_type`).

Consistency (corpus of 57): **87.72%**; 7 reviewed divergences; 0 engine errors.

All 7 known divergences are currently recorded as **UNREVIEWED** in
`ENGINE_CONSISTENCY_BASELINE.json` — documented by automated analysis only
(`human_adjudicated: false`), not human-approved. The release gate therefore fails until a
named human reviewer promotes each one. This is the correct, honest state and must not be
represented as human sign-off.

### Coverage gaps (from structured findings)
| Direction | Missing capability | Concrete case |
|-----------|--------------------|---------------|
| Legacy → Canonical | `REPEAT_OVERCONSUMPTION` at **joined BLO-cuff rounds** | `examples/ns16_mini_stocking.txt` (L9 3→5, L13 2→3) — legacy asserts; canonical emits only derivative WARNING |
| Canonical → Legacy | `UNWORKED_INPUT` for multi-piece rounds that start without consuming prior output | `duck_v1/v2` Piece 2 R4, `08_repeat_fit` |
| Canonical → Legacy | Specific `OVERCONSUMPTION` / `STATED_COUNT_MISMATCH` with proven expected/actual | `willow` original (3 errors) |
| Canonical → Legacy | `LARGE_INCREASE_REVIEW` review heuristic (likely legitimate shaping) | `hamish_v1/v2` L110 (8→60) |

### Construction types needing deterministic support before any delegation
- Short rows / partial rows
- Heel flaps (turned rows)
- Increases/decreases & general shaping
- Repeats (`*N times`) inside joined rounds
- Context-dependent ops (BLO/FLO, joined rounds) ← **root cause of the `ns16` gap**

### Tests depending on legacy behavior (must migrate together)
`tests/validation/test_validator.py`, `test_stitch_counts.py`, `test_leviathan_counts.py`,
`test_execution_engine.py`, `test_count_assessment.py`, `tests/visualization/test_visualization.py`.
None pin a verdict on the 7 divergent patterns, so closing one gap won't break a divergent-case
test — but the broad `test_validator.py` contract will, and must be carried forward.

---

## Phase 0 — Guardrail (DONE)
Harness + reviewed baseline + 32-test targeted suite + this plan. Every subsequent phase is
verified by re-running the harness and confirming zero new divergences / zero regressions, plus
the existing validation suite.

## Phase 1 — Close the `ns16` canonical gap (highest value, removes the only false-positive-looking legacy behavior)
1. Add deterministic handling of **joined BLO-cuff repeats** to canonical
   (`text_counts.py` / `count_assessment.py`): track per-piece previous-round carry across the
   joined boundary instead of emitting `UNRESOLVED_COUNT`.
2. Re-run harness. Expected: `ns16` moves from `LEGACY_ONLY` to either `AGREEMENT_BOTH_FLAG`
   (if canonical now emits the same `REPEAT_OVERCONSUMPTION`) or `CANONICAL_ONLY` (if canonical's
   more conservative verdict is the correct one).
3. **Decision rule:** if canonical's verdict differs, treat legacy's `3→5 / 2→3` as the evidence.
   If canonical can *prove* the overconsumption, both flag (agreement). If canonical proves it
   *cannot* prove it, canonical-only is correct and legacy is a false positive → update baseline
   `ns16` to `CANONICAL_ONLY` with explanation, mark `review_status` accordingly. This is a
   **removed divergence = improvement**, not a failure.
4. Migrate `test_validator.py` ns16-shaped assertions if any.

## Phase 2 — Canonical `LARGE_INCREASE_REVIEW` heuristic
Re-express the legacy review signal in canonical terms (a `REVIEW`-severity
`CPC.STITCH.LARGE_INCREASE_REVIEW` emitted only when the jump is *not* plausibly shaped per
Phase-1 construction awareness). Re-run harness; reconcile `hamish_v1/v2`.

## Phase 3 — Canonical `UNWORKED_INPUT` parity already exceeds legacy
Canonical already detects unworked input legacy misses (`duck`, `08_repeat_fit`). No legacy
change needed; keep as `CANONICAL_ONLY` until Phase 5.

## Phase 4 — Willow/original correctness
Canonical already wins on `willow` original. Keep as `CANONICAL_ONLY`. (The *fixed* v2 pattern is
not in this corpus; if added, it should reach `AGREEMENT_BOTH_CLEAR`.)

## Phase 5 — Production delegation (the actual unification)
1. Only after Phases 1–4 yield a baseline with **all 7 divergences either resolved to agreement
   or explicitly accepted as canonical-correct** (LEGACY_ONLY entries removed because legacy was
   proven wrong), introduce a *feature-flagged* delegation: `validate_pattern` may call canonical
   and translate its `ValidationFinding`s into the legacy `FindingRecord` shape, preserving
   `rule_id`/`severity`/`expected`/`actual`/`location`.
2. Keep legacy as the fallback path until the flag is on by default in CI.
3. Flip the flag only when: targeted suite green, validation suite green, and harness shows
   **0 new divergences and 0 regressions** against the updated baseline.
4. Remove legacy only after a stabilization window with the flag on and no production incidents.

---

## What is explicitly NOT done here
- Engines are **not** unified in this deliverable. Production verdicts are unchanged; both engines
  still run. Claiming "unified" would be false per the standing constraint, because production
  validation uses the legacy path.
- No legacy functionality was deleted. The `ns16` legacy behavior is documented as a likely false
  positive but is retained until canonical deterministically supersedes it (Phase 1).

## Success criteria for "unified"
1. `validate_pattern` (or its callers) route through one implementation.
2. Harness baseline has 0 `LEGACY_ONLY`/`CANONICAL_ONLY` entries awaiting reconciliation (all
   reviewed and either agreed or accepted).
3. Targeted + validation test suites green; harness reports 0 new divergences, 0 regressions.
4. Documentation states the single authoritative engine and removes the dual-run description.
