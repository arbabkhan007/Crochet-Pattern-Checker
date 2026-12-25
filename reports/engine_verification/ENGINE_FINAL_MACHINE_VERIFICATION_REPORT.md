# Final Machine Verification Report

Verdict: **MACHINE_VERIFICATION_INCOMPLETE**

Scope: self-platform only: this run verified linux alone; the cross-platform matrix (linux/windows/macos) was NOT executed here — a local PASS is never presented as a global cross-platform release PASS

Engine version: 1.0.0-machine-verified
Axiom version: 1.0.0
Verification timestamp: 2026-12-25T10:00:00.085819+00:00

## Metrics (objective, reported separately)

- axiom_compliance_pct: 97.39
- independent_arithmetic_agreement_pct: 100.0
- canonical_regression_pass_rate: 100.0
- cross_entry_point_consistency_pct: 100.0
- corpus_verification_coverage: 100.0
- deterministic_reproducibility_rate: 100.0
- supported_operation_coverage_pct: 57.89
- unknown_operation_rejection_pct: 100.0
- execution_reliability: 100.0
- metric_completeness: VERIFIED

## Counts

- corpus_fixtures: 42
- corpus_verified_pass: 42
- axiom_evaluations: 440
- axiom_pass: 299
- axiom_fail: 8
- axiom_not_applicable: 133
- axiom_not_verified: 0
- independent_total: 39
- independent_agree: 39
- independent_mismatch: 0
- independent_corpus: 42
- independent_fully_compared: 39
- independent_divergent: 0
- independent_unsupported: 1
- independent_unexecuted: 2
- independent_reference_errors: 0
- independent_engine_crashes: 0
- independent_coverage_pct: 92.86
- independent_disagreements: [{"fixture_id": "fx_16_unsupported", "kind": "both-unsupported", "detail": "both engines UNSUPPORTED \u2014 coverage recorded, excluded from agreement (rule 4)"}, {"fixture_id": "fx_63_malformed_bracket", "kind": "both-reject-agree", "detail": "both EXECUTION_ERROR with matching error classification/locations \u2014 no execution to compare (not a verified match)"}, {"fixture_id": "fx_64_malformed_token", "kind": "both-reject-agree", "detail": "both EXECUTION_ERROR with matching error classification/locations \u2014 no execution to compare (not a verified match)"}]
- cross_entry_checked: 42
- production_entry_points_total: 6
- production_entry_points_executed: 6
- regression_total: 21
- regression_passed: 21
- regression_failed: 0
- determinism_fixtures: 42

## Platform status

- linux: VERIFIED_PASS
- windows: NOT_VERIFIED
- macos: NOT_VERIFIED

## Checks

- [PASS] corpus/corpus_integrity: 42/42 pass
- [PASS] fixture_schema/schema_validation: 42 fixtures schema-valid
- [PASS] axioms/all_applicable_axioms_pass: evaluated=440 PASS=299 FAIL=8 NOT_APPLICABLE=133 NOT_VERIFIED=0
- [PASS] independent/reference_agreement: corpus=42 fully_compared=39 matching=39 divergent=0 unsupported=1 unexecuted=2 ref_errors=0 engine_crashes=0 (invariant: total = matching + divergent + unsupported + unexecuted + ref_errors + engine_crashes -> holds)
- [PASS] canonical/engine_vs_fixture: 42 fixtures
- [PASS] cross_entry_point/api_vs_isolated_process: 42 fixtures agree on complete normalized traces across in-process API and spawned process
- [PASS] production_entry_point/cli: complete normalized output parity (VERIFIED_PASS)
- [PASS] production_entry_point/python_api: complete normalized output parity (VERIFIED_PASS)
- [PASS] production_entry_point/pdf_extraction: complete normalized output parity (VERIFIED_PASS)
- [PASS] production_entry_point/web_batch: complete normalized output parity (VERIFIED_PASS)
- [PASS] production_entry_point/visualizer_export: complete normalized output parity (VERIFIED_PASS)
- [PASS] production_entry_point/process_isolated: complete normalized output parity (VERIFIED_PASS)
- [PASS] root_cause/multiple_root_cause: upstream=1 downstream=96 downstream_ref_r1=True
- [PASS] root_cause/multi_root_propagation: roots=['R1', 'R2', 'R3']
- [PASS] regression/skip_reports_actual: actual=4 expected=10
- [PASS] regression/consume_is_real: ending=3
- [PASS] regression/multiple_root_cause: upstream=1 downstream=96 downstream_ref_r1=True
- [PASS] regression/multi_root_propagation: roots=['R1', 'R2', 'R3']
- [PASS] regression/dedup_keeps_locations: distinct_locations={'R2', 'R1'}
- [PASS] regression/context_dependent: ending=4
- [PASS] regression/exceptions_not_clean: status=VERIFIED_FAIL findings=10
- [PASS] regression/declared_not_replacing: ending=6
- [PASS] regression/downstream_from_actual: ending=6
- [PASS] regression/comparison_keeps_distinct: count=2
- [PASS] regression/unknown_op_not_passing: status=UNSUPPORTED
- [PASS] regression/timeout_terminates: status=TIMEOUT
- [PASS] regression/no_orphan_processes: orphans=0
- [PASS] regression/windows_spawn_compatible: status=SUCCESS payload=6
- [PASS] regression/diagnostic_findings: findings=1
- [PASS] regression/parser_rejects_malformed: rejected=6/6
- [PASS] regression/independent_parser_separate: own_parser=True no_prod_import=True
- [PASS] regression/parsers_agree_on_valid: agree=40/40
- [PASS] regression/parser_mutation_detected: prod_rejects=True ref_rejects=True
- [PASS] regression/missing_corpus_not_skipped: overall=MISSING_INPUT
- [PASS] regression/patterns_disappearing: before=2 after=1
- [PASS] timeout/timeout_terminates: status=TIMEOUT
- [PASS] timeout/no_orphan_processes: orphans=0
- [PASS] timeout/windows_spawn_compatible: status=SUCCESS payload=6
- [PASS] determinism/all_fixtures_deterministic: 42 fixtures
- [PASS] axioms/A10_determinism: 42 fixtures bit-identical across 3 runs
- [PASS] release_artifacts/canonical_axiom_doc: docs/verification/ENGINE_VERIFICATION_AXIOMS.md
- [PASS] release_artifacts/fixture_corpus: /home/user/cpc_full/tests/verification/fixtures
- [INCOMPLETE] platform/all_required_platforms_present: missing artifacts: ['windows', 'macos'] (self-platform node run; the cross-platform matrix is enforced by the aggregate job — this run's local PASS is never a global release PASS)
