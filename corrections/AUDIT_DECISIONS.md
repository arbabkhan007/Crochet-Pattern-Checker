# Grand Collection — audit decisions, false positives and fixes

Working notes for the 17-pattern *Novality Store Grand Crochet Pattern
Collection* audit. They record what was changed, what the engine flagged and
why each flag was accepted or rejected, and what still passes only with
warnings. Read this next to `corrections/NovalityStore_Grand_Collection_corrected_v2.md`
(the corrected edition) and `corrections/build_corrected_edition.py` (the
idempotent builder that produces it from the uploaded source).

## 1. What "fixed" means here

Only **prose, formatting and parser-facing wording** changed. No round, row,
repeat multiplier, chain length, increase, decrease or stated stitch count was
altered, with one deliberate exception recorded in the volume itself: NS-04's
Rnd 5 leg joins were re-spaced so all four joins are three plain stitches
apart (still 30 stitches made from 24, still a 36-stitch body). The volume's
front-matter corrections table (rows 1–17) is the authoritative list.

The corrected edition is built, not hand-edited:

```
python3 corrections/build_corrected_edition.py \
  /tmp/arena-coding-uploads/NovalityStore_Grand_Collection_corrected.md \
  corrections/NovalityStore_Grand_Collection_corrected_v2.md
```

The build is idempotent (re-running it on its own output is byte-identical)
and its ten steps are, in order: collapse blank lines between table rows
(step 1), strip the NS-14 "Revision notes — delete before publishing"
appendix (2), reword the NS-14 BO glossary cell (3), rewrite the three NS-14
gauge bullets `R14:`/`R23:`/`R32:` as `After R14:` … (4), reword the two NS-04
prose join paragraphs (5), reword the two NS-06 mini-headings (6), change the
NS-15 bow Band cell `; rows 2-4:` to `. Rows 2-4:` (7), reword the NS-16 leg
sentence (8), remove corrected-edition editorial wording from NS-16/NS-17
(9), and refresh the volume's own ledger for NS-14 plus a corrections-table
row recording that refresh (10).

## 2. Before and after — the deterministic engine

`crochet-check check <part> --json` (legacy result, the one that governs
validity) on the uploaded source per part versus the corrected parts:

| Part | Source: valid / E / W | Corrected: valid / E / W | Score before → after |
|---|---|---|---|
| NS-01 | yes / 0 / 2 | yes / 0 / 2 | 90 → 90 |
| NS-02 | yes / 0 / 1 | yes / 0 / 1 | 90 → 90 |
| NS-03 | yes / 0 / 0 | yes / 0 / 0 | 100 → 100 |
| NS-04 | **no / 32 / 1** | yes / 0 / 1 | 0 → 90 |
| NS-05 | yes / 0 / 4 | yes / 0 / 4 | 90 → 90 |
| NS-06 | **no / 0 / 0 (NEEDS_REVIEW)** | yes / 0 / 0 | n/a → 100 |
| NS-07 | yes / 0 / 0 | yes / 0 / 0 | 100 → 100 |
| NS-08 | yes / 0 / 0 | yes / 0 / 0 | 100 → 100 |
| NS-09 | yes / 0 / 0 | yes / 0 / 0 | 100 → 100 |
| NS-10 | yes / 0 / 1 | yes / 0 / 1 | 90 → 90 |
| NS-11 | yes / 0 / 0 | yes / 0 / 0 | 100 → 100 |
| NS-12 | yes / 0 / 0 | yes / 0 / 0 | 100 → 100 |
| NS-13 | yes / 0 / 1 | yes / 0 / 1 | 90 → 90 |
| NS-14 | **no / 1 / 7** | yes / 0 / 6 | 75 → 90 |
| NS-15 | **no / 1 / 1** | yes / 0 / 1 | 75 → 90 |
| NS-16 | **no / 11 / 0** | yes / 0 / 0 | 0 → 100 |
| NS-17 | yes / 0 / 8 | yes / 0 / 8 | 90 → 90 |

