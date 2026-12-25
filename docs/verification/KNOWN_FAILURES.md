# Known Failures, Limitations & Unsupported Features

**Date:** 2026-12-11 · **Status:** machine-authored, no human approval.

## 1. Independent reference verifier — intentional leniency

`verification/reference.py` is intentionally **lenient** on round-closure: it does not
enforce axiom A5 as strictly as the canonical engine. It also has parser gaps for
nested/multi brackets, `sc*2` shorthand, and explicit `ch` handling. Consequently,
cross-implementation agreement is scoped to fixtures the reference can fully model.
Negative, unsupported, and EXECUTION_ERROR fixtures are excluded from the agreement
metric so it cannot be inflated. This is a documented limitation, not a silent pass.

## 2. Production entry points — wired (updated)

All six required entry points now run the canonical engine and are compared on
COMPLETE normalized output (status, steps, findings, axioms, counts) by
`verification/entry_points.py`, executed as a gate stage
(`verify.py::_stage_production_entry_points`):

- CLI — `check --json` carries `canonical_engine` (exit-code semantics of the
  legacy validation report are unchanged; the canonical block is data, not a
  hidden fallback).
- Python API — `application.review_pattern` returns `engine_trace`.
- PDF extraction — `pdf/extraction.py:verify_pdf` (size/page limits; extraction
  failure reported, never converted into a pass).
- Web/HTTP batch — `POST /api/verify/batch`.
- Visualizer export — `visualization/export.py`.
- Process-isolated — `verification/timeout.py`, full step-trace equality.

A required entry point that does not execute with parity produces
`CHECK_INCOMPLETE` → `MACHINE_VERIFICATION_INCOMPLETE` (never a pass).

## 3. Legacy engine package

`engine/` (`assembly_graph.py`, `state_machine.py`, `canvas_queue.py`, `consumer.py`,
`stitch_consumer.py`, `anchor_graph.py`) is a separate construction-simulation engine.
It is retained for comparison only and is NOT the verification authority.
`verification/engine.py` is the single authoritative stitch-arithmetic engine.

## 4. Missing historical adversarial fixtures

The original source fixtures for the following named adversarial cases are **not present**
in this repository and are reported as missing (per spec §3). They are NOT recreated from
memory as approved fixtures:
- Abyssal Leviathan / Abyssal Emperor
- Chrono-Titan (CP-ULTIMATE-002)
- The Perfect Deception (CP-ULTIMATE-003)
- 13-Eyed Celestial Dragon
- Classic Amigurumi Bear (partial)

The `benchmarks/` corpus instead contains independently-authored positive, negative,
and ambiguous fixtures with hand-derived expected values.

## 5. Verification verdict behavior (by design)

- `--self-platform` → `MACHINE_VERIFIED_PASS` (exit 0).
- Default run without sibling platform artifacts → `MACHINE_VERIFICATION_INCOMPLETE`
  (exit != 0). This is correct behavior, not a bug: missing evidence must not pass.
- Aggregate with consistent Linux/Windows/macOS artifacts → `MACHINE_VERIFIED_PASS`.
- Any inconsistent `source_revision` → `MACHINE_VERIFIED_FAIL`.

## 6. Unsupported / not-assessed areas

- Physical testing of finished items: explicitly excluded.
- Exact material consumption: not calculated when the pattern lacks sufficient data.
- Finished dimensions from stitch gauge alone: not claimed (row gauge is separate).
- Mechanical routing / wire placement: classified as underspecified, never as impossible.
- US/UK stitch terminology: not assumed interchangeable; uncertainty is recorded.

## 7. False-positive risks

- Stuffing instructions, intentionally-open components, intentionally-incomplete rows,
  chains not counted as stitches, and valid alternative stitch conventions are protected
  by the false-positive regression register (`tests/regression/`). Any new finding type
  must be checked against this register before being promoted to a confirmed error.
