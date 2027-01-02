from pathlib import Path

import pytest

from crochet_checker.axioms import verify_pattern_axioms
from crochet_checker.axioms.types import AxiomStatus

REPO_ROOT = Path(__file__).resolve().parents[2]


def _text(name: str) -> str:
    return (REPO_ROOT / "examples" / name).read_text(encoding="utf-8")


def _by_id(proof):
    return {r.axiom_id: r for r in proof.results}


def test_good_amigurumi_proves():
    proof = verify_pattern_axioms(_text("amigurumi.txt"))
    assert proof.status == "PROVED"
    assert proof.failed == 0
    assert proof.inconclusive == 0
    # No error-level axiom may fail.
    for r in proof.results:
        if r.severity == "error":
            assert r.status == AxiomStatus.PROVED.value, r.axiom_id


def test_broken_pattern_fails():
    proof = verify_pattern_axioms(_text("intentionally_broken_pattern.txt"))
    assert proof.status == "FAILED"
    by = _by_id(proof)
    # Round 3 "(sc, inc) x 7 (18)" produces 21, not 18 -> stated-count mismatch.
    assert by["AX.GENERIC.STATED_MATCH"].status == AxiomStatus.FAILED.value
    # It also needs 14 base loops in round 3 but only 12 exist -> unreachable.
    assert by["AX.GENERIC.REACHABLE"].status == AxiomStatus.FAILED.value


def test_closure_warns_on_unclosed_sphere():
    # Keep this count-valid but unclosed example inline: the public
    # mini_sphere fixture is intentionally count-invalid on the PR branch.
    text = (
        "Round 1: 6 sc into magic ring (6)\n"
        "Round 2: inc x 6 (12)\n"
        "Round 3: (sc, inc) x 6 (18)\n"
        "Round 4: (2 sc, inc) x 6 (24)\n"
        "Round 5: (3 sc, inc) x 6 (30)\n"
        "Round 6: (4 sc, inc) x 6 (36)\n"
        "Round 7: (4 sc, dec) x 6 (30)\n"
        "Round 8: (3 sc, dec) x 6 (24)\n"
        "Round 9: (2 sc, dec) x 6 (18)\n"
        "Round 10: (sc, dec) x 6 (12)\n"
    )
    proof = verify_pattern_axioms(text)
    by = _by_id(proof)
    assert by["AX.CROCHET.CLOSURE.CLOSED"].status == AxiomStatus.FAILED.value
    assert by["AX.CROCHET.CLOSURE.CLOSED"].severity == "warning"
    # A warning-level failure must not make the whole proof ERROR-class FAILED
    # unless an error axiom also fails; here it is a warning-only situation.
    assert proof.status in ("PROVED_WITH_WARNINGS", "INCONCLUSIVE")


def test_machine_log_records_every_step():
    proof = verify_pattern_axioms(_text("amigurumi.txt"))
    assert proof.machine_log
    assert any("Round 1" in line for line in proof.machine_log)
    assert any("feasible" in line for line in proof.machine_log)


def test_small_closed_shape_is_constructible():
    text = (
        "Round 1: 6 sc into magic ring (6)\n"
        "Round 2: inc x 6 (12)\n"
        "Round 3: sc in each st around (12)\n"
        "Round 4: dec x 6 (6)\n"
    )
    proof = verify_pattern_axioms(text)
    assert proof.status in ("PROVED", "PROVED_WITH_WARNINGS")
    assert proof.failed == 0


def test_unparseable_text_yields_no_proof_not_a_crash():
    # Text the parser cannot turn into steps yields a NO_AXIOMS proof instead of
    # raising -- there is simply nothing to verify.
    proof = verify_pattern_axioms("this is not a pattern at all @@@")
    assert proof.status == "NO_AXIOMS"
    assert proof.proved == 0
    assert proof.failed == 0


def test_restarted_row_numbering_is_traced_as_a_new_piece():
    """Two alternative tables numbered Row 1-4 in one section are two pieces.

    NS-17's layered ears offer a complete (4-row) and a longer alternative
    table, both numbered from Row 1.  The second table is a fresh foundation,
    not a continuation of the first table's ending count, so no error-level
    axiom may fail.  The canonical engine splits on the same convention.
    """
    text = (
        "#### 1. Ears - make 2\n\n"
        "| Row | Instruction | Sts |\n|---|---|---|\n"
        "| Row 1 | ch 7, sc 6 starting in 2nd ch from hook | (6) |\n"
        "| Row 2 | ch 1, turn, dec, 2 sc, dec | (4) |\n"
        "| Row 3 | ch 1, turn, sc in each of the 4 sts | (4) |\n"
        "| Row 4 | ch 1, turn, dec x 2 | (2) |\n\n"
        "For the longer ear, use this table instead.\n\n"
        "| Row | Instruction | Sts |\n|---|---|---|\n"
        "| Row 1 | ch 8, sc 7 starting in 2nd ch from hook | (7) |\n"
        "| Row 2 | ch 1, turn, dec, 3 sc, dec | (5) |\n"
        "| Row 3 | ch 1, turn, sc in each of the 5 sts | (5) |\n"
        "| Row 4 | ch 1, turn, dec, sc, dec | (3) |\n\n"
        "#### 2. Body\n\n"
        "| Rnd | Instruction | Sts |\n|---|---|---|\n"
        "| R1 | 6 sc in MR | (6) |\n"
        "| R2 | inc in each st around | (12) |\n"
    )
    proof = verify_pattern_axioms(text)
    assert proof.status != "FAILED"
    assert not any(
        r.status == AxiomStatus.FAILED.value and r.severity == "error"
        for r in proof.results
    ), [(r.axiom_id, r.derivation[:1]) for r in proof.results if r.status == "failed"]


def test_restart_split_keeps_a_continuous_table_whole():
    """A table whose numbering simply continues is not split."""
    from crochet_checker.axioms.trace import _segment_items
    from types import SimpleNamespace

    items = [SimpleNamespace(row_number=n, instructions=[], source_text=f"Row {n}")
             for n in (1, 2, 3, 4)]
    assert len(_segment_items(items, is_round=False)) == 1
    restarted = items + [SimpleNamespace(row_number=n, instructions=[], source_text=f"Row {n}")
                         for n in (1, 2)]
    groups = _segment_items(restarted, is_round=False)
    assert len(groups) == 2
    assert [i.row_number for i in groups[1]] == [1, 2]
