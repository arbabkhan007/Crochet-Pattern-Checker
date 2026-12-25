# System Design — Crochet Pattern Checker

**Date:** 2026-12-11 · **Status:** machine-authored, no human approval.

## 1. Design principles (spec §2)

1. Deterministic calculations are performed by code, never guessed by an AI model.
2. Declared counts are never trusted; every operation is independently calculated.
3. Actual calculated counts are preserved separately from declared counts and propagated
   through dependent rounds.
4. Malformed instructions are never silently repaired; ambiguous instructions are never
   silently converted into errors; unsupported features are never silently passed.
5. Every finding carries traceable evidence (source location, expected/actual values).
6. AI reviewers are supplementary; they never override deterministic results.
7. A transparent incomplete result is preferred over a false success.

## 2. Architecture

```
┌─────────────────────────────────────────────────────────────────────┐
│  Entry points:  CLI (cli.py) · Python API (api/) · Web (web/app.py) │
│               PDF pipeline (pdf/) · Visualizer (visualization/)     │
├─────────────────────────────────────────────────────────────────────┤
│  application.py  — cross-subsystem orchestrator (one call path)     │
├─────────────────────────────────────────────────────────────────────┤
│  verification/  — AUTHORITATIVE deterministic engine                │
│    engine.py      canonical stitch-arithmetic engine (ONE authority)│
│    operations.py  operation semantics (consume/produce)             │
│    parser.py      production parser                                 │
│    axioms.py      executable axioms A1–A12                          │
│    reference.py   INDEPENDENT reference verifier (own parser+math)  │
│    determinism.py repeatability check                               │
│    corpus.py      fixture corpus + comparison                       │
│    release_gate.py  verdict wrapper (PASS/FAIL/INCOMPLETE)          │
│    verify.py      8-stage gate runner                               │
├─────────────────────────────────────────────────────────────────────┤
│  semantic/  — construction / assembly / dimensions / materials /    │
│               gauge / consistency / ambiguity classification        │
│  (compositional façade over validation/advanced_checks/)            │
├─────────────────────────────────────────────────────────────────────┤
│  ai_review/  — multi-AI orchestration (compositional façade over    │
│                ai_providers/); reviewers are supplementary only     │
├─────────────────────────────────────────────────────────────────────┤
│  reporting/  — findings, scoring, JSON / Markdown / PDF reports     │
├─────────────────────────────────────────────────────────────────────┤
│  core/  — shared models, types, errors, results (compositional)     │
└─────────────────────────────────────────────────────────────────────┘
```

## 3. The single authoritative engine

`verification/engine.py:verify_text` is the ONE authoritative deterministic calculation
engine. All six production entry points route through it and expose its COMPLETE
normalized output (`EngineTrace.to_dict()` — status, steps, findings, axioms, counts),
which `verification/entry_points.py` compares for exact equality:

1. CLI — `check --json` includes `canonical_engine`
2. Python API — `application.review_pattern` returns `engine_trace`
3. PDF extraction — `pdf/extraction.py:verify_pdf`
4. Web/HTTP batch — `POST /api/verify/batch`
5. Visualizer export — `visualization/export.py`
6. Process-isolated — `verification/timeout.py` (full step trace)

The release gate runs all six (`verify.py::_stage_production_entry_points`): a
missing or unexecuted entry point is `CHECK_INCOMPLETE` and forces
`MACHINE_VERIFICATION_INCOMPLETE`; a divergence is `CHECK_FAIL`. The legacy
`engine/` package is a separate construction-simulation engine retained for
comparison; it is NOT the verification authority.

## 4. Independent verification (spec §8)

`verification/reference.py` implements a fully independent verifier:
- its own tokenizer and recursive-descent parser (`ref_parse_pattern`),
- its own arithmetic (`_ref_step`, `verify_independent`),
- **zero imports** of the production parser or engine.

`compare_normalized` compares complete normalized outputs (not just final counts).
Cross-implementation agreement is scoped to fixtures the reference can fully model;
the reference is intentionally lenient on round-closure (see KNOWN_FAILURES.md).

## 5. Axioms A1–A12

Executable in `verification/axioms.py`, specified in
`docs/verification/ENGINE_VERIFICATION_AXIOMS.md`:
A1 stitch conservation · A2 increase correctness · A3 decrease correctness ·
A4 repeat correctness · A5 round/row closure · A6 declared-count integrity ·
A7 dependency integrity · A8 root-cause integrity · A9 unsupported-operation safety ·
A10 determinism · A11 no false success · A12 source traceability.

## 6. Verdict model (spec §16)

Exactly three machine verdicts: `MACHINE_VERIFIED_PASS`, `MACHINE_VERIFIED_FAIL`,
`MACHINE_VERIFICATION_INCOMPLETE`. No human approval, adjudication, or sign-off exists
in the gate. Precedence: a failed executed check is never hidden by an incomplete
check. `verification/release_gate.py` wraps `verify.run_gate` and enforces this.

## 7. Data flow

```
pattern text ──► production parser ──► canonical engine ──► EngineTrace
                      │                      │
                      │                      ├─► axioms A1–A12
                      │                      ├─► determinism re-run
                      │                      └─► independent verifier ──► compare
                      ▼
              semantic/ (construction, gauge, materials, consistency,
                         identity-aware ambiguity classification)
                      ▼
              ai_review/ (10 independent roles, own prompt + own provider
                          call each; consensus AFTER all reviews finish;
                          agreements/disagreements by issue + location)
                      ▼
              reporting/ (findings: classification/severity/offsets/category
                          preserved · scoring: per-category deductions,
                          explicit severity caps, unassessed visible)
                      ▼
              JSON / Markdown / PDF reports (physical testing always excluded)
```