- The contradiction classifier (`semantic/ambiguity.py`) is now **identity-aware**:
  two stated totals conflict only when they share the same unit (or both are
  unitless) AND are not scoped to different components (each total is attributed
  to the components named in its own clause), and approximate statements stay
  AMBIGUOUS. Residual false-positive risk: totals for different components that
  are NOT named with a recognized component word, or totals whose unit word is
  missing on one side, can still be flagged. Findings always carry the evidence
  text. Classified as CONTRADICTION (warning severity), never CONFIRMED_ERROR.
  Regression fixtures: `benchmarks/ambiguous/amb_06`–`amb_09`.

## 8. Environment / repository artifact gaps (observed 2026-12-11)

- `release/*.zip` collection archives referenced by
  `tests/validation/test_complete_collection_archive.py` and
  `tests/validation/test_ns16_ns17_archive.py` are **absent** from this checkout, so
  those 2 tests fail on `ARCHIVE.is_file()`. Pre-existing; unrelated to the advance
  changes. The zips must be produced by the release packaging job before they can pass.
- `tests/pdf/test_ns01_pdf_pipeline.py` has **2 failures caused by missing image
  assets** (`assets/patterns/ns01/hamish_cover_concept.png` etc. — the assets
  directory contains only a README in this checkout). Pre-existing asset gap; the
  remaining 30 PDF tests pass (dependencies `pypdf`, `reportlab`, `pymupdf` were
  installed in this environment to execute them).
- Cross-platform matrix evidence: this environment is Linux only. The CI workflow
  (`.github/workflows/tests.yml`) defines an ubuntu/windows/macos matrix, but only
  Linux has been **executed** here. A `--self-platform` run correctly reports
  `{'linux': VERIFIED_PASS, 'windows': NOT_VERIFIED, 'macos': NOT_VERIFIED}` while
  passing as a single CI node. Aggregate verdict without sibling Windows/macOS
  artifacts is honestly INCOMPLETE. Windows/macOS results are NOT claimed.
- **Naming boundary:** `cli.py validate-all` / `validation/four_layer.py` implement a
  legacy *pattern-publication* checklist whose statuses are `READY`/`NEEDS_REVIEW`
  and which records optional human sign-off attestations (its own docstring states
  they are "recorded attestations, not machine verification"). This is NOT the
  repository machine-verification gate. The repository gate
  (`crochet_pattern_checker.verify` / `verification/release_gate.py`) uses exactly
  the three machine verdicts and contains no human approval, adjudication or
  sign-off path. The `READY`/`NEEDS_REVIEW` strings are never used as repository
  verification verdicts.

## 9. Defects found and fixed by the advance changes (regression-covered)

- **Bare `mr` false pass:** `R1: mr` (magic ring with no stitch count) previously
  executed as `produce=0` and returned `VERIFIED_PASS` with `ending_count=0` — an
  incomplete parse producing unconditional success (violated A9/A11). Fixed in
  `verification/parser.py`: `mr` without a numeric count now raises `ParseError` →
  `EXECUTION_ERROR`. Regression: `tests/property/test_properties.py::test_invalid_inputs_never_pass`.
- **Release-gate wrapper attribute:** `verification/release_gate.py` read
  `run.final_verdict`, which does not exist (`VerificationRun.verdict` is the field),
  so the wrapper would always have returned INCOMPLETE. Fixed; covered by
  `tests/verification/test_release_gate.py` (self-platform → PASS, default → INCOMPLETE).
- **Scoring verdict could go green on partial data:** `score_pattern` previously
  derived PASS/FAIL from the raw total, so a fully-clean but partially-assessed score
  of 45 read as FAIL, and a confirmed error on a partially-assessed pattern could read
  PASS_WITH_WARNINGS. Verdict logic now uses the earned/assessed ratio, forces FAIL on
  any confirmed error, and never returns PASS when `engine_status != VERIFIED_PASS`.
