"""Phase 2 shared-builder tests (docs/kit/build_pattern_pdf.py).

The builder is exercised through its CLI in a subprocess so the stub
checker tree (injected via CROCHET_CHECKER_SRC) cannot leak into the
test process.  The stub canonical engine passes unless the markdown
contains the marker BAD, which lets the standard/strict gate split be
tested without depending on any real pattern.
"""

import os
import subprocess
import sys
from pathlib import Path

import pytest

pytest.importorskip("reportlab")
pytest.importorskip("PIL")
pytest.importorskip("pymupdf")
pytest.importorskip("pypdf")

REPO = Path(__file__).resolve().parents[1]
BUILDER = REPO / "docs" / "kit" / "build_pattern_pdf.py"

GOOD_MD = """# Tiny Test Gecko

## Materials
| Item | Detail |
|---|---|
| Yarn | DK cotton |

## Instructions
### 1. Body
| Rnd | Instructions | Sts | Note |
|---|---|---|---|
| R1 | 6 sc in MR | (6) | |
| R2 | inc in each st around | (12) | |
| R3 | sc in each st around | (12) | |

## Finishing
Sew the tail on last.
"""


def _write_stub_checker(root: Path) -> Path:
    pkg = root / "stub" / "crochet_checker"
    (pkg / "verification").mkdir(parents=True, exist_ok=True)
    (pkg / "__init__.py").write_text("")
    (pkg / "verification" / "__init__.py").write_text("")
    (pkg / "verification" / "stages.py").write_text(
        "def domain_isolation(t): return []\n"
        "def edge_lineage(t): return []\n"
        "def open_boundary(t): return []\n"
        "def gauge_band(t): return []\n"
    )
    (pkg / "verification" / "engine.py").write_text(
        "from types import SimpleNamespace\n"
        "def verify_text(text, pid='pattern'):\n"
        "    if 'BAD' in text:\n"
        "        return SimpleNamespace(\n"
        "            status='VERIFIED_FAIL',\n"
        "            findings=[SimpleNamespace(rule_id='A1', message='bad')])\n"
        "    return SimpleNamespace(status='VERIFIED_PASS', findings=[])\n"
    )
    return root / "stub"


def _write_case(tmp_path: Path, md_text=GOOD_MD, *, code="NS-99",
                folder=None, extra_spec=None, minimal=False):
    from PIL import Image

    case = tmp_path / folder if folder else tmp_path
    case.mkdir(parents=True, exist_ok=True)
    (case / "tiny.md").write_text(md_text, encoding="utf-8")
    Image.new("RGB", (32, 32), (120, 160, 120)).save(case / "hero.png")
    if minimal:
        spec_body = (
            "SPEC = {\n"
            f'    "code": "{code}",\n'
            '    "md": __import__("pathlib").Path(__file__).with_name("tiny.md"),\n'
            '    "hero": __import__("pathlib").Path(__file__).with_name("hero.png"),\n'
            '    "out": __import__("pathlib").Path(__file__).with_name("tiny_out.pdf"),\n'
            '    "out_bw": __import__("pathlib").Path(__file__).with_name("tiny_out_bw.pdf"),\n'
            "}\n"
        )
    else:
        spec_body = (
            "from pathlib import Path\n"
            "ROOT = Path(__file__).resolve().parent\n"
            "SPEC = {\n"
            f'    "code": "{code}",\n'
            '    "title": "Tiny Test Gecko",\n'
            '    "subtitle": "A two-round test gecko",\n'
            '    "tagline": "CROCHET PATTERN \\u00b7 US TERMS",\n'
            '    "md": str(ROOT / "tiny.md"),\n'
            '    "hero": str(ROOT / "hero.png"),\n'
            '    "out": str(ROOT / "tiny_out.pdf"),\n'
            '    "out_bw": str(ROOT / "tiny_out_bw.pdf"),\n'
            '    "chips": ["TEST"],\n'
            '    "swatches": [("GREEN", "#7AA87A")],\n'
            '    "cards": [("WHAT YOU GET", ["One tiny gecko"])],\n'
            '    "cover_note_title": "Tiny",\n'
            '    "cover_note": "A smoke-test pattern.",\n'
            '    "components": [("1 Body", "3 rnd")],\n'
            '    "assembly_note": "Sew tail last.",\n'
            '    "main_section": "1. body",\n'
            '    "zones": (),\n'
            "}\n"
        )
    if extra_spec:
        spec_body = extra_spec
    spec_path = case / "spec.py"
    spec_path.write_text(spec_body, encoding="utf-8")
    return spec_path, case / "tiny_out.pdf"