Scoring categories (spec §15): `stitch_arithmetic` 30 · `instruction_clarity` 15 ·
`construction_assembly` 15 · `gauge_dimensions` 10 · `materials` 10 ·
`cross_section` 10 · `pdf_publication` 10. A finding deducts only from its own
category; propagated consequences deduct once at the root and keep their
locations; AI findings are supplementary (never deduct, never override);
categories whose pipeline did not run (e.g. `pdf_publication` in a text-only
review) score 0 and are listed under `unassessed_categories`. Explicit caps:
critical stitch-count error 49 · confirmed error 74 · warning 89.

## 8. Error handling & false-positive control (spec §18)

Findings are classified as CONFIRMED_ERROR, WARNING, AMBIGUITY, UNDERSPECIFIED,
UNSUPPORTED, NOT_ASSESSED, or INFORMATION (plus CONTRADICTION for conflicting
stated quantities). Missing information is never converted into a confirmed
error, and an engine warning (e.g. unsupported operation) is never promoted to
CONFIRMED_ERROR. `semantic/ambiguity.py` implements the deterministic
classification with **quantity-identity checks**: two stated totals conflict only
when they share the same unit and are not scoped to different components;
approximate statements stay AMBIGUOUS. Stuffing instructions,
intentionally-open components, and alternative stitch conventions are protected
by the false-positive regression register in `tests/regression/` plus the
FP/FN benchmark fixtures `amb_06`–`amb_09`.

## 9. Security (spec §20)

Uploaded patterns/PDFs are untrusted: file-size limits, safe temp dirs, path-traversal
protection, timeout enforcement via process isolation (`verification/timeout.py`),
no uncontrolled code execution, no API-key exposure.

## 10. Limitations

See `docs/verification/KNOWN_FAILURES.md`. Physical testing is excluded.

## 11. V2 verification architecture (final reliability correction)

**Independent re-execution (no skips).** The corpus stage buckets every fixture —
`corpus = matching + divergent + unsupported + unexecuted + reference_errors +
engine_crashes` — and asserts the invariant. Both-executed fixtures get the complete
normalized comparison (any disagreement = divergence = FAIL); both-UNSUPPORTED is
recorded (rule 4) and never counted as agreement; both-reject with identical error
classification is `unexecuted` (agreement on rejection, never a verified match);
one-sided outcomes are genuine divergences. The reference implements §6 underflow as
partial execution + VERIFIED_FAIL independently of the engine.

**Platform evidence.** Each CI matrix node writes an artifact (schema v2) carrying
runtime-detected OS, runner identity, CI run/job ids, commit sha, engine/axiom
versions, fixture corpus hash, full test summary, platform verdict and timestamp.
Aggregation validates every field: label vs detected OS, filename vs label, CI
context, non-empty runner/CI ids, 40-hex revision, summary arithmetic, verdict
vocabulary, non-future timestamp; cross-artifact it requires identical
revision/versions/corpus hash/CI run id and timestamps within 48 h. Missing ⇒
INCOMPLETE; invalid/duplicate/stale/wrong-platform ⇒ FAIL. The release verdict is
`MACHINE_VERIFIED_PASS` only with all three platforms valid and passing; otherwise
the JSON/MD carry `verdict = MACHINE_VERIFICATION_INCOMPLETE` (or FAIL) plus an
explicit `scope` (e.g. "self-platform only … never a global cross-platform release
PASS"). `--strict` is node-strict under `--self-platform` (own platform) and
release-strict otherwise (full matrix).

**Scoring.** The numeric score (0–100) and the verdict are separate claims.
Disclosure: `assessed_count`, `assessed_weight_pct`, `earned_marks`,
`coverage_pct`, `score_confidence`, `verdict_basis`, `unassessed_categories`.
Verdict precedence: nothing assessed ⇒ INSUFFICIENT_INFORMATION; engine not
VERIFIED_PASS ⇒ FAIL/INSUFFICIENT; critical stitch defect ⇒ FAIL; confirmed errors ⇒
NEEDS_REVISION/FAIL; partial coverage ⇒ INSUFFICIENT_INFORMATION; only full coverage
can reach PASS/PASS_WITH_WARNINGS.

**PDF quality vs extraction.** `pdf/extraction.py` answers what the text says;
`pdf/quality.py` opens the real PDF and inspects pages (overflow, overlap, fonts,
readability, image resolution/blur/missing, numbering, header/footer collisions,
broken symbols, page-break orphans, tables, finished-project image). Every check is
always present with PASS/FAIL/INCOMPLETE. Backend missing or document unopenable ⇒
INCOMPLETE. `should_assess_pdf_publication` gates the scoring category — an
extraction round-trip never assesses publication quality.

**AI independence.** Per-role executions record provider, model, status, error,
input hash and result hash. The independence report counts distinct providers,
distinct models and executions: one model across ten roles = 1 distinct model +
10 executions (explicit statement, never "ten independent AI systems"). Optional
`min_distinct_models` is enforced (`INSUFFICIENT_DIVERSITY` when unmet). Consensus
runs after all reviews and sets `overrides_deterministic = False`.

**Report-failure protection.** Report writers capture per-file exceptions as
`reporting` FAIL checks; the verdict is re-derived and reports are rewritten once so
the re-read JSON and Markdown always carry the same final verdict.
