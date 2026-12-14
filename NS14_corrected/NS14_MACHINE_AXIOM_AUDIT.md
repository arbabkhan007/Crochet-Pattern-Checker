# NS 14 machine-engine and five-axiom audit

**Audited master:** `NS14_corrected/NS14_Bobble_Snowflake_Tree_Skirt_ETSY_READY.md`  
**Scope:** written text and deterministic arithmetic. No physical sample, fit, safety certification, or marketplace approval is claimed.

## Result

- **Machine engine errors: 0.** The repository CLI exits 0 on the revised candidate.
- **Engine status: NEEDS_REVIEW, score 90, four warnings.** This is not an all-clear: two material-scanner false positives and two legitimate reminders about untested gauge and stand fit remain visible. No warning has been suppressed to force a PASS.
- **Five written-text axioms: PASS**, with Axiom 5 limited to verifying the geometric equation and stated theoretical target. This is not evidence of how real yarn fabric behaves.
- **Arithmetic:** 32/32 growth rounds and all three border closures independently reconcile.
- **Checker maintenance:** the dialect-scope stage now treats an explicitly headed US/UK side-by-side table as two separately labelled columns, while still checking the surrounding prose and still flagging mixed-dialect prose. This removed two false errors. Regression tests were added; existing dialect tests remain passing.

## Reproducible evidence

1. `.venv/bin/crochet-check check --json NS14_corrected/NS14_Bobble_Snowflake_Tree_Skirt_ETSY_READY.md` — exit 0; `NEEDS_REVIEW`, score 90; **0 errors, 4 warnings**. Warnings: material scanner reports `Yarn PER` and `Yarn BUT` from ordinary prose; gauge sample result is not tested; centre opening has not been checked against a stand. The last two are true limitations and deliberately retained.
2. `.venv/bin/python -m pytest tests/test_dialect_dual_columns.py tests/test_stages.py -q` — **28 passed**. New tests cover a valid dual-dialect table and ensure the table does not mask mixed-dialect prose.
3. `python docs/ns14/audit_candidate.py --json` — exit 0; 32 rows; all five named checks true; no issues; stops R14=168/28 scallops, R23=276/46, R32=384/64; theoretical radial gain 0.63662 in/round. `tests/test_ns14_candidate_audit.py` includes a negative control that alters R12's stated count and confirms the audit fails. This script checks written arithmetic and text relationships only.
4. `python docs/ns14/audit_ns14.py docs/ns14/source/ns14_original.txt` — exit 0, 32 rounds, “No arithmetic problems found.” This audits the original plain-text source, not the candidate; see candidate-specific check above. The audit utility still does not parse the Markdown table format.
5. Full repository suite: **466 passed, 10 failed** (at the time run). Failures are unrelated existing NS01 PDF model/content and missing asset failures; golden-manifest source hash (subsequently updated to the reviewed checker change); absent release archives; and repository release inventory mismatch due to NS18 Tavi. This run predates the manifest hash update, so the golden-hash failure is expected to be fixed; the full suite has not yet been rerun after that update. Do not represent the whole repository test suite as passing.
6. PDF regenerated from this candidate with `scripts/md_to_pdf.py`; strict text extraction confirms 10 A4 pages and the certificate appears on page 9. Size 95,630 bytes; SHA-256 `54dec7ad2183889dd99cc1f714e3abf67867ebc7c1fe0274773d0f2110f86a7c`. The certificate page was visually inspected. This is a document build, not an Etsy upload or sample test.

## Five-axiom record

| Axiom | Result | Basis and boundary |
|---|---|---|
| 1 · Count closure | **PASS — written arithmetic** | R2–R32 each consume the prior round's complete count; R1 starts with 12 stitches. 32/32 checked. Does not prove a maker's execution. |
| 2 · Stated-count parity | **PASS — written arithmetic** | Each written operation yields the printed count, 12×N for R1–R32. |
| 3 · Repeat and closure divisibility | **PASS — written arithmetic** | Twelve repeats per growth round; 168, 276 and 384 each divide exactly by the six-anchor border repeat, giving 28, 46 and 64 scallops. |
| 4 · US/UK dialect parity | **PASS — paired-text review** | 32 growth rows plus border operations compared as US/UK equivalents. The checker's dual-column scope logic was repaired and regression-tested; prose remains subject to its normal dialect checks. |
| 5 · Geometric consistency | **PASS — equation only** | At 12 stitches/4 in, each +12-stitch round adds 4 in of circumference. A flat circle's corresponding radius increment is 4/(2π)=0.637 in (1.62 cm); the stated figure is rounded to 0.64 in/1.6 cm. No physical swatch, fabric flatness, finished diameter, or blocking response has been verified. |

The pattern itself now carries this limited, explicit written-pattern certificate. “Five axioms verified” refers only to these defined written checks, never product safety or a finished sample.

## Important non-results

- The checker text parser does not establish reliable round-level counts for this Markdown table. Its zero errors indicate it found no blocking error under its rules, not that it parsed all rows. The separate candidate-specific arithmetic proof supplies count evidence.
- Yarn estimates, physical gauge, centre-opening fit, dimensions, drape, blocking, care performance, flame behavior, and safety compliance remain untested or unassessed.
- The prior single-crochet ladder transcription is not a faithful bobble/double-crochet machine input and is not cited as proof of this pattern.
