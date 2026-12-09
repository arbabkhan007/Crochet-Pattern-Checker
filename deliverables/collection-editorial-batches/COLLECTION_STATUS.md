# Collection status and correction notes

## What these files contain

The 17-pattern editorial collection is grouped into four Markdown files: NS-01–04, NS-05–08, NS-09–12 and NS-13–17. Each file contains the complete patterns in its range, with an opening status note and a pattern-specific review reminder. NS-15 is the newer 40-stitch fresh editorial draft; the other patterns come from the supplied 17-pattern editorial revision in `source_original.txt`.

**These are working editorial drafts, not fully corrected, test-crocheted, AXIOM-certified, error-free or safety-certified patterns.** They contain targeted wording corrections; many instructions and all actual finished samples remain to be reviewed. Do not publish or supply based on this compilation alone. Measurements, yarn quantities, ages, care claims, construction, fit and product safety require evidence from actual samples and applicable independent assessment.

## Targeted edits made for these batches

- **NS-01 Hamish:** clarify matching the open body edge to the closed head's surface and pin the muzzle/neck before sewing; replace the instruction to over-stuff the base with firm stuffing without forcing stitches apart. Fit remains untested.
- **NS-02 Halloween minis:** make Pip's round-6 gauge check a separate sample so the actual face can be embroidered before stuffing; dimensions remain estimates.
- **NS-04 Coco:** remove unsupported millimetre elevations from the leg troubleshooting note; check balance on a sample.
- **NS-07 Trio:** distinguish unworked stitches *between* Spud's eye posts from centre-to-centre spacing. Four or five intervening stitches are a provisional starting point; the original intended spacing and physical fit are unresolved.
- **NS-08 Ember:** treat assembled dimensions as untested targets rather than using sums of flat row depths as finished measurements; add a snout/neck clearance check.
- **NS-10 Willow:** replace the absolute “no removable parts” listing claim with “no intentionally detachable parts,” while noting that sewn parts can detach if seams fail. This is not a safety claim.
- **NS-14 tree skirt:** confine the repeat-growth rule to R2 onward and replace the previous blanket “verified correct” claim with a limited-review warning.
- **NS-15 wreath:** use the latest fresh NS-15 rewrite, not the older 12-stitch draft. The 40-stitch tube, mini designs, hanger and estimated yarn use are provisional.
- **NS-17 goat/lamb:** distinguish the unmeasured 16–18 cm target from flat-row arithmetic, which cannot prove or disprove assembled height.

No other stitch tables were changed during this grouping. Existing wording and measurements in the source may still contain unresolved issues; a targeted edit is not a complete correction of that pattern. Per-pattern reminders in the files identify some, not all, of those issues.

## Audit scope and next steps

The earlier table scan parsed 530 of 553 narrowly defined candidate rows; 23 were unsupported and some patterns were outside its recognized table format. Those results are not whole-pattern passes. Selected follow-up arithmetic and approximate stitch-anchor visualizations also did not establish real fabric shape, full construction or safety. Independently review all instructions, variants and assembly, then have complete samples test-crocheted, measured, weighed and assessed for their intended use and market.

For reproducibility, run `python deliverables/collection-editorial-batches/build_batches.py` from the repository root. It reads `source_original.txt` and the tracked `deliverables/ns15-from-scratch/NS15_Fresh_Draft.md`, applies the targeted edits and regenerates the four batch files. Source collection SHA-256: `5a582dad05b0e92ca6990a026963f5702c6c5231bb065e9a22d023a4e34a5fe9`.
