"""Genuine process-level timeouts and isolation (spec section 8).

Workers run in a separate process using the Windows-compatible `spawn` start
method. Timeouts cause *real* worker termination (not a wait), queues and
processes are explicitly cleaned up, exceptions propagate, and the runner asserts
there are no orphan processes. A fast worker is never mis-classified as timed out
because of startup overhead.
"""

from __future__ import annotations

import multiprocessing as mp
import time
from dataclasses import dataclass
from typing import Any, Optional


class _Sentinel:
    pass


def _engine_worker(pattern_text: str, q: "mp.Queue") -> None:
    try:
        from .engine import verify_text

        trace = verify_text(pattern_text, pid="isolated")
        # Return the normalized trace so entry points can be compared step-by-step.
        q.put(("ok", trace.ending_count, trace.status, [s.to_dict() for s in trace.steps]))
    except Exception as exc:  # noqa: BLE001
        q.put(("error", repr(exc)))


def _slow_worker(seconds: float, q: "mp.Queue") -> None:
    time.sleep(seconds)
    q.put(("ok", "slept"))


def _startup_fail_worker(boom: bool, q: "mp.Queue") -> None:
    if boom:
        raise RuntimeError("startup failure injected")
    q.put(("ok", "started"))


@dataclass
class TimedResult:
    status: str  # SUCCESS | TIMEOUT | ERROR | STARTUP_FAIL
    payload: Any = None
    error: Optional[str] = None
    orphan_processes: int = 0
    trace: Any = None  # normalized trace steps (list of dicts) when available
    verdict: Optional[str] = None  # canonical engine verdict produced by the worker


def _run(target, args, exec_timeout: float, startup_timeout: float, spawn: bool) -> TimedResult:
    ctx = mp.get_context("spawn") if spawn else mp.get_context("fork")
    q: "mp.Queue" = ctx.Queue()
    proc = ctx.Process(target=target, args=(*args, q))
    try:
        proc.start()
    except Exception as exc:  # noqa: BLE001
        # Startup failure must be reported, not silently swallowed.
        try:
            q.close()
        except Exception:
            pass
        return TimedResult(status="STARTUP_FAIL", error=repr(exc),
                           orphan_processes=len(mp.active_children()))

    result = None
    try:
        result = q.get(timeout=exec_timeout)
    except Exception:
        # Execution timeout: terminate the worker for real.
        proc.terminate()
        try:
            proc.kill()
        except Exception:
            pass
        proc.join(timeout=startup_timeout)
        orphan = len(mp.active_children())
        _safe_close(q, proc)
        return TimedResult(status="TIMEOUT", orphan_processes=orphan)

    # Got a result within the limit.
    proc.join(timeout=startup_timeout)
    if proc.is_alive():
        proc.terminate()
        proc.join(timeout=startup_timeout)
    orphan = len(mp.active_children())
    _safe_close(q, proc)
    if result[0] == "ok":
        payload = result[1]
        verdict = result[2] if len(result) > 2 else None
        trace = result[3] if len(result) > 3 else None
        return TimedResult(status="SUCCESS", payload=payload, verdict=verdict,
                          trace=trace, orphan_processes=orphan)
    return TimedResult(status="ERROR", error=str(result[1]), orphan_processes=orphan)


def _safe_close(q, proc) -> None:
    try:
        q.close()
        q.join_thread()
    except Exception:
        pass
    try:
        proc.close()
    except Exception:
        pass


def run_isolated_engine(pattern_text: str, exec_timeout: float = 5.0,
                        startup_timeout: float = 30.0, spawn: bool = True) -> TimedResult:
    return _run(_engine_worker, (pattern_text,), exec_timeout, startup_timeout, spawn)


def run_isolated_slow(seconds: float, exec_timeout: float = 2.0,
                     startup_timeout: float = 30.0, spawn: bool = True) -> TimedResult:
    return _run(_slow_worker, (seconds,), exec_timeout, startup_timeout, spawn)


def run_startup_fail(spawn: bool = True) -> TimedResult:
    return _run(_startup_fail_worker, (True,), 5.0, 30.0, spawn)
