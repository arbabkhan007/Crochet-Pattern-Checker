"""Round-15 audit regressions: H4 deps, M1 latency, M2 hardening, M5 pieces."""

from pathlib import Path

from fastapi.testclient import TestClient

from crochet_checker.parser.parser import CrochetParser
from crochet_checker.validation import validate_pattern
from crochet_checker.verification.engine import verify_text
from crochet_checker.web.app import _RateLimiter, _cors_origins, app, rate_limiter
from crochet_checker.web.frontend import frontend_html

ROOT = Path(__file__).resolve().parents[1]
client = TestClient(app)


# --------------------------------------------------------------------- H4


def test_pypdf2_fully_removed_from_dependency_declarations():
    requirements = (ROOT / "requirements.txt").read_text()
    release = (ROOT / "requirements-release-pdf.txt").read_text()
    project = (ROOT / "pyproject.toml").read_text()
    for text in (requirements, project):
        # No PyPDF2 dependency declaration (a comment may still mention it).
        assert not any(line.startswith("PyPDF2") for line in text.splitlines())
    assert "pypdf>=6.0.0" in requirements
    assert "pypdf>=6.0.0" in project
    assert "pypdf>=5.0,<6" not in release
    assert "Pillow>=12.0.0" in release


def test_no_pypdf2_imports_remain_in_source():
    for base in (ROOT / "src", ROOT / "tools"):
        for path in base.rglob("*.py"):
            assert "PyPDF2" not in path.read_text(), path


# --------------------------------------------------------------------- M1


def _repeated_rounds(target_chars: int) -> str:
    parts, i = [], 0
    while sum(len(p) for p in parts) < target_chars:
        i += 1
        parts.append(f"Round {i}: 6 sc in magic ring ({i})\n")
    return "".join(parts)


def test_finding_source_uses_cached_line_index():
    from crochet_checker.validation.validator import _source_line_index

    _source_line_index.cache_clear()
    report = validate_pattern(CrochetParser().parse(_repeated_rounds(6_000)))
    assert report.findings, "synthetic pattern should produce findings"
    info = _source_line_index.cache_info()
    # One index build per source text, reused for every finding (was:
    # a full re-sanitise + rescan per finding -> quadratic).
    assert info.misses == 1
    assert info.hits >= 1
    located = [f for f in report.findings if f.source_line]
    assert located, "findings must still resolve to source lines"
    assert all(f.location for f in located)


# --------------------------------------------------------------------- M2


def test_security_headers_present_on_responses():
    response = client.get("/")
    assert response.status_code == 200
    assert "default-src 'self'" in response.headers["content-security-policy"]
    assert response.headers["x-frame-options"] == "DENY"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["referrer-policy"] == "no-referrer"


def test_cors_is_same_origin_by_default(monkeypatch):
    monkeypatch.delenv("CROCHET_CORS_ORIGINS", raising=False)
    assert _cors_origins() == []
    response = client.get("/", headers={"Origin": "https://evil.example"})
    assert response.headers.get("access-control-allow-origin") != "*"


def test_cors_origins_from_environment(monkeypatch):
    monkeypatch.setenv("CROCHET_CORS_ORIGINS", "https://a.example, https://b.example")
    assert _cors_origins() == ["https://a.example", "https://b.example"]


def test_rate_limiter_sliding_window():
    limiter = _RateLimiter(2)
    assert limiter.allow("1.2.3.4", 100.0)
    assert limiter.allow("1.2.3.4", 101.0)
    assert not limiter.allow("1.2.3.4", 102.0)
    assert limiter.allow("5.6.7.8", 102.0)
    assert limiter.allow("1.2.3.4", 161.0)  # window expired


def test_rate_limiter_evicts_stale_keys():
    limiter = _RateLimiter(5)
    for i in range(10001):
        assert limiter.allow(f"ip-{i}", 0.0)
    assert limiter.allow("fresh", 1000.0)
    # Keys whose last hit is outside the window were evicted (Round-17
    # audit: the per-IP dict otherwise grows without bound).
    assert len(limiter._hits) < 100
    assert limiter.allow("fresh", 1001.0)


def test_rate_limit_middleware_returns_429(monkeypatch):
    limiter = rate_limiter
    monkeypatch.setattr(limiter, "limit", 2)
    monkeypatch.setattr(limiter, "_hits", {})
    payload = {"pattern_text": "Round 1: 6 sc in magic ring (6)"}
    assert client.post("/api/check", json=payload).status_code == 200
    assert client.post("/api/check", json=payload).status_code == 200
    blocked = client.post("/api/check", json=payload)
    assert blocked.status_code == 429
    assert blocked.headers["retry-after"] == "60"


# --------------------------------------------------------------------- M5


MULTI_PIECE = """\
PIECE: Head
Round 1: 6 sc in magic ring (6)
Round 2: inc in each st around (12)
PIECE: Body
Round 1: 4 sc in magic ring (4)
Round 2: inc in each st around (8)
"""


def test_piece_colon_headings_split_main_parser_pieces():
    parsed = CrochetParser().parse(MULTI_PIECE)
    assert [p.name for p in parsed.pieces] == ["Head", "Body"]
    assert [len(p.rounds) for p in parsed.pieces] == [2, 2]


def test_piece_colon_headings_verify_in_canonical_engine():
    trace = verify_text(MULTI_PIECE, pid="round15-m5")
    assert trace.status == "VERIFIED_PASS", trace.findings
    assert trace.ending_count == 8


def test_piece_colon_heading_accepted_by_canonical_dsl_parser():
    from crochet_checker.verification.parser import parse_pattern

    pattern = parse_pattern("PIECE: HEAD\nR1 end=6: mr 6\nPIECE: BODY\nR1 end=4: mr 4\n")
    assert len(pattern.rounds) == 2


# ------------------------------------------------------- frontend audit lows


def test_frontend_form_fields_are_labelled():
    html = frontend_html()
    for field in ("pattern", "convIn", "convDir", "gSt", "gRows", "gSts",
                  "gRows4", "ySt", "yStitch", "hWeight"):
        assert f'for="{field}"' in html, field


def test_frontend_clears_stale_results_on_empty_check():
    html = frontend_html()
    # Empty input must clear the previous verdict instead of leaving it
    # displayed next to the alert (audit low).
    assert "if(!t.trim()){out.innerHTML='';return alert" in html


def test_frontend_no_longer_claims_3d_simulation():
    html = frontend_html()
    assert "3D simulate" not in html
    assert "Estimate shape from counts" in html
