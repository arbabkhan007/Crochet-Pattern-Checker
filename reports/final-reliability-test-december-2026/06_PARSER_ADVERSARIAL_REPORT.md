# 06 — Parser adversarial report

## Automated evidence
`.venv/bin/pytest -q tests/parser`: 26 passed. Full suite parser cases also pass. This validates current fixtures only.

## Reproduced syntax stress probes
- Simple repeat `(sc, inc) x 3`: operations produce9 and consume6 as expected.
- Nested `[(sc, inc) x 2, sc] x 2`: operation returned consume4/produce4 with `is_ambiguous=False` and empty warnings; expected output count14. Confirmed silent semantic loss.
- `Row 1: ch 6, dc in 2nd ch and each ch across (5)`: returned an instruction with consumption0/production0, no ambiguity indication. UK “dc” also has terminology conflict with US notation; no locale metadata is established.
- `repeat sc to end`: generic fallback with warning `Parsed with generic fallback - may be incomplete`, but `is_ambiguous=False` and count1; fallback is not a mathematically safe parse.
- Source text is preserved as `Pattern.source_text` in these probes, but parsed operations do not carry source spans/line positions sufficient for robust per-token evidence.
- Valid high-level flat row in existing tests passes `validate_pattern`, but separate `validate_stitch_counts` reports Row2 actual1/consumed1 and two errors instead of 10. This is also a validator integration inconsistency.

## Not tested comprehensively
UK/US paired corpora, Markdown tables/PDF-extracted text, punctuation and incomplete syntax matrix, all abbreviation variants, explicit unknown-stitch rejection and automatic-invention checks. A passing parser suite does not refute these demonstrated parser failures. Requirements for production: fail closed or `NOT_ASSESSED` on fallback/nested unsupported syntax; preserve source spans; never silently coerce unknown operations into a numeric count.
