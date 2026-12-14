# NS-01 Publication Cleanup — Re-review

**Deliverables reviewed:** `NS17_US_ONLY/NS01_Hamish_the_Highland_Cow.md` and `NS17_US_ONLY/NS01_Hamish_the_Highland_Cow_US_Terms.pdf`  
**PDF:** 9 pages including illustrated cover; US terminology  
**Status:** The earlier critical table-render defect and key pagination defects are corrected. The PDF is substantially cleaner, but the pattern is **not certified production-ready**: no physical sample has been made or measured, and rights-holder/legal details still need confirmation.

## Changes applied

1. **Markdown tables now render as actual tables.** The renderer tolerates blank lines between Markdown table rows, drops separator rows, uses color bands, and repeats the header row on page continuations. All 10 source tables (94 audited instruction/data rows) appear in the PDF without raw pipe-table syntax.
2. **Page flow improved.** The head and other long tables continue with repeated headings. The ear paragraph no longer breaks mid-sentence. “Finishing & assembly” now starts on page 8 and the complete 9-step sequence stays together. The size note remains with the size table.
3. **Text and typography cleaned.** Standardized NS-01 formatting, range dashes and multiplication signs where used as dimensions/gauge; labeled the `6–8 hours` estimate as not timed; marked dimensions and gauge as unverified; clarified metric/inch notation and copyedited safety/muzzle wording.
4. **Table headers match construction.** The flat scarf table now uses `Step / Row`; the oval table uses `Step / Rnd`; their chain foundations are labeled `Foundation` rather than `Found.`.
5. **Incomplete option removed.** This edition now lists black safety eyes only; the previously advertised embroidered-eye alternative had no complete making directions. Do not advertise embroidery as an included option unless instructions are added and reviewed.
6. **Material scope made explicit.** Existing amounts are labeled unweighed source estimates for the Classic/worsted version. No quantities are invented for DK or bulky versions; the manuscript says those estimates are unverified.
7. **Rights language edited cautiously.** Removed the “photography” ownership claim and added a request to confirm rights in included visual assets. The license still requires rights-holder review (see remaining items).
8. **List text is more extractable.** Bullets are represented in embedded text rather than ReportLab's private bullet encoding.
9. **Cover image is captioned.** It is identified as an AI-generated visual concept, not a photograph of a physically made sample.
10. **Colorways have labeled swatches.** The Ginger, Caramel, Highland black, Cream, and Roan red names appear inside colored boxes; a note says the screen chips are suggestions, not exact yarn-shade matches.

## Re-check results

- Independent count audit: **0 arithmetic problems; 0 unparsed rows**.
- Five-part written check: count audit plus domain isolation, edge lineage, open-boundary, and gauge-band checks returned **0 findings**.
- Crochet-check CLI: **PASS, 0 errors, 0 warnings** on the cleaned Markdown.
- Focused renderer regression tests: **4 passed** (`tests/test_md_to_pdf_renderer.py`), including assertions for all 10 tables / 94 rows and repeated table headings.
- Extracted PDF text scan: **0 UK/British terms, 0 raw table separator rows, 0 list-bullet control characters**.

These are static/text/render checks, not physical tests. The engine's other listed external/vision/hosted services are not run by this check. No physical sample, consumer-safety assessment, measured dimensions, fit, care performance, yarn consumption, marketplace acceptance, or legal enforceability is established.

## Current page map / layout review

| Page | Contents | QA note |
|---:|---|---|
| 1 | Color cover and visual concept | Image has an AI-concept disclaimer; not a sample photograph. |
| 2 | Summary, safety, materials, gauge, abbreviations | Compact but readable; quantities are explicitly unweighed source estimates. |
| 3 | Techniques and head R1–R8 | Actual shaded table; the head table continues to page 4. |
| 4 | Head R9–R16, muzzle, body beginning | Repeated table headings on continuation; no raw Markdown pipes. |
| 5 | Body continuation, belly patch, standard legs beginning | Long tables flow rather than being shrunk to fit. |
| 6 | Standard-leg continuation, short-front legs, ears table | Repeated table headings; leg rows remain legible. |
| 7 | Ear directions, horns, tail, fringe, scarf | Full ear paragraph begins on this page rather than splitting mid-sentence. |
| 8 | Complete assembly sequence, troubleshooting, designer notes | Assembly heading and all nine ordered steps are kept together; designer notes follow the troubleshooting list. |
| 9 | Care, named colorway swatches, size table, terms, safety reminder | The complete size table and final safety reminder remain together on a dense but legible final page. |

## Remaining pre-sale review items

1. **Rights holder:** confirm ownership/permission for manuscript text and generated cover art, and define the actual small-batch quantity limit. The current text directs buyers to ask the shop for its current limit; it does not set a number. Obtain legal review of the license if needed.
2. **Physical sample:** make at least one Classic sample and record yarn/hook, gauge, finished measurements, material weights, fit/stance, assembly usability, care behavior, and any safety-related inspection. Until then, retain the “unverified” qualifiers and do not market measured results.
3. **Other sizes:** the DK and bulky size/yarn amounts and dimensions remain unverified. Do not claim them as tested sizes without sample evidence. The eye size chart is a suggested sizing range; placement for alternate gauges is not physically verified.
4. **Safety / destination market:** the document appropriately avoids claiming ASTM/EN or other compliance. The finished-product seller must independently determine requirements for each market and intended use.
5. **Marketplace / legal:** check current Etsy policies and all listing claims, image rights, pricing, digital file details, and applicable consumer-product requirements before listing.

## Export and print checklist

- [x] A4 layout; consistent running header/footer and page numbers.
- [x] Actual tables, alternating light bands, visible column headers, repeated table header on continuation pages.
- [x] No raw Markdown separators or known lost list bullets in extracted text.
- [x] Headings paired with relevant content; assembly steps remain together; mid-sentence page break corrected.
- [ ] Make a home-print proof at 100% to confirm actual printer margins, color/grayscale contrast, table legibility, and no device-specific clipping.
- [ ] Consider a separate black-and-white printer-saver edition if low-ink printing is a product requirement.
- [ ] Before any future HTML export: use `@page { size: A4; margin: 18mm 16mm 20mm; }`, reserve footer space, `thead { display: table-header-group; }`, `tr { break-inside: avoid; }`, `h1,h2,h3 { break-after: avoid; }`, and `orphans: 3; widows: 3;`. Do not apply `break-inside: avoid` to an entire long round table.
- [ ] In Word export: repeat table header rows, prevent individual rows from splitting, keep headings with following content, enable widow/orphan control, and check Print Preview.

**Verdict:** suitable as a corrected *review draft* for user approval. Not a claim of physical sample validation, legal clearance, safety compliance, Etsy approval, or final commercial readiness.