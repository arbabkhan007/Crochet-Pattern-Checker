"""Lessons replay (Part 1): every recorded mistake stays caught.

Each folder under ``consensus_lessons/`` is a record: ``wrong.txt`` (the
synthetic input that once produced a wrong result), ``corrected.txt``
(the expected-good counterpart), ``lesson.txt`` (title + How/What root
cause) and ``meta.json`` (id, date, kind, rule, test, status, approver,
and the expected verdict per surface).

This test replays every non-draft record against the legacy validator,
the canonical engine, the axiom engine, the web checker and the CLI,
and fails if any old mistake returns (a wrong.txt that starts passing,
or a corrected.txt that stops passing) or if surfaces start
disagreeing with the recorded expectations.

Record kinds:
- ``pattern``: full-pattern count lessons; wrong fails, corrected
  passes on every surface.
- ``legacy_rule``: rules only the legacy checker implements; canonical
  and axiom engines pass the wrong text (recorded coverage gap).
- ``phrase``: single-sentence phrase-rule lessons; the legacy fragment
  contract applies, canonical/axioms correctly cannot engage
  (NEEDS_REVIEW), web/CLI show NEEDS_REVIEW for the corrected text.
- ``advisory``: wrong text is enforced by warnings, not errors.

Status ``legacy`` = backfilled from measured behavior on 2026-12-11,
pending human re-approval. Status ``approved`` = human-approved.
Drafts (``crochet-check report-mistake``) live outside this directory
and are never replayed as expectations; nothing here edits rules,
expected answers or tests — approval is a human edit to meta.json.
"""

import json
from pathlib import Path

import pytest
from click.testing import CliRunner
from fastapi.testclient import TestClient

from crochet_checker.axioms.engine import verify_pattern_axioms
from crochet_checker.cli import cli
from crochet_checker.validation.validator import validate_pattern
from crochet_checker.verification.engine import verify_text
from crochet_checker.verification.verdict import (
    _normalize_axioms,
    _normalize_canonical,
    _normalize_legacy,
)
from crochet_checker.web.app import app

ROOT = Path(__file__).resolve().parents[1]
LESSONS = ROOT / "consensus_lessons"
DRAFTS = ROOT / "consensus_lessons_drafts"

client = TestClient(app)
runner = CliRunner()


def _lesson_folders() -> list[Path]:
    return sorted(p for p in LESSONS.iterdir() if p.is_dir())


def _load_record(folder: Path) -> dict:
    return json.loads((folder / "meta.json").read_text(encoding="utf-8"))


def _replayable() -> list[tuple[str, dict]]:
    records = []
    for folder in _lesson_folders():
        meta = _load_record(folder)
        if meta["status"] in ("approved", "legacy"):
            records.append((folder.name, meta))
    return records


def _engine_verdicts(text: str) -> dict:
    report = validate_pattern(text)
    legacy_native = str(report.overall_status)
    legacy_clean = (
        legacy_native.lower() == "pass" and not report.errors and not report.warnings
    )
    return {
        "legacy": _normalize_legacy(legacy_native),
        "canonical": _normalize_canonical(verify_text(text, pid="lesson").status),
        "axioms": _normalize_axioms(str(verify_pattern_axioms(text).status)),
        "legacy_clean": legacy_clean,
    }


def _web_verdict(text: str) -> str:
    # The replay batch (300+ POSTs) exceeds the web checker's per-minute
    # abuse limit (300/IP); reset the in-process limiter state per call so
    # replay measures verdicts, not rate limiting. Production behavior is
    # unchanged and covered by test_audit_round15.
    app.state.rate_limiter._hits.clear()
    response = client.post("/api/check", json={"pattern_text": text})
    assert response.status_code == 200, response.text[:200]
    return response.json()["verdict"]


def _cli_verdict(text: str, tmp_path: Path) -> str:
    target = tmp_path / "lesson.md"
    target.write_text(text, encoding="utf-8")
    result = runner.invoke(cli, ["check", str(target), "--json"])
    return json.loads(result.output)["verdict"]


def _lesson_fields(text: str) -> tuple[str, str, str]:
    title, _, body = text.partition("\n")
    how = what = ""
    for block in body.split("\n\n"):
        stripped = block.strip()
        if stripped.lower().startswith("how:"):
            how = stripped.split(":", 1)[1].strip()
        elif stripped.lower().startswith("what:"):
            what = stripped.split(":", 1)[1].strip()
    return title.strip(), how, what


def test_every_lesson_folder_has_a_complete_record():
    required = {
        "id", "date", "kind", "input", "expected_result_file",
        "root_cause", "rule", "test", "status", "approved_by", "expected",
    }
    for folder in _lesson_folders():
        meta = _load_record(folder)
        assert required <= set(meta), folder.name
        assert meta["id"] == folder.name
        assert meta["status"] in ("approved", "legacy", "draft")
        for side in ("wrong", "corrected"):
            assert set(meta["expected"][side]) == {
                "legacy", "canonical", "axioms", "web", "cli", "legacy_clean",
            }, (folder.name, side)
        _title, how, what = _lesson_fields(
            (folder / "lesson.txt").read_text(encoding="utf-8")
        )
        assert how and what, folder.name


@pytest.mark.parametrize(
    "lesson_id,meta", _replayable(), ids=[name for name, _ in _replayable()]
)
def test_lesson_replay(lesson_id, meta, tmp_path):
    folder = LESSONS / lesson_id
    for side, filename in (("wrong", "wrong.txt"), ("corrected", "corrected.txt")):
        text = (folder / filename).read_text(encoding="utf-8")
        expected = meta["expected"][side]
        got = _engine_verdicts(text)
        for surface in ("legacy", "canonical", "axioms", "legacy_clean"):
            assert got[surface] == expected[surface], (
                lesson_id, side, surface, got, expected,
            )
        assert _web_verdict(text) == expected["web"], (lesson_id, side, "web")
        assert _cli_verdict(text, tmp_path) == expected["cli"], (lesson_id, side, "cli")


def test_drafts_are_never_approved_records():
    if not DRAFTS.is_dir():
        pytest.skip("no drafts directory yet")
    for folder in sorted(p for p in DRAFTS.iterdir() if p.is_dir()):
        meta = _load_record(folder)
        assert meta["status"] == "draft", folder.name
        assert not meta["approved_by"], folder.name
