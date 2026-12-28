#!/usr/bin/env python3
"""Audit pinned requirements with pip-audit, tolerating only CVE-2026-137940.

Round 15 pinned ``Pillow>=12``; the latest Pillow then available (13.0.0)
carries CVE-2026-137940 (ImageMath INT32_MIN / -1 overflow) with **no fixed
release upstream**. This codebase does not use Pillow.ImageMath, so the
vulnerability is tolerated — but only while no fix exists. As soon as
pip-audit reports fix versions for it, this script fails and the tolerance
must be removed (the intended prompt to bump the Pillow pin).

Used by the Tests workflow and the weekly vulnerability-watch workflow.
Exit code 0 = no actionable vulnerabilities; 1 = actionable findings.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# CVE id -> why it is tolerated while unfixed upstream.
TOLERATED_WITHOUT_FIX = {
    "CVE-2026-137940": (
        "Pillow ImageMath INT32_MIN/-1 overflow; no fixed Pillow release "
        "exists yet and this codebase does not use ImageMath"
    ),
}

REQUIREMENTS = ("requirements.txt", "requirements-release-pdf.txt")


def evaluate(report: dict) -> tuple[bool, list[str]]:
    """Return (ok, problems). Tolerated CVEs pass only while unfixed."""
    problems: list[str] = []
    for dep in report.get("dependencies", []):
        for vuln in dep.get("vulns", []):
            vuln_id = vuln.get("id", "?")
            fixes = vuln.get("fix_versions") or []
            if vuln_id in TOLERATED_WITHOUT_FIX and not fixes:
                continue
            if vuln_id in TOLERATED_WITHOUT_FIX:
                problems.append(
                    f"{dep.get('name')} {dep.get('version')} {vuln_id}: "
                    f"fix available {fixes} — remove the tolerance in "
                    "scripts/audit_dependencies.py and bump the pin"
                )
            else:
                problems.append(
                    f"{dep.get('name')} {dep.get('version')} {vuln_id}: "
                    f"fix versions {fixes or 'none published'}"
                )
    return (not problems, problems)


def tolerated_notes(report: dict) -> list[str]:
    notes = []
    for dep in report.get("dependencies", []):
        for vuln in dep.get("vulns", []):
            vuln_id = vuln.get("id", "?")
            if vuln_id in TOLERATED_WITHOUT_FIX and not vuln.get("fix_versions"):
                notes.append(
                    f"tolerated (no upstream fix yet): {vuln_id} — "
                    f"{TOLERATED_WITHOUT_FIX[vuln_id]}"
                )
    return notes


def main() -> int:
    cmd = [sys.executable, "-m", "pip_audit"]
    for req in REQUIREMENTS:
        cmd += ["-r", str(ROOT / req)]
    cmd += ["--format", "json"]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    try:
        report = json.loads(proc.stdout)
    except json.JSONDecodeError:
        print("pip-audit did not produce JSON output.", file=sys.stderr)
        print(proc.stdout[-2000:], file=sys.stderr)
        print(proc.stderr[-2000:], file=sys.stderr)
        return 1
    for note in tolerated_notes(report):
        print(note)
    ok, problems = evaluate(report)
    if not ok:
        print("Actionable vulnerabilities found:", file=sys.stderr)
        for problem in problems:
            print(f"  {problem}", file=sys.stderr)
        return 1
    print("Dependency audit clean (modulo documented tolerances).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
