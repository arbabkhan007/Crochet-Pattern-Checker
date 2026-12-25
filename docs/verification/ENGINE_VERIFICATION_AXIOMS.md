# Engine Verification Axioms

These axioms are the single, authoritative source of truth for what the crochet
stitch-count engine is allowed to claim. They are *executable*: every axiom has a
corresponding check in `src/crochet_checker/verification/` that is run by
`python -m crochet_pattern_checker.verify --strict`. No human review, approval, or
"ready for review" status can change a verdict; only the executable rules and the
machine evidence they produce can.

Engine version: `1.0.0-machine-verified`
Axiom version: `1.0.0`

> Status vocabulary used below:
> `PASS` (axiom holds for this input), `NOT_APPLICABLE` (axiom does not apply to the
> input), `NOT_VERIFIED` (could not be checked in this environment, e.g. an
> unavailable CI platform), `FAIL` (axiom violated). Final release verdicts:
> `MACHINE_VERIFIED_PASS` / `MACHINE_VERIFIED_FAIL` / `MACHINE_VERIFICATION_INCOMPLETE`.

---

## Axiom index

| ID | Name | Formal statement |
|----|------|------------------|
| A1 | Stitch conservation (separated quantities) | `remaining_after = remaining_before − consumed`; `produced = Σ op outputs`; `next_round_working = produced` (production is never folded back into the unconsumed pool) |
| A2 | Increase semantics | `∀ inc step s: s.produce - s.consume == +1` |
| A3 | Decrease semantics | `∀ dec step s: s.produce - s.consume == -1` |
| A4 | Repeat semantics | `∀ round r: executed_steps(r) == expanded_steps(r)` (no silent drop) |
| A5 | Round closure | `∀ closed round r: r.available_after == 0` |
| A6 | Declared count consistency | `∀ round r with declared_end d: d == r.calculated_end` |
| A7 | Dependency integrity | `∀ round r[i] (i>0): r[i].start == r[i-1].actual_end` |
| A8 | Root-cause integrity | `∀ derived finding f: f.root_cause_ids nonempty when f is derived` |
| A9 | Unsupported operation safety | `∀ unsupported step s: s.status == UNSUPPORTED and trace.status != VERIFIED_PASS` |
| A10 | Determinism | `∀ inputs x: run(x) == run(x)` (bit-identical normalized output) |
| A11 | No false success on execution failure | `if execution_error(t): t.status != VERIFIED_PASS` |
| A12 | Source traceability | `∀ finding f: f.source_location and f.rule_id and f.evidence nonempty` |

---

## A1 — Stitch conservation (separated quantities)

Stitch counting uses four explicitly separated quantities per operation, with
consistent equations:

- `remaining_input_before` — unworked stitches available before the operation.
- `consumed_input` — stitches the operation consumes.
- `produced_output` — stitches the operation produces (`Σ` of its outputs).
- `remaining_input_after` — `remaining_input_before − consumed_input` (the unconsumed
  pool shrinks by exactly what was consumed).
- `next_round_working_count` — `produced_output` (produced stitches carry forward as
  the working set of the next round). Produced stitches are **never** added back into
  `remaining_input_after`; doing so would count output production as unconsumed input,
  which A1 explicitly forbids.

Underflow (clamped consumption) is itself a violation: an operation must be applied
exactly as its semantics prescribe, never silently reduced to fit the available
working set.

- **Predicate:**
  - `∀ step s: s.available_after == s.available_before − s.consume`
  - `∀ step s: s.available_after ≠ s.available_before − s.consume + s.produce`
    (production must not be folded into the unconsumed pool)
- **Enforced by:** `engine._evaluate_axioms` (intended vs. actual consume/produce,
  plus the two A1 inequalities above), and the execution-failure guard that flags
  underflow.
- **Why it matters:** guarantees the trace is an honest accounting of stitches; no
  step is free, none double-counted, and produced output is never misbooked as
  unconsumed input.

## A2 — Increase semantics

A supported increase consumes one stitch and produces two, giving net `+1`. All
supported increase operations (e.g. `inc`, and compound increases) must satisfy this.

- **Predicate:** `∀ inc step s: s.produce - s.consume == +1`

## A3 — Decrease semantics

A supported decrease consumes two stitches and produces one, giving net `-1`. All
supported decrease operations must satisfy this.

- **Predicate:** `∀ dec step s: s.produce - s.consume == -1`

## A4 — Repeat semantics

For a repeat of N, total consumption = consumption-per-repeat × N and total
production = production-per-repeat × N. No operation is silently discarded at
repeat or group boundaries (including trailing repeats after a grouped expression).

- **Predicate:** `∀ round r: executed_steps(r) == expanded_steps(r)`

## A5 — Round closure

A closed round (joined or spiral) must consume exactly the available working
stitches; otherwise an explicitly supported construction operation must state
otherwise. The foundation round (which *establishes* the working set) is exempt, as
is any round containing an unsupported operation (closure cannot be verified there).

- **Predicate:** `∀ closed round r: r.available_after == 0`

## A6 — Declared count consistency

A declared ending stitch count (`R<n> end=N:`) must equal the calculated ending
count. A mismatch is a genuine error, never silently overridden by the declaration.

- **Predicate:** `∀ round r with declared_end d: d == r.calculated_end`

## A7 — Dependency integrity

A downstream round receives the *actual* ending count of its predecessor, never the
predecessor's declared count once a mismatch has occurred. This prevents a single
upstream error from cascading into false downstream "success".

- **Predicate:** `∀ round r[i] (i>0): r[i].start == r[i-1].actual_end`

## A8 — Root-cause integrity

Derived errors retain all relevant upstream root-cause identifiers; a derived
mismatch must not be reported as an independent primary error. A downstream
underflow cites every upstream round that is itself deficient.

- **Predicate:** `∀ derived finding f: f.root_cause_ids nonempty when f is derived`

## A9 — Unsupported operation safety

An unknown or unsupported operation must never silently pass; it yields an explicit
`UNSUPPORTED` result and can never produce a `VERIFIED_PASS` trace.

- **Predicate:** `∀ unsupported step s: s.status == UNSUPPORTED and trace.status != VERIFIED_PASS`

## A10 — Determinism

Identical inputs, engine versions, configuration, and environment-independent
semantics must produce identical normalized verification results. Verified by running
every fixture twice and comparing normalized output (`determinism` stage).

- **Predicate:** `∀ inputs x: run(x) == run(x)` (bit-identical normalized output)

## A11 — No false success on execution failure

An exception, timeout, parser failure, or incomplete validation must never be
represented as a successful clean pattern. The base execution status is derived
*before* axiom evaluation so A11 reads a meaningful status.

- **Predicate:** `if execution_error(t): t.status != VERIFIED_PASS`

## A12 — Source traceability

Every machine-generated finding must carry the source location, rule identifier,
evidence, and the calculation required to reproduce it. This makes every verdict
auditable and replayable.

- **Predicate:** `∀ finding f: f.source_location and f.rule_id and f.evidence nonempty`

---

## Extending the axiom set

New axioms are added by appending to `AXIOMS` in
`src/crochet_checker/verification/axioms.py` **and** implementing a corresponding
check in the verification pipeline. An axiom without an executable check is not
counted as verified. The gate never claims an axiom holds on the basis of human
approval or documentation alone.