- **Benchmark fixtures lacked root-cause relationships and were engine-checked:**
  the first `benchmarks/` release recorded empty `expected_root_cause_relationships`
  for every negative fixture and its values had been cross-checked against the
  production engine (circularity risk). All 13 arithmetic fixtures were re-derived
  on paper (per-round `hand_derivation` blocks: available/consumed/produced/
  remaining/ending/status/root causes), root causes were populated (including the
  two independent originals in `neg_05_propagation`), and
  `tests/adversarial/test_benchmark_integrity.py` now re-derives every trace with a
  standalone calculator that imports zero production code — the corpus is not
  accepted unless it passes.
- **Multi-AI orchestration marked all ten roles completed off one shared runner:**
  `ai_review/orchestrator.py` returned `runner.run()` and stamped every role
  `completed`. It now executes each role independently with its own explicit
  prompt, records actual provider/model/status/findings/error per role, computes
  consensus only after all reviews finish, and detects agreements/disagreements by
  issue code + source location (including a fixed bug where conflicting issue
  codes at one location were never detected). Covered by
  `tests/integration/test_ai_orchestration.py` (partial provider failure,
  missing providers, unparseable responses, slow-review consensus ordering).
- **Findings were over-classified:** `_from_engine_finding` stamped every engine
  finding `CONFIRMED_ERROR` and every semantic finding `UNDERSPECIFIED`, dropped
  source offsets, and had no scoring category (so one finding deducted from every
  category). `reporting/findings.py` now preserves each source's own
  classification/severity/offsets/values/root causes, assigns an explicit
  category, and marks AI findings supplementary; `reporting/scoring.py` deducts
  only within a finding's own bucket with explicit severity caps
  (49/74/89). Covered by `tests/unit/test_findings_normalization.py` and
  `tests/unit/test_scoring_categories.py`.
- **Cross-entry comparison checked only ending counts:** the gate's cross-entry
  stage compared final stitch count and trace length. It now compares the complete
  step-by-step normalized trace, status and ending between the in-process API and
  the spawned worker, and the six-entry-point stage compares full
  `EngineTrace.to_dict()` outputs.

## 10. V2 reliability correction — resolved (regression-covered)

