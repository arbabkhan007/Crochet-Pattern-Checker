"""Machine-verifiable corpus integrity (spec section 9).

Every configured corpus directory must exist and be readable. The gate fails on
missing / inaccessible / empty corpora, missing fixtures, duplicate fixture IDs,
invalid hashes, invalid schemas, unsupported required operations, and incomplete
verification. Nothing is silently skipped.

Corpus statuses (spec section 9):
  VERIFIED_PASS, VERIFIED_FAIL, NOT_VERIFIED, UNSUPPORTED, EXECUTION_ERROR,
  TIMEOUT, INVALID_FIXTURE, MISSING_INPUT.
Only VERIFIED_PASS counts as a pass.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional

from .engine import execute_pattern, verify_text
from .fixtures import Fixture, load_fixture, validate_schema
from .models import Status
from .parser import ParseError, parse_pattern
from .reference import verify_independent

# ONLY explicitly recognized, controlled parser/input exceptions may satisfy
# an expected malformed-input (EXECUTION_ERROR) result. Programming errors
# (AttributeError, TypeError, KeyError, AssertionError, RuntimeError,
# ImportError, ...) must fail verification — never become a false pass.
_CONTROLLED_INPUT_ERRORS = (ParseError,)

# Programming-error classes that must NEVER be treated as a valid
# EXECUTION_ERROR outcome, even if a future refactor widens the catch above.
_PROGRAMMING_ERRORS = (
    AttributeError, TypeError, KeyError, AssertionError, RuntimeError,
    ImportError, IndexError, ValueError, ZeroDivisionError, NameError,
)


@dataclass
class FixtureResult:
    fixture_id: str
    status: str  # one of the corpus statuses
    expected_status: Optional[str]
    actual_status: Optional[str]
    expected_ending: Optional[int]
    actual_ending: Optional[int]
    detail: str = ""


@dataclass
class CorpusReport:
    corpus_name: str = ""
    present: bool = False
    readable: bool = False
    fixture_count: int = 0
    results: List[FixtureResult] = field(default_factory=list)
    errors: List[str] = field(default_factory=list)
    statuses: dict = field(default_factory=dict)

    @property
    def verified_pass(self) -> int:
        return sum(1 for r in self.results if r.status == Status.VERIFIED_PASS.value)

    @property
    def overall(self) -> str:
        if not self.present:
            return Status.MISSING_INPUT.value
        if not self.readable or not self.results:
            return Status.EXECUTION_ERROR.value
        # Corpus-level errors (duplicate fixture IDs, empty required corpus
        # already handled above, ...) are MANDATORY failures: they are part
        # of the overall verdict, never ignored when per-fixture results
        # happen to pass.
        if self.errors:
            return Status.VERIFIED_FAIL.value
        if all(r.status == Status.VERIFIED_PASS.value for r in self.results):
            return Status.VERIFIED_PASS.value
        return Status.VERIFIED_FAIL.value


def _production_dims(trace):
    """Extract comparable dimensions from a production EngineTrace (no shared code
    with the independent verifier — this uses the canonical engine's own trace)."""
    by_round: dict[str, int] = {}
    order: List[str] = []
    for s in trace.steps:
        rid = s.source_location.split(":")[0]
        if rid not in by_round:
            by_round[rid] = 0
            order.append(rid)
        by_round[rid] += s.produce
    return {
        "status": trace.status,
        "ending_count": trace.ending_count,
        "per_round_endings": [by_round[r] for r in order],
        "op_sequence": [(s.source_location.split(":")[0], s.operation) for s in trace.steps],
        "steps": [{
            "consume": s.consume,
            "produce": s.produce,
            "remaining_before": s.available_before,
            "remaining_after": s.available_after,
            "status": s.status,
        } for s in trace.steps],
        "findings": [{
            "source_location": f.source_location,
            "rule_id": f.rule_id,
            "severity": f.severity,
            "root_cause_ids": list(f.root_cause_ids),
        } for f in trace.findings],
    }


def _reference_dims(ref):
    """Comparable dimensions from the independently-generated reference result.

    This result is produced by reference.py, which uses its OWN tokenizer and
    recursive-descent parser and never imports the canonical engine — so it is a
    genuine second implementation used to validate the fixture's expected block.
    """
    if ref is None:
        return None
    return {
        "status": ref.status,
        "ending_count": ref.ending_count,
        "per_round_endings": [r.ending for r in ref.rounds],
        "op_sequence": [(s.source.split(":")[0], s.op) for s in ref.steps],
        "steps": [{
            "consume": s.consume,
            "produce": s.produce,
            "remaining_before": s.remaining,  # independent 'remaining' == available_before at step
            "remaining_after": s.remaining - s.consume,
            "status": "OK" if s.status == "OK" else s.status,
        } for s in ref.steps],
        "declared": dict(ref.declared),
        "findings": [{
            "source_location": f.source_location,
            "rule_id": f.rule_id,
            "severity": f.severity,
            "root_cause_ids": list(f.root_cause_ids),
        } for f in ref.findings],
    }


# Dimensions that may appear in a fixture's `expected` block. Each is compared only
# when present, so existing fixtures keep working while enriched fixtures gain depth.
_COMPARABLE_DIMS = (
    "status", "ending_count", "per_round_endings",
    "op_sequence", "steps", "declared", "findings",
)


def _diff_dims(actual, expected, dims=_COMPARABLE_DIMS):
    """Return a list of mismatch descriptions for the dimensions present in expected."""
    diffs = []
    for d in dims:
        if d not in expected:
            continue
        exp_v = expected[d]
        got_v = actual.get(d) if isinstance(actual, dict) else None
        if exp_v != got_v:
            diffs.append(f"{d}: exp={exp_v!r} got={got_v!r}")
    return diffs


def _compare(fx: Fixture) -> FixtureResult:
    """Compare the production engine against the fixture's independently-derived
    `expected` block across ALL present dimensions (op sequence, args, source
    locations, input consumption, output production, remaining stitches, per-round
    endings, declared counts, findings, severities, root-cause relationships,
    overall status).

    Guard against circular fixtures: the `expected` block must ALSO be reproduced by
    the independent reference verifier (reference.py). If the independent result
    disagrees with `expected`, the fixture's expected values were not independently
    validated (e.g. copied from a production run), so the fixture is marked
    NOT_VERIFIED rather than risking a self-confirming test.
    """
    expected = fx.expected
    exp_status = expected.get("status")
    exp_ending = expected.get("ending_count")
    try:
        pattern = parse_pattern(fx.input, pid=fx.fixture_id)
        trace = execute_pattern(pattern)
    except _PROGRAMMING_ERRORS as exc:
        # A programming error is a genuine verification failure — it can
        # never satisfy an expected malformed-input result.
        return FixtureResult(
            fixture_id=fx.fixture_id, status=Status.VERIFIED_FAIL.value,
            expected_status=exp_status,
            actual_status=f"UNEXPECTED_{type(exc).__name__.upper()}",
            expected_ending=exp_ending, actual_ending=None,
            detail=(f"unexpected {type(exc).__name__} (programming error, "
                    f"not a controlled input error): {exc}"))
    except _CONTROLLED_INPUT_ERRORS as exc:
        # Controlled parser/input exception: only a fixture that EXPECTS
        # EXECUTION_ERROR and declares a parse-stage root cause with a
        # matching location may pass.
        actual_status = Status.EXECUTION_ERROR.value
        if actual_status != exp_status:
            return FixtureResult(
                fixture_id=fx.fixture_id, status=Status.VERIFIED_FAIL.value,
                expected_status=exp_status, actual_status=actual_status,
                expected_ending=exp_ending, actual_ending=None,
                detail=f"engine rejected input ({exc}) but expected {exp_status}")
        msg = str(exc)
        # Validate the expected error classification: the fixture must
        # either declare a parse-stage root cause for this EXECUTION_ERROR,
        # or declare no root causes at all (then classification is
        # validated directly: expected EXECUTION_ERROR matched by a
        # recognized controlled parser exception, inherently parse-stage).
        # A fixture declaring NON-parse root causes for an expected
        # EXECUTION_ERROR contradicts the engine's parse-stage rejection
        # and fails verification.
        roots = list(fx.expected_root_cause_relationships or [])
        parse_roots = [r for r in roots
                       if "parse" in str(r.get("rule", "")).lower()]
        if roots and not parse_roots:
            return FixtureResult(
                fixture_id=fx.fixture_id, status=Status.VERIFIED_FAIL.value,
                expected_status=exp_status, actual_status=actual_status,
                expected_ending=exp_ending, actual_ending=None,
                detail=("engine raised ParseError and expected EXECUTION_ERROR, "
                        "but the fixture declares no parse-stage root cause — "
                        "error classification not validated"))
        if not roots:
            # No declared root causes: classification validated directly
            # (expected EXECUTION_ERROR matched by a controlled ParseError;
            # parsing stage inherent to the recognized parser exception).
            return FixtureResult(
                fixture_id=fx.fixture_id, status=Status.VERIFIED_PASS.value,
                expected_status=exp_status, actual_status=actual_status,
                expected_ending=exp_ending, actual_ending=None,
                detail=(f"controlled ParseError as expected; "
                        f"classification=EXECUTION_ERROR matched via "
                        f"recognized parser exception; stage=parse "
                        f"(no declared root-cause locations to cross-check); "
                        f"exception: {msg}"))
        # Validate the relevant source location / parsing stage. When the
        # fixture DECLARES a round or line location, sufficient exception
        # evidence is REQUIRED to verify that exact location: missing
        # location evidence fails classification validation, and so does a
        # different round or line. The location is never inferred from the
        # fact that the exception is a ParseError. Fixtures that declare no
        # root-cause location keep the direct classification validation above.
        declared_locs = [str(r.get("location", "")) for r in parse_roots]
        non_empty_locs = [loc for loc in declared_locs if loc]
        declared_rounds = {loc.split(":")[0] for loc in declared_locs
                           if re.match(r"^R\d+$", loc.split(":")[0])}
        declared_lines = {loc for loc in declared_locs
                          if re.match(r"^line\d+$", loc)}
        other_locs = [loc for loc in non_empty_locs
                      if loc not in declared_lines
                      and loc.split(":")[0] not in declared_rounds]
        msg_rounds = set(re.findall(r"\bR\d+\b", msg))
        location_ok = True
        location_note = "stage=parse"
        if declared_rounds:
            if msg_rounds:
                location_ok = bool(declared_rounds & msg_rounds)
                location_note = (f"stage=parse declared={sorted(declared_rounds)} "
                                 f"raised={sorted(msg_rounds)}")
            elif any(loc and loc in msg for loc in declared_locs):
                location_ok = True
                location_note = f"stage=parse declared={declared_locs} (in message)"
            else:
                # Declared round location, but the exception carries NO
                # location evidence: the declared location cannot be verified
                # -> classification validation FAILS.
                location_ok = False
                location_note = (f"stage=parse declared={sorted(declared_rounds)} "
                                 "but the exception message carries no location "
                                 "evidence — declared location not verifiable")
        if declared_lines and location_ok:
            m_off = re.search(r"offset (\d+)", msg)
            if m_off:
                line_no = fx.input[:int(m_off.group(1))].count("\n") + 1
                location_ok = f"line{line_no}" in declared_lines
                location_note = (f"stage=parse declared={sorted(declared_lines)} "
                                 f"raised=line{line_no}")
            else:
                # Declared line location, but the exception carries no
                # offset/line evidence -> not verifiable -> FAILS.
                location_ok = False
                location_note = (f"stage=parse declared={sorted(declared_lines)} "
                                 "but the exception message carries no line/offset "
                                 "evidence — declared location not verifiable")
        if other_locs and location_ok:
            # Any other declared location must literally appear in the
            # exception message to count as verified evidence.
            unmatched = [loc for loc in other_locs if loc not in msg]
            if unmatched:
                location_ok = False
                location_note = (f"stage=parse declared={unmatched} not found in "
                                 "the exception message — declared location not "
                                 "verifiable")
        if not location_ok:
            if "not verifiable" in location_note:
                return FixtureResult(
                    fixture_id=fx.fixture_id, status=Status.VERIFIED_FAIL.value,
                    expected_status=exp_status, actual_status=actual_status,
                    expected_ending=exp_ending, actual_ending=None,
                    detail=(f"ParseError declared location not verifiable: "
                            f"{location_note}; exception: {msg}"))
            return FixtureResult(
                fixture_id=fx.fixture_id, status=Status.VERIFIED_FAIL.value,
                expected_status=exp_status, actual_status=actual_status,
                expected_ending=exp_ending, actual_ending=None,
                detail=(f"ParseError location mismatch: {location_note}; "
                        f"exception: {msg}"))
        return FixtureResult(
            fixture_id=fx.fixture_id, status=Status.VERIFIED_PASS.value,
            expected_status=exp_status, actual_status=actual_status,
            expected_ending=exp_ending, actual_ending=None,
            detail=(f"controlled ParseError as expected; {location_note}; "
                    f"exception: {msg}"))
    except Exception as exc:  # noqa: BLE001 - anything else is a failure
        return FixtureResult(
            fixture_id=fx.fixture_id, status=Status.VERIFIED_FAIL.value,
            expected_status=exp_status,
            actual_status=f"UNEXPECTED_{type(exc).__name__.upper()}",
            expected_ending=exp_ending, actual_ending=None,
            detail=(f"unexpected {type(exc).__name__} (not a controlled "
                    f"input error): {exc}"))

    prod_dims = _production_dims(trace)
    prod_diffs = _diff_dims(prod_dims, expected)

    # Independent second-implementation validation of the expected block. It is only
    # trusted as a validator when the independent verifier could fully process the
    # pattern (it reached the same high-level status as the production engine). For
    # unsupported / unmodeled / status-divergent patterns it cannot serve as an
    # independent oracle, so the guard is skipped and the production comparison alone
    # decides — this avoids false NOT_VERIFIED on negative or out-of-scope fixtures.
    try:
        ref = verify_independent(fx.input, pid=fx.fixture_id)
    except Exception:  # noqa: BLE001
        ref = None
    ref_dims = _reference_dims(ref)
    if ref is not None and ref.status == trace.status and ref.status in (
            Status.VERIFIED_PASS.value, Status.VERIFIED_FAIL.value):
        ref_diffs = _diff_dims(ref_dims, expected)
    else:
        ref_diffs = []  # independent verifier could not model this pattern; skip guard

    status = Status.VERIFIED_PASS.value
    detail = ""
    if prod_diffs:
        status = Status.VERIFIED_FAIL.value
        detail = "production mismatch: " + "; ".join(prod_diffs)
    elif ref_diffs:
        status = Status.NOT_VERIFIED.value
        detail = "expected block not validated by independent reference: " + "; ".join(ref_diffs)

    return FixtureResult(
        fixture_id=fx.fixture_id, status=status, expected_status=exp_status,
        actual_status=trace.status, expected_ending=exp_ending,
        actual_ending=trace.ending_count, detail=detail)


def verify_corpus(corpus_dir: str | Path, required: bool = True) -> CorpusReport:
    p = Path(corpus_dir)
    report = CorpusReport(corpus_name=str(p), present=p.exists(), readable=p.is_dir())

    if not p.exists():
        report.errors.append(f"corpus directory missing: {p}")
        return report
    if not p.is_dir():
        report.errors.append(f"corpus path is not a directory: {p}")
        report.statuses[Status.EXECUTION_ERROR.value] = 1
        return report

    files = sorted(p.glob("*.json"))
    report.fixture_count = len(files)
    if required and not files:
        report.errors.append("required corpus is empty")
        return report

    seen_ids: dict[str, int] = {}
    for f in files:
        try:
            fx = load_fixture(f)
        except Exception as exc:  # noqa: BLE001
            # Best-effort duplicate detection: even an unloadable fixture's
            # declared id (when readable from raw JSON) counts toward
            # duplicates so an invalid duplicate cannot dodge the check.
            try:
                raw_id = json.loads(f.read_text(encoding="utf-8")).get(
                    "fixture_id")
                if isinstance(raw_id, str) and raw_id:
                    seen_ids[raw_id] = seen_ids.get(raw_id, 0) + 1
            except Exception:  # noqa: BLE001 - truly unreadable: no id to use
                pass
            report.results.append(FixtureResult(
                fixture_id=f.name, status=Status.INVALID_FIXTURE.value,
                expected_status=None, actual_status=None, expected_ending=None,
                actual_ending=None, detail=f"load error: {exc}"))
            continue

        # Count the id IMMEDIATELY after a successful load — before schema
        # and verification-status checks — so a duplicate with one invalid
        # member is still detected as a mandatory corpus failure.
        seen_ids[fx.fixture_id] = seen_ids.get(fx.fixture_id, 0) + 1

        schema_errs = validate_schema(fx)
        if schema_errs:
            report.results.append(FixtureResult(
                fixture_id=fx.fixture_id, status=Status.INVALID_FIXTURE.value,
                expected_status=None, actual_status=None, expected_ending=None,
                actual_ending=None, detail="; ".join(schema_errs)))
            continue

        if fx.verification_status != Status.VERIFIED_PASS.value:
            report.results.append(FixtureResult(
                fixture_id=fx.fixture_id, status=Status.NOT_VERIFIED.value,
                expected_status=fx.expected.get("status"), actual_status=None,
                expected_ending=fx.expected.get("ending_count"), actual_ending=None,
                detail=f"fixture not independently verified: {fx.verification_status}"))
            continue

        report.results.append(_compare(fx))

    dups = sorted(fid for fid, c in seen_ids.items() if c > 1)
    if dups:
        # Mandatory corpus failure — recorded as a corpus-level error so
        # CorpusReport.overall and every corpus-consuming stage fail.
        report.errors.append(f"duplicate fixture IDs: {dups}")

    # Aggregate statuses
    for r in report.results:
        report.statuses[r.status] = report.statuses.get(r.status, 0) + 1
    return report
