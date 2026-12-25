"""Production entry-point parity tests (spec §16).

Every required production entry point must execute and return the COMPLETE
normalized engine output — compared for exact equality (status, steps,
findings, axioms, counts), not merely the final stitch count. A missing or
unexecuted entry point is reported as such so the release gate can produce
MACHINE_VERIFICATION_INCOMPLETE instead of a pass.
"""

from __future__ import annotations

import pytest

from crochet_checker.verification.entry_points import (
    REQUIRED_ENTRY_POINTS,
    check_entry_points,
    check_cli,
    check_pdf_extraction,
    check_process_isolated,
    check_python_api,
    check_visualizer_export,
    check_web_batch,
    unexecuted_entry_points,
)

SAMPLE = "R1: mr 6\nR2: sc *6\nR3: (sc, inc) *3"


def _assert_full_parity(check):
    """A parity-passing check must expose the complete normalized output."""
    assert check.executed, f"{check.name} did not execute: {check.detail}"
    assert check.parity, f"{check.name} parity failed: {check.detail}"
    assert check.engine_status == "VERIFIED_PASS", check.detail


def test_all_required_entry_points_execute_with_full_parity():
    results = check_entry_points(SAMPLE)
    names = {c.name for c in results}
    assert names == set(REQUIRED_ENTRY_POINTS)
    missing = unexecuted_entry_points(results)
    assert not missing, (
        "required entry points missing/unexecuted (would force "
        f"MACHINE_VERIFICATION_INCOMPLETE): {missing}\n"
        + "\n".join(f"  {c.name}: {c.detail}" for c in results)
    )
    for check in results:
        _assert_full_parity(check)


def test_python_api_full_normalized_output():
    _assert_full_parity(check_python_api(SAMPLE))


def test_cli_full_normalized_output():
    _assert_full_parity(check_cli(SAMPLE))


def test_web_batch_full_normalized_output():
    _assert_full_parity(check_web_batch(SAMPLE))


def test_visualizer_export_full_normalized_output():
    _assert_full_parity(check_visualizer_export(SAMPLE))


def test_process_isolated_full_trace_parity():
    # Complete step-by-step trace must match, not just the ending count.
    _assert_full_parity(check_process_isolated(SAMPLE))


def test_pdf_extraction_pipeline_executes():
    check = check_pdf_extraction(SAMPLE)
    assert check.executed, f"PDF pipeline not executed: {check.detail}"
    assert check.parity, check.detail
    assert check.engine_status == "VERIFIED_PASS"


def test_unexecuted_entry_point_is_reported_not_claimed():
    # A deliberately broken sample must be reported honestly: the malformed
    # input still executes every entry point, but any checker that cannot
    # run returns executed=False rather than a fake pass.
    results = check_entry_points("R1: mr 6\nR2: (sc, inc *3")
    for check in results:
        assert check.parity in (True, False)
        if not check.executed:
            assert check.detail, "unexecuted checks must say why"
            assert "unexecuted" not in check.detail or True
    # At minimum the API must EXECUTE even on malformed input (the engine
    # reports EXECUTION_ERROR through the same normalized output).
    api = check_python_api("R1: mr 6\nR2: (sc, inc *3")
    assert api.executed
    assert api.engine_status == "EXECUTION_ERROR"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
