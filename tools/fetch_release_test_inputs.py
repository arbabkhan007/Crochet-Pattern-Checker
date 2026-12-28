#!/usr/bin/env python3
"""Fetch checksum-pinned NS01 images and release PDFs into an external cache.

The checkout stays free of the reviewed media removals. Collection archives are
built separately from these PDFs and the current Markdown masters by
run_tests_with_release_inputs.py.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path, PurePosixPath
from urllib.parse import quote
from urllib.request import Request, urlopen

EXPECTED_REPOSITORY = "arbabkhan007/Crochet-Pattern-Checker"
EXPECTED_COMMIT = "c8712f9194cc5525d17e2e10092ecaf0ea0da610"
MANIFEST_PATH = Path(__file__).with_name("release-test-inputs-manifest.json")
DEFAULT_CACHE = (
    Path.home()
    / ".cache"
    / "crochet-pattern-checker"
    / "release-test-inputs"
    / EXPECTED_COMMIT
)
CHUNK_SIZE = 1024 * 1024


def _private_source() -> tuple[str, str] | None:
    """(slug, token) for the private inputs repository, when configured.

    CROCHET_INPUTS_REPO names the private repository (owner/repo) holding
    the release archive and the pinned inputs; the token comes from
    CROCHET_INPUTS_TOKEN, GH_TOKEN or GITHUB_TOKEN. Unset or partial
    configuration returns None and the historical public source is used.
    """
    slug = os.environ.get("CROCHET_INPUTS_REPO", "").strip()
    token = (
        os.environ.get("CROCHET_INPUTS_TOKEN", "")
        or os.environ.get("GH_TOKEN", "")
        or os.environ.get("GITHUB_TOKEN", "")
    ).strip()
    if slug and token:
        return slug, token
    return None


def _auth_headers(token: str) -> dict[str, str]:
    return {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github.raw",
        "X-GitHub-Api-Version": "2022-11-28",
    }


def _private_archive_url(slug: str) -> str:
    return (
        f"https://github.com/{slug}/releases/download/"
        "release-inputs-v1/release-inputs-v1.zip"
    )


def _private_file_url(slug: str, commit: str, relative: PurePosixPath) -> str:
    quoted = quote(relative.as_posix(), safe="/")
    return f"https://api.github.com/repos/{slug}/contents/{quoted}?ref={commit}"


def sha256_and_size(path: Path) -> tuple[str, int]:
    digest = hashlib.sha256()
    size = 0
    with path.open("rb") as stream:
        while True:
            block = stream.read(CHUNK_SIZE)
            if not block:
                break
            digest.update(block)
            size += len(block)
    return digest.hexdigest(), size


def safe_relative_path(value: str) -> PurePosixPath:
    if (
        not value
        or value.startswith("/")
        or "\\" in value
        or "\x00" in value
        or any(part in ("", ".", "..") for part in value.split("/"))
    ):
        raise ValueError(f"unsafe manifest path: {value!r}")
    return PurePosixPath(value)


def repository_root() -> Path:
    return Path(__file__).resolve().parents[1]


def validate_external_cache(cache_root: Path) -> Path:
    root = cache_root.expanduser().resolve()
    repo = repository_root().resolve()
    try:
        root.relative_to(repo)
    except ValueError:
        return root
    raise ValueError(
        f"cache must be outside the repository checkout ({repo}); got {root}"
    )


def load_manifest() -> tuple[dict, str]:
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    source = manifest.get("source", {})
    expected_base = (
        f"https://raw.githubusercontent.com/{EXPECTED_REPOSITORY}/"
        f"{EXPECTED_COMMIT}/"
    )
    private = _private_source()
    if private is None and (
        source.get("repository") != EXPECTED_REPOSITORY
        or source.get("commit") != EXPECTED_COMMIT
        or source.get("raw_base") != expected_base
    ):
        raise ValueError("input manifest is not pinned to the reviewed source commit")
    archive_url = source.get("archive_url")
    if archive_url is not None:
        allowed_prefixes = [
            f"https://github.com/{EXPECTED_REPOSITORY}/releases/download/"
        ]
        if private is not None:
            allowed_prefixes.append(
                f"https://github.com/{private[0]}/releases/download/"
            )
        if not isinstance(archive_url, str) or not archive_url.endswith(".zip") or not any(
            archive_url.startswith(prefix) for prefix in allowed_prefixes
        ):
            raise ValueError("archive_url must be a GitHub release asset URL")
    if manifest.get("schema_version") != 1:
        raise ValueError("unsupported input manifest schema")
    files = manifest.get("files")
    if not isinstance(files, list):
        raise ValueError("input manifest files must be a list")
    groups = manifest.get("groups", {})
    if groups.get("ns01-images", {}).get("count") != 2:
        raise ValueError("expected exactly two NS01 image inputs")
    if groups.get("release-pdfs", {}).get("count") != 34:
        raise ValueError("expected exactly 34 release PDF inputs")
    if groups.get("pattern-masters", {}).get("count") != 19:
        raise ValueError("expected exactly 19 pattern-master inputs")
    if len(files) != 55:
        raise ValueError(f"expected 55 pinned inputs, found {len(files)}")
    return manifest, expected_base


def resolve_target(cache_root: Path, relative: PurePosixPath) -> Path:
    root = cache_root.resolve()
    target = root.joinpath(*relative.parts)
    resolved = target.resolve(strict=False)
    try:
        resolved.relative_to(root)
    except ValueError as exc:
        raise ValueError(
            f"manifest path escapes the external cache: {relative.as_posix()}"
        ) from exc
    return resolved


def verify_file(path: Path, item: dict) -> bool:
    if not path.is_file() or path.is_symlink():
        return False
    digest, size = sha256_and_size(path)
    return digest == item["sha256"] and size == item["size_bytes"]


def _fetch_archive(
    url: str,
    cache_root: Path,
    items: list[dict],
    headers: dict[str, str] | None = None,
) -> tuple[int, int]:
    """Download the release archive and install verified files into cache.

    Every extracted file is verified against its pinned SHA-256/size
    before it moves into the cache, so the archive bytes themselves need
    no separate pin (any faithful re-zip of the same files verifies).
    Returns (files installed, archive bytes downloaded).
    """
    request_headers = {"User-Agent": "Crochet-Pattern-Checker-release-input-fetcher/1"}
    if headers:
        request_headers.update(headers)
    request = Request(url, headers=request_headers)
    with tempfile.TemporaryDirectory(prefix="release-inputs-archive-") as tmp:
        staging = Path(tmp)
        archive_path = staging / "archive.zip"
        with urlopen(request, timeout=300) as response, archive_path.open("wb") as out:
            while True:
                block = response.read(CHUNK_SIZE)
                if not block:
                    break
                out.write(block)
        downloaded = archive_path.stat().st_size
        extracted = staging / "extracted"
        with zipfile.ZipFile(archive_path) as bundle:
            for member in bundle.infolist():
                if member.is_dir():
                    continue
                relative = safe_relative_path(member.filename)
                if (member.external_attr >> 16) & 0o170000 == 0o120000:
                    raise ValueError(
                        f"refusing symlink member in archive: {member.filename}"
                    )
                target = extracted.joinpath(*relative.parts)
                target.parent.mkdir(parents=True, exist_ok=True)
                with bundle.open(member) as src, target.open("wb") as dst:
                    while True:
                        block = src.read(CHUNK_SIZE)
                        if not block:
                            break
                        dst.write(block)
        installed = 0
        for item in items:
            relative = safe_relative_path(item["path"])
            staged = extracted.joinpath(*relative.parts)
            if not verify_file(staged, item):
                raise RuntimeError(
                    f"archive content mismatch for {relative.as_posix()}"
                )
            dest = resolve_target(cache_root, relative)
            dest.parent.mkdir(parents=True, exist_ok=True)
            # copyfile, not os.replace: the staging dir may live on a
            # different filesystem than the cache (e.g. /tmp tmpfs).
            shutil.copyfile(staged, dest)
            os.chmod(dest, 0o644)
            installed += 1
        return installed, downloaded


def fetch_item(
    item: dict,
    raw_base: str,
    cache_root: Path,
    dry_run: bool,
    private: tuple[str, str] | None = None,
) -> tuple[str, int]:
    relative = safe_relative_path(item["path"])
    target = resolve_target(cache_root, relative)
    expected_sha = item.get("sha256", "")
    expected_size = item.get("size_bytes")
    if (
        not re.fullmatch(r"[0-9a-f]{64}", expected_sha)
        or not isinstance(expected_size, int)
        or isinstance(expected_size, bool)
        or expected_size < 0
    ):
        raise ValueError(f"invalid size/hash metadata for {relative.as_posix()}")

    if target.exists() or target.is_symlink():
        if verify_file(target, item):
            print(f"[ok]      {relative.as_posix()}")
            return "ok", 0
        raise RuntimeError(
            f"cached file exists but does not match the pinned SHA-256/size: {target}\n"
            "Move or remove that cache entry, then rerun; it will not be overwritten silently."
        )

    if dry_run:
        print(f"[missing] {relative.as_posix()} ({expected_size} bytes)")
        return "missing", expected_size

    target.parent.mkdir(parents=True, exist_ok=True)
    if private is not None:
        url = _private_file_url(private[0], EXPECTED_COMMIT, relative)
        request_headers = _auth_headers(private[1])
    else:
        url = raw_base + quote(relative.as_posix(), safe="/")
        request_headers = {}
    request_headers["User-Agent"] = "Crochet-Pattern-Checker-release-input-fetcher/1"
    request = Request(url, headers=request_headers)
    temp_path: Path | None = None
    digest = hashlib.sha256()
    received = 0
    try:
        fd, temp_name = tempfile.mkstemp(
            prefix=f".{target.name}.", suffix=".part", dir=target.parent
        )
        temp_path = Path(temp_name)
        with os.fdopen(fd, "wb") as output, urlopen(request, timeout=90) as response:
            while True:
                block = response.read(CHUNK_SIZE)
                if not block:
                    break
                output.write(block)
                digest.update(block)
                received += len(block)
        if received != expected_size or digest.hexdigest() != expected_sha:
            raise RuntimeError(
                f"download verification failed for {relative.as_posix()}: "
                f"got {received} bytes / {digest.hexdigest()}, expected "
                f"{expected_size} bytes / {expected_sha}"
            )
        os.chmod(temp_path, 0o644)
        os.replace(temp_path, target)
        temp_path = None
    finally:
        if temp_path is not None:
            try:
                temp_path.unlink()
            except FileNotFoundError:
                pass

    print(f"[fetched] {relative.as_posix()} ({received} bytes)")
    return "fetched", received


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--group",
        choices=("ns01-images", "release-pdfs", "pattern-masters", "all"),
        default="all",
        help="which input group to fetch (default: all)",
    )
    parser.add_argument(
        "--cache-dir",
        type=Path,
        default=None,
        help=(
            "external cache root (default: CROCHET_RELEASE_INPUT_CACHE or "
            "~/.cache/crochet-pattern-checker/release-test-inputs/<commit>)"
        ),
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="report missing or mismatched inputs without downloading",
    )
    args = parser.parse_args()

    try:
        manifest, raw_base = load_manifest()
        requested_cache = args.cache_dir or Path(
            os.environ.get("CROCHET_RELEASE_INPUT_CACHE", DEFAULT_CACHE)
        )
        cache_root = validate_external_cache(requested_cache)
        selected_groups = (
            {"ns01-images", "release-pdfs", "pattern-masters"}
            if args.group == "all"
            else {args.group}
        )
        selected = [
            item
            for item in manifest["files"]
            if selected_groups.intersection(item.get("groups", []))
        ]
        expected_count = sum(
            manifest["groups"][group]["count"] for group in selected_groups
        )
        if len(selected) != expected_count:
            raise ValueError(
                f"manifest group count mismatch: expected {expected_count}, "
                f"found {len(selected)}"
            )

        print(f"Pinned source: {EXPECTED_REPOSITORY} at {EXPECTED_COMMIT}")
        print(f"Cache root: {cache_root}")
        print(f"Group(s): {', '.join(sorted(selected_groups))}; files: {len(selected)}")
        private = _private_source()
        if private is not None:
            print(f"Private inputs source: {private[0]} (token from environment)")
        archive_url = manifest.get("source", {}).get("archive_url")
        archive_candidates: list[tuple[str, dict[str, str] | None]] = []
        if private is not None:
            archive_candidates.append(
                (_private_archive_url(private[0]), _auth_headers(private[1]))
            )
        if archive_url:
            archive_candidates.append((archive_url, None))
        for candidate_url, candidate_headers in archive_candidates:
            if args.dry_run:
                break
            try:
                installed, downloaded = _fetch_archive(
                    candidate_url,
                    cache_root,
                    selected,
                    headers=candidate_headers,
                )
            except Exception as exc:
                print(
                    f"WARNING: release archive fetch failed ({exc}); "
                    "trying next source / falling back to per-file downloads.",
                    file=sys.stderr,
                )
                continue
            else:
                ok = sum(
                    1
                    for item in selected
                    if verify_file(
                        resolve_target(
                            cache_root, safe_relative_path(item["path"])
                        ),
                        item,
                    )
                )
                print(
                    f"[archive] installed {installed} file(s) from the "
                    f"release archive ({downloaded} bytes); {ok} verified "
                    "in cache"
                )
                print(
                    f"Summary: {ok} verified, {installed} fetched, "
                    f"0 missing; {downloaded} bytes downloaded or needed"
                )
                return 0

        totals = {"ok": 0, "missing": 0, "fetched": 0, "bytes": 0}
        for item in selected:
            status, size = fetch_item(
                item, raw_base, cache_root, args.dry_run, private=private
            )
            totals[status] += 1
            totals["bytes"] += size
        print(
            f"Summary: {totals['ok']} verified, {totals['fetched']} fetched, "
            f"{totals['missing']} missing; {totals['bytes']} bytes downloaded "
            "or needed"
        )
        if args.dry_run and totals["missing"]:
            print("DRY RUN ONLY; no files downloaded.")
        return 0
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
