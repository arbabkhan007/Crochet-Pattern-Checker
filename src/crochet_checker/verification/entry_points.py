"""Production entry-point verification (spec §16).

Required production entry points, all routed through the ONE canonical
deterministic engine:

1. CLI (``check --json``)
2. Python API (``api.check_pattern_sync``)
3. PDF extraction pipeline (``pdf.extraction.verify_pdf``)
4. Web/HTTP batch endpoint (``web.app`` batch verify)
5. Interactive visualizer export (``visualization.export``)
6. Process-isolated execution (``verification.timeout``)

Every entry point must return the COMPLETE normalized engine output
(``EngineTrace.to_dict()``), which is compared for exact equality against the
in-process API — not merely the final stitch count. An entry point that is
missing, raises, or does not execute returns ``executed=False`` so the release
gate can classify it as ``MACHINE_VERIFICATION_INCOMPLETE`` instead of a pass.
"""

from __future__ import annotations

import json
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

from crochet_checker.verification.engine import verify_text

REQUIRED_ENTRY_POINTS = (
    "cli",
    "python_api",
    "pdf_extraction",
    "web_batch",
    "visualizer_export",
    "process_isolated",
)

SAMPLE_PATTERN = "R1: mr 6\nR2: sc *6\nR3: (sc, inc) *3"


@dataclass
class EntryCheck:
    name: str
    executed: bool = False
    parity: bool = False
    detail: str = ""
    engine_status: str = ""
    output: Optional[Dict[str, Any]] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "entry_point": self.name,
            "executed": self.executed,
            "parity": self.parity,
            "detail": self.detail,
            "engine_status": self.engine_status,
        }


def _reference_trace(text: str) -> Dict[str, Any]:
    return verify_text(text, pid="entry-point-reference").to_dict()


def check_python_api(text: str) -> EntryCheck:
    from crochet_checker.api.client import check_pattern_sync

    result = check_pattern_sync(text, pid="entry-api")
    trace = result.get("engine_trace")
    ref = _reference_trace(text)
    # API pid differs from reference pid: compare normalized content with
    # pattern_id excluded (everything else must match exactly).
    a = {k: v for k, v in (trace or {}).items() if k != "pattern_id"}
    b = {k: v for k, v in ref.items() if k != "pattern_id"}
    ok = bool(trace) and a == b
    return EntryCheck(
        name="python_api",
        executed=True,
        parity=ok,
        detail=("API engine_trace matches in-process verify_text"
                if ok else "API engine_trace diverges from verify_text"),
        engine_status=str(result.get("engine_status", "")),
        output=trace,
    )


def check_process_isolated(text: str) -> EntryCheck:
    from crochet_checker.verification.timeout import run_isolated_engine

    res = run_isolated_engine(text, exec_timeout=15.0, spawn=True)
    if res.status != "SUCCESS":
        return EntryCheck(
            name="process_isolated", executed=False, parity=False,
            detail=f"isolated worker status={res.status}",
        )
    ref = verify_text(text, pid="entry-iso")
    ref_steps = [s.to_dict() for s in ref.steps]
    iso_steps = res.trace if isinstance(res.trace, list) else None
    ok = (
        res.verdict == ref.status
        and res.payload == ref.ending_count
        and iso_steps == ref_steps
    )
    return EntryCheck(
        name="process_isolated",
        executed=True,
        parity=ok,
        detail=("full step-by-step trace + verdict + ending match"
                if ok else
                f"divergence: verdict={res.verdict}/{ref.status} "
                f"ending={res.payload}/{ref.ending_count} "
                f"steps_equal={iso_steps == ref_steps}"),
        engine_status=str(res.verdict or ""),
        output={"verdict": res.verdict, "ending": res.payload,
                "steps": iso_steps},
    )


def check_cli(text: str) -> EntryCheck:
    import os
    import subprocess
    import sys

    src_dir = str(Path(__file__).resolve().parents[2])  # .../src
    env = dict(os.environ)
    env["PYTHONPATH"] = os.pathsep.join(
        p for p in [src_dir, env.get("PYTHONPATH", "")] if p
    )
    with tempfile.TemporaryDirectory() as tmp:
        pattern_file = Path(tmp) / "pattern.txt"
        pattern_file.write_text(text, encoding="utf-8")
        proc = subprocess.run(
            [sys.executable, "-m", "crochet_checker.cli",
             "check", str(pattern_file), "--json"],
            capture_output=True,
            text=True,
            timeout=60,
            env=env,
        )
    if not proc.stdout.strip():
        return EntryCheck(
            name="cli", executed=False, parity=False,
            detail=f"CLI produced no JSON (rc={proc.returncode}): "
                   f"{proc.stderr[-300:]}",
        )
    try:
        payload = json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        return EntryCheck(
            name="cli", executed=False, parity=False,
            detail=f"CLI JSON unparseable: {exc}",
        )
    trace = payload.get("canonical_engine")
    if not isinstance(trace, dict):
        return EntryCheck(
            name="cli", executed=False, parity=False,
            detail="CLI JSON missing canonical_engine block",
        )
    ref = _reference_trace(text)
    a = {k: v for k, v in trace.items() if k != "pattern_id"}
    b = {k: v for k, v in ref.items() if k != "pattern_id"}
    ok = a == b
    return EntryCheck(
        name="cli",
        executed=True,
        parity=ok,
        detail=("CLI canonical_engine matches verify_text"
                if ok else "CLI canonical_engine diverges"),
        engine_status=str(trace.get("status", "")),
        output=trace,
    )


