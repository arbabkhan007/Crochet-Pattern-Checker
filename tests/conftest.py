"""Pytest bootstrap.

Opt-in child-process coverage (CROCHET_CHILD_COVERAGE=1): puts
tests/childcov on PYTHONPATH and sets COVERAGE_PROCESS_START so spawn-mode
worker processes measure themselves via sitecustomize.process_startup().
After the run, `coverage combine` merges the per-child parallel data files
into .coverage for reporting. Without the flag this module is inert: CI and
normal test runs are completely unaffected.

Measurement recipe (verification package):

    CROCHET_CHILD_COVERAGE=1 python tools/run_tests_with_release_inputs.py \
        -- tests/ -q -p no:cacheprovider \
        --cov=src/crochet_checker/verification \
        --cov-report=json:/tmp/cov.json --cov-fail-under=0

pytest-cov unions the per-child parallel data files into its report
automatically; do NOT run `coverage combine` afterwards (it would replace
the merged .coverage with a single child's data).
"""

from __future__ import annotations

import os
from pathlib import Path


def _enable_child_coverage() -> None:
    if os.environ.get("CROCHET_CHILD_COVERAGE") != "1":
        return
    boot = Path(__file__).resolve().parent / "childcov"
    existing = os.environ.get("PYTHONPATH", "")
    parts = [str(boot)] + ([existing] if existing else [])
    os.environ["PYTHONPATH"] = os.pathsep.join(parts)
    os.environ.setdefault("COVERAGE_PROCESS_START", str(boot / "coveragerc"))


_enable_child_coverage()
