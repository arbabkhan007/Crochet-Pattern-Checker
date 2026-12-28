"""Round 24 follow-up: bullet/enumerated round lines must fully parse.

Patterns whose round lines carry a leading "•" bullet or "1)"-style list
number — with or without a following space — must return PASS from
validate_pattern (not NEEDS_REVIEW, not a vacuous pass over zero rounds),
must pass verify_text, and wrong stated counts must still fail both.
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
    assert report.not_checked == [], f"validate_pattern not_checked: {report.not_checked}"
    trace = verify_text(text)
    assert trace.status == "VERIFIED_PASS", f"verify_text failed: {text!r} -> {trace.status}"


def assert_both_fail(text):
    report = validate_pattern(text)
    assert not report.is_valid, f"validate_pattern passed: {text!r} -> {_messages(report)}"
    trace = verify_text(text)
    assert trace.status != "VERIFIED_PASS", f"verify_text passed: {text!r} -> {trace.status}"


DOC_HEAD = "# Simple Hat\n\nMaterials:\n- Worsted yarn\n- 5 mm hook\n\nWork in continuous rounds.\n\n"
DOC_TAIL = "\nWeave in the ends.\n"
ROUNDS = [
    "Round 1: 6 sc into magic ring (6)",
    "Round 2: inc in each st around (12)",
    "Round 3: (sc, inc) x 6 (18)",
    "Round 4: sc in each st around (18)",
]


def doc(lines):
    return DOC_HEAD + "\n".join(lines) + "\n" + DOC_TAIL


def test_spaced_bullet_doc_passes_both():
    assert_both_pass(doc(["• " + line for line in ROUNDS]))


def test_spaced_numbered_doc_passes_both():
    assert_both_pass(doc([f"{i}) {line}" for i, line in enumerate(ROUNDS, 1)]))


def test_nospace_bullet_doc_passes_both():
    assert_both_pass(doc(["•" + line for line in ROUNDS]))


def test_nospace_numbered_doc_passes_both():
    assert_both_pass(doc([f"{i})" + line for i, line in enumerate(ROUNDS, 1)]))


def test_nospace_bullet_wrong_count_fails_both():
    lines = ["•" + line for line in ROUNDS]
    lines[2] = "•Round 3: (sc, inc) x 6 (17)"
    assert_both_fail(doc(lines))


def test_nospace_numbered_wrong_count_fails_both():
    lines = [f"{i})" + line for i, line in enumerate(ROUNDS, 1)]
    lines[2] = "3)Round 3: (sc, inc) x 6 (17)"
    assert_both_fail(doc(lines))


def test_spaced_bullet_wrong_count_fails_both():
    lines = ["• " + line for line in ROUNDS]
    lines[2] = "• Round 3: (sc, inc) x 6 (17)"
    assert_both_fail(doc(lines))


def test_spaced_numbered_wrong_count_fails_both():
    lines = [f"{i}) {line}" for i, line in enumerate(ROUNDS, 1)]
    lines[2] = "3) Round 3: (sc, inc) x 6 (17)"
    assert_both_fail(doc(lines))
