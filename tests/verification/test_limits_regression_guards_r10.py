"""Round-10 guard tests for limits.py and regression.py leftovers.

- limits.py:92-93 — a parser exception while measuring coverage degrades the
  line to "unparsed" instead of crashing. The production parser never raises
  on text input, so this guard is exercised with a raising stand-in class.
- regression.py:38 — the skip-accounting regression reports a clean failure
  (instead of raising) when no underflow finding exists. Its hardcoded text
  always produces the finding with the real engine, so ``verify_text`` is
  stubbed to return a finding-free trace to pin the fallback contract.

Honestly unreachable (documented, not faked):
- regression.py:185 — the "pattern parsed OK" assignment inside
  ``reg_parser_rejects_malformed``: every input in its fixed malformed list
  raises ParseError in the current verification parser (verified directly),
  so the ok=False path cannot fire without changing the regression's inputs.
"""

from __future__ import annotations

from types import SimpleNamespace

import crochet_checker.parser.parser as parser_module
from crochet_checker.verification import limits, regression


def test_parser_coverage_notes_survive_parser_exception(monkeypatch):
    class _RaisingParser:
        def _parse_instruction_text(self, body, line):
            raise ValueError("synthetic parser failure")

    monkeypatch.setattr(parser_module, "CrochetParser", _RaisingParser)
    # Body has no repeat suffix, so the line contributes no note and the
    # function returns quietly instead of propagating the exception.
    assert limits.parser_coverage_notes("Round 1: sc 6\n") == []


def test_regression_skip_without_finding_reports_failure(monkeypatch):
    monkeypatch.setattr(
        regression, "verify_text",
        lambda text, pid=None: SimpleNamespace(findings=[]),
    )
    result = regression.reg_skip_reports_actual_not_requested()
    assert result.passed is False
    assert result.detail == "no underflow finding"
