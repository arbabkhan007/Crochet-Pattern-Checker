# Provisional golden findings

`manifest.json` locks four checker outputs, the exact fixture text hashes, the public `CPC-RULESET-1` identifier, and SHA-256 hashes of the named parser and validation sources. `tests/test_golden_fixtures.py` detects drift in those source/fixture hashes and expected finding records. It is not a complete dependency or environment lock.

The set is deliberately small and **provisional**. Literal stitch arithmetic and expected review severity were checked against the written text, but independent human craft review and broader real-pattern review are still pending. The 12-to-24 case is a warning example, not proof that its shaping is wrong. None of these cases certifies fit, target shape, or general real-pattern accuracy.

To update intentionally:

1. Review the rule and fixture change; do not update hashes just to silence a failure.
2. Re-run the golden test and inspect the complete finding records.
3. Update expected findings and matching fixture/source SHA-256 values in `manifest.json`.
4. Keep `ruleset_id` stable only for compatible rule changes that reviewers approve; otherwise bump `RULESET_ID` and the manifest together.
5. Leave `review_status` provisional until a human reviewer records approval and provenance.
