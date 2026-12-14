# 09 — False-negative report

No false-negative population rate or recall calculated; no approved exhaustive label rubric exists.

## Observed misses in production checker output
Abyssal original’s standalone verifier and supplied review document core count contradictions at Cranial R19, Body R15–16 and Fin Row4. Running the production CLI on the exact original returns only two errors (ghost materials, post-stitch orientation) and one warning (short-row row-end count). The machine-readable output contains no finding for those four count/root issues. This is strong evidence the exposed CLI path does not execute or surface the same deterministic operation-level arithmetic as the standalone verifier. Because supplied review labels are not independently approved, this is reported as an observed discrepancy, not benchmark FN metrics.

Nested repeat and unsupported shorthand probe produces a plausible numeric count without warning (details `06_PARSER_ADVERSARIAL_REPORT.md`), creating a risk of undetected wrong counts. Contextual “each st around” warning handling is inaccurate in the other direction.

The corrected Abyssal file was also run; it still returns three error heuristics, illustrating possible false positives, but no independent assessment of all corrected text was performed. TP/FP/FN are null/not computed.
