"""Wording-sanity rules in verification.span: empty/zero counts written
as words ("no", "none", "nothing", "zero") and similar near-miss
phrasings must be flagged with the rule's message, while the corrected
wordings stay clean. Exercised through the public span_findings entry
point, one offending line at a time.
"""

import pytest

from crochet_checker.verification.span import span_findings


def _flagged(line, needle):
    errors, _warnings = span_findings(line + "\n")
    assert any(needle in message for message in errors), (line, errors)


NONE_WORDING_CASES = [
    ("Work no stitches in this round.", "Work 0 stitches does no work."),
    ("Skip no stitches here.", "Skip 0 does not move the hook."),
    ("Decrease to no stitches at the end.", "Decrease to 0 stitches leaves nothing to fasten."),
    ("Work a picot of no chains.", "A picot of 0 is not a picot."),
    ("Make a chain space of 0.", "A ch-0 space has no chains to work into."),
    ("Work a chain of none.", "ch 0 makes no chain."),
    ("The piece is zero inches wide.", "A finished width of 0 inches is not a piece."),
    ("Pull through no loops.", "Pull through 0 loops leaves the loops on the hook."),
    ("Work even for no rows.", "Work even for 0 rows does no work."),
    ("Place no safety eyes.", "Place 0 safety eyes mounts nothing."),
    ("Stuff with 0 grams of fiberfill.", "Stuffing with 0 does not fill the piece."),
    ("Decrease every no rows.", "Every 0 rows or rounds never happens."),
    ("A buttonhole with 0 chains.", "A buttonhole of 0 chains has no opening."),
    ("A fringe using zero strands.", "A fringe of 0 strands is not a fringe."),
    ("A cable of zero stitches.", "A cable over 0 stitches does not cross."),
    ("A spike of 0 rows.", "A spike stitch down 0 rows does not leave the current row."),
    ("An i-cord of 0 stitches.", "An i-cord of 0 stitches has no cord."),
    ("A tube made of zero stitches.", "A count of 0 does not make that shape."),
    ("Surface slip stitch of 0 chains.", "Surface crochet of 0 chains draws no line."),
    ("A shell made of one stitch.", "A shell of 1 is not a shell."),
    ("A bobble made of 1 stitch.", "A bobble of 1 has nothing to gather."),
    ("A puff made of one stitch.", "A puff of 1 is not a puff."),
    ("A popcorn made of 1 stitch.", "A popcorn of 1 cannot be closed."),
    ("A gauge of no stitches.", "A gauge of 0 sc is not a fabric."),
    ("Work stitch none.", "Stitch 0 does not exist."),
    ("Begin round none.", "Round 0 is not a round."),
    ("Begin row none.", "Row 0 is not a row."),
    ("Work fpdc around a chain.", "A chain has no post."),
    ("Work in back loop only and both loops.", "BLO only and both loops cannot be the same stitch."),
    ("The turning chain is counted two times.", "A turning chain counted twice is added two times."),
    ("The round is worked across.", "A round says across. Rounds are worked around."),
    ("The row is worked around.", "A row says around. Rows are worked across."),
    ("This round turns at the end.", "A continuous round does not turn."),
    ("Work a spiral closed by a slip stitch.", "A continuous spiral does not join every round."),
    ("Fasten off and keep going.", "Fasten off ended this yarn."),
    ("Use whip stitch and mattress stitch to seam.", "Whipstitch and mattress stitch are two seams."),
]

