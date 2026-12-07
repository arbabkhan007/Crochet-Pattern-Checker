# NS 15 — 2D and 3D simulation summary

**Scope:** These are deterministic, parametric *proxy* models generated from the revised draft's nominal stitch counts and dimensions. They are not a crocheted stitch-loop/fabric simulation, made item, all-placement proof, safety analysis or full clearance check. Inputs are estimates; numerical precision reflects the calculation, not confidence in real size.

## Files and reproduction

Run `python deliverables/ns15-comprehensive/simulate_ns15.py`. It produces:

- `01_topology_2d.svg`: symbolic petal/leaf, snowflake, bow and two tube-grid diagrams. They show counts and logical anchors, **not** standard stitch-symbol charts, a detailed chain topology or an accurately laid spiral.
- `02_scale_2d.svg`: assumed-size ring and square bounding-box overlays. Panels use different scales; within each panel sizes are consistent.
- `mini_views_3d.svg`, `standard_views_3d.svg`, `large_views_3d.svg`: front, orthographic 3/4 and rear wireframes. Panels are displayed through the mesh for legibility; rear is not an occlusion or physical seam inspection. Gold rings are hypothetical tie and hanger wraps; the pink line is a hypothetical seam at 180°, not a mapped seam or a lark's-head knot.
- `mini_assembly_proxy.obj`, `standard_assembly_proxy.obj`, `large_assembly_proxy.obj`: torus surfaces plus separate flat square motif proxies and polyline wrap paths and a hypothetical seam in centimetres. They contain no textile loops, real knots, hanger hardware, measured seam or real motif geometry.
- `simulation_metrics.json`: assumed parameters, results and pairwise bounding-box checks.
- `stuffing_sensitivity.svg` and `.json`: illustrative local seam-radius and sag variations imposed by hand; run `python deliverables/ns15-comprehensive/stuffing_sensitivity.py`. They do not predict stuffing or seam mechanics. Open an OBJ in any 3D viewer to rotate it.

## Dimensions and assumptions

`L` is measured tube length in centimetres; circular centreline `R=L/(2π)` and `Dcenter=L/π`. An assumed tube-stitch width `s` gives `r=N*s/(2π)`, assuming a circular unstretched tube and uniform stitch width; `Douter≈Dcenter+2r`. **The source supplies no numeric stitch gauge**, so `s=0.35 cm` for 8-st DK and `s=0.45 cm` for 12-st worsted are illustrative scenario inputs, not measurements. They cannot be inferred from a yarn label or hook. Fibre, tension, stuffing and bending alter radius and circumference.

| Scenario | Tube length (midpoint) | N | Assumed r | D centre | D outer proxy | Ideal r/R |
|---|---:|---:|---:|---:|---:|---:|
| Mini | 22.0 cm | 8 | 0.45 cm | 7.00 cm | 7.89 cm | 0.127 |
| Standard | 91.5 cm | 12 | 0.86 cm | 29.13 cm | 30.84 cm | 0.059 |
| Large | 125.5 cm | 12 | 0.86 cm | 39.95 cm | 41.67 cm | 0.043 |

Across the full stated tube length ranges, centreline diameters are **6.37–7.64 cm**, **27.37–30.88 cm**, and **37.88–42.02 cm** respectively. These are formula results, not finished sample measurements. With the stated assumed tube radii, the corresponding outer ranges would be approximately **7.26–8.53 cm**, **29.09–32.60 cm**, and **39.60–43.73 cm**. Measure both inner and outer diameters after joining and relaxing the actual sample.

## Placement and collision/clearance proxy

Fixed layout, front face: poinsettia centre at 0°, snowflake at 150°, bow at 270°, top hanging zone at 90°. Poinsettia and bow use 8.89 × 8.89 cm square envelopes; snowflake uses 10.16 × 10.16 cm. These are the draft's unmeasured rough motif dimensions and **are assumed unchanged in all three sizes**. Actual mini motifs may be smaller; the current analysis does not model a smaller mini motif.

Pairwise tests intersect the **2D square envelopes on one shared plane**, not the exact lace or 3D volumes. Under this fixed layout all three pairs overlap on the mini; none overlap on standard/large. An assumed 1 × 1 cm top hanger-zone square overlaps the mini's poinsettia and snowflake boxes, but none of the boxes in the standard/large scenarios. These are conservative warnings, not proof that physical motifs collide, that a hanger will be blocked, or that another arrangement will work. The assumed box corners extend beyond the ring's outer radius; JSON includes the calculated proxy radial overhang. Intentional motif/tube contact and ties wrapped around the tube are not treated as collisions. No automated polygon/torus or hanger hardware interpenetration solver was run.

## Bending / stuffing sensitivity

`r/R` is an ideal circular-beam extreme-fibre strain indicator only. The script also evaluates an **invented, uniform solid, linear-elastic beam** at assumed effective moduli E=0.1, 0.5 and 2.0 N/cm². With `I=πr⁴/4`, `M=EI/R` and `U=EI L/(2R²)`, it calculates notional moments/energies in JSON. These E values are arbitrary sensitivity inputs, not measured yarn/foam properties; they do not map reliably to “overstuffed” or “understuffed.” The model has no fill-density law, nonlinear textiles, seam/contact mechanics, friction, creep, weight or failure threshold. It cannot predict seam stress, permanent deformation or safe load. Test different stuffing levels and actual seam behavior on physical samples instead of using the proxy for a design decision.

## Required physical checks

Test each size and decoration with the intended yarn and hook; measure relaxed tube circumference, length, ring opening, outer width and motif bounding boxes. Pin the intended placement and inspect front/back/side, seam and actual hanger clearance; adjust it as needed. Assess knot/tie retention, load, cleaning and applicable product requirements. Do not use this analysis to claim a finished product is certified or fit for a specified load.
