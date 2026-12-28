"""Round-16: release-archive mode of the test-input fetcher.

The archive (a GitHub Release asset) survives git-history rewrites, unlike
the pinned raw commit. Every extracted file must verify against its pinned
SHA-256/size before install; traversal/symlink members are refused.
"""

import hashlib
import zipfile
from pathlib import Path

import pytest

from tools.fetch_release_test_inputs import _fetch_archive


def _item(path: str, data: bytes) -> dict:
    return {
        "path": path,
        "size_bytes": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
        "groups": ["pattern-masters"],
    }


def _zip_bytes(members: dict[str, bytes], extra: list | None = None) -> bytes:
    import io

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name, data in members.items():
            zf.writestr(name, data)
        for info, data in extra or []:
            zf.writestr(info, data)
    return buf.getvalue()


def test_archive_installs_verified_files(tmp_path):
    files = {"release/a.pdf": b"pdf-bytes", "patterns/01_x.md": b"# hi\n"}
    archive = tmp_path / "inputs.zip"
    archive.write_bytes(_zip_bytes(files))
    cache = tmp_path / "cache"
    cache.mkdir()
    items = [_item(p, d) for p, d in files.items()]

    installed, downloaded = _fetch_archive(
        archive.as_uri(), cache, items
    )

    assert installed == 2
    assert downloaded == archive.stat().st_size
    for rel, data in files.items():
        assert (cache / rel).read_bytes() == data


def test_archive_rejects_traversal_member(tmp_path):
    archive = tmp_path / "inputs.zip"
    archive.write_bytes(_zip_bytes({"../evil.txt": b"x", "ok.txt": b"y"}))
    cache = tmp_path / "cache"
    cache.mkdir()
    with pytest.raises(ValueError):
        _fetch_archive(archive.as_uri(), cache, [_item("ok.txt", b"y")])
    assert not (tmp_path / "evil.txt").exists()


def test_archive_rejects_symlink_member(tmp_path):
    info = zipfile.ZipInfo("link.txt")
    info.external_attr = 0o120777 << 16
    archive = tmp_path / "inputs.zip"
    archive.write_bytes(_zip_bytes({"ok.txt": b"y"}, extra=[(info, b"target")]))
    cache = tmp_path / "cache"
    cache.mkdir()
    with pytest.raises(ValueError):
        _fetch_archive(archive.as_uri(), cache, [_item("ok.txt", b"y")])


def test_archive_content_mismatch_installs_nothing(tmp_path):
    archive = tmp_path / "inputs.zip"
    archive.write_bytes(_zip_bytes({"patterns/01_x.md": b"tampered"}))
    cache = tmp_path / "cache"
    cache.mkdir()
    with pytest.raises(RuntimeError, match="mismatch"):
        _fetch_archive(
            archive.as_uri(), cache, [_item("patterns/01_x.md", b"original")]
        )
    assert not (cache / "patterns" / "01_x.md").exists()


def test_archive_missing_member_is_mismatch(tmp_path):
    archive = tmp_path / "inputs.zip"
    archive.write_bytes(_zip_bytes({"other.txt": b"z"}))
    cache = tmp_path / "cache"
    cache.mkdir()
    with pytest.raises(RuntimeError, match="mismatch"):
        _fetch_archive(
            archive.as_uri(), cache, [_item("patterns/01_x.md", b"original")]
        )
