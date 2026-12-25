# Engine Consistency Harness — Final Audit (Quality Corrections)

**Scope:** final quality corrections to `tools/engine_consistency.py` (audit Problem 1 / P0),
following the V2 hardening pass.
**Repository:** `arbabkhan007/Crochet-Pattern-Checker`
**Corpus measured:** 57 real pattern `*.txt` files under `patterns/`, `examples/`, `learning_pairs/`
**Measurement type:** repository-corpus **consistency** between the legacy and canonical
stitch-count engines. **NOT** precision, recall, F1, or benchmark accuracy — the benchmark
patterns are not in this repository.
**Date:** 2026-12-11

---

## Final verdict: READY FOR REVIEW

All three remaining issue groups (P0 corpus protection, P1 baseline-doc consistency, P1
Windows/spawn portability, P2 finding-comparison reporting) are addressed with targeted edits.
No production verdict was changed; the two engines remain deliberately **un-unified**. The
release gate still fails **by design** because the 7 known divergences are `UNREVIEWED`
(automated analysis only) — they require human adjudication before they may pass.

> The prior provisional score for this pass was 84/100. After the corrections below the harness
> is at the state described in this audit and the accompanying
> `ENGINE_CONSISTENCY_FINAL_REGRESSION_REPORT.md`.

---

## What was preserved

- All prior hardening (genuine process-isolated timeouts, auditable review states,
  closed status-change loophole, accurate finding comparison, preserved all/excluded findings,
  strengthened CI gate) remains intact.
- All 58 previously-passing targeted tests still pass; **16 new tests** were added (total **74**).
- No rewrite of the harness; changes are surgical and localized.

---

## Issue group P0 — Missing corpus protection

**Requirement:** every configured corpus directory must exist and be readable; missing or
inaccessible directories must produce explicit errors; a baseline pattern that disappears from the
corpus must be reported; an empty corpus must fail the gate unless an explicit diagnostic option
is set; a reduction in corpus size must be reported and reviewed; missing baseline patterns must
never silently vanish from regression monitoring.

**Implementation**
- New `_check_corpus_roots(roots)` returns explicit error strings for any root that is missing, is
  not a directory, or cannot be listed (permission/OS error). Empty-but-readable directories are
  accepted.
