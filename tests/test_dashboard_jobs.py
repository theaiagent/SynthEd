"""Check event-loop progress, dashboard job capacity and ownership."""

import asyncio
from concurrent.futures import Future, ThreadPoolExecutor
import tempfile
import threading
from unittest.mock import Mock

import pytest

pytest.importorskip("shiny")
pytest.importorskip("plotly")

from synthed.dashboard import app, jobs
from synthed.dashboard.jobs import JobBusyError, JobRunner, run_pipeline_job
from synthed.pipeline import SynthEdPipeline
from synthed.pipeline_config import PipelineConfig
from tests.test_dashboard import _deliver_simulation
from tests.test_dashboard_import import _transaction


def test_run_click_allows_a_heartbeat_while_pipeline_is_waiting(monkeypatch):
    """A callback on the UI loop must release the waiting worker, without a sleep."""
    release = threading.Event()
    finished = threading.Event()

    async def click():
        loop = asyncio.get_running_loop()
        heartbeat = loop.create_future()

        def beat():
            heartbeat.set_result(not finished.is_set())
            release.set()

        def work(self, n_students):
            loop.call_soon_threadsafe(beat)
            release.wait(3)  # Deadlock guard if the click still blocks the UI loop.
            finished.set()
            return {"students": n_students}

        monkeypatch.setattr(SynthEdPipeline, "run", work)
        callbacks["_run_simulation"]()
        assert "Running..." in str(callbacks["sim_status_indicator"]())
        assert await asyncio.wait_for(heartbeat, 5), "the pipeline finished before the UI could respond"
        await _deliver_simulation(callbacks)
        assert "Running..." not in str(callbacks["sim_status_indicator"]())
        assert callbacks["sim_results"].get() == {"students": 20}

    with ThreadPoolExecutor(max_workers=1) as executor:
        monkeypatch.setattr(app, "_runner", JobRunner(executor=executor))
        callbacks, _, _, _ = _transaction(monkeypatch)
        asyncio.run(click())


def test_real_spawn_matches_the_direct_pipeline():
    """Compare every report field except elapsed time across three runs in the same pool."""
    runner = JobRunner()
    try:
        for seed in (42, 7, 123):
            config = PipelineConfig(seed=seed, output_dir=None)
            direct = SynthEdPipeline(config=config).run(n_students=100)
            scheduled = runner.submit(config, 100).result(timeout=90)
            assert scheduled["validation"]["results"]
            for report in (direct, scheduled):
                report.pop("timing")
            assert scheduled == direct
    finally:
        runner.shutdown()


def test_app_pool_starts_lazily_and_shuts_down_once(monkeypatch):
    """Exercise pool construction and the application shutdown policy."""
    pool = Mock()
    pool.submit.return_value = Future()
    create = Mock(return_value=pool)
    monkeypatch.setattr(jobs, "ProcessPoolExecutor", create)
    runner = JobRunner()
    create.assert_not_called()
    future = runner.submit(PipelineConfig(), 100)
    assert create.call_args.kwargs["max_workers"] == 1
    assert create.call_args.kwargs["mp_context"].get_start_method() == "spawn"
    future.set_result({})
    runner.shutdown()
    runner.shutdown()
    pool.shutdown.assert_called_once_with(wait=True)
    with pytest.raises(RuntimeError, match="closed"):
        runner.submit(PipelineConfig(), 100)
    assert not runner.busy


def test_submit_failure_releases_capacity_and_external_pool_remains_open():
    """An executor that refuses a submission never takes ownership of the slot."""
    executor = Mock()
    future = Future()
    executor.submit.side_effect = [RuntimeError("submit failed"), future]
    runner = JobRunner(executor=executor)
    with pytest.raises(RuntimeError, match="submit failed"):
        runner.submit(PipelineConfig(), 100)
    assert runner.submit(PipelineConfig(), 100) is future
    future.set_exception(ValueError("job failed"))
    assert not runner.busy
    runner.shutdown()
    executor.shutdown.assert_not_called()


def test_runner_isolates_nested_values_and_rejects_a_second_job():
    """Mutations by a caller after submission cannot reach a pending worker."""
    config = PipelineConfig(seed=7)
    entered, release = threading.Event(), threading.Event()

    def work(snapshot, n_students):
        entered.set()
        assert release.wait(5)
        return snapshot.seed, snapshot.persona_config.gender_distribution, n_students

    with ThreadPoolExecutor(max_workers=1) as executor:
        runner = JobRunner(executor=executor, worker=work)
        first = runner.submit(config, 100)
        try:
            assert entered.wait(5)
            config.persona_config.gender_distribution.clear()
            with pytest.raises(JobBusyError):
                runner.submit(PipelineConfig(seed=42), 100)
        finally:
            release.set()
        assert first.result(timeout=5) == (7, PipelineConfig().persona_config.gender_distribution, 100)


@pytest.mark.parametrize("started", [False, True])
def test_cancelling_await_does_not_release_an_accepted_job(monkeypatch, started):
    """The observer can go away while the concurrent future is still running."""
    async def exercise():
        future = Future()
        if started:
            assert future.set_running_or_notify_cancel()
        submitted = asyncio.Event()

        def submit(*args):
            submitted.set()
            return future

        runner = JobRunner(executor=Mock(submit=submit))
        monkeypatch.setattr(app, "_runner", runner)
        pending = asyncio.create_task(app._run_job(PipelineConfig(), 100, 1))
        await asyncio.wait_for(submitted.wait(), 5)
        pending.cancel()
        with pytest.raises(asyncio.CancelledError):
            await pending
        with pytest.raises(JobBusyError):
            runner.submit(PipelineConfig(), 100)
        future.set_result({})
        assert not runner.busy

    asyncio.run(exercise())


