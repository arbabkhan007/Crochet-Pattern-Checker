"""Round-10 branch tests for public stages.py checkers.

Each test drives a public ``name(text) -> list[str]`` checker (or the
``StageReport`` status property) with realistic pattern prose and asserts the
exact diagnostic that branch produces. No production code is patched except
the single ``repeat_consumption`` parser-exception guard, where the production
parser is total (it never raises) — that test documents itself.
"""

from __future__ import annotations

import pytest

from crochet_checker.verification import stages


# ---------------------------------------------------------------------------
# StageReport.status (ERROR / PASS_WITH_WARNINGS / PASS)
# ---------------------------------------------------------------------------

def test_stage_report_status_error():
    report = stages.StageReport(errors=["boom"], warnings=["careful"])
    assert report.status == "ERROR"


def test_stage_report_status_pass_with_warnings():
    report = stages.StageReport(warnings=["careful"])
    assert report.status == "PASS_WITH_WARNINGS"


def test_stage_report_status_pass():
    assert stages.StageReport().status == "PASS"


# ---------------------------------------------------------------------------
# dialect_scope: US/UK mix with no declared dialect (line 275)
# ---------------------------------------------------------------------------

def test_dialect_scope_mixed_terms_undeclared():
    text = "Round 1: sc 6 (6)\nRound 2: htr 6 (6)\n"
    errors = stages.dialect_scope(text)
    assert any("mixes the US term 'sc'" in e and "UK term 'htr'" in e for e in errors), errors


def test_dialect_scope_single_dialect_clean():
    text = "Round 1: sc 6 (6)\nRound 2: sc 6 (6)\n"
    assert stages.dialect_scope(text) == []


# ---------------------------------------------------------------------------
# termination: forever repeat (lines 300-301)
# ---------------------------------------------------------------------------

def test_termination_repeat_forever():
    errors = stages.termination("Round 1: sc 6.\nRepeat forever.\n")
    assert any("does not terminate" in e for e in errors), errors


def test_termination_repeat_with_stop_clean():
    assert stages.termination("Repeat sc 6 until the piece measures 10 cm.\n") == []


# ---------------------------------------------------------------------------
# reachability: skip past the live stitches (line 355)
# ---------------------------------------------------------------------------

def test_reachability_skip_past_live():
    text = "Round 1: sc (6)\nRound 2: skip 9 stitches, sc in each remaining stitch.\n"
    errors = stages.reachability(text)
    assert any("Skip of 9" in e and "6 stitches still live" in e for e in errors), errors


def test_reachability_skip_within_live_clean():
    text = "Round 1: sc (6)\nRound 2: skip 2 stitches, sc in each remaining stitch.\n"
    assert stages.reachability(text) == []


# ---------------------------------------------------------------------------
# _piece_key singularisation rules (lines 391, 394, 396)
# ---------------------------------------------------------------------------

def test_piece_key_empty():
    assert stages._piece_key("") == ""
    assert stages._piece_key("   ") == ""


def test_piece_key_ies_to_y():
    assert stages._piece_key("berries") == "berry"
    assert stages._piece_key("Bodies") == "body"


def test_piece_key_ches_shes_sses():
    assert stages._piece_key("branches") == "branch"
    assert stages._piece_key("washes") == "wash"
    assert stages._piece_key("glasses") == "glass"


def test_piece_key_plain_and_ss_guard():
    assert stages._piece_key("ear") == "ear"
    assert stages._piece_key("glass") == "glass"  # -ss is not a plural s


# ---------------------------------------------------------------------------
# short_row_gap: worked >= perimeter leaves no gap (line 461)
# ---------------------------------------------------------------------------

def test_short_row_gap_no_gap_when_worked_covers_perimeter():
    assert stages.short_row_gap("Short rows: work 10 of 8 row-ends.\n") == []


def test_short_row_gap_flags_unstated_gap():
    errors = stages.short_row_gap("Short rows: work 6 of 10 row-ends.\n")
    assert any("leaves 4 row-ends unstated" in e for e in errors), errors


# ---------------------------------------------------------------------------
# chart_text: symbol missing from the legend (lines 504-505)
# ---------------------------------------------------------------------------

def test_chart_text_unknown_symbol():
    errors = stages.chart_text("Chart row: X V Q (3)\n")
    assert any("Chart symbol 'Q' is not in the legend" in e for e in errors), errors


def test_chart_text_known_symbols_clean():
    assert stages.chart_text("Chart row: X V X (3)\n") == []


# ---------------------------------------------------------------------------
# cinch_close: closing a zero-stitch round (line 583)
# ---------------------------------------------------------------------------

