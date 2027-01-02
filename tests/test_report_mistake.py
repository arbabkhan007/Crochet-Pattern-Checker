"""Part 1.4: `crochet-check report-mistake` drafts records, never approves.

A draft must never change checker behavior and must never edit rules,
expected answers or tests: the command only writes a new folder under
consensus_lessons_drafts/ with status=draft and no approver. Approval
is a human edit (fill the record, set status/approved_by, move the
folder into consensus_lessons/).
"""

import json

from click.testing import CliRunner

from crochet_checker.cli import cli

runner = CliRunner()
EXAMPLE = "Round 1: 6 sc in MR (6)\nRound 2: inc in each st around (11)\n"


def _invoke(tmp_path, name="mistake.md", text=EXAMPLE, extra=()):
    source = tmp_path / name
    source.write_text(text, encoding="utf-8")
    return runner.invoke(
        cli,
        ["report-mistake", str(source), "--root", str(tmp_path), *extra],
    )


def test_report_mistake_creates_unapproved_draft(tmp_path):
    result = _invoke(tmp_path)
    assert result.exit_code == 0, result.output
    drafts = sorted((tmp_path / "consensus_lessons_drafts").iterdir())
    assert len(drafts) == 1
    folder = drafts[0]
    assert folder.name.startswith("draft-")
    assert (folder / "wrong.txt").read_text(encoding="utf-8") == EXAMPLE
    assert (folder / "corrected.txt").is_file()
    assert (folder / "lesson.txt").is_file()
    meta = json.loads((folder / "meta.json").read_text(encoding="utf-8"))
    assert meta["id"] == folder.name
    assert meta["status"] == "draft"
    assert not meta["approved_by"]
    assert meta["date"] and meta["input"] == "wrong.txt"
    assert meta["test"] == "tests/test_lessons_replay.py::test_lesson_replay"


def test_report_mistake_never_overwrites_existing_draft(tmp_path):
    assert _invoke(tmp_path).exit_code == 0
    first = sorted((tmp_path / "consensus_lessons_drafts").iterdir())[0]
    first_meta = (first / "meta.json").read_text(encoding="utf-8")
    assert _invoke(tmp_path).exit_code == 0
    folders = sorted((tmp_path / "consensus_lessons_drafts").iterdir())
    assert len(folders) == 2
    assert (folders[0] / "meta.json").read_text(encoding="utf-8") == first_meta


def test_report_mistake_binary_file_is_clean_error(tmp_path):
    source = tmp_path / "binary.md"
    source.write_bytes(b"\x89PNG\xff\xfe\x00")
    result = runner.invoke(
        cli, ["report-mistake", str(source), "--root", str(tmp_path)]
    )
    assert result.exit_code == 1
    assert "could not read" in result.output
    assert "Traceback" not in result.output
    assert not (tmp_path / "consensus_lessons_drafts").exists() or not list(
        (tmp_path / "consensus_lessons_drafts").iterdir()
    )


def test_report_mistake_slug_option(tmp_path):
    result = _invoke(tmp_path, extra=("--slug", "My Mistake!"))
    assert result.exit_code == 0, result.output
    folder = next((tmp_path / "consensus_lessons_drafts").iterdir())
    assert folder.name.endswith("-my-mistake")
