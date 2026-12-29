"""Run one dashboard simulation at a time outside the reactive process."""

from __future__ import annotations

from concurrent.futures import BrokenExecutor, Executor, Future, ProcessPoolExecutor
from copy import deepcopy
from dataclasses import replace
from multiprocessing import get_context
import tempfile
from threading import Lock
from typing import Callable

from ..pipeline import SynthEdPipeline
from ..pipeline_config import PipelineConfig


class JobBusyError(RuntimeError):
    """The app already has a pending or running simulation."""


def run_pipeline_job(config: PipelineConfig, n_students: int) -> dict:
    """Run a self-contained simulation without access to the dashboard session."""
    if config.use_llm is not False:
        raise ValueError("The dashboard requires use_llm=false because it cannot approve paid runs")
    if config.output_dir == "":
        # Allocate a temporary directory only after admission. None still disables output.
        config = replace(config, output_dir=tempfile.mkdtemp(prefix="synthed_dash_"))
    return SynthEdPipeline(config=config).run(n_students=n_students)


class JobRunner:
    """Share a single slot across sessions and start the process pool on demand."""

    def __init__(
        self,
        executor: Executor | None = None,
        worker: Callable[[PipelineConfig, int], dict] = run_pipeline_job,
    ) -> None:
        """Borrow an injected executor, or own a lazy single-worker pool."""
        self._executor = executor
        self._owns_executor = executor is None
        self._worker = worker
        self._slot = Lock()
        self._lifecycle = Lock()
        self._closed = False

    @property
    def busy(self) -> bool:
        """Offer early feedback before preflight. Submission still acquires the slot."""
        return self._slot.locked()

    def submit(self, config: PipelineConfig, n_students: int) -> Future[dict]:
        """Submit an isolated snapshot immediately or reject the request without queuing."""
        if not self._slot.acquire(blocking=False):
            raise JobBusyError("A simulation is already running")
        try:
            with self._lifecycle:
                if self._closed:
                    raise RuntimeError("The dashboard job runner is closed")
                snapshot = deepcopy(config)
                for retry in (False, True):
                    if self._executor is None:
                        self._executor = ProcessPoolExecutor(max_workers=1, mp_context=get_context("spawn"))
                    try:
                        future = self._executor.submit(self._worker, snapshot, n_students)
                        break
                    except BrokenExecutor:
                        if not self._owns_executor:
                            raise
                        # No future was accepted. Retry this submission once on a fresh pool.
                        self._executor = None
                        if retry:
                            raise
        except BaseException:
            self._slot.release()
            raise
        # Only the underlying future owns the slot, even if its observer disconnects.
        future.add_done_callback(self._job_done)
        return future

    def _job_done(self, future: Future[dict]) -> None:
        """Detach a failed pool before releasing capacity. Never replay an accepted job."""
        try:
            if self._owns_executor and not future.cancelled() and isinstance(future.exception(), BrokenExecutor):
                with self._lifecycle:
                    # The pool manager cleans up a broken pool and can invoke this
                    # callback under its own shutdown lock. Calling shutdown here can deadlock.
                    self._executor = None
        finally:
            self._slot.release()

    def shutdown(self) -> None:
        """Stop accepting work and wait for the app's own pool to finish."""
        with self._lifecycle:
            if self._closed:
                return
            self._closed = True
            executor = self._executor
        if self._owns_executor and executor is not None:
            executor.shutdown(wait=True)
