"""Generic Novality Store edition PDF compiler (colour + ink-saver BW).

Reads a corrected master markdown file plus a small SPEC (one design per
spec file) and produces the store-edition PDF with the standing furniture:
white ink-friendly cover with framed illustrative render + disclosure chip,
a linked contents page and PDF bookmarks, running section headlines and
page stamps, copyright, and appendices with an assembly map, count chart,
count ladder and live checks.  The assembly map, piece totals and
count chart are derived from the corrected master at build time
(spec notes/layers may annotate them); a build with an unlabeled
chart or totals that disagree with the spec is refused.

Verification is computed live at compile time and reported in Appendix B:
an independent stitch-table audit (``audit_lib``), the static-analysis
stages (domain isolation, edge lineage, open boundaries, gauge band), and
the canonical stitch engine (``crochet_checker.verification.engine``)
when it can be imported.  The VERIFIED badge requires the independent
audit and the static-analysis stages to pass with no findings;
``--strict`` additionally requires the canonical engine to return
VERIFIED_PASS, and refuses to write a PDF otherwise; a build whose audit or
static-analysis checks fail is refused in both modes.  The canonical
engine is imported from ``CROCHET_CHECKER_SRC`` when set, else from this
checkout's ``src/``, else from the installed ``crochet_checker``
package.  Finished PDFs are post-processed so every font is embedded
(ReportLab's unused default font is stripped), the document language is
``en-US``, and metadata (title/author/subject/keywords/creator) is set;
a postflight then asserts page count, embedded fonts, language,
bookmarks and metadata before anything is written to disk.

Usage:  python build_pattern_pdf.py <spec.py> [--bw] [--strict]
                                   [--check-only] [--out PATH]
        (build_store_pdf.py remains as the implementation module and
         accepts the same command line.)
"""
import argparse
import datetime
import hashlib
import importlib.util
import io
import math
import os
import re
import shutil
import sys
import tempfile
import urllib.request
import zipfile
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from xml.sax.saxutils import escape

from reportlab.lib.colors import HexColor, white
from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import inch
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfbase.pdfmetrics import registerFontFamily
from reportlab.platypus import (BaseDocTemplate, PageTemplate, Frame, Paragraph,
                                Spacer, Table, TableStyle, PageBreak, CondPageBreak,
                                KeepTogether, Flowable)
from reportlab.platypus.tableofcontents import TableOfContents

KIT = Path(__file__).resolve().parent
REPO_ROOT = KIT.parents[1]
sys.path.insert(0, str(KIT))
import audit_lib  # noqa: E402

try:
    import audit_overrides  # noqa: E402
except Exception:  # pragma: no cover - overrides are optional
    audit_overrides = None  # type: ignore[assignment]

