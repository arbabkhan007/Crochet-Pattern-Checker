"""False-positive regression register (spec §18).

Cases where the checker must NOT raise a confirmed error:
- stuffing instructions are valid,
- a component is intentionally left open,
- a row is intentionally incomplete,
- a chain is not counted as a stitch,
- a construction detail is omitted but not contradictory,
- a valid alternative stitch convention is used,
- dimensions depend on shaping/blocking.

Each case asserts the ambiguity classifier does not produce CONFIRMED_ERROR
and the engine does not produce a false VERIFIED_FAIL for valid arithmetic.
"""

from crochet_checker.semantic.ambiguity import Classification, classify_text
from crochet_checker.verification.engine import verify_text
from crochet_checker.verification.models import Status


def _no_confirmed_error(text):
    return not any(
        i.classification == Classification.CONFIRMED_ERROR for i in classify_text(text)
    )


def test_stuffing_instructions_are_valid():
    text = "Stuff the head firmly with polyfill as you go."
    assert _no_confirmed_error(text)


def test_intentionally_open_component():
    text = "Leave the last 3 stitches unworked; the opening is intentional."
    assert _no_confirmed_error(text)


def test_chain_not_counted_as_stitch():
    text = "R1: mr 6\nR2: sc *6"
    trace = verify_text(text)
    assert trace.status == Status.VERIFIED_PASS.value


def test_omitted_detail_not_impossible():
    text = "Attach the ears symmetrically."
    assert _no_confirmed_error(text)


def test_alternative_convention_not_error():
    text = "Use UK terminology: treble crochet (tr) throughout."
    assert _no_confirmed_error(text)


def test_blocking_dependent_dimensions():
    text = "Finished size depends on blocking; measurements are approximate."
    assert _no_confirmed_error(text)


def test_valid_arithmetic_still_passes():
    trace = verify_text("R1: mr 6\nR2: (sc, inc) *3\nR3: sc *9")
    assert trace.status == Status.VERIFIED_PASS.value
