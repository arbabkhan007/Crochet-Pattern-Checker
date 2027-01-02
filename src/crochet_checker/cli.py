"""Command-line interface for the Crochet Pattern Checker."""

import asyncio
import copy
import json
import sys
from pathlib import Path

import click
from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from .parser import CrochetParser
from .validation import FourLayerValidationPipeline, Severity, validate_pattern


def _json_key(key):
    if isinstance(key, tuple):
        parts = [str(part).splitlines()[0].strip() for part in key]
        if len(parts) == 2:
            return parts[0] + " round " + parts[1]
        return " ".join(parts)
    return str(key)


def _json_ready(value):
    if isinstance(value, dict):
        return {_json_key(key): _json_ready(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_json_ready(item) for item in value]
    return value


console = Console()


def _combined_status(legacy_status: str, canonical_status: str) -> str:
    """Reconcile the legacy and canonical verdicts into one headline status.

    The canonical engine's own line is always shown as-is; this only
    decides the headline status so the CLI never presents PASS beside a
    canonical failure (or vice versa):

    - legacy ERROR stays ERROR (the legacy checks cover counts the
      canonical engine does not, e.g. joins/transitions);
    - any canonical non-pass (VERIFIED_FAIL / EXECUTION_ERROR) without a
      legacy ERROR becomes NEEDS_REVIEW -- the engines disagree, so the
      checker is not entitled to claim the pattern passes;
    - otherwise the legacy status stands (PASS, PASS_WITH_WARNINGS, or
      NEEDS_REVIEW for lines the legacy validator could not calculate).
    """
    if legacy_status == "ERROR":
        return "ERROR"
    if canonical_status != "VERIFIED_PASS":
        return "NEEDS_REVIEW"
    return legacy_status


@click.group()
@click.version_option(version="1.0.0", prog_name="crochet-pattern-checker")
def cli():
    """Crochet Pattern Checker - Verify, Visualize, and Publish crochet patterns."""


@cli.command("check")
@click.argument("pattern_file", type=click.Path(exists=True))
@click.option("--strict", is_flag=True)
@click.option("--json", "output_json", is_flag=True)
@click.option("--verbose", "-v", is_flag=True)
def check(pattern_file, strict, output_json, verbose):
    """Check a crochet pattern."""
    from crochet_checker.utils import read_pattern_file

    text = read_pattern_file(pattern_file)
    # Canonical deterministic engine (spec §16): every production entry point
    # runs the SAME authoritative engine and exposes its COMPLETE normalized
    # output. The legacy validation report below remains for compatibility.
    from crochet_checker.verification.engine import verify_text as _verify_text

    canonical = _verify_text(text, pid=Path(pattern_file).stem or "pattern")
    if not output_json:
        console.print("\n[bold]Crochet Pattern Checker[/bold] v1.0.0")
        console.print(f"Checking: [cyan]{Path(pattern_file).name}[/cyan]\n")
        console.print(
            f"[bold]Canonical engine:[/bold] {canonical.status} "
            f"(ending count {canonical.ending_count})"
        )
    pattern = CrochetParser().parse(text)
    if not output_json:
        console.print(f"[bold]Construction:[/bold] {pattern.construction.value}")
        items = pattern.rounds or pattern.rows
        console.print(f"[bold]Total:[/bold] {len(items)}")
        prev = 0
        for i, r in enumerate(items):
            num = r.round_number if hasattr(r, "round_number") else r.row_number
            sc = (
                r.computed_stitch_count
                if i == 0
                else r.compute_stitch_count_with_context(prev)
            )
            dc = sc
            for inst in r.instructions:
                if inst.stated_stitch_count is not None:
                    dc = inst.stated_stitch_count
                    break
            console.print(
                f"  {chr(8220) + 'Round' if hasattr(r, 'round_number') else 'Row'} {num}: {dc} stitches"
            )
            prev = dc
        console.print()
    from crochet_checker.validation.validator import apply_empty_pattern_verdict
    report = apply_empty_pattern_verdict(validate_pattern(pattern, strict=strict))
    from .verification.limits import purchase_blockers, skipped_line, unread_notes

    notes = list(dict.fromkeys([*report.not_checked, *unread_notes(text)]))
    # One reconciled headline status (see _combined_status): the canonical
    # line above stays visible, but the report status must not contradict it.
    combined_status = _combined_status(str(report.overall_status), str(canonical.status))
    from crochet_checker.verification.verdict import shared_verdict
    shared = shared_verdict(text, report=report, canonical=canonical)
    if output_json:
        payload = report.to_dict()
        payload["legacy_status"] = str(report.overall_status)
        payload["combined_status"] = combined_status
        payload["verdict"] = shared["verdict"]
        payload["engines"] = shared["engines"]
        payload["engines_agree"] = shared["engines_agree"]
        payload["not_checked"] = notes
        payload["not_a_purchase"] = purchase_blockers()
        payload["not_run"] = skipped_line()
        # Complete normalized canonical-engine output for cross-entry-point
        # parity (compared byte-for-byte by verification/entry_points.py).
        payload["canonical_engine"] = canonical.to_dict()
        click.echo(json.dumps(_json_ready(payload), indent=2, default=str))
        if not report.valid or report.errors:
            sys.exit(1)
        return
    display_report = report
    if combined_status != str(report.overall_status):
        display_report = copy.copy(report)
        display_report.overall_status = combined_status
        if combined_status == "NEEDS_REVIEW":
            # No numeric score beside a needs-review headline (the legacy
            # score was computed for a pass the canonical engine disputes).
            display_report.score = None
    console.print(f"[bold]Verdict (all engines):[/bold] {shared['verdict']}")
    _display(display_report, verbose)
    if notes:
        console.print("\n[bold]Not checked[/bold]")
        for note in notes:
            console.print(f"  [dim]-[/dim] {note}")
    console.print("\n[bold]Not a purchase[/bold]")
    for item in purchase_blockers():
        console.print(f"  [dim]-[/dim] {item}")
    console.print(f"\n[dim]{skipped_line()}[/dim]")
    if not report.valid or report.errors:
        sys.exit(1)


def _find_lessons_root() -> Path:
    """Nearest ancestor (including cwd) holding consensus_lessons/, else cwd."""
    here = Path.cwd().resolve()
    for parent in (here, *here.parents):
        if (parent / "consensus_lessons").is_dir():
            return parent
    return here


@cli.command("report-mistake")
@click.argument("pattern_file", type=click.Path(exists=True))
@click.option(
    "--root",
    type=click.Path(file_okay=False),
    default=None,
    help="Repository root holding consensus_lessons/ (default: search upward from cwd).",
)
@click.option("--slug", default=None, help="Draft id slug (default: from the file name).")
def report_mistake(pattern_file, root, slug):
    """Draft a lesson record from a mistake example file.

    Writes ONLY a new unapproved draft under consensus_lessons_drafts/.
    A draft never changes checker behavior: a person must supply the
    corrected text, root cause and rule, set status/approved_by, and
    move the folder into consensus_lessons/ before CI replays it. This
    command never edits checker rules, expected answers or tests.
    """
    import datetime as _dt
    import json as _json
    import re as _re

    try:
        source_text = Path(pattern_file).read_text(encoding="utf-8")
    except UnicodeDecodeError as exc:
        raise click.ClickException("could not read the file as UTF-8 text") from exc

    base = Path(root) if root else _find_lessons_root()
    drafts = base / "consensus_lessons_drafts"
    drafts.mkdir(parents=True, exist_ok=True)

    raw_slug = slug or Path(pattern_file).stem
    clean_slug = _re.sub(r"[^a-z0-9]+", "-", raw_slug.lower()).strip("-") or "mistake"
    today = _dt.date.today().isoformat()
    stamp = today.replace("-", "")
    record_id = f"draft-{stamp}-{clean_slug}"
    folder = drafts / record_id
    suffix = 2
    while folder.exists():
        record_id = f"draft-{stamp}-{clean_slug}-{suffix}"
        folder = drafts / record_id
        suffix += 1
    folder.mkdir(parents=True)

    (folder / "wrong.txt").write_text(source_text, encoding="utf-8")
    (folder / "corrected.txt").write_text(
        "# TODO (human): write the corrected counterpart here.\n", encoding="utf-8"
    )
    (folder / "lesson.txt").write_text(
        "TODO: lesson title\n\n"
        "How: TODO root cause — why the wrong result happened.\n\n"
        "What: TODO wrong result vs expected result.\n",
        encoding="utf-8",
    )
    meta = {
        "id": record_id,
        "date": today,
        "kind": "unclassified",
        "input": "wrong.txt",
        "expected_result_file": "corrected.txt",
        "root_cause": "lesson.txt (How block)",
        "rule": "",
        "test": "tests/test_lessons_replay.py::test_lesson_replay",
        "status": "draft",
        "approved_by": None,
        "expected": {"wrong": {}, "corrected": {}},
    }
    (folder / "meta.json").write_text(
        _json.dumps(meta, indent=2) + "\n", encoding="utf-8"
    )
    click.echo(f"Draft lesson recorded at {folder}")
    click.echo("Next steps (human): fill corrected.txt, lesson.txt How/What and meta rule;")
    click.echo('set status to "approved" with your name in approved_by, then move the folder')
    click.echo("into consensus_lessons/ so CI replays it.")


@cli.command("render")
@click.argument("pattern_file", type=click.Path(exists=True))
@click.option("--output", "-o", default="output")
def render(pattern_file, output):
    """Generate visual diagrams and charts."""
    from crochet_checker.utils import read_pattern_file

    from .visualization import (
        generate_circle_diagram,
        generate_crochet_chart,
        generate_stitch_count_chart,
        measure_pattern,
        render_2d_preview,
    )

    text = read_pattern_file(pattern_file)
    pattern = CrochetParser().parse(text)
    report = validate_pattern(pattern)
    stem = Path(pattern_file).stem
    out_dir = Path(output) / stem
    out_dir.mkdir(parents=True, exist_ok=True)
    console.print(f"Generating visuals for [cyan]{Path(pattern_file).name}[/cyan]")
    (out_dir / "diagram.svg").write_text(generate_circle_diagram(pattern))
    console.print("  OK diagram.svg")
    (out_dir / "stitch_counts.svg").write_text(generate_stitch_count_chart(pattern))
    console.print("  OK stitch_counts.svg")
    (out_dir / "crochet_chart.svg").write_text(generate_crochet_chart(pattern))
    console.print("  OK crochet_chart.svg")
    (out_dir / "preview.svg").write_text(render_2d_preview(pattern, report))
    console.print("  OK preview.svg")
    from .simulation.written_views import write_written_views

    views = write_written_views(pattern, out_dir, stem)
    stitch_sim = views["stitch_sim"]
    assembly = views["assembly"]
    console.print(
        f"  OK stitch_map.svg ({stitch_sim.stitch_count} written stitches, not a measurement)"
    )
    console.print("  OK stitch_map.csv (empty color means no color was written)")
    console.print(
        f"  OK stitch_sim.obj ({stitch_sim.stitch_count} written stitches, not a measurement)"
    )
    console.print(
        f"  OK assembly_map.svg ({len(assembly.edges)} written piece joins, not a stitch map)"
    )
    console.print("  OK geometry_map.svg (radius is a stitch count, not a millimetre)")
    console.print("  OK shape_mesh.obj (does not track each loop, not a measured size)")
    m = measure_pattern(pattern)
    console.print("\n[bold]Measurements:[/bold]")
    console.print(
        f"  Max radius: {m.max_radius_mm:.1f} mm ({m.max_radius_inches:.2f} in)"
    )
    console.print(
        f"  Max diameter: {m.max_radius_mm * 2:.1f} mm ({m.max_diameter_inches:.2f} in)"
    )
    console.print(
        f"  Total height: {m.total_height_mm:.1f} mm ({m.total_height_inches:.2f} in)"
    )
    console.print("  Not a measured swatch. The millimetres use an untested gauge.")
    console.print(f"  Max stitches: {m.max_stitch_count}")
    console.print(f"\n[green]Done! Files saved to {out_dir}[/green]")


@cli.command("measure")
@click.argument("pattern_file", type=click.Path(exists=True))
def measure(pattern_file):
    """Show pattern measurements."""
    from crochet_checker.utils import read_pattern_file

    from .visualization import measure_pattern

    text = read_pattern_file(pattern_file)
    pattern = CrochetParser().parse(text)
    m = measure_pattern(pattern)
    console.print("\n[bold]Pattern Measurements[/bold]")
    console.print(f"  Total rounds: {m.total_rounds}")
    console.print(f"  Max stitch count: {m.max_stitch_count}")
    console.print(
        f"  Max radius: {m.max_radius_mm:.1f} mm ({m.max_radius_inches:.2f} in)"
    )
    console.print(
        f"  Max circumference: {m.max_circumference_mm:.1f} mm ({m.max_circumference_inches:.2f} in)"
    )
    console.print(
        f"  Total height: {m.total_height_mm:.1f} mm ({m.total_height_inches:.2f} in)"
    )
    console.print("  Not a measured swatch. The millimetres use an untested gauge.")


def _finding_location(finding) -> str:
    """Render a finding location, omitting the brackets when there is none."""
    loc = getattr(finding, "location", None)
    if isinstance(loc, (list, tuple)):
        parts = [str(part).strip() for part in loc if str(part).strip()]
        return f"[{', '.join(parts)}] " if parts else ""
    loc = str(loc or "").strip()
    return f"[{loc}] " if loc else ""


def _sub_findings(sub) -> list | None:
    """Findings list from a sub-report stored as object, dict, or bare list."""
    if sub is None:
        return None
    if isinstance(sub, dict):
        found = sub.get("findings")
        return list(found) if found is not None else None
    if isinstance(sub, (list, tuple)):
        return list(sub)
    found = getattr(sub, "findings", None)
    return list(found) if found is not None else None


def _sub_errors(sub, findings) -> list | None:
    """Errors list from a sub-report, derived from findings when absent."""
    if isinstance(sub, dict) and sub.get("errors") is not None:
        return list(sub["errors"])
    errors = getattr(sub, "errors", None)
    if errors is not None:
        return list(errors)
    if findings is None:
        return None
    return [f for f in findings
            if getattr(f, "severity", None) in (Severity.ERROR, Severity.CRITICAL)]


def _display(report, verbose=False):
    status = report.overall_status
    colors = {
        "PASS": "green",
        "PASS_WITH_WARNINGS": "yellow",
        "NEEDS_REVIEW": "orange3",
        "ERROR": "red",
    }
    c = colors.get(status, "white")
    t = Text()
    t.append("Status: ", style="bold")
    t.append(status, style=f"bold {c}")
    score_text = report.score_text
    t.append(f"  |  Score: {score_text}", style="bold")
    console.print(Panel(t, title="Validation Report", border_style=c))
    table = Table(title="Summary")
    table.add_column("Check", style="cyan")
    table.add_column("Status")
    table.add_column("Findings")
    rows = 0
    stitch_counts = getattr(report, "stitch_counts", None)
    stitch_findings = _sub_findings(stitch_counts)
    stitch_errors = _sub_errors(stitch_counts, stitch_findings)
    if stitch_findings is not None or stitch_errors is not None:
        e = len(stitch_errors or [])
        w = len(
            [f for f in (stitch_findings or []) if f.severity == Severity.WARNING]
        )
        table.add_row(
            "Stitch Counts",
            Text("OK" if e == 0 else "X", style="green" if e == 0 else "red"),
            f"{e} errors, {w} warnings",
        )
        rows += 1
    transition_findings = _sub_findings(getattr(report, "row_transitions", None))
    if transition_findings is not None:
        e = len(
            [
                f
                for f in transition_findings
                if f.severity in (Severity.ERROR, Severity.CRITICAL)
            ]
        )
        table.add_row(
            "Transitions",
            Text("OK" if e == 0 else "warn", style="green" if e == 0 else "yellow"),
            f"{e} errors",
        )
        rows += 1
    if rows == 0:
        table.add_row(
            "Overall",
            Text(status, style=c),
            f"{len(report.errors)} errors, {len(report.warnings)} warnings",
        )
    console.print(table)
    finding_by_message = {
        getattr(rec, "message", ""): rec
        for rec in (getattr(report, "findings", None) or [])
    }

    def _detail_lines(finding):
        record = finding_by_message.get(getattr(finding, "message", str(finding)))
        if record is None:
            return
        expected = getattr(record, "expected", None)
        actual = getattr(record, "actual", None)
        if expected is not None and actual is not None:
            console.print(f"     expected {expected}, actual {actual}")
        suggestion = getattr(record, "suggestion", "")
        if suggestion:
            console.print(f"     Fix: {suggestion}")

    if report.errors:
        console.print("\n[bold red]ERRORS:[/bold red]")
        for f in report.errors:
            console.print(f"  [red]X[/red] {_finding_location(f)}{f.message}")
            _detail_lines(f)
    if report.warnings:
        console.print("\n[bold yellow]WARNINGS:[/bold yellow]")
        for f in report.warnings:
            console.print(f"  [yellow]![/yellow] {_finding_location(f)}{f.message}")
            _detail_lines(f)


@cli.command("render-3d")
@click.argument("pattern_file", type=click.Path(exists=True))
@click.option("--output", "-o", default="output")
def render_3d(pattern_file, output):
    """Generate 3D mesh from pattern."""
    from crochet_checker.utils import read_pattern_file

    from .simulation import analyze_pattern_shape, simulate_surface

    text = read_pattern_file(pattern_file)
    pattern = CrochetParser().parse(text)
    analysis = analyze_pattern_shape(pattern)
    mesh = simulate_surface(pattern)
    stem = Path(pattern_file).stem
    out_dir = Path(output) / stem
    out_dir.mkdir(parents=True, exist_ok=True)
    console.print(
        f"Shape: [cyan]{analysis.detected_shape.value}[/cyan] ({analysis.confidence:.0%})"
    )
    console.print(f"  {analysis.explanation}")
    console.print(f"Mesh: {mesh.vertex_count} verts, {mesh.face_count} faces")
    filepath = out_dir / f"{stem}.obj"
    mesh.save_obj(str(filepath))
    console.print(f"  Saved: [green]{filepath}[/green]")
    from .simulation.written_views import write_written_views

    views = write_written_views(pattern, out_dir, stem)
    stitch_sim = views["stitch_sim"]
    assembly = views["assembly"]
    console.print(
        f"  Saved: [green]{out_dir / 'stitch_sim.obj'}[/green] "
        f"({stitch_sim.stitch_count} written stitches, not a measurement)"
    )
    console.print(f"Piece joins: {len(assembly.edges)}  Not a stitch map.")
    console.print(f"  Saved: [green]{out_dir / 'assembly_map.svg'}[/green]")
    console.print(f"  Saved: [green]{out_dir / 'geometry_map.svg'}[/green]")
    console.print("  Geometry is not a millimetre measurement.")
    console.print("  Shape mesh does not track each loop. Not a measured size.")
    console.print(f"  Saved: [green]{out_dir / 'stitch_map.svg'}[/green]")
    console.print(f"  Saved: [green]{out_dir / 'geometry_map.svg'}[/green]")
    console.print("  Geometry is not a millimetre measurement.")
    console.print("  Shape mesh does not track each loop. Not a measured size.")


@cli.command("simulate")
@click.argument("pattern_file", type=click.Path(exists=True))
@click.option("--output", "-o", default="output")
def simulate_cmd(pattern_file, output):
    """Place one point per written stitch. Not a measurement or a photo."""
    from crochet_checker.utils import read_pattern_file

    from .simulation.written_views import write_written_views

    text = read_pattern_file(pattern_file)
    pattern = CrochetParser().parse(text)
    stem = Path(pattern_file).stem
    out_dir = Path(output) / stem
    views = write_written_views(pattern, out_dir, stem)
    stitch_sim = views["stitch_sim"]
    assembly = views["assembly"]
    console.print(
        f"Stitches: {stitch_sim.stitch_count}  Joins drawn: {stitch_sim.join_count}"
    )
    console.print(f"Piece joins: {len(assembly.edges)}  Not a stitch map.")
    console.print("Not a measured size. Not a photo. A missing join was not guessed.")
    for note in stitch_sim.notes[1:]:
        console.print(f"  {note}")
    console.print(f"  Saved: [green]{out_dir / 'stitch_map.svg'}[/green]")
    console.print(f"  Saved: [green]{out_dir / 'stitch_sim.obj'}[/green]")
    console.print(f"  Saved: [green]{out_dir / 'stitch_map.csv'}[/green]")
    console.print(f"  Saved: [green]{out_dir / 'assembly_map.svg'}[/green]")


def _load_adaptive_context(pattern_file, calibration_file, store_path, pattern_id, pattern_version):
    """Load an exact measured profile for the opt-in adaptive CLI commands."""
    from pydantic import ValidationError

    from crochet_checker.utils import read_pattern_file
    from .simulation import AdaptiveCalibrationStore, CalibrationSample, MeasurementMode, SimulationInputs

    pattern = CrochetParser().parse(read_pattern_file(pattern_file))
    try:
        calibration_data = json.loads(Path(calibration_file).read_text(encoding="utf-8"))
        sample = CalibrationSample.model_validate(calibration_data)
    except (OSError, json.JSONDecodeError, ValidationError) as exc:
        raise click.ClickException(f"Invalid calibration JSON: {exc}") from exc

    resolved_id = pattern_id or pattern.metadata.pattern_id or sample.pattern_id
    if pattern.metadata.pattern_id and resolved_id != pattern.metadata.pattern_id:
        raise click.ClickException("--pattern-id must match the pattern file's declared pattern_id")
    if sample.pattern_id != resolved_id:
        raise click.ClickException("calibration pattern_id must match the requested pattern_id")
    resolved_version = pattern_version or pattern.metadata.version
    inputs = SimulationInputs(
        mode=MeasurementMode.MEASURED,
        calibration=sample,
        pattern_id=resolved_id,
        pattern_version=resolved_version,
    )
    return pattern, inputs, AdaptiveCalibrationStore(store_path)


def _adaptive_profile_key(pattern, inputs):
    from .simulation import calibration_signature, pattern_revision_signature

    return (
        inputs.pattern_id,
        inputs.pattern_version or pattern.metadata.version,
        pattern_revision_signature(pattern),
        calibration_signature(inputs.calibration),
    )


@cli.group("adaptive")
def adaptive_group():
    """Record reviewed size feedback and inspect opt-in adaptive estimates."""


@adaptive_group.command("record")
@click.argument("pattern_file", type=click.Path(exists=True))
@click.argument("calibration_file", type=click.Path(exists=True))
@click.option("--specimen-id", required=True, help="Unique ID for one independently made physical item")
@click.option("--protocol", required=True, help="Conditioning and measurement protocol")
@click.option("--actual-width-mm", type=float, default=None, help="Measured maximum relaxed width/diameter")
@click.option("--actual-height-mm", type=float, default=None, help="Measured relaxed total height")
@click.option("--pattern-id", default=None, help="Overrides missing pattern metadata; must match the swatch")
@click.option("--pattern-version", default=None, help="Defaults to the pattern metadata version")
@click.option("--store", default=".crochet_learning/adaptive_measurements.sqlite3", show_default=True)
@click.option("--confirm", is_flag=True, required=True, help="Confirm these are real, reviewed measurements")
def adaptive_record(pattern_file, calibration_file, specimen_id, protocol, actual_width_mm, actual_height_mm, pattern_id, pattern_version, store, confirm):
    """Add one reviewed finished-item measurement to the local learning store."""
    from pydantic import ValidationError

    from .simulation import record_measurement_feedback

    pattern, inputs, learning_store = _load_adaptive_context(
        pattern_file, calibration_file, store, pattern_id, pattern_version
    )
    try:
        feedback = record_measurement_feedback(
            pattern,
            inputs,
            learning_store,
            specimen_id=specimen_id,
            measurement_protocol=protocol,
            confirmed_by_user=confirm,
            observed_max_width_mm=actual_width_mm,
            observed_total_height_mm=actual_height_mm,
        )
    except (ValueError, ValidationError) as exc:
        raise click.ClickException(str(exc)) from exc
    profile = learning_store.profile(*_adaptive_profile_key(pattern, inputs))
    click.echo(f"Recorded confirmed specimen {feedback.specimen_id} locally.")
    if profile is not None:
        click.echo(json.dumps(profile.model_dump(mode="json"), indent=2))


@adaptive_group.command("estimate")
@click.argument("pattern_file", type=click.Path(exists=True))
@click.argument("calibration_file", type=click.Path(exists=True))
@click.option("--pattern-id", default=None)
@click.option("--pattern-version", default=None)
@click.option("--store", default=".crochet_learning/adaptive_measurements.sqlite3", show_default=True)
def adaptive_estimate(pattern_file, calibration_file, pattern_id, pattern_version, store):
    """Estimate dimensions from a swatch and apply an eligible local correction."""
    from .simulation import estimate_pattern

    pattern, inputs, learning_store = _load_adaptive_context(
        pattern_file, calibration_file, store, pattern_id, pattern_version
    )
    result = estimate_pattern(pattern, inputs, adaptive_store=learning_store)
    click.echo(json.dumps(result.model_dump(mode="json"), indent=2))


@adaptive_group.command("show")
@click.argument("pattern_file", type=click.Path(exists=True))
@click.argument("calibration_file", type=click.Path(exists=True))
@click.option("--pattern-id", default=None)
@click.option("--pattern-version", default=None)
@click.option("--store", default=".crochet_learning/adaptive_measurements.sqlite3", show_default=True)
def adaptive_show(pattern_file, calibration_file, pattern_id, pattern_version, store):
    """List local feedback records for this exact pattern/material profile."""
    pattern, inputs, learning_store = _load_adaptive_context(
        pattern_file, calibration_file, store, pattern_id, pattern_version
    )
    rows = learning_store.list_feedback(*_adaptive_profile_key(pattern, inputs))
    click.echo(json.dumps([row.model_dump(mode="json") for row in rows], indent=2))


@adaptive_group.command("forget")
@click.argument("pattern_file", type=click.Path(exists=True))
@click.argument("calibration_file", type=click.Path(exists=True))
@click.option("--pattern-id", default=None)
@click.option("--pattern-version", default=None)
@click.option("--store", default=".crochet_learning/adaptive_measurements.sqlite3", show_default=True)
@click.option("--confirm", is_flag=True, required=True, help="Confirm deletion of this profile's feedback")
def adaptive_forget(pattern_file, calibration_file, pattern_id, pattern_version, store, confirm):
    """Delete all local feedback for an exact pattern/material profile."""
    pattern, inputs, learning_store = _load_adaptive_context(
        pattern_file, calibration_file, store, pattern_id, pattern_version
    )
    deleted = learning_store.forget_profile(*_adaptive_profile_key(pattern, inputs))
    click.echo(f"Deleted {deleted} feedback record(s). Adaptation is recalculated from remaining records.")


@cli.command("pdf")
@click.argument("pattern_file", type=click.Path(exists=True))
@click.option("--output", "-o", default=None, help="Output file path")
@click.option("--designer", default="", help="Designer name")
@click.option("--template", default="minimal", type=click.Choice(["minimal", "craft", "modern", "ocean", "berry", "sunset"]))
@click.option("--page-size", default="A4", type=click.Choice(["A4", "Letter", "A5", "Legal"]))
@click.option("--large-print", is_flag=True)
@click.option("--ink-saver", is_flag=True)
@click.option("--landscape", is_flag=True)
@click.option("--binding", default="none", type=click.Choice(["none", "left"]))
@click.option("--compact", is_flag=True)
@click.option("--no-marks", is_flag=True)
@click.option("--no-change", is_flag=True)
@click.option("--no-index", is_flag=True)
@click.option("--no-ruled-notes", is_flag=True)
@click.option("--no-used-stitches", is_flag=True)
@click.option("--duplex", is_flag=True)
@click.option("--cards", is_flag=True)
@click.option("--crop-marks", is_flag=True)
@click.option("--no-ladder", is_flag=True)
@click.option("--no-parse", is_flag=True)
@click.option("--no-maker", is_flag=True)
@click.option("--no-map", is_flag=True)
@click.option("--copyright", default="", help="Copyright line")
@click.option("--pattern-version", default="1.0")
@click.option("--no-cover", is_flag=True)
@click.option("--no-charts", is_flag=True)
@click.option("--no-validation", is_flag=True)
@click.option("--no-checklist", is_flag=True)
@click.option("--no-color-key", is_flag=True)
def pdf_cmd(pattern_file, output, designer, template, page_size, copyright, pattern_version, no_cover, no_charts, no_validation, no_checklist, no_color_key, large_print, ink_saver, landscape, binding, compact, no_marks, no_change, no_index, no_ruled_notes, no_used_stitches, duplex, cards, crop_marks, no_ladder, no_parse, no_maker, no_map):
    """Write a printable pattern sheet. A .pdf path uses WeasyPrint when installed."""
    from crochet_checker.utils import read_pattern_file

    from .pdf import PDFConfig, PDFGenerator

    text = read_pattern_file(pattern_file)
    pattern = CrochetParser().parse(text)
    report = validate_pattern(pattern)
    config = PDFConfig(
        designer_name=designer,
        template=template,
        page_size=page_size,
        copyright_text=copyright,
        pattern_version=pattern_version,
        include_cover=not no_cover,
        include_charts=not no_charts,
        include_validation=not no_validation,
        include_checklist=not no_checklist,
        include_color_key=not no_color_key,
        large_print=large_print,
        ink_saver=ink_saver,
        landscape=landscape,
        binding=binding,
        compact=compact,
        include_marks=not no_marks,
        include_change=not no_change,
        include_index=not no_index,
        include_ruled_notes=not no_ruled_notes,
        include_used_stitches=not no_used_stitches,
        duplex=duplex,
        cards=cards,
        crop_marks=crop_marks,
        include_ladder=not no_ladder,
        include_parse=not no_parse,
        include_maker=not no_maker,
        include_map=not no_map,
    )
    gen = PDFGenerator(config)
    if output is None:
        output = str(
            Path("output")
            / Path(pattern_file).stem
            / (Path(pattern_file).stem + ".html")
        )
    Path(output).parent.mkdir(parents=True, exist_ok=True)
    gen.save(output, pattern, report)
    console.print(f"[green]PDF/HTML saved to: {output}[/green]")
    page = config.page_size + (" landscape" if config.landscape else "")
    console.print(f"  Template: {config.template} | Page: {page}")
    console.print("  Open the HTML and print it. A .pdf path uses WeasyPrint when it is installed.")


@cli.command("explain")
@click.argument("pattern_file", type=click.Path(exists=True))
def explain_cmd(pattern_file):
    """Name the written result. This does not call a chat model."""
    from crochet_checker.utils import read_pattern_file

    from .ai import DescriptionGenerator, PatternExplainer, SuggestionEngine

    text = read_pattern_file(pattern_file)
    pattern = CrochetParser().parse(text)
    report = validate_pattern(pattern)
    result = PatternExplainer().explain(pattern, report)
    suggestions = SuggestionEngine().generate_suggestions(pattern, report)
    description = DescriptionGenerator().generate(pattern, report)
    console.print("\n[bold blue]Pattern Explanation[/bold blue]")
    console.print(f"[dim]{result.summary}[/dim]\n")
    console.print(result.explanation)
    console.print(f"\n[bold]Shape:[/bold] {result.shape_guess}")
    console.print(f"[bold]Difficulty:[/bold] {result.difficulty_explanation}")
    console.print("\n[bold cyan]Highlights[/bold cyan]")
    for h in result.highlights:
        console.print(f"  * {h}")
    console.print("\n[bold green]Recommendations[/bold green]")
    for r in result.recommendations:
        console.print(f"  + {r}")
    if suggestions:
        console.print("\n[bold yellow]Fix Suggestions[/bold yellow]")
        for s in suggestions:
            console.print(f"  [{s.confidence}] {s.error_location}: {s.suggestion}")
    console.print("\n[bold magenta]Pattern Description[/bold magenta]")
    console.print(f"  Title: {description.title}")
    console.print(f"  {description.short_description}")
    console.print(f"  Skill: {description.skill_level}")
    console.print(f"  Size: {description.finished_size}")
    console.print("  Not a made piece. Not a measured size.")
    console.print("  A chat model was not called.")
    console.print(f"  Tags: {', '.join(description.tags)}")


@cli.command("image")
@click.argument("pattern_file", type=click.Path(exists=True))
@click.option("--output", "-o", default=None, help="Output file path")
@click.option(
    "--provider",
    default="placeholder",
    type=click.Choice(["placeholder", "dalle", "gemini", "stable_diffusion"]),
)
@click.option(
    "--style",
    default="watercolor",
    type=click.Choice(["watercolor", "realistic", "cartoon", "minimalist"]),
)
def image_cmd(pattern_file, output, provider, style):
    """Generate cover image for pattern."""
    from crochet_checker.utils import read_pattern_file

    from .image import ImageConfig, ImageProvider

    text = read_pattern_file(pattern_file)
    pattern = CrochetParser().parse(text)
    title = getattr(pattern.metadata, "title", None) or Path(pattern_file).stem
    category = getattr(pattern.metadata, "category", "") or ""
    config = ImageConfig(provider=provider, style=style)
    img = ImageProvider(config).generate_cover_image(title, category)
    if output is None:
        output = str(
            Path("output")
            / Path(pattern_file).stem
            / (Path(pattern_file).stem + "_cover.svg")
        )
    Path(output).parent.mkdir(parents=True, exist_ok=True)
    if img.startswith("<svg"):
        Path(output).write_text(img)
        console.print(f"[green]SVG cover saved to: {output}[/green]")
    else:
        import base64

        out = output.replace(".svg", ".png")
        Path(out).write_bytes(base64.b64decode(img))
        console.print(f"[green]Cover saved to: {out}[/green]")
    console.print(f"  Provider: {provider} | Style: {style}")


@cli.command("config")
@click.option("--set-key", nargs=2, metavar="PROVIDER KEY")
@click.option("--show", is_flag=True)
def config_cmd(set_key, show):
    """Configure AI and image providers."""
    import json

    cf = Path.home() / ".crochet_checker_config.json"
    if show:
        if cf.exists():
            config = json.loads(cf.read_text())
            console.print("\n[bold]Configuration:[/bold]")
            for k, v in config.items():
                console.print(f"  {k}: {v[:8]}...{v[-4:]}")
        else:
            console.print("\n[yellow]No config found.[/yellow]")
        console.print(
            "\n[bold]Providers:[/bold] openai, anthropic, gemini, ollama, dalle, stable_diffusion"
        )
        return
    if set_key:
        p, k = set_key
        config = json.loads(cf.read_text()) if cf.exists() else {}
        config[f"{p}_api_key"] = k
        cf.write_text(json.dumps(config, indent=2))
        console.print(f"[green]Key for {p} saved.[/green]")


@cli.command("yarn-calc")
@click.argument("pattern_file", type=click.Path(exists=True))
@click.option(
    "--weight",
    default="worsted",
    type=click.Choice(
        [
            "lace",
            "fingering",
            "sport",
            "dk",
            "worsted",
            "aran",
            "bulky",
            "super_bulky",
            "jumbo",
        ]
    ),
)
@click.option("--grams", default=100)
@click.option("--yards", default=200)
def yarn_calc(pattern_file, weight, grams, yards):
    """Estimate yarn requirements."""
    from crochet_checker.utils import read_pattern_file

    from .utils import estimate_yarn

    text = read_pattern_file(pattern_file)
    pattern = CrochetParser().parse(text)
    est = estimate_yarn(
        pattern, yarn_weight=weight, grams_per_skein=grams, yards_per_skein=yards
    )
    console.print(
        f"\n[bold]Yarn Estimate for {pattern.metadata.title or Path(pattern_file).stem}[/bold]"
    )
    console.print("\u2501" * 30)
    console.print(
        f"Total yarn: [cyan]{est.total_yards:.1f} yards[/cyan] ({est.total_meters:.2f} meters)"
    )
    if est.total_grams:
        console.print(f"Weight: [cyan]{est.total_grams:.1f} grams[/cyan]")
    console.print(
        f"Skeins needed: [bold green]{est.skeins_needed:.2f}[/bold green] (with 15% margin)"
    )
    console.print(f"Confidence: [yellow]{est.confidence}[/yellow]")
    console.print("Not weighed. Not a finished size.")
    if est.notes:
        console.print("\n[bold]Notes:[/bold]")
        for n in est.notes:
            console.print(f"  \u2022 {n}")


@cli.command("progress")
@click.argument("pattern_file", type=click.Path(exists=True))
@click.option("--complete", "-c", type=int)
@click.option("--uncomplete", "-u", type=int)
@click.option("--note", "-n")
@click.option("--save", "-s")
def progress(pattern_file, complete, uncomplete, note, save):
    """Track crochet progress."""
    from crochet_checker.utils import read_pattern_file

    from .utils import track_progress

    text = read_pattern_file(pattern_file)
    pattern = CrochetParser().parse(text)
    tracker = track_progress(pattern)

    if complete and tracker.complete_round(complete):
        console.print(f"[green]\u2713 Round {complete} complete[/green]")
    if uncomplete and tracker.uncomplete_round(uncomplete):
        console.print(f"[yellow]\u25cb Round {uncomplete} incomplete[/yellow]")
    if note:
        tracker.add_note(note)
        console.print("[blue]\U0001f4dd Note added[/blue]")
    if save:
        tracker.save(save)
        console.print(f"[green]\U0001f4be Saved to {save}[/green]")

    console.print("\n" + tracker.get_summary())


@cli.command("standards")
def standards_cmd():
    """Print the published yarn, hook, needle, and term reference."""
    from .standards.reference import summary

    console.print(summary())


@cli.command("diff")
@click.argument("first_file", type=click.Path(exists=True))
@click.argument("second_file", type=click.Path(exists=True))
def diff_cmd(first_file, second_file):
    """Compare written stitch counts. Not a measured shape."""
    from crochet_checker.utils import read_pattern_file

    from .written_diff import diff_counts

    lines, changed = diff_counts(
        read_pattern_file(first_file),
        read_pattern_file(second_file),
    )
    for line in lines:
        console.print(line)
    if changed:
        sys.exit(1)


@cli.command("export")
@click.argument("pattern_file", type=click.Path(exists=True))
@click.option("--format", "fmt", type=click.Choice(["obj", "gltf", "svg", "html"]), required=True)
@click.option("--output", "-o", type=click.Path(), required=True)
def export_cmd(pattern_file, fmt, output):
    """Write an existing written view. Coordinates are not millimetres."""
    from crochet_checker.utils import read_pattern_file

    from .written_export import export_text

    Path(output).write_text(export_text(read_pattern_file(pattern_file), fmt), encoding="utf-8")
    console.print(f"Wrote {output}. Coordinates are not millimetres. This is not a print-shop file.")


@cli.command("gauge")
@click.option("--stitches", "-s", type=int, required=True, help="Stitches in the piece")
@click.option("--rows", "-r", type=int, required=True, help="Rows/rounds in the piece")
@click.option("--sts-per-4in", type=float, required=True, help="Stitches per 4 inches from your swatch")
@click.option("--rows-per-4in", type=float, required=True, help="Rows per 4 inches from your swatch")
def gauge_cmd(stitches, rows, sts_per_4in, rows_per_4in):
    """Finished size from a gauge swatch. Estimate, not a measurement."""
    from .calculators import gauge_to_size

    result = gauge_to_size(stitches, rows, sts_per_4in, rows_per_4in)
    console.print("\n[bold]Finished size estimate[/bold]")
    console.print(f"  Width:  [cyan]{result.width_in} in[/cyan] ({result.width_cm} cm)")
    console.print(f"  Height: [cyan]{result.height_in} in[/cyan] ({result.height_cm} cm)")
    console.print(f"  [dim]{result.note}[/dim]")


@cli.command("convert")
@click.argument("pattern_file", type=click.Path(exists=True))
@click.option("--to", "direction", type=click.Choice(["us-to-uk", "uk-to-us"]), default="us-to-uk")
@click.option("--output", "-o", type=click.Path(), default=None)
def convert_cmd(pattern_file, direction, output):
    """Convert US <-> UK stitch terminology in a pattern file."""
    from crochet_checker.utils import read_pattern_file

    from .calculators import convert_terminology

    converted = convert_terminology(read_pattern_file(pattern_file), direction)
    if output:
        Path(output).write_text(converted, encoding="utf-8")
        console.print(f"Wrote converted pattern to {output}")
    else:
        click.echo(converted)


@cli.command("report")
@click.argument("pattern_file", type=click.Path(exists=True))
@click.option("--output", "-o", type=click.Path(), default="report.html")
def report_cmd(pattern_file, output):
    """Write a shareable HTML report: verdict, counts, chart, findings."""
    from crochet_checker.utils import read_pattern_file

    from .report import write_report

    text = read_pattern_file(pattern_file)
    pattern = CrochetParser().parse(text)
    report = validate_pattern(pattern)
    write_report(pattern, report, output)
    console.print(f"[green]Report written to: {output}[/green]")
    score_text = report.score_text
    console.print(f"  Status: {report.overall_status} | Score: {score_text}")


@cli.command("serve")
@click.option("--host", default="127.0.0.1")
@click.option("--port", default=8000, type=int)
def serve_cmd(host, port):
    """Start the web app (checker UI + API)."""
    import uvicorn

    console.print(f"[bold]Crochet Pattern Checker[/bold] serving on http://{host}:{port}")
    uvicorn.run("crochet_checker.web.app:app", host=host, port=port)


@cli.command("verify")
@click.argument("pattern_file", type=click.Path(exists=True))
@click.option("--craft", default="crochet", show_default=True,
              help="Axiom set to use (crochet, knitting, ...). Other crafts need --dsl axioms.")
@click.option("--dsl", "dsl_file", type=click.Path(exists=True), default=None,
              help="Optional JSON file of custom DSL axioms for other crafts.")
@click.option("--json", "output_json", is_flag=True, help="Emit the proof as JSON.")
def verify_cmd(pattern_file, craft, dsl_file, output_json):
    """Prove the pattern is constructible via the axiom engine (no physical test).

    Runs the verification machine: builds an execution trace, proves the generic
    invariants (non-negative counts, executability, stated-count agreement) and
    the craft axioms (foundation, bounded growth, closure, topology). A FAILED
    proof points at the exact step that cannot be worked.
    """
    from crochet_checker.axioms import verify_pattern_axioms
    from crochet_checker.utils import read_pattern_file

    text = read_pattern_file(pattern_file)
    dsl_specs = None
    if dsl_file:
        dsl_specs = json.loads(Path(dsl_file).read_text(encoding="utf-8"))
    proof = verify_pattern_axioms(text, craft=craft, dsl_specs=dsl_specs)
    if output_json:
        click.echo(json.dumps(proof.to_dict(), indent=2, default=str))
        if proof.status == "FAILED":
            sys.exit(1)
        return
    _display_proof(proof)
    if proof.status == "FAILED":
        sys.exit(1)


def _display_proof(proof):
    colors = {
        "PROVED": "green",
        "PROVED_WITH_WARNINGS": "yellow",
        "FAILED": "red",
        "INCONCLUSIVE": "orange3",
        "NO_AXIOMS": "white",
    }
    c = colors.get(proof.status, "white")
    t = Text()
    t.append("Axiom proof: ", style="bold")
    t.append(proof.status, style=f"bold {c}")
    t.append(
        f"  |  {proof.proved} proved, {proof.failed} failed, "
        f"{proof.skipped} skipped, {proof.inconclusive} inconclusive",
        style="bold",
    )
    console.print(Panel(t, title="Axiom Engine", border_style=c))

    table = Table(title=f"Craft: {proof.craft}")
    table.add_column("Axiom", style="cyan")
    table.add_column("Severity")
    table.add_column("Status")
    table.add_column("Detail")
    for r in proof.results:
        detail = r.derivation[0] if r.derivation else (r.location or "")
        table.add_row(r.axiom_id, r.severity, r.status, detail)
    console.print(table)

    console.print("\n[bold]Virtual-hook execution trace[/bold]")
    for line in proof.machine_log:
        console.print(f"  {line}")
    console.print(
        "\n[dim]PROVED means the written pattern is constructible under these axioms; "
        "it is not a physical swatch or a measurement.[/dim]"
    )


@cli.command("validate-all")
@click.argument("pattern_file", type=click.Path(exists=True, dir_okay=False))
@click.option("--pdf", "pdf_file", type=click.Path(exists=True, dir_okay=False), default=None,
              help="Final PDF to inspect and compare with the supplied source.")
@click.option("--ai-review", is_flag=True,
              help="Run the configured provider review. If providers are configured, the full pattern text may be sent externally.")
@click.option("--require-ai-review", is_flag=True,
              help="Require AI gate approval for release; implies --ai-review.")
@click.option("--signoff-physical-sample", is_flag=True,
              help="Record that a human reviewed a made sample and any applicable gauge/fit.")
@click.option("--signoff-visual-pdf", is_flag=True,
              help="Record that a human reviewed the rendered PDF at intended print/display size.")
@click.option("--signoff-safety", is_flag=True,
              help="Record that a human reviewed applicable materials, age/use warnings, and safety guidance.")
@click.option("--output", "output_file", type=click.Path(dir_okay=False, path_type=Path), default=None,
              help="Write the complete JSON audit report to this path.")
@click.option("--json", "output_json", is_flag=True,
              help="Print the complete JSON audit report to stdout.")
def validate_all_cmd(
    pattern_file,
    pdf_file,
    ai_review,
    require_ai_review,
    signoff_physical_sample,
    signoff_visual_pdf,
    signoff_safety,
    output_file,
    output_json,
):
    """Run the integrated mathematical, construction, AI, and publication layers.

    A READY result requires all automated release layers to pass, a supplied
    PDF, and the three explicit human sign-offs. Those sign-offs are recorded
    attestations, not machine verification.
    """
    from crochet_checker.utils import read_pattern_file

    source_text = read_pattern_file(pattern_file)
    signoffs = {
        "physical_sample_review": signoff_physical_sample,
        "visual_pdf_review": signoff_visual_pdf,
        "safety_review": signoff_safety,
    }
    report = asyncio.run(
        FourLayerValidationPipeline().run(
            source_text,
            pdf_path=pdf_file,
            include_ai_review=ai_review,
            require_ai_review=require_ai_review,
            manual_signoffs=signoffs,
        )
    )
    payload = report.to_dict()
    encoded = json.dumps(payload, indent=2, ensure_ascii=False, default=str)
    if output_file is not None:
        output_file.parent.mkdir(parents=True, exist_ok=True)
        output_file.write_text(encoded + "\n", encoding="utf-8")
    if output_json:
        click.echo(encoded)
    else:
        console.print(Panel(
            f"Overall: [bold]{payload['status']}[/bold]  |  Release gate: [bold]{payload['release_gate']['status']}[/bold]",
            title="Four-Layer Validation",
            border_style="green" if report.ready_for_release else "yellow",
        ))
        table = Table(title="Layer summary")
        table.add_column("Layer", style="cyan")
        table.add_column("Status")
        table.add_column("Findings")
        for name, layer in payload["layers"].items():
            table.add_row(name, str(layer["status"]), str(len(layer["findings"])))
        console.print(table)
        if output_file is not None:
            console.print(f"Report saved to [cyan]{output_file}[/cyan]")
        if not report.ready_for_release:
            console.print("\n[bold yellow]Release gate needs review.[/bold yellow]")
            for item in payload["release_gate"]["layers_not_passing"]:
                console.print(f"  - {item['layer']}: {item['status']}")
            for signoff in payload["release_gate"]["missing_human_signoffs"]:
                console.print(f"  - missing human sign-off: {signoff}")
    if not report.ready_for_release:
        sys.exit(1)


def main():
    from crochet_checker.parser.parser import ParseError

    try:
        cli()
    except (ParseError, UnicodeDecodeError, OSError) as exc:
        # Resource-limit, malformed-pattern and unreadable-input errors
        # are user input problems, not crashes: one line, nonzero exit,
        # no traceback. (A binary file used to dump a full traceback
        # from the UTF-8 decoder.)
        message = str(exc).splitlines()[0] if str(exc) else "could not read pattern"
        click.echo(f"Error: {message}", err=True)
        sys.exit(1)


if __name__ == "__main__":
    main()
