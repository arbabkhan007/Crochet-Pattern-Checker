# Engine Consistency Harness — Final Hardening Report

**Scope:** Final hardening pass on `tools/engine_consistency.py` (audit Problem 1 / P0).
**Repository:** `arbabkhan007/Crochet-Pattern-Checker`
**Corpus measured:** 57 real pattern `*.txt` files under `patterns/`, `examples/`, `learning_pairs/`
**Measurement type:** Repository-corpus **consistency** between the legacy and canonical
stitch-count engines. **NOT** precision, recall, F1, or benchmark accuracy — the benchmark
patterns are not in this repository.

**Final verdict: PARTIALLY CORRECTED → READY FOR REVIEW (harness). Engines remain deliberately un-unified; production verdicts unchanged.**

---

## Requirement → implementation → test evidence

### P0 — Genuine timeouts
- **Problem:** the old `_execute()` used a `ThreadPoolExecutor` as a context manager; exiting the
  context waits for the worker, so a configured timeout never bounded execution.
- **Fix:** each engine invocation now runs in an **isolated child process** (`_run_engine_isolated`,
  fork-based `multiprocessing`) that is hard-terminated on timeout (`terminate()` + `kill()` +
  `join()`). With `timeout` unset/`0`, engines run in-process for speed; a `timeout > 0` switches on
  genuine isolation. `ExecutionStatus.TIMEOUT` is a distinct classification and an `ERROR`/`TIMEOUT`
  is never an agreement. Exception type/message are preserved.
- **Evidence:** `test_timeout_genuinely_terminates_and_does_not_wait` asserts a 50 ms timeout over a
  1 s op yields `TIMEOUT`, `legacy_elapsed < 0.5 s`, and `len(mp.active_children()) == 0` (no
  orphans). `test_timeout_preserves_exception_information` confirms both engines time out and the
  error string records `TIMEOUT`. `test_isolated_engine_returns_success_within_timeout` confirms a
  fast op still succeeds within a generous timeout.

### P1 — Auditable baseline approval
- **Problem:** the baseline used `engine_consistency_harness` as the reviewer, misrepresenting
  automated analysis as human approval.
- **Fix:** explicit review states `UNREVIEWED`, `HUMAN_APPROVED`, `APPROVED_WITH_NOTE`, `REJECTED`.
  Approved entries **require** a human reviewer identity and a written justification (validated
  structurally). A human name is never fabricated; unreviewed entries carry the honest marker
  `automated-analysis (engine_consistency_harness)` and `human_adjudicated: false`. The report
  distinguishes automated analysis from human adjudication via `review_state` / `human_adjudicated`.
- **Evidence:** `test_baseline_validation_accepts_unreviewed_automated`,
  `test_baseline_validation_requires_human_reviewer_for_approved`,
  `test_baseline_validation_accepts_human_approved`, `test_unreviewed_with_human_reviewer_is_invalid`,
  `test_baseline_validation_rejects_invalid_review_state`. `test_baseline_schema_valid` enforces the
  new keys on the shipped baseline.

### P1 — Closed the baseline status-change loophole
- **Problem:** a divergence moving `LEGACY_ONLY` ↔ `CANONICAL_ONLY` was recorded as a benign
  `status_change` and did **not** fail the gate.
- **Fix:** `_diff_baseline` now treats any reclassification that is not an explicit, approved
  *unchanged* divergence or a *resolved* improvement as a **regression** (which fails the gate).
  Direction changes are also surfaced in `status_changes` for reporting. New divergences fail; new
  engine errors fail; reappearing resolved divergences fail; approved-unchanged pass; resolved
  divergences are reported as improvements.
- **Evidence:** `test_direction_change_fails_until_reviewed` (CANONICAL_ONLY→LEGACY_ONLY lands in
  both `regressions` and `status_changes`), `test_clean_becoming_divergent_is_regression`,
  `test_new_unapproved_divergence_fails`, `test_approved_divergence_passes`,
  `test_resolved_divergence_reported_as_improvement`. Status changes appear in JSON and Markdown.

### P1 — Accurate finding comparison
- **Problem:** comparison key was `(rule_id, expected, actual)` only — two findings at different
  locations with the same counts could be called "the same error."
- **Fix:** match key is now `(rule_id, severity, location, expected, actual)`; where both findings
  carry a `root_error_id` (canonical), a mismatch there overrides a superficial match. Location is
  required, so same rule + counts at different locations are correctly treated as independent
  problems. The report records `root_error_id` provenance.
- **Evidence:** `test_findings_identical_match`, `test_findings_different_location_no_match`,
  `test_findings_different_severity_no_match`, `test_findings_independent_problems`,
  `test_findings_root_error_id_mismatch_overrides`,
  `test_compare_does_not_match_on_rule_and_counts_alone_at_different_locations`.