OF_NO_CASES = [
    ("An i-cord with no stitches.", "An i-cord of 0 stitches has no cord."),
    ("A pom-pom of no wraps.", "A wrap count of 0 has nothing to tie."),
    ("A pineapple of no stitches.", "A pineapple of 0 is not a pineapple motif."),
    ("A bullion of zero wraps.", "A bullion of 0 wraps has no wraps."),
    ("A Solomon knot of no stitches.", "A Solomon knot of 0 is not a knot."),
    ("A buttonhole of no chains.", "A buttonhole of 0 chains has no opening."),
    ("Surface crochet with no chains.", "Surface crochet of 0 chains draws no line."),
    ("A height of 0 rows.", "A piece that is 0 rows tall was not made."),
    ("Work even across 0 rows.", "Work even for 0 rows does no work."),
    ("A gauge of 0 stitches per inch.", "A gauge of 0 sc is not a fabric."),
    ("Round number 0 is next.", "Round 0 is not a round. Start at Round 1."),
    ("Stitch number zero is next.", "Stitch 0 does not exist. The first stitch is stitch 1."),
    ("Repeat x zero times.", "A repeat of 0 does no work."),
    ("Repeat until zero remain.", "Repeat until 0 stitches is not a workable stop."),
    ("The scarf is 0 cm wide.", "A finished width of 0 inches is not a piece."),
    ("Use a hook of nought millimetres.", "A hook of 0 mm cannot make a stitch."),
]

NOTHING_CASES = [
    ("Work an i-cord with nothing.", "An i-cord of 0 stitches has no cord."),
    ("A cable crosses nothing.", "A cable over 0 stitches does not cross."),
    ("A spike drops nothing.", "A spike stitch down 0 rows does not leave the current row."),
    ("Surface crochet of nothing.", "Surface crochet of 0 chains draws no line."),
    ("A fringe cut from nothing.", "A fringe of 0 strands is not a fringe."),
    ("A buttonhole of nothing.", "A buttonhole of 0 chains has no opening."),
    ("A tassel of nothing.", "A wrap count of 0 has nothing to tie."),
    ("A pineapple made of nothing.", "A pineapple of 0 is not a pineapple motif."),
    ("A bullion of nothing.", "A bullion of 0 wraps has no wraps."),
    ("A Solomon knot tied from nothing.", "A Solomon knot of 0 is not a knot."),
    ("The yardage uses nothing.", "0 yards cannot make the piece."),
    ("Stuff it with nothing.", "Stuffing with 0 does not fill the piece."),
    ("Work even for nothing.", "Work even for 0 rows does no work."),
    ("A height of nothing.", "A piece that is 0 rows tall was not made."),
    ("A bead on nothing.", "A bead every 0 stitches is never placed."),
    ("A stripe after nothing.", "A stripe every 0 rounds never stripes."),
    ("Gauge reads nothing.", "A gauge of 0 sc is not a fabric."),
    ("Repeat nothing.", "A repeat of 0 does no work."),
    ("The round numbered nothing.", "Round 0 is not a round. Start at Round 1."),
    ("The row numbered nothing.", "Row 0 is not a row. Start at Row 1."),
    ("The stitch numbered nothing.", "Stitch 0 does not exist. The first stitch is stitch 1."),
    ("A hook of nothing mm.", "A hook of 0 mm cannot make a stitch."),
    ("Work a chain of nothing.", "ch 0 makes no chain."),
    ("Decrease to nothing.", "Decrease to 0 stitches leaves nothing to fasten."),
    ("Make nothing here.", "Make 0 asks for none of that piece."),
    ("Place nothing for the eyes.", "Place 0 safety eyes mounts nothing."),
    ("A loop stitch of nothing.", "A loop stitch of 0 has no loop."),
    ("A square of nothing.", "A square of 0 rounds was not worked."),
    ("A rectangle for nothing.", "A rectangle of 0 rows was not worked."),
    ("A tube of nothing.", "A tube of 0 stitches has no opening."),
    ("A corner of nothing.", "A corner of 0 chains does not turn the corner."),
    ("An oval of nothing.", "An oval cannot start with 0 chains."),
    ("A picot of nothing.", "A picot of 0 is not a picot."),
    ("A shell of nothing.", "A shell of 0 is not a shell."),
    ("It is nothing inches wide.", "A finished width of 0 inches is not a piece."),
]

