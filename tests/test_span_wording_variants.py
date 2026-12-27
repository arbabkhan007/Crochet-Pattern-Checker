"""Variant phrasings for the span wording rules in verification.span.

Round 9 covered the canonical wording of each sanity rule. These cases
exercise the remaining accepted phrasings (abbreviated, glued, "uses no",
"has no", word-order and final-same variants) through the public
span_findings entry point, plus corrected forms that must stay clean.
"""

import pytest

from crochet_checker.verification.span import Phrase, _phrase_message, span_findings


def _flagged(line, needle):
    errors, _warnings = span_findings(line + "\n")
    assert any(needle in message for message in errors), (line, errors)


def _clean(line, needle):
    errors, _warnings = span_findings(line + "\n")
    assert not any(needle in message for message in errors), (line, errors)


NONE_TAIL_CASES = [
    ("A chain of 1 counts as a dc.", "ch 1 cannot count as a dc"),
    ("Increase 12 to 12.", "Increase from 12 to 12 does not rise."),
    ("Work an even count that is 13.", "13 is odd, but the line says the count must be even."),
    ("Work an odd count that is 12.", "12 is even, but the line says the count must be odd."),
    ("Work stitch 15 of a 12-stitch round.", "Stitch 15 is past a 12-stitch round."),
    ("Skip 12 stitches of a 12-stitch row.", "Skip 12 does not fit on a 12-stitch row."),
]

ABBREV_CASES = [
    ("From round 9 down to round 3, work dc.", "Rounds 9-3 run backwards."),
    ("From row 9 down to row 3, work sc.", "Rows 9-3 run backwards."),
    ("ch 1 then turn and dc.", "ch 1 is too short to turn for a dc. Use ch 3."),
    ("Turn with ch 1 for a dc.", "ch 1 is too short to turn for a dc. Use ch 3."),
    ("Turn, ch 1, then dc.", "ch 1 is too short to turn for a dc. Use ch 3."),
    ("Turning ch is 1 for a dc.", "ch 1 is too short to turn for a dc. Use ch 3."),
    ("A ch-1 counts as a dc.", "ch 1 cannot count as a dc"),
    ("A ch-one counts as a dc.", "ch 1 cannot count as a dc"),
    ("A ch-3 counts as an sc.", "ch 3 cannot count as a sc"),
    ("Steel 14 is larger than steel 1.", "A higher steel-hook number is smaller, not larger."),
    ("Work the front loop and both loops in one stitch.", "FLO and both loops cannot be the same stitch."),
    ("Start with a magic ring and a chain ring.", "A piece cannot start with both a magic ring and a chain ring."),
    ("Work the crab stitch forwards.", "Reverse single crochet is worked backward, not forward."),
    ("Work the round across.", "A round says across. Rounds are worked around."),
    ("Work the row around.", "A row says around. Rows are worked across."),
    ("Turn at the end of the round.", "A round says turn. A continuous round does not turn."),
    ("Work a front post stitch around the chain.", "A chain has no post. Do not work a post around the chain."),
    ("Use a hook of 5 centimeters.", "The hook is written in centimeters. Crochet hooks are written in millimeters."),
    ("The chain is counted 2 times in the total.", "A turning chain counted twice is added two times."),
    ("The width is 0 inch.", "A finished width of 0 inches is not a piece."),
    ("Work a picot using 0 chains.", "A picot of 0 is not a picot."),
    ("Work a shell using 1 dc.", "A shell of 1 is not a shell. Use at least 3 stitches."),
    ("Work a cluster using 1 dc.", "A 1-dc cluster is one stitch, not a cluster."),
    ("Work a bobble using 1 dc.", "A bobble of 1 has nothing to gather."),
    ("Work a puff using 1 dc.", "A puff of 1 is not a puff."),
    ("Work a popcorn using 1 dc.", "A popcorn of 1 cannot be closed."),
    ("Work a v-stitch using 1 dc.", "A V-stitch of 1 is not a V-stitch."),
    ("Work a fan using 1 dc.", "A fan of 1 is not a fan."),
    ("Work a star using 1 dc.", "A star stitch of 1 cannot make a star."),
    ("Work a 0-chain space.", "A ch-0 space has no chains to work into."),
    ("This is rnd 0.", "Round 0 is not a round. Start at Round 1."),
    ("Starting round: 0.", "Round 0 is not a round. Start at Round 1."),
    ("Starting row: 0.", "Row 0 is not a row. Start at Row 1."),
    ("Place marker: pm in stitch 0.", "Stitch 0 does not exist. Place the marker in stitch 1 or later."),
    ("Mount 0 safety eyes on the head.", "Place 0 safety eyes mounts nothing."),
    ("Amigurumi dark piece (make none).", "Make 0 asks for none of that piece."),
    ("Join the round but leave it unjoined.", "The line says to join and not to join."),
    ("Work tightly and loosely in one round.", "One round cannot be worked tightly and loosely."),
    ("Fasten off. Continue with the same yarn.", "Fasten off ends the yarn. The same yarn was not continued."),
    ("Repeat the motif x 0.", "A repeat of 0 does no work."),
    ("The note says repeat the shell times 0.", "A repeat of 0 does no work."),
    ("Work straight for 0 rows.", "Work even for 0 rows does no work."),
    ("Work even for zero rounds.", "Work even for 0 rows does no work."),
    ("The piece is 0 rows high.", "A piece that is 0 rows tall was not made."),
    ("Shape a square of 0 stitches.", "A count of 0 does not make that shape."),
    ("A buttonhole from 0 chains.", "A buttonhole of 0 chains has no opening."),
    ("A cable over 0 stitches.", "A cable over 0 stitches does not cross."),
    ("A spike stitch down 0 rows.", "A spike stitch down 0 rows does not leave the current row."),
    ("Draw a surface line of 0 chains.", "Surface crochet of 0 chains draws no line."),
    ("A pom-pom of 0 wraps.", "A wrap count of 0 has nothing to tie."),
    ("A Solomon knot of 0.", "A Solomon knot of 0 is not a knot."),
    ("A pineapple of 0 stitches.", "A pineapple of 0 is not a pineapple motif."),
    ("A bullion knot with 0 wraps.", "A bullion of 0 wraps has no wraps."),
    ("Add a bead every 0 stitches.", "A bead every 0 stitches is never placed."),
    ("Gauge: 0 sc per 4 inches.", "A gauge of 0 sc is not a fabric."),
    ("You need 0 meters of yarn.", "0 yards cannot make the piece."),
    ("Fill with 0 g of fiberfill.", "Stuff with 0 g leaves the piece empty."),
]