def _run(tmp_path, spec_path, *args, extra_env=None):
    stub = _write_stub_checker(tmp_path)
    env = dict(os.environ)
    env["CROCHET_CHECKER_SRC"] = str(stub)
    env["PYTHONPATH"] = str(stub)
    if extra_env:
        env.update(extra_env)
    return subprocess.run(
        [sys.executable, str(BUILDER), str(spec_path), *args],
        capture_output=True, text=True, cwd=str(tmp_path), env=env,
        timeout=600,
    )


def test_check_only_passes_good_spec_and_writes_nothing(tmp_path):
    spec, out = _write_case(tmp_path)
    result = _run(tmp_path, spec, "--check-only")
    assert result.returncode == 0, result.stderr
    assert "Canonical stitch engine: VERIFIED_PASS" in result.stdout
    assert "check-only (standard): PASS" in result.stdout
    assert not out.exists()


def test_minimal_spec_gets_defaults_and_derived_title(tmp_path):
    spec, _out = _write_case(tmp_path, minimal=True)
    result = _run(tmp_path, spec, "--check-only")
    assert result.returncode == 0, result.stderr
    assert "NS-99: Tiny Test Gecko" in result.stdout


def test_canonical_failure_fails_strict_but_not_standard_check(tmp_path):
    spec, _out = _write_case(tmp_path, GOOD_MD.replace("Finishing", "Finishing BAD"))
    strict = _run(tmp_path, spec, "--check-only", "--strict")
    assert strict.returncode == 1
    assert "Canonical stitch engine: VERIFIED_FAIL" in strict.stdout
    standard = _run(tmp_path, spec, "--check-only")
    assert standard.returncode == 0, standard.stderr
    assert "check-only (standard): PASS" in standard.stdout


def test_strict_build_refuses_and_writes_nothing(tmp_path):
    spec, out = _write_case(tmp_path, GOOD_MD.replace("Finishing", "Finishing BAD"))
    result = _run(tmp_path, spec, "--strict")
    assert result.returncode == 2
    assert "REFUSED" in result.stderr
    assert not out.exists()


def test_build_produces_postflight_clean_pdf(tmp_path):
    import pymupdf

    spec, out = _write_case(tmp_path)
    result = _run(tmp_path, spec, "--strict")
    assert result.returncode == 0, result.stderr
    assert out.is_file()
    doc = pymupdf.open(str(out))
    assert doc.page_count >= 3
    assert doc.xref_get_key(-1, "Root/Lang") == ("string", "en-US")
    meta = doc.metadata
    for key in ("title", "author", "subject", "keywords", "creator"):
        assert str(meta.get(key, "")).strip(), key
    assert doc.get_toc(), "expected bookmarks"
    for i in range(doc.page_count):
        for font in doc.get_page_fonts(i, full=True):
            assert font[1] != "n/a", f"non-embedded font {font[3]} on page {i + 1}"
    all_text = "\n".join(doc[i].get_text() for i in range(doc.page_count))
    assert "INDEPENDENT CHECKS PASSED" in all_text
    assert f"Page {doc.page_count} of {doc.page_count}" in all_text


def test_bw_build(tmp_path):
    import pymupdf

    spec, out = _write_case(tmp_path)
    result = _run(tmp_path, spec, "--bw")
    assert result.returncode == 0, result.stderr
    bw_out = out.with_name("tiny_out_bw.pdf")
    assert bw_out.is_file()
    doc = pymupdf.open(str(bw_out))
    assert doc.page_count >= 3
    assert doc.xref_get_key(-1, "Root/Lang") == ("string", "en-US")


