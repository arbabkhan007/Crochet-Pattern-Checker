# 05 — Root cause and dependency report

## Reproduction
Run with repository `.venv`:

```python
from crochet_checker.parser.parser import parse_pattern
from crochet_checker.validation.stitch_counts import validate_stitch_counts
source = '''Round 1: 6 sc into magic ring (6)
Round 2: (sc, inc) x 6 (20)
Round 3: 20 sc (20)
Round 1: 6 sc into magic ring (6)
Round 2: 6 sc (5)'''
report = validate_stitch_counts(parse_pattern(source))
```

Observed rows include a Round 3 mismatch linked to Round 2 (expected in that sequence). The subsequent independent Round 1 reports “consumes 6 … Round 0 produced 20” and `root_cause_location='Round 2'`; a new component/root was not reset. Parser returned a flat `pattern.rounds` list. This is a confirmed component-isolation defect for the exposed API/input, not a craft interpretation.

## Other root/cascade behavior
A single declared/computed mismatch (R2 actual18, declared20) is stored as R2 root, and later continuity can link to it. This only tests one chain. There is no verified behavior for five downstream rounds, two independent errors, corrected upstream state, ambiguous boundaries, or recovery. `upstream_root` is sequence-global, set once, never cleared. There is no finding identity/duplicate suppression policy; downstream mismatch remains a separate ERROR even when linked.

## Requested matrix disposition
- One root plus dependent round: partially demonstrated.
- Independent errors in one piece: not tested.
- Distinct head/body roots: boundary case reproduced incorrectly via flat rounds.
- Valid component reset: fails in reproduction.
- Corrected upstream/recovery: not tested.
- Ambiguous operation followed by new component: not tested.
- Duplicate cascades: no dedup mechanism demonstrated.

Recommended design: component-scoped stitch-state objects with explicit reset events and dependency DAG; root IDs based on evidence spans; retain consequence findings but mark them dependent; clear unresolved branches only when later instructions explicitly establish a new foundation. Do not use a single last/first global error as universal cause.
