# NS 15 — A1–A6 verification ledger

## Status and scope

**Overall: REVIEW REQUIRED — not an error-free or safety-certified pattern.** This is an AXIOM-style, source-linked arithmetic audit, not a proof assistant, independent certification, full natural-language parser, made sample, physical textile solver or product-safety evaluation. It checks the cleaned Markdown and selected phrases in the colour PDF; it does not prove full PDF/Markdown equivalence or all construction prose. Source SHA-256 hashes and the 18 extracted pairs are in `formal_results.json`.

A PASS below is confined to the specified mathematical model and its preconditions. WARN means a statement remains conditional, untested, physically unverified or not fully parsed. Prior defects were revised, not silently certified.

## Grammar, state and conventions

US terminals: `sc`, `hdc`, `dc`, `tr`, `ch`, `sl st`, `MR`, `FO`; UK translation is **US sc → UK dc**, **US hdc → UK half treble**, **US dc → UK tr**, **US tr → UK dtr**; `ch`, `sl st`, `MR`, `FO` are unchanged. The user-request example “sc = US dc / UK tr” would be incorrect: US *sc* is UK *dc*, while US *dc* is UK *tr*.

Abstract state: `(frontier anchors, remaining anchors, output stitches, chain spaces, marker, joins, finished)`. `sc/dc` consumes one prior anchor and produces one; `ch k` makes a chain/space as the instruction specifies; a slip stitch attaches at a target but is counted only when the pattern says so. `repeat(op,n)` composes n transitions. Counts of arms, spaces, stitches and join slip stitches are distinct. For a ring start, `MR` is a foundation rather than an ordinary previous round. This state model checks the listed abstract transitions; it does not encode the complete yarn loop topology.

## A1–A6 results

| Axiom | Status | Evidence and limitation |
|---|---|---|
| A1 US/UK parity | **PASS for 18 extracted instruction pairs; WARN for complete pattern** | After simultaneous token translation and whitespace normalization, 18/18 dual-column instruction pairs match. The checker does not formally parse all prose, chain-space behavior or physical stitch semantics. |
| A2 constant tube and seam | **PASS for arithmetic; WARN for construction** | For N=12 and N=8, N one-for-one stitches consume N and produce N; induction preserves N for any number of complete rounds. N↔N pairing exists, with 3 pairs left for final fill. Revised text specifies the initial chain join, first-chain marker, first round, spiral start and seam. Twist, alignment, stuffing access and seam integrity require making a sample. |
| A3 motif transitions | **PASS for specified counts; WARN for closure and assembly** | Six centre anchors lead to six petals; three 7-stitch leaves; 12 snowflake R1 units and six R2 arches; six R3 arms; bow counts 2×ch24, 2×14 and 4×5. A new explicit proposed R2 closure is arithmetically consistent but remains untested. Actual loop topology, blocking and attachment are not proven. |
| A4 tie and hanger | **WARN** | Text directs a folded tie under at least two stitches, two free ends around the tube and a separate two-wrap load-rated hanger. Strength, remaining tail length, slip, support rating, material behavior and safe capacity are not proven. Follow manufacturer instructions and assess the complete installation. |
| A5 size math | **PASS for ideal formulas; WARN for measurements and fit** | For a circular centreline `D=L/π`; with constant circular tube diameter `d`, approximate outer `D+d`. Outputs are estimates, not measured product dimensions. Boxes flag potential mini crowding in the specific scenario; actual motif geometry and placement are untested. |
| A6 editorial cleanup | **PASS for specified text checks; WARN for complete editorial and physical validation** | Revised colour and printer PDFs contain no dollar signs or raw pipe-table text in extracted content; sizes table stays on one page; both hashtags and AI disclosure checked. No specimen gauge, complete-material quantities, motif/closure construction test or care/load result exists. |

## Canonical component transitions

| Component | Preconditions | Model postcondition / residual risk |
|---|---|---|
| Tube and join | ch N ring, N=12 or 8, first chain marked, untwisted; start spiral in marked chain | N chains → N R1 stitches → N each full subsequent round; index-wise N pairs exist. Markers, joining slip-stitch exclusion and seam pairing are specified. Physical orientation/access is a test item. |
| Poinsettia | six sc in MR; independently attach red at a centre stitch | six groups use one distinct centre anchor each: ch4 + 3 US tr + ch4 + sl st; three ch8 leaves each use seven working chains. Joining sl st, motif form and tails need sample verification. |
| Snowflake | R1 ch3 is one counted dc, then 11 dc, join at top of ch3 | R2 starts at anchor 1: skip 2/sl3, skip4/sl5, … skip12/sl1, giving 6 arches and ending at the first arch base without an additional slip stitch. R3 works a 3-tall-stitch arm into each arch and then separately joins to its first sl st. **This is an editorial clarification, not a tested correction.** |
| Bow | two untwisted ch24 loops, two ch15 chains | each tail has 14 working chains; band ch6 gives 5 stitches for each of 4 rows. Band sewing tail tacks the bases; separate folded tie attaches the bow to the tube. Test length and attachment. |
| Tie / hanger | at least two sturdy motif-back stitches; enough tail; correctly rated independent support | lark’s head leaves two free ends for wrapping and tying. Hanger wraps twice around the tube; no nominal length guarantees fit or holding strength. |

## Changed from the prior editorial draft

1. Distinguished the standard/large 12-stitch tube from the mini 8-stitch tube, and added chain-join/marker/spiral and seam orientation instructions.
2. Proposed a precise snowflake R2 closure with the sixth sl st returning to the starting-chain top; identified the separate R3 closing sl st. **Do not describe this as physically validated.**
3. Clarified band FO/sewing tail versus independent removable tie, mini tie-length precedence and single hanger installation.
4. Added repeatable tube gauge measurements for both yarn/hook routes; treated 175 g and each motif/wreath dimension as unmeasured estimates. The hook sizes are alternative starting points, not evidence of a contradiction or fitted gauge.
5. Changed the safety/editorial heading and shortened the end reminder; reformatted instruction tables and the entire sizes table; kept exact hashtags and clear AI-generated-cover disclosure.

## What remains necessary

Independently test-crochet both tube routes and every motif in the intended materials, especially snowflake R2–R3 and the red petal join. Test ties and the hanger on the actual installation, record motif and ring dimensions and colour-by-colour yarn use, and repeat the review on corrections. Determine applicable classification, safety testing, labelling, documentation and traceability before supply. A hand pull check or a rendered mesh cannot establish compliance.

Reproduce: `python deliverables/ns15-comprehensive/prepare_pattern.py`; `PYTHONPATH=<reportlab-and-pypdf-dir> python deliverables/ns15-comprehensive/build_pdf.py`; `PYTHONPATH=<reportlab-and-pypdf-dir> python deliverables/ns15-comprehensive/verify_ns15.py`. The scripts require Python 3, reportlab and pypdf; cover compositing additionally requires Pillow. Verification results are regenerated from the new draft, not transferred from prior editions.
