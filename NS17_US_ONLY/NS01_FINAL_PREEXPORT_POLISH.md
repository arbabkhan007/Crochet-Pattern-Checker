# NS-01 Final Pre-Export Polish

Reviewed the current 9-page US-terms Hamish PDF and its cleaned Markdown source. The cleaned copy and regenerated PDF are included alongside this report. This is an editorial/layout pass, not physical sample validation or legal/safety approval.

## 1. Must-Fix Text & Table Edits

The following edits are applied in the cleaned manuscript and regenerated PDF.

### Page 9 — Named colorway swatches

**Current text before polish:**
> Ginger · Caramel · Highland black · Cream · Roan red

**Replacement:**
> Five labeled color chips: Ginger, Caramel, Highland black, Cream, and Roan red.

The PDF displays these as colored boxes with the names inside. The caption states that the swatches are visual suggestions, not exact yarn-shade matches.

### Page 2 — Time and finished-size claims

**Current text before polish:**
> US terms · Intermediate · 6–8 hours — Design Code NS-01

**Replacement:**
> US terms · Intermediate · estimated 6–8 hours (not timed) — Design Code NS-01

**Current text before polish:**
> FINISHED SIZE About 15 cm (6 in) sitting in worsted weight. A 70 mm wide body and a 70 × 67 mm head.

**Replacement:**
> ESTIMATED FINISHED SIZE 15 cm (6 in) sitting in worsted weight; body width about 70 mm; head about 70 × 67 mm. These dimensions are not sample-verified.

This preserves the source estimates without presenting them as sample measurements.

### Page 2 — Safety wording

**Current text before polish:**
> ...it can release a small part: reach through the open head and lock each washer firmly from the inside BEFORE stuffing and closing the head (Rnd 16)... The horns, ears, muzzle, legs and tail are sewn on, and the fringe and tail are knotted yarn...

**Replacement:**
> If an eye, washer, or surrounding stitch fails, it can release a small part. While the head is open, press each washer firmly into place from the inside before stuffing and closing the head at Rnd 16; then check each eye and its surrounding fabric by hand. The horns, ears, muzzle, and legs are sewn on; the fringe and tail are secured with knots. Sew every seam twice, weave in ends at least 5 cm, and secure every knot.

This removes the inaccurate implication that the tail is sewn on and replaces all-caps emphasis with clear sentence structure.

### Page 2 — Gauge and US/metric notation

**Current text before polish:**
> Gauge in Yarn A: 11 sc × 12 rounds = 5 cm (2 in). Not critical, but loose tension lets stuffing show - drop half a millimetre if your fabric is gappy.

**Replacement:**
> Written gauge target using Yarn A: 11 sc × 12 rounds = 5 cm (2 in); not sample-verified. Gauge is not critical, but loose tension can show the stuffing. If the fabric is too open, try a hook 0.5 mm smaller.

The manuscript now uses US spelling (“millimeter” is rendered as the SI symbol `mm`) and does not imply a gauge swatch was physically verified.

### Pages 5 and 7 — Table header matches construction

**Oval table header / foundation row before:**
> `Rnd` / `Found. | ch 9`

**Replacement:**
> `Step / Rnd` / `Foundation | ch 9`

**Scarf table header / foundation row before:**
> `Rnd` / `Found. | ch 61`

**Replacement:**
> `Step / Row` / `Foundation | ch 61`

The scarf’s flat-worked rows remain `Row 1` and `Row 2`. Round-based pieces retain `Rnd`. All rounds/rows remain individual rows; no multi-round instructions were merged.

### Page 4 — Muzzle wording

**Current text before polish:**
> The muzzle FACE is about 35 mm across ... the RIM it sews by is about 26 mm ... Add a whisper more stuffing...

**Replacement:**
> The muzzle face is about 35 mm across; the sewn rim is about 26 mm and spans roughly six head rounds. Pin the top edge just below the eyes at Rnd 10 and let the lower edge fall at Rnds 15–16 near the chin. Center the muzzle so its face is slightly wider than the eye spacing. Sew about three quarters of the rim with small whip stitches, add a small amount of stuffing, then embroider the nostrils and mouth.