Five patterns were invalid in the source; all seventeen are valid now. The
canonical-engine status track (`run_stages`) is clean too: 0 errors on all
seventeen, 3 warnings on NS-14 ("finished size is a target range", "no tested
sample gauge", "opening is an approximate target") and 0 warnings on the other
sixteen. Note the score column above uses the legacy report: NS-14 still
carries 6 legacy warnings (3 orphan-yarn + those 3), NS-17 carries 8 (the
bounding-box overlaps), NS-05 carries 4 (2 orphan-yarn + 2 dangling section
references), and the remaining four are 1–2 each.

## 3. The nine source fixes, and what each one was reacting to

| # | Part | Source symptom | Fix | Why the symptom was an artifact |
|---|---|---|---|---|
| 1 | all | Tables had a blank line between every row | Collapse blank lines *inside* tables only | The checker's table parser needs contiguous rows; Markdown renderers also broke the table. No cell content changed. |
| 2 | NS-14 | `UNRESOLVED_COUNT` / numeric mismatch | Delete the internal `## Revision notes — delete before publishing` appendix | The corrected-edition (v2) engine result has NS-14 at 0 errors only after this deletion and the rewordings in rows 3 and 4; the appendix was an editorial leak and its numbered list was being read as instructions (the engine flagged the summary line, not a stitch round). |
| 3 | NS-14 | 1 error: "Design description is marked UK, but it uses the US term 'sc'" | `5-dc bobble in US terms / 5-tr bobble in UK terms` → `5-dc (US) / 5-tr (UK) bobble` | The glossary cell described both dialects in a phrasing the dialect detector read as UK-only prose. The piece is dual US+UK; the cell now says so without the false positive. |
| 4 | NS-14 | Three gauge bullets parsed as extra rounds | `- **R14:**` → `- **After R14:**` (and R23, R32) | A line starting with a round label is a round header. The bullets are gauge arithmetic *about* a round, not a round. |
| 5 | NS-04 | 32 errors: a bogus "Line 182: worked 14 stitches into 15" plus ~30 "undefined abbreviation" errors | Reword two prose paragraphs opening `Rnd 4 - …` / `Rnd 5 - …` and `Rnd 4: worked = …` / `Rnd 5: worked = …` | Those lines were parsed as duplicate round headers: the prose explanation became a "round" whose words the glossary linter then tried to expand. Reworded as "How the Rnd-4 join is worked - …" / "The Rnd-4 arithmetic: …". Stitch instructions untouched. |
| 6 | NS-06 | Invalid, `NEEDS_REVIEW`, 0 errors | `**Surface Rnd 1:**` → `**Surface round 1:**`, `**Rnds 2-8:**` → `**Tail rounds 2-8:**` | The inline bold mini-headings were parsed as extra rounds — the "Rnds 2-8" repeat became Rounds 2..8 and left Round 2 unverified. |
| 7 | NS-15 | 1 error: Round/row 1 states 5 stitches but operations produce 0 | Bow Band `…across (5); rows 2-4: …` → `…across (5). Rows 2-4: …` | The semicolon split made the second half read as a new Round 1 with no stitch-making operations. The full stop makes it a second sentence of the same row. The band is still 4 rows of 5. |
| 8 | NS-16 | 11 errors: "undefined abbreviation" on ordinary words | `Rnds 5–10 make six main-colour leg rounds.` → `Rounds five to ten make six main-colour leg rounds.` | The sentence opened with a round header, so the glossary linter treated every following word ("main-colour", "For", "stripes", …) as an abbreviation. |
| 9 | NS-16, NS-17 | Editorial wording in a published pattern | Remove "corrected" qualifiers (`corrected Row-6 turn`, `corrected even opening`, `corrected Leg Rnd 13`, `corrected leg constructions`, `corrected limb opening`, `corrected final round decreases …`) | A pattern sold to makers should not carry the audit's own vocabulary. The instructions and counts are unchanged. |

Two of these also required an entry in `tools/pattern_release_audit.py`'s
`_manual` table, because that gate keys on the exact normalised sentence: the
NS-15 Band cell new wording (`…across (5). Rows 2-4: ch 1, turn, sc across (5)`)
was added next to the old semicolon form. Without that key the release audit
reported the row as "lacking an explicit audit rule".

## 4. Engine findings accepted as false positives (not defects)

These are reported by the deterministic engine on the corrected edition and
were **not** "fixed", because fixing them would mean changing correct text to
please a heuristic.

**OrphanedYarn (9 warnings).** `inventory.inventory_findings` (`src/crochet_checker/validation/advanced_checks/inventory.py`) reads the Materials
block into records and then looks for each record's label in the body as
"yarn X". When a materials line is prose — "Yarn for the body…", "Yarn shows
through…", "Yarn appropriate for…", "Yarn at…", "Yarn per…", "Yarn but…",
"Yarn matches…" — the label becomes the word after "Yarn" and is reported as
unused:

| Part | Reported label |
|---|---|
| NS-02, NS-05, NS-13 | `Yarn FOR` |
| NS-04 | `Yarn SHOWS` |
| NS-05 | `Yarn MATCHES` |
| NS-10 | `Yarn APPROPRIATE` |
| NS-14 | `Yarn AT`, `Yarn PER`, `Yarn BUT` |

These are parser artifacts of the BOM regex, not missing yarns: every actual
colour/yarn named in those Materials blocks is used in the instructions.

**DanglingSectionReference (4 warnings).** NS-01 says "(section 2)" and
"(section 9)" in its assembly list, NS-05 says "(section 2)" and "(section 3)"
in its preparation note. `inventory._section_sets` only recognises headings
that literally begin `section N`; these patterns number their pieces
`### 2. Muzzle & nostrils`, so the references dangle by the rule's own
definition. The referenced sections exist and are correctly numbered.

**ImplausibleStuffingMass: 175 g at a 22 cm figure (NS-15).** This is a
heuristic screen (`validate_bom_and_stuffing_sanity`), applied to a wreath
whose 175 g is yarn weight for the wreath base (plus a stuffed tube that is
92–125 cm long in the standard and large sizes), not stuffing for a 22 cm
plush. The message itself says it is a heuristic, not an expected fill weight.
No change: the number is correct for the object described.

**SpatialBoundingBoxCollision ×8 (NS-17).** `muzzle and eyes`, `muzzle and
tails`, `eyes and tails` (and the reverse order of each) on head rounds 11–15
and 11–12. The goat's muzzle, eyes and the lamb's tails are placed on the same
head rounds deliberately — the lamb's tails sit beside the muzzle exactly as
drawn. The check compares explicit placement boxes and does not know the
pieces are at different depths and on opposite sides. No change.

****NS-14's three "target, not measured" warnings** (the canonical-engine track;
the legacy report additionally lists the three orphan-yarn warnings above, for
six in total).**
"Finished size is a target range, not a measurement from a completed sample",
"Gauge asks the maker to match stitch and round gauge, but no tested sample
result is written", "The opening is an approximate target. It was not checked
against a finished stand." These are honest caveats written *into* the pattern
by its author; the engine is correctly reporting that the pattern admits them.
They are the only canonical-engine warnings left in the volume and they are
the reason NS-14's strap-line reads `engine 0 errors / 3 warnings`.