CHECKBOX_MD = """# Tiny Test Gecko

## Materials
| Item | Detail |
|---|---|
| Yarn | DK cotton |

## Instructions
### 1. Body
| [ ] | Rnd | US Terms | UK Terms | Sts | Note |
|---|---|---|---|---|---|
| [ ] | R1 | 6 sc in MR | 6 sc in MR | (6) | |
| [ ] | R2 | inc in each st around | inc in each st around | (12) | |
| [ ] | R3 | sc in each st around | sc in each st around | (12) | |

## Finishing
Sew the tail on last.
"""


def test_checkbox_round_tables_build_and_count(tmp_path):
    # NS-14-style six-column checkbox tables must not crash the builder
    # (empty count chart) and must feed the ladder/chart counts.
    import pymupdf

    spec, out = _write_case(tmp_path, CHECKBOX_MD)
    checked = _run(tmp_path, spec, "--check-only")
    assert checked.returncode == 0, checked.stderr
    assert "(3 ladder rows" in checked.stdout
    result = _run(tmp_path, spec)
    assert result.returncode == 0, result.stderr
    doc = pymupdf.open(str(out))
    text = "\n".join(doc[i].get_text() for i in range(doc.page_count))
    assert "inc in each st around" in text


def test_source_date_epoch_sets_pdf_dates(tmp_path):
    import pymupdf

    spec, out = _write_case(tmp_path)
    result = _run(tmp_path, spec, extra_env={"SOURCE_DATE_EPOCH": "1700000000"})
    assert result.returncode == 0, result.stderr
    doc = pymupdf.open(str(out))
    assert doc.metadata["creationDate"].startswith("D:20231114221320")
    assert doc.metadata["modDate"].startswith("D:20231114221320")


def test_code_folder_mismatch_is_rejected(tmp_path):
    spec, _out = _write_case(tmp_path, code="NS-01", folder="ns99")
    result = _run(tmp_path, spec, "--check-only")
    assert result.returncode == 1
    assert "does not match" in result.stderr


def test_multiple_designs_in_one_spec_is_rejected(tmp_path):
    spec, _out = _write_case(
        tmp_path,
        extra_spec='SPEC = {"code": "NS-99", "designs": [{"code": "NS-99"}]}\n',
    )
    result = _run(tmp_path, spec, "--check-only")
    assert result.returncode == 1
    assert "one design per" in result.stderr


def test_missing_markdown_is_rejected(tmp_path):
    spec, _out = _write_case(tmp_path)
    text = spec.read_text(encoding="utf-8").replace("tiny.md", "nope.md")
    spec.write_text(text, encoding="utf-8")
    result = _run(tmp_path, spec, "--check-only")
    assert result.returncode == 1
    assert "Markdown source not found" in result.stderr


def test_standard_build_refuses_when_audit_fails(tmp_path):
    # A wrong stated count fails the independent audit; the build must
    # refuse (both modes), not ship a REVIEW REQUIRED PDF.
    bad_md = GOOD_MD.replace(
        "| R3 | sc in each st around | (12) | |",
        "| R3 | sc in each st around | (13) | |")
    assert bad_md != GOOD_MD
    spec, out = _write_case(tmp_path, bad_md)
    result = _run(tmp_path, spec)
    assert result.returncode == 2
    assert "REFUSED" in result.stderr
    assert "verification failed" in result.stderr
    assert not out.exists()


def test_every_page_carries_the_standard_footer(tmp_path):
    import pymupdf

    spec, out = _write_case(tmp_path)
    result = _run(tmp_path, spec)
    assert result.returncode == 0, result.stderr
    doc = pymupdf.open(str(out))
    for i in range(doc.page_count):
        text = doc[i].get_text()
        assert "Stitch counts verified" in text, f"page {i + 1}"
        assert "not physically tested" in text, f"page {i + 1}"
        assert f"Page {i + 1} of {doc.page_count}" in text, f"page {i + 1}"


