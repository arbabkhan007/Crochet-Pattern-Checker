# corrections/ — Grand Collection corrected edition

Everything here is about the 17-pattern *Novality Store Grand Crochet Pattern
Collection* audit. The repo does not ship that collection (`patterns/` is
absent), so this folder carries the work product.

## Deliverables

| File | What it is |
|---|---|
| `NovalityStore_Grand_Collection_corrected_v2.md` | **The corrected edition.** 17 parts, ~4,200 lines, all 17 patterns valid at 0 errors. |
| `AUDIT_DECISIONS.md` | **The mistake list / decisions record**: what was fixed and why, every engine flag triaged (false positives named), the arithmetic-audit result, and the release-gate findings explained. |
| `build_corrected_edition.py` | The idempotent builder that turns the uploaded source into the corrected edition (`python3 corrections/build_corrected_edition.py SOURCE.md OUT.md`). |
| `audit_arithmetic.py` | Independent stitch-arithmetic auditor (no engine code): 728 rows, 700 checked, 0 unhandled, 0 mismatches. |
| `parts/NS-NN_*.md` | The corrected edition split into 17 per-pattern files (the checker and the arithmetic auditor run on these). |
| `reports/NS-NN_*.json` | `crochet-check check --json` for each part. |
| `reports/arithmetic_audit.json` | Machine-readable output of `audit_arithmetic.py`. |
| `reports/legacy_summary.json` | Compact per-part legacy verdicts (valid, errors, warnings, score). |
| `audit_patterns/` | The 17 parts copied to the filenames `tools/pattern_release_audit.py` expects, for running that gate with `PATTERN_DIR` patched. |
| `build_pattern_pdf.py` | Renders one corrected pattern to a customer-facing PDF (strips the volume part header + audit strap-line, then calls `scripts/md_to_pdf.py`). |
| `covers/NS-06_cover.jpg`, `covers/NS-03_cover.jpg`, `covers/NS-17_cover.jpg` | Cover illustrations embedded on page 1 of the NS-06 / NS-03 / NS-17 PDFs. |
| `pdf/NS-06_Momo_the_Loaf_Cat.pdf` | Rendered corrected NS-06 (6 pages, cover image on page 1). Git-ignored (`*.pdf`), lives in the working tree. |
| `pdf/NS-03_Axel_the_Axolotl.pdf` | Rendered corrected NS-03 (7 pages, cover image on page 1). Git-ignored. |
| `pdf/NS-17_Year_of_the_Fire_Goat_2027_Plushie_Set.pdf` | Rendered corrected NS-17 (15 pages, cover image on page 1, footer `5 AXIOMS and Machine Engine verified pattern`). Tracked (`!corrections/pdf/*.pdf`). |
| `pdf/NS-17_Year_of_the_Fire_Goat_2027_Plushie_Set_PRINTER_SAVER.pdf` | NS-17 printer-saver companion (A4, 17 pages, black + white, no raster art, `[ ]` progress box on every construction row). Built by `build_printer_saver_pdf.py`. Tracked (`!corrections/pdf/*.pdf`). |
| `build_printer_saver_pdf.py` | Renders one corrected pattern as its A4 printer-saver companion PDF (framed cover, pattern profile + colorway swatches, measured contents, `[ ]` progress boxes, finish checklist + ruled notes). Refuses to build unless crochet-check, the machine engine and the axiom engine all pass. |

## Rebuild and re-verify

```bash
# 1. corrected edition from the uploaded source
python3 corrections/build_corrected_edition.py \
  /tmp/arena-coding-uploads/NovalityStore_Grand_Collection_corrected.md \
  corrections/NovalityStore_Grand_Collection_corrected_v2.md

# 2. split into parts (regex on '^# Part N of 17')
#    ... see "Split" below

# 3. deterministic engine, per part
for f in corrections/parts/NS-*.md; do
  .venv/bin/crochet-check check "$f" --json > "/tmp/$(basename "$f" .md).json"
done

# 4. independent arithmetic audit
python3 corrections/audit_arithmetic.py corrections/parts \
  --json corrections/reports/arithmetic_audit.json
```

`.venv` is recreated per session: `python3 -m venv .venv && .venv/bin/python -m pip install -q -e ".[dev]"`.

### Split

