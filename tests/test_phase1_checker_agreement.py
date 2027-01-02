"""Phase 1 checker agreement tests (web, CLI, both engines must agree).

Item 1: a decrease round after a 36-stitch foundation must pass in the
legacy validator, the canonical ``verify_text`` engine and the ``AX.*``
axiom engine, with no warning -- for every way of writing the foundation
(magic ring increases, joined chain, standalone ``Foundation: ch 36``
line, plain first round). Mis-stated counts must still fail everywhere.

Item 2: ``ch 0`` is an error in every engine.

Item 3: rounds prefixed with ``•`` or ``1)`` are ordinary rounds: valid
counts pass everywhere, wrong counts fail everywhere.
"""

from crochet_checker.axioms.engine import verify_pattern_axioms
from crochet_checker.validation.validator import validate_pattern
from crochet_checker.verification.engine import verify_text

DECREASES_36 = (
    "Round 2: [4 sc, invdec] x 6 (30)\n"
    "Round 3: [3 sc, invdec] x 6 (24)\n"
    "Round 4: [2 sc, invdec] x 6 (18)\n"
    "Round 5: [sc, invdec] x 6 (12)\n"
    "Round 6: dec x 6 (6)\n"
)

MR_36 = (
    "Round 1: 6 sc in MR (6)\n"
    "Round 2: inc in each st around (12)\n"
    "Round 3: [sc, inc] x 6 (18)\n"
    "Round 4: [2 sc, inc] x 6 (24)\n"
    "Round 5: [3 sc, inc] x 6 (30)\n"
    "Round 6: [4 sc, inc] x 6 (36)\n"
    "Round 7: [4 sc, invdec] x 6 (30)\n"
    "Round 8: [3 sc, invdec] x 6 (24)\n"
    "Round 9: [2 sc, invdec] x 6 (18)\n"
    "Round 10: [sc, invdec] x 6 (12)\n"
    "Round 11: dec x 6 (6)\n"
)

JOINED_CHAIN_36 = (
    "Round 1: ch 36, sc in each ch across (36)\n" + DECREASES_36
)

FOUNDATION_LINE_36 = (
    "Foundation: ch 36\n"
    "Round 1: sc in each ch across (36)\n"
    + DECREASES_36
)

PLAIN_FIRST_ROUND_36 = "Round 1: 36 sc (36)\n" + DECREASES_36


def _assert_all_pass(text, label):
    legacy = validate_pattern(text)
    assert legacy.is_valid, (label, [str(e) for e in legacy.errors])
    assert not legacy.errors, (label, [str(e) for e in legacy.errors])
    assert not legacy.warnings, (label, [str(w) for w in legacy.warnings])

    canonical = verify_text(text, pid=label)
    assert canonical.status == "VERIFIED_PASS", (
        label,
        canonical.status,
        [f.message for f in canonical.findings][:5],
    )
    assert not [f for f in canonical.findings if f.severity == "error"], label

    proof = verify_pattern_axioms(text)
    failed = [r.axiom_id for r in proof.results if r.status == "failed"]
    assert failed == [], (label, failed)
    assert proof.failed == 0, (label, proof.status)


def _assert_all_fail(text, label):
    legacy = validate_pattern(text)
    assert not legacy.is_valid or legacy.errors, (label, "legacy passed")

    canonical = verify_text(text, pid=label)
    assert canonical.status == "VERIFIED_FAIL", (label, canonical.status)

    proof = verify_pattern_axioms(text)
    assert proof.failed > 0 or proof.status == "FAILED", (label, proof.status)


# --- Item 1: [4 sc, invdec] x 6 (30) after 36 stitches ----------------------


def test_magic_ring_to_36_then_decreases_passes_everywhere():
    _assert_all_pass(MR_36, "mr36")


def test_joined_chain_36_then_decreases_passes_everywhere():
    _assert_all_pass(JOINED_CHAIN_36, "joined36")