HAS_ONE_CASES = [
    ("The fringe has no strands.", "A fringe of 0 strands is not a fringe."),
    ("The cable has no stitches.", "A cable over 0 stitches does not cross."),
    ("The spike has no rows.", "A spike stitch down 0 rows does not leave the current row."),
    ("The i cord has no stitches.", "An i-cord of 0 stitches has no cord."),
    ("The pom pom has no wraps.", "A wrap count of 0 has nothing to tie."),
    ("The pineapple has no stitches.", "A pineapple of 0 is not a pineapple motif."),
    ("The bullion has no wraps.", "A bullion of 0 wraps has no wraps."),
    ("The Solomon knot has no stitches.", "A Solomon knot of 0 is not a knot."),
    ("The oval has no chains.", "An oval cannot start with 0 chains."),
    ("The loop has no yarn.", "A loop stitch of 0 has no loop."),
    ("The button loop uses no yarn.", "A buttonhole of 0 chains has no opening."),
    ("A puff is one stitch.", "A puff of 1 is not a puff."),
    ("A V-stitch is one stitch.", "A V-stitch of 1 is not a V-stitch."),
    ("A fan is a single stitch.", "A fan of 1 is not a fan."),
    ("A star stitch is one stitch.", "A star stitch of 1 cannot make a star."),
    ("The picot = 0 chains.", "A picot of 0 is not a picot."),
    ("Place zero eyes.", "Place 0 safety eyes mounts nothing."),
    ("Yardage: none.", "0 yards cannot make the piece."),
    ("Work even for no rounds.", "Work even for 0 rows does no work."),
    ("Height: no rows tall.", "A piece that is 0 rows tall was not made."),
    ("Stuff with no fiber.", "Stuffing with 0 does not fill the piece."),
    ("Decrease every none.", "Every 0 rows or rounds never happens."),
    ("Bead on none.", "A bead every 0 stitches is never placed."),
    ("Double crochet here is UK double.", "A US double crochet is a UK treble, not a UK double."),
    ("Write dc uk double here.", "A US double crochet is a UK treble, not a UK double."),
    ("Write treble (uk treble) here.", "A US treble is a UK double treble, not a UK treble."),
    ("The round goes side to side.", "A round says across. Rounds are worked around."),
    ("The row goes around.", "A row says around. Rows are worked across."),
    ("Turn after the round.", "A round says turn. A continuous round does not turn."),
    ("Work a spiral joined by sl st each round.", "A continuous spiral does not join every round."),
    ("Fasten off, then continue in the same yarn.", "Fasten off ends the yarn. The same yarn was not continued."),
    ("The slip knot is stitch one.", "The slip knot is not a chain stitch."),
    ("Join and leave open.", "The line says to join and not to join."),
    ("Use right handers and left handers.", "Right-handed and left-handed work need separate instructions."),
    ("Keep RS out and WS out.", "The right side and the wrong side cannot both face the worker."),
    ("Row: 2,5 sc in next st.", "A decimal stitch is not a whole stitch."),
    ("Repeat x 2,5 times.", "A fractional repeat is not a whole repeat."),
]


@pytest.mark.parametrize("line, needle", NONE_WORDING_CASES)
def test_none_wording_is_flagged(line, needle):
    _flagged(line, needle)


@pytest.mark.parametrize("line, needle", OF_NO_CASES)
def test_of_no_wording_is_flagged(line, needle):
    _flagged(line, needle)


@pytest.mark.parametrize("line, needle", NOTHING_CASES)
def test_nothing_wording_is_flagged(line, needle):
    _flagged(line, needle)


@pytest.mark.parametrize("line, needle", HAS_ONE_CASES)
def test_has_one_wording_is_flagged(line, needle):
    _flagged(line, needle)


@pytest.mark.parametrize(
    "line",
    [
        "Work a picot of 3 chains.",
        "Stuff with 40 grams of fiberfill.",
        "The row is worked across.",
        "Repeat x 4 times.",
    ],
)
def test_correct_wording_is_not_flagged(line):
    errors, _warnings = span_findings(line + "\n")
    assert errors == [], (line, errors)
