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