def test_worker_rejects_paid_runs_before_pipeline_creation(monkeypatch):
    """Even a direct worker call cannot trigger an interactive cost prompt."""
    constructor = Mock()
    monkeypatch.setattr(jobs, "SynthEdPipeline", constructor)
    with pytest.raises(ValueError, match="use_llm=false"):
        run_pipeline_job(PipelineConfig(use_llm=True), 100)
    constructor.assert_not_called()


def test_session_owns_the_click_snapshot_and_duplicate_clicks_do_not_queue(monkeypatch, tmp_path):
    """Edit a hidden setting and invalidate a widget before the task even starts."""
    monkeypatch.chdir(tmp_path)
    work = Mock(return_value={"completed": 42})

    async def click():
        callbacks, inputs, _, notices = _transaction(monkeypatch)
        callbacks["_run_simulation"]()
        inputs.update(n_students=99, seed=-1, output_dir="different")
        callbacks["base_config"].get().environment.courses.clear()
        callbacks["_run_simulation"]()
        assert "busy" in notices[-1].lower()
        await _deliver_simulation(callbacks)
        work.assert_called_once()
        snapshot, students = work.call_args.args
        assert snapshot.seed == 42 and students == 20
        assert snapshot.environment.courses == PipelineConfig().environment.courses
        assert snapshot.output_dir == str(tmp_path / "output")
        assert callbacks["sim_results"].get() == {"completed": 42}

    with ThreadPoolExecutor(max_workers=1) as executor:
        monkeypatch.setattr(app, "_runner", JobRunner(executor=executor, worker=work))
        asyncio.run(click())


def test_blank_output_allocates_a_directory_only_for_accepted_work(monkeypatch, tmp_path):
    """A losing click must not leave an empty directory before the worker starts."""
    create = Mock(return_value=str(tmp_path))
    monkeypatch.setattr(tempfile, "mkdtemp", create)
    capture = Mock(return_value=Mock(run=Mock(return_value={"ok": True})))
    monkeypatch.setattr(jobs, "SynthEdPipeline", capture)

    async def exercise():
        callbacks, inputs, _, _ = _transaction(monkeypatch)
        inputs["output_dir"] = ""
        callbacks["_run_simulation"]()
        create.assert_not_called()
        inputs["output_dir"] = "later"
        await _deliver_simulation(callbacks)
        create.assert_called_once_with(prefix="synthed_dash_")
        assert capture.call_args.kwargs["config"].output_dir == str(tmp_path)

    with ThreadPoolExecutor(max_workers=1) as executor:
        monkeypatch.setattr(app, "_runner", JobRunner(executor=executor))
        asyncio.run(exercise())


def test_disconnect_blocks_delivery_and_keeps_another_session_out(monkeypatch):
    """Two pending clicks compete for one slot and the losing session can retry later."""
    async def exercise():
        first, other = Future(), Future()
        executor = Mock()
        executor.submit.side_effect = [first, other]
        monkeypatch.setattr(app, "_runner", JobRunner(executor=executor))
        owner, _, _, _ = _transaction(monkeypatch)
        second, _, _, notices = _transaction(monkeypatch)
        owner["_run_simulation"]()
        second["_run_simulation"]()
        await _deliver_simulation(second)
        assert "busy" in notices[-1].lower()
        owner["_disconnect"]()
        second["_run_simulation"]()
        assert len(notices) == 2 and "busy" in notices[-1].lower()
        executor.submit.assert_called_once()
        first.set_result({"private": 1})
        await _deliver_simulation(owner)
        assert owner["sim_results"].get() == second["sim_results"].get() == {"old": 1}
        assert len(notices) == 2
        second["_run_simulation"]()
        other.set_result({"new": 2})
        await _deliver_simulation(second)
        assert second["sim_results"].get() == {"new": 2}
        assert owner["sim_results"].get() == {"old": 1}

    asyncio.run(exercise())


def test_late_result_cannot_replace_a_more_recent_run(monkeypatch):
    """Ignore an obsolete completion even if it arrives in a live session."""
    async def exercise():
        callbacks, _, _, notices = _transaction(monkeypatch)
        callbacks["_run_simulation"]()
        callbacks["run_id"].set(callbacks["run_id"].get() + 1)
        callbacks["sim_results"].set({"new": 2})
        await _deliver_simulation(callbacks)
        assert callbacks["sim_results"].get() == {"new": 2}
        assert not notices

    with ThreadPoolExecutor(max_workers=1) as executor:
        monkeypatch.setattr(app, "_runner", JobRunner(executor=executor, worker=lambda *_: {"late": 1}))
        asyncio.run(exercise())


def test_worker_failure_keeps_previous_results_and_allows_retry(monkeypatch, caplog):
    """Show a safe notification while keeping exception details in the server log."""
    async def exercise():
        callbacks, _, _, notices = _transaction(monkeypatch)
        callbacks["_run_simulation"]()
        await _deliver_simulation(callbacks)
        assert "Simulation failed" in notices[-1] and "private" not in notices[-1]
        assert "private" in caplog.text
        assert callbacks["sim_results"].get() == {"old": 1}
        callbacks["_run_simulation"]()
        await _deliver_simulation(callbacks)
        assert callbacks["sim_results"].get() == {"retried": 1}

    work = Mock(side_effect=[RuntimeError("private"), {"retried": 1}])
    with ThreadPoolExecutor(max_workers=1) as executor:
        monkeypatch.setattr(app, "_runner", JobRunner(executor=executor, worker=work))
        asyncio.run(exercise())
