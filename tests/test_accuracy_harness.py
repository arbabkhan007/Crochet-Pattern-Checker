"""Phase 1.4 harness check on the labelled examples that ship in the repo.

This measures rates on the small labelled set only (see
tools/measure_accuracy.py). The Phase 1.3 goal — 50+ permission-cleared
real-world patterns with crocheter-marked true errors — still needs
human-sourced patterns; adding them means extending LABELS there.
"""

import importlib.util
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    "measure_accuracy", REPO / "tools" / "measure_accuracy.py"
)
measure_accuracy = importlib.util.module_from_spec(spec)
spec.loader.exec_module(measure_accuracy)


def test_labelled_set_covers_required_categories():
    result = measure_accuracy.measure()
    assert measure_accuracy.REQUIRED_CATEGORIES <= result["categories"]


def test_accuracy_within_targets_on_labelled_set():
    result = measure_accuracy.measure()
    # Targets from the plan: false errors < 2%, missed errors < 5%.
    # With the current small labelled set these assert zero false
    # errors on correct patterns and zero missed broken patterns.
    # Rates now score BOTH engines: a correct pattern failed by either
    # engine is a false error; a broken pattern passed by either
    # engine (or flagged on the wrong lines) is a miss.
    assert result["false_error_rate"] < 0.02
    assert result["missed_error_rate"] < 0.05
    assert result["n_correct"] >= 5
    assert result["n_broken"] >= 3
    assert result["all_ok"] is True


def test_every_example_file_is_labelled_and_runs_both_engines():
    # Every top-level examples/*.txt must be labelled (no example may
    # silently escape measurement), and both engines must produce a
    # verdict for it that agrees with its label.
    example_files = sorted(p.name for p in measure_accuracy.EXAMPLES.glob("*.txt"))
    assert example_files == sorted(measure_accuracy.LABELS)
    result = measure_accuracy.measure()
    by_name = {row[0]: row for row in result["rows"]}
    for name in example_files:
        row = by_name[name]
        _name, label, _category, legacy, canonical, _ok, *_rest = row
        assert legacy != "MISSING" and canonical != "MISSING", name
        if label == "correct":
            assert legacy != "ERROR", (name, legacy)
            assert canonical == "VERIFIED_PASS", (name, canonical)
        elif label == "broken":
            assert legacy == "ERROR", (name, legacy)
            assert canonical == "VERIFIED_FAIL", (name, canonical)
        else:  # partial: honestly undecided, never a clean pass
            assert legacy == "NEEDS_REVIEW", (name, legacy)
            assert canonical != "VERIFIED_PASS", (name, canonical)


def test_broken_patterns_flag_expected_error_lines():
    result = measure_accuracy.measure()
    for row in result["rows"]:
        name, label, _category, _legacy, _canonical, _ok, legacy_lines, canonical_lines, lines_ok = row
        if label != "broken":
            continue
        expected = set(measure_accuracy.LABELS[name][2])
        assert expected, name  # broken patterns must carry expected lines
        # Each engine flags every expected line (downstream cascade
        # lines are allowed, earlier lines are not).
        assert expected <= set(legacy_lines), (name, legacy_lines)
        assert expected <= set(canonical_lines), (name, canonical_lines)
        assert lines_ok is True, name


def test_needs_review_rate_is_reported():
    result = measure_accuracy.measure()
    # ns16_mini_stocking is the one labelled pattern whose counts the
    # legacy validator cannot fully calculate from the text.
    assert result["n_partial"] == 1
    assert result["n_needs_review"] == 1
    assert result["needs_review_rate"] == 1 / len(result["rows"])