GLUED_CASES = [
    ("The shell is 1 dc.", "A shell of 1 is not a shell. Use at least 3 stitches."),
    ("The cluster is one dc.", "A 1-dc cluster is one stitch, not a cluster."),
    ("The bobble is one stitch.", "A bobble of 1 has nothing to gather."),
    ("The puff is a single stitch.", "A puff of 1 is not a puff."),
    ("The popcorn is one dc.", "A popcorn of 1 cannot be closed."),
    ("The v-st is made of one stitch.", "A V-stitch of 1 is not a V-stitch."),
    ("The fan is one stitch.", "A fan of 1 is not a fan."),
    ("The star is one stitch.", "A star stitch of 1 cannot make a star."),
    ("picot: 0 chains.", "A picot of 0 is not a picot."),
    ("Work rsc forwards.", "Reverse single crochet is worked backward, not forward."),
    ("Start with a magic circle and chain ring.", "A piece cannot start with both a magic ring and a chain ring."),
    ("Work fsc chain 30 to start the row.", "Foundation single crochet replaces the starting chain."),
    ("Work fpdc into the chain.", "A chain has no post. Do not work a post around the chain."),
    ("The turning chain is added twice.", "A turning chain counted twice is added two times."),
    ("Fasten off, then proceed with the same yarn.", "Fasten off ends the yarn. The same yarn was not continued."),
    ("The square is 0in wide.", "A finished width of 0 inches is not a piece."),
    ("Yarn total is 0yd.", "0 yards cannot make the piece."),
    ("Gauge is 0sc per inch.", "A gauge of 0 sc is not a fabric."),
    ("Work ch none.", "ch 0 makes no chain."),
    ("yo none, then pull through.", "yo 0 does not put yarn on the hook."),
    ("Pull through none.", "Pull through 0 loops leaves the loops on the hook."),
    ("The starting round: 0 comes first.", "Round 0 is not a round. Start at Round 1."),
    ("Work inside out and right side out.", "Inside out and right side out disagree."),
    ("Work left-to-right and right-to-left across the row.", "The line gives both directions and does not say or."),
    ("ch 1 counts as a dc.", "ch 1 cannot count as a dc."),
]

