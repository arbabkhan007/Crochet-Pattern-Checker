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
    assert result["false_error_rate"] < 0.02
    assert result["missed_error_rate"] < 0.05
    assert result["n_correct"] >= 5
    assert result["n_broken"] >= 3
