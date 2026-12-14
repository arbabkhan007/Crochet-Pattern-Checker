# 08 — False-positive report

No population precision/false-positive rate calculated: available labels are not independently approved.

## Reproduced potential false positive (Abyssal original)
Command: `.venv/bin/crochet-check check --json reviews/abyssal-leviathan/abyssal-leviathan-ORIGINAL.md` (exit1). Error: `Ghost material: 'Polyfill stuffing, tapestry needle, 14 mm safety eyes, 1.5 mm craft wire' is listed under Materials but never mentioned in the instructions.` Yet source lines 54, 138 and 158 explicitly mention stuffing, body stuffing and craft wire; eyes are included in instruction text elsewhere. The linter treats the full comma-joined materials entry as one phrase and misses split/individual mentions. Confirmed linter false positive for at least part of that material item. Severity is error; confidence should be low pending exact item-level matching.

Another CLI error states “A back post in the front loop turns the ridge inward. Use a front post if the ridge should show.” This appears supported by heading “Front Post Alignment” vs `bpdc`, but user intent may be visual. It is best classified as a terminology/design contradiction or review-needed, not mathematical error.

Prior qualitative review also documented stuffing false-positive behavior. No valid unusual-pattern test corpus was run for short rows, deliberate skips, eased seams, surface crochet, post stitches, etc. No source-calibrated FP count provided.
