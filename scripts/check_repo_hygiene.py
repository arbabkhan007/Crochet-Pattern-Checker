"""Fail CI if machine-local environments or generated caches are tracked.

Also fails if a ``*.patch`` transfer file is tracked at the repository
root (patches are for transport, not repository content).

Also fails if an archive (zip/tar/7z/...) is tracked under ``src/``:
transfer bundles and generated artifacts do not belong inside the
importable package tree (an earlier build-input transfer zip shipped
there unnoticed). Archives elsewhere are legitimate repository content.
"""

from __future__ import annotations

import subprocess
import sys

FORBIDDEN_DIRECTORY_NAMES = {
    ".venv",
    "venv",
    "ENV",
    "env",
    "__pycache__",
    ".pytest_cache",
    ".ruff_cache",
    "node_modules",
}
FORBIDDEN_SUFFIXES = {".pyc", ".pyo"}
ARCHIVE_SUFFIXES = {".zip", ".tar", ".tgz", ".tar.gz", ".7z", ".rar"}


def _is_src_archive(path: str) -> bool:
    """True when an archive file is tracked anywhere under ``src/``."""
    parts = path.split("/")
    if not parts or parts[0] != "src":
        return False
    return path.lower().endswith(tuple(ARCHIVE_SUFFIXES))


def _is_root_patch(path: str) -> bool:
    """True for a ``*.patch`` file tracked at the repository root."""
    return "/" not in path and path.endswith(".patch")


def find_offenders(tracked: list[str]) -> list[str]:
    """Tracked paths that violate the hygiene rules."""
    return [
        path
        for path in tracked
        if any(part in FORBIDDEN_DIRECTORY_NAMES for part in path.split("/"))
        or path.endswith(tuple(FORBIDDEN_SUFFIXES))
        or _is_src_archive(path)
        or _is_root_patch(path)
    ]


def main() -> int:
    result = subprocess.run(
        ["git", "ls-files", "-z"],
        check=True,
        capture_output=True,
    )
    tracked = [
        item.decode("utf-8", errors="surrogateescape")
        for item in result.stdout.split(b"\0")
        if item
    ]
    offenders = find_offenders(tracked)

    if offenders:
        print("Tracked local environments or generated files found:", file=sys.stderr)
        for path in offenders:
            print(f"  {path}", file=sys.stderr)
        return 1

    print("Repository hygiene check passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
