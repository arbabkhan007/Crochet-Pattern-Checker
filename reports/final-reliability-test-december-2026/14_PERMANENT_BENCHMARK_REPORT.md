# 14 — Permanent benchmark report

## ABYSSAL-LEVIATHAN
Workspace fixture found (untracked): `reviews/abyssal-leviathan/abyssal-leviathan-ORIGINAL.md`, corrected counterpart, supplied review and independent verifier.
- Original SHA-256: `45129609f91c7b71d312c6cf9d0cc1390b5655aa6284bf1d01103b68bd166831`
- Corrected SHA-256: `99f9c4fa11d64a5f7e99f9dfb02d9965747c672ce3342ad1411c47e1d15caeea`
- Engine/CLI version: package reports 1.0.0; checkout HEAD `6ac04dbf882b8ecf27f0516f76212797c60cb7aa` (shallow/grafted); default config.
- Original production CLI: exit1, score50, 2 errors, 1 warning. Findings: ghost-material error; back-post/front-loop orientation error; short-row row-end warning. Output stored in `abyssal-original-checker-output.json`.
- Corrected production CLI: exit1, score25, 3 errors, 1 warning. Findings: “Cranial” named but not started; fasten-off continuation; cinch-shut/closure heuristic. Output stored in `abyssal-corrected-checker-output.json`.
- Supplied standalone verifier: original reports 12 defects; it is project-provided and not approved gold labels. It separately asserts hard math, construction and geometry classes; some judgments are disputed/under-specified in the second-stage review.
- The checker fails to surface key supplied arithmetic defects while emitting at least one material false positive. This discrepancy is material but cannot be scored as approved TP/FP/FN without rubric adjudication.

## CP-ULTIMATE-002 — Chrono-Titan
No canonical source or independently approved labels found in workspace or visible shallow Git history. NOT_RUN.

## CP-ULTIMATE-003 — The Perfect Deception
No canonical source or independently approved labels found in workspace or visible shallow Git history. NOT_RUN.

Metrics: null. No holdout/approved label mapping or duplicate policy exists in this checkout. Do not treat corrected-file output as proof of zero defects.
