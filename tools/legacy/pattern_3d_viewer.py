"""Build a draggable 3D wireframe from explicitly stated round counts.

The model is a unitless, rotationally symmetric profile derived from count
annotations only. It is not a representation of a finished crochet piece.
"""

from __future__ import annotations

import argparse
import json
import math
from collections import defaultdict
from pathlib import Path
from typing import Any

try:  # direct script/import from repository root
    from pattern_2d_visualizer import RoundCount, parse_stated_round_counts
except ImportError:  # pragma: no cover - allows package-style execution too
    from .pattern_2d_visualizer import RoundCount, parse_stated_round_counts


DISCLAIMER = (
    "Partial stitch-count-anchor diagram only — a hypothetical circular "
    "profile, not a simulation of a complete finished object. Ring and "
    "component positions are assumed. Sixteen numerical table sequences "
    "remain unsupported. Flat rows, assembly instructions, and attachments "
    "are outside the modeler's scope. The diagram does not model individual "
    "stitch topology, seams, fabric, stuffing, or a fully assembled object, "
    "and it does not verify pattern safety or correctness. Coordinates are "
    "normalized and unitless; gauge, dimensions, and fit are not represented."
)
DEFAULT_DEMO_PATTERN = "\n".join(
    (
        "Round 1: 6 sc into magic ring (6)",
        "Round 2: inc x 6 (12)",
        "Round 3: (sc, inc) x 6 (18)",
        "Round 4: (2 sc, inc) x 6 (24)",
        "Round 5: sc in each stitch around (24)",
        "Round 6: (2 sc, dec) x 6 (18)",
    )
)

_PALETTE = ("#137C8B", "#C65D3B", "#6259A7", "#70923D", "#9C4F7C", "#B17B19")
_MIN_SEGMENTS = 12
_MAX_SEGMENTS = 128


def _validate_segments(segments: int) -> None:
    if isinstance(segments, bool) or not isinstance(segments, int):
        raise TypeError("segments must be an integer")
    if not _MIN_SEGMENTS <= segments <= _MAX_SEGMENTS:
        raise ValueError(f"segments must be between {_MIN_SEGMENTS} and {_MAX_SEGMENTS}")


def _round_groups(records: list[RoundCount]) -> dict[int, list[RoundCount]]:
    groups: dict[int, list[RoundCount]] = defaultdict(list)
    for record in records:
        groups[record.series].append(record)
    return dict(sorted(groups.items()))


def _build_rings(pattern_text: str, segments: int) -> list[dict[str, Any]]:
    _validate_segments(segments)
    records = parse_stated_round_counts(pattern_text)
    if not records:
        return []

    groups = _round_groups(records)
    maximum_count = max(record.stitch_count for record in records)
    maximum_span = max(
        max(group_record.round_number for group_record in group)
        - min(group_record.round_number for group_record in group)
        for group in groups.values()
    )
    maximum_span = max(maximum_span, 1)
    series_count = len(groups)
    rings: list[dict[str, Any]] = []

    for series_index, (series, group) in enumerate(groups.items()):
        min_round = min(record.round_number for record in group)
        center_x = (series_index - (series_count - 1) / 2) * 2.6
        for record in group:
            radius = record.stitch_count / maximum_count if maximum_count else 0.0
            height = (record.round_number - min_round) / maximum_span
            vertices = []
            for vertex_index in range(segments):
                angle = 2 * math.pi * vertex_index / segments
                vertices.append(
                    {
                        "x": round(center_x + radius * math.cos(angle), 8),
                        "y": round(height, 8),
                        "z": round(radius * math.sin(angle), 8),
                    }
                )
            rings.append(
                {
                    "series": series,
                    "round_number": record.round_number,
                    "stitch_count": record.stitch_count,
                    "source_line": record.source_line,
                    "vertices": vertices,
                }
            )
    return rings


