# Dual-Engine Consistency Harness — Audit & Strengthening Report

**Scope:** Audit Problem 1 (P0), "Strengthen the Dual-Engine Consistency Harness."
**Repository:** `arbabkhan007/Crochet-Pattern-Checker`
**Corpus measured:** 57 real pattern `*.txt` files under `patterns/`, `examples/`, `learning_pairs/`
**Measurement type:** Repository-corpus **consistency** between the legacy and canonical
stitch-count engines. This is **NOT** precision, recall, F1, or benchmark accuracy. The
adversarial benchmark patterns (Abyssal / Chrono-Titan / Perfect Deception) are not in this
repository and were not measured.

**Verdict (see final section): PARTIALLY CORRECTED — READY FOR REVIEW of the harness after the final hardening pass (P0 genuine timeouts, P1 auditable review states + closed status-change loophole + accurate finding comparison, P2 preserved findings + strengthened CI gate). Engines remain deliberately un-unified.**

---

## 1. What was wrong with v1

The original harness (`/home/user/engine_consistency.patch`, 9,212 B) met none of the
nine requirements in spirit:

1. **Silent failure suppression.** `compare_one()` wrapped both engine calls in a broad
   `try/except` that returned `False` on any exception. A crashed or timed-out engine was
   therefore counted as "did not detect," which could be silently averaged into an
   agreement percentage. A failure masqueraded as a clean comparison.
2. **Boolean detection only.** Detection was `bool(findings)`. There was no notion of
   *structured* findings: rule id, severity, category, expected vs actual, location, or
   root-cause relationship. Two engines flagging the same file for *different* problems were
   indistinguishable from a true agreement.
3. **Collapsed classifications.** Output was a single `flagged_total` count. There were no
   explicit `LEGACY_ONLY` / `CANONICAL_ONLY` / `*_ERROR` classes, so a divergence could not
   be attributed, and no error could be told apart from a clean result.
4. **No reviewed baseline.** There was no fixture; every divergence was "new" and the gate
   was a meaningless assertion (`flagged_total >= len(divergences)`), which is vacuously true
   whenever divergences are non-empty and so could never catch a real regression.
5. **Misleading label.** The report called itself a "benchmark," conflating corpus
   consistency with accuracy.
6. **Fabricated-seeming gate.** The weak assertion (above) let a broken run pass.

---

## 2. Requirements → implementation

| Req | Requirement | Where implemented |
|-----|-------------|-------------------|
| 1 | Do not silently suppress failures; record per-engine status/exception/bool/classification; an ERROR must never classify as agreement | `compare_one`, `_execute`; tests `test_legacy_execution_failure_is_not_agreement`, `test_canonical_execution_failure_is_not_agreement`, `test_both_execution_failure`, `test_timeout_is_classified_as_failure` |
| 2 | Structured findings (`rule_id`/`severity`/`category`); documented isolated fallback; do not misclassify unrelated warnings | `legacy_stitch_findings`, `canonical_stitch_findings`, `legacy_message_stitch_findings` (4 documented patterns + negative test `test_message_fallback_negative_unrelated_warning`) |
| 3 | Explicit seven classifications; do not collapse failures into clean | `Classification` enum; `compare_one` |
| 4 | Reproducible baseline (relative paths), explicit review states (`UNREVIEWED`/`HUMAN_APPROVED`/`APPROVED_WITH_NOTE`/`REJECTED`), automated analysis never represented as human approval, new divergence fails until reviewed, removed = improvement | `ENGINE_CONSISTENCY_BASELINE.json`, `_validate_baseline`, `_diff_baseline`, `test_real_corpus_regression`, `test_baseline_schema_valid` |
| 5 | Compare findings not just booleans; distinguish same-error vs different-problem | `_compare_findings` (rule_id/severity/location/expected/actual/root relationship); `test_findings_matched_same_underlying_error`, `test_findings_independent_problems` |
| 6 | Remove weak assertion; meaningful invariants; 12 scenario tests; no absolute temp paths | `run` invariant; all `tests/validation/test_engine_consistency_corpus.py` use `tmp_path`; scenarios: both-flag, both-clear, legacy-only, canonical-only, legacy-fail, canonical-fail, both-fail, new-unapproved, approved, resolved, empty-corpus, missing-dir, duplicate-paths, invalid-encoding, reproducible-output |
| 7 | JSON + Markdown report; corpus-consistency label; per-pattern detail | `build_report`, `write_markdown`; disclaimer string |
| 8 | Architectural investigation; migration plan | Section 6 of this doc + `ENGINE_CONSISTENCY_MIGRATION_PLAN.md` |
| 9 | Six deliverables; run targeted + existing tests; report exact counts | This report + patch + `ENGINE_CONSISTENCY_REGRESSION_REPORT.md` |

