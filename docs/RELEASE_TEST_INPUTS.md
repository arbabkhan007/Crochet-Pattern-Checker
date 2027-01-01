# On-demand NS01 and release-archive test inputs

The media cleanup remains in effect: the NS01 concept illustrations, generated release PDFs, and ZIP archives are **not restored as tracked checkout files**. The full-suite test flow stores source inputs under an external cache, then points the tests at that cache with `CROCHET_RELEASE_INPUT_CACHE`.

## One-command full test run

From the repository root, run:

```bash
python3 tools/run_tests_with_release_inputs.py tests/ -q --tb=short
```

On the first run it downloads the release archive (`release-inputs-v1.zip`, about 16.5 MB) from the GitHub Release named by `archive_url` in `tools/release-test-inputs-manifest.json`, then verifies every extracted file's SHA-256 and exact byte size against the manifest before installing it into the cache. If the archive is unavailable, it falls back to downloading the same 55 files individually from the immutable reviewed source commit. (Round 16: the archive exists because the Round-15 history purge removed that source commit from the remote; the raw download remains as fallback.) It builds the two collection ZIPs in the external cache from those pinned PDFs plus the pinned Markdown masters in the cache (Round 15 moved the masters out of the checkout into the checksum-pinned cache), verifies ZIP CRCs and byte-identical members, then runs pytest. Later runs re-verify cached inputs without downloading them again.

The test runner does not copy or symlink images, release PDFs, or ZIPs into the Git checkout. The two archive tests use `CROCHET_RELEASE_INPUT_CACHE`; the archive integrity and byte-identity assertions remain active.

## Cache

Default external cache:

```text
~/.cache/crochet-pattern-checker/release-test-inputs/c8712f9194cc5525d17e2e10092ecaf0ea0da610
```

Override it with `CROCHET_RELEASE_INPUT_CACHE`:

```bash
export CROCHET_RELEASE_INPUT_CACHE=/path/outside/the/checkout/cpc-release-inputs
python3 tools/run_tests_with_release_inputs.py tests/ -q --tb=short
```

The fetcher refuses a cache path inside the repository. To inspect what is missing without downloading:

```bash
python3 tools/fetch_release_test_inputs.py --group all --dry-run
```

To fetch only one group:

```bash
python3 tools/fetch_release_test_inputs.py --group ns01-images
python3 tools/fetch_release_test_inputs.py --group release-pdfs
```

The groups are two NS01 concept images (4,755,596 bytes), 34 release PDFs (14,318,869 bytes), and 19 pattern masters — the 17 canonical Markdown patterns plus the 2 abyssal-leviathan review fixtures (257,983 bytes). The files are pinned by SHA-256 to repository commit `c8712f9194cc5525d17e2e10092ecaf0ea0da610` and published as the `release-inputs-v1` GitHub Release archive, which survives history rewrites.

## Prepare only

To populate the external cache and generate both collection ZIPs without running tests:

```bash
python3 tools/run_tests_with_release_inputs.py --prepare-only
```

## CI

The `Tests` GitHub Actions workflow invokes the same explicit runner instead of plain pytest. Inputs are fetched into the runner's external home cache (kept between runs with `actions/cache`, keyed on the manifest hash; every file is still SHA-256-verified on use), ZIPs are built from the cached PDFs and cached Markdown masters, and the test process receives the cache path. No generated assets are staged or committed.

## Cutting a new release-inputs archive

When the pinned inputs change, publish a new archive instead of editing history-bound pins:

1. Populate a cache with the new inputs (prepare-only, above), then zip exactly the manifest paths, relative to the cache root:

   ```python
   import json, zipfile
   from pathlib import Path
   cache = Path("~/.cache/crochet-pattern-checker/release-test-inputs/c8712f9194cc5525d17e2e10092ecaf0ea0da610").expanduser()
   manifest = json.load(open("tools/release-test-inputs-manifest.json"))
   with zipfile.ZipFile("release-inputs-v2.zip", "w", zipfile.ZIP_DEFLATED) as zf:
       for item in manifest["files"]:
           zf.write(cache / item["path"], item["path"])
   ```

2. Create a GitHub Release tagged `release-inputs-v2` and upload the zip as an asset (web UI or `gh release create release-inputs-v2 release-inputs-v2.zip`).
3. Update `source.archive_url` / `source.archive_tag` in `tools/release-test-inputs-manifest.json` (and the per-file pins if contents changed), then commit. The fetcher verifies every extracted file against the manifest, so the zip bytes themselves do not need a pin.
