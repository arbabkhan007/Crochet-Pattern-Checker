"""FastAPI web application for crochet pattern checker."""

from __future__ import annotations

import os
import time
from pathlib import Path

from fastapi import BackgroundTasks, FastAPI, File, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.middleware.base import BaseHTTPMiddleware

from .. import __version__
from ..calculators import (
    convert_terminology,
    estimate_yarn,
    gauge_to_size,
    recommend_hook,
    shape_from_counts,
    stitch_count_chart,
)
from ..parser.parser import parse_pattern
from ..pdf import TEMPLATES, PDFConfig, PDFGenerator
from ..report import build_report
from ..simulation import analyze_pattern_shape, simulate_surface
from ..simulation.assembly_map import assembly_map_svg, written_assembly
from ..simulation.geometry_map import geometry_map_svg, written_geometry
from ..simulation.stitch_sim import stitch_model_obj
from ..simulation.stitch_sim import simulate_stitches, stitch_map_svg
from .import_url import ImportError_, import_pattern_page
from ..validation import apply_empty_pattern_verdict, validate_pattern
from ..visualization import measure_pattern, render_2d_preview
from ..axioms import get_axiom_set, list_crafts, verify_pattern_axioms

app = FastAPI(
    title="Crochet Pattern Checker",
    version=__version__,
    description=(
        "Deterministic crochet pattern checker: stitch counts, gauge, "
        "yarn, hooks, US/UK conversion, diagrams, and printable sheets. "
        "Written counts only â€” never a measurement."
    ),
)

def _cors_origins() -> list[str]:
    """Cross-origin allowlist from CROCHET_CORS_ORIGINS (comma-separated).

    Empty by default: the API is same-origin only (the bundled frontend is
    served by this app). Set the env var to expose it to a known web front
    end; "*" remains available as an explicit opt-in for local development.
    """
    raw = os.environ.get("CROCHET_CORS_ORIGINS", "")
    return [origin.strip() for origin in raw.split(",") if origin.strip()]


app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins(),
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)


class _RateLimiter:
    """Sliding-window limiter: at most `limit` hits per key per minute."""

    def __init__(self, limit_per_minute: int):
        self.limit = max(1, int(limit_per_minute))
        self._hits: dict[str, list[float]] = {}

    def allow(self, key: str, now: float) -> bool:
        window = [t for t in self._hits.get(key, []) if now - t < 60.0]
        if len(window) >= self.limit:
            self._hits[key] = window
            return False
        window.append(now)
        self._hits[key] = window
        if len(self._hits) > 10000:
            # Bound memory: evict keys with no hits in the current window
            # (Round-17 audit: the dict otherwise grows with distinct IPs).
            stale = [
                k for k, ts in self._hits.items()
                if not ts or now - ts[-1] >= 60.0
            ]
            for stale_key in stale:
                del self._hits[stale_key]
        return True


def _rate_limit_per_minute() -> int:
    try:
        return int(os.environ.get("CROCHET_RATE_LIMIT_PER_MINUTE", "300"))
    except ValueError:
        return 300


rate_limiter = _RateLimiter(_rate_limit_per_minute())
app.state.rate_limiter = rate_limiter


