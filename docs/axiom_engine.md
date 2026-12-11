# The Axiom Engine

The Axiom Engine is the formal-verification layer of the Crochet Pattern Checker.
Where the deterministic checker *counts* stitches per round, the axiom engine
*proves* that a pattern is **constructible as written** — that every round or row
can actually be worked on a hook, that stitches are conserved, and that a closed
form really closes. That is what removes the need to physically prototype a
pattern before trusting it.

It has two cooperating halves:

- a **machine engine** (`machine.py`) that runs a forward pass of a virtual hook
  over the whole pattern and emits an execution trace; and
- an **axiom engine** (`engine.py`) that proves a set of declarative invariants
  over that trace, each with a human-readable derivation.

Both are explainable: a failed proof always names the exact step that cannot be
worked.

## Quick start

```bash
# CLI
crochet-check verify examples/amigurumi.txt
crochet-check verify examples/amigurumi.txt --json

# REST API
curl -s -X POST localhost:8000/api/verify \
  -H 'content-type: application/json' \
  -d '{"pattern_text": "Round 1: 6 sc into magic ring (6)\nRound 2: inc in each st around (12)"}'

# List the axioms that would run for a craft
curl -s localhost:8000/api/verify/axioms?craft=crochet
```

```python
from crochet_checker.axioms import verify_pattern_axioms

proof = verify_pattern_axioms(open("examples/amigurumi.txt").read())
print(proof.status)          # PROVED | FAILED | PROVED_WITH_WARNINGS | INCONCLUSIVE
for r in proof.results:
    print(r.axiom_id, r.status, r.derivation)
```

## How it works

1. **Parse** the pattern with the existing parser into a `Pattern`.
2. **Trace** (`trace.py`) turns each piece into a sequence of `TraceStep`s. Each
   step records `prev` (base loops from the previous step), `produced` (stitches
   this step makes), `consumed` (loops it works into), `net`, `count`, plus the
   counts of increase/decrease operations and any written (`stated`) count.
3. **Machine** (`machine.py`) simulates the virtual hook forward, recording
   `base -> live` for every step; a step is *infeasible* if it needs more base
   loops than exist or drives the count below zero.
4. **Prove** (`engine.py`) runs every registered axiom over the trace and tallies
   the verdict: `PROVED`, `FAILED` (an error-level axiom failed),
   `PROVED_WITH_WARNINGS`, `INCONCLUSIVE`, or `NO_AXIOMS`.

## Built-in axioms

Generic invariants run for every craft:

| ID | Severity | What it proves |
|---|---|---|
| `AX.GENERIC.NONNEG` | error | every step leaves a non-negative stitch count |
| `AX.GENERIC.REACHABLE` | error | every step is executable on the virtual hook (no step consumes more base loops than exist) |
| `AX.GENERIC.STATED_MATCH` | error | where a count is written, the operations actually produce it |

Crochet-specific invariants:

| ID | Severity | What it proves |
|---|---|---|
| `AX.CROCHET.FOUNDATION.ROOT` | error | each piece begins from a real foundation (magic ring / chain / cast-on) |
| `AX.CROCHET.GROWTH.BOUNDED` | warning | no single round more than doubles the count |
| `AX.CROCHET.CLOSURE.CLOSED` | warning | a closed solid finishes at a small opening or names a closing instruction |
| `AX.CROCHET.TOPOLOGY.UNIMODAL` | warning | once decreases begin, counts only fall (no reopened surface) |

## Extending to other crafts (the safe DSL)

Other textile patterns (knitting, weaving, tatting) can register their own axiom
sets **as data**, with no Python changes, using a small restricted expression
language. It is evaluated by a whitelist AST interpreter — there is no
`eval`/`exec`, no dunder access, and only a fixed set of functions
(`min`, `max`, `sum`, `len`, `abs`, `all`, `any`, …) may be called. Untrusted
axiom text therefore cannot escape the sandbox.

Two shapes are supported:

* `forall: "step"` — the `where` guard (optional) and `assert` expression are
  evaluated for every construction step; the engine quantifies over steps.
* `forall: "trace"` — the `assert` expression is evaluated once over the whole
  pattern (aggregates such as `trace.final_count` are available).

See `examples/axioms/knitting.json` for a full example:

```json
[
  {
    "id": "AX.KNIT.FOUNDATION",
    "title": "First row casts on",
    "severity": "error",
    "forall": "step",
    "where": "step.index == 0",
    "assert": "step.prev is None and step.produced > 0"
  },
  {
    "id": "AX.KNIT.RETAINS_STITCH",
    "title": "Finished piece retains a stitch",
    "severity": "warning",
    "forall": "trace",
    "assert": "trace.final_count >= 1"
  }
]
```

Run it with:

```bash
crochet-check verify examples/amigurumi.txt --craft knitting --dsl examples/axioms/knitting.json
# or via the API:
# POST /api/verify  { "pattern_text": "...", "craft": "knitting",
#                      "dsl_specs": [ ... ] }
```

You can also register a set in code:

```python
from crochet_checker.axioms import Axiom, AxiomSeverity, register_axiom_set
from crochet_checker.axioms.dsl import load_axiom_set_dict

register_axiom_set("weaving", load_axiom_set_dict([{...}]))
```

## Honest limitations

This engine reasons about the **written** pattern and its stitch arithmetic. Like
the rest of this project it does **not**:

- measure gauge, yarn, or a finished size;
- verify a physically made object, a chart image, or a photo;
- guarantee fit, comfort, or that the fabric *looks* as intended;
- substitute for a swatch when a designer's gauge is unknown.

`PROVED` means the written pattern is internally constructible under these
axioms. It is a strong, explainable pre-check — not a physical proof — and it is
not a reason to skip making a test swatch for a new design.