This distinguishes the visible face from its smaller sewn rim and replaces informal all-caps wording.

### Page 9 — Size table notation

**Current values before polish:**
> `~12 cm`, `~15 cm`, `~21 cm`

**Replacement:**
> `about 12 cm`, `about 15 cm`, `about 21 cm`

The estimates remain qualified; DK and bulky dimensions and material quantities are not sample-verified. No new usage quantities were invented.

### Abbreviations, repeats, and terminology

- Kept stitch-repeat syntax such as `[sc, inc] x 6` intact; the brackets are balanced.
- Kept counts in `(n)` form and the US terms `sc`, `hdc`, `inc`, `dec`, `BLO`, and `FO` consistent.
- The incomplete embroidered-eye alternative has been removed from this edition; it should not be advertised unless complete instructions are added.
- The current manuscript contains no UK/British terminology or raw LaTeX/math delimiters. US terminology scan, bracket check, and repeat/count audit completed.

## 2. Layout & Print Polish Fixes

Applied in the regenerated PDF:

- All **10 tables / 94 audited rows** render as real tables rather than visible Markdown pipes. The table renderer tolerates blank lines between Markdown rows, omits separator rows, uses subtle alternating bands, and repeats the header when a table continues.
- Long instruction tables flow across pages at row boundaries; they are not forced onto one page by shrinking the type.
- The assembly heading starts on page 8 with all nine numbered steps kept together.
- The ear-layer paragraph no longer breaks mid-sentence; the size note stays with its table.
- Running header, page number, and the written-only verification footer stay inside the page margins. Color is used for hierarchy and light table bands, not as the only signal.
- List bullets use embedded text glyphs; PDF text extraction no longer returns the prior control-like bullet character.

**Recommended export rules for future HTML/WeasyPrint output:**

```css
@page { size: A4; margin: 18mm 16mm 20mm; }
@media print {
  thead { display: table-header-group; }
  tfoot { display: table-footer-group; }
  tr, figure, .callout, .safety-note, .assembly-step {
    break-inside: avoid;
    page-break-inside: avoid;
  }
  h1, h2, h3 {
    break-after: avoid;
    page-break-after: avoid;
  }
  p { orphans: 3; widows: 3; }
}
```

Keep individual table rows intact and repeat table headings, but **do not** prohibit a long rounds table from breaking across pages. Reserve header/footer space in `@page` margins; avoid fixed elements that overlap content. In Word, repeat table header rows, prevent individual rows from splitting, set headings to “Keep with next,” enable widow/orphan control, and proof every page in Print Preview.

**Remaining print check:** make a 100% scale home-print proof to confirm the buyer’s printer does not clip margins or make the smallest table text too small; consider a separate black-and-white printer-saver edition if low-ink printing is required.

## 3. Polished Manuscript / Export-Ready Copy

The complete polished US-terms Markdown manuscript is:

`NS17_US_ONLY/NS01_Hamish_the_Highland_Cow.md`

The regenerated 9-page PDF is:

`NS17_US_ONLY/NS01_Hamish_the_Highland_Cow_US_Terms.pdf`

The copy is prepared for layout/export, but not certified ready for commercial sale. Static checks on this exact manuscript: independent count audit **0 problems / 0 unparsed rows**; crochet-check CLI **PASS, 0 errors / 0 warnings**; focused renderer tests **4 passed**; extracted PDF scan **0 UK terms, 0 raw table separator rows, 0 bullet control characters**. Static checks do not substitute for making and assessing a physical sample. Dimensions, gauge, yarn amounts, fit, care performance, safety compliance, image rights, license terms, and marketplace approval remain subject to evidence or appropriate review. The current license also directs buyers to ask the rights holder for the batch limit; the rights holder should confirm the limit before publication.