USES_NONE_CASES = [
    ("A loop stitch has zero loops.", "A loop stitch of 0 has no loop."),
    ("The rectangle has no stitches.", "A count of 0 does not make that shape."),
    ("An i-cord uses zero stitches.", "An i-cord of 0 stitches has no cord."),
    ("A cable crosses no stitches.", "A cable over 0 stitches does not cross."),
    ("A spike stitch drops no rows.", "A spike stitch down 0 rows does not leave the current row."),
    ("Surface crochet uses no chains.", "Surface crochet of 0 chains draws no line."),
    ("The fringe cuts zero strands.", "A fringe of 0 strands is not a fringe."),
    ("A buttonhole uses no chains.", "A buttonhole of 0 chains has no opening."),
    ("Add a bead every none stitches.", "A bead every 0 stitches is never placed."),
    ("Change color every none rounds.", "A stripe every 0 rounds never stripes."),
    ("A pom-pom wraps zero yarn.", "A wrap count of 0 has nothing to tie."),
    ("A pineapple uses no stitches.", "A pineapple of 0 is not a pineapple motif."),
    ("The bullion wraps none.", "A bullion of 0 wraps has no wraps."),
    ("A Solomon knot uses zero wraps.", "A Solomon knot of 0 is not a knot."),
    ("Stuffing using no fiberfill.", "Stuffing with 0 does not fill the piece."),
    ("Place none of the safety eyes.", "Place 0 safety eyes mounts nothing."),
    ("The yardage is none for this piece.", "0 yards cannot make the piece."),
    ("Work even across no rows.", "Work even for 0 rows does no work."),
    ("Increase every none rounds.", "Every 0 rows or rounds never happens."),
    ("Make none of the pieces.", "Make 0 asks for none of that piece."),
    ("The height is no rows.", "A piece that is 0 rows tall was not made."),
    ("Make no chains to start.", "ch 0 makes no chain."),
    ("Repeat until none remain.", "Repeat until 0 stitches is not a workable stop."),
    ("The popcorn is a single stitch.", "A popcorn of 1 cannot be closed."),
    ("Work a 0ch picot.", "A picot of 0 is not a picot."),
    ("The piece is 0 in. wide.", "A finished width of 0 inches is not a piece."),
    ("Work this round from side to side.", "A round says across. Rounds are worked around."),
    ("This row is worked in the round.", "A row says around. Rows are worked across."),
    ("Turn the round at the marker.", "A round says turn. A continuous round does not turn."),
    ("Work a spiral joined at the end of each round.", "A continuous spiral does not join every round. The join was not added."),
    ("US dc is a UK double.", "A US double crochet is a UK treble, not a UK double."),
    ("A tr called uk tr in this book.", "A US treble is a UK double treble, not a UK treble."),
    ("Use a slipknot as the first stitch.", "The slip knot is not a chain stitch."),
    ("Right handed and left handed stitchers follow this.", "Right-handed and left-handed work need separate instructions."),
    ("Join the round and leave the round open.", "The line says to join and not to join."),
    ("Work a sl st join; there is no join.", "The line says to join and not to join."),
    ("Hold two strands and a single strand together.", "The yarn cannot be held double and single at the same time."),
    ("Use a hook of zero cm.", "The hook is written in centimeters. Crochet hooks are written in millimeters."),
    ("Use a nought mm hook.", "A hook of 0 mm cannot make a stitch."),
    ("Repeat x 2.5 times.", "A fractional repeat is not a whole repeat."),
    ("Work both ways across the piece.", "The line gives both directions and does not say or."),
    ("Work clockwise and counterclockwise.", "The line gives both directions and does not say or."),
    ("Work in the round plus flat rows.", "In the round and in rows are two fabrics. The extra fabric was not invented."),
    ("Foundation single crochet: ch 30 to start.", "Foundation single crochet replaces the starting chain."),
    ("yo and yarn under in the same stitch.", "Yarn over and yarn under cannot be the same stitch."),
    ("The same chain is in the count again.", "A turning chain counted twice is added two times."),
    ("Break yarn and continue in the same yarn.", "Fasten off ends the yarn. The same yarn was not continued."),
]

