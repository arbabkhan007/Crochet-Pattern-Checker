"""Adversarial benchmark corpus tests (spec §13).

Runs the independently-authored benchmarks/ corpus through the canonical
engine via verify_corpus. Expected values are hand-derived; the corpus
passes only when the engine reproduces them. Ambiguous fixtures are checked
against the ambiguity classifier.
"""

import json
from pathlib import Path

from crochet_checker.semantic.ambiguity import classify_text
from crochet_checker.verification.corpus import verify_corpus
from crochet_checker.verification.models import Status

REPO = Path(__file__).resolve().parents[2]
BENCH = REPO / "benchmarks"


def test_positive_corpus_all_pass():
    report = verify_corpus(BENCH / "positive")
    assert report.present and report.readable
    assert report.fixture_count == 6
    assert report.overall == Status.VERIFIED_PASS.value, report.errors


def test_negative_corpus_all_correctly_fail():
    report = verify_corpus(BENCH / "negative")
    assert report.present and report.readable
    assert report.fixture_count == 7
    # Each negative fixture must be reproduced as its expected failure.
    assert report.overall == Status.VERIFIED_PASS.value, report.errors


def test_ambiguous_fixtures_classified():
    amb_dir = BENCH / "ambiguous"
    fixtures = sorted(amb_dir.glob("*.json"))
    assert len(fixtures) == 9
    for path in fixtures:
        data = json.loads(path.read_text())
        issues = classify_text(data["input"])
        got = {i.classification.value for i in issues}
        for expected in data["expected_classifications"]:
            assert expected in got, f"{data['fixture_id']}: expected {expected}, got {got}"
        # Forbidden classifications (false-positive regressions).
        for forbidden in data.get("forbidden_classifications", []):
            assert forbidden not in got, (
                f"{data['fixture_id']}: forbidden { forbidden} present in {got}"
            )
        # Ambiguous fixtures must never be classified as confirmed errors.
        assert "CONFIRMED_ERROR" not in got
        # Every issue must preserve source evidence.
        for issue in issues:
            assert issue.evidence, f"{data['fixture_id']}: issue without evidence"


def test_manifest_matches_files():
    manifest = json.loads((BENCH / "manifests" / "manifest.json").read_text())
    on_disk = {
        json.loads(p.read_text())["fixture_id"]
        for p in BENCH.rglob("*.json")
        if "manifest" not in p.name
    }
    assert manifest["fixture_count"] == len(on_disk) == 22
    ids = {f["fixture_id"] for f in manifest["fixtures"]}
    assert ids == on_disk
    # Historical fixtures stay explicitly reported as missing.
    assert len(manifest["missing_historical_fixtures"]) == 5
