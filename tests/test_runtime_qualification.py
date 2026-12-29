"""Externally supervised worker failures and bounded cleanup of the experiment."""

import gc
import weakref
from concurrent.futures import Future
from types import SimpleNamespace

import pytest

from scripts import qualify_runtime
from scripts.qualify_runtime import _report, recover, supervise_sentinel, timeout_chain


def test_timeout_chain_keeps_pools_alive_for_delayed_cancellation(monkeypatch):
    """Defer the manager's weak-reference lookup until all retries have started."""
    shutdowns = []

    class DeferredPool:
        def __init__(self, *, initargs, **kwargs):
            self.started, _ = initargs
            self.pending = []

        def submit(self, fn, index):
            future = Future()
            if index < len(self.started):
                self.started[index].set()
                future.set_exception(TimeoutError())
            else:
                self.pending.append(future)
            return future

        def shutdown(self, *, wait, cancel_futures):
            assert not wait and cancel_futures
            shutdowns.append((weakref.ref(self), self.pending))

    def finish_shutdowns(existing):
        gc.collect()
        for pool, pending in shutdowns:
            for future in pending:
                if pool() is not None:
                    future.cancel()
                else:
                    future.set_result(None)
        return []

    monkeypatch.setattr(qualify_runtime, "ProcessPoolExecutor", DeferredPool)
    monkeypatch.setattr(qualify_runtime, "_join_workers", finish_shutdowns)
    result = timeout_chain()
    assert len(shutdowns) > 1
    assert result["cancelled"] > 0


@pytest.mark.parametrize("exits", [True, False])
def test_join_workers_polls_until_exit_or_deadline(monkeypatch, exits):
    """A no-op join can leave a transient child visible to the observer."""
    sleeps = []
    clock = SimpleNamespace(monotonic=lambda: sum(sleeps), sleep=sleeps.append)
    existing = SimpleNamespace(pid=1)
    worker = SimpleNamespace(pid=2, join=lambda timeout: None)

    def active_children():
        if exits and len(sleeps) >= 2:
            return [existing]
        return [existing, worker]

    monkeypatch.setattr(qualify_runtime, "time", clock)
    monkeypatch.setattr(qualify_runtime.mp, "active_children", active_children)
    remaining = qualify_runtime._join_workers({existing.pid})
    if exits:
        assert remaining == []
        assert sleeps == [qualify_runtime.POLL_SECONDS] * 2
    else:
        assert remaining == [worker.pid]
        assert clock.monotonic() == qualify_runtime.SENTINEL_SECONDS


def test_external_deadline_terminates_and_joins_its_own_child():
    """A timeout is a measured outcome, never a success of production cleanup."""
    result = supervise_sentinel()
    assert result["result"] == "timed_out" and result["started"]
    assert result["status"] == "passed"
    assert result["joined"] and result["exit_code"] != 0
    assert result["pid"] > 0


def test_repeated_shutdown_leaves_stuck_workers_alive():
    """Reproduce #328 and require the qualification report to flag the failed bound."""
    result = timeout_chain()
    first, second, third = result["attempts"]
    live = [set(row["alive_pids"]) for row in (first, second, third)]
    assert [len(group) for group in live] == [1, 2, 3]
    assert live[0] < live[1] < live[2]
    assert first["pending_before_shutdown"] > 0
    assert first["running_at_shutdown"] >= 1
    assert result["peak_live_workers"] == 3
    assert not result["within_one_extra_worker"]
    assert not result["cleanup_passed"]
    assert result["status"] == "failed"
    assert result["cancelled"] > 0
    assert result["cancelled"] + result["completed_after_release"] == 8
    assert result["remaining_after_release"] == []


@pytest.mark.parametrize("action", ["normal", "exception", "death"])
def test_real_worker_recovery_preserves_order_and_values(monkeypatch, tmp_path, action):
    """Verify both graceful exceptions and actual abrupt process loss."""
    monkeypatch.chdir(tmp_path)
    result = recover(action)
    # A fast death may prevent later rows from reaching the shared pool.
    assert result["accepted"] in ([0, 1], [0, 1, 2])
    assert set(result["completed_first_pass"]).isdisjoint(result["retried_samples"])
    assert sorted(result["completed_first_pass"] + result["retried_samples"]) == [0, 1, 2]
    assert result["completed"] == [0, 1, 2]
    assert result["matches_direct"] and result["status"] == "passed"
    assert result["retry_count"] == len(result["retried_samples"])
    assert result["remaining_after_join"] == []
    if action == "normal":
        assert not result["retried_samples"]
    else:
        assert 1 in result["retried_samples"]
        assert result["result_pids"][1] != result["first_worker_by_sample"]["sample-1"]


def test_unrelated_rendering_error_cannot_pass_the_missing_browser_check(tmp_path, monkeypatch):
    """The expected failure must identify the missing executable."""
    from synthed.report.generator import ReportGenerator, ReportRenderingError

    def broken_chart(self, path):
        raise ReportRenderingError("No image data")

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PLAYWRIGHT_BROWSERS_PATH", str(tmp_path))
    monkeypatch.setattr(ReportGenerator, "save_html", broken_chart)
    assert _report("missing_browser", {})["status"] == "failed"