class Pattern3DViewer:
    """Create a self-contained interactive SVG wireframe viewer."""

    def __init__(self):
        # Only wireframe rendering is implemented; solid/textured modes would
        # imply material or stitch-surface detail this model does not contain.
        self.render_modes = ["wireframe"]

    def generate_3d_coordinates(self, pattern_text: str, segments: int = 32) -> list[dict[str, float | int]]:
        """Return normalized vertices for each stated round-count ring.

        Each vertex includes the source series, round number, and stated stitch
        count. Coordinates are dimensionless and must not be treated as mm or
        as measurements of a crocheted object.
        """

        rings = _build_rings(pattern_text, segments)
        coordinates: list[dict[str, float | int]] = []
        for ring in rings:
            for vertex_index, vertex in enumerate(ring["vertices"]):
                coordinates.append(
                    {
                        **vertex,
                        "series": ring["series"],
                        "round_number": ring["round_number"],
                        "stitch_count": ring["stitch_count"],
                        "source_line": ring["source_line"],
                        "vertex_index": vertex_index,
                    }
                )
        return coordinates

    def create_rotation_animation(
        self,
        pattern_text: str = DEFAULT_DEMO_PATTERN,
        segments: int = 32,
    ) -> str:
        """Return a standalone HTML page with a mouse/touch-rotatable wireframe.

        The historical method name is kept for compatibility; the output is an
        interactive viewer, not a pre-rendered animation or crochet simulation.
        """

        rings = _build_rings(pattern_text, segments)
        payload = json.dumps(
            {"rings": rings, "segments": segments, "palette": _PALETTE},
            separators=(",", ":"),
            ensure_ascii=True,
            allow_nan=False,
        ).replace("</", "<\\/")
        return _viewer_html(payload)

    def create_interactive_html(
        self,
        pattern_text: str,
        segments: int = 32,
    ) -> str:
        """Clearer alias for :meth:`create_rotation_animation`."""

        return self.create_rotation_animation(pattern_text, segments=segments)

    def save_html(
        self,
        pattern_text: str,
        output_path: str | Path,
        segments: int = 32,
    ) -> Path:
        path = Path(output_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            self.create_rotation_animation(pattern_text, segments=segments),
            encoding="utf-8",
        )
        return path