def test_cinch_close_zero_stitch_round():
    errors = stages.cinch_close("Round 1: sc (0)\nCinch shut.\n")
    assert any("cannot close a round of 0 stitches" in e for e in errors), errors


def test_cinch_close_normal_round_clean():
    assert stages.cinch_close("Round 1: sc (12)\nCinch shut.\n") == []


# ---------------------------------------------------------------------------
# closed_piece: stuffing after the piece is cinched shut (line 859)
# ---------------------------------------------------------------------------

def test_closed_piece_stuffing_after_close():
    # The close is mid-line (a bare "Cinch shut" line is a section break and
    # resets the state machine); stuffing on the NEXT line is post-close.
    text = "Round 1: sc (6)\nWork the last round, then cinch shut.\nStuff with fiberfill.\n"
    errors = stages.closed_piece(text)
    assert any("Cinch shut closed this piece" in e for e in errors), errors


def test_closed_piece_stuffing_same_line_after_close():
    text = "Round 1: sc (6)\nCinch shut. Stuff with fiberfill.\n"
    errors = stages.closed_piece(text)
    assert any("Cinch shut closed this piece" in e for e in errors), errors


def test_closed_piece_stuffing_before_close_clean():
    text = "Round 1: sc (6)\nStuff with fiberfill.\nCinch shut\n"
    assert stages.closed_piece(text) == []


# ---------------------------------------------------------------------------
# make_disagree: stop-keyword names are skipped (line 1095)
# ---------------------------------------------------------------------------

def test_make_disagree_skips_stop_keywords():
    # "Hook (make 2)" names the tool, not a piece: it must be skipped, and a
    # single consistent piece count must not produce an error.
    text = "Hook (make 2)\nHat (make 3)\n"
    assert stages.make_disagree(text) == []


def test_make_disagree_still_flags_piece_conflict():
    text = "Hat (make 2)\nHat (make 3)\n"
    errors = stages.make_disagree(text)
    assert any("written as make 2 and make 3" in e for e in errors), errors


# ---------------------------------------------------------------------------
# dropped_body: worked >= source leaves no gap (line 1288)
# ---------------------------------------------------------------------------

def test_dropped_body_no_gap_when_worked_covers_source():
    assert stages.dropped_body("Work 12 stitches from a 10-stitch body.\n") == []


def test_dropped_body_flags_unwritten_gap():
    errors = stages.dropped_body("Work 6 stitches from a 10-stitch body.\n")
    assert any("leaves 4 unwritten" in e for e in errors), errors


# ---------------------------------------------------------------------------
# incoming_cover: the missing stitches are explained by a written skip (1373)
# ---------------------------------------------------------------------------

def test_incoming_cover_skip_explains_difference():
    text = "Row 2: work on 10 stitches, (sc, inc) x3, skip 4.\n"
    assert stages.incoming_cover(text) == []


def test_incoming_cover_flags_unexplained_difference():
    text = "Row 2: work on 10 stitches, (sc, inc) x3.\n"
    errors = stages.incoming_cover(text)
    assert any("the repeat uses 6 of 10 stitches" in e for e in errors), errors


# ---------------------------------------------------------------------------
# _repeat_use: unrecognised parts are skipped; nothing found -> None
# (lines 1488, 1492)
# ---------------------------------------------------------------------------

def test_repeat_use_unrecognised_parts_skipped():
    assert stages._repeat_use("sc, turn", 2) == 2
    assert stages._repeat_use("sc, inc", 3) == 6


def test_repeat_use_nothing_recognised_returns_none():
    assert stages._repeat_use("turn chain", 2) is None
    assert stages._repeat_use("helper row", 3) is None


# ---------------------------------------------------------------------------
# _simple_repeat_count: a zero repeat count is not a simple repeat (line 1604)
# ---------------------------------------------------------------------------

def test_simple_repeat_count_zero_is_none():
    assert stages._simple_repeat_count("(sc) x0") is None


def test_simple_repeat_count_positive():
    assert stages._simple_repeat_count("(sc) x3") == 3


# ---------------------------------------------------------------------------
# repeat_consumption: a parser exception degrades the line to "unparsed"
# (lines 1666-1667). The production parser never raises on text input, so
# this guard can only be exercised with a raising stand-in parser; the test
# pins the guard's contract (checker must not crash the gate).
# ---------------------------------------------------------------------------

def test_repeat_consumption_survives_parser_exception(monkeypatch):
    import crochet_checker.parser.parser as parser_module

    class _RaisingParser:
        def _parse_instruction_text(self, body, line):
            raise ValueError("synthetic parser failure")

    monkeypatch.setattr(parser_module, "CrochetParser", _RaisingParser)
    text = "Round 1: sc (6)\nRound 2: (sc) x3 (6)\n"
    assert stages.repeat_consumption(text) == []


