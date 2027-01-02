"""Phase 1 item 4: PDF-extracted pieces must be read separately.

Shop PDFs extract as plain text: numbered section headings such as
"Instructions 3 - Gills (Fuzzy Dark Pink, Make 6)", R-table rows, page
headers/footers and prose. The parser must keep such pieces separate so
a following piece's rounds (and the prose after them) are not glued
into the previous piece; text that still cannot be segmented must be
reported NEEDS_REVIEW by ``verify_pdf``, never as a false ERROR.
"""

from crochet_checker.parser.parser import CrochetParser, detect_pattern_pieces
from crochet_checker.verification.engine import verify_text

EXTRACTED_STYLE = """\
Instructions 2 - Arms & Feet (Main Pink)
Arms (make 2)
Rnd Instruction (US terms) Sts Note
R1 6 sc in MR (6) -
R2 sc in each st around (6) -
Feet (make 2)
Rnd Instruction (US terms) Sts Note
R1 6 sc in MR (6) -
R2 [sc, inc] x 3 (9) -
R3 sc in each st around (9) -
Instructions 3 - Gills (Fuzzy Dark Pink, Make 6)
Rnd Instruction (US terms) Sts Note
R1 6 sc in MR (6) -
R2 inc in each st around (12) -
Instructions 4 - Tail Fin (Smooth Dark Pink)
With smooth dark pink yarn, join with a sl st at the tip end-closure corner.
"""


def test_instructions_numbered_headings_are_piece_boundaries():
    pieces = detect_pattern_pieces(EXTRACTED_STYLE)
    by_name = {p["name"]: p for p in pieces}
    assert "Gills" in by_name, by_name
    assert by_name["Gills"]["make_count"] == 6
    assert "Tail Fin" in by_name, by_name


# Headings as the shared kit builder (docs/kit/build_pattern_pdf.py)
# renders the NS-03 master: bare numbered titles, no "Instructions N -"
# prefix, and a make note with trailing text ("make 6, 3 per side").
NUMBERED_KIT_STYLE = """\
Instructions
1. Head, body & tail - one piece, main pink
Rnd Instruction Sts Note
R1 6 sc in MR (6) -
R2 inc in each st around (12) -
2. Arms & feet - main pink
Arms (make 2)
Rnd Instruction Sts Note
R1 6 sc in MR (6) -
R2 sc in each st around (6) -
Feet (make 2)
Rnd Instruction Sts Note
R1 6 sc in MR (6) -
R2 [sc, inc] x 3 (9) -
R3 sc in each st around (9) -
3. Gills - fuzzy dark pink (make 6, 3 per side)
Rnd Instruction Sts Note
R1 6 sc in MR (6) -
R2 inc in each st around (12) -
4. Tail fin - smooth dark pink
*5 dc in the next marked anchor, sl st in the next marked anchor; repeat from * 4 more times.
"""


def test_numbered_kit_headings_are_piece_boundaries():
    pieces = detect_pattern_pieces(NUMBERED_KIT_STYLE)
    by_name = {p["name"]: p for p in pieces}
    assert "Head, body & tail - one piece, main pink" in by_name, by_name
    assert "Gills - fuzzy dark pink" in by_name, by_name
    assert by_name["Gills - fuzzy dark pink"]["make_count"] == 6
    # Prose-only surface-work piece: heading split keeps its prose out
    # of the Gills piece (the translator drops the prose segment).
    assert "Tail fin - smooth dark pink" in by_name, by_name


def test_numbered_kit_style_text_verifies():
    trace = verify_text(NUMBERED_KIT_STYLE, pid="numbered-kit-style")
    assert trace.status == "VERIFIED_PASS", [f.message for f in trace.findings]


def test_gills_rounds_are_not_glued_into_feet_piece():
    parsed = CrochetParser().parse(EXTRACTED_STYLE)
    by_name = {p.name: p for p in parsed.pieces}
    assert "Feet" in by_name, list(by_name)
    assert "Gills" in by_name, list(by_name)
    feet_rounds = [r.round_number for r in by_name["Feet"].rounds]
    gills_rounds = [r.round_number for r in by_name["Gills"].rounds]
    assert feet_rounds == [1, 2, 3], feet_rounds
    assert gills_rounds == [1, 2], gills_rounds


def test_glossary_line_at_piece_head_is_not_executed():
    # PDF extraction glues an abbreviations row into the piece as a
    # synthesized first "round" before the real Round 1. It must not be
    # executed from the empty working set (false underflow ERROR).
    text = """\
## Print notes
MR magic ring sc single crochet
Round 1: 6 sc in MR (6)
Round 2: inc in each st around (12)
Round 3: [sc, inc] x 6 (18)
"""
    trace = verify_text(text, pid="glossary-head")
    assert trace.status == "VERIFIED_PASS", [f.message for f in trace.findings]
    assert trace.ending_count == 18
    assert len(trace.steps) >= 3


