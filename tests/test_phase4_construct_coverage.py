"""Phase 4 (proposal 16a/16b): canonical coverage for loop-qualified
rounds, bobble stitches and multi-stitch groups in one stitch.

Measured baseline: these constructs appear in nearly every corrected
master the canonical engine still fails (NS-01/02/04/05/06/07/08/09/
10/11/12/13/15/16), always as A1/A5/A6 cascades from one mis-executed
round, while the independent audit re-derives every stated count.
Each case below must pass in all three engines (legacy validator,
canonical ``verify_text``, axiom engine); wrong-count controls must
still fail everywhere.
"""

from crochet_checker.axioms.engine import verify_pattern_axioms
from crochet_checker.validation.validator import validate_pattern
from crochet_checker.verification.engine import verify_text

BASE = "Round 1: 6 sc in MR (6)\nRound 2: inc in each st around (12)\n"


def _assert_all_pass(text, label):
    legacy = validate_pattern(text)
    assert not legacy.errors, (label, [getattr(e, "message", e) for e in legacy.errors])
    canon = verify_text(text, pid=label)
    assert canon.status == "VERIFIED_PASS", (
        label, [(f.rule_id, f.message) for f in canon.findings])
    axioms = verify_pattern_axioms(text)
    assert axioms.status == "PROVED", (label, axioms.status)


def _assert_all_fail(text, label):
    legacy = validate_pattern(text)
    assert legacy.errors, label
    canon = verify_text(text, pid=label)
    assert canon.status == "VERIFIED_FAIL", (label, canon.status)
    axioms = verify_pattern_axioms(text)
    assert axioms.status == "FAILED", (label, axioms.status)


def test_blo_around_round():
    _assert_all_pass(BASE + "Round 3: BLO sc around (12)\n"
                            "Round 4: sc in each st around (12)\n", "blo-around")


def test_flo_colon_detail_round():
    _assert_all_pass(BASE + "Round 3: FLO: 3 sc, inc, 3 sc, inc, 4 sc (14)\n",
                     "flo-colon")


def test_blo_sc_in_each_st_around():
    _assert_all_pass(BASE + "Round 3: BLO sc in each st around (12)\n", "blo-each")


def test_group_in_next_st():
    _assert_all_pass(BASE + "Round 3: 4 sc, (sc, hdc, sc) in next st, 7 sc (14)\n",
                     "group-next")


def test_shell_group_in_next_st():
    _assert_all_pass(BASE + "Round 3: 3 sc, (5 dc) in next st, 8 sc (16)\n",
                     "shell-next")


def test_bobble_repeat():
    _assert_all_pass(BASE + "Round 3: [sc, bo] x 6 (12)\n", "bo-repeat")


def test_bobble_word_repeat():
    _assert_all_pass(BASE + "Round 3: [sc, bobble] x 6 (12)\n", "bobble-repeat")


def test_bobble_times():
    _assert_all_pass(BASE + "Round 3: 6 sc, bo x 6 (12)\n", "bo-times")


def test_blo_round_with_wrong_count_fails_everywhere():
    _assert_all_fail(BASE + "Round 3: BLO sc around (13)\n", "blo-wrong")


def test_group_with_wrong_count_fails_everywhere():
    _assert_all_fail(BASE + "Round 3: 4 sc, (sc, hdc, sc) in next st, 7 sc (15)\n",
                     "group-wrong")
