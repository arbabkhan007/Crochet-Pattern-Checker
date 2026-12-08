# NS 15 — construction revision notes

## Status

**Experimental editorial draft; not test-crocheted, not independently certified, not assessed for product safety.** This is a new design revision: the old 12-stitch simulations, 175 g estimate, size assumptions, formal ledger and editorial score do not validate it. Do not publish or supply as a tested pattern. No physical results or yarn quantities are claimed.

## Changes

- Standard/large base is a provisional 40-stitch tube, chosen as a starting point within the suggested 36–44 range. The target of 7–8 cm stuffed thickness on the standard size is a design goal, not an established outcome. The chain, rounds and seam all use 40; gauge testing may require a different count throughout. The mini remains an 8-stitch DK tube. The standard/large yarn requirement is unknown.
- The original centreline lengths and ideal diameter estimates remain; outside diameter and actual hanging shape depend on the measured tube. A thicker tube is not a guarantee against sagging. Instructions discuss a suitable support or wreath form and planning around a closed form.
- The full-size flower now moves to the next centre stitch between petals and fastens off. Leaf visibility remains a test item. Snowflake arms have ch-3 picots; their closure and finished appearance must be tested. A separate hanging loop and three experimental small motif designs were added for the mini; their fit is not guaranteed.
- UK half treble is abbreviated htr; internal drafting language and the photography claim were removed. Tie-length guidance appears once. The AI cover now explicitly calls its motifs conceptual and not stitch-accurate; it is not a photo of this revision.
- Body text is 10 pt and table cells 8.2 pt (previously 8.8 and 7.05 pt). Identical US/UK rows span both columns. Instruction tables and mini motif paragraphs stay together. The instructions section starts on a fresh page, and bookmarks and two basic, non-scale construction schematics were added. A schematic is **not** a crochet-symbol chart.

## Checks and limitations

The source-bound `verify_ns15.py` checked 18/18 extracted US/UK table pairs after simultaneous token translation and selected count arithmetic, including 40- and 8-stitch abstract tube transitions and the six-arm snowflake. The mini motifs in prose, complete PDF equivalence, physical stitches and attachment mechanics are not fully parsed or proven. `formal_results.json` records source hashes and results. Do not reuse the previous 6/6 editorial score as a score for this new construction.

Both PDFs have selectable text, bookmarks, running page numbers and five whole instruction tables. They have **not** been accessibility-tagged, and no process photographs or stitch-symbol snowflake chart are available. These remain outstanding; the AI illustration cannot serve as a process photograph.

Before publication, independently test-crochet and measure both base sizes and the mini, check 40-stitch gauge and thickness, weigh yarn by size and colour, test all revised motifs and the mini fit, and assess seams, knots, hangers, sag and any form against the actual installation and applicable safety requirements. Record results and revise the pattern and artwork accordingly.

Rebuild with Python and ReportLab: `python deliverables/ns15-construction-revision/build_pdf.py`. Rerun finite checks with pypdf: `python deliverables/ns15-construction-revision/verify_ns15.py`.
