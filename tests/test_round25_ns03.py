"""Round 25 (NS-03 follow-up): invdec consumption, bullet/numbered and
PDF-table round lines, and extracted-PDF piece separation.

Synthetic fixtures only — no paid pattern content. Both engines must
agree: correct forms pass with nothing uncounted; wrong counts fail both.
"""

from __future__ import annotations

from crochet_checker.validation import validate_pattern
from crochet_checker.verification.engine import verify_text


def _messages(report):
    return [str(getattr(f, "message", f)) for f in report.errors]


def assert_both_pass(text):
    report = validate_pattern(text)
    assert report.overall_status == "PASS", (
        f"validate_pattern not PASS: {text!r} -> {report.overall_status} {_messages(report)}"
    )
    assert report.warnings == [], f"unexpected warnings: {report.warnings}"
    assert report.not_checked == [], f"validate_pattern not_checked: {report.not_checked}"
    trace = verify_text(text)
    assert trace.status == "VERIFIED_PASS", f"verify_text failed: {text!r} -> {trace.status}"


def assert_both_fail(text):
    report = validate_pattern(text)
    assert not report.is_valid, f"validate_pattern passed: {text!r} -> {_messages(report)}"
    trace = verify_text(text)
    assert trace.status != "VERIFIED_PASS", f"verify_text passed: {text!r} -> {trace.status}"


START36 = (
    "Round 1: 6 sc into magic ring (6)\n"
    "Round 2: inc in each st around (12)\n"
    "Round 3: (sc, inc) x 6 (18)\n"
    "Round 4: (2 sc, inc) x 6 (24)\n"
    "Round 5: (3 sc, inc) x 6 (30)\n"
    "Round 6: (4 sc, inc) x 6 (36)\n"
)

TABLE3 = [
    "R1 | 6 sc in MR | (6) | start",
    "R2 | inc in each st around | (12) | -",
    "R3 | [sc, inc] x 6 | (18) | -",
]


# --- Item 12: invdec consumes 2 stitches ------------------------------------

def test_invdec_bracket_repeat_passes_without_warning():
    assert_both_pass(START36 + "Round 7: [4 sc, invdec] x 6 (30)\n")


def test_invdec_bracket_wrong_count_fails_both():
    assert_both_fail(START36 + "Round 7: [4 sc, invdec] x 6 (36)\n")


# --- Item 13/15: bullet/numbered lines and extracted rnd tables -------------

def test_bullet_pipe_table_passes_both():
    assert_both_pass("\n".join("• " + line for line in TABLE3) + "\n")


def test_numbered_pipe_table_passes_both():
    lines = [f"{i}) {line}" for i, line in enumerate(TABLE3, 1)]
    assert_both_pass("\n".join(lines) + "\n")


def test_pipe_table_wrong_count_fails_both():
    lines = list(TABLE3)
    lines[2] = "R3 | [sc, inc] x 6 | (17) | -"
    assert_both_fail("\n".join(lines) + "\n")


def test_nopipe_table_passes_both():
    text = (
        "R1 6 sc in MR (6) start\n"
        "R2 inc in each st around (12) -\n"
        "R3 [sc, inc] x 6 (18) -\n"
    )
    assert_both_pass(text)


def test_nopipe_table_wrong_count_fails_both():
    text = (
        "R1 6 sc in MR (6) start\n"
        "R2 inc in each st around (12) -\n"
        "R3 [sc, inc] x 6 (17) -\n"
    )
    assert_both_fail(text)


def test_spaced_bullet_and_numbered_rounds_pass_both():
    rounds = [
        "Round 1: 6 sc into magic ring (6)",
        "Round 2: inc x 6 (12)",
        "Round 3: (sc, inc) x 6 (18)",
    ]
    assert_both_pass("\n".join("• " + line for line in rounds) + "\n")
    assert_both_pass(
        "\n".join(f"{i}) {line}" for i, line in enumerate(rounds, 1)) + "\n"
    )


# --- Item 14: extracted-PDF text — pieces separate, prose ignored -----------

