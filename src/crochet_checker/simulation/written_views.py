"""Write written-view assets and explicit simulation readiness metadata."""

from __future__ import annotations

from pathlib import Path
import json

from .adaptive import AdaptiveCalibrationStore
from .assembly_map import assembly_map_svg, written_assembly
from .calibration import SimulationEstimate, SimulationInputs, estimate_pattern
from .geometry_map import geometry_map_svg, geometry_table_csv, written_geometry
from .stitch_sim import simulate_stitches, stitch_map_svg, stitch_model_obj, stitch_table_csv
from .surface import simulate_surface

SHAPE_NOTE = (
    "The shape mesh does not track each loop. It is not a measured size and not a photo."
)


def write_written_views(
    pattern,
    out_dir,
    stem: str,
    *,
    simulation_inputs: SimulationInputs | None = None,
    adaptive_store: AdaptiveCalibrationStore | None = None,
) -> dict:
    """Save written views, readiness JSON, and measurements only when measured.

    Adaptive corrections are opt-in through `adaptive_store` and are applied
    only when measured inputs match a reviewed local profile. Existing callers
    retain assumed-mode behavior.
    """
    folder = Path(out_dir)
    folder.mkdir(parents=True, exist_ok=True)
    stitch_sim = simulate_stitches(pattern)
    assembly = written_assembly(pattern)
    geometry = written_geometry(pattern, stitch_sim)
    mesh = simulate_surface(pattern)
    estimate: SimulationEstimate = estimate_pattern(
        pattern,
        simulation_inputs,
        adaptive_store=adaptive_store,
    )
    readiness = estimate.readiness
    files = {
        "simulation_readiness.json": json.dumps(readiness.model_dump(mode="json"), indent=2) + "\n",
        "stitch_map.svg": stitch_map_svg(stitch_sim, stem),
        "stitch_sim.obj": stitch_model_obj(stitch_sim),
        "stitch_map.csv": stitch_table_csv(stitch_sim),
        "assembly_map.svg": assembly_map_svg(assembly, stem),
        "geometry_map.svg": geometry_map_svg(geometry, stem),
        "geometry_map.csv": geometry_table_csv(geometry),
        "shape_mesh.obj": "# " + SHAPE_NOTE + "\n" + mesh.to_obj(),
    }
    if estimate.measurements is not None:
        files["simulation_measurements.json"] = (
            json.dumps(
                {
                    "measurements": estimate.measurements.model_dump(mode="json"),
                    "readiness": readiness.model_dump(mode="json"),
                    "adaptive_profile": (
                        estimate.adaptation.model_dump(mode="json")
                        if estimate.adaptation is not None
                        else None
                    ),
                },
                indent=2,
            )
            + "\n"
        )
    for name, body in files.items():
        (folder / name).write_text(body, encoding="utf-8")
    return {
        "stitch_sim": stitch_sim,
        "assembly": assembly,
        "geometry": geometry,
        "mesh": mesh,
        "estimate": estimate,
        "readiness": readiness,
        "files": files,
    }