HAS_ONE_CASES = [
    ("The fringe has no strands.", "A fringe of 0 strands is not a fringe."),
    ("The cable has zero stitches.", "A cable over 0 stitches does not cross."),
    ("The spike has no rows.", "A spike stitch down 0 rows does not leave the current row."),
    ("The i cord has no stitches.", "An i-cord of 0 stitches has no cord."),
    ("The pom pom has no wraps.", "A wrap count of 0 has nothing to tie."),
    ("The pineapple has zero stitches.", "A pineapple of 0 is not a pineapple motif."),
    ("The bullion has no wraps.", "A bullion of 0 wraps has no wraps."),
    ("The Solomon knot has no wraps.", "A Solomon knot of 0 is not a knot."),
    ("The oval has no chains.", "An oval cannot start with 0 chains."),
    ("The loop has no yarn.", "A loop stitch of 0 has no loop."),
    ("A button loop uses no chains.", "A buttonhole of 0 chains has no opening."),
    ("The puff is one stitch.", "A puff of 1 is not a puff."),
    ("The v-stitch is one dc.", "A V-stitch of 1 is not a V-stitch."),
    ("The fan is a single stitch.", "A fan of 1 is not a fan."),
    ("The star stitch is one dc.", "A star stitch of 1 cannot make a star."),
    ("picot = 0.", "A picot of 0 is not a picot."),
    ("Mount no eyes yet.", "Place 0 safety eyes mounts nothing."),
    ("Yardage: none.", "0 yards cannot make the piece."),
    ("Work even for no rounds.", "Work even for 0 rows does no work."),
    ("Height: no rows.", "A piece that is 0 rows tall was not made."),
    ("Stuff with no fiber.", "Stuffing with 0 does not fill the piece."),
    ("Decrease every none rows.", "Every 0 rows or rounds never happens."),
    ("Bead on none of the stitches.", "A bead every 0 stitches is never placed."),
    ("US double crochet equals UK double.", "A US double crochet is a UK treble, not a UK double."),
    ("dc uk double naming is used here.", "A US double crochet is a UK treble, not a UK double."),
    ("In UK books, treble (uk treble) means long treble.", "A US treble is a UK double treble, not a UK treble."),
    ("The round goes side to side.", "A round says across. Rounds are worked around."),
    ("The row goes around the piece.", "A row says around. Rows are worked across."),
    ("Turn after the round.", "A round says turn. A continuous round does not turn."),
    ("A spiral joined by sl st each round.", "A continuous spiral does not join every round. The join was not added."),
    ("Cut yarn and continue in the same yarn.", "Fasten off ends the yarn. The same yarn was not continued."),
    ("The starting knot is stitch one.", "The slip knot is not a chain stitch."),
    ("Join and leave open the top.", "The line says to join and not to join."),
    ("Right handers and left handers both follow.", "Right-handed and left-handed work need separate instructions."),
    ("RS out and WS out at once.", "The right side and the wrong side cannot both face the worker."),
    ("Work 2,5 dc in this round.", "A decimal stitch is not a whole stitch."),
    ("Repeat x 2,5.", "A fractional repeat is not a whole repeat."),
]

WORD_ORDER_CASES = [
    ("Righties and lefties follow this chart.", "Right-handed and left-handed work need separate instructions."),
    ("Instructions for right hand and left hand are merged.", "Right-handed and left-handed work need separate instructions."),
    ("Use two strands and one strand together.", "The yarn cannot be held double and single at the same time."),
    ("FLO in the back loop counts as the same stitch.", "FLO and BLO cannot be the same stitch."),
    ("Start with a magic loop and chain start together.", "A piece cannot start with both a magic ring and a chain ring."),
    ("Work toward the left and the right.", "The line gives both directions and does not say or."),
    ("yo plus under in one stitch.", "Yarn over and yarn under cannot be the same stitch."),
    ("Count the turning chain a second time.", "A turning chain counted twice is added two times."),
    ("The turning chain counts and does not count.", "The line says the chain counts as a stitch and does not count. The count was not invented."),
    ("Begin with fsc, ch 30 to start.", "Foundation single crochet replaces the starting chain."),
    ("Continuous rounds joined at the end.", "A continuous spiral does not join every round. The join was not added."),
    ("Work in the round and also worked flat.", "In the round and in rows are two fabrics. The extra fabric was not invented."),
    ("Break the yarn and continue with it.", "Fasten off ends the yarn. The same yarn was not continued."),
    ("Both loops and the back loop in one stitch.", "BLO only and both loops cannot be the same stitch."),
    ("US treble called a UK treble here.", "A US treble is a UK double treble, not a UK treble."),
]