EXTRACTED_LIKE = """\
NS-03 · SYNTHETIC AXOLOTL
Safety first: lock the plastic-eye washers firmly and check each eye by hand.
Gauge: 36 x 4.5 mm / pi = 51.6 mm across.
Round 1: 6 sc into magic ring (6)
Round 2: inc x 6 (12)
Round 3: (sc, inc) x 6 (18)
FO, cinch closed with a long tail; sew each seam twice and weave in ends.
Novality Store | Design Code NS-03 | Page 2 of 9
Round 1: 6 sc into magic ring (6)
Round 2: inc x 6 (12)
FO with a long tail.
*Work 5 dc in the next marked anchor, then sl st in the next marked
anchor. Repeat from * 4 more times.
Join the Y seam: sew the arm seam and foot seam separately.
"""


def test_extracted_like_pieces_separate_and_prose_ignored():
    # Without the surface-work fin prose (which works into marked anchors,
    # not the round working set, so no round counter can verify it), the
    # extracted-like text passes both engines: pieces restart cleanly
    # after fasten-off and prose/page furniture raises no findings.
    no_fin = EXTRACTED_LIKE.replace(
        "*Work 5 dc in the next marked anchor, then sl st in the next marked\n"
        "anchor. Repeat from * 4 more times.\n",
        "",
    )
    assert_both_pass(no_fin)


def test_extracted_fin_prose_raises_no_false_errors():
    # The wrapped fin prose used to produce seam/star/fractional ERRORs.
    # Surface work into marked anchors stays honestly uncounted
    # (NEEDS_REVIEW), never a false ERROR.
    report = validate_pattern(EXTRACTED_LIKE)
    assert report.overall_status != "ERROR", _messages(report)
    joined = " ".join(_messages(report))
    assert "no opening star" not in joined
    assert "closed magic ring" not in joined
    assert "fractional repeat" not in joined


def test_extracted_like_wrong_count_still_fails_both():
    assert_both_fail(EXTRACTED_LIKE.replace("(sc, inc) x 6 (18)", "(sc, inc) x 6 (17)"))


# --- Item 14 (PDF path): glued layout prose -> NEEDS_REVIEW, not false FAIL ---

def _glued_prose_text() -> str:
    rounds = "\n".join(
        f"Round {n}: 6 sc in MR ({6 + 6 * (n - 1)})" for n in range(1, 13)
    )
    return (
        "PRINT NOTES\n"
        "Some cover prose about pages and tables sized for home printers.\n"
        + rounds
        + "\n"
    )


def _fake_findings(piece: str, count: int):
    from types import SimpleNamespace

    return [SimpleNamespace(source_location=f"{piece}/R1:op{i}") for i in range(count)]


def test_glued_extraction_is_needs_review_not_false_fail(monkeypatch):
    from crochet_checker.pdf import extraction as extraction_module
    from crochet_checker.pdf.extraction import ExtractionResult, verify_pdf

    class FakeTrace:
        status = "VERIFIED_FAIL"
        findings = _fake_findings("PRINT_NOTES", 200)

        def to_dict(self):
            return {"status": self.status, "findings": len(self.findings)}

    monkeypatch.setattr(
        extraction_module,
        "extract_text",
        lambda data: ExtractionResult(
            status="success", text=_glued_prose_text(), page_count=1
        ),
    )
    monkeypatch.setattr(extraction_module, "verify_text", lambda text, pid=None: FakeTrace())
    result = verify_pdf(b"%PDF-fake")
    assert result.engine_status == "NEEDS_REVIEW"
    assert "layout prose" in result.note
    assert result.engine == {"status": "VERIFIED_FAIL", "findings": 200}


def test_legit_cascade_stays_verified_fail(monkeypatch):
    from crochet_checker.pdf import extraction as extraction_module
    from crochet_checker.pdf.extraction import ExtractionResult, verify_pdf

    class FakeTrace:
        status = "VERIFIED_FAIL"
        # 120 findings over 12 round headers = 10 per header: a real
        # cascading count failure, not glued prose (needs >= 15).
        findings = _fake_findings("PRINT_NOTES", 120)

        def to_dict(self):
            return {"status": self.status, "findings": len(self.findings)}

    monkeypatch.setattr(
        extraction_module,
        "extract_text",
        lambda data: ExtractionResult(
            status="success", text=_glued_prose_text(), page_count=1
        ),
    )
    monkeypatch.setattr(extraction_module, "verify_text", lambda text, pid=None: FakeTrace())
    result = verify_pdf(b"%PDF-fake")
    assert result.engine_status == "VERIFIED_FAIL"