pdfmetrics.registerFont(TTFont("DJ", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"))
pdfmetrics.registerFont(TTFont("DJ-B", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"))
pdfmetrics.registerFont(TTFont("DS", "/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf"))
pdfmetrics.registerFont(TTFont("DS-B", "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf"))
registerFontFamily("DJ", normal="DJ", bold="DJ-B", italic="DJ", boldItalic="DJ-B")
registerFontFamily("DS", normal="DS", bold="DS-B", italic="DS", boldItalic="DS-B")

# CJK fallback font (e.g. the 羊 in NS-17): DejaVu has no CJK glyphs, so
# without a fallback the character renders as .notdef and extracts as
# "\x00".  Register the first available CJK-capable TrueType font; when
# none is installed, the source gate below refuses the build instead of
# shipping missing glyphs.
_CJK_FONT = None
for _cjk_path in (
        "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
        "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttf",
        "/usr/share/fonts/truetype/droid/DroidSansFallbackFull.ttf",
        "/usr/share/fonts/truetype/droid/DroidSansFallback.ttf"):
    if not Path(_cjk_path).is_file():
        continue
    try:
        pdfmetrics.registerFont(TTFont("DJ-CJK", _cjk_path))
    except Exception:
        continue
    _CJK_FONT = "DJ-CJK"
    break

_CJK_RUN_RE = re.compile(
    "[\u1100-\u11FF\u2E80-\u9FFF\uA960-\uA97F"
    "\uAC00-\uD7AF\uF900-\uFAFF\u3040-\u30FF]+")

_FONT_COVERAGE = None


def _font_coverage():
    """Codepoints covered by any registered embedded font face."""
    global _FONT_COVERAGE
    if _FONT_COVERAGE is None:
        coverage = set()
        for name in ("DJ", "DJ-B", "DS", "DS-B", "DJ-CJK"):
            try:
                coverage.update(pdfmetrics.getFont(name).face.charToGlyph)
            except Exception:
                continue
        _FONT_COVERAGE = coverage
    return _FONT_COVERAGE


def _font_runs(text, base_font):
    """Split text into (run, font) pairs, routing CJK runs to DJ-CJK."""
    if not _CJK_FONT or not text:
        return [(text, base_font)]
    runs, pos = [], 0
    for m in _CJK_RUN_RE.finditer(text):
        if m.start() > pos:
            runs.append((text[pos:m.start()], base_font))
        runs.append((m.group(), _CJK_FONT))
        pos = m.end()
    if pos < len(text):
        runs.append((text[pos:], base_font))
    return runs or [(text, base_font)]


def _mixed_width(text, base_font, size):
    return sum(pdfmetrics.stringWidth(run, font, size)
               for run, font in _font_runs(text, base_font))


def _draw_centred_runs(c, x, y, text, base_font, size):
    """drawCentredString that keeps CJK runs on the CJK fallback font."""
    start = x - _mixed_width(text, base_font, size) / 2
    for run, font in _font_runs(text, base_font):
        c.setFont(font, size)
        c.drawString(start, y, run)
        start += pdfmetrics.stringWidth(run, font, size)

W, H = letter
M = 0.6 * inch
CW = W - 2 * M

ASSET_BUNDLE_URL = (
    "https://github.com/arbabkhan007/Crochet-Pattern-Checker/releases/download/"
    "novality-pattern-assets-v1/novality-pattern-hero-assets-v1.zip"
)
ASSET_BUNDLE_SHA256_URL = (
    "https://github.com/arbabkhan007/Crochet-Pattern-Checker/releases/download/"
    "novality-pattern-assets-v1/novality-pattern-hero-assets-v1.sha256"
)
ASSET_CACHE_DEFAULT = Path.home() / ".cache" / "novality-pattern-assets-v1"
ASSET_PATH_RE = re.compile(r"docs/ns[0-9]{2}/assets/[^/]+\.png")


def resolve_hero_asset(asset_path):
    """Resolve a hero image from the checkout, an override, or the release ZIP."""
    requested_text = os.fspath(asset_path)
    if not isinstance(requested_text, str) or "\\" in requested_text or "\0" in requested_text:
        raise ValueError(f"Hero path must be a safe relative path: {asset_path}")
    requested = Path(requested_text)
    if ".." in requested.parts:
        raise ValueError(f"Hero path must not traverse parent directories: {asset_path}")
    repo_root = KIT.parents[1].resolve()
    if requested.is_absolute():
        try:
            requested = requested.resolve(strict=False).relative_to(repo_root)
        except ValueError:
            # Preserve the builder's previous support for an existing absolute
            # hero file, while only remapping missing assets from this checkout.
            if requested.is_file():
                return requested
            raise ValueError(
                f"Missing absolute hero path is outside the project checkout: {asset_path}"
            ) from None

    # Resolve from the project root as well as the current directory. This keeps
    # builds working when invoked outside the repository root.
    for candidate in (requested, repo_root / requested):
        if candidate.is_file():
            return candidate

    external_root = os.environ.get("NOVALITY_PATTERN_ASSET_DIR")
    if external_root:
        external_path = Path(external_root).expanduser() / requested
        if external_path.is_file():
            return external_path

    cache_root = Path(
        os.environ.get("NOVALITY_PATTERN_ASSET_CACHE", ASSET_CACHE_DEFAULT)
    ).expanduser()
    cached_path = cache_root / requested
    marker = cache_root / ".bundle-ready"
    if marker.is_file():
        try:
            installed_hash = marker.read_text(encoding="ascii").strip()
        except OSError:
            installed_hash = ""
        if re.fullmatch(r"[0-9a-fA-F]{64}", installed_hash) and cached_path.is_file():
            return cached_path
        marker.unlink(missing_ok=True)

    bundle_url = os.environ.get("NOVALITY_PATTERN_ASSET_BUNDLE_URL", ASSET_BUNDLE_URL)
    checksum_url = os.environ.get(
        "NOVALITY_PATTERN_ASSET_SHA256_URL", ASSET_BUNDLE_SHA256_URL
    )
    cache_root.mkdir(parents=True, exist_ok=True)
    archive_path = None
    try:
        with urllib.request.urlopen(checksum_url, timeout=30) as response:
            checksum_text = response.read(4096).decode("ascii").strip()
        checksum_fields = checksum_text.split()
        if not checksum_fields:
            raise ValueError("The release checksum file is empty.")
        expected_hash = checksum_fields[0]
        if not re.fullmatch(r"[0-9a-fA-F]{64}", expected_hash):
            raise ValueError("The release checksum file is not a SHA-256 digest.")

        with tempfile.NamedTemporaryFile(
            prefix="novality-assets-", suffix=".zip", dir=cache_root, delete=False
        ) as temp_archive:
            archive_path = Path(temp_archive.name)
            with urllib.request.urlopen(bundle_url, timeout=60) as response:
                shutil.copyfileobj(response, temp_archive)

        digest = hashlib.sha256()
        with archive_path.open("rb") as archive_file:
            for chunk in iter(lambda: archive_file.read(1024 * 1024), b""):
                digest.update(chunk)
        if digest.hexdigest().lower() != expected_hash.lower():
            raise ValueError("Downloaded hero-art bundle failed its SHA-256 check.")

        with zipfile.ZipFile(archive_path) as archive:
            extracted_count = 0
            for member in archive.infolist():
                if "\\" in member.filename or "\0" in member.filename:
                    raise ValueError("Asset bundle contains an unsafe archive path.")
                path = PurePosixPath(member.filename)
                if path.is_absolute() or ".." in path.parts:
                    raise ValueError("Asset bundle contains an unsafe archive path.")
                if member.is_dir() or not ASSET_PATH_RE.fullmatch(path.as_posix()):
                    continue
                extracted_count += 1
                destination = cache_root.joinpath(*path.parts)
                destination.parent.mkdir(parents=True, exist_ok=True)
                temp_path = None
                try:
                    with archive.open(member) as source, tempfile.NamedTemporaryFile(
                        prefix=f".{destination.name}.", dir=destination.parent, delete=False
                    ) as temp_file:
                        temp_path = Path(temp_file.name)
                        shutil.copyfileobj(source, temp_file)
                    temp_path.replace(destination)
                finally:
                    if temp_path is not None:
                        temp_path.unlink(missing_ok=True)
            if not extracted_count:
                raise ValueError("The release ZIP contains no hero PNG assets.")

        marker_temp = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w", encoding="ascii", prefix=".bundle-ready.",
                dir=cache_root, delete=False
            ) as marker_file:
                marker_temp = Path(marker_file.name)
                marker_file.write(expected_hash.lower() + "\n")
            marker_temp.replace(marker)
        finally:
            if marker_temp is not None:
                marker_temp.unlink(missing_ok=True)

        if cached_path.is_file():
            return cached_path
        raise FileNotFoundError(
            f"Hero asset {requested} is missing from the downloaded release bundle."
        )
    except Exception as exc:
        raise FileNotFoundError(
            f"Cannot load hero image {requested}. Confirm the GitHub Release asset is "
            f"available, or set NOVALITY_PATTERN_ASSET_DIR to an extracted bundle. "
            f"Details: {exc}"
        ) from exc
    finally:
        if archive_path is not None:
            archive_path.unlink(missing_ok=True)


CODE_RE = re.compile(r"^NS-\d{2}$")
MD_DESIGN_RE = re.compile(r"NS(\d{2})_corrected\.md$")


def resolve_repo_path(value):
    """Resolve a spec path: absolute as-is, relative to the repo root."""
    p = Path(value).expanduser()
    return p if p.is_absolute() else (REPO_ROOT / p)


def normalize_spec(raw, spec_path):
    """Validate and complete one design's SPEC dict.

    One spec file describes exactly one design.  Relative paths are
    resolved against the repository root (not the caller's cwd), missing
    optional fields get safe defaults, and the markdown source must
    exist.  Raises ValueError with a human-readable message on any
    problem; the CLI turns that into a non-zero exit.
    """
    if not isinstance(raw, dict):
        raise ValueError("SPEC must be a dict describing one design.")
    for key in ("designs", "specs", "patterns"):
        if key in raw:
            raise ValueError(
                f"SPEC contains {key!r}: this builder takes one design per "
                "spec file.")
    spec = dict(raw)
    code = str(spec.get("code", "")).strip()
    if not CODE_RE.fullmatch(code):
        raise ValueError(f"SPEC code {code!r} is not a design code like 'NS-03'.")
    spec["code"] = code
    num = code[3:]
    folder = re.fullmatch(r"ns(\d{2})", Path(spec_path).parent.name)
    if folder and folder.group(1) != num:
        raise ValueError(
            f"SPEC code {code} does not match its folder "
            f"{Path(spec_path).parent.name} (expected NS-{folder.group(1)}).")
    md_path = resolve_repo_path(spec.get("md", f"docs/ns{num}/NS{num}_corrected.md"))
    m = MD_DESIGN_RE.search(md_path.name)
    if m and m.group(1) != num:
        raise ValueError(
            f"Markdown source {md_path.name} belongs to NS-{m.group(1)}, "
            f"not {code}.")
    if not md_path.is_file():
        raise ValueError(f"Markdown source not found: {md_path}")
    spec["md"] = str(md_path)
    if not spec.get("title"):
        title = ""
        for line in md_path.read_text(encoding="utf-8").splitlines():
            if line.startswith("# "):
                title = line[2:].strip()
                break
        spec["title"] = title or code
    spec.setdefault("subtitle", "")
    spec.setdefault("tagline", f"CROCHET PATTERN · US TERMS · {code}")
    if not spec.get("hero"):
        raise ValueError(f"SPEC for {code} has no hero image (spec['hero']).")
    spec["hero"] = str(resolve_repo_path(spec["hero"]))
    spec["out"] = str(resolve_repo_path(
        spec.get("out", f"shop/{code}_NovalityStore.pdf")))
    spec["out_bw"] = str(resolve_repo_path(
        spec.get("out_bw", f"shop/{code}_PRINT_EDITION_BW.pdf")))
    spec.setdefault("chips", [])
    spec.setdefault("swatches", [])
    spec.setdefault("cards", [])
    spec.setdefault("components", [])
    spec.setdefault("zones", ())
    spec.setdefault("main_section", "")
    spec.setdefault("cover_note_title", "About this pattern")
    spec.setdefault("cover_note", "")
    return spec


def load_spec(path):
    """Load a spec file and return its normalized one-design SPEC dict."""
    spec_path = Path(path)
    module_spec = importlib.util.spec_from_file_location(
        f"novality_spec_{spec_path.parent.name}_{spec_path.stem}", spec_path)
    if module_spec is None or module_spec.loader is None:
        raise ValueError(f"Cannot load spec file: {spec_path}")
    mod = importlib.util.module_from_spec(module_spec)
    module_spec.loader.exec_module(mod)
    if not hasattr(mod, "SPEC"):
        raise ValueError(f"{spec_path} does not define SPEC.")
    return normalize_spec(mod.SPEC, spec_path)


class VerificationError(RuntimeError):
    """Raised when a --strict build's verification does not pass."""


@dataclass
class VerificationReport:
    """Live verification results for one markdown source."""

    problems: list = field(default_factory=list)        # audit mismatches
    unparsed: list = field(default_factory=list)        # audit unparsed rows
    stages: dict | None = None                          # static-analysis counts
    stages_error: str | None = None
    canonical_status: str = "NOT RUN"
    canonical_findings: int = 0
    canonical_error: str | None = None

    @property
    def audit_ok(self):
        return not self.problems and not self.unparsed

    @property
    def stages_ok(self):
        return self.stages is not None and not any(self.stages.values())

    @property
    def canonical_ok(self):
        return self.canonical_status == "VERIFIED_PASS"

    @property
    def ok(self):
        """Badge gate: independent audit + static-analysis stages pass."""
        return self.audit_ok and self.stages_ok

    @property
    def strict_ok(self):
        """Release gate: badge gate plus canonical VERIFIED_PASS."""
        return self.ok and self.canonical_ok

    def lines(self, ladder_rows=0):
        audit_status = "PASS" if self.audit_ok else "REVIEW REQUIRED"
        lines = [
            f"Independent stitch-table audit: {audit_status} "
            f"({ladder_rows} ladder rows; {len(self.problems)} "
            f"{'mismatch' if len(self.problems) == 1 else 'mismatches'}; "
            f"{len(self.unparsed)} "
            f"{'unparsed row' if len(self.unparsed) == 1 else 'unparsed rows'})",
        ]
        if self.stages is None:
            lines.append(
                f"Static-analysis engine: NOT RUN ({self.stages_error or 'unavailable'})")
        else:
            total = sum(self.stages.values())
            lines.append(
                f"Static-analysis engine: {'PASS' if total == 0 else 'REVIEW REQUIRED'} "
                f"({total} {'finding' if total == 1 else 'findings'} across four checks)")
        if self.canonical_status == "NOT RUN":
            lines.append(
                f"Canonical stitch engine: NOT RUN ({self.canonical_error or 'unavailable'})")
        else:
            lines.append(
                f"Canonical stitch engine: {self.canonical_status} "
                f"({self.canonical_findings} findings)")
        lines.append(
            "A VERIFIED badge requires the audit and static-analysis checks "
            "to pass with no findings; --strict additionally requires the "
            "canonical engine to return VERIFIED_PASS.")
        return lines


def _import_checker():
    """Import (stages, verify_text) from the best available checker tree.

    Order: ``$CROCHET_CHECKER_SRC``, this checkout's ``src/`` (only when
    it actually contains the canonical engine), then whatever
    ``crochet_checker`` is already importable (installed package or
    PYTHONPATH).  Either element may be None when unavailable.
    """
    env_src = os.environ.get("CROCHET_CHECKER_SRC") or os.environ.get(
        "NOVALITY_CHECKER_SRC")
    candidates = []
    if env_src:
        candidates.append(Path(env_src).expanduser())
    candidates.append(REPO_ROOT / "src")
    for src in candidates:
        if (src / "crochet_checker" / "verification" / "engine.py").is_file():
            if str(src) not in sys.path:
                sys.path.insert(0, str(src))
            break
    stages_mod = verify_text_fn = None
    stages_error = canonical_error = None
    try:
        from crochet_checker.verification import stages as stages_mod_rtn
        stages_mod = stages_mod_rtn
    except Exception as exc:  # pragma: no cover - depends on environment
        stages_error = f"{type(exc).__name__}: {exc}"
    try:
        from crochet_checker.verification.engine import verify_text as vt_rtn
        verify_text_fn = vt_rtn
    except Exception as exc:  # pragma: no cover - depends on environment
        canonical_error = f"{type(exc).__name__}: {exc}"
    return stages_mod, stages_error, verify_text_fn, canonical_error


def run_verification(text, code):
    """Run the independent audit, static stages and canonical engine."""
    overrides = {}
    skip_tables = ()
    if audit_overrides is not None:
        overrides = getattr(audit_overrides, "OVERRIDES", {}).get(code, {})
        skip_tables = getattr(audit_overrides, "SKIP_TABLES", {}).get(code, ())
    problems, unparsed = audit_lib.audit_tables(
        text, overrides=overrides, skip_tables=skip_tables)
    report = VerificationReport(problems=list(problems), unparsed=list(unparsed))
    stages_mod, stages_error, verify_text_fn, canonical_error = _import_checker()
    report.stages_error = stages_error
    report.canonical_error = canonical_error
    if stages_mod is not None:
        try:
            report.stages = {
                "Domain Isolation": len(stages_mod.domain_isolation(text)),
                "Edge Lineage": len(stages_mod.edge_lineage(text)),
                "Open Boundaries": len(stages_mod.open_boundary(text)),
                "Gauge Bounding": len(stages_mod.gauge_band(text)),
            }
        except Exception as exc:  # a broken engine must not mint a badge
            report.stages = None
            report.stages_error = f"{type(exc).__name__}: {exc}"
    if verify_text_fn is not None:
        try:
            trace = verify_text_fn(text, pid=code)
            report.canonical_status = str(getattr(trace, "status", "NOT RUN"))
            report.canonical_findings = len(getattr(trace, "findings", []) or [])
        except Exception as exc:
            report.canonical_status = "NOT RUN"
            report.canonical_error = f"{type(exc).__name__}: {exc}"
    return report


def palette(bw):
    if bw:
        return dict(FOREST="#000000", FOREST_DK="#000000", FOREST_MID="#222222",
                    CREAM="#000000", OAT="#444444", CREAM_ROW="#F2F2F2",
                    GREEN_ROW="#FFFFFF", GOLD="#333333", GOLD_DK="#222222",
                    BERRY="#000000", BERRY_LT="#FFFFFF", INK="#000000",
                    GREY="#222222", PAPER="#FFFFFF", RULE="#333333")
    return dict(FOREST="#1E5B3A", FOREST_DK="#123B25", FOREST_MID="#2E7A50",
                CREAM="#F6EDDA", OAT="#E7D7B8", CREAM_ROW="#F4EAD3",
                GREEN_ROW="#EFF5EE", GOLD="#C9A227", GOLD_DK="#9A7B14",
                BERRY="#9E2B25", BERRY_LT="#F7E7E5", INK="#22312A",
                GREY="#5C6B62", PAPER="#FFFDF8", RULE="#D8CDB6")


def md(s):
    s = escape(s)
    s = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", s)
    s = re.sub(r"(?<!\*)\*([^*]+?)\*(?!\*)", r"<i>\1</i>", s)
    s = s.replace("·", "&middot;").replace("—", "&mdash;").replace("–", "&ndash;")
    s = s.replace("✓", "&#10003;").replace("’", "&rsquo;").replace("‘", "&lsquo;")
    s = s.replace("“", "&ldquo;").replace("”", "&rdquo;")
    if _CJK_FONT:
        s = _CJK_RUN_RE.sub(
            lambda m: f'<font face="{_CJK_FONT}">{m.group()}</font>', s)
    return s


class Doc(BaseDocTemplate):
    def __init__(self, path, spec, P, bw, verification_ok=False, **kw):
        super().__init__(path, pagesize=letter, leftMargin=M, rightMargin=M,
                         topMargin=0.62 * inch, bottomMargin=0.62 * inch, **kw)
        self.spec, self.P, self.bw = spec, P, bw
        self.verification_ok = verification_ok
        self._heading_index = 0
        self._section = ""
        self.addPageTemplates([PageTemplate("body",
                            [Frame(M, 0.62 * inch, CW, H - 1.24 * inch, id="F")],
                            onPage=self.furniture)])

    def beforeDocument(self):
        self._heading_index = 0
        self._section = ""
        title = self.spec.get("title", "Crochet Pattern")
        code = self.spec.get("code", "")
        self.canv.setTitle(self.spec.get("pdf_title", f"{code} — {title}"))
        self.canv.setAuthor(self.spec.get("author", "Novality Crochet Studio"))
        subtitle = str(self.spec.get("subtitle", "")).strip()
        self.canv.setSubject(self.spec.get(
            "subject", f"Branded crochet pattern · {code}" + (f" · {subtitle}" if subtitle else "")))
        self.canv.setCreator(self.spec.get(
            "creator", "Novality Store Premium Pattern Publisher"))
        self.canv.setKeywords(self.spec.get(
            "keywords", f"crochet, pattern, amigurumi, {code}, {title}, Novality Store"))

    def afterFlowable(self, flowable):
        if not isinstance(flowable, Paragraph):
            return
        level = {"h2": 0, "h3": 1}.get(getattr(flowable.style, "name", ""))
        if level is None:
            return
        title = flowable.getPlainText().strip()
        if not title:
            return
        if level == 0:
            self._section = title
        self._heading_index += 1
        key = f"section-{self._heading_index}"
        self.canv.bookmarkPage(key)
        self.canv.addOutlineEntry(title, key, level=level, closed=False)
        self.notify("TOCEntry", (level, title, self.page, key))

    def furniture(self, cv, doc):
        P, s = self.P, self.spec
        pg = doc.page
        cv.saveState()
        if pg > 1:
            cv.setFillColor(P["FOREST"])
            cv.setFont("DJ-B", 7.6)
            cv.drawString(M, H - 0.34 * inch,
                          f"{s['code']}  ·  {s['title'].upper()[:44]}")
            cv.setFillColor(P["INK"])
            cv.setFont("DJ", 6.8)
            headline = (getattr(self, "_section", "") or "Novality Store · US terms")
            cv.drawRightString(W - M, H - 0.34 * inch, headline[:42])
            cv.setStrokeColor(P["RULE"])
            cv.setLineWidth(0.8)
            cv.line(M, H - 0.42 * inch, W - M, H - 0.42 * inch)
        cv.setStrokeColor(P["RULE"])
        cv.setLineWidth(0.8)
        cv.line(M, 0.52 * inch, W - M, 0.52 * inch)
        phrase = ("Stitch counts verified · not physically tested"
                  if self.verification_ok
                  else "Stitch counts not fully verified · not physically tested")
        stamp = (f"Novality Store  |  {s['code']}  |  Page {pg} of "
                 f"{doc.total_pages}  ·  {phrase}")
        cv.setFillColor(P["GREY"] if not self.bw else P["INK"])
        cv.setFont("DJ", 7)
        cv.drawCentredString(W / 2, 0.36 * inch, stamp)
        cv.restoreState()


def styles(P, bw):
    ink = P["INK"]
    return {
        "h2": ParagraphStyle("h2", fontName="DS-B", fontSize=13.5, leading=16.5,
                             textColor=P["FOREST"] if not bw else HexColor("#000000"),
                             spaceBefore=10, spaceAfter=2),
        "h3": ParagraphStyle("h3", fontName="DJ-B", fontSize=9.6, leading=12,
                             textColor=P["FOREST_DK"] if not bw else HexColor("#000000"),
                             spaceBefore=8, spaceAfter=2),
        "h4": ParagraphStyle("h4", fontName="DJ-B", fontSize=8.6, leading=11,
                             textColor=P["GOLD_DK"] if not bw else HexColor("#000000"),
                             spaceBefore=6, spaceAfter=1),
        "body": ParagraphStyle("body", fontName="DJ", fontSize=8.6, leading=11.5,
                               textColor=ink, alignment=TA_JUSTIFY, spaceAfter=4),
        "bullet": ParagraphStyle("bullet", fontName="DJ", fontSize=8.6, leading=11.5,
                                 textColor=ink, leftIndent=10, spaceAfter=2.5),
        "cell": ParagraphStyle("cell", fontName="DJ", fontSize=7.7, leading=10, textColor=ink),
        "cellb": ParagraphStyle("cellb", fontName="DJ-B", fontSize=7.7, leading=10, textColor=ink),
        "head": ParagraphStyle("head", fontName="DJ-B", fontSize=7.7, leading=10,
                               textColor=white if not bw else HexColor("#000000"),
                               alignment=TA_CENTER),
        "cap": ParagraphStyle("cap", fontName="DJ", fontSize=6.8, leading=8.6,
                              textColor=P["GREY"] if not bw else ink),
        "small": ParagraphStyle("small", fontName="DJ", fontSize=7, leading=9, textColor=ink),
    }


def rule(P, bw, thick=1.0):
    t = Table([[""]], colWidths=[CW], rowHeights=[0.6])
    t.setStyle(TableStyle([("LINEBELOW", (0, 0), (-1, -1), thick,
                            HexColor(P["FOREST"]) if not bw else HexColor("#000000"))]))
    return t


def section_title(text, S, P, bw):
    return [Paragraph(md(text), S["h2"]), rule(P, bw), Spacer(1, 3)]


def callout(title, body, S, P, bw, accent=None, bg=None):
    accent = accent or (HexColor(P["GOLD"]) if not bw else HexColor("#333333"))
    bg = bg or (HexColor(P["GREEN_ROW"]) if not bw else HexColor("#FFFFFF"))
    t = Table([[Paragraph(f"<b>{md(title)}</b>", S["cellb"])],
               [Paragraph(md(body), S["cell"])]], colWidths=[CW])
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), bg),
        ("LINEBEFORE", (0, 0), (0, -1), 2.4, accent),
        ("LEFTPADDING", (0, 0), (-1, -1), 8), ("RIGHTPADDING", (0, 0), (-1, -1), 8),
        ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]))
    return t


