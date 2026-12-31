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
