"""Process-isolation behaviour of verification.timeout.

Real fork workers exercise the one-shot runners and the persistent
_WorkerSession (success, worker error, timeout + respawn, ordered batch,
startup failure, orphan accounting). Two branches cannot be triggered by a
real child process -- Process.start() raising, and cleanup calls raising --
so those use small fakes that record the contract: report STARTUP_FAIL /
never let cleanup raise.

Worker-body lines inside the child processes are executed by these tests
(the SUCCESS payloads come from them) but coverage.py cannot see across
the fork, so they stay unmeasured; that limit is reported, not hidden.
"""

import multiprocessing as mp

import pytest

from crochet_checker.verification import timeout as timeout_mod
from crochet_checker.verification.timeout import (
    _WorkerSession,
    _safe_close,
    run_isolated_engine,
    run_isolated_engine_many,
    run_isolated_slow,
)

requires_fork = pytest.mark.skipif(
    "fork" not in mp.get_all_start_methods(),
    reason="fork start method unavailable on this platform",
)

VALID = "R1 end=6: mr 6\n"


@requires_fork
def test_run_isolated_engine_success_returns_real_trace():
    result = run_isolated_engine(VALID, exec_timeout=10.0, spawn=False)
    assert result.status == "SUCCESS"
    assert result.payload == 6
    assert result.verdict == "VERIFIED_PASS"
    assert isinstance(result.trace, list) and result.trace
    assert result.orphan_processes == 0


@requires_fork
def test_run_isolated_engine_worker_error_is_reported():
    result = run_isolated_engine(123, exec_timeout=10.0, spawn=False)
    assert result.status == "ERROR"
    assert result.error
    assert result.orphan_processes == 0


@requires_fork
def test_run_isolated_slow_success_has_no_verdict():
    result = run_isolated_slow(0.05, exec_timeout=10.0, spawn=False)
    assert result.status == "SUCCESS"
    assert result.payload == "slept"
    assert result.verdict is None
    assert result.trace is None


@requires_fork
def test_run_isolated_slow_timeout_terminates_worker():
    result = run_isolated_slow(30.0, exec_timeout=0.3, spawn=False)
    assert result.status == "TIMEOUT"
    assert result.orphan_processes == 0


class _RaisingQueue:
    def close(self):
        raise RuntimeError("queue close failed")

    def join_thread(self):
        raise RuntimeError("queue join failed")


class _RaisingProc:
    def terminate(self):
        raise RuntimeError("terminate failed")

    def join(self, timeout=None):
        raise RuntimeError("join failed")

    def close(self):
        raise RuntimeError("proc close failed")

    def is_alive(self):
        return False


class _StartFailingProc:
    def start(self):
        raise RuntimeError("cannot start worker")


class _FakeQueue:
    def __init__(self):
        self.closed = False

    def close(self):
        self.closed = True


class _FakeContext:
    def __init__(self, proc):
        self._proc = proc
        self.queue = _FakeQueue()

    def Queue(self):
        return self.queue

    def Process(self, target=None, args=()):
        return self._proc


def test_run_start_failure_is_reported_not_swallowed(monkeypatch):
    ctx = _FakeContext(_StartFailingProc())
    monkeypatch.setattr(timeout_mod.mp, "get_context", lambda method: ctx)
    result = run_isolated_engine(VALID, exec_timeout=5.0, spawn=True)
    assert result.status == "STARTUP_FAIL"
    assert "cannot start worker" in result.error
    assert ctx.queue.closed


def test_safe_close_never_raises():
    _safe_close(_RaisingQueue(), _RaisingProc())


@requires_fork
def test_worker_session_serves_repeated_requests():
    session = _WorkerSession(spawn=False)
    try:
        first = session.run_one(VALID, exec_timeout=10.0)
        second = session.run_one(VALID, exec_timeout=10.0)
        assert first.status == "SUCCESS" and first.verdict == "VERIFIED_PASS"
        assert second.status == "SUCCESS" and second.payload == 6
    finally:
        orphans = session.close()
    assert orphans == 0


@requires_fork
def test_worker_session_worker_error_does_not_kill_session():
    session = _WorkerSession(spawn=False)
    try:
        bad = session.run_one(123, exec_timeout=10.0)
        assert bad.status == "ERROR"
        assert bad.error
        ok = session.run_one(VALID, exec_timeout=10.0)
        assert ok.status == "SUCCESS"
    finally:
        session.close()


@requires_fork
def test_worker_session_timeout_respawns_worker():
    session = _WorkerSession(spawn=False)
    try:
        timed_out = session.run_one(VALID, exec_timeout=0.0)
        assert timed_out.status == "TIMEOUT"
        after = session.run_one(VALID, exec_timeout=10.0)
        assert after.status == "SUCCESS"
        assert after.verdict == "VERIFIED_PASS"
    finally:
        assert session.close() == 0


@requires_fork
def test_worker_session_close_terminates_stuck_worker():
    session = _WorkerSession(spawn=False)
    proc = session._proc
    session._startup_timeout = 0.0
    reported = session.close()
    # join(0) cannot complete, so close() terminates the worker. The child
    # has been signalled but not yet reaped when the count is taken, so the
    # report is honest about it instead of claiming zero orphans.
    assert reported == 1
    proc.join(timeout=5.0)
    assert not proc.is_alive()
    assert mp.active_children() == []


@requires_fork
def test_worker_session_close_queues_swallows_broken_queue():
    session = _WorkerSession(spawn=False)
    try:
        session._req_q = _RaisingQueue()
        session._close_queues()
        assert session._req_q is None and session._res_q is None
    finally:
        session._terminate()


@requires_fork
def test_worker_session_terminate_swallows_broken_process():
    session = _WorkerSession(spawn=False)
    session._terminate()  # real termination of the live worker
    session._proc = _RaisingProc()
    session._terminate()  # every cleanup call raises; must not propagate
    assert session._proc is None
    assert session.close() == 0


@requires_fork
def test_worker_session_restart_swallows_queue_close_failure():
    session = _WorkerSession(spawn=False)
    old_proc = session._proc
    try:
        session._req_q = _RaisingQueue()
        session._start()
        assert session._proc is not old_proc
        assert session.run_one(VALID, exec_timeout=10.0).status == "SUCCESS"
    finally:
        session.close()
        if old_proc.is_alive():
            old_proc.terminate()
            old_proc.join(timeout=5.0)
            old_proc.close()


@requires_fork
def test_run_isolated_engine_many_preserves_order():
    results = run_isolated_engine_many([VALID, 123, VALID], spawn=False)
    assert [r.status for r in results] == ["SUCCESS", "ERROR", "SUCCESS"]
    assert results[0].verdict == "VERIFIED_PASS"
    assert all(r.orphan_processes == 0 for r in results)


@requires_fork
def test_run_isolated_engine_many_startup_failure_fails_closed():
    try:
        results = run_isolated_engine_many(
            [VALID, VALID], startup_timeout=0.0, spawn=False)
        assert [r.status for r in results] == ["STARTUP_FAIL", "STARTUP_FAIL"]
        assert all(r.error for r in results)
    finally:
        for child in mp.active_children():
            child.terminate()
            child.join(timeout=5.0)
            child.close()
