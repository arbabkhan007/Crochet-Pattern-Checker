# Provisional golden findings

The manifest locks four small checker outputs, fixture text hashes, `CPC-RULESET-1`, and selected validation/parser source hashes. These checks detect unintended drift in the named sources and exact expected finding records; they are not a full dependency lock or environment lock.

This set is deliberately small and **provisional**. Literal stitch arithmetic and expected review severity were checked against the written text, but independent human craft review and broader real-pattern review remain pending. The 12-to-24 case is a warning example, not proof that its shaping is wrong. None of these cases certifies fit, target shape, or general real-pattern accuracy.

To update intentionally:

1. Review the rule and fixture change; do not update hashes just to silence a failure.
2. Re-run the golden test and inspect the complete finding records.
3. Update expected findings and the matching fixture/source SHA-256 values in `manifest.json`.
4. Keep `ruleset_id` stable only for compatible rule changes; otherwise bump `RULESET_ID` and the manifest together.
5. Leave `review_status` provisional until a human reviewer records approval and provenance.
