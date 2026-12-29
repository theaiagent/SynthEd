# Runtime qualification

**Blocked workers outlived both retries on Windows and Linux.** A retry can
overlap every preceding attempt. The process count exceeded the assumed
limit of one extra worker at all three tested capacities. The cleanup bug
remains open in [#328](https://github.com/theaiagent/SynthEd/issues/328).

These measurements for [#144](https://github.com/theaiagent/SynthEd/issues/144)
use [`49ad240`](https://github.com/theaiagent/SynthEd/commit/49ad240f9c55a95bf80dd2084b757dc9995b1e0a),
including the dashboard recovery change in #336. The wheel and source
distribution came from a clean checkout. All installed Python source hashes
matched that revision. Both environments used Python 3.14.11 on the same
physical host, Windows 11 and Ubuntu 24.04 under WSL2.

The [raw evidence](measurements/runtime-qualification.json) contains the
artifact, source and probe hashes, environment versions and per-run data.
The archive retains the hash of the [original probe](https://github.com/theaiagent/SynthEd/blob/eca549b53dc8612c9d1e715f07b1174c6f1ebb8c/scripts/qualify_runtime.py).
It predates the fixes that keep pools alive for queued cancellations and
poll for worker exit until the existing deadline. The measurements below
have not been repeated.

Each key below is relative to `evidence`. Use the case name in `runs` to
locate a measurement. A status describes the check. For example, the
missing-browser check requires a specific error. All rows in the current
matrix ran. Any unexecuted row must carry `not_run` and a reason.

## Worker lifecycle

| Check | Windows (`wheel-workers`) | Linux (`linux-workers`) | Evidence |
| --- | --- | --- | --- |
| Supervisor aborts and joins its own child | passed | passed | `supervisor_control`, result `timed_out` |
| Normal completion | passed | passed | `normal`, no retries |
| One exception on sample 1 | passed | passed | `exception`, retried 1 |
| Abrupt exit on sample 1 | passed | passed | `death`, retried 0, 1, 2 |
| One blocked slot plus two retries | failed | failed | `timeouts-1`, 1 → 2 → 3 live workers |
| Two blocked slots plus two retries | failed | failed | `timeouts-2`, 2 → 3 → 4 live workers |
| Three blocked slots plus two retries | failed | failed | `timeouts-3`, 3 → 4 → 5 live workers |

For the first three pool cases, the probe submitted samples 0, 1 and 2
to a two-worker spawn pool. Each ran ten students for one semester with
seed 42, 7 or 123 respectively. It used the production Sobol submission,
collection and isolated retry methods. Failure was injected once before
sample 1 ran. Both systems returned all three rows in order with every
metric identical to a direct simulation. No worker remained after joining.
The JSON records accepted IDs, initial completions, retries, PIDs and
live children immediately after shutdown and retries.

For the blocked cases the probe held one sample per slot on an event and
submitted six samples per slot. It waited ten seconds for sample 0, called
`shutdown(wait=False, cancel_futures=True)` and repeated with sample 0
alone in two consecutive single-worker pools. The ten seconds apply only
to this sentinel. Real simulations retained the [configured time budgets](CALIBRATION_METHODOLOGY.md#cli-seeds-and-failure-behavior),
including 300 seconds per isolated retry. These are executor experiments.
Selecting one worker in the Sobol CLI runs sequentially.

At the first shutdown the one-, two- and three-slot pools had 2, 3 and 4
futures marked running and 4, 9 and 14 still pending respectively on both
systems. None had yet been marked cancelled. Across the shared pool and
two retries, the respective completed/cancelled totals after release were
4/4, 5/9 and 6/14.

A future marked running can be in the dispatch queue. The event confirmed
which samples actually occupied the workers. The original PIDs were still
alive at the last timeout. Only after the experiment released the event
and joined the children did the count fall to zero. Both worker suites
exited with code 1 and recorded `cleanup_passed=false` for each timeout
case. The unit test verifies that the probe exposes the failure.

### Proposed cleanup design for #328

Have the parent own a separate process and one-way result pipe for each
timed attempt. Drain the pipe while waiting and verify the sample ID and
attempt before accepting a result. On timeout, terminate and join the
process, close both pipe ends and verify exit before reusing capacity. If
a worker survives, stop retrying and report its PID. Test interrupted
submissions and descendants as well as result ordering. Isolation adds
startup and serialization costs. Terminating a whole pool instead would
also interrupt unrelated samples and require their recovery. This
proposal awaits a separate design decision.

## Installation and optional features

Clean environments used the direct dependency minimums from
[`pyproject.toml`](https://github.com/theaiagent/SynthEd/blob/49ad240f9c55a95bf80dd2084b757dc9995b1e0a/pyproject.toml).
The interpreter minimum is now Python 3.14. The earlier 3.10–3.12 matrix
predates this package requirement. The standard CI jobs use Python 3.14
with resolved dependencies. The isolated installs below pinned NumPy
2.5.0, SciPy 1.18.0, uuid-utils 1.3.0, SALib 1.6.0 and Optuna 5.1.0.

| Installation | Status | Observation | Evidence |
| --- | --- | --- | --- |
| Windows wheel, core | passed | 100 students, optional imports absent | `wheel-core` |
| Windows source distribution, core | passed | Same outputs and validation counts | `sdist-core` |
| Linux wheel, core | passed | Same outputs and validation counts | `linux-core` |
| Linux source distribution, core | passed | Same outputs and validation counts | `linux-sdist` |
| Windows dashboard extra | passed | Shiny 1.11.0, Plotly 7.3.0 and htmltools 0.7.0 served the run control over HTTP | `dashboard-dashboard` |
| Windows report extra | passed | Jinja2 3.1.6, Plotly 7.3.0 and Playwright 1.66.0 rendered seven PNG charts and a 390,341-byte PDF | `report-report`, `report` |
| Empty browser directory | passed | Missing executable, explicit installation instruction and no HTML file | `report-report`, `missing_browser` |
| Windows LLM extra | passed | OpenAI client 3.0.0, one mock call, no credentials or network request to a provider | `llm-llm` |

All four core runs used one semester, seed 42 and no optional packages.
They produced 100 student rows, 100 outcomes, 291 course outcomes and
6,239 interactions. Validation returned 17 passed, 5 failed and 2
unassessed checks. Installation success measures execution and output
integrity. It does not imply all model checks passed.

## Dashboard sessions

The `dashboard-sessions` probe used two separate Chromium contexts and an
installed dashboard-only wheel. A temporary gate paused the real spawned
worker at pipeline entry so that the browser could observe each accepted
job. One deliberately interrupted job exited there. The other jobs ran
the real pipeline with 100 students for one semester.

| Check | Status | Observation |
| --- | --- | --- |
| Simultaneous submissions and responsiveness | passed | One admission, one busy response. The owner could edit inputs during the run. Only the owner saw 26/100, matching the seed 42 report. |
| Disconnect during execution | passed | The other session still received a busy response. Seed 7 finished with 23/100 on disk. Its report never appeared in the other session. |
| Worker death during an accepted job | passed | PID 27540 exited. The job failed with `BrokenProcessPool` and the panel showed the failure. There was no automatic replay. |
| New user request after worker death | passed | PID 45676 ran seed 123. The panel matched 26/100 on disk. Both server and replacement worker exited on normal shutdown. |

## Resource samples

Windows wheel, default pipeline settings at `49ad240`, enrollment enabled,
14 weeks per semester, CSV export, validation and one numerical library
thread. Every seed ran in a fresh interpreter and temporary directory.
Means use the three unrounded observations. Checks are shown as passed /
failed / unassessed. The CSV column sums data rows across all six files.
See `wheel-resources` for per-file counts and `resource_means` at the
top level for the averages.

| Students | Terms | Seed | Wall s | Pipeline s | Peak RSS MiB | CSV rows | Checks | Status |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- | --- |
| 100 | 1 | 42 | 1.39 | 0.51 | 112.3 | 6,930 | 17 / 5 / 2 | passed |
| 100 | 1 | 7 | 1.47 | 0.57 | 109.7 | 7,761 | 20 / 2 / 2 | passed |
| 100 | 1 | 123 | 1.39 | 0.52 | 109.7 | 6,852 | 19 / 3 / 2 | passed |
| 100 | 1 | **Mean** | 1.42 | 0.53 | 110.6 | 7,181.0 | 18.67 / 3.33 / 2.00 | passed |
| 100 | 4 | 42 | 1.74 | 0.87 | 110.7 | 12,622 | 18 / 4 / 2 | passed |
| 100 | 4 | 7 | 1.86 | 0.93 | 112.5 | 13,629 | 21 / 1 / 2 | passed |
| 100 | 4 | 123 | 1.65 | 0.82 | 111.3 | 10,112 | 16 / 6 / 2 | passed |
| 100 | 4 | **Mean** | 1.75 | 0.87 | 111.5 | 12,121.0 | 18.33 / 3.67 / 2.00 | passed |
| 500 | 1 | 42 | 3.15 | 2.24 | 129.2 | 36,048 | 21 / 1 / 2 | passed |
| 500 | 1 | 7 | 3.26 | 2.40 | 131.8 | 35,636 | 21 / 1 / 2 | passed |
| 500 | 1 | 123 | 3.01 | 2.17 | 129.1 | 35,908 | 20 / 2 / 2 | passed |
| 500 | 1 | **Mean** | 3.14 | 2.27 | 130.0 | 35,864.0 | 20.67 / 1.33 / 2.00 | passed |
| 500 | 4 | 42 | 5.07 | 4.12 | 143.3 | 63,675 | 20 / 2 / 2 | passed |
| 500 | 4 | 7 | 5.02 | 4.12 | 143.8 | 61,006 | 21 / 1 / 2 | passed |
| 500 | 4 | 123 | 4.98 | 4.12 | 142.0 | 57,434 | 20 / 2 / 2 | passed |
| 500 | 4 | **Mean** | 5.02 | 4.12 | 143.0 | 60,705.0 | 20.33 / 1.67 / 2.00 | passed |

Wall time includes startup, imports, export, evidence collection and
process exit. Pipeline time covers the call to `run`. Peak RSS sums the
target interpreter and its descendants at 50 ms intervals. This excludes
the supervisor, can double-count shared pages and can miss short peaks.
The host had 16 logical CPUs and 64 GiB of installed memory. These
observations do not establish a capacity limit for larger cohorts.

## Reproduction

Build both distributions with `uv build` from a clean checkout of the
measured revision. Create five fresh Python 3.14 environments outside
the checkout. Install the core wheel, the source distribution and the
wheel with each of `dashboard`, `report` and `llm` separately. Pin their
direct requirements as listed above. Set each shell variable below to
the absolute path of the corresponding installed interpreter. Repeat the
core and worker checks under Linux, using separate output paths.

Run the probes from this checkout with a separate Python 3.14 supervisor
containing psutil 7.2.2 and Playwright 1.66.0. Install the matching
Chromium binary during setup (`python -m playwright install chromium`).
The report and browser probes used the same installed browser build 1259.
The probes never install it at runtime. Use only trusted local interpreters.

```bash
python -I scripts/qualify_runtime.py --python "$WHEEL" --suite core --output wheel-core.json
python -I scripts/qualify_runtime.py --python "$SDIST" --suite core --output sdist-core.json
python -I scripts/qualify_runtime.py --python "$DASHBOARD" --suite dashboard --output dashboard-dashboard.json
python -I scripts/qualify_runtime.py --python "$REPORT" --suite report --output report-report.json
python -I scripts/qualify_runtime.py --python "$LLM" --suite llm --output llm-llm.json
python -I scripts/qualify_dashboard.py --python "$DASHBOARD" --output dashboard-sessions.json
python -I scripts/qualify_runtime.py --python "$WHEEL" --suite resources --output wheel-resources.json
python -I scripts/qualify_runtime.py --python "$WHEEL" --suite workers --output wheel-workers.json
```

The supervisor removes `PYTHONPATH`, starts each target with `-I` and uses
an external one-hour guard per runtime case and a three-minute limit for
the browser experiment. Inspect the recorded statuses and suite exit code.
Source digests cover sorted package-relative Python paths followed by file
contents, separated by zero bytes with LF line endings.