## 5. Independent arithmetic audit

`corrections/audit_arithmetic.py` is a from-scratch re-derivation that shares
no code or rules with the engine or with `tools/pattern_release_audit.py`: it
extracts every table that has an `Sts` column, reads the instruction text
alone, expands `[...] x N` / `(...) x N` repeats and fans, and compares the
produced count with the stated count.

```
python3 corrections/audit_arithmetic.py corrections/parts \
  --json corrections/reports/arithmetic_audit.json
```

Current result on the corrected parts:

| Measure | Value |
|---|---|
| tables | 91 |
| rows | 728 |
| rows checked | 700 (96.2 %) |
| rows with no numeric claim (`-`, `–` or prose) | 28 |
| rows unhandled (no rule) | 0 |
| mismatches | 0 |
| verdict | **PASS** |

The auditor is a gate, not a rubber stamp: flipping one stated count
(`NS-06` R3 30 → 31) and one repeat row (`NS-12` R12 42 → 43) in a scratch
copy produces exactly the expected mismatches (three, including the
`sc in each st around` round that inherits the wrong previous count), and the
CLI exits 1 on mismatch, 2 on missing input. Honesty rules are written into
the module docstring: rows with no numeric claim are counted separately as
`rows_no_claim` and never counted as verified; context-dependent rows are
resolved only by explicit named rules in `resolve_context` (each-st rounds
inherit the previous stated count, chain-following rows inherit the previous
chain length, the granny-square corner rule is spelled out); anything that
does not match is reported under `unhandled`, never guessed.

