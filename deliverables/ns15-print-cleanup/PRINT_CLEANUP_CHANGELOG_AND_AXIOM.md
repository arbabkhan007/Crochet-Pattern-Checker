# NS 15 — print cleanup and scoped re-score

## Patch changelog

**Already correct in the supplied comprehensive colour PDF and source:** optional mini tube uses DK (#3) and a 3 mm hook; the colour cover says “AI-generated illustration with graphic motif overlay — not a photograph of a test-crocheted physical sample” and bears the AI GENERATED label; the stitch mappings are US sc = UK dc, US dc = UK tr and US hdc = UK half treble; the requested hashtag is #NovalityWreath. The source and extracted PDF text contained no literal `$` or `~` math delimiters. The source Markdown was retained unchanged.

**Changed now:** replaced the running footer's middle dot with the requested `NS 15 | <page>` form; kept each complete US/UK instruction table together and reserved room for its heading and, where applicable, its section introduction. The sizes table was already kept together. Rebuilt colour and printer-saver editions. The cover intentionally has no running footer; numbering begins with `NS 15 | 2` on page 2.

## AXIOM-style editorial re-score (physical testing excluded)

This is a task-specific checklist, not an independent AXIOM certification or a proof of crochet correctness. **6 of 6 specified print/editorial checks pass within the limits stated below.** All physical-test criteria are excluded, not assumed to pass.

| Check | Result | Evidence / limits |
|---|---|---|
| Mini materials | PASS | DK (#3) and 3 mm present in source and PDFs; suitability and gauge untested. |
| Artwork disclosure | PASS | Colour cover has AI GENERATED and the stated AI-generated/non-photo caption; printer-saver has no cover artwork. |
| Math markup and stitch terminology | PASS | No `$` or `~` in source or extracted PDF text; 18/18 extracted US/UK instruction pairs agree after token mapping. This is not a full natural-language or visual glyph proof. |
| Tables and page bands | PASS | Five complete instruction tables and the sizes table are held together; oversized instruction tables cause a build error. Extracted text was checked against header/footer bands on all interior pages of both seven-page PDFs. Other body paragraphs may reflow across pages. |
| Footer and hashtag | PASS | All interior pages have `NS 15 | <page>`; cover omitted by design. #NovalityWreath appears in source and both PDFs. |
| Draft status | PASS | Both editions explicitly retain editorial-draft / not-test-crocheted warnings. |

**Overall pattern status: REVIEW REQUIRED.** This score says nothing about physical construction, snowflake closure, motif fit, yarn usage, hanger strength, product safety or compliance. The previous A1–A6 ledger in `../ns15-comprehensive/AXIOM_LEDGER.md` documents broader arithmetic checks and unresolved warnings; this print cleanup does not resolve them. No physical measurements or test results were created.

Rebuild and rerun the scoped checker with Python, ReportLab and pypdf: `python deliverables/ns15-print-cleanup/build_pdf.py` then `python deliverables/ns15-print-cleanup/verify_ns15.py`. The checker verifies selected source and PDF content, not exhaustive PDF/source equivalence. `formal_results.json` records its latest results.
