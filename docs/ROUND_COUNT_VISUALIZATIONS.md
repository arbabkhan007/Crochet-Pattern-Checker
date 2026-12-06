# Round-count visualizations

The repository's lightweight visualizers use only round numbers and stitch counts explicitly stated in pattern text.

## 2D count chart

Create a standalone SVG chart:

```bash
python pattern_2d_visualizer.py examples/mini_sphere.txt --output /tmp/mini-sphere-counts.svg
```

For a terminal plot instead:

```bash
python pattern_2d_visualizer.py examples/mini_sphere.txt --format ascii
```

The parser recognizes lines such as `Round 3: ... (18)`, `R3: ... (18)`, and Markdown tables with a `Sts`/`Count` column. A range such as `Rounds 4-6: sc around (24)` is expanded because the stated count applies to each round in the range. Lines with no explicit end count are omitted; gaps are not interpolated. A numbering reset starts another plotted series.

## Rotatable wireframe

Create a self-contained HTML viewer:

```bash
python pattern_3d_viewer.py examples/mini_sphere.txt --output /tmp/mini-sphere-wireframe.html
```

Open the generated HTML in a browser. Drag the wireframe, use its rotation/tilt buttons, or use the arrow keys. The viewer uses inline SVG, CSS, and JavaScript; it does not load a 3D library or other external assets.

**Interpretation limit:** the rotatable 3D wireframes show hypothetical circular profiles derived from stated round counts, not finished crochet pieces. They omit stitch topology, seams, stuffing, and assembly. The normalized coordinates have no physical units and do not model gauge, dimensions, fit, or fabric behavior. These views are orientation aids, not pattern or product validation.

## Tests

```bash
python -m pytest tests/test_pattern_visualizers.py -q
```
