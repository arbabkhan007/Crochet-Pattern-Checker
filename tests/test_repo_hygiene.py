"""Repo hygiene rules: local envs/caches and archives under src/ are banned."""

import importlib.util
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    "check_repo_hygiene", REPO / "scripts" / "check_repo_hygiene.py"
)
hygiene = importlib.util.module_from_spec(spec)
spec.loader.exec_module(hygiene)


def test_archives_under_src_are_flagged():
    offenders = hygiene.find_offenders([
        "src/crochet_checker/crochet-build-input-support-transfer.zip",
        "src/crochet_checker/data/bundle.tar.gz",
        "src/pkg/archive.7z",
        "src/pkg/old.rar",
        "src/pkg/plain.tar",
        "src/pkg/x.tgz",
    ])
    assert offenders == [
        "src/crochet_checker/crochet-build-input-support-transfer.zip",
        "src/crochet_checker/data/bundle.tar.gz",
        "src/pkg/archive.7z",
        "src/pkg/old.rar",
        "src/pkg/plain.tar",
        "src/pkg/x.tgz",
    ]


def test_root_patch_files_are_flagged():
    assert hygiene.find_offenders(["round15 audit comprehensive.patch"]) == [
        "round15 audit comprehensive.patch"
    ]
    # Patches nested in subdirectories are not root transfer artifacts.
    assert hygiene.find_offenders(["tests/fixtures/sample.patch"]) == []


def test_archives_outside_src_are_allowed():
    # Product deliverable bundles are legitimate repository content.
    assert hygiene.find_offenders([
        "archive/bundle.zip",
        "docs/bundle.zip",
        "src/crochet_checker/parser/lexer.py",
        "README.md",
    ]) == []


def test_local_environments_and_caches_are_flagged():
    offenders = hygiene.find_offenders([
        ".venv/bin/python",
        "src/pkg/__pycache__/mod.cpython-312.pyc",
        "tools/env/x.py",
        "src/pkg/mod.pyo",
        "src/pkg/mod.py",
    ])
    assert offenders == [
        ".venv/bin/python",
        "src/pkg/__pycache__/mod.cpython-312.pyc",
        "tools/env/x.py",
        "src/pkg/mod.pyo",
    ]


def test_repository_itself_passes_hygiene(monkeypatch):
    monkeypatch.chdir(REPO)
    assert hygiene.main() == 0
