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

Subsequent NS-01–17 review revisions are described below. Existing wording and measurements in the source may still contain unresolved issues; a targeted edit is not a complete correction of that pattern. Per-pattern reminders in the files identify some, not all, of those issues.

## NS-01–04 review revision

Applied the supplied placement and contradiction review to the first batch. **NS-04 Coco is a construction redesign:** the previous diagonal crocheted leg joins were removed; the body has ordinary increase rounds and four equal eight-round legs are sewn on after pinning a provisional front/back layout. This sacrifices crochet-on leg attachment and must be test-crocheted and balanced before use. Coco’s muzzle and ears now use provisional clearance checks; the 52 mm gauge and 30 g yarn amount are unverified estimates. NS-01 has provisional muzzle/neck clearance and a consistent R6 hoof colour change; NS-02 has a proposed short-end wing attachment, optional-hat yarn, corrected leaf/hem wording and fit checks; NS-03 clarifies the surface-worked fin, foot orientation, gill crowding and gauge. The review’s speculative alternative dimensions and yarn use are not presented as measurements.

The targeted executable `check_review_ns01_04.py` confirmed Coco’s new body transitions R4 18→24, R5 24→30, R6 30→36, R10 36→32 and R11 32→36, plus selected source references. It does **not** recheck every count in the four patterns, verify seam topology or establish physical placement. The supplied review's broad arithmetic assessment has not been independently validated in full. The previous wording “no other stitch tables were changed during this grouping” applies to the original grouping, not this new NS-04 redesign.

## NS-05–08 review revision

- **NS-05 Duck:** body/waist stuffing now precedes an unstuffed-head face pause; head stuffing follows it. Added proposed eye/beak placement, a smaller-head face route, a separately labelled six-stitch wing closure and the review's wing-size calculation as an unmeasured estimate. Updated DK wording and embroidery starting guidance.
- **NS-06 Momo:** clarified the R9 eye pause and counted joining sc in the ear, centred the face on the long side, and labelled the smaller-base dimensions as idealised estimates. Markings are moved provisionally toward the base and must be checked on a sample.
- **NS-07 Trio:** retained the original worsted/3.5 mm route, but removed the unsupported metreage and treated its 3.5 mm stitch width and every size as unverified. A different hook or yarn does not determine gauge by itself; no new 4.5 mm measurement or finished size is asserted. Clarified Sunny's extra uncounted join and proposed Waddle/Spud layout checks, including how to finish a chest patch extending into rounds not yet worked at the R9 pause.
- **NS-08 Ember:** removed nominal leg-height claims, described a provisional posed-leg check and up-the-side wing placement with a clear spike route, proposed raising the eye line and pinning the snout clear of the neck, and made wing turns explicit. The head instructions require making the snout in advance for the R8 clearance check.

The face positions, wing routes, mini dimensions and gauge assumptions are **paper proposals, not made-sample results**. `check_review_ns05_08.py` checks selected source fragments and a few count calculations (duck smaller-head closure, Momo's ear, Sunny's petals and Ember's wing); it does not independently verify every row, physical appearance, geometry or safety.

## NS-09–12 review revision

- **NS-09 Shelby:** the small underside uses the proposed 24-anchor symmetric distribution, producing 35 counted stitches. The **previous large underside already consumed 42 anchors and produced 53**, not 41 and 53: its plain runs total 7+8+7+8+7 = 37, plus five cluster anchors = 42; the four-stitch head and four three-stitch flippers produce 16 cluster stitches, yielding 37+16 = 53. Appending the suggested extra sc would consume 43 anchors and produce 54, so it was not applied. Instead a paper-only symmetric alternative redistributes the existing 37 plain sc as 8, 8, 7, 7, 7; it still consumes 42 and produces 53. The rough 6 m allowance is an untested estimate, not a measurement or a universal stitch-consumption law.
- **NS-10 Willow:** the proposed 21-round unstuffed ears replace the 11-round version; longer length and drape need a sample. Added an untested 80 g / roughly 180 m shopping reference, removed the old total-length claim, and clarified the corner-attached style and seam path through solid stitches. Verify fabric, seam and actual yardage.
- **NS-11 Gnome:** revised yarn-use numbers are untested estimates; beard and face bands wrap the back. Eye positions 13 and 17 of R15 are a starting point with three stitches between, not guaranteed alignment with R14's bobble in a spiral; inspect the actual fabric.
- **NS-12 Tree:** the suggested 25 g is an untested estimate. The insert is traced at R9 and a flexible insert tried at R14 only if it fits without damage. A rigid disc may need to be inserted at R9 or omitted. Flexible plastic does not automatically make the finished item safe or washable.

`check_review_ns09_12.py` independently counts the small and large Shelby anchors, the prior large round and the rejected extra stitch, the revised ear and selected blanket arithmetic, plus 44 NS-11/12 US/UK table pairs by lexical substitution. These limited checks do not prove all stitch instructions, symmetry of worked fabric, fit, yarn requirements, strength or safety. All placement changes remain provisional until complete samples are made.

## NS-13–17 review revision

- **NS-13:** snowflake R2 no longer adds a second closure slip stitch; the hanger uses the middle tall stitch with US/UK wording. Clarified the star join and unweighed yarn allowances. Snowflake and hanger workability require samples.
- **NS-14:** the CC share is now an unweighed 46–56% planning range; clarified wrong-side tail weaving, closed-centre installation and border start, and removed the customer-facing internal revision-notes section. Flatness and fit are untested.
- **NS-15:** clarified seam needle path, cord around the tube cross-section, gauge and narrow mini warnings; retained the 8-stitch mini rather than claiming a 12-stitch alternative works. These changes are applied to the NS-15 text **in this collection batch**. The separate `ns15-from-scratch` standalone PDF and Markdown are an earlier version and have not been rebuilt with these changes.
- **NS-16:** added AC-to-MC return after the heel, moved the hanging loop to cuff R1, clarified toe closure and added provisional accent allowance and loaded-spacing test. The heel pickup and hanger still need physical testing.
- **NS-17:** clarified colour-change timing for goat and lamb limbs, provisional muzzle position, ear edges, open lamb tail, neck stuffing, sash fit and optional eye hardware. None has been physically validated.

`check_review_ns13_17.py` checks selected text, NS-13's six-arch abstract anchor sequence, all 32 NS-14 growth-row counts and lexical UK equivalents, NS-14 border divisibility, and NS-16's 23-to-20 pickup arithmetic. It is not a complete parser or a physical, textile or safety test. Colour shares and yarn quantities are planning estimates, not measured values.

## Audit scope and next steps

The earlier table scan parsed 530 of 553 narrowly defined candidate rows; 23 were unsupported and some patterns were outside its recognized table format. Those results are not whole-pattern passes. Selected follow-up arithmetic and approximate stitch-anchor visualizations also did not establish real fabric shape, full construction or safety. Independently review all instructions, variants and assembly, then have complete samples test-crocheted, measured, weighed and assessed for their intended use and market.

For reproducibility, run `python deliverables/collection-editorial-batches/build_batches.py` from the repository root. It reads `source_original.txt` and the tracked `deliverables/ns15-from-scratch/NS15_Fresh_Draft.md`, applies the targeted edits in `review_ns01_04.py`, `review_ns05_08.py`, `review_ns09_12.py` and `review_ns13_17.py` and regenerates the four batch files. Source collection SHA-256: `5a582dad05b0e92ca6990a026963f5702c6c5231bb065e9a22d023a4e34a5fe9`.
