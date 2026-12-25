# Engine Verification Axioms

Verdict: **MACHINE_VERIFICATION_INCOMPLETE**

Machine-checkable axioms for crochet stitch arithmetic and validation. Each axiom is evaluated by `src/crochet_checker/verification/axioms`-driven code (`engine.py`) and must be executable, not a prose assumption.

## Axiom index

| ID | Statement |
|----|-----------|
| A1 | Stitch conservation with separated quantities: remaining_input_after = remaining_input_before - consumed_input; produced_output = sum(operation outputs); next_round_working_count = produced_output (never remaining + produced). |
| A2 | Increase semantics: consume 1, produce 2, net +1 (generalized). |
| A3 | Decrease semantics: consume 2, produce 1, net -1 (generalized). |
| A4 | Repeat semantics: total = per-repeat × N; no silent discard at boundaries. |
| A5 | Round closure: a closed round consumes exactly the available stitches. |
| A6 | Declared count consistency: declared ending = calculated ending. |
| A7 | Dependency integrity: downstream receives actual (not declared) predecessor ending. |
| A8 | Root-cause integrity: derived errors retain upstream root-cause identifiers. |
| A9 | Unsupported-operation safety: unknown ops yield explicit UNSUPPORTED, never PASS. |
| A10 | Determinism: identical inputs/config yield identical normalized results. |
| A11 | No false success: exceptions/timeouts/parse failures are never a clean result. |
| A12 | Source traceability: every finding carries source, rule, evidence, calculation. |

Engine version: 1.0.0-machine-verified  Axiom version: 1.0.0


## Axiom evaluation (this run)

| Axiom | Result | Detail |
|--------|--------|--------|
| all_applicable_axioms_pass | PASS | evaluated=440 PASS=299 FAIL=8 NOT_APPLICABLE=133 NOT_VERIFIED=0 |
| A10_determinism | PASS | 42 fixtures bit-identical across 3 runs |

Expected vs unexpected failures: a negative fixture is a verification SUCCESS only when its expected failure matches an independently-derived specification (see corpus integrity report). An UNEXPECTED axiom failure is always reported as a failure and is never relabeled a success.
