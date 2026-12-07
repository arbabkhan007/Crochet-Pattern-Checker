# Physical simulation status and implementation plan

## Current code boundary

The repository's `crochet_checker.simulation` package currently maps written stitches, records written parent links, extracts written part-to-part joins, estimates geometry from counts, and emits generic sphere/tube/hat meshes. These are geometric models. They are not a yarn/fabric physics solver, do not create a validated fit estimate, and do not certify pattern correctness or product safety.

This patch adds a calibration-aware readiness API and writes `simulation_readiness.json` beside the existing visual outputs. It does **not** rename or upgrade the current shape mesh into a physical simulation. The existing round-count anchor viewer remains a partial diagram.

## Modes

### Assumed mode (default for existing commands)

- Uses the existing generic geometry path for visual exploration.
- `estimate_pattern()` returns no millimetre measurement object in assumed mode.
- The readiness report states that the scale is assumed and disables dimension/fit claims.
- Every output explicitly keeps physical solver, independent validation, correctness certification, product-safety certification, and collection certification false.

### Measured-swatch mode

A caller supplies a `CalibrationSample` with a stable sample and pattern ID, yarn/fibre and weight, hook size, stitch/row counts in the swatch, measured relaxed swatch width/height, sample mass, conditioning protocol, and an accepted dimension-error tolerance. Optional yarn diameter, linear density, stiffness, and tension fields are retained for later mechanics work.

`estimate_pattern()` can apply this measured gauge to the existing geometric measurement engine. The resulting dimensions are still **estimates**: the current code does not solve yarn/fabric mechanics, deformation, contact, stuffing response, seams, or fit. The supplied tolerance is user metadata, not a repository-wide validation standard. The report keeps fit and certification disabled.

## Current readiness JSON

The `render`, `render-3d`, and `simulate` output bundle includes `simulation_readiness.json`. This is an assumed-mode preflight report containing the written stitch and piece-join counts, model availability, measurement basis, and warnings. It is not a pass/fail certificate and does not replace `validate_pattern()` or the existing arithmetic audits.

Programmatic measured-gauge example:

```python
from crochet_checker.parser import CrochetParser
from crochet_checker.simulation import CalibrationSample, MeasurementMode, SimulationInputs, estimate_pattern

pattern = CrochetParser().parse(open("examples/mini_sphere.txt", encoding="utf-8").read())
sample = CalibrationSample(
    sample_id="swatch-2026-01",
    pattern_id="NS09",
    yarn_fibre="cotton",
    yarn_weight="DK #3",
    hook_size_mm=4.0,
    swatch_stitches=20,
    swatch_rows=20,
    measured_width_mm=100,
    measured_height_mm=100,
    sample_mass_g=3.0,
    conditioning="washed, dried flat, rested 24 h",
    accepted_dimension_error_mm=5,
)
result = estimate_pattern(
    pattern,
    SimulationInputs(mode=MeasurementMode.MEASURED, calibration=sample, pattern_id="NS09"),
)
# result.measurements is an estimate from this gauge; result.readiness still
# reports that no fit, safety, or independent validation is available.
```

Use the actual pattern identifier in `pattern_id`; the example is illustrative only. Do not substitute assumed data for measurements.

## Next implementation phases

1. **Corpus normalization:** version adapters for all 17 canonical patterns, all 16 previously unsupported numeric table sequences, flat rows, turning chains, stitch repeats, colour changes, parts, attachments, and assembly order. Record source revision and parser diagnostics. Unparsed instructions must remain explicit diagnostics, never guessed topology.
2. **Stitch-level construction mesh:** replace generic primitive surfaces with yarn-centreline and loop geometry generated from the written stitch graph. Preserve the existing distinction between written anchors and measured physical data.
3. **Mechanics model:** implement and version calibrated stretch, bending, friction, contact/self-collision, seams, stuffing pressure/volume, and solver convergence/failure reporting. The current `surface.py` shape classifier is not this model.
4. **Physical validation:** use repeated, conditioned physical samples and a held-out set. Predeclare dimensional/shape error metrics and tolerances; test across yarn/hook/gauge families. Shelby's appendage arithmetic and the NS16 heel arithmetic are regression fixtures only, not physical validation.
5. **Etsy outputs:** label every preview and measurement with model version, input revision, mode, calibration sample IDs, assumptions, and warnings. Require separate human review of a physical sample for listing dimensions, photographs, care statements, attachments, and product-specific safety.

## Commercial and verification limits

Etsy-oriented rendering does not make a product or pattern sale-ready. This software does not provide an Etsy certification, safety certification, pattern-correctness certification, or collection-wide error-free status. A successful arithmetic spot check establishes only that the specific checked arithmetic adds up; it does not validate topology, fit, material behavior, assembly, safety, or the remaining collection.
