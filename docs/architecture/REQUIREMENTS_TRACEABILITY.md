# Requirements Traceability Matrix — Crochet Pattern Checker

**Date:** 2026-12-11 · **Status:** machine-authored, no human approval.
Each spec requirement is traced to the module that implements it and the test that
proves it. "Implemented" means working code + tests + production integration.

| Spec § | Requirement | Implementation | Tests | Status |
|---|---|---|---|---|
| 2 | Deterministic math by code | `verification/engine.py`, `operations.py` | `tests/verification/` | Implemented |
| 2 | Independent calculation of every op/repeat | `verification/engine.py` | `tests/verification/` | Implemented |
| 2 | Actual vs declared counts separate | `verification/models.py` (`EngineTrace`) | `tests/verification/` | Implemented |
| 2 | Error propagation | `verification/engine.py` (root_cause_ids) | `tests/verification/` | Implemented |
| 2 | No silent repair of malformed input | `verification/engine.py` (A11) | `tests/verification/` | Implemented |
| 2 | Ambiguous ≠ error; unsupported ≠ pass | `semantic/ambiguity.py`, `verification/models.py` (`Status.UNSUPPORTED`) | `tests/regression/` | Implemented |
| 2 | Traceable evidence | `verification/models.py` (`Finding`) | `tests/verification/` | Implemented |
| 2 | AI never overrides math | `ai_providers/orchestrator.py` | `tests/ai_providers/` | Implemented |
| 2 | No fabricated evidence | `verification/verify.py` (verdict rules) | `tests/verification/` | Implemented |
| 5 | Structured parser, source locations | `parser/`, `verification/parser.py` | `tests/parser/` | Implemented |
| 6 | Stitch arithmetic engine | `verification/engine.py`, `operations.py` | `tests/verification/` | Implemented |
| 7 | Actual/declared + root-cause propagation | `verification/models.py`, `engine.py` | `tests/verification/` | Implemented |
| 8 | Axioms A1–A12 executable | `verification/axioms.py`, `docs/verification/ENGINE_VERIFICATION_AXIOMS.md` | `tests/axioms/` | Implemented |
| 8 | Independent reference verifier | `verification/reference.py` (zero production imports) | `tests/verification/` | Implemented |
| 9 | Semantic/construction validation | `validation/advanced_checks/`, `semantic/` | `tests/validation/` | Implemented |
| 10 | Gauge/dimensions | `validation/advanced_checks/`, `semantic/dimensions.py`, `gauge.py` | `tests/validation/` | Implemented |
| 11 | Materials/yarn | `validation/advanced_checks/inventory.py`, `semantic/materials.py` | `tests/validation/` | Implemented |
| 12 | Multi-AI review (independent roles) | `ai_review/orchestrator.py` (per-role prompts, per-role provider/model/status/findings), `ai_review/consensus.py` (issue+location matching) | `tests/integration/test_ai_orchestration.py`, `tests/ai_providers/` | Implemented |
| 12 | AI failures recorded, never fabricated | `ai_review/orchestrator.py` (`failed`/`unavailable` per role) | `tests/integration/test_ai_orchestration.py` (partial-failure sims) | Implemented |
| 13 | Adversarial benchmarks | `benchmarks/` (22 hand-derived fixtures), `tests/verification/fixtures/` (42) | `tests/adversarial/` incl. `test_benchmark_integrity.py` (independent recalculation) | Implemented |
| 13 | Expected answers not engine-derived | `benchmarks/manifests/SCHEMA.md`, per-fixture `hand_derivation` | `tests/adversarial/test_benchmark_integrity.py` (zero production imports) | Implemented |
| 14 | PDF quality checks | `validation/publication_quality.py`, `pdf/` | `tests/pdf/` (30 pass; 2 fail on missing NS01 image assets — reported) | Partial |
| 14 | PDF extraction → engine (no silent pass) | `pdf/extraction.py` (limits, honest failure) | `tests/integration/test_entry_point_parity.py` | Implemented |
| 15 | Scoring (100), per-category deductions | `reporting/scoring.py` (explicit `SEVERITY_CAPS`, per-category buckets) | `tests/unit/test_scoring.py`, `tests/unit/test_scoring_categories.py` | Implemented |
| 16 | Machine-only verdicts (3) | `verification/models.py` (`FinalVerdict`), `verify.py`, `release_gate.py` | `tests/verification/test_release_gate.py` | Implemented |
| 16 | Six production entry points on one engine | `verification/entry_points.py`; gate stage `_stage_production_entry_points`; CLI/`api/`/`pdf/extraction.py`/`web /api/verify/batch`/`visualization/export.py`/`timeout.py` | `tests/integration/test_entry_point_parity.py` (full normalized-output parity) | Implemented |
| 16 | Unexecuted entry point ⇒ INCOMPLETE | `verify.py::_stage_production_entry_points` (CHECK_INCOMPLETE) | `tests/verification/test_release_gate.py` | Implemented |
| 16 | Cross-platform CI | `.github/workflows/tests.yml` (ubuntu/windows/macos matrix) | Workflow defined; **only Linux executed in this environment** — Windows/macOS artifacts absent, gate reports INCOMPLETE without them | Partial |
| 17 | Unit/integration/property/regression/timeout tests | `tests/{unit,integration,property,regression,...}` | executed — see final reports | Implemented |
| 17 | Mutation tests | `tests/validation/test_pattern_release_audit.py` (release-gate mutations), fixture-hash integrity test | executed | Partial (engine-op mutations not exhaustively covered) |
| 18 | False-positive control | `semantic/ambiguity.py` (identity-aware), `tests/regression/` | `tests/regression/test_false_positives.py`, ambiguity FP/FN fixtures `amb_06..amb_09` | Implemented |
| 18 | Finding classification preserved | `reporting/findings.py` (no auto-CONFIRMED_ERROR / auto-UNDERSPECIFIED) | `tests/unit/test_findings_normalization.py` | Implemented |
| 19 | API workflows (review, scores, reports, export) | `web/app.py` (+ batch), `application.py`, `visualization/export.py` | `tests/web/`, `tests/integration/` | Implemented (interactive studio UI not re-verified) |
| 20 | Security | `verification/timeout.py`, `verification/limits.py`, `pdf/extraction.py` size/page limits | `tests/verification/`, `tests/integration/test_entry_point_parity.py` | Implemented |

