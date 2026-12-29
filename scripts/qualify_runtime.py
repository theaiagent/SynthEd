"""Run isolated runtime checks against installed distributions.

The supervisor is separate from each target interpreter. Run with --help for
the matrix. Only the measuring environment needs psutil. No production
timeouts or worker behavior are changed.
"""
from __future__ import annotations

import argparse
import contextlib
import csv
import hashlib
import importlib.metadata
import importlib.util
import json
import multiprocessing as mp
import os
import platform
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ProcessPoolExecutor
from multiprocessing.synchronize import Event as ProcessEvent
from pathlib import Path
from threading import Event

# Operational limits of the synthetic probes, not simulation settings.
SENTINEL_SECONDS = 10
POLL_SECONDS = 0.05
SCRIPT = Path(__file__).resolve()
SEEDS = (42, 7, 123)
_started: list[ProcessEvent]
_release: ProcessEvent


def _save(path: Path, data: dict) -> None:
    """Keep partial observations separate from completed ones."""
    path.write_text(json.dumps(data, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def _children(existing: set[int]) -> list[int]:
    """Exclude children that already existed when the experiment started."""
    return sorted(pid for child in mp.active_children() if (pid := child.pid) is not None and pid not in existing)


def _join_workers(existing: set[int]) -> list[int]:
    """Let the pool manager join its workers while we observe the same deadline."""
    end = time.monotonic() + SENTINEL_SECONDS
    while remaining := _children(existing):
        delay = end - time.monotonic()
        if delay <= 0:
            break
        time.sleep(min(POLL_SECONDS, delay))
    return remaining


def _attempt(*, overrides: dict) -> dict:
    """Fail a designated sample once, then make a real deterministic simulation."""
    index = overrides["sample"]
    action = overrides["action"]
    marker = Path(f"sample-{index}")
    if marker.exists():
        action = "retry"
    else:
        # Attempts for one sample are sequential. A dying sibling can interrupt
        # the write but must never leave an empty published PID.
        temporary = Path(f".pid-{os.getpid()}")
        temporary.write_text(str(os.getpid()), encoding="ascii")
        temporary.replace(marker)
    if index == 1:
        if action == "death":
            os._exit(7)  # Deliberate abrupt exit of the isolated test worker only.
        if action == "exception":
            raise ValueError("intentional worker exception")
    return {"sample": index, "pid": os.getpid(), "metrics": _metrics(index)}


def _metrics(index: int) -> dict:
    """Compare a worker result to the same production path in the driver."""
    from synthed.agents.persona import PersonaConfig
    from synthed.analysis._sim_runner import run_simulation_with_overrides
    return run_simulation_with_overrides({}, 10, SEEDS[index], PersonaConfig(), calibration_mode=True)


def recover(action: str) -> dict:
    """Exercise production submission, collection and retries with real processes."""
    from synthed.analysis.sobol_sensitivity import SobolAnalyzer, _WORKER_TIMEOUT_S
    retries = []

    class ObservedAnalyzer(SobolAnalyzer):
        @staticmethod
        def _run_sample_isolated(worker, overrides):
            retries.append(overrides["sample"])
            return SobolAnalyzer._run_sample_isolated(worker, overrides)

    analyzer = ObservedAnalyzer(n_workers=2, seed=42)
    existing = set(_children(set()))
    samples = [{"sample": i, "action": action} for i in range(len(SEEDS))]
    pool = ProcessPoolExecutor(max_workers=2, mp_context=mp.get_context("spawn"))
    try:
        accepted = analyzer._submit_samples(pool, _attempt, samples)
        initial = analyzer._collect_outputs(accepted, len(samples))
    finally:
        pool.shutdown(wait=False, cancel_futures=True)
    alive = _children(existing)
    outputs = analyzer._retry_missing(_attempt, samples, initial)
    after_retry = _children(existing)
    remaining = _join_workers(existing)
    ordered = [row["sample"] for row in outputs]
    correct = ordered == list(range(len(samples))) and all(
        row["metrics"] == _metrics(i) for i, row in enumerate(outputs)
    )
    failed = [i for i, value in enumerate(initial) if value is None]
    injected = not failed if action == "normal" else 1 in failed and Path("sample-1").exists()
    return {
        "status": "passed" if correct and injected and not remaining and retries == failed else "failed",
        "accepted": list(accepted.values()),
        "completed_first_pass": [i for i, row in enumerate(initial) if row is not None],
        "first_worker_by_sample": {
            path.name: int(path.read_text(encoding="utf-8")) for path in sorted(Path.cwd().glob("sample-*"))
        },
        "retried_samples": retries, "retry_count": len(retries), "completed": ordered, "matches_direct": correct,
        "worker_metrics": [row["metrics"] for row in outputs],
        "result_pids": [row["pid"] for row in outputs], "simulation_timeout_seconds": _WORKER_TIMEOUT_S,
        "alive_after_shared_shutdown": alive, "alive_after_retries": after_retry,
        "remaining_after_join": remaining,
    }


def _init_gates(started, release) -> None:
    """Pass synchronization primitives only at process creation."""
    global _started, _release
    _started, _release = started, release


def _block(index: int) -> int:
    """Hold one sample per slot until released. Other submissions form the backlog."""
    if index >= len(_started):
        return index
    _started[index].set()
    # Failsafe in case the outer process is killed without a cleanup pass.
    if not _release.wait(6 * SENTINEL_SECONDS):
        raise RuntimeError("sentinel failsafe reached")
    return index


def timeout_chain(capacity: int = 1) -> dict:
    """Measure simultaneous workers after each timed-out synthetic attempt."""
    from synthed.analysis.sobol_sensitivity import _MAX_SAMPLE_RETRY_ATTEMPTS
    context = mp.get_context("spawn")
    existing = set(_children(set()))
    release = context.Event()
    attempts: list[dict] = []
    futures = []
    pools = []
    try:
        for attempt in range(_MAX_SAMPLE_RETRY_ATTEMPTS + 1):
            slots = capacity if attempt == 0 else 1
            started = [context.Event() for _ in range(slots)]
            pool = ProcessPoolExecutor(
                max_workers=slots, mp_context=context, initializer=_init_gates, initargs=(started, release),
            )
            # The manager reads cancellation requests through a weak reference after shutdown.
            pools.append(pool)
            try:
                # First pool has a pending backlog. Each retry has just the stalled sample.
                group = [pool.submit(_block, i) for i in range(6 * slots if attempt == 0 else 1)]
                futures.extend(group)
                if not all(event.wait(SENTINEL_SECONDS) for event in started):
                    raise RuntimeError("worker did not start")
                try:
                    group[0].result(timeout=SENTINEL_SECONDS)
                except TimeoutError:
                    pass
                else:
                    raise RuntimeError("sentinel completed early")
                pending = sum(not f.running() and not f.done() for f in group)
            finally:
                pool.shutdown(wait=False, cancel_futures=True)
            # Cancellation is asynchronous. Classify each future only once.
            states = ["running" if f.running() else "cancelled" if f.cancelled() else "pending" for f in group]
            attempts.append({
                "attempt": attempt, "alive_pids": _children(existing), "blocked_samples": list(range(slots)),
                "accepted": list(range(len(group))), "pending_before_shutdown": pending,
                "pending_at_shutdown": states.count("pending"), "cancelled_at_shutdown": states.count("cancelled"),
                "running_at_shutdown": states.count("running"),
            })
    finally:
        release.set()
        remaining = _join_workers(existing)
    # Joining workers need not finish the manager thread's delivery of results.
    end = time.monotonic() + SENTINEL_SECONDS
    while not all(f.done() for f in futures) and time.monotonic() < end:
        time.sleep(POLL_SECONDS)
    peak = max(len(a["alive_pids"]) for a in attempts)
    settled = all(f.done() for f in futures)
    cleaned = peak == 0 and not remaining and settled
    return {
        "status": "passed" if cleaned else "failed",
        "shared_capacity": capacity, "timeout_seconds_per_sentinel": SENTINEL_SECONDS,
        "attempts": attempts, "peak_live_workers": peak, "cleanup_passed": cleaned,
        "within_one_extra_worker": peak <= capacity + 1,
        "settled_after_release": settled,
        "completed_after_release": sum(f.done() and not f.cancelled() and f.exception() is None for f in futures),
        "cancelled": sum(f.cancelled() for f in futures), "remaining_after_release": remaining,
    }


def _pipeline(n: int, terms: int, seed: int) -> tuple[dict, dict]:
    """Count rows on disk and retain validation coverage for one cohort."""
    from synthed.pipeline import SynthEdPipeline
    from synthed.pipeline_config import PipelineConfig

    config = PipelineConfig(seed=seed, n_semesters=terms, output_dir="out")
    start = time.monotonic()
    report = SynthEdPipeline(config=config).run(n_students=n)
    elapsed = time.monotonic() - start
    rows = {}
    for path in sorted(Path("out").glob("*.csv")):
        with path.open(encoding="utf-8", newline="") as handle:
            rows[path.name] = sum(1 for _ in csv.reader(handle)) - 1
    return report, {
        "status": "passed" if rows["students.csv"] == rows["outcomes.csv"] == n else "failed",
        "n": n, "terms": terms, "seed": seed, "config_sha256": hashlib.sha256(
            json.dumps(config.to_dict(), sort_keys=True).encode()
        ).hexdigest(),
        "pipeline_seconds": elapsed, "output_rows": rows, "validation": report["validation"]["summary"],
        "dropout_rate": report["simulation_summary"]["dropout_rate"],
    }


def _report(case: str, data: dict) -> dict:
    """Render real charts and PDF or verify the explicit missing-browser failure."""
    from synthed.report.generator import ReportGenerator, ReportRenderingError
    report = ReportGenerator(data)
    if case == "missing_browser":
        os.environ["PLAYWRIGHT_BROWSERS_PATH"] = str(Path.cwd() / "no-browser")
        try:
            report.save_html("missing.html")
        except ReportRenderingError as exc:
            cause = str(exc.__cause__)
            missing = "Executable doesn't exist" in cause and os.environ["PLAYWRIGHT_BROWSERS_PATH"] in cause
            hint = "python -m playwright install chromium" in str(exc)
            absent = not Path("missing.html").exists()
            return {"status": "passed" if missing and hint and absent else "failed",
                    "error": "ReportRenderingError", "missing_executable": missing,
                    "install_hint": hint, "no_html_written": absent}
        return {"status": "failed", "error": "missing browser did not prevent export"}
    html = report.render_html()
    count = html.count("data:image/png;base64,iVBOR")
    pdf = report.render_pdf()
    return {"status": "passed" if count >= 6 and pdf.startswith(b"%PDF") else "failed",
            "png_count": count, "pdf_bytes": len(pdf)}


def _optional(case: str) -> dict:
    """Check the optional installation, exercising the LLM client only with a mock."""
    if case == "llm":
        from unittest.mock import patch
        from types import SimpleNamespace
        from synthed.utils.llm import LLMClient
        with patch("openai.OpenAI") as factory:
            client = factory.return_value
            client.base_url = "https://example.invalid/v1"
            client.chat.completions.create.return_value = SimpleNamespace(
                choices=[SimpleNamespace(message=SimpleNamespace(content="mock"))], usage=None,
            )
            result = LLMClient(api_key="mock", base_url=client.base_url).chat([{"role": "user", "content": "test"}])
            return {"status": "passed" if result == "mock" else "failed", "calls": client.chat.completions.create.call_count}
    from synthed.dashboard.app import app
    import asyncio
    from urllib.request import urlopen
    import socket
    import uvicorn

    async def smoke():
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            server = uvicorn.Server(uvicorn.Config(app, log_level="error"))
            task = asyncio.create_task(server.serve(sockets=[listener]))
            try:
                while not server.started and not task.done():
                    await asyncio.sleep(POLL_SECONDS)
                def fetch():
                    with urlopen(f"http://127.0.0.1:{listener.getsockname()[1]}/", timeout=10) as response:
                        return response.status, b"Run Simulation" in response.read()
                status, run_button = await asyncio.to_thread(fetch)
            finally:
                server.should_exit = True
                await task
            return {"status": "passed" if status == 200 and run_button else "failed",
                    "http_status": status, "run_button": run_button}
    return asyncio.run(smoke())


def _child(case: str) -> dict:
    """Each case runs in a fresh interpreter with a temporary working directory."""
    if case in ("normal", "exception", "death"):
        return recover(case)
    if case.startswith("timeouts-"):
        return timeout_chain(int(case.split("-")[1]))
    if case in ("dashboard", "llm"):
        return _optional(case)
    if case.startswith("resource-"):
        _, n, terms, seed = case.split("-")
        return _pipeline(int(n), int(terms), int(seed))[1]
    report, result = _pipeline(100, 1, 42)
    if case in ("report", "missing_browser"):
        return _report(case, report)
    if case == "core":
        result["optional_present"] = [pkg for pkg in ("shiny", "htmltools", "playwright", "plotly", "openai", "jinja2")
                                      if importlib.util.find_spec(pkg)]
        if result["optional_present"]:
            result["status"] = "failed"
        return result
    raise ValueError(f"Unknown probe: {case}")


def _sentinel(ready) -> None:
    """A single owned child for checking the supervisor's external cutoff."""
    ready.set()
    Event().wait(6 * SENTINEL_SECONDS)


def supervise_sentinel() -> dict:
    """Time out and reap a real child separately from the executor experiment."""
    context = mp.get_context("spawn")
    ready = context.Event()
    process = context.Process(target=_sentinel, args=(ready,))
    process.start()
    try:
        if not ready.wait(SENTINEL_SECONDS):
            raise RuntimeError("supervisor sentinel did not start")
        process.join(SENTINEL_SECONDS)
    finally:
        timed_out = process.is_alive()
        if timed_out:
            process.terminate()
        process.join(SENTINEL_SECONDS)
        if process.is_alive():
            process.kill()
            process.join(SENTINEL_SECONDS)
    reaped = timed_out and not process.is_alive() and process.exitcode != 0
    return {"case": "sentinel", "status": "passed" if reaped else "failed",
            "python": platform.python_version(),
            "result": "timed_out" if timed_out else "unexpected_exit",
            "deadline_seconds": SENTINEL_SECONDS, "pid": process.pid, "started": ready.is_set(),
            "joined": not process.is_alive(), "exit_code": process.exitcode}


def supervise(python: str, case: str, deadline: int) -> dict:
    """Bound an owned child and join it on timeout, separately from pool cleanup."""
    import psutil
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory)
        env = {k: v for k, v in os.environ.items() if k not in ("PYTHONPATH", "OPENAI_API_KEY", "OPENAI_BASE_URL")}
        env.update(OPENBLAS_NUM_THREADS="1", OMP_NUM_THREADS="1", MKL_NUM_THREADS="1")
        start = time.monotonic()
        peak = 0
        with (path / "output.log").open("wb") as log:
            child = subprocess.Popen([python, "-I", str(SCRIPT), "--child", case],
                                     cwd=path, env=env, stdout=log, stderr=log)
            try:
                process = psutil.Process(child.pid)
                while child.poll() is None and time.monotonic() - start < deadline:
                    try:
                        tree = [process, *process.children(recursive=True)]
                        peak = max(peak, sum(p.memory_info().rss for p in tree))
                    except psutil.NoSuchProcess:
                        pass
                    time.sleep(POLL_SECONDS)
            finally:
                timed_out = child.poll() is None
                if timed_out:
                    try:
                        descendants = psutil.Process(child.pid).children(recursive=True)
                    except psutil.NoSuchProcess:
                        descendants = []
                    for p in reversed(descendants):
                        try:
                            p.kill()
                        except psutil.NoSuchProcess:
                            pass
                    child.kill()
                    _, survivors = psutil.wait_procs(descendants, timeout=SENTINEL_SECONDS)
                child.wait(timeout=SENTINEL_SECONDS)
                if timed_out and survivors:
                    raise RuntimeError("A supervised descendant survived forced termination")
        outcome = path / "result.json"
        if timed_out:
            row = {"status": "failed", "error": "External deadline exceeded", "result": "timed_out"}
        elif child.returncode == 0 and outcome.exists():
            row = json.loads(outcome.read_text(encoding="utf-8"))
        else:
            output = (path / "output.log").read_text(encoding="utf-8", errors="replace").splitlines()
            row = {"status": "failed", "error": output[-1].partition(":")[0][:100] if output else "No result"}
        return {**row, "case": case, "pid": child.pid, "exit_code": child.returncode,
                "joined": child.poll() is not None, "deadline_seconds": deadline,
                "wall_seconds": time.monotonic() - start, "peak_tree_rss_bytes": peak or None}


def main() -> int:
    """Write self-contained evidence even when a requested case fails."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--child", help=argparse.SUPPRESS)
    parser.add_argument("--python", default=sys.executable, help="isolated installed target interpreter")
    parser.add_argument("--suite", choices=["core", "dashboard", "report", "llm", "workers", "resources"])
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.child:
        import synthed
        module = Path(synthed.__file__).resolve()
        distribution = importlib.metadata.distribution("synthedu")
        installed = Path(str(distribution.locate_file(""))).resolve()
        if not module.is_relative_to(installed) or module.is_relative_to(SCRIPT.parents[1] / "synthed"):
            raise ValueError("The probe requires an installed package outside the checkout")
        result = _child(args.child)
        result["module"] = installed.name + "/" + module.relative_to(installed).as_posix()
        source = hashlib.sha256()
        for file in sorted(module.parent.rglob("*.py"), key=lambda p: p.as_posix()):
            source.update(file.relative_to(installed).as_posix().encode() + b"\0")
            source.update(file.read_bytes().replace(b"\r\n", b"\n") + b"\0")
        result["installed_source_sha256"] = source.hexdigest()
        result["python"] = platform.python_version()
        result["version"] = distribution.version
        result["packages"] = {dist.name: dist.version for dist in importlib.metadata.distributions()}
        _save(Path("result.json"), result)
        return 0
    if not args.suite or args.output is None:
        parser.error("--suite and --output are required")
    import psutil
    cases = {
        "workers": ["normal", "exception", "death", "timeouts-1", "timeouts-2", "timeouts-3"],
        "resources": [f"resource-{n}-{t}-{s}" for n in (100, 500) for t in (1, 4) for s in SEEDS],
        "report": ["report", "missing_browser"],
    }.get(args.suite, [args.suite])
    evidence = {
        "system": platform.platform(), "processor": platform.processor() or platform.machine(),
        "cpus": os.cpu_count(), "ram_bytes": psutil.virtual_memory().total, "suite": args.suite,
        "supervisor_version": psutil.__version__, "rss_sample_seconds": POLL_SECONDS, "runs": [],
        "script_sha256": hashlib.sha256(SCRIPT.read_bytes().replace(b"\r\n", b"\n")).hexdigest(),
    }
    if args.suite == "workers":
        with tempfile.TemporaryDirectory() as directory, contextlib.chdir(directory):
            evidence["supervisor_control"] = supervise_sentinel()
    for case in cases:
        # Separate outer guard. Actual generation keeps its configured timeout.
        row = supervise(str(Path(args.python).absolute()), case, 3600)
        for key in ("module", "installed_source_sha256", "python", "version", "packages"):
            if key in row:
                value = row.pop(key)
                if evidence.setdefault(key, value) != value:
                    raise RuntimeError(f"Target environment changed during {case} ({key})")
        evidence["runs"].append(row)
        _save(args.output, evidence)
    control = evidence.get("supervisor_control")
    bad_control = control is not None and control["status"] != "passed"
    return int(bad_control or any(row["status"] != "passed" for row in evidence["runs"]))


if __name__ == "__main__":
    raise SystemExit(main())
