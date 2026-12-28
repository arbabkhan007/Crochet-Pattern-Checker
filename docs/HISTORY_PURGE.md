# History purge runbook (Round 15, audit M3/M4)

The Round-15 patch deletes paid/commercial content from the working tree,
but git history still contains every deleted blob (~1.5 GiB pack, dominated
by repeated release ZIPs). `scripts/purge_paid_history.py` rewrites history
so those paths no longer exist in any commit.

**This is destructive and coordination-heavy. Read fully before running.**

## Before you start

1. **Snapshot the release-input cache.** The test fetcher
   (`tools/fetch_release_test_inputs.py`) downloads pinned inputs from a
   specific source commit (`9dbdfab…`). After the purge that commit no
   longer exists, so the fetcher cannot re-download. Copy
   `~/.cache/crochet-pattern-checker/release-test-inputs/` (and the
   build-inputs cache for fonts) to durable storage first, or plan to
   re-pin `tools/release-test-inputs-manifest.json` to a post-purge source
   (e.g. a GitHub Release with the inputs as assets).
   (Since Round 16 the same 55 inputs are also published as the
   `release-inputs-v1` GitHub Release archive, which survives rewrites —
   with that in place the snapshot is a convenience, not the only copy.)
2. **Tell collaborators.** A history rewrite changes every SHA. Everyone
   must re-clone (or fetch + hard-reset) afterwards. Unpushed local work
   is the main casualty — make sure nobody has any.
3. **Install the tool:** `pip install git-filter-repo`.

## Run it

```bash
# 1. Dry run: prints pack size, purge path count, and affected bytes.
python scripts/purge_paid_history.py

# 2. Execute (clean tree required). Writes a mandatory backup bundle to
#    ../cpc-pre-purge-backup/pre-purge.bundle before rewriting, then
#    verifies no purge paths remain and prints the manual push steps.
python scripts/purge_paid_history.py --execute
```

## After the rewrite

```bash
git remote add origin <url>                   # filter-repo removes it
git push --force --all origin                 # manual, on purpose
git push --force --tags origin
```

Then verify on GitHub: repo size should drop dramatically, and the old
paths should 404 at any commit. Existing clones and forks still contain
the content — the purge only cleans this remote's history; anyone with a
clone can still read (and re-push) the old blobs. Treat previously-public
paid content as permanently exposed and rotate anything secret that ever
lived in those trees.

## Rollback

The backup bundle restores everything:

```bash
git bundle verify ../cpc-pre-purge-backup/pre-purge.bundle
git push ../cpc-pre-purge-backup/pre-purge.bundle 'refs/heads/*:refs/heads/*'  # if needed
```

## What gets purged

Exactly the Round-15 tree deletions: `products/`, `patterns/`, `reviews/`,
`release/`, `shop/`, `novality_kits/`, `axel_kit/`, `deliverables/`,
`final_patterns/`, `output/`, `tutorials/`, `assets/`, `consensus_lessons/`,
`learning_pairs/`, `docs/ns*`, `docs/kit/`, `docs/intake/`, `docs/q4-2026/`,
the corrected-pattern docs, pattern-specific reports, the commercial PDF
builder tools, and every root-level `*.patch` file.

## Round 20 privacy purge (product media)

The Round 20 pass additionally removes product media wherever it appears
in history — every `*.pdf`, `*.zip`, `*.bundle`, `*.png`, `*.jpg` and
`*.jpeg` path on branches/tags (the two web-UI screenshots under
`docs/images/` are public documentation and are kept). Measured on the
pre-purge mirror: 324 product blobs (670 MB) were reachable from all refs,
but only 4 of them (`crochet-architecture.bundle`,
`strict-latest-reconciled.bundle`, the NS14 corrected PDF and the NS01
confirmation proof) are reachable from branches/tags — the other 320 live
only under `refs/pull/*`, which filter-repo cannot rewrite. Those need the
GitHub Support request (blob list in `support-purge-blob-shas-v2.txt`).

Companion changes so CI keeps working after the rewrite:

- The public `release-inputs-v1` GitHub Release is deleted; the archive
  moves to a private repository. `tools/fetch_release_test_inputs.py`
  reads it from there when `CROCHET_INPUTS_REPO` + a token
  (`CROCHET_INPUTS_TOKEN`/`GH_TOKEN`/`GITHUB_TOKEN`) are configured and
  falls back to the historical public URL otherwise (the fallback is
  removed in a follow-up once CI is proven on the private source).
- `tools/fetch_build_inputs.py` likewise reads its pinned pre-purge
  commit from the private repository (push a pre-purge `--mirror` there);
  without it, the pinned commit 404s once GitHub purges unreachable
  objects server-side.
- Workflows map `vars.CROCHET_INPUTS_REPO` / `secrets.CROCHET_INPUTS_TOKEN`
  into the jobs that fetch inputs; unset values keep the public fallback.