def round_table(rows, S, P, bw, widths=None):
    """rows: list of cell-lists including header."""
    ncol = len(rows[0])
    widths = widths or ([0.30 * inch] + [CW - 0.30 * inch - 0.52 * inch - 0.9 * inch]
                        + [0.52 * inch] + [0.9 * inch] if ncol == 4 else None)
    if widths is None:
        widths = [CW / ncol] * ncol
    data, style = [], [("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                       ("GRID", (0, 0), (-1, -1), 0.4, HexColor(P["RULE"])),
                       ("TOPPADDING", (0, 0), (-1, -1), 4),
                       ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                       ("LEFTPADDING", (0, 0), (-1, -1), 4),
                       ("RIGHTPADDING", (0, 0), (-1, -1), 4)]
    head_bg = HexColor(P["FOREST"]) if not bw else HexColor("#FFFFFF")
    for i, r in enumerate(rows):
        if i == 0:
            data.append([Paragraph(md(c), S["head"]) for c in r])
            style.append(("BACKGROUND", (0, 0), (-1, 0), head_bg))
            if bw:
                style.append(("LINEBELOW", (0, 0), (-1, 0), 0.8, HexColor("#333333")))
            continue
        cells = [Paragraph(md(r[0]), S["cellb"])]
        cells.append(Paragraph(md(r[1]), S["cell"]))
        for c in r[2:]:
            cells.append(Paragraph(md(c), S["cell"]))
        data.append(cells)
        if i % 2 == 0:
            style.append(("BACKGROUND", (0, i), (-1, i),
                          HexColor(P["CREAM_ROW"] if not bw else "#F2F2F2")))
    t = Table(data, colWidths=widths, repeatRows=1)
    t.setStyle(TableStyle(style))
    return t


def plain_table(rows, S, P, bw):
    ncol = len(rows[0])
    data, style = [], [("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                       ("GRID", (0, 0), (-1, -1), 0.4, HexColor(P["RULE"])),
                       ("TOPPADDING", (0, 0), (-1, -1), 4),
                       ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                       ("LEFTPADDING", (0, 0), (-1, -1), 4),
                       ("RIGHTPADDING", (0, 0), (-1, -1), 4)]
    for i, r in enumerate(rows):
        st = S["head"] if i == 0 else S["cell"]
        data.append([Paragraph(md(c), st) for c in r])
        if i == 0:
            style.append(("BACKGROUND", (0, 0), (-1, 0),
                          HexColor(P["FOREST"]) if not bw else HexColor("#FFFFFF")))
            if bw:
                style.append(("LINEBELOW", (0, 0), (-1, 0), 0.8, HexColor("#333333")))
        elif i % 2 == 0:
            style.append(("BACKGROUND", (0, i), (-1, i),
                          HexColor(P["CREAM_ROW"] if not bw else "#F2F2F2")))
    t = Table(data, colWidths=[CW / ncol] * ncol, repeatRows=1)
    t.setStyle(TableStyle(style))
    return t


# ---------------------------------------------------------------- flowables
def _normalise_boxes(boxes):
    """Accept (title, sub) tuples or component dicts; return tuples."""
    out = []
    for box in boxes or []:
        if isinstance(box, dict):
            out.append((str(box.get("title", "")),
                        str(box.get("sub", box.get("note", "")))))
        else:
            out.append((str(box[0]), str(box[1]) if len(box) > 1 else ""))
    return out


def _wrap_text(text, font, size, max_w):
    """Greedy word wrap measuring with the actual (mixed) fonts."""
    words = []
    for word in str(text).split():
        chunk = ""
        for ch in word:
            if chunk and _mixed_width(chunk + ch, font, size) > max_w:
                words.append(chunk)
                chunk = ch
            else:
                chunk += ch
        if chunk:
            words.append(chunk)
    lines, cur = [], ""
    for word in words:
        trial = word if not cur else cur + " " + word
        if cur and _mixed_width(trial, font, size) > max_w:
            lines.append(cur)
            cur = word
        else:
            cur = trial
    if cur:
        lines.append(cur)
    return lines


class ComponentMap(Flowable):
    """Assembly-order piece boxes in a wrapping grid.

    Titles wrap to at most two lines; a title that cannot fit its box
    fails the build instead of being clipped or overlapping its
    neighbour (the NS-17 assembly-map bug).
    """

    def __init__(self, boxes, P, bw, width=CW):
        super().__init__()
        self.boxes = _normalise_boxes(boxes)
        self.P, self.bw = P, bw
        self.width = width
        n = len(self.boxes)
        self.cols = min(5, n) if n else 1
        self.rows = math.ceil(n / self.cols) if n else 0
        self.cell_h = 1.02 * inch
        self.gap = 8
        self.height = (self.rows * self.cell_h
                       + max(0, self.rows - 1) * self.gap) if self.rows else 0

    def _title_lines(self, title, box_w):
        for size in (7.2, 6.6, 6.0):
            lines = _wrap_text(title, "DJ-B", size, box_w - 8)
            if len(lines) <= 2:
                return lines, size
        raise ValueError(
            f"assembly-map title does not fit its box: {title!r}")

    def draw(self):
        c = self.canv
        n = len(self.boxes)
        if not n:
            return
        bw_, gap = (self.width - (self.cols - 1) * 6) / self.cols, 6
        band_h = 0.42 * inch
        for i, (title, sub) in enumerate(self.boxes):
            col, row = i % self.cols, i // self.cols
            x = col * (bw_ + gap)
            y = self.height - (row + 1) * self.cell_h - row * self.gap
            c.setFillColor(HexColor("#FFFFFF") if self.bw
                           else HexColor(self.P["GREEN_ROW"]))
            c.setStrokeColor(HexColor("#333333") if self.bw
                             else HexColor(self.P["FOREST"]))
            c.setLineWidth(0.5 if self.bw else 0.9)
            c.roundRect(x, y, bw_, self.cell_h, 4, fill=1, stroke=1)
            c.setFillColor(HexColor("#FFFFFF") if self.bw
                           else HexColor(self.P["FOREST"]))
            c.rect(x, y + self.cell_h - band_h, bw_, band_h, fill=1, stroke=0)
            if self.bw:
                c.setStrokeColor(HexColor("#333333"))
                c.setLineWidth(0.5)
                c.line(x, y + self.cell_h - band_h, x + bw_,
                       y + self.cell_h - band_h)
                c.setFillColor(HexColor("#000000"))
            else:
                c.setFillColor(HexColor(self.P["CREAM"]))
            title_lines, tsize = self._title_lines(title, bw_)
            for j, ln in enumerate(title_lines):
                _draw_centred_runs(c, x + bw_ / 2,
                                   y + self.cell_h - 11 - j * 9, ln,
                                   "DJ-B", tsize)
            c.setFillColor(HexColor("#000000" if self.bw else self.P["INK"]))
            sub_lines = []
            for ln in sub.split("\n"):
                if ln:
                    sub_lines.extend(_wrap_text(ln, "DJ", 6.4, bw_ - 8))
            if len(sub_lines) > 3:
                raise ValueError(
                    f"assembly-map subtitle does not fit its box: {sub!r}")
            for j, ln in enumerate(sub_lines):
                _draw_centred_runs(c, x + bw_ / 2,
                                   y + self.cell_h - band_h - 11 - j * 8.4,
                                   ln, "DJ", 6.4)
            if col < self.cols - 1 and i < n - 1:
                c.setStrokeColor(HexColor("#222222") if self.bw
                                 else HexColor(self.P["GOLD"]))
                c.setLineWidth(1.1)
                c.line(x + bw_ + 0.6, y + self.cell_h / 2,
                       x + bw_ + gap - 0.6, y + self.cell_h / 2)
                c.drawCentredString(x + bw_ + gap / 2,
                                    y + self.cell_h / 2 - 2.2, ">")


class CountChart(Flowable):
    """Bar chart of stated counts; refuses to draw without labels."""

    def __init__(self, counts, P, bw, width=CW, height=1.85 * inch, zones=(),
                 labels=(), title=""):
        super().__init__()
        self.counts, self.P, self.bw = list(counts), P, bw
        self.width, self.height = width, height
        self.zones = tuple(zones)
        self.labels = [str(x) for x in labels]
        self.title = title
        if self.counts:
            if not self.labels or len(self.labels) != len(self.counts):
                raise ValueError(
                    "count chart would be unlabeled: every bar needs "
                    "a round label")
            if not self.title:
                raise ValueError(
                    "count chart would be unlabeled: a chart title "
                    "(the main piece) is required")
            bad = [z for z in self.zones
                   if not (0 <= int(z) < len(self.counts))]
            if bad:
                raise ValueError(f"count chart zones out of range: {bad}")

    def draw(self):
        c = self.canv
        n = len(self.counts)
        if not n:
            return
        mx = max(self.counts) or 1
        left, bottom = 18, 24
        top = self.height - 16
        plot_w, plot_h = self.width - left - 4, top - bottom
        ink = HexColor("#000000" if self.bw else self.P["INK"])
        if self.title:
            c.setFillColor(HexColor("#000000" if self.bw
                                    else self.P["FOREST_DK"]))
            _draw_centred_runs(c, self.width / 2, self.height - 9,
                               self.title, "DJ-B", 7.6)
        c.setStrokeColor(HexColor("#333333") if self.bw
                         else HexColor(self.P["RULE"]))
        c.setLineWidth(0.5)
        c.line(left, bottom, left + plot_w, bottom)
        c.line(left, bottom, left, bottom + plot_h)
        c.setFont("DJ", 6)
        c.setFillColor(ink)
        for v in (0, mx // 2, mx):
            y = bottom + plot_h * v / mx
            c.drawRightString(left - 3, y - 2, str(v))
            if v:
                c.setStrokeColor(HexColor("#CCCCCC"))
                c.setLineWidth(0.3)
                c.line(left, y, left + plot_w, y)
        bw_ = plot_w / n
        for i, v in enumerate(self.counts):
            hgt = plot_h * v / mx
            x = left + i * bw_
            if self.bw:
                c.setFillColor(HexColor("#FFFFFF") if i not in self.zones
                               else HexColor("#999999"))
                c.setStrokeColor(HexColor("#000000"))
                c.setLineWidth(0.6)
                c.rect(x + bw_ * 0.18, bottom, bw_ * 0.64, hgt,
                       fill=1, stroke=1)
            else:
                c.setFillColor(HexColor(self.P["FOREST_MID"])
                               if i not in self.zones
                               else HexColor(self.P["GOLD"]))
                c.rect(x + bw_ * 0.18, bottom, bw_ * 0.64, hgt,
                       fill=1, stroke=0)
        c.setFillColor(ink)
        for i, lab in enumerate(self.labels):
            cx = left + i * bw_ + bw_ / 2
            c.saveState()
            c.translate(cx, bottom - 3)
            c.rotate(90)
            _draw_centred_runs(c, 0, 0, lab, "DJ", 5.5)
            c.restoreState()
        c.setFillColor(ink)
        c.setFont("DJ", 6.2)
        c.drawString(left, 1, "Stated stitch count per round. "
                              + ("Grey bars = marked zones." if self.bw
                                 else "Gold bars = marked zones."))


# ---------------------------------------------------------------- md parse
def parse_md(text):
    """Yield block tuples: ('h2'|'h3'|'h4'|'p'|'bullet'|'num'|'table'|'callout', payload)."""
    blocks, tbl = [], []
    lines = text.splitlines()

    def flush():
        nonlocal tbl
        if len(tbl) >= 2:
            rows = [r for r in tbl if not all(set(c) <= set("-: ") for c in r)]
            if rows:
                blocks.append(("table", rows))
        tbl = []

    for raw in lines:
        line = raw.rstrip()
        s = line.strip()
        if s.startswith("|"):
            tbl.append([c.strip() for c in s.strip("|").split("|")])
            continue
        if not s:
            if tbl:
                continue  # blank line inside a pasted table
            continue
        flush()
        if s == "---":
            continue
        if s.startswith("# "):
            blocks.append(("title", s[2:].strip()))
        elif s.startswith("#### "):
            blocks.append(("h4", s[5:].strip()))
        elif s.startswith("### "):
            blocks.append(("h3", s[3:].strip()))
        elif s.startswith("## "):
            blocks.append(("h2", s[3:].strip()))
        elif s.startswith("> "):
            blocks.append(("quote", s[2:].strip()))
        elif re.match(r"^-\s+", s):
            blocks.append(("bullet", s[2:].strip()))
        elif re.match(r"^\d+\.\s+", s):
            blocks.append(("num", re.sub(r"^\d+\.\s+", "", s)))
        else:
            blocks.append(("p", s))
    flush()
    return blocks


def is_round_table(rows):
    h = [c.strip().lower() for c in rows[0]]
    return (bool(h) and any(c in ("rnd", "row") or "rnd" in c or "row" in c
                            for c in h[:2])
            and any("sts" == c for c in h))


def checkbox_round_rows(rows):
    """Normalize a checkbox round table to [Rnd, Instruction, Sts, Note].

    Some masters (NS-14) use six columns: checkbox, Rnd, US terms, UK
    terms, Sts, Note.  The store layout prints the US-terms column in
    the standard four-column round table.  Returns None when the table
    is not in checkbox schema.
    """
    hdr = [h.strip().lower() for h in rows[0]]
    if not any("us terms" in h for h in hdr):
        return None
    i_sts = next((i for i, h in enumerate(hdr) if h == "sts"), None)
    i_rnd = next((i for i, h in enumerate(hdr) if h in ("rnd", "row")), None)
    if i_sts is None or i_rnd is None:
        return None
    i_us = next(i for i, h in enumerate(hdr) if "us terms" in h)
    i_note = next((i for i, h in enumerate(hdr) if h == "note"), None)

    def cell(row, i):
        return row[i] if i is not None and i < len(row) else ""

    out = [["Rnd", "Instruction", "Sts", "Note"]]
    for r in rows[1:]:
        out.append([cell(r, i_rnd), cell(r, i_us), cell(r, i_sts), cell(r, i_note)])
    return out


def main_counts(blocks, spec):
    """Stated counts of the spec's main piece table (for ladder + chart).

    Returns (labels, counts, heading) where heading is the h3/h4 title
    of the piece the counts came from (used to label the chart).
    """
    want = spec.get("main_section", "").lower()
    cur3 = cur4 = ""
    cur3_disp = cur4_disp = ""
    counts, labels, heading = [], [], ""
    for kind, payload in blocks:
        if kind == "h3":
            cur3, cur4 = payload.lower(), ""
            cur3_disp, cur4_disp = payload, ""
        elif kind == "h4":
            cur4 = payload.lower()
            cur4_disp = payload
        elif kind == "table" and is_round_table(payload):
            cur = cur3 + " | " + cur4
            if want and want not in cur:
                continue
            hdr = [h.strip().lower() for h in payload[0]]
            i_sts = next((i for i, h in enumerate(hdr) if h in ("sts", "stitch count")), 2)
            i_rnd = next((i for i, h in enumerate(hdr[:2])
                          if h in ("rnd", "row") or "rnd" in h or "row" in h), 0)
            for r in payload[1:]:
                m = re.search(r"\((\d+)\)", r[i_sts] if len(r) > i_sts else "")
                if m:
                    counts.append(int(m.group(1)))
                    labels.append(r[i_rnd] if i_rnd < len(r) else r[0])
            if counts:
                heading = cur4_disp or cur3_disp
                break
    return labels, counts, heading


def _round_table_rows(rows):
    """(data rows, rounds, foundation rows, unit) for a round table."""
    normalized = checkbox_round_rows(rows) or rows
    hdr = [h.strip().lower() for h in normalized[0]] if normalized else []
    unit = "rows" if hdr and "row" in hdr[0] else "rnd"
    rounds = foundations = 0
    for r in normalized[1:]:
        label = (r[0] if r else "").strip().lower()
        if label.startswith("foundation"):
            foundations += 1
        elif re.match(r"(?:r|rnd|row)\s*\d+", label):
            rounds += 1
    return len(normalized) - 1, rounds, foundations, unit


def _make_count(title):
    m = re.search(r"make\s+(\d+)", title, re.IGNORECASE)
    if m:
        return int(m.group(1))
    m = re.search(r"\bx\s*(\d+)", title, re.IGNORECASE)
    return int(m.group(1)) if m else 1


def _piece_segments(blocks):
    """Piece sections under the Instructions heading, with table stats.

    A piece is an h3/h4 segment containing a round table, or a
    numbered h3/h4 segment without one (prose-only pieces such as the
    NS-17 flower crown).  Parent intro headings (an h3 immediately
    followed by its h4 children) are not pieces themselves.
    """
    segments, cur, in_instructions = [], None, False
    for kind, payload in blocks:
        if kind == "h2":
            in_instructions = "instruction" in payload.lower()
            if cur is not None:
                segments.append(cur)
                cur = None
            continue
        if not in_instructions:
            continue
        if kind in ("h3", "h4"):
            if cur is not None:
                segments.append(cur)
            cur = {"level": kind, "title": payload, "blocks": []}
        elif cur is not None:
            cur["blocks"].append((kind, payload))
    if cur is not None:
        segments.append(cur)
    pieces = []
    for i, seg in enumerate(segments):
        tables = [pl for k, pl in seg["blocks"] if k == "table"
                  and (is_round_table(pl)
                       or checkbox_round_rows(pl) is not None)]
        nxt = segments[i + 1] if i + 1 < len(segments) else None
        if (not tables and seg["level"] == "h3" and nxt is not None
                and nxt["level"] == "h4"):
            continue
        numbered = (re.match(r"\s*\d+\s*[.)]?\s", seg["title"])
                    or re.match(r"\s*[A-Z]\s*[.)]\s", seg["title"]))
        if not numbered and not tables:
            continue
        rows = rounds = foundations = 0
        unit, ntab = "rnd", 0
        for t in tables:
            r_, ro_, f_, u_ = _round_table_rows(t)
            rows += r_
            rounds += ro_
            foundations += f_
            ntab += 1
            if ntab == 1:
                unit = u_
        pieces.append({"level": seg["level"], "title": seg["title"],
                       "rows": rows, "rounds": rounds,
                       "foundations": foundations, "unit": unit,
                       "tables": ntab})
    return pieces


def _derived_components(blocks, spec):
    """Assembly-map boxes and piece/round totals computed from the master.

    Spec annotations: ``component_notes`` {position: text} appended to
    a box subtitle, ``layer_counts`` {position: layers per make},
    ``extra_components`` boxes with no master section (e.g. pieces
    re-making earlier tables in a second colourway), and optional
    ``expected_pieces`` / ``expected_rounds`` / ``expected_rows``
    totals the computed values must match or the build is refused.
    """
    code = spec.get("code", "?")
    notes = spec.get("component_notes") or {}
    layer_counts = spec.get("layer_counts") or {}
    pieces = _piece_segments(blocks)
    positions = set(range(1, len(pieces) + 1))
    for label, mapping in (("component_notes", notes),
                           ("layer_counts", layer_counts)):
        stale = sorted(set(mapping) - positions)
        if stale:
            raise ValueError(
                f"{code}: spec {label} refers to piece position(s) "
                f"{stale} but the master has {len(pieces)} piece "
                "section(s); the spec is stale")
    boxes = []
    for idx, pc in enumerate(pieces, 1):
        layers = int(layer_counts.get(idx, 1))
        if layers < 1:
            raise ValueError(f"{code}: layer_counts[{idx}] must be >= 1")
        makes = _make_count(pc["title"])
        # "(optional)" qualifies the piece itself; "(contrast optional)"
        # (NS-12) does not, and neither does other prose mentioning it.
        optional = bool(
            re.search(r"\(optional\b", pc["title"], re.IGNORECASE)
            or re.match(r"\s*(\d+\s*[.)]?\s+)?optional\b",
                        pc["title"], re.IGNORECASE))
        count = 0 if optional else makes * layers
        if optional:
            first = "optional"
        elif pc["rows"]:
            first = f'{pc["rows"]} {pc["unit"]}'
            if pc["tables"] > 1:
                first += f' · {pc["tables"]} tables'
            if makes > 1:
                first += f" · make {makes}"
        else:
            first = "prose only"
        lines = [first]
        if idx in notes:
            lines.append(str(notes[idx]))
        boxes.append({"title": pc["title"], "sub": "\n".join(lines),
                      "pieces": count, "optional": optional,
                      "rows": pc["rows"], "rounds": pc["rounds"],
                      "foundations": pc["foundations"], "section": idx})
    for extra in spec.get("extra_components") or []:
        if not isinstance(extra, dict) or not extra.get("title"):
            raise ValueError(f"{code}: extra_components entries need a title")
        count = int(extra.get("pieces", extra.get("count", 1)))
        if count < 0:
            raise ValueError(f"{code}: extra_components pieces must be >= 0")
        optional = bool(extra.get("optional"))
        lines = []
        if count > 1:
            lines.append(f"{count} pieces")
        note = extra.get("sub", extra.get("note", ""))
        if note:
            lines.append(str(note))
        boxes.append({"title": str(extra["title"]), "sub": "\n".join(lines),
                      "pieces": 0 if optional else count,
                      "optional": optional, "rows": None, "rounds": None,
                      "foundations": 0, "section": None})
    required = [pc for pc, b in zip(pieces, boxes, strict=False)
                  if not b["optional"]]
    totals = {
        "pieces": sum(b["pieces"] for b in boxes if not b["optional"]),
        "rounds": sum(pc["rounds"] for pc in required),
        "rows": sum(pc["rows"] for pc in required),
        "foundations": sum(pc["foundations"] for pc in required),
    }
    for key, label in (("expected_pieces", "pieces"),
                       ("expected_rounds", "rounds"),
                       ("expected_rows", "rows")):
        if key in spec and int(spec[key]) != totals[label]:
            raise ValueError(
                f"{code}: spec declares {key}={spec[key]} but the "
                f"master computes {label}={totals[label]}; refusing "
                "to build from a stale spec")
    return boxes, totals


def _authored_components(spec):
    """Fallback: boxes written by hand in the spec (no computed totals)."""
    boxes = []
    for entry in spec.get("components") or []:
        if isinstance(entry, dict):
            title = str(entry.get("title", ""))
            sub = str(entry.get("sub", entry.get("note", "")))
            count = int(entry.get("pieces", entry.get("count", 1)))
            optional = bool(entry.get("optional"))
        else:
            title = str(entry[0])
            sub = str(entry[1]) if len(entry) > 1 else ""
            m = re.search(r"x\s*(\d+)", title + " " + sub, re.IGNORECASE)
            count = int(m.group(1)) if m else 1
            optional = "optional" in (title + " " + sub).lower()
        boxes.append({"title": title, "sub": sub,
                      "pieces": 0 if optional else count,
                      "optional": optional, "rows": None, "rounds": None,
                      "foundations": 0, "section": None})
    return boxes, None


def _prepare_components(blocks, spec):
    """Assembly-map boxes plus computed totals (or authored fallback)."""
    if spec.get("derive_components", True):
        boxes, totals = _derived_components(blocks, spec)
        if boxes:
            return boxes, totals
    return _authored_components(spec)


# ------------------------------------------------------------- postflight
_TEXT_SHOW_OPS = {b"Tj", b"TJ", b"'", b'"'}


def _used_font_names(content_stream):
    """Font resource names actually used to draw text in a content stream.

    ReportLab emits an initial empty text object in the default Helvetica
    on every page; tracking the active font at each text-showing operator
    (instead of every Tf) keeps that unused font out of the used set.
    """
    current = None
    stack = []
    used = set()
    for operands, op in content_stream.operations:
        if op == b"Tf" and operands:
            current = str(operands[0])
        elif op == b"q":
            stack.append(current)
        elif op == b"Q":
            current = stack.pop() if stack else None
        elif op in _TEXT_SHOW_OPS and current:
            used.add(current)
    return used


def _page_font_usage(writer, page):
    """(font dictionary, used resource names) for one page."""
    from pypdf.generic import ContentStream
    page_obj = page.get_object()
    resources = page_obj.get("/Resources")
    if not resources:
        return None, set()
    resources = resources.get_object()
    font_dict = resources.get("/Font")
    if not font_dict:
        return None, set()
    font_dict = font_dict.get_object()
    used = set()
    contents = page.get_contents()
    if contents is not None:
        used |= _used_font_names(ContentStream(contents, writer))
    xobjects = resources.get("/XObject")
    if xobjects:
        xobjects = xobjects.get_object()
        for key in list(xobjects.keys()):
            form = xobjects[key].get_object()
            if form.get("/Subtype") == "/Form":
                used |= _used_font_names(ContentStream(form, writer))
    return font_dict, used


def _strip_unused_fonts(writer, pages):
    """Drop page font resources that never draw text (e.g. /Helvetica).

    ReportLab shares one /Resources (hence one /Font) dictionary across
    pages, so usage is unioned over every page sharing a dictionary
    before anything is deleted.  Deleting per page would strip a font
    that is first used on a later page (the CJK fallback font).
    """
    usage = {}
    for page in pages:
        font_dict, used = _page_font_usage(writer, page)
        if font_dict is None:
            continue
        usage.setdefault(id(font_dict), (font_dict, set()))[1].update(used)
    for font_dict, used in usage.values():
        for key in list(font_dict.keys()):
            if str(key) not in used:
                del font_dict[key]


def _finalize_pdf(data, spec):
    """Set /Lang + metadata and strip unused fonts in a finished PDF."""
    from pypdf import PdfReader, PdfWriter
    from pypdf.generic import NameObject, TextStringObject

    reader = PdfReader(io.BytesIO(data))
    writer = PdfWriter(clone_from=reader)
    writer.root_object[NameObject("/Lang")] = TextStringObject("en-US")
    title = spec.get("title", "Crochet Pattern")
    subtitle = str(spec.get("subtitle", "")).strip()
    metadata = {
        "/Title": spec.get("pdf_title", f"{spec['code']} — {title}"),
        "/Author": spec.get("author", "Novality Crochet Studio"),
        "/Subject": spec.get(
            "subject",
            f"Branded crochet pattern · {spec['code']}"
            + (f" · {subtitle}" if subtitle else "")),
        "/Keywords": spec.get(
            "keywords",
            f"crochet, pattern, amigurumi, {spec['code']}, {title}, Novality Store"),
        "/Creator": spec.get("creator", "Novality Store Premium Pattern Publisher"),
    }
    # Reproducible builds: honour SOURCE_DATE_EPOCH (seconds since the
    # epoch, UTC) for the PDF info dates when the caller provides it.
    epoch_text = os.environ.get("SOURCE_DATE_EPOCH")
    if epoch_text:
        try:
            when = datetime.datetime.fromtimestamp(
                int(epoch_text), datetime.timezone.utc)
            stamp = when.strftime("D:%Y%m%d%H%M%SZ")
            metadata["/CreationDate"] = stamp
            metadata["/ModDate"] = stamp
        except (ValueError, OverflowError, OSError):
            pass
    writer.add_metadata(metadata)
    _strip_unused_fonts(writer, list(writer.pages))
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


def _postflight_pdf(data, spec, expected_pages=None):
    """Assert page count, embedded fonts, language, bookmarks, metadata."""
    import pymupdf

    doc = pymupdf.open(stream=data, filetype="pdf")
    pages = doc.page_count
    if expected_pages is not None and pages != int(expected_pages):
        raise AssertionError(
            f"expected {expected_pages} pages, built {pages}")
    non_embedded = []
    for i in range(pages):
        for font in doc.get_page_fonts(i, full=True):
            if font[1] == "n/a":
                non_embedded.append(f"page {i + 1}: {font[3]}")
    if non_embedded:
        raise AssertionError(
            "non-embedded fonts in finished PDF: " + "; ".join(non_embedded[:5]))
    lang = doc.xref_get_key(-1, "Root/Lang")
    if not lang or lang[0] != "string" or lang[1] != "en-US":
        raise AssertionError(f"document language is {lang}, expected en-US")
    if not doc.get_toc():
        raise AssertionError("no bookmarks in finished PDF")
    meta = doc.metadata or {}
    for key in ("title", "author", "subject", "keywords", "creator"):
        if not str(meta.get(key, "")).strip():
            raise AssertionError(f"metadata {key} is empty")
    for i in range(pages):
        page_text = doc[i].get_text()
        if "not physically tested" not in page_text:
            raise AssertionError(
                f"page {i + 1} is missing the standard footer "
                "('Stitch counts verified · not physically tested')")
        if "\x00" in page_text or "\ufffd" in page_text:
            raise AssertionError(
                f"page {i + 1} contains missing-glyph characters")
    return pages


_DRAFT_NOTE_RE = re.compile(
    r"\b(?:TODO|FIXME|TBD|XXX)\b|<!--|\bdraft\s+note\b", re.IGNORECASE)


def _spec_strings(value):
    """Yield every string inside a spec value (dicts/lists/tuples)."""
    stack = [value]
    while stack:
        item = stack.pop()
        if isinstance(item, str):
            yield item
        elif isinstance(item, dict):
            stack.extend(item.values())
        elif isinstance(item, (list, tuple)):
            stack.extend(item)


def _source_text_problems(src, spec):
    """Fail-build gate: missing glyphs and draft notes in source text.

    Returns a list of human-readable problems (empty when clean).  A
    character is supported only when some registered embedded font
    covers it; otherwise ReportLab would silently draw .notdef.
    """
    problems = []
    texts = [src, *_spec_strings(spec)]
    coverage = _font_coverage()
    unsupported = {}
    for text in texts:
        for ch in text:
            if ch in "\n\t\r":
                continue
            if ord(ch) not in coverage:
                unsupported[ch] = unsupported.get(ch, 0) + 1
    if unsupported:
        desc = ", ".join(f"{ch!r} (U+{ord(ch):04X})"
                         for ch in sorted(unsupported, key=ord))
        problems.append(
            f"unsupported glyph(s) with no covering embedded font: {desc}")
    for text in texts:
        m = _DRAFT_NOTE_RE.search(text)
        if m:
            problems.append(f"draft note marker {m.group()!r} in source text")
            break
    return problems


def check(spec_path, bw=False, strict=False):
    """Validate a spec and run verification without writing a PDF.

    Returns a process exit code: 0 when the applicable gate passes.
    """
    try:
        spec = load_spec(spec_path)
        src = Path(spec["md"]).read_text(encoding="utf-8")
    except Exception as exc:
        print(f"CHECK FAILED: {exc}", file=sys.stderr)
        return 1
    text_problems = _source_text_problems(src, spec)
    if text_problems:
        for problem in text_problems:
            print(f"CHECK FAILED: {problem}", file=sys.stderr)
        return 1
    try:
        _component_boxes, component_totals = _prepare_components(
            parse_md(src), spec)
    except ValueError as exc:
        print(f"CHECK FAILED: {exc}", file=sys.stderr)
        return 1
    report = run_verification(src, spec["code"])
    try:
        ladder_rows = len(main_counts(parse_md(src), spec)[1])
    except Exception:
        ladder_rows = 0
    print(f"{spec['code']}: {spec['title']} "
          f"({'BW' if bw else 'colour'}, source {Path(spec['md']).name})")
    for line in report.lines(ladder_rows=ladder_rows):
        print(f"  - {line}")
    if component_totals is not None:
        print(f"  - computed totals: {component_totals['pieces']} pieces, "
              f"{component_totals['rounds']} rounds "
              "(optional pieces excluded)")
    for problem in report.problems[:10]:
        print(f"  audit mismatch: {problem}")
    for label, instr, stated in report.unparsed[:10]:
        print(f"  unparsed row: {label}: {instr} (stated {stated})")
    ok = report.strict_ok if strict else report.ok
    print(f"check-only ({'strict' if strict else 'standard'}): "
          f"{'PASS' if ok else 'FAIL'}")
    return 0 if ok else 1


# ---------------------------------------------------------------- build
def build(spec_path, bw=False, strict=False, out_override=None):
    spec = load_spec(spec_path)
    P = palette(bw)
    src = Path(spec["md"]).read_text(encoding="utf-8")
    blocks = parse_md(src)
    text_problems = _source_text_problems(src, spec)
    if text_problems:
        raise ValueError("; ".join(text_problems)
                         + " — refusing to build a PDF from this source")
    component_boxes, component_totals = _prepare_components(blocks, spec)
    S = styles(P, bw)
    out = (resolve_repo_path(out_override) if out_override
           else Path(spec["out_bw"] if bw else spec["out"]))

    report = run_verification(src, spec["code"])
    verification_ok = report.ok
    if not verification_ok:
        try:
            ladder_rows = len(main_counts(blocks, spec)[1])
        except Exception:
            ladder_rows = 0
        detail = "; ".join(report.lines(ladder_rows=ladder_rows))
        raise VerificationError(
            f"verification failed for {spec['code']}: {detail}")
    if strict and not report.strict_ok:
        detail = "; ".join(report.lines())
        raise VerificationError(
            f"verification did not pass for {spec['code']}: {detail}")

    def story():
        st = []
        # ---------------- cover
        st.append(Spacer(1, 4))
        hdr = Table([[Paragraph("<b>NOVALITY STORE</b>", ParagraphStyle(
                        "cv", fontName="DS-B", fontSize=12.2, textColor=P["FOREST"] if not bw
                        else HexColor("#000000"))),
                      Paragraph("· Novality Crochet Studio imprint", S["small"]),
                      Paragraph(f"<b>DESIGN CODE {spec['code'].replace('NS-', 'NS ')}</b>",
                                ParagraphStyle("cvr", fontName="DJ-B", fontSize=8.5,
                                               textColor=P["INK"], alignment=2))]],
                    colWidths=[2.0 * inch, CW - 3.9 * inch, 1.9 * inch])
        hdr.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                                 ("BACKGROUND", (0, 0), (-1, -1),
                                  HexColor(P["GREEN_ROW"]) if not bw else HexColor("#FFFFFF")),
                                 ("LEFTPADDING", (0, 0), (-1, -1), 8),
                                 ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                                 ("TOPPADDING", (0, 0), (-1, -1), 5),
                                 ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                                 ("LINEBELOW", (0, 0), (-1, -1), 1.5,
                                  HexColor(P["GOLD"]) if not bw else HexColor("#000000"))]))
        st.append(hdr)
        st.append(Spacer(1, 10))
        from reportlab.platypus import Image as RLImage
        from PIL import Image as PILImage, ImageOps
        hero = resolve_hero_asset(spec["hero"])
        im = PILImage.open(hero).convert("RGB")
        if bw:
            im = ImageOps.autocontrast(im.convert("L"), cutoff=1).convert("RGB")
        if max(im.size) > 1400:
            im.thumbnail((1400, 1400))
        tw, th = CW, 3.45 * inch
        ratio = min(tw / im.width, th / im.height)
        iw, ih = im.width * ratio, im.height * ratio
        # Re-encode as JPEG: embedding the source PNG verbatim stores
        # decoded pixels and made multi-MB PDFs (NS-03 was 3.1 MB).
        hero_image = io.BytesIO()
        im.save(hero_image, format="JPEG", quality=88, optimize=True)
        hero_image.seek(0)
        img = RLImage(hero_image, width=iw, height=ih)
        frame = Table([[img]], colWidths=[CW], rowHeights=[3.55 * inch])
        frame.setStyle(TableStyle([
            ("ALIGN", (0, 0), (-1, -1), "CENTER"), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("BOX", (0, 0), (-1, -1), 1.1, HexColor(P["FOREST"]) if not bw else HexColor("#333333")),
            ("BACKGROUND", (0, 0), (-1, -1), HexColor("#FFFFFF")),
        ]))
        st.append(frame)
        chip = Table([[Paragraph("Illustrative render of the finished design - not a "
                                 "photograph of a sample", S["small"])]],
                     colWidths=[3.4 * inch])
        chip.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, -1), HexColor(P["PAPER"])),
            ("BOX", (0, 0), (-1, -1), 0.7, HexColor(P["GOLD"]) if not bw else HexColor("#333333")),
            ("LEFTPADDING", (0, 0), (-1, -1), 6), ("RIGHTPADDING", (0, 0), (-1, -1), 6),
            ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ]))
        chip.hAlign = "RIGHT"
        st.append(Spacer(1, -0.24 * inch))
        st.append(chip)
        st.append(Spacer(1, 0.34 * inch))
        st.append(Paragraph(md(spec["title"]), ParagraphStyle(
            "t", fontName="DS-B", fontSize=30, leading=33,
            textColor=P["FOREST_DK"] if not bw else HexColor("#000000"))))
        st.append(Paragraph(md(spec["subtitle"]), ParagraphStyle(
            "st", fontName="DJ", fontSize=9.4, leading=12.5, textColor=P["INK"])))
        st.append(Spacer(1, 3))
        st.append(Paragraph(md(spec["tagline"]), ParagraphStyle(
            "tg", fontName="DJ-B", fontSize=7.8, leading=10, textColor=P["GOLD_DK"] if not bw
            else HexColor("#000000"))))
        st.append(Spacer(1, 6))
        badge_label = ("✓ INDEPENDENT CHECKS PASSED" if verification_ok
                       else "REVIEW REQUIRED")
        badge_color = ("#000000" if bw else
                       (P["FOREST"] if verification_ok else P["BERRY"]))
        chips = [Paragraph(f"<b>{md(badge_label)}</b>",
                           ParagraphStyle("bd", fontName="DJ-B", fontSize=7.7,
                                          textColor=HexColor(badge_color)))]
        for c in spec["chips"]:
            chips.append(Paragraph(f"<b>{md(c)}</b>", ParagraphStyle(
                "ch", fontName="DJ-B", fontSize=8, textColor=P["INK"], alignment=TA_CENTER)))
        widths = [pdfmetrics.stringWidth(c.text.replace("<b>", "").replace("</b>", ""),
                                         "DJ-B", 8) + 18 for c in chips]
        tblchips = Table([chips], colWidths=widths)
        tstyle = [("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                  ("LEFTPADDING", (0, 0), (-1, -1), 7), ("RIGHTPADDING", (0, 0), (-1, -1), 7),
                  ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                  ("BOX", (0, 0), (0, 0), 1.3, HexColor(P["FOREST"]) if not bw else HexColor("#000000"))]
        for i in range(len(chips)):
            tstyle.append(("BOX", (i, 0), (i, 0), 1.3 if i == 0 else 0.8,
                           HexColor(P["FOREST"]) if (not bw and i == 0) else HexColor("#333333")))
            tstyle.append(("ROUNDEDCORNERS", (i, 0), (i, 0), 4, 4, 4, 4))
        tblchips.setStyle(TableStyle(tstyle))
        st.append(tblchips)
        st.append(Spacer(1, 8))
        sws = spec.get("swatches", [])
        sw, swcols, cmds = [], [], [("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                                    ("TOPPADDING", (0, 0), (-1, -1), 2),
                                    ("BOTTOMPADDING", (0, 0), (-1, -1), 2)]
        for i, (name, hexv) in enumerate(sws):
            hx = hexv if not bw else ("#000000" if i == 0 else "#FFFFFF")
            sqst = ParagraphStyle(f"sq{i}", parent=S["small"], backColor=HexColor(hx),
                                  borderColor=HexColor("#333333"), borderWidth=0.7,
                                  borderPadding=0, spaceBefore=0, spaceAfter=0, leading=10)
            sw.append(Paragraph("&nbsp;", sqst))
            sw.append(Paragraph(md(name), S["small"]))
            swcols += [14, 1.45 * inch]
            cmds += [("LEFTPADDING", (2 * i, 0), (2 * i, 0), 0),
                     ("RIGHTPADDING", (2 * i, 0), (2 * i, 0), 0),
                     ("LEFTPADDING", (2 * i + 1, 0), (2 * i + 1, 0), 5),
                     ("RIGHTPADDING", (2 * i + 1, 0), (2 * i + 1, 0), 4)]
        sw.append(Paragraph("named original colourway", ParagraphStyle(
            "swr", fontName="DJ", fontSize=6.8, textColor=P["GREY"] if not bw else P["INK"],
            alignment=2)))
        swcols.append(max(CW - sum(swcols), 0.5 * inch))
        swt = Table([sw], colWidths=swcols)
        swt.setStyle(TableStyle(cmds))
        st.append(swt)
        st.append(Spacer(1, 8))
        cards = spec.get("cards", [])
        cdata, cstyle = [], [("VALIGN", (0, 0), (-1, -1), "TOP"),
                             ("GRID", (0, 0), (-1, -1), 0.6,
                              HexColor(P["FOREST"]) if not bw else HexColor("#333333")),
                             ("LEFTPADDING", (0, 0), (-1, -1), 6),
                             ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                             ("TOPPADDING", (0, 0), (-1, -1), 5),
                             ("BOTTOMPADDING", (0, 0), (-1, -1), 5)]
        cdata.append([Paragraph(f"<b>{md(c[0])}</b>", S["cellb"]) for c in cards])
        cstyle.append(("LINEBELOW", (0, 0), (-1, 0), 0.9,
                       HexColor(P["FOREST"]) if not bw else HexColor("#000000")))
        cdata.append([Paragraph("<br/>".join(md(x) for x in c[1]), S["cell"]) for c in cards])
        if cards:
            ct = Table(cdata, colWidths=[CW / len(cards)] * len(cards), rowHeights=[None, 1.05 * inch])
            ct.setStyle(TableStyle(cstyle))
            st.append(ct)
        st.append(Spacer(1, 10))
        st.append(Paragraph(md(spec["cover_note_title"]), ParagraphStyle(
            "cnt", fontName="DJ-B", fontSize=8.6, textColor=P["INK"], alignment=TA_CENTER)))
        st.append(Paragraph(md(spec["cover_note"]), ParagraphStyle(
            "cn", fontName="DJ", fontSize=7.8, leading=10.2, textColor=P["INK"],
            alignment=TA_CENTER)))
        st.append(Spacer(1, 12))
        st.append(rule(P, bw, 1.4))
        st.append(Paragraph("© 2026 Novality Store. All rights reserved. Published under the "
                            "Novality Crochet Studio imprint.",
                            ParagraphStyle("cp", fontName="DJ", fontSize=7.4, textColor=P["INK"],
                                           alignment=TA_CENTER)))
        st.append(Paragraph("Personal &amp; small-batch finished-item licence · Design Code "
                            f"{spec['code']} · Independent checks: "
                            f"{'PASS' if verification_ok else 'REVIEW REQUIRED'}",
                            ParagraphStyle("cp2", fontName="DJ", fontSize=6.8,
                                           textColor=P["GREY"] if not bw else P["INK"],
                                           alignment=TA_CENTER)))
        st.append(Paragraph("Cover artwork is an illustrative render of the written design - "
                            "not a photograph of a sample.",
                            ParagraphStyle("cp3", fontName="DJ", fontSize=6.8,
                                           textColor=P["GREY"] if not bw else P["INK"],
                                           alignment=TA_CENTER)))
        st.append(PageBreak())
        st.append(Paragraph("A GUIDE TO YOUR PATTERN", ParagraphStyle(
            "roadmap-kicker", fontName="DJ-B", fontSize=7.4, leading=10,
            textColor=P["GOLD_DK"] if not bw else HexColor("#222222"),
            spaceAfter=3)))
        st.append(Paragraph("Inside this pattern", ParagraphStyle(
            "roadmap-title", fontName="DS-B", fontSize=24, leading=28,
            textColor=P["FOREST_DK"] if not bw else HexColor("#000000"),
            spaceAfter=3)))
        st.append(Paragraph("Use the page numbers below or your reader’s bookmarks to jump to a section.",
                            ParagraphStyle("roadmap-note", fontName="DJ", fontSize=7.6,
                                           leading=10, textColor=P["GREY"] if not bw
                                           else HexColor("#222222"), spaceAfter=4)))
        st.append(rule(P, bw, 1.4))
        st.append(Spacer(1, 8))
        toc = TableOfContents()
        toc.levelStyles = [
            ParagraphStyle("TOCLevel0", fontName="DJ-B", fontSize=9.1, leading=14,
                           textColor=P["INK"] if not bw else HexColor("#000000"),
                           spaceBefore=3),
            ParagraphStyle("TOCLevel1", fontName="DJ", fontSize=8.1, leading=11.5,
                           leftIndent=16,
                           textColor=P["GREY"] if not bw else HexColor("#222222")),
        ]
        toc.dotsMinLevel = 0
        st.append(toc)
        st.append(PageBreak())
        # ---------------- body sections
        for kind, payload in blocks:
            if kind in ("title", "quote"):
                continue
            if kind == "h2":
                low = payload.lower()
                if low.startswith("terms of use"):
                    st.append(CondPageBreak(2.6 * inch))
                st.append(CondPageBreak(3.2 * inch) if low.startswith(("instructions",)) else
                          CondPageBreak(2.4 * inch))
                st += section_title(payload, S, P, bw)
                continue
            if kind == "h3":
                st.append(CondPageBreak(1.9 * inch))
                st.append(Paragraph(md(payload), S["h3"]))
                continue
            if kind == "h4":
                st.append(Paragraph(md(payload), S["h4"]))
                continue
            if kind == "p":
                st.append(Paragraph(md(payload), S["body"]))
                continue
            if kind == "bullet":
                st.append(Paragraph("•&nbsp; " + md(payload), S["bullet"]))
                continue
            if kind == "num":
                st.append(Paragraph(md(payload), S["bullet"]))
                continue
            if kind == "table":
                st.append(CondPageBreak(1.6 * inch))
                normalized = checkbox_round_rows(payload)
                if normalized is not None:
                    st.append(round_table(normalized, S, P, bw,
                                          widths=[0.42 * inch, CW - 1.82 * inch,
                                                  0.5 * inch, 0.9 * inch]))
                elif is_round_table(payload):
                    rows = [payload[0]] + [r + [""] * (4 - len(r)) if len(r) < 4 else r
                                           for r in payload[1:]]
                    rows = [r[:4] for r in rows]
                    st.append(round_table(rows, S, P, bw,
                                          widths=[0.42 * inch, CW - 1.82 * inch,
                                                  0.5 * inch, 0.9 * inch]))
                else:
                    ncol = max(len(r) for r in payload)
                    rows = [r + [""] * (ncol - len(r)) for r in payload]
                    st.append(plain_table(rows, S, P, bw))
                st.append(Spacer(1, 5))
                continue
        # ---------------- appendices
        labels, counts, heading = main_counts(blocks, spec)
        st.append(CondPageBreak(2 * inch))
        appx = [Spacer(1, 6)]
        appx += section_title("Appendix A - Assembly Map & Count Chart", S, P, bw)
        if component_boxes:
            appx.append(ComponentMap(component_boxes, P, bw))
            appx.append(Spacer(1, 6))
        else:
            appx.append(Paragraph(md("No assembly map is defined for this edition; "
                                     "follow the numbered assembly sequence in the "
                                     "pattern text."), S["cap"]))
            appx.append(Spacer(1, 6))
        appx.append(Paragraph(md(spec.get("assembly_note", "Assembly order follows the numbered "
                                          "sections; face work happens while the head is still "
                                          "open.")), S["cap"]))
        appx.append(Spacer(1, 8))
        zones = tuple(spec.get("zones", ()))
        if counts:
            if not heading:
                raise ValueError(
                    f"{spec['code']}: count chart would be unlabeled — "
                    f"no main-piece heading matched main_section "
                    f"{spec.get('main_section', '')!r}")
            appx.append(CountChart(counts, P, bw, zones=zones,
                                   labels=labels, title=heading))
        else:
            appx.append(Paragraph(md("Count chart omitted: no round table "
                                     "with stated counts was found in this "
                                     "master."), S["cap"]))
        st.append(KeepTogether(appx))
        st.append(PageBreak())
        st += section_title("Appendix B - Count Ladder & Verification Summary", S, P, bw)
        half = math.ceil(len(counts) / 2)
        ladder_data = [[Paragraph("Rnd", S["head"]), Paragraph("Sts", S["head"]),
                        Paragraph("Rnd", S["head"]), Paragraph("Sts", S["head"])]]
        for i in range(half):
            row = []
            for j in (i, i + half):
                if j < len(counts) and j < len(labels):
                    row.extend([Paragraph(md(labels[j]), S["cell"]),
                                Paragraph(str(counts[j]), S["cell"])])
                else:
                    row.extend(["", ""])
            ladder_data.append(row)
        ladder = Table(ladder_data,
                       colWidths=[0.7 * inch, 0.6 * inch, 0.7 * inch, 0.6 * inch],
                       repeatRows=1)
        ladder_style = [("GRID", (0, 0), (-1, -1), 0.4, HexColor(P["RULE"])),
                        ("BACKGROUND", (0, 0), (-1, 0), HexColor(P["FOREST"]) if not bw
                         else HexColor("#FFFFFF")),
                        ("TOPPADDING", (0, 0), (-1, -1), 3),
                        ("BOTTOMPADDING", (0, 0), (-1, -1), 3)]
        if bw:
            ladder_style.append(("LINEBELOW", (0, 0), (-1, 0), 0.8,
                                 HexColor("#333333")))
        for row_index in range(2, len(ladder_data), 2):
            ladder_style.append(("BACKGROUND", (0, row_index), (-1, row_index),
                                 HexColor("#F2F2F2") if bw else HexColor(P["CREAM_ROW"])))
        ladder.setStyle(TableStyle(ladder_style))
        ladder.hAlign = "CENTER"
        st.append(ladder)
        st.append(Spacer(1, 4))
        if heading:
            st.append(Paragraph(md(
                f"Main piece: {heading} — {len(counts)} stated rounds "
                "from the corrected master."), S["cap"]))
            st.append(Spacer(1, 4))
        if component_totals is not None:
            tot_rows = [["Section", "Rounds", "Pieces"]]
            for box in component_boxes:
                tot_rows.append([
                    box["title"],
                    "—" if box.get("rounds") is None else str(box["rounds"]),
                    "optional" if box["optional"] else str(box["pieces"])])
            tot_rows.append([
                "**Total (computed; optional pieces excluded)**",
                f"**{component_totals['rounds']}**",
                f"**{component_totals['pieces']}**"])
            st.append(plain_table(tot_rows, S, P, bw))
            st.append(Spacer(1, 4))
            st.append(Paragraph(md(
                f"Table rows incl. foundations: {component_totals['rows']} "
                f"({component_totals['foundations']} foundation row(s); "
                "rounds exclude them)."), S["cap"]))
            st.append(Spacer(1, 2))
        st.append(Spacer(1, 6))
        verification_summary = " ".join(report.lines(ladder_rows=len(counts)))
        st.append(callout("Verification summary", verification_summary, S, P, bw))
        st.append(Spacer(1, 6))
        stages = report.stages or {}
        ax_rows = [["Check", "What it examines", "Findings"]]
        ax_rows += [[name, description,
                     str(stages[name]) if report.stages is not None else "not run"]
                    for name, description in (
                        ("Domain Isolation", "Pieces keep separate stitch domains"),
                        ("Edge Lineage", "Each round consumes the prior total"),
                        ("Open Boundaries", "Open edges are closed or sewn deliberately"),
                        ("Gauge Bounding", "Hook and gauge band match stated size"),
                    )]
        canonical_cell = (str(report.canonical_findings)
                          if report.canonical_status != "NOT RUN"
                          else report.canonical_status)
        ax_rows.append(["Canonical stitch engine",
                        f"Re-executes every round (status {report.canonical_status})",
                        canonical_cell])
        at = Table([[Paragraph(md(c), S["head"] if i == 0 else S["cell"])
                     for c in r] for i, r in enumerate(ax_rows)],
                   colWidths=[1.3 * inch, CW - 2.1 * inch, 0.8 * inch],
                   repeatRows=1)
        ast = [("GRID", (0, 0), (-1, -1), 0.4, HexColor(P["RULE"])),
               ("BACKGROUND", (0, 0), (-1, 0), HexColor(P["FOREST"]) if not bw
                else HexColor("#FFFFFF")),
               ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]
        if bw:
            ast.append(("LINEBELOW", (0, 0), (-1, 0), 0.8, HexColor("#333333")))
        at.setStyle(TableStyle(ast))
        st.append(CondPageBreak(1.8 * inch))
        st.append(at)
        st.append(Spacer(1, 8))
        st.append(Paragraph(md(spec.get("colophon", "Diagrams, assembly map and verification "
                                                    "appendix computed from the corrected "
                                                    "master at compile time.")), S["cap"]))
        st.append(Spacer(1, 10))
        st.append(rule(P, bw, 1.2))
        st.append(Paragraph("© 2026 Novality Store. All rights reserved. Published under the "
                            "Novality Crochet Studio imprint.",
                            ParagraphStyle("cpl", fontName="DJ", fontSize=7.4,
                                           textColor=P["INK"], alignment=TA_CENTER)))
        return st

    # Resolve the contents page and total-page footer with stable
    # in-memory passes, then finalize + postflight before writing
    # anything (the output file is replaced atomically, only on success).
    import pymupdf
    total = 99
    data = None
    for _attempt in range(6):
        buf = io.BytesIO()
        doc = Doc(buf, spec, P, bw, verification_ok=verification_ok)
        doc.total_pages = total
        doc.multiBuild(story(), maxPasses=5)
        data = buf.getvalue()
        actual = pymupdf.open(stream=data, filetype="pdf").page_count
        if actual == total:
            break
        total = actual
    else:
        raise AssertionError("total page count did not stabilise across passes")
    data = _finalize_pdf(data, spec)
    expected = spec.get("expected_pages_bw" if bw else "expected_pages")
    pages = _postflight_pdf(data, spec, expected_pages=expected)
    out.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(
        prefix=out.name + ".", suffix=".tmp", dir=str(out.parent))
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
        os.chmod(tmp_name, 0o644)
        os.replace(tmp_name, out)
    except BaseException:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise
    print(f"wrote {out} pages: {pages}")
    return pages


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="build_pattern_pdf.py",
        description="Build one Novality pattern PDF from its spec + master.")
    parser.add_argument("spec", help="path to the one-design spec.py")
    parser.add_argument("--bw", action="store_true",
                        help="build the printer-saver (B&W) edition")
    parser.add_argument("--strict", action="store_true",
                        help="refuse to write unless the canonical engine "
                             "also returns VERIFIED_PASS")
    parser.add_argument("--check-only", action="store_true",
                        help="validate the spec and run verification; "
                             "write no PDF")
    parser.add_argument("--out", help="override the output PDF path")
    args = parser.parse_args(argv)
    if args.check_only:
        return check(args.spec, bw=args.bw, strict=args.strict)
    try:
        build(args.spec, bw=args.bw, strict=args.strict, out_override=args.out)
    except VerificationError as exc:
        print(f"REFUSED: {exc}", file=sys.stderr)
        return 2
    except (ValueError, FileNotFoundError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