---

## 3. Detection policy (deliberate asymmetry — documented, not a bug)

* **Legacy** counts `CPC.STITCH.*` findings at **any severity**, including `WARNING`-level
  review findings (`LARGE_INCREASE_REVIEW`). These are *primary* reviewer signals produced
  directly by `validate_pattern`, so they are legitimate detections.
* **Canonical** counts `CPC.STITCH.*` findings only at severity **ERROR / CRITICAL /
  REVIEW**. Its `WARNING`-level `SEQUENCE_BLOCKED` / `UNRESOLVED_COUNT` findings are
  *derivative consequences* of an upstream error (e.g. a fused BLO cuff round), not
  independent detections. Counting them would inflate canonical "detections" and was the cause
  of a 22-divergence dead-end experiment (reverted). This asymmetry is intentional and is the
  reason a symmetric "count everything" comparison is wrong.

The asymmetry means `LEGACY_ONLY` / `CANONICAL_ONLY` counts are *policy-sensitive*: they
measure divergence under this stated policy, not an absolute ground truth. Each divergence is
examined individually in the baseline (Req 4) rather than assumed wrong.

---

## 4. Observed results (verified, not estimated)

Corpus = 57 files. Agreements = 50 (87.72%). Divergences = 7.

| Classification | Count |
|----------------|-------|
| `AGREEMENT_BOTH_FLAG` | 12 |
| `AGREEMENT_BOTH_CLEAR` | 38 |
| `LEGACY_ONLY` | 3 |
| `CANONICAL_ONLY` | 4 |
| `LEGACY_ERROR` / `CANONICAL_ERROR` / `BOTH_ERROR` | 0 / 0 / 0 |

**The 7 divergences (examined; structured findings from both engines):**

* `patterns/duck_v1_as_received.txt` — **CANONICAL_ONLY**: canonical `ERROR CPC.STITCH.UNWORKED_INPUT` at "Pattern 2: Round 4" (0 expected, 6 actual). Legacy: none.
* `patterns/duck_v2_validated.txt` — **CANONICAL_ONLY**: identical to duck_v1 (stable across correction).
* `patterns/willow_bunny_lovey_v1_original.txt` — **CANONICAL_ONLY**: canonical 3 `ERROR`s — `OVERCONSUMPTION` R4 (12→18), `STATED_COUNT_MISMATCH` P2 R4 (12→9), `OVERCONSUMPTION` P2 R9 (9→12). Legacy: none.
* `learning_pairs/08_repeat_fit/wrong.txt` — **CANONICAL_ONLY**: canonical `ERROR CPC.STITCH.UNWORKED_INPUT` Round 2 (0→2). Legacy: none.
* `patterns/hamish_v1_as_received.txt` — **LEGACY_ONLY**: legacy `WARNING CPC.STITCH.LARGE_INCREASE_REVIEW` Line 110 (8→60). Canonical: none (likely legitimate flare/ruffle shaping).
* `patterns/hamish_v2_validated.txt` — **LEGACY_ONLY**: identical to hamish_v1 (stable across correction).
* `examples/ns16_mini_stocking.txt` — **LEGACY_ONLY**: legacy 2 `ERROR CPC.STITCH.REPEAT_OVERCONSUMPTION` (L9 3→5; L13 2→3). Canonical: only derivative `WARNING UNRESOLVED_COUNT`/`SEQUENCE_BLOCKED`, excluded by policy.