def _viewer_html(payload: str) -> str:
    return f'''<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Partial hypothetical crochet round-count anchor diagram</title>
<style>
  :root {{ color-scheme: light; font-family: system-ui, -apple-system, "Segoe UI", sans-serif; }}
  * {{ box-sizing: border-box; }}
  body {{ margin: 0; background: #f3f6f7; color: #17242b; }}
  main {{ width: min(100% - 24px, 1040px); margin: 22px auto; }}
  h1 {{ margin: 0 0 8px; font-size: clamp(1.45rem, 4vw, 2rem); }}
  .intro {{ margin: 0 0 16px; color: #43545d; line-height: 1.5; }}
  .disclaimer {{ margin: 0 0 16px; border-left: 5px solid #b94f37; border-radius: 6px; padding: 12px 14px; background: #fff1eb; line-height: 1.5; }}
  .viewer {{ overflow: hidden; border: 1px solid #cbd5db; border-radius: 12px; background: #fff; box-shadow: 0 8px 24px rgba(20, 42, 55, .08); }}
  .controls {{ display: flex; flex-wrap: wrap; gap: 8px; padding: 12px; border-bottom: 1px solid #e0e6e9; }}
  button {{ min-height: 40px; border: 1px solid #9daeb7; border-radius: 7px; padding: 7px 12px; background: #f8fafb; color: #17242b; font: inherit; cursor: pointer; }}
  button:hover {{ background: #e9f1f3; }}
  button:focus-visible, svg:focus-visible {{ outline: 3px solid #176b9b; outline-offset: 2px; }}
  button:disabled {{ opacity: .48; cursor: not-allowed; }}
  svg {{ display: block; width: 100%; height: auto; min-height: 280px; background: linear-gradient(#fff, #f9fbfc); touch-action: none; cursor: grab; }}
  svg.dragging {{ cursor: grabbing; }}
  .edge {{ fill: none; stroke-linecap: round; }}
  .axis-label {{ font-size: 13px; fill: #41545d; }}
  .empty {{ fill: #4b5960; font-size: 18px; }}
  .status {{ margin: 0; padding: 0 14px 12px; color: #4b5960; font-size: .92rem; }}
  .footnote {{ margin: 12px 2px 0; color: #53636b; font-size: .9rem; line-height: 1.5; }}
  @media (max-width: 560px) {{ main {{ width: min(100% - 12px, 1040px); margin: 10px auto; }} .controls {{ gap: 6px; }} button {{ flex: 1 1 42%; }} svg {{ min-height: 220px; }} }}
</style>
</head>
<body>
<main>
  <h1>Rotatable partial stitch-count-anchor diagram</h1>
  <p class="intro">This schematic wireframe uses explicit round counts to suggest a hypothetical circular profile. Ring placement, anchor locations, and spacing are assumed—not taken from construction instructions. Drag the drawing, use the rotation buttons, or use the arrow keys.</p>
  <aside class="disclaimer" role="note"><strong>Hypothetical only:</strong> {DISCLAIMER}</aside>
  <section class="viewer" aria-label="Interactive hypothetical circular profile viewer">
    <div class="controls" aria-label="Wireframe rotation controls">
      <button type="button" data-yaw="-0.22" aria-label="Rotate left">⟲ Rotate left</button>
      <button type="button" data-yaw="0.22" aria-label="Rotate right">⟳ Rotate right</button>
      <button type="button" data-pitch="-0.16" aria-label="Tilt up">↑ Tilt up</button>
      <button type="button" data-pitch="0.16" aria-label="Tilt down">↓ Tilt down</button>
      <button type="button" id="reset-view">Reset view</button>
      <button type="button" id="auto-rotate">Start slow rotation</button>
    </div>
    <svg id="wireframe" viewBox="0 0 900 620" role="img" tabindex="0" aria-label="Rotatable partial stitch-count-anchor diagram derived from stated round counts">
      <g id="geometry"></g>
      <text id="empty-message" class="empty" x="450" y="310" text-anchor="middle" hidden>No explicit round counts found; no profile was inferred.</text>
    </svg>
    <p class="status" id="viewer-status" aria-live="polite">Drag to rotate. Arrow keys also rotate the wireframe.</p>
  </section>
  <p class="footnote">Sixteen numerical table sequences remain unsupported. Flat rows, assembly instructions, and attachments are outside this modeler's scope. This partial diagram does not show actual stitch anchors or a complete finished object; it is not a construction preview, fit check, pattern-safety check, or correctness validation.</p>
</main>
<script>
"use strict";
const MODEL = {payload};
const svg = document.getElementById("wireframe");
const geometry = document.getElementById("geometry");
const emptyMessage = document.getElementById("empty-message");
const status = document.getElementById("viewer-status");
const width = 900, height = 620;
let yaw = -0.62, pitch = 0.35, dragging = false, lastX = 0, lastY = 0, autoRotate = false;
const initialView = {{ yaw, pitch }};
const rings = MODEL.rings;
const palette = MODEL.palette;

function rotatePoint(point) {{
  const cy = Math.cos(yaw), sy = Math.sin(yaw);
  const cp = Math.cos(pitch), sp = Math.sin(pitch);
  const x = point.x * cy - point.z * sy;
  const z1 = point.x * sy + point.z * cy;
  const y = point.y * cp - z1 * sp;
  const z = point.y * sp + z1 * cp;
  return {{ x, y, z }};
}}
function element(name, attrs) {{
  const node = document.createElementNS("http://www.w3.org/2000/svg", name);
  for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, String(value));
  return node;
}}
function render() {{
  while (geometry.firstChild) geometry.removeChild(geometry.firstChild);
  emptyMessage.hidden = rings.length !== 0;
  if (!rings.length) {{
    document.querySelectorAll(".controls button").forEach(button => button.disabled = true);
    status.textContent = "No explicit round counts were found. No profile was generated.";
    return;
  }}
  const transformed = rings.map(ring => ({{
    ...ring,
    points: ring.vertices.map(rotatePoint)
  }}));
  const allPoints = transformed.flatMap(ring => ring.points);
  const minX = Math.min(...allPoints.map(point => point.x));
  const maxX = Math.max(...allPoints.map(point => point.x));
  const minY = Math.min(...allPoints.map(point => point.y));
  const maxY = Math.max(...allPoints.map(point => point.y));
  const spanX = Math.max(maxX - minX, 0.25), spanY = Math.max(maxY - minY, 0.25);
  const scale = Math.min(350 / spanX, 285 / spanY);
  const centerX = width / 2 - ((minX + maxX) / 2) * scale;
  const centerY = height / 2 + ((minY + maxY) / 2) * scale;
  const screen = point => ({{ x: centerX + point.x * scale, y: centerY - point.y * scale }});
  const edges = [];
  for (const ring of transformed) {{
    const ringColor = palette[(ring.series - 1) % palette.length];
    for (let i = 0; i < ring.points.length; i += 1) {{
      const a = ring.points[i], b = ring.points[(i + 1) % ring.points.length];
      edges.push({{ a, b, color: ringColor, kind: "ring", depth: (a.z + b.z) / 2,
        label: `Series ${{ring.series}}, round ${{ring.round_number}}, ${{ring.stitch_count}} stated stitches` }});
    }}
  }}
  const bySeries = new Map();
  for (const ring of transformed) {{
    if (!bySeries.has(ring.series)) bySeries.set(ring.series, []);
    bySeries.get(ring.series).push(ring);
  }}
  for (const group of bySeries.values()) {{
    group.sort((a, b) => a.round_number - b.round_number);
    for (let r = 1; r < group.length; r += 1) {{
      const previous = group[r - 1], current = group[r];
      if (current.round_number !== previous.round_number + 1) continue;
      const color = palette[(current.series - 1) % palette.length];
      for (let i = 0; i < MODEL.segments; i += 4) {{
        const a = previous.points[i], b = current.points[i];
        edges.push({{ a, b, color, kind: "rail", depth: (a.z + b.z) / 2,
          label: `Rounds ${{previous.round_number}}–${{current.round_number}}, series ${{current.series}}` }});
      }}
    }}
  }}
  edges.sort((a, b) => a.depth - b.depth);
  for (const edge of edges) {{
    const a = screen(edge.a), b = screen(edge.b);
    const opacity = Math.max(0.24, Math.min(0.92, 0.42 + edge.depth * 0.42));
    const line = element("line", {{
      x1: a.x.toFixed(2), y1: a.y.toFixed(2), x2: b.x.toFixed(2), y2: b.y.toFixed(2),
      stroke: edge.color, "stroke-width": edge.kind === "ring" ? 1.5 : 1.1,
      "stroke-opacity": opacity, class: "edge"
    }});
    const title = element("title", {{}});
    title.textContent = edge.label;
    line.appendChild(title);
    geometry.appendChild(line);
  }}
  // Label a sparse subset of rings to keep long patterns readable.
  const labelEvery = Math.max(1, Math.ceil(transformed.length / 12));
  transformed.forEach((ring, index) => {{
    if (index % labelEvery !== 0 && index !== transformed.length - 1) return;
    const point = screen(ring.points[0]);
    const label = element("text", {{ x: (point.x + 5).toFixed(2), y: (point.y - 5).toFixed(2),
      fill: "#263740", "font-size": "10", "font-family": "system-ui, sans-serif" }});
    label.textContent = `R${{ring.round_number}} · ${{ring.stitch_count}}`;
    geometry.appendChild(label);
  }});
  status.textContent = `${{rings.length}} stated round-count ring(s) · normalized, unitless profile · drag or use controls to rotate`;
}}

document.querySelectorAll("button[data-yaw]").forEach(button => button.addEventListener("click", () => {{
  yaw += Number(button.dataset.yaw); render();
}}));
document.querySelectorAll("button[data-pitch]").forEach(button => button.addEventListener("click", () => {{
  pitch = Math.max(-1.25, Math.min(1.25, pitch + Number(button.dataset.pitch))); render();
}}));
document.getElementById("reset-view").addEventListener("click", () => {{ yaw = initialView.yaw; pitch = initialView.pitch; render(); }});
const autoButton = document.getElementById("auto-rotate");
autoButton.addEventListener("click", () => {{
  autoRotate = !autoRotate;
  autoButton.textContent = autoRotate ? "Pause rotation" : "Start slow rotation";
  if (autoRotate) requestAnimationFrame(animate);
}});
function animate() {{
  if (!autoRotate) return;
  yaw += 0.006;
  render();
  requestAnimationFrame(animate);
}}
svg.addEventListener("pointerdown", event => {{ dragging = true; lastX = event.clientX; lastY = event.clientY; svg.classList.add("dragging"); svg.setPointerCapture(event.pointerId); }});
svg.addEventListener("pointermove", event => {{
  if (!dragging) return;
  yaw += (event.clientX - lastX) * 0.012;
  pitch = Math.max(-1.25, Math.min(1.25, pitch + (event.clientY - lastY) * 0.009));
  lastX = event.clientX; lastY = event.clientY; render();
}});
function stopDrag() {{ dragging = false; svg.classList.remove("dragging"); }}
svg.addEventListener("pointerup", stopDrag);
svg.addEventListener("pointercancel", stopDrag);
svg.addEventListener("keydown", event => {{
  const step = 0.14;
  if (event.key === "ArrowLeft") yaw -= step;
  else if (event.key === "ArrowRight") yaw += step;
  else if (event.key === "ArrowUp") pitch = Math.min(1.25, pitch + step);
  else if (event.key === "ArrowDown") pitch = Math.max(-1.25, pitch - step);
  else return;
  event.preventDefault(); render();
}});
render();
</script>
<noscript><p>JavaScript is needed to rotate this inline SVG wireframe. The disclaimer above still applies: this is not a finished-piece model.</p></noscript>
</body>
</html>'''


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pattern", nargs="?", type=Path, help="pattern text/Markdown file")
    parser.add_argument("--output", "-o", type=Path, default=Path("crochet-3d-wireframe.html"))
    parser.add_argument("--segments", type=int, default=32, help="vertices per circular ring (12–128)")
    args = parser.parse_args()

    pattern_text = args.pattern.read_text(encoding="utf-8") if args.pattern else DEFAULT_DEMO_PATTERN
    output_path = Pattern3DViewer().save_html(pattern_text, args.output, segments=args.segments)
    print(f"Wrote hypothetical circular-profile viewer: {output_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
