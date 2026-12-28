"""Round-16: release-archive mode of the test-input fetcher.

The archive (a GitHub Release asset) survives git-history rewrites, unlike
the pinned raw commit. Every extracted file must verify against its pinned
SHA-256/size before install; traversal/symlink members are refused.
"""

import hashlib
import zipfile
from pathlib import Path

import pytest

import tools.fetch_release_test_inputs as _fetcher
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


# --- Private inputs source (Round 20 privacy repoint) ---------------------
# With CROCHET_INPUTS_REPO + a token configured, the fetcher sources the
# release archive and per-file inputs from the private repository instead
# of the public release/raw URLs. Empty configuration must behave exactly
# as before (public fallback), so CI keeps working until secrets are set.


def _clear_inputs_env(monkeypatch):
    for var in ("CROCHET_INPUTS_REPO", "CROCHET_INPUTS_TOKEN", "GH_TOKEN", "GITHUB_TOKEN"):
        monkeypatch.delenv(var, raising=False)


def test_private_source_unset_by_default(monkeypatch):
    _clear_inputs_env(monkeypatch)
    assert _fetcher._private_source() is None


def test_private_source_requires_slug_and_token(monkeypatch):
    _clear_inputs_env(monkeypatch)
    monkeypatch.setenv("CROCHET_INPUTS_REPO", "owner/private")
    assert _fetcher._private_source() is None
    monkeypatch.setenv("CROCHET_INPUTS_TOKEN", "t1")
    assert _fetcher._private_source() == ("owner/private", "t1")


def test_private_source_token_precedence(monkeypatch):
    _clear_inputs_env(monkeypatch)
    monkeypatch.setenv("CROCHET_INPUTS_REPO", "owner/private")
    monkeypatch.setenv("GH_TOKEN", "gh-tok")
    assert _fetcher._private_source() == ("owner/private", "gh-tok")
    monkeypatch.setenv("CROCHET_INPUTS_TOKEN", "explicit-tok")
    assert _fetcher._private_source() == ("owner/private", "explicit-tok")


def test_private_urls(monkeypatch):
    _clear_inputs_env(monkeypatch)
    assert _fetcher._private_archive_url("owner/private") == (
        "https://github.com/owner/private/releases/download/"
        "release-inputs-v1/release-inputs-v1.zip"
    )
    from pathlib import PurePosixPath

    assert _fetcher._private_file_url(
        "owner/private", "abc123", PurePosixPath("release/NS01 x.pdf")
    ) == (
        "https://api.github.com/repos/owner/private/contents/"
        "release/NS01%20x.pdf?ref=abc123"
    )


def test_load_manifest_accepts_private_override(monkeypatch):
    _clear_inputs_env(monkeypatch)
    manifest, _base = _fetcher.load_manifest()
    assert manifest["schema_version"] == 1
    monkeypatch.setenv("CROCHET_INPUTS_REPO", "owner/private")
    monkeypatch.setenv("CROCHET_INPUTS_TOKEN", "t1")
    manifest2, _base2 = _fetcher.load_manifest()
    assert manifest2["source"]["commit"] == manifest["source"]["commit"]


def test_fetch_item_uses_private_api_with_auth(monkeypatch, tmp_path):
    _clear_inputs_env(monkeypatch)
    data = b"pdf-bytes"
    seen = {}

    class _Response:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self, _n=-1):
            return data if _Response._sent is False else b""

        _sent = False

    def fake_urlopen(request, timeout=None):
        seen["url"] = request.full_url
        seen["auth"] = request.get_header("Authorization")
        seen["accept"] = request.get_header("Accept")
        resp = _Response()
        def _read(_n=-1):
            if not getattr(resp, "_done", False):
                resp._done = True
                return data
            return b""
        resp.read = _read
        return resp

    monkeypatch.setattr(_fetcher, "urlopen", fake_urlopen)
    cache = tmp_path / "cache"
    cache.mkdir()
    item = _item("release/a.pdf", data)
    status, _size = _fetcher.fetch_item(
        item,
        "https://raw.example/",
        cache,
        False,
        private=("owner/private", "secret-tok"),
    )
    assert status == "fetched"
    assert seen["url"].startswith(
        "https://api.github.com/repos/owner/private/contents/release/a.pdf?ref="
    )
    assert seen["auth"] == "Bearer secret-tok"
    assert "vnd.github.raw" in (seen["accept"] or "")
    assert (cache / "release" / "a.pdf").read_bytes() == data


def test_fetch_item_public_path_unchanged(monkeypatch, tmp_path):
    _clear_inputs_env(monkeypatch)
    data = b"pdf-bytes"
    seen = {}

    class _Response:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def fake_urlopen(request, timeout=None):
        seen["url"] = request.full_url
        seen["auth"] = request.get_header("Authorization")
        resp = _Response()
        state = {"done": False}

        def _read(_n=-1):
            if not state["done"]:
                state["done"] = True
                return data
            return b""

        resp.read = _read
        return resp

    monkeypatch.setattr(_fetcher, "urlopen", fake_urlopen)
    cache = tmp_path / "cache"
    cache.mkdir()
    item = _item("release/a.pdf", data)
    status, _size = _fetcher.fetch_item(
        item, "https://raw.example/base/", cache, False
    )
    assert status == "fetched"
    assert seen["url"] == "https://raw.example/base/release/a.pdf"
    assert seen["auth"] is None