# ---------------------------------------------------------------------------
# spoken_counts: hook-letter fallback, written count, steel order
# (lines 2052, 2083, 2088)
# ---------------------------------------------------------------------------

def test_spoken_counts_hook_slash_fallback():
    # "P/Q" is a HOOKS key; the dashed form "P-Q" is checked first and only
    # the fallback "P/Q" finds the nominal size.
    nominal = stages.HOOKS["P/Q"]
    mm = nominal + 5
    text = f"Use hook P/Q ({mm:g} mm) for this pattern.\n"
    errors, _warnings = stages.spoken_counts(text)
    assert any(f"Hook P/Q is written as {mm:g} mm" in e for e in errors), errors


def test_spoken_counts_bare_dual_hook_labels_resolve():
    # Bare dual labels resolve to their suffixed HOOKS nominals
    # (M/N-13 = 9 mm, N/P-15 = 10 mm) and flag out-of-gap sizes.
    errors, _warnings = stages.spoken_counts(
        "Use hook M/N (20 mm) for this pattern.\n"
    )
    assert any("Hook M/N is written as 20 mm" in e for e in errors), errors
    errors, _warnings = stages.spoken_counts(
        "Use hook N/P (20 mm) for this pattern.\n"
    )
    assert any("Hook N/P is written as 20 mm" in e for e in errors), errors
    errors, _warnings = stages.spoken_counts(
        "Use hook M/N (9 mm) for this pattern.\n"
    )
    assert not any("Hook M/N" in e for e in errors), errors


def test_spoken_counts_unknown_hook_label_is_silent():
    # A label with no Craft Yarn Council nominal in any form (raw, folded,
    # or bare-dual prefix) must not produce an invented hook-gap error.
    errors, _warnings = stages.spoken_counts(
        "Use hook K-99 (20 mm) for this pattern.\n"
    )
    assert not any("Hook K-99" in e for e in errors), errors


def test_spoken_counts_written_count_mismatch():
    errors, _warnings = stages.spoken_counts(
        "The 12-stitch edge is written as 10.\n"
    )
    assert any("Written count 10 does not match the 12-stitch edge" in e for e in errors), errors


def test_spoken_counts_written_count_match_clean():
    errors, _warnings = stages.spoken_counts(
        "The 12-stitch edge is written as 12.\n"
    )
    assert not any("Written count" in e for e in errors), errors


def test_spoken_counts_steel_hook_order():
    errors, _warnings = stages.spoken_counts(
        "A steel hook 10 is larger than a steel hook 4.\n"
    )
    assert any("higher steel-hook number is smaller" in e for e in errors), errors


# ---------------------------------------------------------------------------
# prose_frill: >2.5x fullness warning (line 2299)
# ---------------------------------------------------------------------------

def test_prose_frill_overfull_warning():
    warnings = stages.prose_frill(
        "30 stitches worked into 10 base stitches make a frill.\n"
    )
    assert any("Prose frill" in w and "3.0x full" in w for w in warnings), warnings


def test_prose_frill_times_full_warning():
    warnings = stages.prose_frill("Gather the frill so it is 3 times full.\n")
    assert any("3 times full is above 2.5x" in w for w in warnings), warnings


def test_prose_frill_within_limit_clean():
    warnings = stages.prose_frill(
        "20 stitches worked into 10 base stitches make a frill.\n"
    )
    assert not any("Prose frill" in w for w in warnings), warnings


# ---------------------------------------------------------------------------
# unverified_claims: a weighed yarn range is not flagged (line 2357)
# ---------------------------------------------------------------------------

def test_unverified_claims_weighed_range_clean():
    warnings = stages.unverified_claims(
        "Use 100 to 200 g of yarn, weighed for the large size.\n"
    )
    assert not any("Yarn quantity is a range" in w for w in warnings), warnings


def test_unverified_claims_unweighed_range_flagged():
    warnings = stages.unverified_claims("Use 100 to 200 g of yarn for the hat.\n")
    assert any("Yarn quantity is a range" in w for w in warnings), warnings


# ---------------------------------------------------------------------------
# _weight: lace/thread vocabulary has no band -> None (line 2513)
# ---------------------------------------------------------------------------

def test_weight_lace_has_no_band():
    assert stages._weight("lace yarn") is None


def test_weight_worsted_band():
    assert stages._weight("worsted yarn") == ("worsted", 11, 14)


if __name__ == "__main__":  # pragma: no cover - manual run convenience
    raise SystemExit(pytest.main([__file__, "-q"]))
