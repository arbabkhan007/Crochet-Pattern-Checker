# 03 — Stitch mathematics report

## Tested
- Existing stitch-count suite: 14/14 pass.
- A manual valid circle from 6 through 12, 18, 24, 30 and back through 24, 18, 12, 6 was run through `validate_stitch_counts`: counts matched and no findings. This verifies those ordinary patterns only.
- Existing tests cover wrong declared totals and common decreases/increases.
- CLI benchmark run gives evidence that the production validation path is not equivalent to the standalone arithmetic verifier: Abyssal original output has 2 errors/1 warning, none of which is its reported core body/cranial/fin count mismatch.

## Confirmed defects
1. **Nested repeat silently misparsed:** `[(sc, inc) x 2, sc] x 2` produced 4 stitches, no ambiguity flag/warning; correct unit is 2×(2+1+1)=8? Parse semantics require careful expansion, but source notation has two inner repeats plus one sc per outer group: inner `(sc,inc)×2` gives 6 outputs, plus 1 sc = 7 per group, times 2 = **14**. Parser returned 4. Minimal reproduction in `04_STITCH_OPERATION_COVERAGE.md`.
2. **Valid `each st around` gets a spurious warning** in the standalone stitch-count validator although it resolves to 6 consumed/produced and `start_matches=True`. In `_validate_rounds`, context operators set `has_ambiguous=True` before `_resolve_context_dependent` is applied; count match is consequently withheld and warning emitted.
3. **Flat-row each-stitch context is not resolved** by this validator: `Row 2: ch 1, turn, sc in BLO of each st across (10)` after 10 stitches produced `actual_count=1`, consumed1 and two ERRORs. This input passes separate higher-level validator tests, so the APIs disagree.
4. **Stale cross-component dependency:** a sequential pattern with component reset to Round 1 still expects prior component's 20 stitches; it reports Round1 consumes6 vs prior-produced20 and carries prior `root_cause_location=Round 2`. The validator's `_detect_pieces` exists but is unused here; `upstream_root` is not reset.
5. **State model incomplete:** result fields include actual/declared, consumed/produced, expected start/end; no explicit `available_stitches` or `assumed_count`, and no explicit status/confidence per round. Ambiguous stated totals are used as future expected start without provenance.

## Interpretation
Operations cannot be reduced to uniform stitch costs: chain/foundation, turning chains, join, skip, short-row held stitches, loop placements and multi-stitch clusters require context. This report does not certify those semantics beyond the tests and probes listed. Full per-round state continuity and approved exhaustive matrix are absent. No application changes were made.
