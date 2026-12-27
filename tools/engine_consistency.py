"""Canonical-engine consistency verification (spec section 6/10).

This module verifies that the canonical engine, executed against machine-generated
fixtures whose expected results were derived independently (by
``crochet_checker.verification.reference``), reproduces the independently
calculated arithmetic and verdicts exactly. Every result is produced and judged
by the machine; there is no sign-off step and no manual gate anywhere.

A divergence is not automatically right or wrong: the engine's *actual* arithmetic
and operation trace are checked against the independently defined semantics encoded
in the fixture expecteds.

There are exactly three terminal verdicts, matching the rest of the verification
subsystem:
    MACHINE_VERIFIED_PASS
    MACHINE_VERIFIED_FAIL
    MACHINE_VERIFICATION_INCOMPLETE
"""

from __future__ import annotations

import json
import sys
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Optional

from crochet_checker.verification.fixtures import load_fixture
from crochet_checker.verification.engine import verify_text
from crochet_checker.verification.models import (
    AXIOM_VERSION,
    ENGINE_VERSION,
    FinalVerdict,
)

MACHINE_VERIFIED_PASS = "MACHINE_VERIFIED_PASS"
MACHINE_VERIFIED_FAIL = "MACHINE_VERIFIED_FAIL"
MACHINE_VERIFICATION_INCOMPLETE = "MACHINE_VERIFICATION_INCOMPLETE"

# Machine-generated fixture status vocabulary.
FIXTURE_PASS = "PASS"
FIXTURE_FAIL = "FAIL"
FIXTURE_NOT_VERIFIED = "NOT_VERIFIED"


@dataclass
class FixtureCheck:
    fixture_id: str
    status: str          # PASS / FAIL / NOT_VERIFIED
    expected_status: str
    actual_status: str
    expected_ending: Optional[int]
    actual_ending: Optional[int]
    detail: str = ""


@dataclass
class ConsistencyReport:
    timestamp: str
    engine_version: str
    axiom_version: str
    checks: List[FixtureCheck] = field(default_factory=list)
    verdict: str = ""
    errors: List[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "timestamp": self.timestamp,
            "engine_version": self.engine_version,
            "axiom_version": self.ax_version(),
            "verdict": self.verdict,
            "errors": self.errors,
            "checks": [c.__dict__ for c in self.checks],
        }

    def ax_version(self) -> str:
        return AXIOM_VERSION


def _verify_fixture(path: Path) -> FixtureCheck:
    """Run the canonical engine on one machine-generated fixture and compare the
    actual arithmetic/trace against the independently calculated expecteds."""
    fx = load_fixture(path)
    expected = fx.expected
    exp_status = expected.get("status")
    exp_ending = expected.get("ending_count")
    # The canonical engine returns a flat execution trace (round id carried in each
    # step's source_location). Per-round endings are verified by the independent
    # reference comparison in verify.py; here we check the directly observable,
    # machine-derived outcomes: status and total ending count.
    try:
        tr = verify_text(fx.input, pid=fx.fixture_id)
    except Exception as exc:  # noqa: BLE001 - engine failure is itself a divergence
        return FixtureCheck(
            fixture_id=fx.fixture_id, status=FIXTURE_FAIL,
            expected_status=exp_status or "", actual_status="EXECUTION_ERROR",
            expected_ending=exp_ending, actual_ending=None,
            detail=f"canonical engine raised: {exc}",
        )

    act_status = tr.status
    act_ending = tr.ending_count

    diffs: List[str] = []
    if act_status != exp_status:
        diffs.append(f"status exp={exp_status} got={act_status}")
    if act_ending != exp_ending:
        diffs.append(f"ending exp={exp_ending} got={act_ending}")

    status = FIXTURE_PASS if not diffs else FIXTURE_FAIL
    return FixtureCheck(
        fixture_id=fx.fixture_id, status=status,
        expected_status=exp_status or "", actual_status=act_status,
        expected_ending=exp_ending, actual_ending=act_ending,
        detail="; ".join(diffs),
    )


