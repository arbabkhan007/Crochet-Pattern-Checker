# NS 15 — buyer-facing detail and printer-saver revision

**Status: experimental editorial draft, not test-crocheted or safety certified.** Do not treat the pattern, estimates, knots or diagrams as tested. The previous revision's estimates and scores are not validation of this one.

## What changed

- The door hanger now wraps twice around the whole tube, is secured at the back and has a separate closed loop for the hook; the materials list calls for extra cord for the loop, knots and tails. Actual cord length and load capacity remain unverified. Assess the cord, knots, hook and complete installation for the real item.
- Added the requested rough **base-yarn shopping estimates**, 150–200 g standard and 200–300 g large. These are user-supplied, untested figures, not measured quantities. Decorations and stuffing are additional. Buy conservatively and weigh samples before relying on them.
- Added an approximately 90 cm sewing tail, with fit to be checked; added bow-tail fasten-off and specified sewing the band's first-row edge to its final-row edge.
- Mini motifs use sport/fine (#2) yarn and a 2.5 mm hook as untested starting points; complete US and UK versions are written out. The older draft-history note was removed.
- Replaced the old motif artwork with AI-generated yarn artwork; it depicts no finished sample. Reworded the cover to remove the claim that the ring was measured. The colour cover explicitly discloses the AI artwork.
- Improved the schematic to show the separate hanger loop and two wraps, plus six snowflake arches and six picot points. It is not a stitch-symbol chart or an engineering/load diagram.
- Tightened the flow, kept the terms sections together and made the printer-saver diagrams monochrome. The colour edition is 9 pages and printer-saver 8, both with bookmarks. Body type is 10 pt in colour and 9.3 pt in printer-saver; table type is 8.2 and 8 pt respectively. Both editions use the same source text, though page wrapping differs.

## Verification and remaining work

The source-bound finite checker tests 18/18 extracted US/UK table pairs and limited arithmetic. A separate text check verifies the three new inline mini US/UK pairs. PDF checks cover page bands, five complete instruction tables, the full size table, footers, bookmarks, and monochrome drawing and text colours in the printer-saver. These checks do not prove complete PDF/source parity, physical stitch topology, hanger strength, yarn amounts, size or safety.

Make and measure complete standard, large and mini samples; weigh yarn by colour; test motif fit and construction, seams and hanging systems; and assess applicable safety requirements before supply. Process photographs, a crochet-symbol chart and accessibility tagging remain unavailable.

Rebuild with ReportLab: `python deliverables/ns15-buyer-revision/build_pdf.py`; then check with pypdf: `python deliverables/ns15-buyer-revision/verify_ns15.py`. `formal_results.json` contains the source and colour-PDF hashes for the latest run.
