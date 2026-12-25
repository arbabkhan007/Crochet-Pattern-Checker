"""Independent-reference no-skip accounting tests (V2 P0-1).

A status disagreement must never disappear from the denominator without an
explicit, documented reason. Every corpus fixture lands in exactly one bucket
and the stage asserts:

    corpus = matching + divergent + unsupported + unexecuted
             + reference_errors + engine_crashes

- both executed -> complete normalized comparison; any disagreement FAILs
- both UNSUPPORTED -> recorded, excluded from agreement, never a match
- both rejected identically -> unexecuted (never a verified match)
- one-sided / classification mismatch -> genuine divergence, FAILs
- reference crash -> INCOMPLETE; engine crash -> FAIL
"""

from __future__ import annotations

import json
import shutil
from datetime import datetime, timezone
from pathlib import Path

import pytest

import crochet_checker.verification.verify as vmod
from crochet_checker.verification.models import AXIOM_VERSION, ENGINE_VERSION
from crochet_checker.verification.reference import verify_independent
from crochet_checker.verification.verify import VerificationRun, _stage_independent

REPO = Path(__file__).resolve().parents[2]
CORPUS = REPO / "tests" / "verification" / "fixtures"


def _run(corpus_dir: str) -> VerificationRun:
    return VerificationRun(
        timestamp=datetime.now(timezone.utc).isoformat(),
        engine_version=ENGINE_VERSION, axiom_version=AXIOM_VERSION,
        corpus_dir=corpus_dir)


def _stage(corpus_dir: Path, monkeypatch) -> VerificationRun:
    run = _run(str(corpus_dir))
    _stage_independent(run, str(corpus_dir))
    return run


def _summary(run: VerificationRun) -> dict:
    c = run.counts
    return {k: c[k] for k in (
        "independent_corpus", "independent_fully_compared",
        "independent_agree", "independent_divergent",
        "independent_unsupported", "independent_unexecuted",
        "independent_reference_errors", "independent_engine_crashes")}


def _check(run: VerificationRun):
    checks = [c for c in run.checks if c.name == "reference_agreement"]
    assert len(checks) == 1
    return checks[0]


def test_real_corpus_buckets_all_fixtures_and_passes(monkeypatch):
    """Full corpus: every fixture accounted for, zero divergences, buckets sum
    to the corpus size, and unsupported/both-reject fixtures are recorded but
    never counted as matches."""
    run = _stage(CORPUS, monkeypatch)
    s = _summary(run)
    total = len(list(CORPUS.glob("*.json")))
    assert s["independent_corpus"] == total == 42
    bucket_sum = (s["independent_agree"] + s["independent_divergent"]
                  + s["independent_unsupported"] + s["independent_unexecuted"]
                  + s["independent_reference_errors"]
                  + s["independent_engine_crashes"])
    assert bucket_sum == total, s
    assert s["independent_divergent"] == 0, s
    assert s["independent_reference_errors"] == 0
    assert s["independent_engine_crashes"] == 0
    # agreement only ever counts fully-compared matches
    assert s["independent_agree"] <= s["independent_fully_compared"] <= total
    assert s["independent_unsupported"] >= 1  # fx_16 exists in corpus
    assert s["independent_unexecuted"] >= 1   # malformed fixtures exist
    chk = _check(run)
    assert chk.status == "PASS", (chk.status, chk.detail)
    # every exclusion/disagreement carries an explicit reason
    records = json.loads(run.counts["independent_disagreements"])
    assert records, "exclusions must be recorded"
    for r in records:
        assert r.get("detail"), r


def test_one_sided_disagreement_is_divergent_and_fails(tmp_path, monkeypatch):
    """Engine executes, reference rejects -> genuine disagreement: recorded,
    counted, and the stage FAILS. It never silently leaves the denominator."""
    good = CORPUS / "fx_01_positive_basic.json"
    if not good.exists():
        good = sorted(CORPUS.glob("*.json"))[0]
    shutil.copy(good, tmp_path / good.name)

    real = vmod.verify_independent

    def fake(text, pid="x"):
        if pid == json.loads(good.read_text())["fixture_id"]:
            # reference rejects what the engine executes
            return real("R1: [broken", pid=pid)
        return real(text, pid=pid)

    monkeypatch.setattr(vmod, "verify_independent", fake)
    run = _stage(tmp_path, monkeypatch)
    s = _summary(run)
    assert s["independent_divergent"] == 1, s
    assert s["independent_agree"] == 0
    assert s["independent_unexecuted"] == 0  # not bucketable as agreement
    assert s["independent_corpus"] == 1      # denominator intact
    assert _check(run).status == "FAIL"
    records = json.loads(run.counts["independent_disagreements"])
    assert any(r["kind"] == "one-sided" for r in records), records