## Notes

- The spec's suggested package names (`core/`, `semantic/`, `reporting/`, `api/`,
  `application.py`, `verification/release_gate.py`) did not exist in the repo; they are
  added as **compositional** modules that reuse the proven implementations above
  (import, not duplicate). See `docs/architecture/REPOSITORY_AUDIT.md` §8–9.
- Historical adversarial fixtures (Abyssal Leviathan, Chrono-Titan, Perfect Deception,
  13-Eyed Celestial Dragon, Classic Amigurumi Bear) are **not** present as original
  source fixtures in this repository. Per spec §3, they are reported as missing in
  `docs/verification/KNOWN_FAILURES.md` and are NOT recreated from memory as approved
  fixtures. The `benchmarks/` corpus contains independently-authored fixtures instead.
- Physical testing is excluded from assessment (spec §1, §24).

## V2 addendum — final reliability correction

| # | V2 requirement | Implementation | Tests | Status |
|---|----------------|----------------|-------|--------|
| V2-1 | Independent stage never silently skips a status disagreement; bucket report (total / fully compared / matching / divergent / unsupported / unexecuted) with documented reasons | `verification/verify.py::_stage_independent`, `_rejection_keys`; `verification/reference.py` underflow = partial execution + VERIFIED_FAIL | `tests/verification/test_independent_no_skip.py` | Implemented |
| V2-2 | Authentic platform evidence: detected OS, runner, CI run/job ids, commit, versions, corpus hash, full test summary, verdict, timestamp; validation rejects missing/invalid/duplicate/stale/mismatched/wrong-platform; local PASS ≠ global PASS | `verification/verify.py` artifact schema v2 + `_validate_artifact` + aggregation + `scope`; `.github/workflows/tests.yml` matrix/upload/aggregate + summaries | `tests/verification/test_platform_evidence.py`, `tests/verification/test_entry_points.py`, `tests/verification/test_release_gate.py` | Implemented (CI matrix executes only in GitHub Actions — not runnable here) |
| V2-3 | Scoring: assessed count/weight%/earned/coverage%/confidence; numeric score separate from verdict; complete PASS only with all required categories; partial ⇒ INSUFFICIENT_INFORMATION; engine not PASS ⇒ no PASS; critical ⇒ no PASS | `reporting/scoring.py` | `tests/unit/test_scoring_categories.py` (1/2/3/6 categories), `tests/unit/test_scoring.py` | Implemented |
| V2-4 | `classify_text` once per review; canonical dedup by (rule ID, classification, source location, evidence, component identity), never message similarity | `application.py`, `reporting/findings.py::_dedupe_deterministic` | `tests/integration/test_application.py`, `tests/unit/test_findings_normalization.py` | Implemented |
| V2-5 | Root-cause identity: schema-guaranteed propagation, stable ids, explicit dependency edges, missing/circular/duplicate roots reported | `reporting/findings.py::_root_cause_identity`, `_validate_collection_roots` | `tests/unit/test_findings_normalization.py` | Implemented |
| V2-6 | PDF quality from REAL page inspection, separate from extraction; missing backend ⇒ INCOMPLETE; synthetic round-trip = extraction only | `pdf/quality.py` | `tests/pdf/test_quality.py` | Implemented |
| V2-7 | Orchestrator independence report (roles, distinct providers/models, failures, missing roles, model IDs, input+result hashes); one model = one distinct model, N executions; min diversity enforced; AI never overrides deterministic | `ai_review/orchestrator.py::_independence_report` | `tests/ai/test_orchestrator_independence.py` | Implemented |
| V2-8 | Benchmarks: production engine compared on every +/− fixture dimension; negatives assert production reproduces failures; fixture hashes validated; missing historical fixtures stay identified; hand_derivation §6 fields corrected | `tests/adversarial/test_benchmark_production_coverage.py`, fixture/manifest update (v2.1.1), `benchmarks/manifests/SCHEMA.md` | same + `tests/adversarial/test_benchmark_integrity.py` | Implemented |
| V2-9 | Release gate: verdict always one of three, precedence FAIL>INCOMPLETE>PASS; report exceptions captured to a valid machine verdict; JSON+MD re-read identical | `verification/verify.py::run_gate`, `_write_reports`, `_verify_report_consistency` | `tests/verification/test_report_failure_protection.py` | Implemented |
| V2-10 | Every feature = implementation + unit + integration + entry-point + documented scope; façade ≠ feature | see `REPOSITORY_AUDIT.md` §10 | suite (see KNOWN_FAILURES §10) | Implemented |