FINAL_SAME_CASES = [
    ("Work leftwards plus rightwards.", "The line gives both directions and does not say or."),
    ("Turn the turning chain into the count a second time.", "A turning chain counted twice is added two times."),
    ("A continuous spiral joined each round.", "A continuous spiral does not join every round. The join was not added."),
    ("Worked flat while also in the round.", "In the round and in rows are two fabrics. The extra fabric was not invented."),
    ("Break yarn and keep using it.", "Fasten off ends the yarn. The same yarn was not continued."),
    ("A joined round that stays open.", "The line says to join and not to join."),
    ("flo plus blo on one stitch.", "FLO and BLO cannot be the same stitch."),
    ("Work the front loop and back loop of the same stitch.", "FLO and BLO cannot be the same stitch."),
    ("Work fpdc around the starting chain.", "A chain has no post. Do not work a post around the chain."),
    ("Note: us half double crochet is a uk treble in this book.", "A US half double is a UK half treble, not a UK treble."),
    ("Note: us single crochet is a uk double treble in this book.", "A US single crochet is a UK double, not a UK double treble."),
    ("Note: us dc is a uk double in this book.", "A US double crochet is a UK treble, not a UK double."),
    ("Note: us treble is a uk treble in this book.", "A US treble is a UK double treble, not a UK treble."),
    ("The starting slip knot counts in the stitch total.", "The slip knot is not a chain stitch."),
    ("Repeat two and a half times.", "A fractional repeat is not a whole repeat."),
    ("Work sc 2,5 here.", "A decimal stitch is not a whole stitch."),
    ("A cluster made of one dc.", "A 1-dc cluster is one stitch, not a cluster."),
    ("RS facing and WS facing both show.", "The right side and the wrong side cannot both face the worker."),
    ("Work fsc plus a starting chain of 30.", "Foundation single crochet replaces the starting chain."),
    ("Both hands use this one line of instructions.", "Right-handed and left-handed work need separate instructions."),
    ("Turn when the round ends.", "A round says turn. A continuous round does not turn."),
    ("This row is worked in a circle.", "A row says around. Rows are worked across."),
    ("Held double and held single at once.", "The yarn cannot be held double and single at the same time."),
    ("Gauge of minus one is impossible.", "A negative gauge is not a fabric."),
    ("Length of minus 2 inches.", "A negative length is not a piece."),
    ("Repeat minus one times.", "A negative repeat count is not a repeat."),
    ("Make minus 2 copies.", "A negative make count is not a piece. The copies were not invented."),
    ("Round minus 1 starts here.", "A negative round or row number is not a round. Start at 1."),
    ("An i-cord from no stitches.", "An i-cord of 0 stitches has no cord."),
    ("A square worked for no rounds.", "A square of 0 rounds was not worked."),
    ("A rectangle worked for no rows.", "A rectangle of 0 rows was not worked."),
    ("A loop stitch uses no loop.", "A loop stitch of 0 has no loop."),
    ("The shell uses one dc.", "A shell of 1 is not a shell. Use at least 3 stitches."),
    ("A puff made from one stitch.", "A puff of 1 is not a puff."),
    ("A v stitch made of one dc.", "A V-stitch of 1 is not a V-stitch."),
    ("A star made of one stitch.", "A star stitch of 1 cannot make a star."),
    ("A picot using no chain.", "A picot of 0 is not a picot."),
    ("The piece is nought inches wide.", "A finished width of 0 inches is not a piece."),
    ("A US dc called UK dc here.", "A US double crochet is a UK treble, not a UK double."),
    ("American treble is a UK treble.", "A US treble is a UK double treble, not a UK treble."),
    ("US half double is called a UK treble.", "A US half double is a UK half treble, not a UK treble."),
    ("sc called a uk treble in this chart.", "A US single crochet is a UK double, not a UK treble."),
    ("Begin with a magic ring and a chain ring start.", "A piece cannot start with both a magic ring and a chain ring."),
]

