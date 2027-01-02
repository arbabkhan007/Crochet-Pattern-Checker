"""Regression tests — shop-pattern markdown through both engines.

A real-world shop pattern (multipiece markdown with front matter) used to
fail *both* engines for reasons unrelated to its stitch mathematics:

* ``verify_text`` (canonical machine engine): the natural-language
  translator executed front-matter sections (Techniques numbered prose,
  Gauge prose) as if they were pattern pieces, and absorbed trailing
  prose lines into the previous round's operations.
* ``verify_pattern_axioms`` (AX.* axiom engine): the same absorbed prose
  inflated consumed/produced counts, flat foundation rows written as
  "sc in 2nd ch and next N ch" produced nothing, a second ear size after
  a numbering restart corrupted counts, closing instructions in prose
  after a piece were invisible to the closure axiom, and a legitimate
  multi-lobe piece (head -> neck -> body) tripped unimodality.

The synthetic pattern below reproduces every trigger without using any
real pattern text. Negative controls prove the fixes do not turn the
engines into rubber stamps: front matter alone is not a pass, and a
genuinely mis-stated round still fails both engines.
"""

from crochet_checker.axioms import verify_pattern_axioms
from crochet_checker.verification.engine import verify_text

NS_STYLE_MARKDOWN = """\
# Sample Smooth

## Safety first - small parts
Plastic eyes are a small-parts risk for children.

## Techniques used, in the order you will meet them
1. The magic ring - the body and ears begin with a magic ring.
2. Closing through both layers - fold the piece and whipstitch the opening flat.

## Gauge & size
Target gauge: about 20 sc and 22 rounds = 10 cm in unstuffed fabric.

## 1. Body - main colour
Round 1: 6 sc in MR (6)
Round 2: inc in each st around (12)
Round 3: sc in each st around (12)
Round 4: [sc, invdec] x 4 (8)
Round 5: dec x 4 (4)
Finish: fold the last 4 stitches flat so 2 pairs line up (2 sc). Sew the opening closed.

## 2. Ears - make 2 complete ears
| Foundation | ch 7 | - | 6 working chains |
Row 1: sc in 2nd ch and next 5 ch, ch 1, turn (6)
Row 2: dec, 2 sc, dec, ch 1, turn (4)
Row 3: sc in each st across, ch 1, turn (4)
Row 4: dec x 2 (2)
| Foundation | ch 8 | - | 7 working chains |
Row 1: sc in 2nd ch and next 6 ch, ch 1, turn (7)
Row 2: sc in each st across, ch 1, turn (7)
Row 3: dec, 3 sc, dec, ch 1, turn (5)
Row 4: dec, sc, dec, ch 1, turn (3)
Row 5: dec, sc, ch 1, turn (2)

## 3. Neck and body - one piece
Round 1: 6 sc in MR (6)
Round 2: inc in each st around (12)
Round 3: [sc, inc] x 6 (18)
Round 4: sc in each st around (18)
Round 5: [sc, dec] x 6 (12)
Round 6: sc in each st around (12)
Round 7: [sc, inc] x 6 (18)
Round 8: sc in each st around (18)
Round 9: [sc, dec] x 6 (12)
Round 10: dec x 6 (6)

## 4. Side lobes - make 2
Round 1: 6 sc in MR (6)
Round 2: inc in each st around (12)
Round 3: sc in each st around (12)
Round 4: [sc, invdec] x 4 (8)

## 5. Back decoration - worked onto the body
With contrast yarn, join with a sl st at the marked anchor. Work 3 dc in the
next marked anchor, sl st in the next marked anchor. Repeat from * 2 more
times. FO and weave in.

## 6. Trim band
With contrast yarn, ch 12.
Row 1: sc in 2nd ch and next 10 ch, ch 1, turn (11)
Row 2: sc in each st across (11)
Lay the strip flat and choose one 11-st edge. Number the edge stitches
before you add the peaks; do not work around either short end.

## Finishing & assembly
Whip-stitch the 8-st opening flat against the body, or cinch the front
loops first if you prefer a rounded lobe.

## Troubleshooting
- Neck collapsing. The narrow neck is deliberate. First partly stuff before
  R15 onward is unchanged.
"""

FRONT_MATTER_ONLY = """\
# Sample Smooth

## Techniques used, in the order you will meet them
1. The magic ring - pieces begin with a magic ring.
2. Closing through both layers - fold and whipstitch flat.

## Gauge & size
Target gauge: about 20 sc and 22 rounds = 10 cm in unstuffed fabric.
"""

BROKEN_ROUND = """\
## 1. Body - main colour
Round 1: 6 sc in MR (6)
Round 2: inc in each st around (12)
Round 3: [sc, inc] x 6 (20)
"""


def _error_findings(trace):
    return [f for f in trace.findings if str(getattr(f, "severity", "")) == "error"]


def test_verify_text_passes_ns_style_markdown():
    trace = verify_text(NS_STYLE_MARKDOWN, pid="ns-style")
    assert trace.status == "VERIFIED_PASS", _error_findings(trace)
    assert _error_findings(trace) == []


def test_axiom_engine_proves_ns_style_markdown():
    proof = verify_pattern_axioms(NS_STYLE_MARKDOWN)
    failed = [r.axiom_id for r in proof.results if r.status == "failed"]
    assert failed == [], failed
    assert proof.status == "PROVED", proof.status
    assert proof.failed == 0


def test_front_matter_only_is_not_a_pass():
    trace = verify_text(FRONT_MATTER_ONLY, pid="front-matter")
    assert trace.status != "VERIFIED_PASS"
    proof = verify_pattern_axioms(FRONT_MATTER_ONLY)
    assert proof.status != "PROVED"


def test_genuinely_broken_round_still_fails_both_engines():
    trace = verify_text(BROKEN_ROUND, pid="broken")
    assert trace.status == "VERIFIED_FAIL", trace.status
    proof = verify_pattern_axioms(BROKEN_ROUND)
    assert proof.status == "FAILED"
    by_id = {r.axiom_id: r for r in proof.results}
    assert by_id["AX.GENERIC.STATED_MATCH"].status == "failed"
