#!/usr/bin/env python3
"""Purge paid/commercial content from git history (Round 15, audit M3/M4).

Deleting the trees at HEAD (done in the Round-15 patch) does NOT remove the
blobs from history: the pack is ~1.5 GiB, dominated by repeated release ZIPs.
This script rewrites history with ``git filter-repo`` so the paid content is
gone from every commit. It is deliberately conservative:

* DRY-RUN by default. Nothing changes unless ``--execute`` is passed.
* ``--execute`` first writes a full backup bundle (``git bundle create``)
  outside the repo and refuses to continue if that fails.
* It cannot rewrite pull-request refs (``refs/pull/*``) or GitHub's cached
  copies of unreachable objects; those need a GitHub Support request (see
  docs/HISTORY_PURGE.md). Force-pushing rewritten branches/tags is not
  enough while PR refs still point at the old history.
* It never pushes. The final force-push command is printed for a human to
  run after coordinating with collaborators (history rewrite = new SHAs).
* It warns loudly if the external release-input cache has not been
  snapshotted: the fetcher pins source commit ``9dbdfab...`` for raw
  downloads, and that commit stops existing after the purge. Snapshot the
  cache (``~/.cache/crochet-pattern-checker/release-test-inputs/``) to
  durable storage first, or re-pin the manifest to a post-purge source.

See docs/HISTORY_PURGE.md for the full runbook.

Round 20 (privacy) extension: product PDFs, bundles, transfer archives
and preview images are also purged wherever they appear in history, so
no product media remains reachable from any ref we control (the two
web-UI screenshots under docs/images/ are public documentation and are
kept). GitHub's refs/pull/* copies still need a Support request.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# Path prefixes (or exact files) removed from every commit. This mirrors the
# Round-15 tree deletions; root-level *.patch files are added dynamically
# from a history scan (several rounds of patch files were committed at root).
PURGE_PREFIXES = (
    "products/",
    "patterns/",
    "reviews/",
    "release/",
    "shop/",
    "novality_kits/",
    "axel_kit/",
    "deliverables/",
    "final_patterns/",
    "output/",
    "tutorials/",
    "assets/",
    "consensus_lessons/",
    "learning_pairs/",
    ".venv/",
    "NS17_US_ONLY/",
    "NS14_corrected/",
    "docs/ns",  # docs/ns01..ns17/ dirs and docs/ns01_pdf_photo_qa.md
    "docs/kit/",
    "docs/intake/",
    "docs/q4-2026/",
    "docs/chatgpt_corrected.md",
    "docs/gemini_corrected.md",
    "docs/pattern-collection-kit.md",
    "docs/reports/ADV-02-KRAKEN-AUDIT.md",
    "docs/reports/ADV-02-KRAKEN-ORIGINAL.md",
    "docs/reports/EMBER_VALIDATION_REPORT.md",
    "tools/content_ns0103.py",
    "tools/content_ns0406.py",
    "tools/content_ns0709.py",
    "tools/generate_html.py",
    "tools/generate_novality_pdfs.py",
    "tools/pattern_pdf_lib.py",
    "tools/build_remaining_pattern_pdfs.py",
    "tools/build_ns01_etsy_pdf.py",
    "tools/ns01_pdf_model.py",
    "tools/ns01_pdf_asset_qa.py",
    "tools/render_collection_review.py",
    "tools/audit_pdf_layouts.py",
    "tools/package_complete_collection.py",
    "tools/package_ns16_ns17.py",
    "tools/novality_xmas/",
    "tools/generate_willow_pdf.py",
    "tools/validate_willow.py",
    "src/crochet_checker/publish/",
    "scripts/make_ember_pdf.py",
    "scripts/novality_pdf.py",
    "tests/pdf/test_ns01_pdf_pipeline.py",
)

# Extensions purged wherever they appear in history (Round 20 privacy
# purge): product PDFs, transfer archives/bundles, preview images.
_PURGE_EXTENSIONS = (".pdf", ".zip", ".bundle", ".png", ".jpg", ".jpeg")

# Public documentation screenshots kept even though they match _PURGE_EXTENSIONS.
_KEEP_PATHS = {
    "docs/images/web-ui-desktop.png",
    "docs/images/web-ui-mobile.png",
}


def run(cmd: list[str], **kwargs) -> subprocess.CompletedProcess:
    print("+", " ".join(cmd))
    return subprocess.run(cmd, cwd=ROOT, check=True, **kwargs)


def historical_paths() -> list[str]:
    """All distinct paths that ever existed in history matching the purge set."""
    out = subprocess.run(
        ["git", "rev-list", "--objects", "--all"],
        cwd=ROOT, capture_output=True, text=True, check=True,
    ).stdout
    paths = set()
    for line in out.splitlines():
        parts = line.split(" ", 1)
        if len(parts) != 2:
            continue
        path = parts[1].strip()
        if path in _KEEP_PATHS:
            continue
        if (
            path.startswith(PURGE_PREFIXES)
            or path.lower().endswith(_PURGE_EXTENSIONS)  # product media anywhere
            or ("/" not in path and path.endswith(".patch"))
            or ("/" not in path and path.startswith("NOVALITYSTORE"))
        ):
            paths.add(path)
    return sorted(paths)


def blob_bytes(paths: list[str]) -> int:
    """Total bytes of blobs at those paths across history (rough, per-path)."""
    total = 0
    listing = subprocess.run(
        ["git", "rev-list", "--objects", "--all"],
        cwd=ROOT, capture_output=True, text=True, check=True,
    ).stdout
    wanted = set(paths)
    oids = [
        line.split(" ", 1)[0]
        for line in listing.splitlines()
        if len(line.split(" ", 1)) == 2 and line.split(" ", 1)[1].strip() in wanted
    ]
    if not oids:
        return 0
    sizes = subprocess.run(
        ["git", "cat-file", "--batch-check=%(objectsize)"],
        cwd=ROOT, input="\n".join(oids), capture_output=True, text=True, check=True,
    ).stdout
    total = sum(int(s) for s in sizes.split() if s.isdigit())
    return total


def pack_size() -> str:
    out = subprocess.run(
        ["git", "count-objects", "-vH"],
        cwd=ROOT, capture_output=True, text=True, check=True,
    ).stdout
    for line in out.splitlines():
        if line.startswith("size-pack:"):
            return line.split(":", 1)[1].strip()
    return "unknown"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--execute", action="store_true",
                        help="actually rewrite history (default: dry-run plan)")
    parser.add_argument("--backup-dir", type=Path,
                        default=ROOT.parent / "cpc-pre-purge-backup",
                        help="directory for the pre-purge backup bundle")
    parser.add_argument("--cache-dir", type=Path, default=None,
                        help="release-input cache to check for a snapshot")
    args = parser.parse_args()

    paths = historical_paths()
    print(f"pack size before: {pack_size()}")
    print(f"historical paths to purge: {len(paths)}")
    print(f"approx bytes at those paths (all versions): {blob_bytes(paths):,}")

    if not args.execute:
        print("\nDRY RUN — no changes made. Re-run with --execute to proceed.")
        print("Before executing: snapshot the release-input cache to durable")
        print("storage; the fetcher's pinned source commit will not survive.")
        return 0

    # --- preflight ---------------------------------------------------------
    clean = subprocess.run(
        ["git", "status", "--porcelain"], cwd=ROOT,
        capture_output=True, text=True, check=True,
    ).stdout.strip()
    if clean:
        print("ERROR: working tree is not clean; commit or stash first.",
              file=sys.stderr)
        return 2
    if subprocess.run(["git", "filter-repo", "--version"],
                      capture_output=True).returncode != 0:
        print("ERROR: git-filter-repo not found. Install: pip install git-filter-repo",
              file=sys.stderr)
        return 2
    cache = args.cache_dir or (
        Path.home() / ".cache" / "crochet-pattern-checker"
        / "release-test-inputs"
    )
    if not cache.is_dir():
        print(f"WARNING: release-input cache not found at {cache}.", file=sys.stderr)
        print("The pinned fetcher source commit disappears in the rewrite;",
              file=sys.stderr)
        print("make sure inputs are snapshotted before continuing.", file=sys.stderr)

    # --- backup bundle (mandatory) ------------------------------------------
    args.backup_dir.mkdir(parents=True, exist_ok=True)
    bundle = args.backup_dir / "pre-purge.bundle"
    run(["git", "bundle", "create", str(bundle), "--all"])
    print(f"backup bundle written: {bundle}")

    # --- rewrite ------------------------------------------------------------
    # Remember the origin URL: git filter-repo removes the remote by design.
    origin = subprocess.run(
        ["git", "remote", "get-url", "origin"], cwd=ROOT,
        capture_output=True, text=True,
    ).stdout.strip()
    # Rewrite in passes: some blobs are only reachable via refs that a
    # first pass does not enumerate (e.g. dangling side-branch objects in
    # a local clone), so re-scan after each pass and retry with the
    # residual paths until history is clean (max 3 passes).
    remaining = list(paths)
    for attempt in range(1, 4):
        cmd = ["git", "filter-repo", "--force", "--invert-paths"]
        for prefix in PURGE_PREFIXES:
            if prefix.endswith("/") or prefix == "docs/ns":
                cmd += ["--path-glob", f"{prefix}*"]
            else:
                cmd += ["--path", prefix]
        for path in remaining:
            cmd += ["--path", path]
        run(cmd)
        run(["git", "reflog", "expire", "--expire=now", "--all"])
        run(["git", "gc", "--prune=now", "--aggressive"])
        remaining = historical_paths()
        print(f"pack size after pass {attempt}: {pack_size()}")
        if not remaining:
            break
        print(f"pass {attempt}: {len(remaining)} residual path(s); retrying...")

    # --- verify -------------------------------------------------------------
    if remaining:
        print(f"ERROR: {len(remaining)} purge paths still present in history:",
              file=sys.stderr)
        for path in remaining[:20]:
            print("  ", path, file=sys.stderr)
        return 1
    print("verified: no purge paths remain in history.")
    print("\nNext (manual, after coordinating with collaborators):")
    if origin:
        print(f"  git remote add origin {origin}  # filter-repo removed it")
    print("  git push --force --all origin")
    print("  git push --force --tags origin")
    print("Collaborators must re-clone (or fetch + reset) after the force-push.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
