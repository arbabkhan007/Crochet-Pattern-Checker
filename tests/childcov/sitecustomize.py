"""Child-process coverage bootstrap (opt-in, see tests/conftest.py).

When CROCHET_CHILD_COVERAGE=1 is set for a measurement run, conftest puts
this directory on PYTHONPATH and points COVERAGE_PROCESS_START at
coveragerc. Spawned worker processes (the timeout-isolation workers) then
import this module at interpreter startup and begin coverage, so worker-loop
lines execute *measurably* instead of only actually. Fork children do not
re-import sitecustomize and stay unmeasured -- spawn-mode tests cover those
paths. Without the env flag this file is never on PYTHONPATH.
"""

try:
    import coverage

    coverage.process_startup()
except Exception:  # noqa: BLE001 - coverage is optional in child processes
    pass
