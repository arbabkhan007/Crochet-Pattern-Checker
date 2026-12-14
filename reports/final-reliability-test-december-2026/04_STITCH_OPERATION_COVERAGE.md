# 04 — Stitch operation coverage

Status means evidence gathered in this audit, not implementation presence.

| Operation/construct | Evidence | Status |
|---|---|---|
| Basic sc/hdc/dc/tr | Ordinary arithmetic in repository tests | PARTIAL: common cases only |
| Increases | Manual 6→12→18→24→30 and existing tests pass | TESTED: ordinary repeats |
| Decreases | Manual 30→24→18→12→6 and existing tests pass | TESTED: ordinary repeats |
| Wrong declared total | Unit regression verifies actual18 vs declared20 | TESTED: one case |
| Excess/fewer consumption | Manual continuity mismatch emitted; not a full boundary matrix | PARTIAL |
| Unworked stitches | Basic consumed mismatch catches some, but partial/short-row accounting not fully tested | PARTIAL |
| Simple repeat `(sc,inc)x3` | Parse output consumes6/produces9 | TESTED |
| Nested repeats | Example `[(sc,inc)x2,sc]x2` returns 4, no warning vs expected14 | FAIL |
| Parenthesis/bracket mixed repeat | One nested case above | FAIL / no general support evidence |
| Each stitch around | Rounds calculation resolves count but emits unnecessary ambiguity warning | FAIL |
| Remaining stitches | Parsed generic/context operator count=1; no successful contextual resolution proven | NOT_ASSESSED |
| Repeat to end | Generic fallback parse warning; output remains one operation with count1, not true expansion | NOT_SUPPORTED/REVIEW_REQUIRED |
| Work evenly | No independent test | NOT_TESTED |
| Foundation chain | Common regular examples pass high-level suite; separate stitch-count probe for `ch11, sc...` Row1=10, but Row2 each-across miscalculated as1 | PARTIAL/FAIL |
| Turning chains | Repository tests exercise examples, but separate count engine disagreement not exhaustively tested | PARTIAL |
| Joined/slip-stitch rounds | No dedicated state audit in this run | NOT_TESTED |
| Short rows | Supplied Abyssal reviewer checks them manually; production engine warning says row-end count unstated | NOT_ASSESSED |
| FLO/BLO | Represented in grammar; not a distinct consumption/production test matrix here | NOT_TESTED |
| Components/reset | Sequential component-like restart does not reset count/root state | FAIL |

Exact probes: see `03_STITCH_MATHEMATICS_REPORT.md`, `05_ROOT_CAUSE_AND_DEPENDENCY_REPORT.md`. The parser's `ParsedOperation` contains `count`, stitch type, optional `into_stitch`; it has no source span or assumed/available-count provenance. Do not infer support from enum entries alone.
