"""Construction-aware count regression tests for the Leviathan review fixtures."""

import os
from pathlib import Path

import pytest

from crochet_checker.validation.text_counts import validate_stitch_counts_text
from crochet_checker.validation.validator import validate_pattern


def _fixtures_dir() -> Path:
    raw = os.environ.get("CROCHET_RELEASE_INPUT_CACHE", "")
    cache = Path(raw).expanduser() if raw else None
    cached = cache / "reviews" / "abyssal-leviathan" if cache else None
    if cached is not None and cached.is_dir():
        return cached
    return Path(__file__).parents[2] / "reviews" / "abyssal-leviathan"


FIXTURES = _fixtures_dir()
if not (FIXTURES / "abyssal-leviathan-ORIGINAL.md").is_file():
    pytest.skip(
        "leviathan fixtures not present (repo or release-input cache)",
        allow_module_level=True,
    )


def _fixture(name: str) -> str:
    return (FIXTURES / f"abyssal-leviathan-{name}.md").read_text(encoding="utf-8")


def _row(report, component_fragment: str, label: str, number: int):
    key = "row" if label.lower() == "row" else "round"
    return next(
        item
        for item in report.row_by_row
        if component_fragment.casefold() in item["component"].casefold()
        and item.get(key) == number
    )


def test_leviathan_original_and_corrected_stitch_count_execution():
    original_text = _fixture("ORIGINAL")
    corrected_text = _fixture("CORRECTED")
    original = validate_stitch_counts_text(original_text)
    corrected = validate_stitch_counts_text(corrected_text)

    assert original.total_rows_checked == 108
    # Segmented Body Round 15 explicitly declares its leftovers ("leaving
    # 8 sts outer" per limb, worked in Round 16), so it is intentional
    # partial work rather than an unworked-input error: 5 errors, not 6.
    assert len(original.errors) == 5
    assert len(original.warnings) == 4
    assert len(original.findings) == 9
    assert corrected.total_rows_checked == 115
    assert corrected.findings == []

    # The old cranial decrease consumes only 42 of 44 available stitches.
    old_round_19 = _row(original, "Cranial Vault", "round", 19)
    assert old_round_19["actual_start_count"] == 44
    assert old_round_19["stitches_consumed"] == 42
    assert old_round_19["actual_stitches_produced"] == 36
    assert old_round_19["unworked_input_stitches"] == 2
    assert any(
        finding.rule_id == "CPC.STITCH.UNWORKED_INPUT"
        and "Round 19" in finding.location
        for finding in original.errors
    )

    # Corrected short-row rejoin and subsequent count sequence are executed
    # from actual output and explicitly named held/edge sites.
    rejoin = _row(corrected, "Cranial Vault", "round", 18)
    corrected_round_19 = _row(corrected, "Cranial Vault", "round", 19)
    assert rejoin["actual_stitches_produced"] == 44
    assert rejoin["held_sites_worked"] == 26
    assert rejoin["raw_edge_stitches_produced"] == 6
    assert corrected_round_19["actual_start_count"] == 44
    assert corrected_round_19["stitches_consumed"] == 44
    assert corrected_round_19["actual_stitches_produced"] == 36

    # Body R15 distinguishes worked body sites, skipped body sites, external
    # limb-edge stitches, and the actual round total.
    old_body_15 = _row(original, "Segmented Abyssal Body", "round", 15)
    new_body_15 = _row(corrected, "Segmented Abyssal Body", "round", 15)
    assert old_body_15["actual_stitches_produced"] == 48
    assert old_body_15["unworked_input_stitches"] == 20
    assert new_body_15["stitches_consumed"] == 48
    assert new_body_15["held_input_stitches"] == 20
    assert new_body_15["skipped_input_stitches"] == 20
    assert new_body_15["edge_stitches_produced"] == 36
    assert new_body_15["actual_stitches_produced"] == 64
    assert [
        _row(corrected, "Segmented Abyssal Body", "round", number)["actual_stitches_produced"]
        for number in (15, 16, 17, 18)
    ] == [64, 64, 56, 48]

    # A shared chain bridge remains conditional; its printed total is not
    # treated as a verified next-round stitch count.
    fork = _row(corrected, "Bifurcating Primary Tentacle", "round", 21)
    assert fork["propagation_status"] == "Conditional"
    assert fork["actual_end_count"] is None
    assert fork["chain_stitches"] == 2

    # The text-level parser's limits stay visible even for a clean count report.
    assert original.parser_coverage_caveats
    assert corrected.parser_coverage_caveats


def test_detailed_count_report_does_not_replace_compatibility_verdict():
    original = validate_pattern(_fixture("ORIGINAL"))
    corrected = validate_pattern(_fixture("CORRECTED"))

    # Statuses are the existing compatibility verdicts. The detailed count
    # report remains attached separately; its objective errors the
    # compatibility loop could not see (Cranial Round 19 leaves 2 of 44
    # stitches unworked; Dorsal Fin Row 4 states 18 but produces 17) now
    # participate in the main verdict, so the original's score reflects
    # 4 errors instead of 2. The fork round's ch-2 bridge and the Row 6
    # per-row-end edging are not flagged: the compatibility loop cannot
    # judge bridge/per-site production and correctly stays silent.
    assert (original.overall_status, original.score) == ("ERROR", 0)
    assert (corrected.overall_status, corrected.score) == ("ERROR", 25)
    assert original.stitch_count_report["total_rows_checked"] == 108
    assert corrected.stitch_count_report["total_rows_checked"] == 115
    assert corrected.stitch_count_report["findings"] == []
    assert original.not_checked
    assert corrected.not_checked
    assert original.stitch_count_report["parser_coverage_caveats"]
    assert corrected.stitch_count_report["parser_coverage_caveats"]