def check_pdf_extraction(text: str) -> EntryCheck:
    """Run a real PDF round-trip: build a PDF, extract, run the engine."""
    pdf_bytes = _build_sample_pdf(text)
    if pdf_bytes is None:
        return EntryCheck(
            name="pdf_extraction", executed=False, parity=False,
            detail="PDF builder unavailable (no reportlab/weasyprint)",
        )
    from crochet_checker.pdf.extraction import verify_pdf

    result = verify_pdf(pdf_bytes, pid="entry-pdf")
    if result.extraction.status != "success":
        return EntryCheck(
            name="pdf_extraction",
            executed=True,
            parity=False,
            detail=f"extraction failed: {result.extraction.error}",
        )
    # Parity: the engine result for the extracted text must equal the
    # in-process result for that same extracted text (complete output).
    ref = verify_text(result.extraction.text, pid="entry-pdf")
    a = {k: v for k, v in (result.engine or {}).items() if k != "pattern_id"}
    b = {k: v for k, v in ref.to_dict().items() if k != "pattern_id"}
    ok = result.engine is not None and a == b
    return EntryCheck(
        name="pdf_extraction",
        executed=True,
        parity=ok,
        detail=("extracted text verified with complete normalized output"
                if ok else "PDF pipeline engine output diverges"),
        engine_status=result.engine_status,
        output=result.engine,
    )


def _build_sample_pdf(text: str) -> Optional[bytes]:
    """Create a small PDF containing ``text``. Returns None if no backend."""
    try:
        from reportlab.lib.pagesizes import letter
        from reportlab.pdfgen import canvas

        buf = tempfile.NamedTemporaryFile(suffix=".pdf", delete=False)
        buf.close()
        c = canvas.Canvas(buf.name, pagesize=letter)
        y = 720
        for line in text.splitlines():
            c.drawString(72, y, line)
            y -= 14
        c.save()
        data = Path(buf.name).read_bytes()
        Path(buf.name).unlink(missing_ok=True)
        return data
    except Exception:  # noqa: BLE001 - backend missing is reported honestly
        return None


def check_web_batch(text: str) -> EntryCheck:
    try:
        from fastapi.testclient import TestClient

        from crochet_checker.web.app import app
    except Exception as exc:  # noqa: BLE001
        return EntryCheck(
            name="web_batch", executed=False, parity=False,
            detail=f"web app unavailable: {type(exc).__name__}: {exc}",
        )
    try:
        with TestClient(app) as client:
            resp = client.post(
                "/api/verify/batch",
                json={"patterns": [{"id": "entry-web", "text": text}]},
            )
        if resp.status_code != 200:
            return EntryCheck(
                name="web_batch", executed=False, parity=False,
                detail=f"HTTP {resp.status_code}: {resp.text[:200]}",
            )
        body = resp.json()
        results = body.get("results") or []
        if not results:
            return EntryCheck(
                name="web_batch", executed=False, parity=False,
                detail="batch returned no results",
            )
        trace = results[0].get("engine_trace")
        ref = _reference_trace(text)
        a = {k: v for k, v in (trace or {}).items() if k != "pattern_id"}
        b = {k: v for k, v in ref.items() if k != "pattern_id"}
        ok = bool(trace) and a == b
        return EntryCheck(
            name="web_batch",
            executed=True,
            parity=ok,
            detail=("batch endpoint engine_trace matches verify_text"
                    if ok else "web batch engine_trace diverges"),
            engine_status=str(results[0].get("engine_status", "")),
            output=trace,
        )
    except Exception as exc:  # noqa: BLE001
        return EntryCheck(
            name="web_batch", executed=False, parity=False,
            detail=f"batch execution failed: {type(exc).__name__}: {exc}",
        )


def check_visualizer_export(text: str) -> EntryCheck:
    from crochet_checker.visualization.export import export_visualization

    payload = export_visualization(text, pid="entry-viz")
    trace = payload.get("engine_trace")
    ref = _reference_trace(text)
    a = {k: v for k, v in (trace or {}).items() if k != "pattern_id"}
    b = {k: v for k, v in ref.items() if k != "pattern_id"}
    ok = bool(trace) and a == b
    return EntryCheck(
        name="visualizer_export",
        executed=True,
        parity=ok,
        detail=("export embeds the identical normalized trace"
                if ok else "export trace diverges"),
        engine_status=str(payload.get("engine_status", "")),
        output=trace,
    )


_CHECKERS = {
    "cli": check_cli,
    "python_api": check_python_api,
    "pdf_extraction": check_pdf_extraction,
    "web_batch": check_web_batch,
    "visualizer_export": check_visualizer_export,
    "process_isolated": check_process_isolated,
}


def check_entry_points(
    text: str = SAMPLE_PATTERN,
    only: Optional[List[str]] = None,
) -> List[EntryCheck]:
    """Execute every required entry point and compare complete outputs."""
    names = list(only) if only else list(REQUIRED_ENTRY_POINTS)
    results: List[EntryCheck] = []
    for name in names:
        checker = _CHECKERS.get(name)
        if checker is None:
            results.append(EntryCheck(
                name=name, executed=False, parity=False,
                detail="no checker registered",
            ))
            continue
        try:
            results.append(checker(text))
        except Exception as exc:  # noqa: BLE001 - never crash the gate
            results.append(EntryCheck(
                name=name, executed=False, parity=False,
                detail=f"checker raised {type(exc).__name__}: {exc}",
            ))
    return results


def unexecuted_entry_points(
    results: Optional[List[EntryCheck]] = None,
) -> List[str]:
    """Names of required entry points that did not execute with parity."""
    checks = results if results is not None else check_entry_points()
    return [c.name for c in checks if not (c.executed and c.parity)]


__all__ = [
    "REQUIRED_ENTRY_POINTS",
    "SAMPLE_PATTERN",
    "EntryCheck",
    "check_entry_points",
    "unexecuted_entry_points",
]
