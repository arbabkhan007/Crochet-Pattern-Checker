# LESSONS.md — rules to read before every task

Distilled from `consensus_lessons/` (158 records), `docs/AI_AND_LEARNING.md`
and the Part 2 backend audit. Records live in `consensus_lessons/<id>/`
(`wrong.txt`, `corrected.txt`, `lesson.txt`, `meta.json`); drafts from
`crochet-check report-mistake` sit unapproved in `consensus_lessons_drafts/`.

## Stitch counts

1. A stated count is a claim to prove, never an input. Recompute it from
   the clauses; if write-up and clauses disagree, the clauses win and the
   stated count is the error.
2. A repeat must tile the previous round exactly. Leftover stitches and
   overdraws are errors, not rounding.
3. `invdec`/`dec` consume 2 and make 1; `inc` consumes 1 and makes 2;
   bobble/popcorn/cluster/shell consume 1 and make 1; chains make 0
   counted stitches (foundation chains excepted).
4. Foundation chain/row defines the base count. Round 1 works into it —
   both sides for an oval chain — and consumes no round before it.
5. `ch 0` is an error. Bulleted (`•`) and `1)` round prefixes are
   ordinary rounds. Loop-qualified rounds (`BLO sc around`, `FLO: …`)
   and groups in one stitch (`(5 dc) in next st`) are ordinary rounds too.
6. Multi-piece work: each piece consumes only its own previous round.
   Work-onto/join rounds consume the named piece's stitches, not the
   body's — when the checker cannot tell, it must say so (rule 9).

## Verdict honesty

7. One shared verdict — `PASS` / `FAIL` / `NEEDS_REVIEW` from
   `verification.verdict.shared_verdict` — for web, CLI and both engines.
   Per-engine statuses stay visible in the `engines` detail; never present
   PASS beside a failing engine.
8. FAIL only on a determinative checker ERROR. Canonical/axiom-only
   disagreement is NEEDS_REVIEW, not FAIL: coverage gaps are not proof
   the pattern is wrong.
9. Unreadable input (empty, gibberish, prose-only, unreadable PDF text,
   dropped pieces, unparseable lines) is `NEEDS_REVIEW` — never PASS and
   never a false ERROR. If the parser cannot read it, say so.
10. Warnings are not errors. Advisory lessons (warnings-only) stay
    advisory; do not promote them to make a test pass.

## Lessons process (Part 1)

11. Reproduce the mistake first, with a synthetic input. Record it with
    `crochet-check report-mistake <file>` (draft only). A draft never
    changes behavior until a person fills it in, sets
    `status=approved` + `approved_by`, and moves it into
    `consensus_lessons/`.
12. CI replays every approved/legacy record against legacy + canonical +
    axioms + web + CLI (`tests/test_lessons_replay.py`, plus
    `scripts/check_consensus.py`). A red replay means an old mistake
    returned: fix the checker, not the record. Record changes need
    human approval.
13. Never let automation edit checker rules, expected answers or tests
    by itself. No special-casing test strings; never weaken, skip or
    delete tests to go green.
14. One commit per fix, with a test. Verify each step of a multi-step
    shell sequence independently (counts, greps) — a `&&` short-circuit
    once silently dropped a test append that was reported as verified.

## Limits, safety, PDFs

15. Respect input-size, repeat-expansion and time limits. Refusals are
    clean (`NEEDS_REVIEW`, HTTP 400/413/422, one-line CLI errors) —
    never a traceback shown to a user. Uploads are read bounded, before
    parsing.
16. Keep the web guards on: same-origin CORS by default, per-IP rate
    limit, SSRF-guarded URL import (public hosts only, redirects
    re-validated, byte/time caps), security headers.
17. Never claim physical testing or toy safety, in code, PDFs or docs.
    Standard footer: “Stitch counts verified · not physically tested”.
18. Changing a ruleset source requires a deliberate golden-manifest hash
    refresh (`tests/golden_fixtures/manifest.json`) after reviewing the
    findings — never a blind re-hash.
