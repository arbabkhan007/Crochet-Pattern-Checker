# Final reliability assessment — December 2026

## Verdict: NOT READY

Previous official assessment: **44/100, NOT READY**. Current evidence-based assessment: **37/100**, change **−7 points**. The complete suite is confirmed red at **465 passed, 9 failed**. The production CLI’s run on the available Abyssal pattern fails to report key count defects in the supplied audit while flagging a ghost-material error. Nested-repeat parsing is silently wrong; the stand-alone stitch-count validator mishandles valid contextual rows and retains stale component roots. Do not rely on it for customer-facing certification.

| Category | Weight | Score | Evidence and remaining gap |
|---|---:|---:|---|
| Stitch mathematics | 25 | 11 | Ordinary increase/decrease sequence passes; nested repeat undercounts silently; independent CLI misses supplied math issues; state provenance incomplete. |
| Parser reliability | 15 | 8 | 26 tests pass; nested-repeat and unsupported shorthand probes yield plausible numeric results without required ambiguity. |
| Root-cause/dependency tracking | 10 | 1 | One linear case links; component reset reproduces stale prior root and previous count. |
| Construction validation | 10 | 3 | Assembly/simulation test coverage exists; generalized output misses supplied hub/interface defects. |
| False-positive control | 10 | 2 | Reproduced ghost-material false positive; no approved valid-pattern corpus. |
| Gauge, materials and safety | 10 | 2 | Some geometry tests; integrated claims and safety behavior not established. |
| PDF quality | 5 | 2 | PDF group 25 pass/7 fail; no visual render inspection. |
| Regression testing | 10 | 6 | 465 pass, 9 fail; missing release artifacts and source-contract errors remain. |
| Reporting and AI integration | 5 | 2 | Mocks pass; live AI not run; benchmark/report metrics incomplete. |
| **Total** | **100** | **37** | Not a statistical score; evidence-weighted engineering judgment. |

### Required summary
- Previous score/verdict: 44/100, NOT READY. New: 37/100, NOT READY.
- Regression: 465 passed / 9 failed / 0 skipped / 474 total; two warnings.
- Improved: actual/declared outputs exposed; ordinary increase/decrease sample verified; code-level mock AI paths pass.
- Confirmed defects: nested repeat undercount silently; context warning on resolvable around-round; row `each across` count path false-errors; global root/component state contamination; production CLI misses supplied Abyssal count issues; ghost-material false positive.
- False negatives: observed mismatch against supplied Abyssal audit; not metric-scored.
- Permanent benchmarks: Abyssal run (labels not approved); Chrono-Titan and Perfect Deception not found/NOT_RUN; no precision/recall/F1.
- AI live test: NOT_RUN. PDF release: BLOCKED; 7 PDF failures and 2 missing release archive failures across suite.
- Critical release blockers: arithmetic/parser correctness, component-scoped dependency state, source-compatible PDF model and missing release inputs, permanent approved benchmark fixtures.
- Next milestone: repair parser/context arithmetic and component state with minimal repro tests, then rerun all tests; independently adjudicate/curate benchmark labels before measuring performance. No repairs were made in this assessment.

Documentation does not confer readiness. Confirm uncertainty and missing support explicitly; never award PASS based on unparsed operations.