| # | Defect (V2 task) | Fix | Regression test |
|---|------------------|-----|-----------------|
| V2-1 | `_stage_independent` silently skipped status disagreements (`if tr.status != ref.status … continue`), shrinking the denominator; reference treated input underflow as EXECUTION_ERROR instead of partial-execution VERIFIED_FAIL | No-skip bucket accounting (`corpus = matching + divergent + unsupported + unexecuted + ref_errors + engine_crashes`, invariant asserted); reference underflow now partially consumes + VERIFIED_FAIL (independent implementation of the documented §6 semantics) | `tests/verification/test_independent_no_skip.py` (one-sided, full-comparison mismatch, both-reject, both-unsupported, reference crash, engine crash, real-corpus buckets) |
| V2-2 | Platform artifacts lacked authentic identity (no detected OS, runner, CI run/job ids); JSON platform label trusted alone; local self-platform PASS could read as global | Artifact schema v2 + field validation (detected OS ↔ label, runner identity, CI run/job ids, commit sha, corpus hash, full test summary, verdict, timestamp); aggregation rejects missing→INCOMPLETE, invalid/duplicate/stale/mismatched/wrong-platform→FAIL; release verdict requires all three platforms; scope recorded in JSON+MD | `tests/verification/test_platform_evidence.py` (18 tests), `tests/verification/test_entry_points.py` aggregate CI-artifact tests |
| V2-3 | Scoring could show PASS with a partial (e.g. 1/7) assessment; no coverage disclosure | assessed_count / assessed_weight_pct / earned_marks / coverage_pct / score_confidence / verdict_basis; complete PASS requires all required categories; partial ⇒ INSUFFICIENT_INFORMATION; engine not PASS ⇒ no PASS; critical defect ⇒ FAIL | `tests/unit/test_scoring_categories.py` (1/2/3/6-category tests, separation, precedence) |
| V2-4 | `classify_text` ran twice per review (direct + inside `consistency_findings`), duplicating one source issue into two records (double deduction risk) | Single classification pass in `review_pattern`; canonical finding dedup by (rule ID, classification, source location, evidence, component identity) — never message similarity | `tests/integration/test_application.py` (classify-once, unique identity, single deduction), `tests/unit/test_findings_normalization.py` (two-façade collapse; identical messages at different locations both kept) |
| V2-5 | `propagated = round_or_row not in root_ids` compared a location token against root ids without a schema guarantee; no missing/circular/duplicate root validation | `_root_cause_identity`: schema-guaranteed propagation only (unknown own round ⇒ reported unverifiable, stays original); duplicate root relationships rejected; missing root ids and circular dependencies reported in `root_cause_issues` | `tests/unit/test_findings_normalization.py` (multiple roots, original, downstream, missing, circular, duplicate, unverifiable) |
| V2-6 | PDF publication quality claimed from extraction round-trips; no real page inspection | New `pdf/quality.py`: real-page inspection (overflow, overlap, fonts, readability, image resolution/blur/missing, numbering, headers/footers, broken symbols, page breaks, tables, finished-project image); missing backend ⇒ INCOMPLETE; category assessed only after real inspection | `tests/pdf/test_quality.py` (15 tests incl. backend-missing, round-trip ≠ assessment) |
| V2-7 | Orchestrator could read as "ten independent AI systems" when one model ran all roles; no diversity/ hash reporting | Independence accounting: roles executed/completed/failed/unavailable/missing, distinct providers/models/pairs, executions per role, individual input+result hashes, explicit statement (one model = one distinct model, N executions); configured `min_distinct_models` enforced (INSUFFICIENT_DIVERSITY when unmet); `overrides_deterministic=False` | `tests/ai/test_orchestrator_independence.py` (8 tests) |
| V2-8 | Benchmarks only checked by the independent recalculator — production engine never compared on every fixture dimension; `hand_derivation.remaining_after` misused spec §6 semantics | New production coverage test (status, full round trace, consumption, production, remaining, declared counts, source locations, root causes on all 13 +/− fixtures; negative corpus explicitly asserts production reproduces failures; fixture hashes validated; missing historical fixtures asserted still listed); `remaining_after` → `remaining_input_after` (= available − consumed, 0 for mr rows) + `available_for_next_round`; manifest v2.1.1 | `tests/adversarial/test_benchmark_production_coverage.py` (21 tests) |
| V2-9 | Report-generation/consistency exceptions could crash the gate or leave JSON/MD disagreeing with the final verdict | `_write_reports` captures per-file failures; `run_gate` records reporting FAIL checks, re-derives the verdict and rewrites once so JSON+MD carry the same final verdict | `tests/verification/test_report_failure_protection.py` (3 tests) |

## 11. Remaining limitations after V2 (honest inventory)

- **Windows/macOS matrix not executed in this environment.** The local gate runs the
  Linux self-platform node only; its release-level verdict is
  `MACHINE_VERIFICATION_INCOMPLETE` with scope `self-platform only` — by design a
  local PASS is never presented as a global cross-platform release PASS. The
  cross-platform `MACHINE_VERIFIED_PASS` requires the CI aggregate job
  (`.github/workflows/tests.yml`) with authentic artifacts from all three OS jobs;
  that workflow is configured but has NOT been executed here.
- **NS01 PDF pipeline tests (2)** still fail on missing image assets
  (`assets/patterns/` ships a README only) — pre-existing, not recreated.
- **Release archive byte-comparison tests (2)** still fail on missing historical
  release zips — pre-existing, never fabricated.
- **Missing historical adversarial fixtures** remain listed in the manifest
  (`missing_historical_fixtures`) and in §4; they are never recreated from memory.
- **Physical testing** remains excluded and labelled `NOT_PERFORMED` everywhere.