The 28 no-claim rows break down as: 11 "Foundation / Found." chain rows
(NS-01 ×2, NS-02 ×2, NS-05, NS-06, NS-07 ×2, NS-08, NS-17 ×2), 1 NS-10 row
whose Sts cell reads "see dc table", 2 NS-13 snowflake rows whose Sts cell is
`-` (the ch-5 spaces are described in the Note column), 4 NS-14 checklist
bookkeeping rows (centre ring, two surface-spoke rows, the scalloped-border
prose cell) and 10 NS-15 decorative/assembly rows (ring, join, hanger,
petals, ties, snowflake R2/R3, bow loops, mini tube). None of them claims a
stitch total, so none can be checked. NS-14 itself is checked on 32 of its 36
rows: the arithmetic is 12 → 24 → 36 → … → 384 (6,336 stitches in total) and
the stated counts match every growth round.

## 6. Release gate (`tools/pattern_release_audit.py`) — why it still says FAIL

`tools/pattern_release_audit.py` is the repository's gate for its *own*
shipped patterns (`patterns/`, expectations in
`tests/validation/test_pattern_release_audit.py`). Those files are not in this
checkout, so the gate cannot pass here. Run against the corrected edition
parts (copied to the audit's expected names in `corrections/audit_patterns/`
with `PATTERN_DIR` patched), it reports:

```
Files: 17 | table rows: 728 | dual rows: 36 | count rows checked: 697 | assertions: 3183
FAIL (34 findings)
```

Those 34 findings were already there before any correction and are of three
kinds:

* **Missing release safeguards for *older* pattern text** (26 findings).
  E.g. `01_…: missing release safeguard 'Work BOTH layers through all 7
  rounds.'` — the string the gate expects is from an earlier edition of that
  pattern; the corrected text says the same thing in different words. These
  are string-equality checks on prose, not arithmetic.
* **NS-14 round coverage / bobble cadence (2).** `got 0, expected 32` and
  `got [], expected [5, 8, 11, …]`. The gate's NS-14 reader expects the
  original table shape without the leading `[ ]` checklist column that this
  edition carries; our arithmetic auditor reads all 32 rounds and confirms
  the bobble cadence (R5, R8, R11, … R32 — every third round from R5).
* **Three count rows with no explicit audit rule (3).**
  `01:261 Row 2 ch 2, turn, hdc across (60)`,
  `04:120 R5 [sc, inc] x 3, join FL1: 3 sc, … (30)`,
  `17:401 Row 1 sc in 2nd ch and next 12 ch, ch 1, turn (13)`.
  These are continuation/join rows; they are covered by our arithmetic
  auditor (NS-04 R5 is checked, NS-01 Row 2 inherits 60, NS-17 Row 1 is
  checked as 13) but the release gate has no rule for them.
* Plus one structural finding for NS-14 (`missing section '## Colorways'`,
  `bold paragraph used as a pseudo-heading`, `unexpectedly few dual-terminology
  rows` for the volume's dual-row count).

None of the 34 is an arithmetic error. The three unruled count rows and the
NS-14 checklist-column shape are the only ones worth a follow-up in the
release-audit tool itself; the rest are stale expectations.

## 7. What is still open

* The volume's 17 part **strap-lines** and the contents page carry the
  generated build figures (`engine 0 errors / 0 warnings`, `docs/nsNN/…`
  report paths, `docs/kit/build_grand.py`). Those paths belong to the
  upstream kit, not to this checkout, and left as generated metadata.
* The corrections table row 17 and the NS-14 ledger row are the only volume
  front-matter edits the audit made; everything else in the front matter is
  the build's own text.
* If the volume is ever regenerated by `docs/kit/build_grand.py` upstream,
  the ten build steps here need to move into that generator (or be applied
  after it), and the NS-15 Band wording needs to keep its `_manual` entry in
  `tools/pattern_release_audit.py`.