- `run()` now computes `corpus_errors`, `empty_corpus`, `expected_corpus_size` (read from the
  baseline's top-level `corpus_size`), `corpus_size_reduced`, and `missing_baseline_patterns`
  (baseline entries whose `relative_path` is absent from the live corpus).
- `gate_failed()` now also fails on `corpus_errors`, an (unallowed) `empty_corpus`,
  `corpus_size_reduced`, and `missing_baseline_patterns`.
- A new documented, diagnostic-only CLI flag `--allow-empty-corpus` lets an empty corpus pass the
  *empty-corpus* condition only; every other failure (corpus errors, missing baseline patterns,
  unreviewed divergences, …) still fails the gate.

**Tests (new)**
- `test_check_corpus_roots_reports_missing_and_inaccessible`
- `test_missing_corpus_dir_fails_gate`
- `test_empty_corpus_fails_gate_unless_allowed`
- `test_corpus_size_reduction_reported_and_reviewed`
- `test_corpus_size_not_reduced_when_equal`
- `test_baseline_pattern_disappears_from_corpus_is_reported_and_fails_gate`

**Verified behavior (real corpus):** `corpus_errors=[]`, `empty_corpus=False`,
`corpus_size_reduced=False`, `missing_baseline_patterns=[]`, `corpus_size=57`,
`agreement=87.72%`.

---

## Issue group P1 — Baseline documentation consistency

**Requirement:** all documents must agree the seven existing divergences are `UNREVIEWED`; remove
any unsupported claim of human approval; automated examination must never be described as human
adjudication.

**Implementation / fixes**
- `ENGINE_CONSISTENCY_BASELINE.json`: confirmed all 7 entries are `UNREVIEWED`,
  `human_adjudicated: false`, `reviewer = automated-analysis (engine_consistency_harness)`, and
  (new) top-level `corpus_size: 57` for the reduction check.
- `ENGINE_CONSISTENCY_AUDIT.md`: removed the unsupported claim that `ns16` is `APPROVED_WITH_NOTE`;
  it now correctly states all 7 are `UNREVIEWED` and that `ns16` is merely the priority
  unification target (likely a legacy false positive) — still not human-approved.
- `ENGINE_CONSISTENCY_MIGRATION_PLAN.md`: added an explicit statement that all 7 divergences are
  `UNREVIEWED` (automated analysis only, not human-approved) and the gate fails until a human
  promotes them.
- `ENGINE_CONSISTENCY_FINAL_REGRESSION_REPORT.md` and this `ENGINE_CONSISTENCY_FINAL_AUDIT.md`
  (new) both state the 7 divergences are `UNREVIEWED`.

**Tests (new)**
- `test_all_seven_divergences_are_unreviewed` — baseline JSON: 7 entries, all `UNREVIEWED`,
  `human_adjudicated=False`, reviewer is the automated marker.
- `test_docs_do_not_claim_human_approval_of_divergences` — every relevant document must (a) not
  contain the removed false `ns16 … APPROVED_WITH_NOTE` claim, (b) state `UNREVIEWED`, and
  (c) not place a specific divergence (`ns16`/`duck`/`hamish`/`willow`) on the same line as an
  approval claim. Legitimate *policy* wording about what human approval would require is allowed.

---

## Issue group P1 — Windows and multiprocessing compatibility

**Requirement:** test the timeout implementation using the Windows-compatible `spawn` start method;
ensure worker functions and arguments are serializable; replace lambda-based multiprocessing tests
with top-level test functions; ensure processes and queues are cleaned up; preserve genuine timeout
termination; keep the existing timeout timing regression tests.

**Implementation / fixes**
- `_run_engine_isolated` already passed the worker function `fn` and a `Queue` as arguments. The
  worker function must be **picklable by qualified name**, which requires it to be a top-level
  function (a lambda is not). The harness itself always uses the top-level `validate_pattern` /
  `validate_stitch_counts_text`, so it is spawn-safe. The module now also adds the repo root to
  `sys.path` so the `tools.engine_consistency` module is importable inside a spawned child
  (required on Windows where `fork` is unavailable).
- `_run_engine_isolated` now wraps the result handling in a `finally` block that closes the
  `result_q` (no leaked feeder thread / file descriptor), in addition to terminating+joining the
  child on timeout.
- `_mp_context()` prefers `fork` (fast on Linux) but falls back automatically; tests can force the
  `spawn` context by setting `ec._MP_CTX`.
- The lambda-based isolated-engine test was replaced with a top-level `_fast_engine` function.

**Tests (new)**
- `test_timeout_terminates_under_spawn_method` — forces `mp.get_context("spawn")`, runs a slow
  engine (5 s sleep) against a 2 s timeout: legacy → `TIMEOUT`, canonical (fast) → `SUCCESS`,
  `legacy_elapsed < 4.0` (genuine termination, did not wait for the full 5 s), and
  `len(mp.active_children()) == 0` (no orphans).
- `test_isolated_engine_success_under_spawn` — fast engine under spawn → `SUCCESS`, no orphans.
- `test_worker_function_and_args_serializable_for_spawn` — confirms the worker and its arguments
  are module-level / picklable.
- The original fork-based timing tests (`test_timeout_genuinely_terminates_and_does_not_wait`,
  `test_timeout_preserves_exception_information`, `test_isolated_engine_returns_success_within_timeout`)
  are retained unchanged.

**Platform availability:** tests were executed on **Linux** (CPython 3.13). A Windows CI runner was
**not available** in this environment, so the `spawn` path was validated by forcing the spawn
context on Linux — which exercises the exact same pickling/serialization and process-lifecycle
code that Windows uses. This is the standard, recommended way to validate Windows spawn behavior
without a Windows runner.

---

## Issue group P2 — Finding comparison reporting

**Requirement:** `_compare_findings()` must report total legacy findings, total canonical findings,
matched findings, unmatched legacy, and unmatched canonical; use one-to-one matching so a single
finding cannot match multiple findings from the other engine; and must not return a simple
complete-match impression when only one of several findings matches.

**Implementation / fixes**
- `_compare_findings()` now returns a `FindingComparison` dataclass carrying
  `total_legacy`, `total_canonical`, `matched_findings`, `unmatched_legacy`,
  `unmatched_canonical`, and `matched` (the overall verdict: `True` only when **every** finding on
  both sides participates in a one-to-one correspondence; `None` when at least one side reported no
  findings). `FindingComparison.__iter__` yields `(matched, note)` so existing callers that wrote
  `matched, note = _compare_findings(...)` keep working unchanged.
- Matching is **greedy one-to-one**: each legacy finding is paired with at most one canonical
  finding (and vice versa), so one finding can never match multiple. A partial correspondence is
  explicitly reported as `matched = False` with the unmatched counts, never as a complete match.
- `compare_one()` stores the `FindingComparison` on `Comparison.finding_comparison`; the JSON and
  Markdown reports now include `finding_comparison` per pattern (counts + `complete_match`).

**Tests (new)**
- `test_compare_findings_reports_matched_and_unmatched_counts` — 2 vs 2 with 1 correspondence:
  reports totals 2/2, matched 1, unmatched 1/1, `matched=False`.
- `test_compare_findings_one_to_one_no_double_match` — 1 legacy vs 2 identical canonical: matched
  is exactly 1 (no double-match), `unmatched_canonical=1`, `matched=False`.
- `test_compare_findings_complete_match_reports_true` — 1 vs 1 identical: totals 1/1, matched 1,
  unmatched 0/0, `matched=True`.
- `test_compare_findings_unpacking_still_works` — `matched, note = _compare_findings(...)` still
  yields `(bool, str)`.
- `test_compare_findings_populated_in_report` — per-pattern `finding_comparison` is present in the
  JSON report.

---

## Test counts (exact, no interruption)

| Suite | Result |
|-------|--------|
| Targeted consistency suite `tests/validation/test_engine_consistency_corpus.py` | **74 passed** (was 58; +16 new) |
| Full relevant validation suite `tests/validation` | **163 passed, 2 failed** |

The 2 failures are pre-existing and **unrelated** to this harness: they require `release/` ZIP/PDF
artifacts that are absent from this checkout (Problem 4, release-integrity scope). No full-suite run
was interrupted; no counts are estimated.

## Commands used

```bash
python -m pytest tests/validation/test_engine_consistency_corpus.py -q   # 74 passed
python -m pytest tests/validation -q -p no:cacheprovider               # 163 passed, 2 failed
python tools/engine_consistency.py --json        # JSON report (gate FAIL: unreviewed)
python tools/engine_consistency.py               # Markdown report
python tools/engine_consistency.py --allow-empty-corpus   # diagnostic-only empty-corpus pass
```

## Deliverables

- `tools/engine_consistency.py` (corpus protection, spawn-safe isolation + queue cleanup,
  one-to-one finding comparison with counts)
- `tests/validation/test_engine_consistency_corpus.py` (74 tests)
- `ENGINE_CONSISTENCY_BASELINE.json` (7 `UNREVIEWED` entries + `corpus_size: 57`)
- `ENGINE_CONSISTENCY_AUDIT.md`, `ENGINE_CONSISTENCY_REGRESSION_REPORT.md`,
  `ENGINE_CONSISTENCY_FINAL_HARDENING_REPORT.md`, `ENGINE_CONSISTENCY_MIGRATION_PLAN.md`
- **`ENGINE_CONSISTENCY_FINAL_AUDIT.md`** (this file)
- **`ENGINE_CONSISTENCY_FINAL_REGRESSION_REPORT.md`** (new, final regression report)

## Honest residual state

- The 7 divergences are documented with examined, pattern-specific explanations but remain
  `UNREVIEWED`. Per the auditable-approval requirement, the release gate **fails** until a human
  promotes them to `HUMAN_APPROVED` / `APPROVED_WITH_NOTE` with a real reviewer identity. This is
  correct behavior, not a regression.
- The two engines are **not unified**; production validation behavior is unchanged. "Unified" is not
  claimed.
- A Windows CI runner was unavailable; `spawn` semantics were validated by forcing the spawn
  context on Linux (same serialization/lifecycle code path Windows uses).
