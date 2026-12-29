"""Exercise two Chromium sessions against an installed dashboard-only wheel.

The controller needs Playwright, an installed Chromium and psutil. Only
the temporary server and its spawned worker import the target package.
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import importlib.metadata as metadata
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
import tempfile
import time
from unittest.mock import patch

SCRIPT = Path(__file__).resolve()
POLL = 0.025
DEADLINE = 180  # External limit for the whole browser experiment.


def _write(path: Path, **data) -> None:
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(data, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    temp.replace(path)


def _instrument_worker() -> None:
    """Hold the actual worker inside each accepted call until the browser responds."""
    from synthed.pipeline import SynthEdPipeline

    run = SynthEdPipeline.run

    def gated(self, n_students, **kwargs):
        name = Path(self.output_dir).name
        _write(Path(f"{name}.started"), pid=os.getpid(), seed=self.config.seed, n=n_students)
        deadline = time.monotonic() + DEADLINE
        while not Path(f"{name}.release").exists():
            if Path("stop").exists() or time.monotonic() >= deadline:
                raise TimeoutError("Worker gate expired")
            time.sleep(POLL)
        if name == "lost":
            os._exit(7)  # Exit this dedicated test worker only, during the accepted run.
        return run(self, n_students=n_students, **kwargs)

    patch.object(SynthEdPipeline, "run", gated).start()


async def _serve() -> None:
    """Observe admission, future completion and session exit in the target."""
    import uvicorn
    from synthed.dashboard.app import app
    from synthed.dashboard.jobs import JobRunner

    dist = metadata.distribution("synthedu")
    package = Path(str(sys.modules["synthed"].__file__)).resolve()
    installed = Path(str(dist.locate_file(""))).resolve()
    if not package.is_relative_to(installed) or package.is_relative_to(SCRIPT.parents[1] / "synthed"):
        raise ValueError("The dashboard must come from an installed distribution")
    source = hashlib.sha256()
    for file in sorted(package.parent.rglob("*.py"), key=lambda path: path.as_posix()):
        source.update(file.relative_to(installed).as_posix().encode() + b"\0")
        source.update(file.read_bytes().replace(b"\r\n", b"\n") + b"\0")
    accepted = []
    submit = JobRunner.submit

    def observed_submit(self, config, n_students):
        future = submit(self, config, n_students)
        name = Path(config.output_dir).name
        accepted.append(name)
        _write(Path(f"accepted-{len(accepted)}.json"), name=name)

        def done(job):
            error = job.exception()
            _write(Path(f"{name}.done"), error=type(error).__name__ if error else None)

        future.add_done_callback(done)
        return future

    patch.object(JobRunner, "submit", observed_submit).start()

    async def observed_app(scope, receive, send):
        try:
            await app(scope, receive, send)
        finally:
            if scope["type"] == "websocket":
                Path("disconnected").touch()

    server = uvicorn.Server(uvicorn.Config(observed_app, host="127.0.0.1", port=0, lifespan="on"))

    async def control():
        while not server.started and not server.should_exit:
            await asyncio.sleep(POLL)
        if server.started:
            _write(Path("ready.json"), port=server.servers[0].sockets[0].getsockname()[1],
                   server_pid=os.getpid(), python=platform.python_version(), version=dist.version,
                   installed_source_sha256=source.hexdigest(),
                   module=installed.name + "/" + package.relative_to(installed).as_posix(),
                   packages={key: metadata.version(key) for key in ("shiny", "plotly", "htmltools", "uvicorn")})
        while not Path("stop").exists() and not server.should_exit:
            await asyncio.sleep(POLL)
        server.should_exit = True

    await asyncio.gather(server.serve(), control())
    _write(Path("stopped.json"), accepted=accepted)


def _check(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


async def _sessions(root: Path, server: subprocess.Popen, result: dict) -> None:
    import psutil
    from playwright.async_api import async_playwright, expect

    async def signal(filename):
        path = root / filename
        while not path.exists():
            _check(server.poll() is None, "Server exited before " + filename)
            await asyncio.sleep(POLL)
        return json.loads(path.read_text(encoding="utf-8")) if path.stat().st_size else {}

    async def configure(page, name, seed):
        for key, value in (("output_dir", name), ("n_students", "100"), ("seed", str(seed))):
            field = page.locator("#" + key)
            await field.fill(value)
            await field.blur()
        await expect(page.locator("#status_text")).to_contain_text(f"N=100, seed={seed}, 1 sem")

    async def running(page, name, seed):
        entry = await signal(name + ".started")
        await expect(page.locator("#sim_status_indicator")).to_contain_text("Running...")
        _check(entry["seed"] == seed and entry["n"] == 100, "Wrong snapshot")
        pid = entry["pid"]
        _check(pid in [p.pid for p in psutil.Process(server.pid).children(recursive=True)], "Wrong worker")
        result["runs"].append({"id": name, "status": "failed", **entry})
        return psutil.Process(pid)

    async def busy(page, count):
        notice = page.locator(".shiny-notification").filter(has_text="Simulation busy")
        await expect(notice).to_be_visible()
        _check(not (root / f"accepted-{count + 1}.json").exists(), "Competing job accepted")
        await notice.locator(".shiny-notification-close").click()
        await expect(notice).to_have_count(0)

    async def finish(page=None):
        run = result["runs"][-1]
        name = run["id"]
        (root / f"{name}.release").touch()
        run.update(await signal(name + ".done"))
        if name == "lost":
            await expect(page.locator(".shiny-notification").filter(has_text="Simulation failed")).to_be_visible()
            _check(run["error"] == "BrokenProcessPool", "Expected a broken pool")
            run.update(expected_error="BrokenProcessPool", failure_shown=True)
        else:
            _check(run["error"] is None, "Accepted job failed")
            report = json.loads((root / name / "pipeline_report.json").read_text(encoding="utf-8"))
            config = report["config"]
            _check(config["seed"] == run["seed"] and config["n_students"] == run["n"], "Wrong output")
            summary = report["simulation_summary"]
            run["dropouts"] = summary["dropouts"]
            run["dropout_rate"] = summary["dropout_rate"]
            run["owner_connected"] = page is not None
            if page:
                await expect(page.locator("#dropout_rate")).to_have_text(f"{run['dropout_rate']:.1%}")
                await expect(page.locator("#dropout_rate_sub")).to_have_text(f"{run['dropouts']} / 100")
        if page:
            await expect(page.locator("#sim_status_indicator")).to_have_text("")
        run["status"] = "passed"

    ready = await signal("ready.json")
    url = f"http://127.0.0.1:{ready.pop('port')}/"
    result.update(ready)
    expect.set_options(timeout=15000)
    async with async_playwright() as pw:
        browser = await pw.chromium.launch()
        result["chromium"] = browser.version
        pages = {}
        for name in ("left", "right"):
            page = pages[name] = await browser.new_page(viewport={"width": 1600, "height": 1120})
            await page.route("https://**", lambda route: route.abort())
            page.on("pageerror", lambda _: result.update(page_error=True))
            await page.goto(url)
            await expect(page.locator("#status_text")).to_contain_text("seed=42")
            await configure(page, name, 42)
        # Let both contexts compete for the slot. Either may win.
        await asyncio.gather(*(page.locator("#run_simulation").click() for page in pages.values()))
        winner = (await signal("accepted-1.json"))["name"]
        owner = pages.pop(winner)
        other = next(iter(pages.values()))
        await busy(other, 1)
        await running(owner, winner, 42)
        await configure(owner, "edited", 123)
        await expect(owner.locator("#sim_status_indicator")).to_contain_text("Running...")
        await finish(owner)
        await expect(other.locator("#results_area")).to_contain_text("Results will appear here")
        result.update(concurrent_admissions=1, edit_acknowledged_while_busy=True, owner_only=True)

        await configure(owner, "detached", 7)
        await owner.locator("#run_simulation").click()
        await running(owner, "detached", 7)
        await owner.close()
        await signal("disconnected")
        await other.locator("#run_simulation").click()
        await busy(other, 2)
        await finish()
        await configure(other, "lost", 123)
        await expect(other.locator("#results_area")).to_contain_text("Results will appear here")
        result.update(busy_after_disconnect=True, detached_result_isolated=True)

        await other.locator("#run_simulation").click()
        lost = await running(other, "lost", 123)
        await finish(other)
        _check(not lost.is_running(), "Interrupted worker is still alive")
        await configure(other, "retry", 123)
        await other.locator("#run_simulation").click()
        replacement = await running(other, "retry", 123)
        _check(replacement != lost, "Retry did not start a new worker")
        await finish(other)
        await browser.close()
        _check(not result.get("page_error"), "Uncaught browser error")
    (root / "stop").touch()
    result.update(await signal("stopped.json"))
    _check(result["accepted"] == [winner, "detached", "lost", "retry"], "Unexpected admission sequence")
    _check(await asyncio.to_thread(server.wait, 15) == 0, "Dashboard shutdown failed")
    _check(not replacement.is_running(), "Worker survived normal shutdown")
    result.update(server_exit=server.returncode, replacement_exited=True)


def main() -> int:
    """Launch only the installed app with the target Python in isolated mode."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--python", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = dict(status="failed", sessions=2, runs=[], terms=1, deadline_seconds=DEADLINE,
                  script_sha256=hashlib.sha256(SCRIPT.read_bytes().replace(b"\r\n", b"\n")).hexdigest(),
                  playwright=metadata.version("playwright"))
    env = {k: v for k, v in os.environ.items() if k not in ("PYTHONPATH", "OPENAI_API_KEY", "OPENAI_BASE_URL")}
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        server = subprocess.Popen([args.python.absolute(), "-I", SCRIPT, "--serve"], cwd=root, env=env)
        try:
            asyncio.run(asyncio.wait_for(_sessions(root, server, result), DEADLINE))
            result["status"] = "passed"
        except Exception as exc:
            result["error"] = type(exc).__name__
            raise
        finally:
            (root / "stop").touch()
            try:
                server.wait(timeout=15)
            except subprocess.TimeoutExpired:
                import psutil
                children = psutil.Process(server.pid).children(recursive=True)
                for child in children:
                    try:
                        child.kill()
                    except psutil.NoSuchProcess:
                        pass
                server.kill()
                server.wait(timeout=10)
                _, survivors = psutil.wait_procs(children, timeout=10)
                result["surviving_pids"] = [child.pid for child in survivors]
            args.output.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    return 0


if __name__ == "__mp_main__" and "--serve" in sys.argv:
    _instrument_worker()
elif __name__ == "__main__":
    if sys.argv[1:] == ["--serve"]:
        asyncio.run(_serve())
    else:
        raise SystemExit(main())