SMALL_HELPER_CASES = [
    ("Steel 1 is smaller than steel 14.", "A higher steel-hook number is smaller, not larger."),
    ("Hook: G-6 (6.0 mm).", "more than 1.5 mm"),
    ("Hook: H/8 (2.25 mm).", "more than 1.5 mm"),
    ("Use super bulky weight (5) yarn.", "category 6, not 5"),
    ("ch 1, turn, dc.", "ch 1 is too short to turn for a dc. Use ch 3."),
]

ROUND2_CASES = [
    # Abbreviated-helper leftovers: hook sizes, copied numbers, i-cord.
    ("G-6 hook is 6.0 millimeters.", "more than 1.5 mm"),
    ("5 inches is 5 cm.", "5 inches is not 5 cm. The line copies the same number."),
    ("An i-cord using 0 stitches.", "An i-cord of 0 stitches has no cord."),
    # Glued-helper leftovers: moves, ranges, turns, counts, parity, fits.
    ("Increase from 12 up to 10 stitches.", "Increase from 12 to 10 does not rise."),
    ("Rounds from 9 down to 3.", "Rounds 9-3 run backwards."),
    ("ch two turn treble.", "ch 2 is too short to turn for a tr. Use ch 4."),
    ("ch1 counts as a dc.", "ch 1 cannot count as a dc."),
    ("G-6 is listed as 6.0 mm.", "more than 1.5 mm"),
    ("13 stitches must be even.", "13 is odd, but the line says the count must be even."),
    ("12 stitches must be odd.", "12 is even, but the line says the count must be odd."),
    ("Put the marker in stitch 15 of a 12-st round.", "Stitch 15 is past a 12-stitch round."),
    ("Skip 12 sts of a 12-st row.", "Skip 12 does not fit on a 12-stitch row."),
    # Uses-none leftovers: steel, shown turns, written edge, inch marks.
    ("Steel hook 14 is larger than 1.", "A higher steel-hook number is smaller, not larger."),
    ("Turning chain: 1, then dc.", "ch 1 is too short to turn for a dc. Use ch 3."),
    ("Turn then ch 1 for a dc.", "ch 1 is too short to turn for a dc. Use ch 3."),
    ("The count is written as 13 on a 12-stitch edge.", "Written count 13 does not match the 12-stitch edge."),
    ("A 12 stitch edge written as 13.", "Written count 13 does not match the 12-stitch edge."),
    ("Work sc2tog from 10 to 12 stitches.", "Decrease from 10 to 12 does not fall."),
    ("Work 2 sc in each from 12 to 10 stitches.", "Increase from 12 to 10 does not rise."),
    ('The square is 5" = 5 cm.', "5 inches is not 5 cm. The line copies the same number."),
    # Has-one leftovers: listed hooks, moves, ranges, fits, multiples.
    ("G-6 listed 6.0 mm.", "more than 1.5 mm"),
    ("Increase down from 12 to 10 stitches.", "Increase from 12 to 10 does not rise."),
    ("Decrease up from 10 to 12 stitches.", "Decrease from 10 to 12 does not fall."),
    ("Rounds run from 9 back to 3.", "Rounds 9-3 run backwards."),
    ("Work from rnd 9 back to rnd 3.", "Rounds 9-3 run backwards."),
    ("Place the eyes 12 sts apart; the round has 10 sts.", "Eyes 12 stitches apart do not fit on a 10-stitch round."),
    ("Marker in stitch 15 where the round is 12 stitches.", "Stitch 15 is past a 12-stitch round."),
    ("Skip 12 where the row is 12 sts.", "Skip 12 does not fit on a 12-stitch row."),
    ("A multiple of 4 but the count is 13.", "13 is not divisible by 4."),
    ("An even number is required and the count is 13.", "13 is odd, but the line says the count must be even."),
    ("Work sc2tog 10 to 12.", "Decrease from 10 to 12 does not fall."),
    # Word-order leftovers: grows/shrinks phrasings, claimed multiples.
    ("Note: decrease grows, 10 to 12.", "Decrease from 10 to 12 does not fall."),
    ("13 is not a multiple, it is claimed as a multiple of 4.", "13 is not divisible by 4."),
    ("Skip 12 sts; the row is 12 stitches.", "Skip 12 does not fit on a 12-stitch row."),
    # Final-same leftovers: drops/grows, steel-called, yo, fits, ranges.
    ("Note: increase drops, 12 to 10.", "Increase from 12 to 10 does not rise."),
    ("The decrease goes up, 10 to 12.", "Decrease from 10 to 12 does not fall."),
    ("Steel 14 is called bigger than 1.", "A higher steel-hook number is smaller, not larger."),
    ("Do yo and under for the same stitch.", "Yarn over and yarn under cannot be the same stitch."),
    ("Skip 12 stitches on a row of 12.", "Skip 12 does not fit on a 12-stitch row."),
    ("Eyes are 12 apart on 10 stitches.", "Eyes 12 stitches apart do not fit on a 10-stitch round."),
    ("Set pm in stitch 15 where the round has 12 stitches.", "Stitch 15 is past a 12-stitch round."),
    ("13 stitches, said to be a multiple of 4.", "13 is not divisible by 4."),
    ("An odd count is required; the number is 12.", "12 is even, but the line says the count must be odd."),
    ("An even count is needed; the number is 13.", "13 is odd, but the line says the count must be even."),
    ("Rounds run 9 back down to 3.", "Rounds 9-3 run backwards."),
    ("Rows go from 9 back down to 3.", "Rows 9-3 run backwards."),
    ("5 in equals 5 cm.", "5 inches is not 5 cm. The line copies the same number."),
    ("Magic ring plus ch 12 to start.", "A piece cannot start with both a magic ring and a chain ring."),
    ("Change from color B back to color B at the join.", "Changing from Color B to Color B is not a color change."),
]

