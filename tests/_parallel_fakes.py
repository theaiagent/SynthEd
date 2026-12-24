"""Fakes for exercising the Sobol parallel/retry path.

The worker functions are picklable; ``ScriptedPool`` replaces the executor in
tests that need an exact failure order and no worker processes.

The workers live in their own importable module (not inside a ``test_*`` file) so
that ``ProcessPoolExecutor`` workers can unpickle them by qualified name when
the tests monkeypatch ``run_simulation_with_overrides``.
"""

from __future__ import annotations

import hashlib
import os
import time
from concurrent.futures import Future
from concurrent.futures.process import BrokenProcessPool

# A first-sighting sample sleeps this long — must exceed the (test-shrunk)
# worker timeout so its future is still unfinished when FuturesTimeout fires.
_HANG_SECONDS = 5

# A structurally valid metrics dict (same keys the real worker returns).
VALID_METRICS = {
    "dropout_rate": 0.30,
    "mean_engagement": 0.50,
    "mean_gpa": 2.50,
    "std_engagement": 0.10,
    "course_pass_rate": 0.50,
    "course_distinction_rate": 0.10,
    "course_fail_rate": 0.20,
}


def always_failing_worker(overrides, n_students, seed, default_config, calibration_mode=True):
    """Always raise — used to verify fail-fast (the run must abort, not zero-fill)."""
    raise RuntimeError("deterministic worker failure")


def hang_first_then_succeed_worker(overrides, n_students, seed, default_config, calibration_mode=True,
                                   *, marker_dir):
    """Hang past the timeout the first time a sample is seen, then succeed.

    The first execution per sample creates an ``O_EXCL`` marker and sleeps long
    enough to exceed the (test-shrunk) worker timeout, leaving its future
    unfinished so the parallel pass raises ``FuturesTimeout``; later executions
    find the marker and return immediately. Verifies the timeout branch routes
    unfinished samples to isolated retry and recovers them.
    """
    key = hashlib.md5(repr(sorted(overrides.items())).encode()).hexdigest()
    marker = os.path.join(marker_dir, key)
    try:
        fd = os.open(marker, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        return dict(VALID_METRICS)
    os.close(fd)
    time.sleep(_HANG_SECONDS)
    return dict(VALID_METRICS)


def echo_first_param_worker(overrides, n_students, seed, default_config, calibration_mode=True):
    """Return valid metrics whose ``dropout_rate`` echoes the single override value.

    Lets a test assert ``outputs[i]`` maps to ``samples[i]`` (the future→index
    mapping must preserve order through the parallel pass).
    """
    metrics = dict(VALID_METRICS)
    (only_value,) = overrides.values()
    metrics["dropout_rate"] = float(only_value)
    return metrics


def die_on_first_sighting_worker(overrides, n_students, seed, default_config, calibration_mode=True,
                                 *, marker_dir):
    """Kill this worker process the first time a given sample is seen, then succeed.

    The first execution per sample atomically creates an ``O_EXCL`` marker and
    calls ``os._exit`` (abrupt death → breaks its ProcessPoolExecutor, the way a
    real worker crash does); any later execution finds the marker and returns
    valid metrics. This forces retries to recover from a *broken pool*, which is
    only possible if each retry runs on a fresh executor.

    The marker directory is an argument, not an environment variable: with the
    ``forkserver`` start method, workers get the environment the server process
    started with, so a variable set later in the test process never reaches them.
    """
    key = hashlib.md5(repr(sorted(overrides.items())).encode()).hexdigest()
    marker = os.path.join(marker_dir, key)
    try:
        fd = os.open(marker, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        return dict(VALID_METRICS)
    os.close(fd)
    os._exit(1)


class ScriptedPool:
    """In-process executor whose submissions and futures follow a script.

    An instance also stands in for the ``ProcessPoolExecutor`` class: calling it
    returns itself, so a test can inspect it afterwards. Rows are numbered in
    submission order.

    Args:
        breaks_at: Row whose ``submit`` call raises ``submit_error``.
        failing: Rows whose future raises instead of returning a result.
        unfinished: Rows whose future never completes.
        submit_error: Exception raised at ``breaks_at``.
    """

    def __init__(self, breaks_at=None, failing=(), unfinished=(), submit_error=None):
        self.submitted = 0
        self.shutdown_calls = 0
        self._breaks_at = breaks_at
        self._failing = failing
        self._unfinished = unfinished
        self._submit_error = submit_error or BrokenProcessPool("pool broke during submission")

    def __call__(self, **kwargs):
        """Act as the executor constructor."""
        return self

    def submit(self, worker, *, overrides):
        """Accept a row and settle its future according to the script."""
        row = self.submitted
        if row == self._breaks_at:
            raise self._submit_error
        self.submitted += 1
        future = Future()
        if row in self._failing:
            future.set_exception(BrokenProcessPool("worker died"))
        elif row not in self._unfinished:
            (value,) = overrides.values()
            future.set_result({"value": value, "source": "pool"})
        return future

    def shutdown(self, **kwargs):
        """Count the calls, since a broken pool must be released too."""
        self.shutdown_calls += 1
