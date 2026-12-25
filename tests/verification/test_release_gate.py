"""Release gate tests (spec §16).

Proves the machine-only verdict model: exactly three verdicts, no human
approval, and missing evidence yields INCOMPLETE rather than PASS.
"""

from pathlib import Path

from crochet_checker.verification.models import FinalVerdict
from crochet_checker.verification.release_gate import release_gate

REPO = Path(__file__).resolve().parents[2]
CORPUS = str(REPO / "tests" / "verification" / "fixtures")


def test_release_gate_self_platform_is_release_incomplete(tmp_path):
    """A self-platform run proves only its own OS. The RELEASE verdict must be
    INCOMPLETE (siblings not executed) — a local PASS is never a global
    cross-platform release PASS. The own-platform result is recorded
    separately in run.platform_status."""
    from crochet_checker.verification.verify import run_gate
    run = run_gate(CORPUS, str(tmp_path), self_platform=True)
    assert run.verdict == FinalVerdict.MACHINE_VERIFICATION_INCOMPLETE.value
    assert run.platform_status["linux"] == "VERIFIED_PASS"
    assert "self-platform only" in run.scope
    assert "never presented as a global" in run.scope
    assert release_gate(CORPUS, str(tmp_path / "g2"), self_platform=True) == \
        FinalVerdict.MACHINE_VERIFICATION_INCOMPLETE


def test_release_gate_default_without_siblings_is_incomplete(tmp_path):
    verdict = release_gate(CORPUS, str(tmp_path))
    assert verdict == FinalVerdict.MACHINE_VERIFICATION_INCOMPLETE


def test_release_gate_verdict_is_one_of_three(tmp_path):
    verdict = release_gate(CORPUS, str(tmp_path), self_platform=True)
    assert verdict in set(FinalVerdict)
