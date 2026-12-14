# NS 14 Etsy preparation and verification report

**Status: printable review draft; centre-ring/R1 fit is unresolved and requires a physical swatch before release. Not an Etsy policy approval.** The original input `docs/ns14/NS14_corrected.md` and its revision history were preserved. The clean candidate is `NS14_Bobble_Snowflake_Tree_Skirt_ETSY_READY.md`.

## Work completed
- Prepared a sales-copy candidate from the supplied printer-saver pattern; removed the internal “Revision notes — delete before publishing” section, replaced the stale fixed-page contents claims with a page-neutral contents list, clarified that the download is a digital pattern, and removed unverified claims that blocking will remove cupping.
- Kept the 32-round ladder and all printed counts unchanged. Kept yarn estimates explicitly labelled as rough/unweighed; did not promote them to tested quantities.
- Created a black-and-white A4 PDF with the repository Markdown-to-PDF renderer; the verification record explicitly marks the centre-ring/R1 geometry interface review required pending a physical swatch.
- Added an Etsy listing draft with title, description, draft search terms, product scope and prominent no-sample/no-guarantee disclosures.
- Created three direct page-image previews from the generated PDF. These show PDF pages only, not a crocheted sample.

## Evidence run
1. `python docs/ns14/audit_ns14.py docs/ns14/source/ns14_original.txt` — exit 0; extracted 32 rounds; no arithmetic problems; bobble cadence R5, R8, R11, R14, R17, R20, R23, R26, R29, R32; size stops R14=168/28 scallops, R23=276/46, R32=384/64.
2. `python docs/ns14/audit_candidate.py --json` — candidate-specific deterministic audit; all 32 growth counts and US/UK pairs reconcile, with closure counts 28/46/64. Four written checks pass; centre-ring/R1 geometry is explicitly REVIEW_REQUIRED until swatched. A negative-control pytest checks that a changed count is detected.
3. `.venv/bin/crochet-check check --json docs/ns14/source/ns14_checker_transcription.txt` — exit 0; PASS_WITH_WARNINGS, score 90, 0 errors and 1 warning. Warning: “Round 2: 12 to 24 stitches doubles the count in one round.” This is the known hardcoded 12→24 amigurumi heuristic; it is a false positive for this double-crochet circle. Do not alter R2 to appease it.
4. `.venv/bin/crochet-check check --json NS14_corrected/NS14_Bobble_Snowflake_Tree_Skirt_ETSY_READY.md` — exit 0; score 90; 0 errors, 4 warnings; overall `NEEDS_REVIEW`. A narrowly scoped dialect parser fix now treats clearly labelled paired US/UK tables as separate dialect columns; 30 targeted regression tests pass including the new dual-column tests and golden source-integrity check. Warnings: two BOM scanner false positives (“PER”/“BUT”) and two true reminders that no sample gauge or stand fit is recorded. Do not call this overall engine status PASS.
5. PDF build: generated `NS14_Bobble_Snowflake_Tree_Skirt_PRINTABLE.pdf`, 10 A4 pages, 97,679 bytes. Strict text extraction confirmed all pages and R1–R32; the written-pattern verification record is on page 9 and marks the centre-ring interface REVIEW_REQUIRED. The cover, table page, certificate page and page contact sheet were inspected. Instruction tables remain dense; print at 100% and have a human tester confirm readability before launch.

## Publication cautions
- No complete skirt was crocheted, blocked, weighed, or fitted to a stand in this work. Size ranges and yarn quantities are disclosed planning estimates. Do not market these as measured or guaranteed.
- Safety text is advisory and does not certify fire resistance, electrical safety, product compliance, fit, or child suitability.
- No listing image depicts a finished sample. The supplied previews are page screenshots; use them as digital-file previews only. Any future generated imagery should be labelled accurately and checked against current marketplace requirements.
- This review checks written arithmetic and output-file structure, not copyright ownership, legal enforceability of licence terms, tax, Etsy taxonomy, current SEO limits, pricing, or marketplace approval. Verify those in the seller account and applicable jurisdiction.
- The repository's NS14 build scripts reference cover/detail art that is absent in this checkout. The neutral printable was generated with the general renderer rather than claiming that missing-asset branded PDF pipeline passed.

## Recommended final gate
Make at least one mini sample, record actual blocked diameter/opening and yarn by colour, inspect the spokes/border and stand clearance, print the PDF at 100%, and obtain an independent crocheter's usability review. Then update only claims supported by those measurements, inspect every final page, and test-upload the exact PDF through Etsy's current digital-download flow.