def _builder_module():
    import importlib.util

    path = REPO / "docs" / "kit" / "build_store_pdf.py"
    spec = importlib.util.spec_from_file_location("builder_for_tests", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_glyph_gate_flags_characters_no_font_covers():
    builder = _builder_module()
    problems = builder._source_text_problems("bad " + chr(0x13000) + " char", {})
    assert any("unsupported glyph" in p for p in problems)
    assert builder._source_text_problems("clean · — ✓ text", {}) == []


def test_glyph_gate_flags_draft_notes():
    builder = _builder_module()
    problems = builder._source_text_problems("TODO: polish wording", {})
    assert any("draft note" in p for p in problems)


def test_cjk_text_is_not_lost_as_missing_glyph(tmp_path):
    # NS-17 carries 羊; with a CJK fallback font installed it must
    # extract intact, and without one the build must refuse cleanly —
    # never ship a PDF with the character dropped to .notdef.
    import pymupdf

    md = GOOD_MD.replace("Sew the tail on last.",
                         "The source term 羊 (yang) is broader than one label.")
    spec, out = _write_case(tmp_path, md)
    result = _run(tmp_path, spec)
    if result.returncode == 0:
        doc = pymupdf.open(str(out))
        text = "\n".join(doc[i].get_text() for i in range(doc.page_count))
        assert "羊" in text
        assert "\x00" not in text
    else:
        assert not out.exists()
        assert "unsupported glyph" in result.stderr


def test_draft_note_refuses_build_and_check(tmp_path):
    md = GOOD_MD.replace("Sew the tail on last.", "TODO polish the tail wording.")
    spec, out = _write_case(tmp_path, md)
    built = _run(tmp_path, spec)
    assert built.returncode == 1
    assert "draft note" in built.stderr
    assert not out.exists()
    checked = _run(tmp_path, spec, "--check-only")
    assert checked.returncode == 1
    assert "draft note" in checked.stderr


NS17_SPEC = REPO / "docs" / "ns17" / "spec.py"
NS03_SPEC = REPO / "docs" / "ns03" / "spec.py"


def test_ns17_totals_are_computed_from_the_master():
    if not (REPO / "docs" / "ns17" / "NS17_corrected.md").is_file():
        pytest.skip("corrected master is private content, absent here")
    # Work-order expectation: 28 physical pieces for both animals with
    # the optional flower crown excluded (goat and lamb each re-make
    # the shared muzzle/ears/arms/legs tables).
    builder = _builder_module()
    spec = builder.load_spec(str(NS17_SPEC))
    blocks = builder.parse_md(Path(spec["md"]).read_text(encoding="utf-8"))
    boxes, totals = builder._prepare_components(blocks, spec)
    assert totals["pieces"] == 28
    assert totals["rounds"] == 152
    assert totals["rows"] == 154
    assert totals["foundations"] == 2
    by_title = {b["title"]: b for b in boxes}
    crown = by_title["10. Optional crochet flower crown"]
    assert crown["optional"] is True and crown["pieces"] == 0
    ears = by_title["4. Layered ears — make 2 complete ears"]
    assert ears["pieces"] == 4  # 2 layers x make 2
    assert ears["rows"] == 10


def test_ns03_totals_match_the_cover_claims():
    if not (REPO / "docs" / "ns03" / "NS03_corrected.md").is_file():
        pytest.skip("corrected master is private content, absent here")
    builder = _builder_module()
    spec = builder.load_spec(str(NS03_SPEC))
    blocks = builder.parse_md(Path(spec["md"]).read_text(encoding="utf-8"))
    boxes, totals = builder._prepare_components(blocks, spec)
    assert totals["pieces"] == 12
    assert totals["rounds"] == 52
    titles = [b["title"] for b in boxes]
    assert "1. Head, body & tail - one piece, main pink" in titles


def test_stale_spec_annotations_fail_the_build(tmp_path):
    if not (REPO / "docs" / "ns17" / "NS17_corrected.md").is_file():
        pytest.skip("corrected master is private content, absent here")
    builder = _builder_module()
    spec = builder.load_spec(str(NS17_SPEC))
    blocks = builder.parse_md(Path(spec["md"]).read_text(encoding="utf-8"))
    stale = dict(spec, component_notes={99: "no such piece"})
    try:
        builder._prepare_components(blocks, stale)
    except ValueError as exc:
        assert "component_notes" in str(exc)
    else:
        raise AssertionError("stale component_notes were accepted")
    wrong_total = dict(spec, expected_pieces=27)
    try:
        builder._prepare_components(blocks, wrong_total)
    except ValueError as exc:
        assert "expected_pieces" in str(exc)
    else:
        raise AssertionError("wrong expected_pieces was accepted")


def test_component_map_title_wrap_never_clips_silently():
    builder = _builder_module()
    cmap = builder.ComponentMap([("1. Head, body & tail - one piece, main pink",
                                  "36 rnd")], builder.palette(False), False)
    lines, _size = cmap._title_lines(cmap.boxes[0][0], 88)
    assert 1 <= len(lines) <= 2
    try:
        cmap._title_lines("word " * 40, 88)
    except ValueError as exc:
        assert "does not fit" in str(exc)
    else:
        raise AssertionError("over-long title was not refused")


def test_appendix_chart_and_totals_are_labelled(tmp_path):
    import pymupdf

    spec, out = _write_case(tmp_path)
    result = _run(tmp_path, spec)
    assert result.returncode == 0, result.stderr
    doc = pymupdf.open(str(out))
    text = "\n".join(doc[i].get_text() for i in range(doc.page_count))
    appendix = " ".join(text[text.index("Appendix A"):].split())
    assert "1. Body" in appendix           # chart/ladder piece title
    assert "Main piece: 1. Body" in appendix
    assert "Total (computed; optional pieces excluded)" in appendix
    assert "Stated stitch count per round" in appendix


def _make_zip_module():
    import importlib.util

    path = REPO / "docs" / "kit" / "make_zip.py"
    spec = importlib.util.spec_from_file_location("make_zip_for_tests", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_zip_parity_accepts_a_matching_pair(tmp_path):
    make_zip = _make_zip_module()
    spec, out = _write_case(tmp_path)
    colour = _run(tmp_path, spec)
    assert colour.returncode == 0, colour.stderr
    bw = _run(tmp_path, spec, "--bw")
    assert bw.returncode == 0, bw.stderr
    assert make_zip.assert_pair_parity(
        out, out.with_name("tiny_out_bw.pdf")) is True


def test_zip_parity_rejects_a_drifted_pair(tmp_path):
    make_zip = _make_zip_module()
    spec, out = _write_case(tmp_path)
    colour = _run(tmp_path, spec)
    assert colour.returncode == 0, colour.stderr
    drifted = GOOD_MD.replace("Sew the tail on last.",
                              "Sew the tail on last, very firmly indeed.")
    # Build the drifted BW edition from a second case directory.
    case2 = tmp_path / "drifted"
    case2.mkdir()
    spec2, out2 = _write_case(case2, drifted)
    bw = _run(case2, spec2, "--bw")
    assert bw.returncode == 0, bw.stderr
    with pytest.raises(SystemExit, match="colour/BW text differs"):
        make_zip.assert_pair_parity(out, out2.with_name("tiny_out_bw.pdf"))


def test_ns17_map_subtitles_fit_their_boxes():
    if not (REPO / "docs" / "ns17" / "NS17_corrected.md").is_file():
        pytest.skip("corrected master is private content, absent here")
    # Regression (seen in renders): long component notes drew straight
    # through the box edge.  Every NS-17 subtitle must wrap to at most
    # three lines at the five-column box width.
    builder = _builder_module()
    spec = builder.load_spec(str(NS17_SPEC))
    blocks = builder.parse_md(Path(spec["md"]).read_text(encoding="utf-8"))
    boxes, _totals = builder._prepare_components(blocks, spec)
    box_w = (builder.CW - 4 * 6) / 5
    for box in boxes:
        lines = []
        for ln in box["sub"].split("\n"):
            if ln:
                lines.extend(builder._wrap_text(ln, "DJ", 6.4, box_w - 8))
        assert len(lines) <= 3, (box["title"], lines)