def test_foundation_line_36_then_decreases_passes_everywhere():
    _assert_all_pass(FOUNDATION_LINE_36, "foundation36")


def test_plain_first_round_36_then_decreases_passes_everywhere():
    _assert_all_pass(PLAIN_FIRST_ROUND_36, "plain36")


def test_joined_chain_wrong_count_fails_everywhere():
    text = "Round 1: ch 35, sc in each ch across (36)\n" + DECREASES_36
    _assert_all_fail(text, "joined35")


def test_foundation_line_wrong_count_fails_everywhere():
    text = (
        "Foundation: ch 35\n"
        "Round 1: sc in each ch across (36)\n"
        + DECREASES_36
    )
    _assert_all_fail(text, "foundation35")


def test_plain_first_round_wrong_stated_count_fails_everywhere():
    text = "Round 1: 36 sc (35)\n" + DECREASES_36
    _assert_all_fail(text, "plain35stated")


def test_misstated_decrease_round_fails_everywhere():
    text = MR_36.replace("(30)\nRound 8", "(29)\nRound 8")
    _assert_all_fail(text, "mr29")


# --- Item 2: ch 0 is an error ------------------------------------------------


def test_ch_zero_is_an_error_everywhere():
    _assert_all_fail("Round 1: ch 0 (0)\n", "ch0")


# --- Item 3: bullet / numbered round prefixes --------------------------------


def test_bulleted_rounds_with_valid_counts_pass_everywhere():
    text = (
        "• Round 1: 6 sc in MR (6)\n"
        "• Round 2: inc in each st around (12)\n"
        "• Round 3: [sc, inc] x 6 (18)\n"
    )
    _assert_all_pass(text, "bullet-valid")


def test_numbered_rounds_with_valid_counts_pass_everywhere():
    text = (
        "1) Round 1: 6 sc in MR (6)\n"
        "2) Round 2: inc in each st around (12)\n"
        "3) Round 3: [sc, inc] x 6 (18)\n"
    )
    _assert_all_pass(text, "numbered-valid")


def test_bulleted_rounds_with_wrong_count_fail_everywhere():
    text = (
        "• Round 1: 6 sc in MR (6)\n"
        "• Round 2: inc in each st around (12)\n"
        "• Round 3: [sc, inc] x 6 (17)\n"
    )
    _assert_all_fail(text, "bullet-wrong")


def test_numbered_rounds_with_wrong_count_fail_everywhere():
    text = (
        "1) Round 1: 6 sc in MR (6)\n"
        "2) Round 2: inc in each st around (13)\n"
        "3) Round 3: [sc, inc] x 6 (18)\n"
    )
    _assert_all_fail(text, "numbered-wrong")


# --- Web parity: /api/check (legacy), /api/verify (axioms) and
# --- /api/verify/batch (canonical) must tell the same story ------------


def test_web_endpoints_agree_on_foundation_forms():
    from fastapi.testclient import TestClient

    from crochet_checker.web.app import app

    client = TestClient(app)
    cases = [
        ("joined", JOINED_CHAIN_36, True),
        ("foundation-line", FOUNDATION_LINE_36, True),
        (
            "joined-wrong",
            "Round 1: ch 35, sc in each ch across (36)\n" + DECREASES_36,
            False,
        ),
    ]
    for label, text, expect_pass in cases:
        check = client.post("/api/check", json={"pattern_text": text})
        assert check.status_code == 200, label
        legacy_ok = not check.json().get("errors")
        assert legacy_ok == expect_pass, (label, check.json().get("errors"))

        axioms = client.post("/api/verify", json={"pattern_text": text})
        assert axioms.status_code == 200, label
        assert (axioms.json().get("status") == "PROVED") == expect_pass, label

        batch = client.post(
            "/api/verify/batch",
            json={"patterns": [{"id": label, "text": text}]},
        )
        assert batch.status_code == 200, label
        status = batch.json()["results"][0]["engine_status"]
        assert (status == "VERIFIED_PASS") == expect_pass, (label, status)