def test_wrapped_repeat_prose_after_last_round_is_not_executed():
    # Surface-work prose after the final round of a piece, broken across
    # extracted lines mid-sentence ("...repeat from * 4 more times (5
    # scallops in total, using all"), must not leak into the round as
    # phantom stitches.
    text = """\
## Gills (make 6)
Round 1: 6 sc in MR (6)
Round 2: inc in each st around (12)
Round 3: [sc, invdec] x 4 (8)
• *5 dc in the next marked anchor, sl st in the next marked anchor; repeat from * 4 more times (5 scallops in total, using all
10 anchors). Remove each marker as you use it.
"""
    trace = verify_text(text, pid="repeat-prose")
    assert trace.status == "VERIFIED_PASS", [f.message for f in trace.findings]
    assert trace.ending_count == 8


# --- verify_pdf gate: unsegmentable round content -> NEEDS_REVIEW -----------

# Multi-piece text (single-piece patterns are never segment-filtered):
# the Body piece's Round 1 lost its stated count and foundation anchor
# in extraction, so the translator refuses the whole piece while Arms
# executes fine.
DROPPED_PIECE_TEXT = """\
## Arms (make 2)
Round 1: 6 sc in MR (6)
Round 2: sc in each st around (6)
## Body
Round 1: sc in each st around
Round 2: inc in each st around (12)
Round 3: [sc, inc] x 6 (18)
"""


def test_verify_pdf_needs_review_when_a_round_piece_cannot_be_segmented(monkeypatch):
    from crochet_checker.pdf import extraction as extraction_module
    from crochet_checker.pdf.extraction import ExtractionResult, verify_pdf

    monkeypatch.setattr(
        extraction_module,
        "extract_text",
        lambda data: ExtractionResult(
            status="success", text=DROPPED_PIECE_TEXT, page_count=1
        ),
    )
    result = verify_pdf(b"%PDF-fake")
    assert result.engine_status == "NEEDS_REVIEW", result.engine_status
    assert "Body" in result.note
    # The engine trace is still returned for parity inspection.
    assert result.engine is not None


def test_glossary_headed_piece_still_executes_in_multipiece_pattern():
    # Same glue shape inside a multi-piece pattern: segment executability
    # must judge the piece by its first genuine round, or the whole Body
    # piece is dropped and only Arms is (vacuously) verified.
    text = """\
## Arms (make 2)
Round 1: 6 sc in MR (6)
Round 2: sc in each st around (6)
## Body
MR magic ring sc single crochet
Round 1: 6 sc in MR (6)
Round 2: inc in each st around (12)
"""
    trace = verify_text(text, pid="glossary-piece")
    assert trace.status == "VERIFIED_PASS", [f.message for f in trace.findings]
    assert trace.ending_count == 12
    assert any(
        s.source_location.startswith("BODY/") for s in trace.steps
    ), [s.source_location for s in trace.steps[:5]]


def test_checkbox_table_rows_are_read_as_rounds():
    # Print-edition PDFs prefix table rows with a tick box ("[ ] R1 ...").
    # The rows must still normalize to rounds: unnormalized, every piece
    # fails segment executability (its Round 1 line starts with "[ ]")
    # and the whole pattern becomes an EXECUTION_ERROR.
    text = """\
## Arms (make 2)
[ ] R1 6 sc in MR (6) -
[ ] R2 sc in each st around (6) -
[ ] R3 sc in each st around (6) -
## Feet (make 2)
[ ] R1 6 sc in MR (6) -
[ ] R2 [sc, inc] x 3 (9) -
"""
    trace = verify_text(text, pid="checkbox-rows")
    assert trace.status == "VERIFIED_PASS", [f.message for f in trace.findings]
    assert trace.ending_count == 9


def test_verify_pdf_passes_when_all_pieces_segment(monkeypatch):
    from crochet_checker.pdf import extraction as extraction_module
    from crochet_checker.pdf.extraction import ExtractionResult, verify_pdf

    text = """\
## Body
Round 1: 6 sc in MR (6)
Round 2: inc in each st around (12)
## Arms (make 2)
Round 1: 6 sc in MR (6)
Round 2: sc in each st around (6)
"""
    monkeypatch.setattr(
        extraction_module,
        "extract_text",
        lambda data: ExtractionResult(status="success", text=text, page_count=1),
    )
    result = verify_pdf(b"%PDF-fake")
    assert result.engine_status == "VERIFIED_PASS", result.note


def test_verify_pdf_execution_error_is_needs_review_not_false_error(monkeypatch):
    # When the canonical engine cannot parse the extracted text at all
    # (EXECUTION_ERROR), the PDF pipeline must report NEEDS_REVIEW —
    # unparseable extraction is never a pattern ERROR.
    from crochet_checker.pdf import extraction as extraction_module
    from crochet_checker.pdf.extraction import ExtractionResult, verify_pdf

    class FakeTrace:
        status = "EXECUTION_ERROR"
        findings = []

        def to_dict(self):
            return {"status": self.status, "findings": []}

    monkeypatch.setattr(
        extraction_module,
        "extract_text",
        lambda data: ExtractionResult(
            status="success",
            text="Round 1: 6 sc in MR (6)\n",
            page_count=1,
        ),
    )
    monkeypatch.setattr(extraction_module, "verify_text", lambda text, pid=None: FakeTrace())
    result = verify_pdf(b"%PDF-fake")
    assert result.engine_status == "NEEDS_REVIEW", result.engine_status
    assert result.engine == {"status": "EXECUTION_ERROR", "findings": []}