```python
import re
from pathlib import Path
v2 = Path('corrections/NovalityStore_Grand_Collection_corrected_v2.md').read_text()
starts = [m for m in re.finditer(r'(?m)^# Part \d+ of 17', v2)]
out = Path('corrections/parts')
out.mkdir(parents=True, exist_ok=True)
for i, m in enumerate(starts):
    s = m.start()
    e = starts[i+1].start() if i+1 < len(starts) else len(v2)
    chunk = v2[s:e]
    mm = re.match(r'# Part (\d+) of 17 — (NS-\d+) · (.+)', chunk.splitlines()[0])
    code, name = mm.group(2), mm.group(3)
    fn = f"{code}_{re.sub(r'[^A-Za-z0-9]+','_',name).strip('_')}.md"
    (out/fn).write_text(chunk)
```

## Current verdicts

* **Engine (legacy `crochet-check`):** all 17 `valid: true`, 0 errors.
  PASS 100: NS-03/06/07/08/09/11/12/16. 90: the other nine (0 errors + 1–8
  warnings each). Before the corrections NS-04, NS-06, NS-14, NS-15 and NS-16
  were invalid (32 / 0-but-NEEDS_REVIEW / 1 / 1 / 11 errors).
* **Canonical engine (`run_stages`):** 0 errors on all 17; 3 warnings on
  NS-14 only.
* **Independent arithmetic audit:** 91 tables, 728 rows, 700 checked (96.2 %),
  28 no-claim rows, 0 unhandled, 0 mismatches → PASS.
* **Release gate (`tools/pattern_release_audit.py`):** FAIL(34) on this
  edition, but every finding is pre-existing (stale safeguards for older
  wording, the NS-14 checklist-column table shape, three continuation rows
  with no rule). See `AUDIT_DECISIONS.md` §6.

## Rendered pattern PDF

```bash
.venv/bin/python corrections/build_pattern_pdf.py NS-06 \
  --cover-image corrections/covers/NS-06_cover.jpg \
  --out corrections/pdf/NS-06_Momo_the_Loaf_Cat.pdf

# NS-17 (15 pages; the build refuses unless both checkers pass)
.venv/bin/python corrections/build_pattern_pdf.py NS-17 \
  --cover-image corrections/covers/NS-17_cover.jpg \
  --out corrections/pdf/NS-17_Year_of_the_Fire_Goat_2027_Plushie_Set.pdf

# NS-17 printer-saver companion (A4, 17 pages; refuses unless crochet-check,
# the machine engine and the axiom engine all pass on the cleaned source)
.venv/bin/python corrections/build_printer_saver_pdf.py NS-17 \
  --out corrections/pdf/NS-17_Year_of_the_Fire_Goat_2027_Plushie_Set_PRINTER_SAVER.pdf
```

`build_pattern_pdf.py` takes the corrected Markdown from `corrections/parts/`
or `corrections/audit_patterns/`, replaces `# Part 06 of 17 — NS-06 · Title`
with `# Title` and drops the `*Corrected master · engine … · reports:
docs/ns06/…*` strap-line so no internal audit metadata reaches the page, then
lets `scripts/md_to_pdf.py` build the cover page (design code, title, summary,
finished size, meta line, cover illustration, "AI-generated cover
illustration; not a photograph of a physically made sample." caption) and the
body. Swap `--cover-image` for any other illustration, or omit it to get the
text-only cover page. Pass `--out` elsewhere for a different file name.

`*.pdf` is in `.gitignore`, so the rendered PDF stays out of Git history (the
repo's Round-20 privacy purge removed product PDFs on purpose); it lives in
the working tree under `corrections/pdf/`.

## Notes

* `parts/` is listed in `.gitignore`, so the split files are **not** tracked;
  regenerate them with the snippet above. The same applies to anything else
  added under a directory called `parts`.
* `reports/NS-NN_*.json` are the full `--json` output and are large (~13 MB
  total) because each embeds the canonical engine's per-step trace; the two
  small files that matter for review are `reports/legacy_summary.json` and
  `reports/arithmetic_audit.json`. If you want a lighter tree, drop the
  17 heavy files after regenerating `legacy_summary.json` from them.
* The corrected edition itself is tracked.
* The volume's part strap-lines and its `docs/kit/...`, `docs/nsNN/...`
  references come from the upstream build kit and are left as generated
  metadata.