class RateLimitMiddleware(BaseHTTPMiddleware):
    """429 for abusive POST rates per client IP (audit M2)."""

    def __init__(self, app, limiter: _RateLimiter):
        super().__init__(app)
        self.limiter = limiter

    async def dispatch(self, request, call_next):
        if request.method == "POST":
            key = request.client.host if request.client else "unknown"
            if not self.limiter.allow(key, time.monotonic()):
                return JSONResponse(
                    {"detail": "Rate limit exceeded; retry shortly."},
                    status_code=429,
                    headers={"Retry-After": "60"},
                )
        return await call_next(request)


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Baseline browser hardening headers on every response (audit M2)."""

    async def dispatch(self, request, call_next):
        response = await call_next(request)
        response.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; script-src 'self' 'unsafe-inline'; "
            "style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
            "base-uri 'self'; frame-ancestors 'none'; form-action 'self'",
        )
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        return response


app.add_middleware(RateLimitMiddleware, limiter=rate_limiter)
app.add_middleware(SecurityHeadersMiddleware)

# Optional web companion ("studio"). Built from web/studio with `npm run build`.
# Mounted only when the bundle exists, so the API works with or without it.
# The Python engine in this module stays authoritative: the studio calls
# /api/check rather than reimplementing validation, and its own scoring is
# labelled in the UI as a browser-side pre-check.
_STUDIO_DIR = Path(__file__).resolve().parents[3] / "web" / "studio" / "dist"
if _STUDIO_DIR.is_dir():
    app.mount("/studio", StaticFiles(directory=str(_STUDIO_DIR), html=True), name="studio")


class CheckRequest(BaseModel):
    pattern_text: str = Field(min_length=1, max_length=200_000)


class GaugeRequest(BaseModel):
    stitches: int = Field(gt=0, le=100_000)
    rows: int = Field(gt=0, le=100_000)
    sts_per_4in: float = Field(gt=0, le=200)
    rows_per_4in: float = Field(gt=0, le=200)


class ConvertRequest(BaseModel):
    pattern_text: str = Field(min_length=1, max_length=200_000)
    direction: str = "us-to-uk"


class YarnRequest(BaseModel):
    total_stitches: int = Field(ge=0, le=10_000_000)
    stitch: str = "sc"


class ChartRequest(BaseModel):
    counts: list[int] = Field(min_length=1, max_length=1_000)


class ConsensusRunRequest(BaseModel):
    pattern_text: str = Field(min_length=1, max_length=100_000)


class DraftChangeRequest(BaseModel):
    from_text: str = Field(min_length=1, max_length=5_000)
    to_text: str = Field(max_length=5_000)
    reason: str = Field(min_length=1, max_length=2_000)


class ConsensusDraftRequest(BaseModel):
    changes: list[DraftChangeRequest] = Field(min_length=1, max_length=20)


@app.get("/", response_class=HTMLResponse)
async def index():
    return get_frontend_html()


@app.post("/api/check")
async def check_pattern(request: CheckRequest):
    try:
        # Cached parse: validate_pattern reuses the same Pattern object,
        # so a near-limit request parses its rounds only once.
        pattern = parse_pattern(request.pattern_text)
        report = apply_empty_pattern_verdict(validate_pattern(pattern))
        m = measure_pattern(pattern)
        from ..verification.verdict import shared_verdict
        shared = shared_verdict(request.pattern_text, report=report)
        return {
            "status": report.overall_status,
            "score": report.score,
            "score_text": report.score_text,
            "errors": [
                {"message": e.message, "location": e.location} for e in report.errors
            ],
            "warnings": [
                {"message": w.message, "location": w.location} for w in report.warnings
            ],
            "rounds": m.total_rounds,
            "max_stitches": m.max_stitch_count,
            "max_diameter_inches": round(m.max_diameter_inches, 2),
            "total_height_inches": round(m.total_height_inches, 2),
            "verdict": shared["verdict"],
            "engines": shared["engines"],
            "engines_agree": shared["engines_agree"],
        }
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


class ImportUrlRequest(BaseModel):
    url: str


@app.post("/api/import/url")
async def import_url(request: ImportUrlRequest):
    """Fetch a public pattern page and return its text.

    This returns text only. Whether that text is a pattern, and whether its
    counts are consistent, is decided by /api/check - not here.
    """
    try:
        page = import_pattern_page(request.url)
    except ImportError_ as error:
        raise HTTPException(status_code=error.status, detail=str(error)) from error
    return {
        "url": page.url,
        "title": page.title,
        "text": page.text,
        "content_type": page.content_type,
        "truncated": page.truncated,
    }


@app.post("/api/upload")
async def upload_pattern(file: UploadFile = File(...)):
    try:
        # Bounded read: never pull an unbounded upload into memory just to
        # reject it. One byte past the ceiling is enough to decide.
        content = await file.read(200_001)
    except Exception:
        raise HTTPException(status_code=400, detail="Could not read file") from None
    # Same ceiling as /api/check's pattern_text limit: huge uploads are
    # rejected before any parsing work happens.
    if len(content) > 200_000:
        raise HTTPException(status_code=413, detail="File too large")
    try:
        text = content.decode("utf-8")
    except Exception:
        raise HTTPException(status_code=400, detail="Could not read file") from None
    try:
        pattern = parse_pattern(text)
        report = apply_empty_pattern_verdict(validate_pattern(pattern))
        m = measure_pattern(pattern)
        from ..verification.verdict import shared_verdict
        shared = shared_verdict(text, report=report)
        return {
            "status": report.overall_status,
            "score": report.score,
            "score_text": report.score_text,
            "errors": [
                {"message": e.message, "location": e.location} for e in report.errors
            ],
            "warnings": [
                {"message": w.message, "location": w.location} for w in report.warnings
            ],
            "rounds": m.total_rounds,
            "max_stitches": m.max_stitch_count,
            "max_diameter_inches": round(m.max_diameter_inches, 2),
            "total_height_inches": round(m.total_height_inches, 2),
            "verdict": shared["verdict"],
            "engines": shared["engines"],
            "engines_agree": shared["engines_agree"],
        }
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e)) from e



def _written_views(pattern):
    stitch_sim = simulate_stitches(pattern)
    assembly = written_assembly(pattern)
    geometry = written_geometry(pattern)
    return {
        "stitch_svg": stitch_map_svg(stitch_sim, "Stitch map"),
        "stitch_obj": stitch_model_obj(stitch_sim),
        "stitches": stitch_sim.stitch_count,
        "joins": stitch_sim.join_count,
        "assembly_svg": assembly_map_svg(assembly, "Assembly map"),
        "piece_joins": len(assembly.edges),
        "geometry_svg": geometry_map_svg(geometry, "Geometry map"),
        "geometry_note": geometry.notes[0],
        "note": stitch_sim.notes[0],
    }


@app.post("/api/render")
async def render_pattern(request: CheckRequest):
    try:
        pattern = parse_pattern(request.pattern_text)
        report = validate_pattern(pattern)
        svg = render_2d_preview(pattern, report)
        views = _written_views(pattern)
        return {
            "svg": svg,
            "status": report.overall_status,
            **views,
        }
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@app.post("/api/simulate")
async def simulate_pattern(request: CheckRequest):
    try:
        pattern = parse_pattern(request.pattern_text)
        analysis = analyze_pattern_shape(pattern)
        mesh = simulate_surface(pattern)
        views = _written_views(pattern)
        return {
            "shape": analysis.detected_shape.value,
            "confidence": round(analysis.confidence, 2),
            "vertices": len(mesh.vertices),
            "faces": len(mesh.faces),
            "assembly_note": "An assembly line is drawn only when two written pieces are named.",
            "status": "success",
            **views,
        }
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


class PdfRequest(BaseModel):
    pattern_text: str
    designer: str | None = None
    template: str = "minimal"
    page_size: str = "A4"
    copyright_text: str = ""
    pattern_version: str = "1.0"
    include_cover: bool = True
    include_charts: bool = True
    include_validation: bool = True
    include_checklist: bool = True
    include_color_key: bool = True
    include_materials: bool = True
    include_abbreviations: bool = True
    include_measurements: bool = True
    large_print: bool = False
    ink_saver: bool = False
    landscape: bool = False
    binding: str = "none"
    compact: bool = False
    include_marks: bool = True
    include_change: bool = True
    include_index: bool = True
    include_ruled_notes: bool = True
    include_used_stitches: bool = True
    duplex: bool = False
    cards: bool = False
    crop_marks: bool = False
    include_ladder: bool = True
    include_parse: bool = True
    include_maker: bool = True
    include_map: bool = True


@app.post("/api/pdf")
async def generate_pdf(request: PdfRequest, designer: str | None = None):
    try:
        pattern = parse_pattern(request.pattern_text)
        report = validate_pattern(pattern)
        page_size = request.page_size if request.page_size in {"A4", "Letter", "A5", "Legal"} else "A4"
        binding = request.binding if request.binding in {"none", "left"} else "none"
        template = request.template if request.template in TEMPLATES else "minimal"
        config = PDFConfig(
            designer_name=designer or request.designer or "",
            template=template,
            page_size=page_size,
            copyright_text=request.copyright_text,
            pattern_version=request.pattern_version,
            include_cover=request.include_cover,
            include_charts=request.include_charts,
            include_validation=request.include_validation,
            include_checklist=request.include_checklist,
            include_color_key=request.include_color_key,
            include_materials=request.include_materials,
            include_abbreviations=request.include_abbreviations,
            include_measurements=request.include_measurements,
            large_print=request.large_print,
            ink_saver=request.ink_saver,
            landscape=request.landscape,
            binding=binding,
            compact=request.compact,
            include_marks=request.include_marks,
            include_change=request.include_change,
            include_index=request.include_index,
            include_ruled_notes=request.include_ruled_notes,
            include_used_stitches=request.include_used_stitches,
            duplex=request.duplex,
            cards=request.cards,
            crop_marks=request.crop_marks,
            include_ladder=request.include_ladder,
            include_parse=request.include_parse,
            include_maker=request.include_maker,
            include_map=request.include_map,
        )
        html = PDFGenerator(config).generate(pattern, report)
        return {"html": html, "status": "success", "template": template, "page_size": page_size, "large_print": bool(request.large_print), "landscape": bool(request.landscape), "duplex": bool(request.duplex), "cards": bool(request.cards)}
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


class VerifyRequest(BaseModel):
    pattern_text: str = Field(min_length=1, max_length=200_000)
    craft: str = "crochet"
    dsl_specs: list[dict] | None = None


@app.post("/api/verify")
async def verify_pattern_axioms_endpoint(request: VerifyRequest):
    """Formal, explainable verification of a pattern via the axiom engine.

    Returns a proof: every axiom's status plus the virtual-hook execution trace.
    This answers 'can this be constructed as written?' without physical testing.
    """
    try:
        proof = verify_pattern_axioms(
            request.pattern_text, craft=request.craft, dsl_specs=request.dsl_specs
        )
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    from ..verification.verdict import axiom_verdict
    body = proof.to_dict()
    body["verdict"] = axiom_verdict(proof.status)
    return body


class BatchPatternItem(BaseModel):
    id: str = Field(min_length=1, max_length=128)
    text: str = Field(min_length=1, max_length=200_000)


class BatchVerifyRequest(BaseModel):
    patterns: list[BatchPatternItem] = Field(min_length=1, max_length=100)


@app.post("/api/verify/batch")
async def verify_batch(request: BatchVerifyRequest):
    """Batch verification through the ONE canonical deterministic engine (spec §16).

    Returns the complete normalized ``EngineTrace.to_dict()`` for every
    pattern so callers can compare full outputs — not just final counts —
    against the in-process API and every other entry point.
    """
    from ..verification.engine import verify_text
    from ..verification.verdict import canonical_verdict

    results = []
    for item in request.patterns:
        try:
            trace = verify_text(item.text, pid=item.id)
            results.append({
                "id": item.id,
                "engine_status": trace.status,
                "verdict": canonical_verdict(trace.status),
                "engine_trace": trace.to_dict(),
                "error": None,
            })
        except Exception as exc:  # noqa: BLE001 - one bad pattern never crashes batch
            results.append({
                "id": item.id,
                "engine_status": "EXECUTION_ERROR",
                "verdict": "NEEDS_REVIEW",
                "engine_trace": None,
                "error": f"{type(exc).__name__}: {exc}",
            })
    return {
        "count": len(results),
        "engine": "crochet_checker.verification.engine.verify_text",
        "results": results,
    }


@app.get("/api/verify/axioms")
async def list_axioms(craft: str = "crochet"):
    """Catalog of axioms that would run for a given craft (generic + craft + DSL)."""
    axioms = get_axiom_set(craft)
    return {
        "craft": craft,
        "available_crafts": list_crafts(),
        "axiom_count": len(axioms),
        "axioms": [
            {
                "id": ax.id,
                "title": ax.title,
                "severity": ax.severity.value,
                "kind": ax.kind,
                "description": ax.description,
            }
            for ax in axioms
        ],
    }


@app.get("/api/health")
async def health():
    return {"status": "ok", "version": __version__}


@app.get("/api/version")
async def version():
    return {"name": "crochet-pattern-checker", "version": __version__}


@app.post("/api/gauge")
async def gauge(request: GaugeRequest):
    """Finished size from a gauge swatch. Estimate, not a measurement."""
    try:
        result = gauge_to_size(
            request.stitches, request.rows, request.sts_per_4in, request.rows_per_4in
        )
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    return {
        "width_in": result.width_in,
        "height_in": result.height_in,
        "width_cm": result.width_cm,
        "height_cm": result.height_cm,
        "note": result.note,
    }


@app.post("/api/convert")
async def convert(request: ConvertRequest):
    """Convert US <-> UK stitch terminology."""
    try:
        converted = convert_terminology(request.pattern_text, request.direction)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    return {"direction": request.direction, "converted": converted}


@app.post("/api/yarn")
async def yarn(request: YarnRequest):
    """Rough yardage estimate. Not weighed."""
    try:
        estimate = estimate_yarn(request.total_stitches, request.stitch)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    return {
        "yards": estimate.yards,
        "metres": estimate.metres,
        "balls_100g": estimate.balls_100g,
        "note": estimate.note,
    }


@app.post("/api/chart")
async def chart(request: ChartRequest):
    """Bar chart and silhouette from written per-round stitch counts."""
    if any(count < 0 for count in request.counts):
        raise HTTPException(status_code=422, detail="counts cannot be negative")
    return {
        "chart": stitch_count_chart(request.counts),
        "shape": shape_from_counts(request.counts),
        "note": "Written counts only; this is not a stitch diagram or measurement.",
    }


@app.get("/api/hooks")
async def hooks(weight: str = "worsted"):
    """Hook recommendation for a yarn weight (0-7 or name)."""
    try:
        rec = recommend_hook(weight)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    return {
        "weight_number": rec.weight_number,
        "weight_name": rec.weight_name,
        "hook_mm_low": rec.hook_mm_low,
        "hook_mm_high": rec.hook_mm_high,
        "hook_us": rec.hook_us,
        "gauge_sts_per_4in": rec.gauge_sts_per_4in,
        "source": rec.source,
    }


@app.post("/api/report")
async def report(request: CheckRequest):
    """Self-contained HTML report: verdict, chart, findings."""
    try:
        pattern = parse_pattern(request.pattern_text)
        validation = validate_pattern(pattern)
        items = pattern.rounds or pattern.rows
        counts: list[int] = []
        prev = 0
        for i, item in enumerate(items):
            try:
                value = (
                    item.computed_stitch_count
                    if i == 0
                    else item.compute_stitch_count_with_context(prev)
                )
            except Exception:
                value = prev
            counts.append(int(value or 0))
            prev = int(value or 0)
        return {
            "html": build_report(pattern, validation),
            "status": validation.overall_status,
            "score": validation.score,
            "score_text": validation.score_text,
            "chart": stitch_count_chart(counts),
        }
    except Exception as error:
        raise HTTPException(status_code=400, detail=str(error)) from error


def _consensus_service():
    """Lazily create the local history/provider service; credentials stay server-side."""
    service = getattr(app.state, "consensus_service", None)
    if service is None:
        from ..ai_providers.service import ConsensusService

        service = ConsensusService()
        app.state.consensus_service = service
    return service


@app.get("/consensus", response_class=HTMLResponse)
async def consensus_dashboard():
    """Small, dependency-free dashboard for provider runs and revision history."""
    return _consensus_dashboard_html()


@app.get("/api/consensus/providers")
async def consensus_provider_status():
    service = _consensus_service()
    settings = service.settings
    return {
        "status": service.catalog.public_status(),
        "settings": {
            "min_participating_models": settings.min_participating_models,
            "min_participation_ratio": settings.min_participation_ratio,
            "consensus_threshold": settings.consensus_threshold,
            "max_concurrency": settings.max_concurrency,
            "cross_examination_enabled": settings.enable_cross_examination,
            "adversarial_review_enabled": settings.enable_adversarial_review,
            "strict_required_participation": settings.strict_required_participation,
            "max_revisions": settings.max_revisions,
            "required_roles": list(settings.required_roles),
        },
        "security_note": "Local configuration status only; no live model availability is probed. Credentials are never returned.",
    }


@app.post("/api/consensus/runs", status_code=202)
async def create_consensus_run(request: ConsensusRunRequest, background_tasks: BackgroundTasks):
    if not request.pattern_text.strip():
        raise HTTPException(status_code=422, detail="pattern_text must contain non-whitespace text")
    service = _consensus_service()
    run_id = service.create_run(request.pattern_text)
    background_tasks.add_task(service.execute, run_id)
    record = service.store.get_run(run_id) or {}
    return {"run_id": run_id, "status": "queued", "pattern_hash": record.get("pattern_hash"), "progress": record.get("progress"), "status_url": f"/api/consensus/runs/{run_id}"}


@app.post("/api/consensus/check")
async def run_consensus_now(request: ConsensusRunRequest):
    if not request.pattern_text.strip():
        raise HTTPException(status_code=422, detail="pattern_text must contain non-whitespace text")
    return await _consensus_service().run_now(request.pattern_text)


@app.get("/api/consensus/runs")
async def list_consensus_runs(limit: int = Query(default=50, ge=1, le=200)):
    service = _consensus_service()
    return {"runs": service.store.list_runs(limit), "limit": limit}


@app.get("/api/consensus/runs/{run_id}")
async def get_consensus_run(run_id: str):
    run = _consensus_service().store.get_run(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Consensus run not found")
    return run


@app.post("/api/consensus/runs/{run_id}/drafts", status_code=202)
async def create_consensus_draft(run_id: str, request: ConsensusDraftRequest, background_tasks: BackgroundTasks):
    service = _consensus_service()
    try:
        child_id, metadata = service.create_revision(run_id, [item.model_dump() for item in request.changes])
    except KeyError as error:
        raise HTTPException(status_code=404, detail="Parent consensus run not found") from error
    except ValueError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    background_tasks.add_task(service.execute, child_id)
    return {"draft": metadata, "status_url": f"/api/consensus/runs/{child_id}"}


def _consensus_dashboard_html() -> str:
    from .consensus_dashboard import dashboard_html

    return dashboard_html()



def get_frontend_html() -> str:
    from .frontend import frontend_html

    return frontend_html()