**Both-flagged (NOT divergences) — different specifics:**
* `examples/fire_goat_2027.txt`: legacy `REPEAT_OVERCONSUMPTION` L23/L44 (2→12); canonical `UNWORKED_INPUT` (0→1). Independent problems.
* `learning_pairs/03_flat_row/wrong.txt`: legacy `REPEAT_OVERCONSUMPTION` L4 (9→10); canonical `UNWORKED_INPUT` Row3 (0→1) + `OVERCONSUMPTION` Row4 (9→10, overlapping on the 9→10 figure).

These last two are correctly classified `AGREEMENT_BOTH_FLAG` despite different `rule_id`s — they demonstrate Req 5 (we compare findings, not just booleans).

---

## 5. Req 4 discipline — what "reviewed" means here

For each of the 7 entries the baseline records: the actual `relative_path` (repo-relative),
per-engine `SUCCESS` status, per-engine `legacy_detected`/`canonical_detected`, the
**expected** legacy/canonical classification independent of the harness, the
`approved_classification`, the exact structured findings, a written `explanation` grounded in
the pattern text, and `review_state`/`reviewer`/`reviewed_at`. No divergence is "auto-approved":
every one of the 7 entries is marked `UNREVIEWED` (automated analysis only, `human_adjudicated:
false`). `ns16` is the *priority unification target* because its legacy detections are *most
likely a false positive* (see below), but it is **not** human-approved — it remains `UNREVIEWED`
and therefore still fails the release gate until a named human reviewer signs off.
A new divergence not in the baseline **fails** `test_real_corpus_regression`; a divergence that
disappears is reported as a **resolved/improvement**, never a failure.

---

## 6. Req 8 — architectural investigation

**Q: Can `validate_pattern` safely delegate to the canonical engine today?**
**No — not without regression.** Evidence: on `examples/ns16_mini_stocking.txt`, legacy asserts
two specific `REPEAT_OVERCONSUMPTION` errors (L9 3→5, L13 2→3) inside a joined BLO-cuff
construction, while canonical emits only `WARNING`-level `UNRESOLVED_COUNT`/`SEQUENCE_BLOCKED`
(derivative) and no `CPC.STITCH.*` ERROR. A naive "delegate validate_pattern → canonical"
change would *drop* the only real error signal on this pattern. The legacy assertion is most
likely a **false positive** (availability tracking resets incorrectly across the joined-round
boundary), but that must be proven by a canonical deterministic construction, not by deleting
legacy's output. Until canonical deterministically handles joined cuffs, delegating loses a
detection and changes a production verdict without regression evidence — explicitly forbidden
by the task constraints.

**Coverage gaps (verified from structured findings + code):**

*Legacy has, canonical lacks:*
- `CPC.STITCH.REPEAT_OVERCONSUMPTION` at joined-round (BLO cuff) boundaries — `ns16` is the
  concrete case. Canonical's conservative `UNRESOLVED_COUNT` is more defensible here (it refuses
  to assert an unprovable overconsumption).

*Canonical has, legacy lacks:*
- `CPC.STITCH.UNWORKED_INPUT` for multi-piece patterns where a round starts without consuming
  the prior round's output (`duck_v1/v2` Piece 2 Round 4; `08_repeat_fit`).
- Specific `CPC.STITCH.OVERCONSUMPTION` and `CPC.STITCH.STATED_COUNT_MISMATCH` with expected vs
  actual proven from stated counts (`willow` original).
- `WARNING CPC.STITCH.LARGE_INCREASE_REVIEW` is the one legacy-only *review* signal canonical
  does not emit; it is plausibly legitimate shaping, so silence is defensible.

**Tests depending on legacy behavior (grep evidence):** `tests/validation/test_validator.py`,
`test_stitch_counts.py`, `test_leviathan_counts.py`, `test_execution_engine.py`,
`test_count_assessment.py`, plus `tests/visualization/test_visualization.py`. None of these
pin a specific stitch verdict on `hamish/duck/willow/08_repeat_fit`; only `ns16` (via
`test_ns16_ns17_archive.py`, which tests release artifacts) and the release audit reference an
ns16 file. So replacing/merging `validate_pattern` will not break a test that pins a divergent
verdict on the 7 patterns — but it *will* break the broad `test_validator.py` behavior
contract, which must be migrated alongside.

