# Engine Regression Report

Verdict: **MACHINE_VERIFICATION_INCOMPLETE**

Regression tests: 21/21 passed.

Each corrected defect has an executable regression check:

- [PASS] skip_reports_actual: actual=4 expected=10
- [PASS] consume_is_real: ending=3
- [PASS] multiple_root_cause: upstream=1 downstream=96 downstream_ref_r1=True
- [PASS] multi_root_propagation: roots=['R1', 'R2', 'R3']
- [PASS] dedup_keeps_locations: distinct_locations={'R2', 'R1'}
- [PASS] context_dependent: ending=4
- [PASS] exceptions_not_clean: status=VERIFIED_FAIL findings=10
- [PASS] declared_not_replacing: ending=6
- [PASS] downstream_from_actual: ending=6
- [PASS] comparison_keeps_distinct: count=2
- [PASS] unknown_op_not_passing: status=UNSUPPORTED
- [PASS] timeout_terminates: status=TIMEOUT
- [PASS] no_orphan_processes: orphans=0
- [PASS] windows_spawn_compatible: status=SUCCESS payload=6
- [PASS] diagnostic_findings: findings=1
- [PASS] parser_rejects_malformed: rejected=6/6
- [PASS] independent_parser_separate: own_parser=True no_prod_import=True
- [PASS] parsers_agree_on_valid: agree=40/40
- [PASS] parser_mutation_detected: prod_rejects=True ref_rejects=True
- [PASS] missing_corpus_not_skipped: overall=MISSING_INPUT
- [PASS] patterns_disappearing: before=2 after=1