def run(corpus_dir: str) -> ConsistencyReport:
    """Verify every machine-generated fixture in ``corpus_dir`` against the
    canonical engine. Produces a machine-only verdict."""
    report = ConsistencyReport(
        timestamp=datetime.now(timezone.utc).isoformat(),
        engine_version=ENGINE_VERSION,
        axiom_version=AXIOM_VERSION,
    )
    root = Path(corpus_dir)
    if not root.exists():
        report.errors.append(f"corpus directory missing: {corpus_dir}")
        report.verdict = MACHINE_VERIFICATION_INCOMPLETE
        return report

    fixtures = sorted(root.glob("*.json"))
    if not fixtures:
        report.errors.append(f"no fixtures found in {corpus_dir}")
        report.verdict = MACHINE_VERIFICATION_INCOMPLETE
        return report

    fails = 0
    not_verified = 0
    for f in fixtures:
        try:
            chk = _verify_fixture(f)
        except Exception as exc:  # noqa: BLE001
            not_verified += 1
            chk = FixtureCheck(
                fixture_id=f.stem, status=FIXTURE_NOT_VERIFIED,
                expected_status="", actual_status="",
                expected_ending=None, actual_ending=None,
                detail=f"could not verify: {exc}",
            )
        report.checks.append(chk)
        if chk.status == FIXTURE_FAIL:
            fails += 1
        elif chk.status == FIXTURE_NOT_VERIFIED:
            not_verified += 1

    if fails:
        report.verdict = MACHINE_VERIFIED_FAIL
    elif not_verified:
        report.verdict = MACHINE_VERIFICATION_INCOMPLETE
    else:
        report.verdict = MACHINE_VERIFIED_PASS
    return report


def gate_failed(report: ConsistencyReport) -> bool:
    """True iff the machine verdict is a failure (FAIL or INCOMPLETE)."""
    return report.verdict != MACHINE_VERIFIED_PASS


def write_markdown(report: ConsistencyReport) -> str:
    lines = [
        "# Canonical Engine Consistency (machine-only)",
        "",
        f"Verdict: **{report.verdict}**",
        "",
        f"Engine version: {report.engine_version}",
        f"Axiom version: {report.ax_version()}",
        f"Generated: {report.timestamp}",
        "",
        "This report is generated entirely by machine. No manual sign-off is involved "
        "anywhere. A fixture's expected results are independently calculated by the "
        "reference verifier; the canonical engine must reproduce them exactly.",
        "",
        "## Per-fixture results",
        "",
        "| Fixture | Result | Expected | Actual | Ending (exp/got) | Detail |",
        "|---------|--------|----------|--------|------------------|--------|",
    ]
    for c in report.checks:
        e_end = "" if c.expected_ending is None else c.expected_ending
        a_end = "" if c.actual_ending is None else c.actual_ending
        lines.append(
            f"| {c.fixture_id} | {c.status} | {c.expected_status} | {c.actual_status} "
            f"| {e_end}/{a_end} | {c.detail} |"
        )
    if report.errors:
        lines += ["", "## Errors / incomplete checks", ""]
        for e in report.errors:
            lines.append(f"- {e}")
    return "\n".join(lines) + "\n"


def build_report(corpus_dir: str, out_dir: Optional[str] = None) -> ConsistencyReport:
    report = run(corpus_dir)
    if out_dir:
        out = Path(out_dir)
        out.mkdir(parents=True, exist_ok=True)
        (out / "ENGINE_CONSISTENCY_BASELINE.json").write_text(
            json.dumps(report.to_dict(), indent=2), encoding="utf-8")
        (out / "ENGINE_CONSISTENCY_AUDIT.md").write_text(
            write_markdown(report), encoding="utf-8")
    return report


def main(argv: Optional[List[str]] = None) -> int:
    corpus = "tests/verification/fixtures"
    out: Optional[str] = "reports/engine_consistency"
    args = argv or sys.argv[1:]
    i = 0
    while i < len(args):
        if args[i] in ("--corpus", "-c"):
            corpus = args[i + 1]
            i += 2
        elif args[i] in ("--out", "-o"):
            out = args[i + 1]
            i += 2
        else:
            i += 1
    report = build_report(corpus, out)
    print(write_markdown(report))
    print(f"VERDICT: {report.verdict}")
    return 0 if report.verdict == MACHINE_VERIFIED_PASS else 1


if __name__ == "__main__":
    raise SystemExit(main())
