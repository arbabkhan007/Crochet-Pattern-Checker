"""Round 26 (NS-03 customer rebuild): two false positives fixed in the checkers.

1. ``FO`` is a standard crochet abbreviation ("fasten off") and must not be
   reported as an undefined abbreviation when an instruction row uses it.

2. Prose sections that the legacy parser wraps into an implicit round
   (a numbered techniques list, a surface-work bullet, a troubleshooting
   bullet) and finishing prose absorbed into the last round ("Finish: fold
   ... work 1 sc through each pair ...") are not counted stitch work. The
   canonical engine must not execute them as stitch operations and report
   false underflow errors.

Synthetic fixtures only — no paid pattern content.
"""

from __future__ import annotations

from crochet_checker.validation import validate_pattern
from crochet_checker.validation.audit_rules import GlossaryLinter
from crochet_checker.verification.engine import verify_text

ABBREV_PATTERN = """\
## Abbreviations (US terms)

MR - magic ring  ·  ch - chain

sc - single crochet  ·  dc - double crochet

inc - increase (2 sc in one st)  ·  invdec - invisible decrease

FO - fasten off  ·  (n) - stitch count at round end

## Instructions

| Rnd | Instruction | Sts | Note |
|---|---|---|---|
| R1 | 6 sc in MR | (6) | start |
| R2 | sc in each st around | (6) | - |
| R3 | sc in each st around, then FO | (6) | arm ends here |
"""

PROSE_PATTERN = """\
# Synthetic Prose Pattern

## Abbreviations (US terms)

sc - single crochet  ·  dc - double crochet  ·  FO - fasten off

## Techniques used, in the order you will meet them

1. **The magic ring** - The body begins with a magic ring. Wrap the yarn once around two fingers, insert the hook, pull up a loop and work the first round into the ring, then pull the tail tight.

2. **The shell (scallop)** - Work all the stitches of the group into one stitch, then slip stitch into the next stitch to anchor it. The group fans into a cup. Working the dc loosely makes each scallop cup outward instead of lying flat.

## Instructions

### 1. Head & body - one piece, main pink

| Rnd | Instruction | Sts | Note |
|---|---|---|---|
| R1 | 6 sc in MR | (6) | start at top of head |
| R2 | inc in each st around | (12) | - |
| R3 | sc in each st around | (12) | - |

Finish: fold the last 12 stitches flat so 6 pairs line up (6 front + 6 back), then work 1 sc through each pair - 6 sc in total - to close the tip cleanly. FO and weave the end away from the marked line so it cannot be mistaken for an anchor.

### 4. Tail fin - smooth dark pink

With smooth dark pink yarn, join with a sl st at the tip end-closure corner. Working from the tip toward the body along the TEN marked surface anchors from Rnds 3 back to 1:

- *Work 5 dc in the next marked anchor, then sl st in the next marked anchor. Repeat from * 4 more times - 5 scallops in total, using all 10 anchors. Remove each marker as you use it.

FO after the fifth anchoring sl st and weave in.

## Troubleshooting

- **Neck collapsing.** The 12-stitch neck is deliberately narrow. Work R2 as [5 sc, inc] x 2 (12) so it consumes all the stitches; R3 onward is unchanged.
"""


# --- 1. FO is a standard abbreviation ---------------------------------------


def test_fo_instruction_use_is_not_an_undefined_abbreviation():
    findings = GlossaryLinter().lint(ABBREV_PATTERN)
    assert not any("'FO'" in finding for finding in findings), findings


def test_table_no_use_validates_clean():
    report = validate_pattern(ABBREV_PATTERN)
    messages = [str(getattr(item, "message", item)) for item in report.errors]
    assert messages == [], messages
    assert report.overall_status == "PASS", report.overall_status
    assert report.verified_lines == report.total_lines == 3


# --- 2. Prose is not executed as stitch work --------------------------------


def test_prose_sections_are_not_rounds_in_the_canonical_engine():
    trace = verify_text(PROSE_PATTERN, pid="prose")
    messages = [finding.message for finding in trace.findings]
    assert trace.status == "VERIFIED_PASS", messages
    assert messages == []
    assert trace.ending_count == 12


def test_prose_pattern_round_counts_still_verify():
    report = validate_pattern(PROSE_PATTERN)
    messages = [str(getattr(item, "message", item)) for item in report.errors]
    assert messages == [], messages
    assert report.overall_status == "PASS", report.overall_status
    assert report.verified_lines == report.total_lines == 3


def test_finish_prose_in_the_last_round_is_not_counted():
    trace = verify_text(
        "Round 1: 6 sc in magic ring (6)\n"
        "Round 2: sc in each st around (6)\n"
        "Finish: fold the last 6 stitches flat, then work 1 sc through each "
        "pair - 3 sc in total.\n",
        pid="finish-prose",
    )
    assert trace.status == "VERIFIED_PASS", [f.message for f in trace.findings]
    assert trace.ending_count == 6


def test_prose_pattern_with_a_wrong_count_still_fails():
    broken = PROSE_PATTERN.replace("| R2 | inc in each st around | (12) |",
                                   "| R2 | inc in each st around | (18) |")
    trace = verify_text(broken, pid="prose-broken")
    assert trace.status == "VERIFIED_FAIL"
    report = validate_pattern(broken)
    assert report.overall_status != "PASS"