### P2 — Preserve all diagnostic findings
- **Fix:** two collections per engine — *all* structured findings (legacy: `legacy_all_findings`;
  canonical: `canonical_all_findings`, any severity) and *primary* findings used for the boolean
  comparison (`legacy_primary_findings`, `canonical_stitch_findings`). The report carries
  `legacy_all_findings`, `canonical_all_findings`, and `canonical_excluded_findings` (the
  WARNING-level derivative warnings — `SEQUENCE_BLOCKED`/`UNRESOLVED_COUNT` — with an explicit
  "[excluded: WARNING-level propagated consequence]" note explaining why they are not counted).
- **Evidence:** `test_report_includes_all_and_excluded_canonical_findings`,
  `test_report_json_includes_excluded_and_meta`.

### P2 — Strengthened reporting and CI gate
- **Fix:** the report now includes execution failures/timeouts, baseline status changes, unreviewed
  baseline entries, invalid-baseline errors, missing-baseline entries, all findings and excluded
  findings, and per-pattern classifications (with elapsed times). `main()` returns non-zero when
  **any** of: missing baseline, invalid baseline structure, unreviewed active divergence, new
  divergence, regression, or engine execution failure. A missing baseline does **not** silently
  disable the gate (it is treated as a failure). `gate_failed()` is the single predicate.
- **Evidence:** `test_gate_passes_when_clean`, `test_gate_fails_on_missing_baseline`,
  `test_gate_fails_on_invalid_baseline`, `test_gate_fails_on_unreviewed_active_divergence`,
  `test_gate_fails_on_new_divergence`, `test_gate_fails_on_regression`,
  `test_gate_fails_on_engine_execution_failure`, `test_missing_baseline_fails_gate_integration`,
  `test_engine_execution_failure_reported_and_fails_gate`, `test_report_json_includes_excluded_and_meta`.

---

## Current harness state (verified on the corpus)

| Metric | Value |
|--------|-------|
| Corpus size | 57 |
| Agreement % | **87.72%** |
| `AGREEMENT_BOTH_FLAG` | 12 |
| `AGREEMENT_BOTH_CLEAR` | 38 |
| `LEGACY_ONLY` | 3 |
| `CANONICAL_ONLY` | 4 |
| `LEGACY_ERROR` / `CANONICAL_ERROR` / `BOTH_ERROR` | 0 / 0 / 0 |
| New divergences | 0 |
| Regressions | 0 |
| Status changes | 0 |
| **Unreviewed active divergences** | **7** |
| Baseline structurally valid | yes |
| **Release gate** | **FAIL (by design — 7 divergences are UNREVIEWED)** |

> The 7 known divergences are documented with examined, pattern-specific explanations, but are
> marked `UNREVIEWED` (automated analysis only). Per the auditable-approval requirement, the release
> gate therefore **fails** until a human promotes them to `HUMAN_APPROVED` / `APPROVED_WITH_NOTE`.
> This is the honest intended state: the harness must not present automated analysis as human sign-off.
> A human reviewing the 7 entries and updating their `review_state` (with a real reviewer identity)
> will make the gate pass — unless a re-examination reveals a genuine regression.

---

## Test counts (exact)

- **Targeted consistency suite** (`tests/validation/test_engine_consistency_corpus.py`): **58 passed**.
- **Full relevant validation suite** (`tests/validation`): **147 passed, 2 failed**.
  - The 2 failures are pre-existing and unrelated to this harness: they require `release/`
    ZIP/PDF artifacts that are absent from this checkout (Problem 4 release-integrity scope).
- **Reproducibility:** two runs of the real corpus yield identical classifications and identical
  time-stripped `per_pattern` structures (`test_reproducible_output`).
- No full-suite run was interrupted; no counts are estimated.

## Commands used

```bash
python -m pytest tests/validation/test_engine_consistency_corpus.py -q   # 58 passed
python -m pytest tests/validation -q -p no:cacheprovider               # 147 passed, 2 failed
python tools/engine_consistency.py --json        # JSON report (gate FAIL: unreviewed)
python tools/engine_consistency.py               # Markdown report
```

## What is explicitly NOT done (distinct from a defect)

- The two engines are **not unified**. Production validation behavior is unchanged; both engines
  still run. "Unified" is not claimed — see `ENGINE_CONSISTENCY_MIGRATION_PLAN.md`.
- The 7 divergences are **not** auto-approved. They are documented and flagged for human adjudication;
  the gate fails until a human reviewer signs off. This is correct per the requirements, not a regression.
- No new production verdict was altered; no legacy functionality was deleted.
