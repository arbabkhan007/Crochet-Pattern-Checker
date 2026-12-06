# Round-count visualizations

The repository's lightweight visualizers use only round numbers and stitch counts explicitly stated in pattern text. They are descriptive aids and do not verify pattern safety or correctness.

## 2D count chart

Create a standalone SVG chart:

```bash
python pattern_2d_visualizer.py examples/mini_sphere.txt --output /tmp/mini-sphere-counts.svg
```

For a terminal plot instead:

```bash
python pattern_2d_visualizer.py examples/mini_sphere.txt --format ascii
```

The parser recognizes lines such as `Round 3: ... (18)`, `R3: ... (18)`, and Markdown tables with a `Sts`/`Count` column. A range such as `Rounds 4-6: sc around (24)` is expanded because the stated count applies to each round in the range. Lines with no explicit end count are omitted; gaps are not interpolated. A numbering reset starts another plotted series. Flat `Row` instructions are intentionally outside the round model and are ignored.

## Rotatable wireframe

Create a self-contained HTML viewer:

```bash
python pattern_3d_viewer.py examples/mini_sphere.txt --output /tmp/mini-sphere-wireframe.html
```

Open the generated HTML in a browser. Drag the wireframe, use its rotation/tilt buttons, or use the arrow keys. The viewer uses inline SVG, CSS, and JavaScript; it does not load a 3D library or other external assets.

**Interpretation limit:** the 3D output is a partial stitch-count-anchor diagram—a hypothetical circular profile, not a simulation of a complete finished object. Ring and component positions are assumed. Sixteen numerical table sequences remain unsupported. Flat rows, assembly instructions, and attachments are outside the modeler's scope. The diagram does not model individual stitch topology, seams, fabric, stuffing, or a fully assembled object. Its normalized coordinates have no physical units and do not represent gauge, dimensions, fit, or fabric behavior. The visualizations do not verify pattern safety or correctness and are not construction previews or product validation.

## Tests

```bash
python -m pytest tests/test_pattern_visualizers.py -q
```