**Construction types needing deterministic support before any delegation:**
- Short rows / partial rows — canonical `row_by_row` must map them to a stable carry.
- Heel flaps (turned rows) — same concern; exercised by canonical tests already.
- Increases/decreases / shaping — legacy `LARGE_INCREASE_REVIEW` review heuristic must be
  re-expressed in canonical terms (or dropped with justification) before legacy is removed.
- Repeats (`*N times`) — the `ns16` failure mode; canonical must deterministically resolve
  joined-round repeat carries.
- Context-dependent operations (BLO/FLO, joined rounds) — the root cause of `ns16`.

See `ENGINE_CONSISTENCY_MIGRATION_PLAN.md` for the staged path that preserves functionality and
never changes a production verdict without a green regression suite.

---

## 7. Final verdict — PARTIALLY CORRECTED → READY FOR REVIEW (harness)

**Final hardening pass (P0–P2) delivered:** genuine process-isolated timeouts, auditable baseline
review states, the closed status-change loophole, accurate finding comparison (rule + severity +
location + counts + root-cause), preserved all/excluded findings, and a strengthened CI gate that
fails on missing/invalid baselines, unreviewed active divergences, new divergences, regressions, and
engine execution failures. See `ENGINE_CONSISTENCY_FINAL_HARDENING_REPORT.md` for the full mapping.

**Diagnostic improvements delivered (Req 1–7, 9): fully met.**
- Failure is never silently suppressed; `ERROR` cannot classify as agreement.
- Detection is structured (rule id / severity / location / expected / actual), with a documented
  isolated message fallback that does **not** misclassify unrelated warnings.
- Seven explicit classifications; no collapse of failures into clean.
- Reproducible reviewed baseline with per-pattern examinations; new divergence fails until
  reviewed; removed divergence is an improvement.
- Findings compared, not just booleans; same-error vs independent-problem distinguished.
- Weak `flagged_total >= len(divergences)` assertion removed; meaningful invariants added;
  32 targeted tests covering all required scenarios with no absolute temp paths.
- JSON + Markdown report with a corpus-consistency (not benchmark) disclaimer and per-pattern detail
  (all findings + excluded derivative warnings + execution timings/errors + baseline review states).
- Deliverables produced; targeted suite **58 passed**; existing validation suite **147 passed,
  2 failed** (pre-existing, missing `release/` artifacts — Problem 4 scope, unrelated to this harness).

**Not done, and intentionally not done (distinct from a defect):**
- The two engines are **not unified**. Production verdicts are **unchanged** — `validate_pattern`
  still runs legacy; `validate_stitch_counts_text` still runs canonical. No production code path
  was merged or switched. Per the standing constraint, engines are **not** claimed unified
  because production validation does not yet use one authoritative implementation.
- A canonical deterministic fix for `ns16`-style joined-round overconsumption is **not**
  implemented here; it is scoped as the first migration step with required regression evidence.

**Remaining defect to flag honestly:** only `ns16` is a genuine candidate where legacy may be
*wrong* (false positive) and canonical *more correct*. The other six divergences are either
canonical catching real errors legacy misses, or legacy raising a plausible-shaping review
warning canonical omits — all benign under the documented policy. No production verdict was
altered to "fix" any of them; they are documented and reviewed.

**Honest release-gate state (post-hardening):** the 7 known divergences are documented with examined,
pattern-specific explanations but are marked `UNREVIEWED` (automated analysis only — never a fabricated
human identity). By design and per the auditable-approval requirement, the release gate therefore
**fails** until a human promotes them to `HUMAN_APPROVED` / `APPROVED_WITH_NOTE` with a real reviewer
identity. This is correct behavior, not a regression: the harness must not present automated analysis
as human sign-off. A human re-examination that changes an `approved_classification` (e.g. ns16 proven a
false positive) would also be caught by the gate (regression) — which is the intended safeguard.

**Acceptance:** the harness is READY FOR REVIEW as a diagnostic/strengthening deliverable. The
engine-unification work is a separate, gated migration (see migration plan) and is NOT claimed
as complete.