def test_full_comparison_mismatch_fails(tmp_path, monkeypatch):
    """Both execute but normalized outputs disagree -> divergent + FAIL."""
    good = sorted(CORPUS.glob("*.json"))[0]
    shutil.copy(good, tmp_path / good.name)

    real = vmod.verify_independent

    def fake(text, pid="x"):
        res = real(text, pid=pid)
        res.ending_count = (res.ending_count or 0) + 1  # tamper the trace
        return res

    monkeypatch.setattr(vmod, "verify_independent", fake)
    run = _stage(tmp_path, monkeypatch)
    s = _summary(run)
    assert s["independent_divergent"] == 1, s
    assert s["independent_fully_compared"] == 1
    assert s["independent_agree"] == 0
    assert _check(run).status == "FAIL"
    records = json.loads(run.counts["independent_disagreements"])
    assert any(r["kind"] == "full-comparison" for r in records), records


def test_reference_crash_is_incomplete_not_silent(tmp_path, monkeypatch):
    """A reference crash is unaccounted evidence -> INCOMPLETE, never a pass."""
    good = sorted(CORPUS.glob("*.json"))[0]
    shutil.copy(good, tmp_path / good.name)

    def boom(text, pid="x"):
        raise RuntimeError("reference exploded")

    monkeypatch.setattr(vmod, "verify_independent", boom)
    run = _stage(tmp_path, monkeypatch)
    s = _summary(run)
    assert s["independent_reference_errors"] == 1, s
    assert s["independent_agree"] == 0
    assert _check(run).status == "INCOMPLETE"
    records = json.loads(run.counts["independent_disagreements"])
    assert any(r["kind"] == "reference-crash" for r in records), records


def test_both_unsupported_recorded_never_counted_as_agreement(
        tmp_path, monkeypatch):
    """fx_16: both engines UNSUPPORTED -> bucket 'unsupported', excluded from
    agreement per rule (4), explicitly recorded, denominator intact."""
    fx = CORPUS / "fx_16_unsupported.json"
    if not fx.exists():
        pytest.skip("fx_16 corpus fixture not present")
    shutil.copy(fx, tmp_path / fx.name)
    run = _stage(tmp_path, monkeypatch)
    s = _summary(run)
    assert s["independent_unsupported"] == 1, s
    assert s["independent_agree"] == 0          # never agreement
    assert s["independent_fully_compared"] == 0
    assert s["independent_corpus"] == 1         # denominator intact
    assert _check(run).status == "PASS"         # recorded exclusion, not a failure
    records = json.loads(run.counts["independent_disagreements"])
    assert any(r["kind"] == "both-unsupported" and "rule 4" in r["detail"]
               for r in records), records


def test_both_reject_identically_bucketed_unexecuted(tmp_path, monkeypatch):
    """Both engines reject with the same classification -> 'unexecuted':
    agreement on rejection, but never a verified match."""
    fx = CORPUS / "fx_63_malformed_bracket.json"
    if not fx.exists():
        fx = CORPUS / "fx_64_malformed_token.json"
    if not fx.exists():
        pytest.skip("malformed corpus fixture not present")
    shutil.copy(fx, tmp_path / fx.name)
    run = _stage(tmp_path, monkeypatch)
    s = _summary(run)
    assert s["independent_unexecuted"] == 1, s
    assert s["independent_agree"] == 0
    assert s["independent_divergent"] == 0
    assert _check(run).status == "PASS"
    records = json.loads(run.counts["independent_disagreements"])
    assert any(r["kind"] == "both-reject-agree" for r in records), records


def test_rejection_classification_mismatch_fails(tmp_path, monkeypatch):
    """Both reject, but with different status/classification -> divergence."""
    fx = CORPUS / "fx_63_malformed_bracket.json"
    if not fx.exists():
        pytest.skip("malformed corpus fixture not present")
    shutil.copy(fx, tmp_path / fx.name)

    real = vmod.verify_independent

    def fake(text, pid="x"):
        res = real(text, pid=pid)
        res.status = "UNSUPPORTED"  # disagree about WHY the input is rejected
        return res

    monkeypatch.setattr(vmod, "verify_independent", fake)
    run = _stage(tmp_path, monkeypatch)
    s = _summary(run)
    assert s["independent_divergent"] == 1, s
    assert s["independent_unexecuted"] == 0
    assert _check(run).status == "FAIL"
    records = json.loads(run.counts["independent_disagreements"])
    assert any(r["kind"] == "rejection-mismatch" for r in records), records


def test_engine_crash_fails_and_stays_accounted(tmp_path, monkeypatch):
    """An engine crash is never an agreement: counted, FAIL, denominator
    intact."""
    good = sorted(CORPUS.glob("*.json"))[0]
    shutil.copy(good, tmp_path / good.name)

    real = vmod.verify_text

    def boom(text, pid="x"):
        raise RuntimeError("engine exploded")

    monkeypatch.setattr(vmod, "verify_text", boom)
    run = _stage(tmp_path, monkeypatch)
    s = _summary(run)
    assert s["independent_engine_crashes"] == 1, s
    assert s["independent_corpus"] == 1  # fixture still in the denominator
    assert _check(run).status == "FAIL"