ALL_FLAGGED = (
    NONE_TAIL_CASES
    + ABBREV_CASES
    + GLUED_CASES
    + USES_NONE_CASES
    + HAS_ONE_CASES
    + WORD_ORDER_CASES
    + FINAL_SAME_CASES
    + SMALL_HELPER_CASES
    + ROUND2_CASES
)


@pytest.mark.parametrize(("line", "needle"), ALL_FLAGGED)
def test_variant_wording_flagged(line, needle):
    _flagged(line, needle)


def test_corrected_counts_as_stays_clean():
    _clean("ch 3 counts as a dc.", "cannot count as")


def test_valid_glued_counts_as_stays_clean():
    _clean("ch3 counts as a dc.", "cannot count as")


def test_correct_hook_size_stays_clean():
    _clean("Hook: H/8 (5 mm).", "more than 1.5 mm")


def test_correct_weight_number_stays_clean():
    _clean("Yarn: worsted (4).", "category")


def test_true_steel_statement_stays_clean():
    _clean("Steel 1 is larger than steel 14.", "higher steel-hook")


def test_sufficient_turn_chain_stays_clean():
    _clean("ch 4, turn, dc in the next stitch.", "too short to turn")


def test_phrase_message_fallback_returns_needle():
    item = Phrase(
        slug="brand_new_rule",
        title="T",
        how="h",
        what="w",
        wrong="x",
        corrected="y",
        needle="the default needle",
    )
    assert _phrase_message(item) == "the default needle"


def test_phrase_message_special_slug():
    item = Phrase(
        slug="star_one",
        title="T",
        how="h",
        what="w",
        wrong="x",
        corrected="y",
        needle="unused",
    )
    assert _phrase_message(item) == "A star stitch of 1 cannot make a star."


# Hook labels resolved against the Craft Yarn Council table (span.py
# _hook_gap_match): bare dual labels "M/N"/"N/P" resolve by prefix to the
# suffixed keys "M/N-13"/"N/P-15" (Round 12), while a label with no table
# entry in any form stays silent instead of inventing a size.
def test_hook_unknown_slash_label_is_silent():
    _clean("Hook: M/N (9 mm)", "Craft Yarn Council")


def test_hook_unknown_suffixed_label_is_silent():
    _clean("Hook: K-99 (20 mm)", "Craft Yarn Council")


def test_hook_known_slash_digit_label_still_flagged():
    _flagged("Hook: B/1 (9 mm)", "Hook B/1 is written as 9 mm")


def test_hook_bare_dual_label_resolves_nominal():
    # "M/N" and "N/P" are tabled as "M/N-13" (9 mm) and "N/P-15" (10 mm);
    # the bare dual label must resolve to those nominals and flag a gap.
    _flagged("Hook: M/N (20 mm)", "Hook M/N is written as 20 mm")
    _flagged("Hook: N/P (20 mm)", "Hook N/P is written as 20 mm")
