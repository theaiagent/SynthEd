# SynthEd User Guide

See [parameter sources](PARAMETER_PROVENANCE.md) before applying a preset to a new population. The register identifies unverified assumptions, empirical proxies and simulator measurements.

Practical guide for generating synthetic ODL data, calibrating against institutional data, and validating output quality.

## Table of Contents

- [Installation](#-installation)
- [CLI Usage](#-cli-usage)
- [Interactive Dashboard](#-interactive-dashboard)
- [Python API](#-python-api)
- [Population Configuration](#-population-configuration)
- [Institutional Configuration](#-institutional-configuration)
- [Grading Configuration](#-grading-configuration)
- [Dropout Targeting](#-dropout-targeting)
- [Multi-Semester Simulation](#-multi-semester-simulation)
- [Benchmark Profiles](#-benchmark-profiles)
- [Calibration Pipeline](#-calibration-pipeline)
- [Custom Reference Data](#-custom-reference-data)
- [OULAD-Compatible Export](#-oulad-compatible-export)
- [LLM Enrichment](#-llm-enrichment)
- [Output Files](#-output-files)
- [Customization](#-customization)
- [Troubleshooting](#-troubleshooting)

---

## 📦 Installation

For the published package and Python API:

```bash
pip install synthedu
# Optional extras:
pip install "synthedu[llm,dashboard]"
```

For the repository scripts and development version:

```bash
git clone https://github.com/theaiagent/SynthEd.git
cd SynthEd
pip install -e ".[dev]"

# Verify
python -c "import synthed; print('OK')"
```

**Requirements:** Python 3.14 (SynthEd 1.x supports 3.10–3.12: `pip install "synthedu<2"`). Core dependencies (numpy, scipy, uuid-utils, SALib and optuna) are installed automatically within the bounds in `pyproject.toml`. The examples using `run_pipeline.py`, `run_calibration.py` or `scripts/` require the source checkout. `main` may contain unreleased changes beyond the installed PyPI release.

---

## 🖥️ CLI Usage

See [runtime limits](RUNTIME_LIMITS.md) for clean wheel and source
installations, optional dependencies and measured time and memory use.
The measurements cover 100 and 500 students on one host.

```bash
# Default: 200 students, 14-week semester
python run_pipeline.py

# Custom population
python run_pipeline.py --n 500

# Request a one-semester target above the measured range and inspect the warning
python run_pipeline.py --n 300 --target-dropout 0.40 0.55

# OULAD-compatible 7-table export
python run_pipeline.py --n 300 --oulad

# With culturally diverse student names
python run_pipeline.py --n 200 --names

# Verbose logging
python run_pipeline.py --verbose
```

### With LLM Enrichment (Optional)

```bash
pip install -e ".[llm]"
export OPENAI_API_KEY="your-key-here"
python run_pipeline.py --n 100 --llm --model gpt-4o-mini

# Local Ollama provider
export OPENAI_API_KEY="not-needed"
python run_pipeline.py --n 100 --llm --base-url http://localhost:11434/v1 --model "<installed-model-name>"

# Prompt when the estimated cost exceeds $2 (not a spending cap)
export OPENAI_API_KEY="your-key-here"
python run_pipeline.py --n 500 --llm --cost-threshold 2.0
```

The environment-variable examples use a POSIX shell. In PowerShell, use `$env:OPENAI_API_KEY = "your-key-here"`. Replace the Ollama model placeholder with a model available on your server.

---

## 📊 Interactive Dashboard

A browser-based dashboard for configuring and running simulations visually.

```bash
pip install -e ".[dashboard]"
python -m synthed.dashboard
```

Opens at `http://127.0.0.1:8080` by default. Environment variables:

| Variable | Default | Description |
|----------|---------|-------------|
| `SYNTHED_DASHBOARD_HOST` | `127.0.0.1` | Bind address |
| `SYNTHED_DASHBOARD_PORT` | `8080` | Port (1024-65535) |
| `SYNTHED_DASHBOARD_LAUNCH_BROWSER` | `1` | Auto-open browser (`0` to disable) |

**Features:**
- **Research**: Persona, Institutional, Grading parameters via accordion panels
- **Calibrate**: validation scorecard for the latest simulation, with per-check results and interpretation notes. An interactive optimizer, reference overlays, Pareto viewer, hypervolume convergence and cross-seed comparison remain planned
- **Engine Constants**: 70 advanced parameters in a slide-out panel
- **Presets**: Default, High Risk, Low Dropout — one-click configuration
- **Distributions**: 7 probability distributions with slider + numeric stepper, reactive sum validation (must equal 1.0)
- **Run Simulation**: Produces 4 summary cards (Dropout Rate, Final-Week Engagement, Mean GPA, Validation) and 4 Plotly charts. The cards and charts show the same figures as the report and are read as described under [Optional HTML/PDF Reports](#optional-htmlpdf-reports)
- **Export/Import** saves and loads [dashboard configuration files](#dashboard-configuration-files).

**Security:** User-specified output paths are restricted to the working directory, JSON imports are capped at 512 KiB and student count at 10,000. An empty output field uses an operating-system temporary directory; the dashboard does not automatically remove it. Unexpected errors use a generic UI message. The dashboard has no built-in authentication and defaults to a local bind address.

---

### Dashboard simulation jobs

**Run Simulation** captures the current settings, including imported fields,
the student count and the output location. While **Running...** is visible,
you can edit the form. Changes apply to the next run. The last successful
result stays visible until a new run succeeds.

Each app process starts one worker process on demand. Starting it costs time
and memory, but the dashboard can respond while the worker computes. All
sessions on that app process share one slot. This is an operational limit.
If you see **Simulation busy**, the request was rejected. Try again once the
current run finishes. Repeated clicks never queue extra runs.

If the worker exits during a run, that run fails. Check its output directory
for partial files before starting another run. The dashboard creates a new
worker for the next request. If an idle worker has exited and its pool rejects
the next submission, the dashboard tries that submission once more on a fresh
pool. It never automatically repeats an accepted run.

Only the browser session that started a run can receive its result. Closing
that session leaves the worker running and the slot occupied until the job
finishes. The worker can still write files. Use separate output directories
to keep later runs from overwriting earlier files. A new session cannot
resume a disconnected run. Normal shutdown waits for the worker. There is
no forced cancellation or time limit for a stuck job.

### Dashboard configuration files

Use the dashboard locally with trusted configurations. Windows UNC and device
paths are rejected before resolving the output directory. Imported calendars
have no upper bound on the number of weeks. Check the calendar before running
because a long simulation occupies the shared slot for its full duration.

Select **Export Config** to save the current `PipelineConfig` as UTF-8 JSON.
**Import** also accepts a JSON object from `PipelineConfig.to_dict()`.
Student count is a run control and stays unchanged. The CLI profile format
has a different schema. Files containing a top-level `n_students` or the
legacy `__bridge_fallback` marker are rejected. For an old flat file, use
`dashboard_config_from_dict()` in Python to inspect the available settings
and save the reconstructed configuration with `to_dict()`. A flat file cannot
recover fields that were absent when it was saved.

New runs, presets and resets start with enrollment modeling on. Importing a
file without `model_enrollment` restores the legacy behavior with the switch off.
A saved `target_dropout_range` remains active through edits, exports and runs.
It overrides the dropout base rate at run time. The enrollment switch chooses
the current or legacy curve. Both curves cover one to four semesters. An
unsupported target horizon blocks import, run and export. Reset or import a
file without the target to use the base rate directly.

The dashboard checks the entire file before applying it. Wait for
**Settings applied** before running, exporting or choosing a preset. During
this step all three actions are blocked. The browser confirms every control
including both members of a distribution pair. Numeric echoes allow an
absolute difference of 1e-9 for browser representation only. This never
changes a simulation or validation threshold. **Reset to defaults** cancels
a pending import. Each preset starts from the default configuration and
replaces imported values. Earlier results retain their original settings.

**Imported settings (read-only)** shows the fields without controls, including
the calendar and courses, reference statistics, semester carry-over policy,
age range and custom grade tables. A later edit to a visible field preserves
these settings for the next run and export. **Dual Hurdle** controls whether
component thresholds apply. Disabling it preserves the saved thresholds.
Clearing the checkbox for a specific component removes just its threshold.

The file must be smaller than 512 KiB. Use a nonempty output directory
within the working directory. A null path, unknown fields, enabled LLM
enrichment and multi-term OULAD export are rejected. The dashboard has no
payment approval flow. Each distribution must have exactly the displayed
categories and fit the sliders' 0.01 step. Editing a share rebalances the
others in whole slider steps. Imported values must fit each control's range
and precision. The prior GPA inputs use 0.1 steps. Engine controls use
0.001 steps except the integer streak cap. Population targets and the
return threshold retain their saved precision. Use the Python API for
configurations the form cannot represent.

## 🐍 Python API

```python
from synthed.pipeline import SynthEdPipeline
from synthed.pipeline_config import PipelineConfig

# Single semester
pipeline = SynthEdPipeline(config=PipelineConfig(output_dir="./output", seed=42))
report = pipeline.run(n_students=300)

print(f"Dropout: {report['simulation_summary']['dropout_rate']:.1%}")
print(f"GPA: {report['simulation_summary']['mean_final_gpa']:.2f}")
summary = report['validation']['summary']
print(f"Validation: {summary['passed']}/{summary['assessed_tests']} assessed checks passed")
```

```python
# Check what happens when the midpoint exceeds the measured one-semester curve
pipeline = SynthEdPipeline(config=PipelineConfig(
    output_dir="./targeted",
    seed=42,
    target_dropout_range=(0.40, 0.55),
))
report = pipeline.run(n_students=300)
print(report["dropout_targeting"]["clamped"])
```

### PipelineConfig (Recommended)

All pipeline configuration can be grouped into a frozen `PipelineConfig` dataclass for cleaner API, JSON serialization, and reproducibility:

```python
from synthed.pipeline import SynthEdPipeline
from synthed.pipeline_config import PipelineConfig

config = PipelineConfig(
    output_dir="./output",
    seed=42,
    target_dropout_range=(0.40, 0.55),
)
pipeline = SynthEdPipeline(config=config)
report = pipeline.run(n_students=300)

# Serialize config for reproducibility
import json
with open("config.json", "w") as f:
    json.dump(config.to_dict(), f)
```

Legacy keyword arguments still work but emit a `DeprecationWarning`. Migrate by wrapping kwargs in `PipelineConfig(...)`.

When you supply `persona_config`, `environment`, `institutional_config`, `grading_config`, `engine_config`, `enrollment_config` or `reference_stats` directly to `PipelineConfig(...)`, use an instance of the corresponding class, for example `grading_config=GradingConfig(grade_floor=0.4)`. A wrong type, including a dictionary or `None`, raises `TypeError` naming the field. Omit a field to use its default. `carry_over_config` takes a `SemesterCarryOverConfig` or `None`; anything else raises the same error.

With `output_dir=None` a run writes no file and creates no directory: `run()` returns the same report, with an empty `exported_files` and without `report_path`.

Reload a saved configuration through the same API. `PipelineConfig.from_dict()` restores integer event-week keys and reconstructs custom carry-over settings automatically:

```python
import json
from synthed.pipeline_config import PipelineConfig

with open("config.json", encoding="utf-8") as f:
    data = json.load(f)
config = PipelineConfig.from_dict(data)
```

`from_dict()` also accepts a mapping for each of the seven blocks. It accepts a mapping, a `SemesterCarryOverConfig` or `null` for `carry_over_config`. A list, string or number in place of a block raises `TypeError` naming the key. Event calendars accept positive integer keys and canonical decimal strings such as `"7"`. Booleans, zero, negative weeks, `"07"`, `"7.0"` and normalization collisions are rejected. Positive weeks beyond the current horizon remain valid, and input dictionaries are not modified. This serialization format differs from the CLI's `--config` profile format described under [Customization](#custom-institution-profile-json).

Entries in `scheduled_events` are calendar labels. The default
`registration_withdrawal_deadline` label is in week 10. Moving it leaves the
Baulke trigger at `int(total_weeks * 0.70)`, week 9 of 14. The fraction 0.70
is a modeling assumption. Assignment and exam timing comes from the courses.

The week context fields `event`, `semester_progress`, `total_workload_hours`
and `lms_available` are descriptive. Kember computes progress from the week and
term length directly. A nonempty `positive_events` entry raises that week's
recovery from academic exhaustion. A recognized event name can also change
engagement, social integration, cost-benefit or teaching presence.

**Term length and courses:** the default course catalogue is a fixed 14-week calendar (midterm in week 7, final in week 14, assignments in weeks 2-13). It is not rescaled when you change `total_weeks`; exams and assignments after the last week do not take place, and a warning names each such course and week:

- With fewer than 14 weeks no final lies inside the run, so in the `"mixed"` and `"exam_only"` modes the course outcomes of students who do not withdraw stay empty (`final_not_offered`) and the OULAD export stops with a `ValueError`.
- With more than 14 weeks the default courses have no assignments or exams from week 15 onward. When the term extends beyond the last assignment or exam across all courses, a warning lists the courses and the remaining weeks. The simulation still runs for the full term. The engine rechecks the calendar at the start of each run, repeating warnings only if the course schedule or term length changed.
- The default positive events are orientation in week 1, then financial aid, a semester break and a peer study group at 25%, 50% and 75% of the term (rounded down to whole weeks). Each event must follow the previous one by at least a week. For example, a seven-week term places them in weeks 1, 2, 3 and 5. Terms shorter than four weeks take the first events in order, one per week. A custom `positive_events` calendar keeps the weeks you supply.

The weekly constants and the targeting curves were measured for 14-week
terms only. Changing term length does not rescale the weekly effects.
In a [term-length comparison](measurements/README.md#registration-and-social-integration)
at `bff9b83`, each course's exam and assignment weeks were explicitly
rescheduled as `round(week * total_weeks / 14)`. Mean one-term dropout
with enrollment enabled, 1,000 students and seeds 42, 7 and 123 was
4.13%, 13.83%, 28.83%, 38.30% and 48.47% at 7, 10, 14, 20 and 28 weeks,
respectively. Changing only `total_weeks` keeps the fixed course calendar
and gives different results.

If you change `total_weeks`, supply `courses` whose weeks fit the term. `ODLEnvironment` raises `ValueError` when it is built, also by `PipelineConfig.from_dict()`, if:

- `total_weeks` is not an integer of at least 1;
- `midterm_week` or `final_week` is not an integer of at least 0, where week `0` means that the course has no such exam;
- an entry of `assignment_weeks` is not an integer of at least 1;
- a course has its midterm in or after the week of its final;
- a course id occurs twice in `courses`;
- a week in `scheduled_events` or `positive_events` is not an integer of at least 1.

The same checks run again before the first week, because the fields can be changed after the build. A run also stops there if a student's starting `courses_active` list repeats a course id or names a course that the environment does not have.

`Course.weekly_workload_hours`, `Course.num_assignments` and `Course.difficulty` are descriptive and do not change results; assignment slots come from `assignment_weeks`. For `courses`, `positive_events` and `scheduled_events`, `None` (the default) means "use the defaults". An empty dictionary means "no events", so `positive_events={}` gives a run without positive events. An empty `courses` list is rejected.

### Theory Protocol (Developer)

Theory modules implement a phase-based protocol for engine dispatch:

- `on_individual_step(ctx)` — Phase 1 per-student updates (Tinto, Garrison, SDT)
- `on_network_step(ctx)` — Phase 2 collective network update (Epstein)
- `on_post_peer_step(ctx)` — Phase 2 per-student post-peer (Epstein peer influence, Baulke)
- `contribute_engagement_delta(ctx) -> float` — Engagement phase: each theory returns a per-step engagement adjustment that the engine sums into the weekly engagement update

Public phase-method classes (implementing `on_individual_step`/`on_network_step`/`on_post_peer_step`) are auto-discovered from `synthed/simulation/theories/` and instantiated with no arguments. Classes requiring constructor dependencies need additional wiring. Engagement-only classes are instantiated and added to the engagement dispatch list manually in `engine.py`. `_PHASE_ORDER` orders phase-method discovery (ties use module and class names), and `_ENGAGEMENT_ORDER` orders engagement dispatch; lower values run first.

---

## ⚙️ Population Configuration

`PersonaConfig` controls population-level demographics:

```python
from synthed.agents.persona import PersonaConfig

config = PersonaConfig(
    employment_rate=0.69,           # fraction employed (0-1)
    has_family_rate=0.52,           # family responsibilities
    financial_stress_mean=0.5979364874,  # recorded population mean
    prior_gpa_mean=2.3,             # mean prior GPA (0-4)
    digital_literacy_mean=0.50,     # mean digital literacy (0-1)
    self_regulation_mean=0.460014563,
    self_regulation_std=0.1248617503,
    dropout_base_rate=0.46,         # base dropout risk scaling (0.01-1.0)
    disability_rate=0.10,           # fraction with disability (0-1)
)

pipeline = SynthEdPipeline(config=PipelineConfig(persona_config=config, seed=42))
report = pipeline.run(n_students=300)
```

### Population attributes and outcomes

The following roles describe the built-in generator and simulation. Their links
are modeling assumptions. A difference between groups in a generated sample
does not establish a real association or a causal effect.

| Attribute | How it enters the model |
| --- | --- |
| Gender, goal orientation, preferred learning style | Descriptive labels. Gender can affect generated names and appears in grouping and validation. None of the three enters a behavioral equation directly. Goal commitment and motivation type are separate inputs. |
| Device type | Metadata for activity records. Internet reliability is a separate input. |
| Age, prior qualification, years since education | Age constrains the qualification and feasible gap. Age above 30 raises the inputs to distance-learning beliefs and autonomy. Qualification affects reading and writing skill, which contributes to scores. The reduction in initial academic integration grows with the first ten years away from education and then stays constant. |
| Employment and family responsibilities | Independent prevalence draws. Their intensities affect engagement, withdrawal risk and workload. Family responsibilities also enter financial stress. No age gradient is imposed on either prevalence. |
| Socioeconomic level | Affects financial stress and internet reliability. |
| Disability severity | Influences digital literacy, time management, environmental pressure and the engagement floor when support is low. |

The age and education constraints and the modeled skill differences mean
that these columns do not form a set of mutually independent labels.
For institutional comparisons, document which relationships the generator
omits. Use institutional data to assess associations outside the model.

### Comparing prevalence settings

Use the same seed and compare students by `display_id` when changing
`employment_rate`, `has_family_rate` or `disability_rate` alone. The generator
always draws both presence and magnitude. Where the trait is absent the
stored magnitude remains zero. Increasing a rate preserves the old cases
and includes additional cases when the new cutoff passes a draw.

Employment changes can affect engagement and risk. Family responsibility
also enters financial stress and perceived cost-benefit. In population mode
the generator adjusts the stress location for the specified family rate, so
stress can shift even for an unchanged family status. Disability can change
digital literacy and time management. Differences can spread through peer
interactions during simulation. The guarantee applies to unrelated inputs
at generation, and does not extend to the outcomes or arbitrary settings.

The change shifts seeded cohorts once. Earlier examples of grading and
population spread use the previous draws. See the [measurements](RATE_CHANGES.md)
before replaying earlier scenarios or applying earlier calibration tables.

### Population targets and saved settings

In `population` mode the three values above specify the moments of the population **after clipping and rounding to two decimals**. Individual samples fluctuate. For example, a target self-regulation SD of 0.20 gives a wider population than the old input of 0.20, which produced an SD near 0.125.

- **New Python configurations** use population targets. To reproduce the old default inputs explicitly, use `PersonaConfig(parameter_semantics="legacy", self_regulation_mean=0.42, self_regulation_std=0.20, financial_stress_mean=0.55)`. In legacy mode the first two inputs define the normal component averaged with conscientiousness. The third is the stress location before socioeconomic and family adjustments.
- **Saved settings** carry `persona_config.parameter_semantics`. An unmarked file, including v2.0.0 JSON, warns and restores legacy meanings and omitted defaults in the CLI, `PipelineConfig.from_dict` and dashboard validation. The offline loader reads `persona_parameter_semantics` from older flat files. Save with `"legacy"` to keep these inputs without a warning. For `"population"`, replace all three numbers with the desired population values or omit them to get the new defaults. Changing only the marker changes what the numbers mean. Dashboard import applies the population controls and preserves the imported semantics across edits and exports. Keep the original file for rollback. Older readers reject the new marker, and removing it from a population file would reinterpret its numbers.
- **Limits** depend on the mean. At a self-regulation mean of 0.50 the SD must stay below 0.45. At 0.10 it must stay below about 0.20616. An SD of zero requires an exact hundredth. Stress means must be strictly between 0 and 1. Unreachable or numerically unresolved targets raise an error. See the [equations and numerical guard](THEORY.md#population-model).

The benchmark and dashboard [preset values and search ranges](CALIBRATION_METHODOLOGY.md#population-parameters) preserve their original inputs at the stated family rates. Enter the full values to reproduce a preset. The changes to education apply in both modes.

### Education shares and age ranges

With a minimum age of 18 and the default education shares (50% high school, 30% associate, 20% bachelor), generation fails when the upper bound of `age_range` is 25 or lower. **Use `age_range=(18, 26)` to keep the default shares.** The upper bound is exclusive, so this includes ages 18 through 25.

For `(18, 25)`, only about 19.15% of the modeled population reaches the assumed minimum age of 21 for a bachelor's degree. To keep that age range, for example, move five percentage points from bachelor to high school. The shares must sum to 1.

```python
from synthed.agents.persona import PersonaConfig

config = PersonaConfig(
    age_range=(18, 25),
    prior_education_distribution={"high_school": 0.55, "associate": 0.30, "bachelor": 0.15},
)
```

This example applies to `(18, 25)`. Other ranges have their own [eligibility limits](THEORY.md#population-model). The error reports the minimum high school share and maximum bachelor share for the selected range.

### Matching Your Institution

| Your Data | SynthEd Parameter |
|-----------|-------------------|
| 65% students employed | `employment_rate=0.65` |
| Mean GPA 2.8 | `prior_gpa_mean=2.8` |
| 40% family responsibilities | `has_family_rate=0.40` |
| 8% disability rate | `disability_rate=0.08` |

---

## 🏛️ Institutional Configuration

`InstitutionalConfig` models 5 institution-level quality parameters that modulate theory constants via multiplicative scaling (identity at 0.5):

```python
from synthed.simulation.institutional import InstitutionalConfig

ic = InstitutionalConfig(
    instructional_design_quality=0.7,   # Course design clarity
    teaching_presence_baseline=0.6,     # Instructor presence
    support_services_quality=0.8,       # Tutoring, counseling
    technology_quality=0.9,             # LMS usability
    curriculum_flexibility=0.6,         # Course adaptability
)
pipeline = SynthEdPipeline(config=PipelineConfig(institutional_config=ic, seed=42))
report = pipeline.run(n_students=300)
```

All values range 0-1 (default 0.5 = neutral). Higher values strengthen the associated modeled support or reduce penalties. Aggregate dropout, GPA and engagement also depend on the other settings and stochastic trajectories; monotonic improvement in every run is not guaranteed.

`support_services_quality` directly modulates Baulke dropout phase thresholds: higher values make it harder for students to advance toward dropout and easier to recover. At 0.5, all thresholds match the default class constants exactly.

---

## 📊 Grading Configuration

All three modes share the same absolute thresholds by default. Mixed assessment
combines coursework and a final, exam-only grading uses the final, and continuous
assessment uses coursework. A threshold pair can therefore yield different pass
and distinction rates even with identical student work. Set both thresholds for
the intended policy and check course outcomes separately for each mode.

The [score and engagement study](ENGAGEMENT_EVIDENCE.md) shows the
observed spread, denominator for each comparison and limits of the evidence.
It also covers the personal engagement floor, assignment submission and lateness,
missed streaks, weeks without assessments, term decay and phase recovery.

`GradingConfig` controls institution-level grading policy: midterm/final weighting, pass/fail thresholds, and outcome classification.

```python
from synthed.simulation.grading import GradingConfig

# Default: 40/60 midterm/final
config = GradingConfig()

# Corporate exam-only
config = GradingConfig(
    assessment_mode="exam_only",
    midterm_weight=0.0, final_weight=1.0,
    midterm_components={},
    pass_threshold=0.85,
    distinction_threshold=0.90,  # illustrative policy; must exceed pass_threshold
)

# Use in pipeline
from synthed.pipeline import SynthEdPipeline
pipeline = SynthEdPipeline(config=PipelineConfig(grading_config=config))
```

| Parameter | Default | Description |
|-----------|---------|-------------|
| `midterm_weight` | `0.4` | Midterm contribution to the course grade (`"mixed"` mode only) |
| `final_weight` | `0.6` | Final exam contribution to the course grade (`"mixed"` mode only) |
| `pass_threshold` | `0.64` | Minimum floor-adjusted grade (0-1) to pass in absolute grading; must be above `grade_floor`, which every graded enrollment reaches; relative grading uses `relative_cutoff_table` |
| `distinction_threshold` | `0.73` | Minimum floor-adjusted grade (0-1) for distinction in absolute grading; relative grading uses `relative_cutoff_table` |
| `relative_cutoff_table` | 8 rows | T-scores (0-100) for a pass and a distinction by class mean, used only with `grading_method="relative"`; see [Relative grading](#relative-grading-curve-based) |
| `grade_floor` | `0.45` | Floor applied to transcript GPA (not perceived mastery) |
| `assessment_mode` | `"mixed"` | `"mixed"` (midterm + final), `"continuous"` (complete weighted component aggregate; the final is not part of the grade), or `"exam_only"` (final only) |

**Notes:**
- `grade_floor` affects transcript GPA, outcome classification and the `score` column of the OULAD export. Kember, SDT and Baulke use raw `perceived_mastery` for dropout signals. From the second term onward the floor can affect raw assignment and exam scores through the [prior GPA blend](THEORY.md#semester-breaks).
- Sobol sensitivity analysis uses the `grading.*` prefix for GradingConfig parameters.
- GradingConfig is a frozen dataclass -- use `dataclasses.replace()` for overrides.
- Earlier versions also had the settings `scale`, `distribution`, `dist_alpha`, `dist_beta` and `noise_std`, the helpers `GradingScale`, `piecewise_gpa()`, `convert_scale()`, `compute_grade()` and `sample_base_quality()`, and a `grading_scale` entry in the summary. No simulated grade used them, so they were removed and results do not change. Passing one of the five to `GradingConfig` raises `TypeError`. `PipelineConfig.from_dict()` still loads a configuration saved by an earlier version: it leaves the five settings out and logs a warning that names them.

**Continuous assessment:** Continuous grading returns the complete weighted component aggregate. Outer midterm/final weights and the final score are ignored in this calculation; explicit eligibility and hurdle requirements still apply. The components are the exam, assignment and forum scores weighted by `midterm_components`, with `missing_policy` deciding how empty components count. `midterm_weight` and `final_weight` keep their configured values (they must still sum to 1) and take effect again if `assessment_mode` is changed to `"mixed"`. A `"final"` hurdle still fails an enrollment whose final was offered and not sat. Earlier versions multiplied this aggregate by `midterm_weight`, so continuous grades (and, under absolute grading, outcomes) differ from them; the default `pass_threshold` and `distinction_threshold` were not re-derived for the continuous scale.

**Finals:** each course's final is kept per course and enters only that course's grade. A final that was expected but not sat is recorded as missing: `final_courses_expected` lists it and `final_scores_by_course` has no entry for it. Finals outside the simulated horizon are not expected. The model has no course credits.

**Midterm requirements:** a midterm requirement is checked only when a midterm rule is configured, that is `exam_eligibility_threshold`, or `dual_hurdle=True` with a `"midterm"` entry in `component_pass_thresholds`. Without one, an `"exam_only"` run grades an enrollment even if no midterm work exists, for example in a course with `midterm_week=0`. `"mixed"` and `"continuous"` grades always use the midterm components: with `missing_policy="redistribute"` and no component score there is no grade and the outcome is `Fail`. With one, the enrollment needs at least one score in a midterm component of positive weight. If there is none, an enrollment that is not withdrawn gets `Fail` under every `missing_policy` (a withdrawn one stays `Withdrawn`), even for a threshold of `0`: missing evidence is not a zero, so `grade_floor` cannot lift it over the threshold. A real score of `0.0` is evidence and is floor-adjusted as usual. A `"final"` hurdle likewise fails an enrollment whose final was offered and not sat.

`component_pass_thresholds` takes only the keys `"midterm"` and `"final"`. Hurdle and eligibility thresholds must be in [0, 1] and are compared with floor-adjusted scores (`grade_floor + (1 - grade_floor) * raw`). `GradingConfig` raises `ValueError` for another key or value. A threshold at or below `grade_floor` is met by every enrollment that has a score for that component; one without a score still fails.

### Course Outcomes

After each semester the engine grades every course a student enrolled in, on that course's own midterm, assignments, forum posts and final. `SimulationState.course_outcomes` holds one `CourseOutcome` per course id with `coursework`, `grade`, `outcome` and `reason`, and `course_outcomes.csv` has one row per student, course and semester. There is no pass or fail label for the student as a whole; see [Courses per student](#courses-per-student). These rules are design decisions, not empirical coefficients.

- **Same policy, one course:** weights, `assessment_mode`, `grade_floor`, thresholds, `exam_eligibility_threshold` and hurdles apply to each course separately. Stored scores and grades are raw values before `grade_floor`; the floor is applied when they are compared with a threshold.
- **Not offered or not done:** a component that the course does not offer (no forum, no assignment due or no midterm within the simulated weeks) is left out and its weight goes to the others, under every `missing_policy`. A component that was offered but has no score counts as 0 with `"zero"` and is left out with `"redistribute"`. A missed assignment counts as 0 whenever another one was submitted. The forum score is the mean of the posts written.
- **Final:** in the modes that need a final, a final that was offered and not sat gives `Fail` for that course. If the final lies outside the simulated weeks the course has no outcome (`None`, an empty cell) and enters no rate.
- **Withdrawal:** a student who withdraws gets `Withdrawn` in every course and no course grade.
- **Relative grading:** each course is a cohort of its own, made up of the enrollments that have a grade, including those that miss a hurdle. The cohort's own mean selects the cut-offs. A cohort with fewer than two grades or without spread is graded absolutely, and a warning names a course with fewer than 30 grades.

`reason` says why a course was not passed and is empty for a passed course. If several apply, the first in this order is stored:

| `reason` | Outcome | Meaning |
|----------|---------|---------|
| `withdrawn` | `Withdrawn` | The student left during the term |
| `final_not_offered` | none | The mode or a `"final"` hurdle needs a final and it lies outside the simulated weeks |
| `final_not_sat` | `Fail` | The mode needs a final and the student did not sit it |
| `no_coursework` | `Fail` | The mode needs coursework and no component is left to grade; this includes an empty `midterm_components` and, in `"mixed"` mode, a course that offers only a final |
| `not_eligible` | `Fail` | Coursework is missing or below `exam_eligibility_threshold`; no course grade |
| `hurdle_not_met` | `Fail` | A `component_pass_thresholds` requirement is missing or not reached |
| `below_pass_threshold` | `Fail` | The grade is below `pass_threshold`, or its t-score is below the pass cut-off in relative grading |

`simulation_summary["course_outcomes"]` reports the rates in `total` and `by_semester`. Their unit is the enrollment (student x course x semester), so a student counts once per course and semester, and the enrollments of one student are not independent observations. `enrollments` counts those with an outcome and is the denominator of the rates; `enrollments_without_outcome` counts the rest.

**Historical grading example.** In an earlier one-semester run with 200 students per seed, missed finals accounted for most failures. This example predates the active-shock rule. The table covers enrollments of students who completed the term.

| Seed | Enrollments | Final sat | Distinction or Pass | Fail | of which `final_not_sat` |
|---:|---:|---:|---:|---:|---:|
| 42 | 379 | 164 (43.3%) | 135 (35.6%) | 244 | 215 |
| 7 | 362 | 133 (36.7%) | 109 (30.1%) | 253 | 229 |
| 123 | 338 | 127 (37.6%) | 103 (30.5%) | 235 | 211 |
| Mean | 359.7 | 141.3 (39.2%) | 115.7 (32.1%) | 244.0 | 218.3 |

These are simulation results, not an estimate of real course pass rates, and nothing was calibrated to them.

### Courses per Student

A student has no pass or fail label. `outcomes.csv` reports four columns instead, over all semesters of the run:

| Column | Meaning |
|--------|---------|
| `courses_taken` | Enrollments with an outcome, including withdrawn ones; a course whose final lies outside the simulated weeks is not counted, so in a run that ends before the finals only withdrawn students have courses taken |
| `courses_passed` | Enrollments with `Pass` or `Distinction` |
| `courses_graded` | Enrollments with a course grade |
| `mean_course_grade` | Equally weighted mean of those grades, raw from 0 to 1 before `grade_floor`; empty when no course has a grade |

**Read `mean_course_grade` together with `courses_graded` and `courses_taken`.** A course whose final was not sat has no grade in the modes that need a final. It is left out of the mean and is not a zero, so the mean describes the courses that could be graded, not the whole load, and a student with one good course and three missed finals has a high mean. Comparing the means of students or groups therefore compares selected courses. Equal weighting is a design decision; the model has no course credits. To apply a pass rule of your own, for example a share of courses passed, compute it from these columns or from `course_outcomes.csv`.

`simulation_summary["student_courses"]` averages the columns over all students of the run, withdrawn students included, with the same weight for each student: `students`, `mean_courses_taken`, `mean_courses_passed`, `mean_courses_graded`, `students_without_grade` and `mean_course_grade`, which covers only the students who have a grade. The historical grading example above gives the following student averages.

| Seed | Mean courses taken | Mean courses passed | Mean courses graded | Students without a grade | Mean course grade of the others |
|---:|---:|---:|---:|---:|---:|
| 42 | 3.01 | 0.68 | 0.82 | 108 | 0.411 |
| 7 | 2.77 | 0.55 | 0.67 | 115 | 0.402 |
| 123 | 2.79 | 0.52 | 0.64 | 124 | 0.413 |
| Mean | 2.86 | 0.58 | 0.71 | 115.7 | 0.409 |

In Python, `student_course_totals()` in `synthed.simulation.statistics` returns the four values for the states of one student.

**Replaced fields.** Versions before 2.0 pooled the scores of all courses into one grade and one label per student. These names no longer exist:

| Before 2.0 | Now |
|------------|-----|
| `SimulationState.outcome` | `course_outcomes[course_id].outcome` |
| `SimulationState.semester_grade` | `course_outcomes[course_id].grade`; `mean_course_grade` per student |
| `SimulationState.final_score` | `final_scores_by_course` |
| `SimulationState.midterm_exam_scores`, `assignment_scores`, `forum_scores` | `course_records[course_id].midterm_score`, `.assignment_scores`, `.forum_scores` |
| `SimulationState.n_total_assignments`, `n_total_forums` | `course_records[course_id].assignments_due`, `len(course_records[course_id].forum_scores)` |
| `grading.assign_outcomes()`, `calculate_semester_grade()`, `aggregate_final_score()` | `course_grading.assign_course_outcomes()`; no aggregate over courses |
| `pass_rate`, `distinction_rate`, `fail_rate`, `withdrawn_rate`, `outcome_distribution` in `simulation_summary` | the same keys in `simulation_summary["course_outcomes"]["total"]`, per enrollment |

The new values are not conversions of the old ones: the unit changes from the student to the enrollment. Passing a removed state field as a starting override raises `ValueError`.

### Relative Grading (Curve-Based)

```python
# Relative grading (curve-based)
pipeline = SynthEdPipeline(config=PipelineConfig(
    grading_config=GradingConfig(grading_method="relative"),
    output_dir="./output", seed=42,
))
```

Relative mode turns raw grades into t-scores (mean 50 and SD 10, clipped to 0-100) within a cohort and compares them with cut-offs that depend on the class mean. The cohort is the graded enrollments of one course in one semester (see [Course outcomes](#course-outcomes)). The class mean is the mean floor-adjusted grade of the cohort times 100. The first row of `relative_cutoff_table` whose lower limit it reaches gives the t-scores for a pass and a distinction; all limits are inclusive:

| Class mean from | Pass: t-score from | Distinction: t-score from |
|---:|---:|---:|
| 80 | 37 | 57 |
| 70 | 39 | 59 |
| 62.5 | 41 | 61 |
| 57.5 | 43 | 63 |
| 52.5 | 45 | 65 |
| 47.5 | 47 | 67 |
| 42.5 | 49 | 69 |
| 0 | 51 | 71 |

- **Source:** the numbers are the limits for the letter grades CC and AA in the relative-grading rules of the [Ataturk University Open Education Faculty](https://ataaof.edu.tr/storage/legacy/file/bagil_degerlendirme_sistemi_uygulama_esaslari.pdf) (Table 1) and of [Yozgat Bozok University](https://bozok.edu.tr/Dosya/1f7fafa1-3.pdf) (Tables 1-2), which agree on these numbers. The lower class mean boundaries are inclusive in the first table and strict in the second. SynthEd uses inclusive limits.
- **Assumptions of this model:** CC stands for `Pass` and AA for `Distinction`, and the class mean is read on the floor-adjusted scale, so a higher `grade_floor` moves a cohort towards the upper rows; with the default floor of 0.45 the class mean is never below 45 and the last row is not used. The two T-score tables require at least 30 and 16 participants, respectively. SynthEd applies the table from two grades and logs a warning below 30.
- **Not taken over:** raw-score limits that override the curve in the sources. In the Yozgat Bozok rules a raw grade below 35 or a final below 50 fails, a raw grade above 86 gets AA, grades outside 35-86 do not enter the class statistics, and a class mean of 86 or more is graded absolutely. SynthEd therefore can pass weak work in a weak cohort. Use `dual_hurdle` and `component_pass_thresholds` for minimum scores.
- **Scales:** `pass_threshold` and `distinction_threshold` are floor-adjusted grades from 0 to 1 and do not decide relative results. They apply only when relative grading falls back to absolute grading, which happens with fewer than 2 graded enrollments or with zero or near-zero variance (std < 1e-9).
- **Own cut-offs:** pass rows of (class mean, pass, distinction) from the highest class mean down to 0. A single row uses the same cut-offs for every class: `GradingConfig(grading_method="relative", relative_cutoff_table=((0, 47, 67),))`. Versions before 2.0 compared t-score/100 with `pass_threshold` and `distinction_threshold`; `((0, 64, 73),)` reproduces their default.

Midterm and final requirements apply in the same way as in absolute mode, on floor-adjusted component scores, not on t-scores.

The historical 200-student example compares the share of completed enrollments with `Pass` or `Distinction` under three grading rules.

| Seed | Absolute | Relative, `((0, 64, 73),)` | Relative, default table |
|---:|---:|---:|---:|
| 42 | 135/379 (35.6%) | 14/379 (3.7%) | 133/379 (35.1%) |
| 7 | 109/362 (30.1%) | 10/362 (2.8%) | 111/362 (30.7%) |
| 123 | 103/338 (30.5%) | 9/338 (2.7%) | 102/338 (30.2%) |
| Mean | 32.1% | 3.0% | 32.0% |

The table was taken over as published and was not tuned to these results.

---

## 🎯 Dropout Targeting

Read the [calibration scope study](CALIBRATION_SCOPE.md) before choosing
a target. The OULAD withdrawal fraction spans whole presentations and
includes pre-start withdrawals. It does not measure 14-week retention.

Choose the desired **dropout range at the end of the run**.

```python
from synthed.pipeline import SynthEdPipeline
from synthed.pipeline_config import PipelineConfig

pipeline = SynthEdPipeline(config=PipelineConfig(
    target_dropout_range=(0.30, 0.45),
    n_semesters=2,
    seed=42,
))
report = pipeline.run(n_students=500)
print(report["dropout_targeting"]["target_achieved"])
```

The built-in curves cover 1–4 semesters of 14 weeks with default model settings.
Each horizon uses its own measurements; an unsupported horizon raises an error.
Changing the population distributions, environment, grading, engine or carry-over
settings makes the default curve a transfer estimate, flagged in the report.
`population_size_match` separately checks the measured N=500 cohort size; other
sizes are flagged with low coverage confidence because peer interactions can change.
Seed variation also affects observed results; targeting is not a guarantee.
At the lower end of the grid, the individual risk floor can leave dropout
unchanged over part of the interval between 0.010 and 0.025. The report flags
a unique interpolation in this interval with
`mapping_status=risk_floor_interpolation` and `confidence=low`. See
[what the calibration estimates](DROPOUT_TARGETING.md#what-the-calibration-estimates).

New runs target the share outside enrollment at the close of the requested
semester. A pending decision does not count until the registration is missed.
The last-week rule can change even a single term's outcome. Earlier files
without the switch use the remeasured permanent withdrawal curve. Both
curves use the [corrected distance scale](THEORY.md#scale-of-transactional-distance)
and the default [engagement rule at term start](#-multi-semester-simulation).
Use the original revision to replay an older cohort.

The following measurements use enrollment, N=500, training seeds 42–46
and independent seeds 142–146. Selected base rates are rounded for display.

| Duration | Mean dropout at base rate 0.46 | Base rate selected for 30–45% | Independent mean | Within range |
| --- | ---: | ---: | ---: | ---: |
| 1 semester (14 weeks) | 27.28% | 0.950 | 38.00% | 5/5 |
| 2 semesters (28 weeks) | 53.84% | 0.182641 | 36.08% | 5/5 |
| 4 semesters (56 weeks) | 62.64% | 0.061167 | 37.48% | 5/5 |

The one-term grid ends at 37.12%. The 37.5% midpoint clamps to the upper
base rate of 0.95 with `confidence=low` even though all five observations
landed in range. Both longer grids now span 30–45%. In the four-term
enrollment runs at the selected base rate, mean first-term dropout was
only 5.08%. The timing of departures has not been compared with real
data. With `model_enrollment=False`, the independent means were 38.80%,
37.12% and 37.96%.
See the [individual observations](DROPOUT_TARGETING.md#targeting-on-independent-seeds).
[#142](https://github.com/theaiagent/SynthEd/issues/142) remains open for
remeasurement after #253 and #255.

`dropout_targeting` reports the measured mean range (`observed_dropout_range`),
`mapping_status`, `clamped`, `reference_configuration_match`, actual dropout and
`target_achieved`. Outside-grid targets use the closest measured mean and a warning.
Multiple curve matches are reported; the lowest candidate base rate is selected.
The legacy `confidence` label describes mapping coverage, not a statistical
confidence level or the probability that a run will meet its target.

With enrollment modeling off, in multi-semester runs, `semester_summary` separates dropout among students who
entered each semester from cumulative dropout relative to the initial cohort.
The cumulative rate cannot decrease; the conditional semester rate can rise or fall.

In a multi-semester run, the `total` rates in `simulation_summary["course_outcomes"]`
cover the enrollments of every semester and `by_semester` separates them. Students who
withdrew enter only the semesters they started, so `withdrawn_rate` is a share of
enrollments and not the dropout rate. The reference `pass_rate` and `distinction_rate`
are compared with the `total` rates.

**Validation counts:** the number of assessed checks that pass does not establish
external validity or realistic multi-year retention.
With targeting enabled, the dropout check uses the requested range as its reference.

---

## 🔄 Multi-Semester Simulation

```python
pipeline = SynthEdPipeline(config=PipelineConfig(
    output_dir="./multi",
    seed=42,
    n_semesters=4,
))
report = pipeline.run(n_students=300)
```

**What carries over between semesters.** Continuing students and eligible
[returning students](#enrollment-history) can enter another term. When
`model_enrollment=False`, withdrawal is permanent. The following defaults
come from `SemesterCarryOverConfig`.

| Carries Over | Resets |
|-------------|--------|
| Academic integration | Theory-facing weekly engagement history |
| Social integration (70% of the difference from the student's initial value retained) | Memory/event log |
| Dropout phase (regressed by 1, minimum 0, reset to 0 on return) | Per-course missed-assignment streaks and their maximum |
| Calendar weeks elapsed for shared decline, including terms away | Engagement (from the carried persona, including on return) |
| Cost-benefit (+0.03, clipped to [0.01, 0.95]) | |
| Prior GPA (60% earned transcript GPA + 40% prior GPA) | |
| Network links (0.30 is subtracted from each strength; links below 0.01 are removed) | |
| Transcript GPA and raw mastery accumulators | |
| Coping factor (70% retained) | |
| Exhaustion (reduced 60%) | |
| CoI social/cognitive/teaching presence (60%/70%/80% of the distance from a new student's value is kept) | |
| Exhaustion recovery capacity (unchanged) | |

A submission resets only its own course. The longest streak can trigger
phase changes between deadlines. Engagement and competence incur a streak
charge only with a new miss. Without graded work, competence and academic
integration lose their no-grade amounts only if an active course had an
assignment, midterm or final due. These [modeling assumptions](THEORY.md#missed-work)
have no compatibility switch. A starting `missed_assignments_streak` override
is replaced at the first assignment by the maximum of the observed course counts.

The break adjustments, limits and retention fractions are modeling assumptions.
The saved field `social_integration_decay` now retains a share of the difference
from the student's **first-term** social integration. It previously multiplied
the value itself. Each break, including each full term away, applies
`initial + share × (current − initial)` before clipping. A share of 0
restores the initial value and 1 carries the current value through, subject
to the bounds. This rule has no empirical source. `coping_retention` still
retains a share of the value itself, `exhaustion_recovery` gives the share
removed and `network_link_decay` is an absolute subtraction. See
[Semester breaks](THEORY.md#semester-breaks).

`SemesterCarryOverConfig` validates the break settings when constructed, including when loaded from a saved configuration. An invalid value raises `ValueError` naming the field. The limits below follow the units of the state variables.

| Settings | Accepted values |
|---|---|
| `engagement_recovery` | `None` (default, JSON `null`) or a finite number in [0, 1] |
| `engagement_recovery_cap` | Finite number in [0, 1]. Any value other than the default 0.80 requires numeric `engagement_recovery` |
| `cost_benefit_recovery`, `network_link_decay` | Finite numbers in [0, 1] for the absolute adjustments |
| `social_integration_decay`, `exhaustion_recovery`, `prior_gpa_blend_alpha`, `coping_retention` | Finite fractions in [0, 1] |
| `coi_social_retention`, `coi_cognitive_retention`, `coi_teaching_retention` | Finite fractions in [0, 1] |
| `dropout_phase_regression` | Nonnegative integer steps. Zero keeps the phase and larger counts stop at phase zero |

Both endpoints are allowed. Boolean values are rejected. Use an integer such as `1` for a step count. A floating-point count such as `1.0` is rejected.

A Community of Inquiry presence does not fall toward zero over a break. It moves
back toward the value a new student starts with (0.3 social, 0.4 cognitive and the
institution's `teaching_presence_baseline`, 0.5 by default):
`start + retention × (value − start)`, with `coi_social_retention`,
`coi_cognitive_retention` and `coi_teaching_retention` (0.60, 0.70, 0.80). The three
shares are model choices without an empirical source. A returning student who ended
a semester at the starting values therefore begins the next one there, like a new
student, instead of below them.

The default break subtracts 0.30 from every peer link. A link needs strength
of at least 0.31 before the break to retain the minimum 0.01. In the
[first-break measurements](THEORY.md#semester-breaks) all links disappeared.
Stronger links can survive. The three presence settings above work independently
of link strength.

The default `prior_gpa_blend_alpha` of 0.60 gives the transcript GPA 60%
weight at each break once a student has a graded item. This raised prior GPA
for most continuing students and narrowed its spread in the measured runs.
Set the weight to zero to keep the original prior GPA rounded to two decimal
places and isolate subsequent raw scores from the grade floor. The transcript
still uses the floor.

The SDT needs are initialized again from the carried-over persona, and the current
motivation type is classified from them, as described under
[Output Files](#-output-files). Both are updated every week. The persona's `base_engagement_probability` is recomputed
from its updated attributes. By default, every term starts at that probability,
including the first term after an absence. This is a modeling assumption
without a numerical source. Omitting `engagement_recovery` or using JSON
`null` selects this behavior. A numeric value keeps the previous engagement
and adds the specified amount at each break, including each full term away.
The gain stops at the cap without lowering higher values. The lower bound
is 0.01. Zero gives no gain. Explicit `0.05` keeps the earlier rule.
For a targeted replay, the revision also matters because the lookup changed.

`base_dropout_risk` keeps its value at entry. It scales the weekly phase
4 → 5 decision and, for students who finish in phase 4 with enrollment
enabled, gives the probability of missing the next registration.

Validation concatenates observed engagement histories across terms separately and
uses the full simulation horizon for global dropout weeks. Theory state continues
to use semester-local histories.

When you call `MultiSemesterRunner` directly, each `SemesterResult.network` is an
independent snapshot of the peer network at the end of that semester, taken before
the break decay. The simulation continues on one live network, which is returned as
`MultiSemesterResult.final_network`. Later semesters, and changes you make to the
final network or to a snapshot, do not alter the other snapshots. Use
`SocialNetwork.snapshot()` to take such a copy yourself.

### Enrollment history

New engine, pipeline, CLI and dashboard runs use `model_enrollment=True`.
The packaged `configs/default.json` explicitly enables it. Existing JSON
files without this switch preserve the previous behavior, CSV columns
and file list. For explicit legacy behavior set `model_enrollment=False`
in Python, set the [CLI profile](#custom-institution-profile-json) switch
to `false` or turn it off under **Pipeline Controls** on the dashboard.

```python
from synthed.pipeline import SynthEdPipeline
from synthed.pipeline_config import PipelineConfig
from synthed.simulation.enrollment import EnrollmentConfig

config = PipelineConfig(
    model_enrollment=True, n_semesters=4, seed=42, output_dir="./enrollment",
    enrollment_config=EnrollmentConfig(return_threshold=0.40, removal_after=4),
)
restored = PipelineConfig.from_dict(config.to_dict())
report = SynthEdPipeline(config=restored).run(n_students=1000)
terms = report["semester_summary"]
```

The dashboard saves and loads the switch, both policy values, semester count
and seed. Importing an older file without the switch turns enrollment
modeling off and restores any missing policy settings to their defaults. The dashboard accepts one to eight terms and restores
[other supported controls](#dashboard-configuration-files). For direct inspection of a simulation,
use the engine and semester runner.

```python
from synthed.pipeline import SynthEdPipeline
from synthed.pipeline_config import PipelineConfig
from synthed.simulation.engine import SimulationEngine
from synthed.simulation.enrollment import EnrollmentConfig
from synthed.simulation.semester import MultiSemesterRunner

setup = SynthEdPipeline(config=PipelineConfig(seed=42, output_dir=None))
students = setup.factory.generate_population(n=1000)
engine = SimulationEngine(
    setup.environment, seed=42, model_enrollment=True,
    unavoidable_withdrawal_rate=setup.persona_config.unavoidable_withdrawal_rate,
)
policy = EnrollmentConfig(return_threshold=0.40, removal_after=4)
result = MultiSemesterRunner(engine, n_semesters=4, enrollment_config=policy).run(students)
history = [term.enrollment[students[0].id] for term in result.semester_results]
current = result.semester_results[-1].enrollment
currently_out = sum(r.status != "enrolled" for r in current.values())
ever_out = sum(r.ever_left for r in current.values())
returned_this_term = sum(r.returned for r in current.values())
```

Each `term.enrollment` covers the original cohort, even in an empty term.
Each record has one `status`. A `pending_nonrenewal` flag alone does not
count as a departure.

| Status | Meaning at term close |
| --- | --- |
| `enrolled` | Completed this term. A pending decision takes effect only at the next registration. |
| `not_registered` | Missed registration. No courses, interactions or grades are created for the gap. |
| `withdrawn` | Left during the term or remains permanently withdrawn. The event term retains its reason and week. |
| `removed` | Reached the consecutive missed-registration limit. No re-entry after removal is modeled. |

Use `term.states` for the students who entered that term. `result.final_states`
holds each student's **last attended term**, which may precede the current one.
For one term use a fresh engine and read `states[student.id].enrollment` from
`records, states, network = engine.run(students)`. With the option off, ordinary
states are unchanged and `term.enrollment` is `None`.

Students who finish in phase 4 receive ordinary grades. Each misses the next
registration with probability `base_dropout_risk`, a modeling assumption
without an empirical source. A student who registers continues through the
ordinary break. A behavioral transition to phase 5 in the final calendar week
keeps the grades and always schedules nonrenewal. In either case a pending
decision can appear even in a single-term history. It counts as dropout only
when registration is actually missed. No setting restores the previous
registration or social integration rule. An earlier behavioral
withdrawal or any unavoidable withdrawal still gives `Withdrawn` in every
course. A partial run stops before registration decisions. The engine rejects
weeks beyond its calendar and the runner requires complete terms.

Both values in `EnrollmentConfig` are configurable assumptions. The threshold
must be finite and in [0, 1]. The removal limit must be a positive integer.
In a saved file, supplying these settings alone does not enable enrollment.

The first missed registration starts the gap. After each **completed** term
away, the runner applies one ordinary recovery step. It checks for return
**before** counting another missed registration. A cost-benefit value of
exactly 0.40 does not clear the default threshold. After three consecutive
misses, a qualifying student returns with `consecutive_misses=0`. Otherwise
the fourth miss produces `removed` immediately. A limit of one makes the
first miss terminal.

`returned` records an event in the term of return only. A student who
returns and withdraws again that term has both `returned=True` and
`status="withdrawn"`. Once true, `ever_left` stays true. Use the original
cohort size as the denominator for both current and ever-away shares.
The [return comparison](THEORY.md#return-rule-comparison) gives observed
timing, repeat departures and the limits of the reference data.

**Reading the files.** With enrollment modeling enabled, `outcomes.csv`
adds `enrollment_status` and `ever_left`. The existing `has_dropped_out`
is 1 exactly when the student is outside enrollment at the final observation.
`courses_active_count` is then zero. Academic fields describe the last
attended term. Enrollment status, a course outcome and a behavioral phase
are separate observations.

`enrollment_history.csv` has one row per student per semester, including
semesters without attendance. Join it on `student_id` within a run.
`display_id` identifies the initial position across seeded runs.

| Fields | Interpretation |
| --- | --- |
| `semester`, `enrollment_status` | Semester number starting at 1 and status at its close |
| `returned`, `ever_left` | Return in this semester and any departure through this semester, each coded 0 or 1 |
| `consecutive_misses`, `pending_nonrenewal` | Current streak of missed registrations and a 0/1 flag for a decision awaiting the next registration |
| `departure_reason`, `departure_semester` | Event and its semester, both empty without a new event. Reasons are `behavioral_withdrawal`, a recorded life event, `nonrenewal` on the first missed registration after enrollment, or `removal` at the limit. |

A gap after a life event keeps the original reason in its event row. With
a limit of one, the first missed registration records removal. No gap
adds course, grade or interaction rows. `weekly_engagement.csv` uses
calendar weeks across terms and leaves missed weeks blank. If a later run
with the option off reuses the directory, it warns about the older history
file and leaves it untouched. Use the current report's `exported_files` list.

**Reconciling the counts.** Group history by semester. The four status counts
add up to the original cohort size. The sum of the three statuses other than
`enrolled` gives `dropouts`. Sum the two event and history flags separately
to get `returned` and `ever_left`. Divide current dropout and ever-left
counts by the initial cohort size for `dropout_rate` and `ever_left_rate`.
Only the former can decrease. The report and dashboard show these results
for every term, including a one-term run. `semester_summary` also records
`entrants`, the number who began the term. `simulation_summary` repeats
the final row, with `dropout_count` equal to `dropouts`. Final engagement
covers students currently enrolled with observations. GPA still covers
everyone with graded evidence. Network dropout overlap uses current status.
`unavoidable_withdrawal_count` and its reason breakdown describe last attended
states. Count life-event rows in the history for all such events, including
those preceding a return.

**Validation scope.** The checks keep their references, thresholds and
tolerances. The report flags affected groups in `details` and
`enrollment_scope`. The default single-term reference does not establish
a target for this definition or for a longer horizon.

| Check | Population or interpretation with enrollment enabled |
| --- | --- |
| `dropout_rate` | Currently outside enrollment divided by the entire cohort |
| `tinto_conscientiousness_dropout`, `bean_metzner_financial_stress_dropout`, `gpa_dropout_correlation` | Complete pairs use current dropout. The GPA check requires an observed GPA. |
| `engagement_trajectory_divergence` | Last observed engagement in nonempty histories grouped by current enrollment |
| `dropout_negative_trend_rate` | Assessable histories of current non-enrollees, using observed weeks only |
| `dropout_early_attrition` | Current non-enrollees with an observed withdrawal week. The result states the coverage. No week is inferred for a missed registration or removal. |
| `baulke_phase_distribution` | Unchanged last observed phase across the cohort. A student with a pending phase 5 decision can still be enrolled. The dropout reference does not measure phase 5. |

Course pass and distinction checks continue to count actual course registrations.
A single-term roster returned directly by the engine carries the observation
period. For multi-term exports pass `semester_states`, `enrollment_history`
in term order and `weeks_per_semester`. Direct summary calls on
`result.final_states` need the final `enrollment` snapshot. The in-memory
`course_outcome_summary()` only needs the attended states. OULAD supports
one semester and rejects longer runs before writing. Targeting, benchmark
profiles and calibration now support enrollment. With targeting, the
dropout check uses the requested interval. This does not establish the
validity of that interval for an actual institution.

---

## 🏛️ Benchmark Profiles

Pre-defined institutional contexts with CLI support:

```bash
python run_pipeline.py --benchmark                                     # Default profile + report
python run_pipeline.py --benchmark --benchmark-profile default         # Single profile
```

```python
from synthed.pipeline import SynthEdPipeline

pipeline = SynthEdPipeline.from_profile("default")
report = pipeline.run(n_students=500)

# Generate comparison report
from synthed.benchmarks.generator import BenchmarkGenerator
gen = BenchmarkGenerator()
md = gen.generate_report(output_dir="./benchmarks")  # writes benchmark_report.md + benchmark_results.json
```

| Profile | Scenario | Expected Dropout |
|---------|----------|-----------------|
| `default` | Large-scale, diverse student population | 20-45% |

The default profile uses seed 3. `python run_pipeline.py --benchmark --seed 0` or `BenchmarkGenerator(seed=0)` overrides the seed for that invocation. The report and `benchmark_results.json` record the effective value. If you reserved several cohorts with `--benchmark-seeds` in calibration, run the benchmark separately with each seed and a different output directory.

With 1,000 students and seed 3, the default benchmark's dropout rate fell from 34.9% to 30.1% when the final decision began using active shocks. Enabling enrollment reduced it to 26.5%. Drawing all three trait magnitudes changed the cohort and moved the result to [31.2%](RATE_CHANGES.md#benchmark). Correcting the distance scale raised it to 41.3%. The missed-work rules reduced it to 34.7% on `958e65f`. The [shared decline comparison](measurements/README.md#shared-engagement-decline) reproduced 34.7% because the benchmark covers one term. All these results fall within the unchanged 20–45% range. This comparison alone cannot establish whether the new behavior is more realistic.

Both entry points apply the profile's persona, environment, reference, institutional and grading settings. `SynthEdPipeline.from_profile()` enables dropout targeting to the profile's expected range. `BenchmarkGenerator` (including CLI `--benchmark`) uses the profile's seed by default and its population size without targeting. The expected range is only a check on the observed result. Before the [benchmark profile fix](https://github.com/theaiagent/SynthEd/pull/154), benchmark runs used pipeline defaults for institutional and grading settings. Those results describe the earlier configuration. Profile coefficients and expected ranges are unchanged. Applying the full configuration can change dropout, GPA, engagement and validation results.

---

## 🔬 Calibration Pipeline

SynthEd's **standard calibration** (`run_calibration.py`) runs two stages: Sobol global sensitivity analysis followed by NSGA-II multi-objective optimization. The script does *not* chain through `TraitCalibrator` or `validate_against_oulad` — those are standalone utilities you can invoke independently when their narrower scope fits the task. Sampling uncertainty, budget choices and their evidential limits are documented in [`CALIBRATION_METHODOLOGY.md`](CALIBRATION_METHODOLOGY.md).

### Standard Pipeline

#### 1. Sobol Global Sensitivity Analysis

The default screen estimates the sensitivity of expected outcomes across simulator seeds 42, 7 and 123. Every seed uses the same design. The search uses signed, unrounded dropout total effects (ST). Display precision cannot change the order. A negative estimate reflects sampling uncertainty and does not imply a negative variance share.

```python
from synthed.analysis.sobol_sensitivity import SobolAnalyzer

analyzer = SobolAnalyzer(n_students=500, seeds=(42, 7, 123))
results = analyzer.run(n_samples=512)

dropout_result = next(r for r in results if r.metric == "dropout_rate")
rankings = analyzer.rank(dropout_result)  # Keep all candidates for later filtering.
for r in rankings[:20]:
    print(f"{r.rank:2d}. {r.parameter:<40s} ST={r.st:.4f} [{r.st_low:.4f}, {r.st_high:.4f}]")
```

To vary other parameters, pass a non-empty selection as `parameters`. Only `parameters=None` (the default) selects the full default space; an empty tuple or list raises `ValueError` before anything is sampled. `TraitCalibrator` follows the same rule.

`run()` takes a positive integer `n_samples` or your own `sample_matrix`. The matrix needs one column per parameter in the order of `analyzer.parameters`, and `n * (D + 2)` rows for `D` parameters. The rows must be a Saltelli design in the order that `analyzer.generate_samples()` gives; this is not checked, and other rows give meaningless indices. The whole matrix is checked before the first simulation: another shape, a cell that is not a finite number, or theory limits that are out of order raise `ValueError`.

Pass `seeds=(...)` or `--seeds 42 7 123` to change the ordered set of distinct nonnegative integers. Cross estimation requires at least two seeds. A single entry, `seed=42` or `--seed 42` requests the original single-seed estimator. The log warns that this estimate contains seed noise and the result sets `contains_seed_noise=True`. Choose either the singular or plural argument. The first seed controls bootstrap resampling and the default design. By default it also seeds the quick optimizer, which requires an unsigned 32-bit integer. An explicit `sample_seed` or `--sample-seed` changes only the design. Zero is valid. A supplied matrix records `sample_seed=None`.

Each `SobolResult` records `seeds`, the first `seed` and the effective `sample_seed`. For each parameter, a ranking row reports the following values.

| Field | Interpretation |
|---|---|
| `st` | Total effect used for selection. With multiple seeds, paired changes in the output are multiplied across distinct seeds. |
| `st_by_seed` | Original single-seed indices in simulator seed order. |
| `st_seed_mean` | Index computed from the mean output at each design row. |
| `st_mean_of_indices` | Arithmetic mean of the individual indices. |
| `st_low`, `st_high`, `interval_includes_zero` | Conditional 95% limits and an inclusive check against zero. |

The multi-seed calculation removes the within-seed noise term in expectation. Finite-seed variability remains. Each interval is conditional on the observed design and seeds. The 10,000 paired bootstrap replicates keep each block of rows together across seeds. The endpoints may be asymmetric. Use the actual limits to assess overlap with zero. In single-seed mode the original symmetric interval applies.

**Repeating one design does not establish ranking reliability.** Compare the order and membership of the top parameters across several design seeds. If a bootstrap resample has constant base outputs, increase the number of base samples or students. See [calibration methodology](CALIBRATION_METHODOLOGY.md#cli-seeds-and-failure-behavior).

**Optional screening at the optimizer profile.** Use
`python run_calibration.py --profile default --screen-at-optimizer-profile`
for a single named profile. Add `--quick` for the smaller budget. These
commands include the optimization stage. To run only the screen, construct
`SobolAnalyzer(optimizer_profile="default", seeds=(42, 7, 123))` and use
`run()` as above. The analyzer and each result identify `optimizer_profile`.
The CLI adds `sobol.optimizer_profile` to the saved ranking when enabled.

This design holds the profile's population and institutional inputs fixed.
It follows the optimizer's runner defaults for the environment and unsampled
grading settings. See the [grading distinction and measured examples](CALIBRATION_METHODOLOGY.md#screening-at-the-optimizer-profile).
The helper `optimizer_screen_parameters()` in
`synthed.analysis.sobol_sensitivity` returns the 53 eligible built-in
parameters in order. An explicit subset must keep the built-in names
and bounds. Descriptions can differ.
Fixed coordinates, altered bounds, an empty selection and supplied matrix
values outside the selected bounds raise errors before simulation.
Generate a new design when changing modes. The 66-column design does
not fit this screen.

#### Optional phase ordering

The full optimizer profile includes overlapping phase ranges. Combining
that entire box with strict ordering raises a domain error before sampling.
For a strict profile study, select a compatible subset of the optimizer
parameters. The remaining thresholds stay at their defaults. No generated
row is dropped or reordered.

Use `strict_phase_order=True` to require descending raw engagement
thresholds in a custom sensitivity design. This is an optional modeling
assumption. In decreasing order the gates are soft non-fit (0.45),
hard non-fit (0.40), 1→2 (0.36), 2→3 (0.32) and 3→4 (0.25) at defaults.
The check precedes institutional scaling. It excludes recovery criteria
and the probabilistic 4→5 decision, where low engagement is only one of
several triggers.

```python
from synthed.analysis.parameter_constraints import validate_parameter_domain
from synthed.analysis.sobol_sensitivity import SobolAnalyzer, SobolParameter

# Illustrative ranges, chosen only to demonstrate strict separation.
box = (
    SobolParameter("baulke._NONFIT_ENG_THRESHOLD", 0.38, 0.43, "Hard non-fit"),
    SobolParameter("baulke._PHASE_2_TO_3_ENG", 0.29, 0.34, "Deliberation"),
)
validate_parameter_domain(box, strict_phase_order=True)
analyzer = SobolAnalyzer(parameters=box, strict_phase_order=True)
```

The analyzer performs this check itself before building the design. The
standalone call is useful for other workflows. An omitted threshold stays
at its class default. For every neighboring pair, even the largest value of
the lower gate must be below the smallest value of the higher gate.
Touching or overlapping ranges raise `ValueError` with both names and
limits. Supplied matrices are checked for phase order before the first
simulation. No sample is filtered, reordered or redrawn.

The built-in ranges and the default `auto_bounds()` ranges overlap.
Calling `SobolAnalyzer(strict_phase_order=True)` without a custom box or
`auto_bounds(strict_phase_order=True)` at its default margin raises an
error. Choose and document a new design explicitly. The option never
narrows phase ranges. A strict design changes the population of parameter
combinations studied. It can keep the soft gate meaningful, at the cost of
excluding some independent combinations. The standard calibration command,
parameter selection and default Sobol design remain unchanged.

#### 2. NSGA-II Multi-Objective Calibration

NSGA-II explores dropout and GPA errors jointly. The [knee-point rule](CALIBRATION_METHODOLOGY.md#strengthening-re-evaluation-and-replication) selects the non-dominated solution with the largest signed distance toward the ideal corner after scaling both errors. Ties favor lower dropout error, then input order. Full CLI runs recompute the front and knee after averaging across seeds.

```python
from synthed.analysis.nsga2_calibrator import NSGAIICalibrator

calibrator = NSGAIICalibrator(n_students=500, seed=42, n_workers=1)
gpa_parameters = frozenset({
    "grading.grade_floor",
    "engine._ASSIGN_GPA_WEIGHT",
    "engine._EXAM_GPA_WEIGHT",
})
result = calibrator.run(
    "default", pop_size=200, n_trials=62_000, sobol_rankings=rankings,
    sobol_top_n=20, force_include=gpa_parameters, training_seeds=(42, 7, 123),
)
print(f"Pareto front: {len(result.pareto_front)} solutions")
print(f"Knee-point dropout error: {result.knee_point.dropout_error:.4f}")
```

This example reuses the full `rankings` from the Sobol example. Like the CLI, it excludes fixed `config.*` and `inst.*` candidates, reserves three places for parameters that affect mean GPA and fills the remaining 17 from the ranking. The CLI no longer reserves a place for `grading.pass_threshold` because it changes only outcome labels and affects neither objective nor any constraint. Truncating the rankings before filtering can leave fewer than 20 parameters.

This API example runs one optimizer seed. The CLI also performs Pareto re-evaluation and final validation. For a parallel API run, place the entire analysis entry point under `if __name__ == "__main__":` before increasing `n_workers`. This guard is required wherever worker processes import the main module, including Windows, macOS and Linux with Python 3.14's default `forkserver` start method. Without the guard the workers stop with `RuntimeError`. The CLI already supplies this guard.

`NSGAIICalibrator.run()` and the helpers `select_nsga2_parameters()` and `select_top_parameters()` look up ranked names in `SOBOL_PARAMETER_SPACE`. A ranked name outside that space is dropped without a message, and the optimizer uses the built-in bounds, not the bounds that were screened. `NSGAIICalibrator.run()` raises `NSGAIICalibrationError` if no parameter is left.

The standard invocation reserves the combined Sobol and optimizer seeds (42, 7, 123, 2024) for training. It re-evaluates candidates on 0, 1, 2 and validates the selected knee on 4, 5, 6, 8, 9, 10, 11, 12, 13, 14. Seed 3 is reserved for the benchmark. Quick mode skips re-evaluation and can use 0, 1, 2 for validation. The CLI saves these lists in `seed_plan` in the individual and combined result files.

Use `--seeds` for screening, `--optimizer-seeds` for search, `--reevaluation-seeds` for selection, `--validation-seeds` for final validation and `--benchmark-seeds` to reserve separate benchmark cohorts. Each takes one or more distinct nonnegative integers. Screening and search may share seeds within training. A collision across stages stops the run and names the seed. Training on 3 with the default benchmark is an error. **Fix the same explicit validation list when comparing different training seeds.** Automatic selection takes the first unused numbers and can change the evaluation cohort. See [seed allocation](CALIBRATION_METHODOLOGY.md#4-cross-seed-validation).

Run the default workflow with eight workers.

```bash
python run_calibration.py --workers 8
```

Compare `python run_calibration.py --quick` with `python run_calibration.py --quick --sample-seed 0` to change the design only. Copy the first output before the second run because the filenames use the optimizer seed. In each summary look under `sobol.dropout_ranking` for rows with both `selected` and `interval_includes_zero` set to true. Such parameters retain their places. The combined file keeps the optimizer seed in the top-level `seed` field.

When `NSGAIICalibrator.run()` receives no rankings, its internal screen uses the same default simulation seeds. Pass `sobol_seeds=(...)` to configure this screen separately from the optimizer or provide precomputed `sobol_rankings`. For precomputed rankings, pass `training_seeds` covering screening and every optimizer seed as in the example. Otherwise the screening history is unknown and later checks warn that separation is unverified. A selected solution's `calibration_seeds` includes re-evaluation alongside training when the complete history is known. The returned `sobol_zero_interval_parameters` lists selected names with intervals that include zero.

With one or more workers, NSGA-II records a simulation exception as a failed trial and continues the search without retrying that trial. See [failure behavior](CALIBRATION_METHODOLOGY.md#cli-seeds-and-failure-behavior) for limits on recovery from worker failures.

For parallel Sobol screening, an isolated retry can overlap a timed-out
attempt. The original worker can still consume memory and CPU and delay
interpreter exit. Do not size the machine on the assumption that only one
extra worker can run. See the [worker measurements](RUNTIME_LIMITS.md#worker-lifecycle)
and [open cleanup bug](https://github.com/theaiagent/SynthEd/issues/328).

This is a substantial computation: 512 Sobol base samples across 66 parameters and three seeds give 104,448 simulations, followed by 62,000 trials per optimizer seed. The [budget estimates](CALIBRATION_METHODOLOGY.md#computational-budget) extrapolate from 100 students, 64 base rows and 10 workers. Full-size times are estimates. `--quick` reduces the Sobol/optimization budget but still runs validation; runtime depends on hardware. Running it from current `main` does not reproduce an older release unless the model revision, dependencies and inputs also match.

### Optional Helpers

These utilities are **not** invoked by `run_calibration.py`. Use them standalone when their narrower objective matches your task.

#### TraitCalibrator — single-objective Bayesian optimization

Weighted composite loss (default: 40% dropout + 40% GPA + 20% engagement) minimized by Optuna TPE. Use this when you want a quick single-solution fit and do not need the Pareto-front trade-off view.

```python
from synthed.analysis.trait_calibrator import TraitCalibrator, select_top_parameters
from synthed.analysis.oulad_targets import extract_targets
from synthed.analysis.oulad_validator import CALIBRATION_MODULES

# Reads studentInfo.csv, assessments.csv, studentAssessment.csv and studentVle.csv
targets = extract_targets("oulad/", modules=CALIBRATION_MODULES)
top_params = select_top_parameters(rankings, top_n=15)

calibrator = TraitCalibrator(targets=targets, n_students=200, parameters=top_params)
result = calibrator.run(n_trials=100)

print(f"Dropout: {result.target_dropout:.1%} -> {result.achieved_dropout:.1%}")
print(f"GPA: {result.target_gpa:.3f} -> {result.achieved_gpa:.3f}")
```

`run(study=...)` accepts a fresh Optuna study or resumes an earlier `run()`. The study must minimize a single value. Completed trials must contain the same parameters, use float distributions on the same linear or log scales and have a finite value for each recorded result.

Keep the loss targets and weights, parameter bounds and steps, simulation seed, number of students and SynthEd version the same. The first call saves these settings on the study. A change raises `ValueError` before any new trial or even a read of the best result with `n_trials=0`. Start a fresh study if an earlier version already ran trials without recording these settings. You can change the trial budget and timeout when resuming. The version is the installed package version (`synthed.__version__`). An editable install keeps the version of its last installation, so reinstall it or start a fresh study after you change the source.

#### validate_against_oulad — reference comparison

Pass the full `CalibrationResult` to compare its best parameters against the selected OULAD modules. The report takes `calibration_modules` from the modules actually present in the fitted targets after filtering. The calibrator records module names and the simulation seed in the study settings and on each completed trial. An imported trial with missing or different provenance cannot inherit the destination study's labels. Resuming with a different set, even with identical scalar targets, or without this setting requires a fresh study.

Three scalar checks are made; no distributions are compared:

| Check | Simulated quantity | Tolerance |
|-------|--------------------|-----------|
| `dropout_rate` | dropout rate | absolute difference of at most 0.10 |
| `gpa_mean` | mean final GPA | relative error of at most 20% |
| `engagement_cv` | SD of final engagement over its mean, retained students | relative error of at most 30% |

Both endpoints pass for each seed and the aggregate. The comparison uses exact ratios of the decimal inputs before rounding for display. The three tolerances are assumptions of this package without an empirical source; with them a simulated mean GPA between about 2.43 and 3.63 passes against a reference of 3.03. Each check has `error`, the signed difference between the simulated and the OULAD value, and `relative_error`, which is |error| / |OULAD value| for every check. `dropout_rate` is still judged on the absolute difference; where the OULAD dropout rate is 0 its `relative_error` is `None`. An OULAD mean GPA or engagement CV of 0 (for example a selection with one enrollment, which has no spread) raises `ValueError` before the simulation runs, because no relative error exists. The grade is A for three passed checks, B for two and D for one or none; C needs a pass rate between 40% and 60%, which three checks cannot give.

Earlier versions had a fourth check, `score_mean_approx`. It was the simulated mean GPA times 25 against the OULAD mean score, which is the `gpa_mean` comparison on another scale, so GPA was counted twice. Its tolerance was 15%, stricter than the 20% of `gpa_mean`: a mean GPA between 15% and 20% from the reference failed that check and now passes the one GPA check that is left. For `dropout_rate`, `relative_error` held the absolute difference.

**Change in defaults.** The old default call repeated the winning simulation at seed 42. Validation now takes the first three nonnegative seeds outside the recorded calibration set. For a fit at 42 this gives 0, 1 and 2. Each run uses 200 students by default. The grade can change. The same three checks and tolerances apply to the unrounded arithmetic means across seeds, including the mean of the individual engagement CVs. `report.seed_results` retains each seed and its comparisons. Displayed values are rounded to four decimal places after the decisions. An undefined or non-finite required metric stops the entire comparison.

The calibration CLI never runs an OULAD comparison automatically. Its final check uses the benchmark profile's objectives. Passing only a knee's `params` to OULAD loses the fixed profile configuration and seed history. The OULAD dictionary interface applies overrides to its own defaults. It does not reconstruct an NSGA-II profile.

For an independently prepared dictionary with the full default selection history, pass `calibration_seeds=(42, 7, 123, 2024, 0, 1, 2)` and `reserved_seeds=(3,)`. Default OULAD runs then use 4, 5, 6. For custom cohorts, use the selected solution's `calibration_seeds` and reserve its `benchmark_seeds`. If the training history is incomplete, leave `calibration_seeds` unset and put every known training, selection and benchmark seed in `reserved_seeds`. This excludes those cohorts while retaining the warning and `unverified` status.

To request specific runs, use `validation_seeds=(7, 123, 456)` or the existing `seed=7` for one run. Supply only one of these arguments. Each seed must be a distinct nonnegative integer.

| `seed_independence` | Meaning |
|---|---|
| `verified` | Validation seeds and known calibration seeds are disjoint. This checks seed reuse only. |
| `unverified` | A plain parameter dictionary without `calibration_seeds` triggers a warning. Default validation excludes 42. An explicit `seed=42` is allowed because reuse is uncertain. |
| `overlap` | A known collision raises `SeedOverlapError` naming the repeated seeds before simulation. The exception carries this status and no grade is issued. |

For a saved parameter dictionary, pass `calibration_seeds=(42,)` if the original fit used 42. Without module provenance, `report.calibration_modules` is `None` and `report.calibration_modules_label` displays `unknown`. The conventional module split is never used to infer the fit.

**Selection and split limitation:** `extract_targets(oulad_dir, modules=..., presentations=...)` selects `studentInfo` rows by module and, optionally, by presentation, and reads scores and clicks only for those (module, presentation, student) enrollments. `None` selects every value of a dimension, an empty set selects nothing, and both filters must match. Scores carry no module of their own, so their ownership is resolved through `assessments.csv`. One enrollment is one observation: the mean of its numeric scores, and its mean clicks over the days it has rows for, without filling other days with zero. An enrollment with many assessments therefore weighs the same as one with few, and an enrollment without scores or clicks is left out of that distribution only. Score and GPA targets therefore describe assessed enrollments, a group that can withdraw less often than the whole selection, while the dropout rate uses every selected enrollment. `n_students` and the dropout, disability and gender denominators count enrollments; it is not the size of the score or engagement sample. An empty selection, or a selection without numeric scores or without VLE rows, raises `ValueError`. `validate_against_oulad` applies the same rules through `validation_modules` and `validation_presentations`; use `CALIBRATION_MODULES` and `VALIDATION_MODULES` from `synthed.analysis.oulad_validator` consistently. A module or presentation split separates records, not people: the same learner can appear on both sides, so a claim about unseen students also needs disjoint student IDs. Targets differ from those computed by earlier versions and are not comparable with earlier calibrations. The stored reference `gpa_mean` 3.03 and `gpa_std` 0.75 (`ReferenceStatistics`) were derived from assessment rows of all modules, not from enrollment means, and are not recomputed here. The following example performs a reference comparison on the supplied directory and does not establish independence.

```python
from synthed.analysis.oulad_validator import validate_against_oulad

report = validate_against_oulad(calibrated_params=result, oulad_dir="oulad/")
print(report.calibration_modules_label, report.validation_seeds, report.seed_independence)
for run in report.seed_results:
    print(run.seed, {m.name: m.synthed_value for m in run.metrics})
print(f"Grade: {report.grade} ({report.passed_count}/{report.total_count})")
```

#### One-at-a-time sensitivity

```python
from synthed.analysis.sensitivity import SensitivityAnalyzer

analyzer = SensitivityAnalyzer(seeds=(42, 7, 123, 456, 789))
sweep = analyzer.run_oat_sweep()
for row in sweep.rankings:
    print(row.parameter, row.mean_slope, row.slope_sd, row.ci95,
          row.mean_dropout_change, row.status, row.rank_min, row.rank_max)
tornado = analyzer.tornado_chart_data(sweep)
```

Use **`sweep.rankings`** for one summary per parameter. For each seed, subtract the dropout rate at the lower endpoint from the rate at the upper endpoint and divide by the parameter span. The score is the absolute value of the **signed mean slope**. Opposing signs can cancel. The separate `dropout_changes` and `mean_dropout_change` give signed endpoint differences and do not determine rank.

A slope measures change in dropout per unit of the parameter. Compare slopes only for parameters on the same scale. Endpoints can miss nonlinear effects inside the range. Varying one parameter at a time also misses interactions.

`slopes` follows the recorded seed order. `slope_sd` uses the sample standard deviation with divisor n − 1. The 95% Student t interval for the signed mean uses n − 1 degrees of freedom. It assumes independent seed replicates and approximately normal slopes, an assumption that three seeds cannot establish. Each interval covers one parameter without a multiple-comparison adjustment. Use at least five seeds.

- With fewer than three seeds the rank is unassessed. With one seed the standard deviation and interval are also unavailable (`None`).
- If the interval includes zero, the effect is indistinguishable from noise and gets no rank. This does not establish that the true effect is zero.
- Ranks count only the effects distinguishable from noise. For those effects, compare interval magnitudes. The best possible rank counts parameters clearly stronger, plus one. The worst includes those whose intervals overlap. This conservative rule may give a range such as 2–3.

**Grid compatibility.** The default five seeds are shown above. With six parameters and five steps, the first seed supplies one baseline and all 30 grid points. Each other seed adds only 12 endpoint simulations, giving 79 runs. Only the first seed supplies intermediate points and tornado data. Pass `seeds=(...)` to change the set or `seed=42` for a single grid.

The result still behaves like the original list of first-seed grid points. Its length, indexing, iteration and original sort order are preserved. List order describes individual grid points. For parameter order use `.rankings`. Reading a point's `normalized_sensitivity` warns and returns the original absolute slope from baseline to that point (zero at baseline). Use `point_slope` to read that same value without a warning. In `dataclasses.asdict(point)`, the key changed from `normalized_sensitivity` to `point_slope`. Update consumers of serialized point rows. Slicing, `sorted(sweep, key=lambda point: point.delta)` and `list(sweep)` produce plain lists without `.rankings`. Keep the original result for the summaries.

#### auto_bounds — adaptive parameter space

When you change `PersonaConfig` defaults, use `auto_bounds()` to generate matching parameter bounds for `SobolAnalyzer(parameters=...)` or `TraitCalibrator(parameters=...)`. NSGA-II cannot use them: `NSGAIICalibrator` has no parameter-space argument and always takes names and bounds from `SOBOL_PARAMETER_SPACE`.

```python
from synthed.analysis.auto_bounds import auto_bounds

# Default config
params = auto_bounds()

# Custom config — bounds adapt automatically
my_config = PersonaConfig(employment_rate=0.95, prior_gpa_mean=3.5)
params = auto_bounds(config=my_config, margin=0.3)
```

| Parameter | Default | Effect |
|-----------|---------|--------|
| `margin` | 0.5 | Variation range (0.5 = +/-50%) |
| `include_config` | True | Include PersonaConfig fields |
| `include_engine` | True | Include engine constants |
| `include_theories` | True | Include eligible float attributes of theory classes |
| `exclude` | `frozenset()` | Specific parameters to skip |

`auto_bounds()` scans theory instances. Module-level constants stay fixed.
These include the stress multipliers, positive event recovery bonus and
recovery capacity thresholds in `academic_exhaustion.py`,
the opportunity cost multipliers in `kember.py`, the peer pull and contagion
factors in `social_network.py` and the caps on boosts in `positive_events.py`.
The default Sobol screen also leaves these values fixed.

The former `baulke._TRIGGER_FINANCIAL_THRESHOLD` has no role in the active-shock
rule. Remove it from saved parameter lists. `auto_bounds()` no longer offers it,
and a custom Sobol screen rejects it. The default Sobol parameter list is unchanged.

Some engine constants must stay in order: `_ENGAGEMENT_CLIP_LO` < `_ENGAGEMENT_CLIP_HI`, `_LOW_QUALITY_THRESHOLD` < `_HIGH_QUALITY_THRESHOLD` and `_INST_QUALITY_SCALE_LOW` < `_INST_QUALITY_SCALE_HIGH`. Samples are drawn independently, so `auto_bounds()` cuts a range at the midpoint of the two defaults whenever the range crosses that midpoint, even if the two ranges do not overlap, and logs a warning with the old and new range. If one member is excluded, the other is limited by its default. The narrowing is one-sided, so the default is no longer the centre of an affected range. Sensitivity indices then describe the narrowed ranges, not the full margin.

### Generated bounds on a unit scale

`auto_bounds()` applies the limits accepted by `EngineConfig`. For example,
the exam attendance probability `_EXAM_TAKE_HIGH_ENG_PROB` ends at 1
even though a 50% increase would give 1.425. Automatic ranges also respect
the [0, 1] scale of normalized signal thresholds and fractions. This is a
screening assumption. The limits apply to base values before institutional
scaling. Each such cut logs the parameter name and the old and new bounds.

At the default margin of 0.5 the following upper bounds drop from 1.05 to
1.00. The lower bounds stay unchanged.

| Parameter | Scale |
| --- | --- |
| `engine._HIGH_QUALITY_THRESHOLD` | Quality score |
| `baulke._EXHAUSTION_THRESHOLD` | Exhaustion level |
| `baulke._WITHDRAWAL_WEEK_FRACTION` | Fraction of the semester |

For wider margins the same rule covers the other normalized engine and
phase thresholds, motivation and support cutoffs, the coping cap, the
baseline shock probability and the maximum fractional reduction in the
engagement floor. The exact list is `_UNIT_SCALE_CONSTANTS` in
`synthed/analysis/parameter_constraints.py`. Multipliers and weights
can exceed one. Shock severity uses the magnitude draw's units, which
can also exceed one. The ranges of `bean._SHOCK_MIN_MAGNITUDE` and
`bean._SHOCK_MAX_MAGNITUDE` are split at the middle of any overlap.
For reproducibility save the actual ranges along with the seed.
Read the [phase ordering and profile limitations](CALIBRATION_METHODOLOGY.md#screening-domain-and-profile-limits)
before interpreting ranks.

Ranges you supply yourself are never narrowed. `SobolAnalyzer` and `TraitCalibrator` raise `ValueError` during setup, naming both parameters and their ranges, if any combination could break the order; a member you do not sample counts as fixed at its default. They also reject non-finite bounds, a parameter name that occurs more than once, an engine range that leaves the values `EngineConfig` accepts, and the name of a theory attribute that is not a numeric constant. The order also covers `grading.grade_floor`, which must stay below the pass and distinction thresholds, and the paired theory limits listed under [Parameter Naming Convention](#parameter-naming-convention).

---

## 📊 Custom Reference Data

You don't need OULAD. Create targets from your own data:

```python
from synthed.analysis.oulad_targets import OuladTargets

my_targets = OuladTargets(
    overall_dropout_rate=0.25,
    module_dropout_rates={"CS101": 0.30, "MATH201": 0.20},
    score_mean=72.0, score_std=15.0, score_median=75.0,
    gpa_mean=2.88, gpa_std=0.60,
    engagement_mean=25.0, engagement_std=12.0,
    engagement_median=22.0, engagement_cv=0.48,
    disability_rate=0.08, gender_male_rate=0.45,
    n_students=5000,
)

calibrator = TraitCalibrator(targets=my_targets, n_students=200)
result = calibrator.run(n_trials=100)
```

**Note:** SynthEd engagement (0-1 probability) and institutional engagement (clicks, logins) use different scales. The calibrator uses coefficient of variation (CV = std/mean) for scale-independent comparison.

---

## 📁 OULAD-Compatible Export

```bash
python run_pipeline.py --n 300 --oulad
```

Produces 7 CSV files in `output/oulad/` with OULAD column names and ordering:

| File | Rows |
|------|------|
| `courses.csv` | 1 per course |
| `assessments.csv` | One per scheduled assignment, plus the final and, for a course that has one (`midterm_week` of at least 1), the midterm |
| `vle.csv` | ~5-6 per course |
| `studentInfo.csv` | 1 per student x course the student enrolled in at term start |
| `studentRegistration.csv` | 1 per student x course the student enrolled in at term start |
| `studentAssessment.csv` | Variable |
| `studentVle.csv` | Variable |

`final_result` is the outcome of that student in that course (`state.course_outcomes[course_id].outcome`: `Withdrawn`, `Pass`, `Fail` or `Distinction`), as described under [Course outcomes](#course-outcomes). Withdrawal applies to the whole term, so all rows of a withdrawn student are `Withdrawn`. A student's rows are not independent observations. By default a student takes the first `enrolled_courses` courses in environment order, so module cohorts are nested: differences in per-module outcome rates reflect which students carry a larger course load, not the difficulty of the module, and row-level rates weight students by course count. A student without a simulation state, or an enrollment without a finished outcome, makes `export_all()` raise `ValueError` naming the student and course before any file is written. In the `"mixed"` and `"exam_only"` modes this includes every run that ends before a course's final: with the default courses, an OULAD export needs at least 14 weeks. A pipeline run checks this before it writes the standard CSV files, so an existing output directory is left as it was. The helper is `map_final_result(outcome: str | None) -> str`. Exports of earlier versions repeat one student-level result on every course row and should be regenerated.

The two student tables are written from `SimulationState.courses_enrolled`, the tuple of course ids the engine records once at the start of each run, after any starting `courses_active` override. It is not recomputed when `courses_active` changes later, and it is not carried into the next semester: each run records its own. `courses.csv`, `assessments.csv` and `vle.csv` still list every course in the environment. `studied_credits` is 30 per recorded course, the exporter's existing mapping. The number of `studentRegistration` rows per student agrees with `enrolled_courses` in the standard `students.csv`, even when the persona requests more courses than the environment offers. Registration and unregistration dates are per learner: a withdrawn student keeps all term-start registrations, each with the same `date_unregistration` (dropout week x 7); single-course withdrawal is not modelled. `None` means the history is unknown and makes `export_all()` raise `ValueError` (`Missing OULAD enrollment history`); `()` means known and empty and writes no row for that student. A list, a repeated or unknown course id, a duplicate course id in the environment, or a record of an exported student for a course outside their enrollment is rejected by `export_all()` as `Invalid OULAD enrollment` before any OULAD file is written; there is no fallback to all courses. When OULAD export is enabled, the pipeline checks the enrollment history before writing the standard CSV files. States built by hand for export must set `courses_enrolled`; `initial_state_overrides` may not.

`id_student` comes from one map shared by `studentInfo`, `studentRegistration`, `studentAssessment` and `studentVle`. A `display_id` of the form `S-<digits>` or bare ASCII digits with a value above zero is kept when no other exported student has the same number. Students whose display id is empty, malformed, zero or shared get the smallest unused positive integers in ascending order of their internal UUID string, so `0` is never written. The mapping does not depend on input order as long as the UUIDs and display ids are the same, but fallback numbers can change when students are added to or removed from the export, so they are not stable across cohorts. A kept number changes too when an added student claims the same number. Kept and fallback ids are not marked, and a fallback id can equal another student's display number, so join `id_student` to `display_id` only when every display id is a unique positive number, which holds for `StudentFactory` populations. Ids are unique within one export only: every factory population starts at `S-0001`, so add a run key before pooling exports. The order of the student list does not change the map, but it does change the randomly drawn `region`, `imd_band` and `date_registration` values. `export_all()` raises `ValueError` before writing when a student UUID is repeated, when the states do not belong exactly to the exported students, or when a record belongs to a student who is not exported. `student_id_to_int()` in `oulad_mappings` is kept as a plain conversion helper; the exporter no longer uses it, and by itself it guarantees no uniqueness.

This is schema compatibility. Region/IMD categories, `highest_education` and click counts use mappings or heuristics, so exported values are not empirically equivalent to OULAD. In particular:

- **Scores:** `studentAssessment.score` is the floor-adjusted quality times 100, `100 x (grade_floor + (1 - grade_floor) x quality_score)`, rounded to a whole number. This is the scale of `final_result`, `final_gpa` and the GPA calibration target: with the default four-point GPA scale of the engine, a student's mean score divided by 25 is their `final_gpa` up to rounding. The score is calculated from the two-decimal `quality_score` of `interactions.csv`, so it can be reproduced from that file and can differ by one point from the score of the unrounded quality. `extract_targets()` averages per enrollment and the reported `mean_final_gpa` per student, so with several courses the two means differ slightly (2.883, 2.880 and 2.882 against 2.866, 2.864 and 2.864 in default runs with 1,000 students at seeds 42, 7 and 123). No score is below `100 x grade_floor` rounded to a whole number, 45 by default, while OULAD reads a score below 40 as a fail, so do not apply that limit to these scores; use `final_result`. The spread is narrower than on the raw scale by the factor `1 - grade_floor`. The raw value is `quality_score` in `interactions.csv`. Code that calls `OuladExporter` directly passes the run's `grading_config`; without it the default `grade_floor` is used.
- **Education:** `high_school` becomes `Lower Than A Level`, `associate` becomes `A Level or Equivalent` and `bachelor` becomes `HE Qualification`. The labels keep the model's order of prior education and keep the three levels apart; they do not claim that the qualifications are equivalent. `No Formal quals` and `Post Graduate Qualification` are never written.
- **Gender:** `male` is written as `M` and `female` as `F`. OULAD has no other value, so `PipelineConfig` raises `ValueError` when `export_oulad=True` and `gender_distribution` gives another label a probability above 0. Without the export other labels are allowed, and the report chart shows every category.
- **Placeholder columns:** `region` is drawn independently of the student, with weights that have no documented source. `imd_band` is uniform within the bands assigned to the socioeconomic level, uses the label `10-20%` where OULAD writes `10-20`, and is never blank. `date_registration` is uniform from -180 to -11. `num_of_prev_attempts` and `is_banked` are always 0. The age band `55<=` does not occur with the default age range.
- **Random fields:** the exporter uses a dedicated random stream derived from the same seed as the persona generator. The placeholder mappings offer no empirical basis for interpreting associations with persona attributes.
- **Dates:** only logins have a time within the week. Forum and live-session clicks are dated on the first day of their week, because `studentVle.csv` needs a date. `date_submitted` is the first day of the assessment's week, the same date as in `assessments.csv` (where the final's date is blank), and one day later for a late assignment. As in OULAD, `date_submitted` after `date` therefore means late, and it agrees with `is_late` in `interactions.csv`. The one day is a marker: how many days late a submission is, is not simulated.

### Replaying and interpreting an OULAD export

The exporter builds one presentation and assessment catalog for `n_semesters=1`.
Set `ODLEnvironment(semester_name="Fall 2026")` to get `2026J`. The mapper
accepts a season in any case followed by a four-digit year. Fall maps to
`J` and both Spring and Summer to `B`. A name like `"2026 Fall"` or
`"Autumn 2026"` raises `ValueError` in `PipelineConfig` with export enabled
and in `OuladExporter.validate()` and `export_all()` before any write.
`export_oulad=True` also requires a non-null `output_dir`.

Without an explicit name the environment uses the local year and month
at construction. January–May gives Spring, June–July Summer and August–December
Fall. After a successful export with `model_enrollment=True`, the `config`
section in `pipeline_report.json` records `semester_name` and
`code_presentation`. The exporter and report use the semester name captured
at preflight. Save the original configuration too. For replay, set
its `environment.semester_name` to the recorded name and keep the seed,
population size and other inputs fixed. Legacy reports
(`model_enrollment=False`) omit both fields, so save the name in advance.
At 300 students and each seed below, moving the simulated clock from
15 December 2026 to 15 March 2027 changed six tables. Only
`studentAssessment` lacks the code. Holding `Fall 2026` fixed reproduced
all seven files byte for byte.

The [measurement record](measurements/oulad-presentation.json) covers
15 runs on `44ecdbb` and 15 with presentation reporting enabled. All
105 corresponding CSV files matched byte for byte across revisions.

**Grades.** Treat `assessments.weight` as a placeholder. Each assignment
gets `round(100 / assignment_count)`, so EDU301's three total 99. The
midterm is a zero-weight TMA and the final has weight 100. In default
mixed grading the midterm supplies half of the coursework component and
forum work supplies a fifth, yet forum posts have no assessment rows.
Read `studentInfo.final_result` for the course outcome. Weighting the
exported scores cannot reconstruct the grading policy.

**Activity.** Each mapped non-assessment interaction produces one
`studentVle` row. Logins count as one click. The other counts are integer
quotients with a minimum of one. The divisors are assumptions, with no
empirical source. Forum reads use minutes divided by 3, posts use post
length divided by 20, live sessions use minutes divided by 10 and a fallback
uses minutes divided by 5. The built-in interactions leave `oucontent`,
`resource` and `subpage` unused, 12 of 22 sites across four courses.

Measured at revision `44ecdbb` with 500 students, one 14-week semester,
enrollment modeling enabled and the default courses. Each active enrollment
is a distinct student, course and presentation with at least one VLE row.
All registrations had a row in these runs. Daily volume divides total
clicks by all registrations times 98 calendar days, including days after
withdrawal. Means weight each seed equally.

| Seed | One-click rows | Clicks per row | Clicks per active enrollment | Clicks per registration per calendar day |
| --- | ---: | ---: | ---: | ---: |
| 42 | 87.48% | 1.445 | 31.55 | 0.322 |
| 7 | 87.58% | 1.452 | 30.38 | 0.310 |
| 123 | 87.50% | 1.457 | 30.38 | 0.310 |
| Mean | 87.52% | 1.451 | 30.77 | 0.314 |

For scale, the earlier public-table comparison in
[#257](https://github.com/theaiagent/SynthEd/issues/257) reports 48.0%
one-click rows, 3.7 clicks per row and about 1,215 clicks per registration.
That comparison found roughly 17 to 20 times as many daily clicks in
the public data as in the simulation used at the time. These historical
figures were not remeasured here. Presentation lengths and activity
coverage differ. Do not transfer click-volume thresholds
between the two datasets. Simulated clicks do not drive course grades or
dropout. The [multi-semester design](specs/multisemester-oulad.md) is
for review only.

Requesting OULAD export with `n_semesters > 1` raises `ValueError` at
the start of `run()`, before generating students or writing any directory,
CSV or report. Existing output remains untouched. The dashboard's
preflight check blocks the same combination. For direct calls,
`OuladExporter.export_all()` rejects any supplied `metadata["semester"]`
other than the integer `1`, or a record week or `dropout_week` outside
`1..environment.total_weeks`. It identifies the student, field and value
before creating the `oulad/` directory. Records are never dropped, re-dated
or relabelled to make an export fit.

### Module Filter for Split Analysis

```python
from synthed.analysis.oulad_targets import extract_targets

targets_bbb = extract_targets("oulad/", modules={"BBB", "FFF"})
```

---

## 🤖 LLM Enrichment

Generates narrative backstories from each student's actual persona attributes (age, employment, financial stress, motivation, etc.) to explain *why* they behave the way they do:

```bash
export OPENAI_API_KEY="your-key"
python run_pipeline.py --n 100 --llm
```

- **Persona-grounded:** `build_enrichment_prompt()` combines generated persona attributes with a narrative template, an optional life event and a regional context. The LLM is asked to reflect those attributes. Pipeline validation forwards persona text and reports whole-cohort text coverage plus keyword relevance among non-empty backstories. Without text, both checks are `not_assessed`; this does not establish whether enrichment was attempted. Keyword matches do not establish narrative fidelity.
- **Providers:** OpenAI, Ollama (`--base-url`), any OpenAI-compatible API
- **Cost control:** `--cost-threshold 2.0` prompts if the pre-run estimate exceeds $2. Without a confirmation callback, library mode skips enrichment above the estimate threshold. This is not a hard spending cap; built-in pricing and token estimates may differ from the provider's actual billing, especially for custom models
- **Cache:** 7-day TTL, 10K-entry LRU eviction. A cached answer is reused only for the same endpoint, model, messages and sampling settings. The endpoint is the effective base URL with scheme and host in lower case, a default port and one trailing slash removed; path and query are kept as given. A base URL with a user name, password or fragment, or without `http`/`https` and a host, is rejected when the client is built, and the message does not repeat the URL. Two deployments behind one URL that must not share answers can be separated with `LLMClient(cache_namespace="...")`. The API key is not part of the cache key. Entries written before 2.0 are not read any more: they are neither migrated nor deleted, so the first calls after the upgrade are sent to the provider and billed again
- **Reproducibility:** Prompt selection uses a separate random stream from persona attributes and names. With the same seed and simulation settings, dropout, engagement and grades stay the same whether enrichment succeeds, fails, is disabled or is skipped by the cost check. The seed does not control the provider's response. Backstories can change the two text checks and the overall validation summary.

---

## 📂 Output Files

| File | Description | Key Columns |
|------|-------------|-------------|
| `students.csv` | Initial persona attributes and enrollment | student_id, display_id, age, personality traits, requested_courses, enrolled_courses |
| `interactions.csv` | LMS events by week; only logins have a time within the week | student_id, week, interaction_type, quality_score |
| `outcomes.csv` | Final state and course totals (see [Courses per student](#courses-per-student)) | student_id, has_dropped_out, final_gpa, final_engagement, courses_passed, mean_course_grade |
| `enrollment_history.csv` | [Only with enrollment enabled](#enrollment-history), one status per student and term | student_id, semester, enrollment_status, returned, ever_left, departure_reason, departure_semester |
| `weekly_engagement.csv` | Time series | student_id, week-by-week scores |
| `course_outcomes.csv` | Grade, outcome and reason per student, course and semester (see [Course outcomes](#course-outcomes)) | student_id, semester, course_id, course_grade, outcome, reason |
| `pipeline_report.json` | Configuration summary, simulation metrics and executed validation results | |

In `students.csv`:

- The generator draws age first, then an eligible prior qualification and a gap in whole years. Age minus gap must be at least 17 for high school, 19 for an associate degree or 21 for a bachelor's degree. These minima and the four-year exponential scale are assumptions. [Education shares](THEORY.md#population-model) are preserved in expectation. For example, `age_range=(18, 21)` cannot accommodate a positive bachelor share and generation fails before the first student. Dashboard import and the preflight checklist check this constraint too.
- `requested_courses` is the load the persona requests (`StudentPersona.enrolled_courses`, from 1 to 6 in generated populations). In older files without a `requested_courses` column, `enrolled_courses` held this request.
- `enrolled_courses` counts the courses recorded at the start of the first semester. A student who requests six courses in a four-course catalogue normally has `requested_courses=6` and `enrolled_courses=4`. A recorded empty enrollment gives 0. An unknown enrollment leaves the cell blank, including when calling `DataExporter.export_students(students)` without `initial_states`. The number active at the end of the student's last semester is `courses_active_count` in `outcomes.csv`.
- `motivation_type` is a persona trait. It acts through base engagement, base dropout risk and goal commitment. The validator uses this trait to group students for its SDT engagement comparison.

`final_motivation_type` in `outcomes.csv` records the latest SDT classification. Each semester starts with needs for autonomy, competence and relatedness drawn from `learner_autonomy`, `self_efficacy` and `social_integration`, respectively. The engine classifies their composite at entry and after each weekly needs update (`intrinsic` from 0.60, `extrinsic` from 0.35, otherwise `amotivation`). These thresholds are modeling assumptions. A student who withdraws before the first update keeps the entry classification. A direct caller of `SimulationEngine.run()` can override the starting needs or supply `current_motivation_type` explicitly until the first update.

In [the runs for #207](https://github.com/theaiagent/SynthEd/issues/207) with default settings, 14 weeks, 1,000 students and seeds 42, 7 and 123, 95.4%, 93.9% and 93.7% of students (mean 94.3%) were `extrinsic` after week 1. Among students who did not withdraw, 73.7%, 75.2% and 71.1% (mean 73.3%) ended as `amotivation`.

In `course_outcomes.csv`, scores and grades are unrounded raw values from 0 to 1 before `grade_floor`, and an empty cell means that there is no value, never a zero. `midterm_offered`, `forum_offered` and `final_offered` are 1 when the course offers that component within the simulated weeks. `assignment_score` divides by `assignments_due`, so missed assignments count as 0, while `forum_score` is the mean of the posts written. `semester` starts at 1. Code that calls `DataExporter.export_all()` directly for a multi-semester run must pass the states of every semester as `semester_states`; otherwise the file holds the last semester only, labelled 1, and the course columns of `outcomes.csv` count that semester only.

In `interactions.csv`, the `quality_score` cell is filled for the three scored event types `assignment_submit`, `exam` and `forum_post`, including a real score of `0.0`. For every other event type (`lms_login`, `forum_read`, `live_session`, and any other type) the cell is empty, which means "not scored", never "scored zero". A `forum_post` score is the engine's quality observation of a social interaction, not an examination mark, so analyses should separate rows by `interaction_type` before averaging. `quality_score` is the raw 0-1 score before `grade_floor` is applied, rounded to two decimals, so `0.0` means a score that rounds to 0.00 and the column is not comparable with `pass_threshold` or `final_gpa`. A missed assignment or an exam not taken writes no row, so a mean of `quality_score` describes submitted work only and is not the student's grade; the course grade counts missed assignments as 0 (except with `missing_policy="redistribute"` when none was submitted, and in `exam_only` mode, which ignores assignments), while `final_gpa` averages submitted assignments and exams taken only. Earlier versions wrote real zeros as empty cells, so in files from runs that produced zero scores (for example with a high `late_penalty`) means that skip blanks are biased upward; default runs at seeds 42, 7 and 123 produced none. Existing files are not corrected: run the simulation again with the same configuration and seed to export the zeros, and replace the whole set of output files, because `student_id` values are new in every run (match earlier files by `display_id`). The events are reproduced only if the simulation code and dependencies are also unchanged.

`timestamp_offset_hours` is modeled for `lms_login` only. For every other event type the cell is empty, which means "not simulated". Earlier versions wrote `0.0` there, which reads as the start of the week.

`duration_minutes` is never negative and a `forum_post` has a `post_length` of at least 1. Forum-post duration, live-session duration and `post_length` are normal draws; a draw below the limit is written as the limit (`0.0` minutes, a length of `1`) and nothing is drawn again, so the random stream is the same as without the limit. The rest of the run is the same too: `post_length` is also read by the deep-post rule of the Community of Inquiry module, and a length of `1` stays below its default threshold of 100. Only a run that sets this threshold below 1, which a custom `garrison._DEEP_POST_MIN_LENGTH` parameter can do, differs: there a post written with length `1` counts as a deep post. For `forum_post` and `live_session` a duration of `0.0` means a draw under 0.05 minutes or below zero; for `forum_read` it means a draw under 0.05 minutes. For `assignment_submit` and `exam` rows the cell is empty, because no duration is simulated for them; earlier versions wrote `0.0`. Earlier versions wrote the draw as it was, so a default `interactions.csv` could hold negative forum-post durations and post lengths below 1: 0.43%, 0.51% and 0.62% of the forum posts with 1,000 students (mean 0.52%) and 1.49%, 1.04% and 0.73% with 200 students (mean 1.09%), at seeds 42, 7 and 123. Existing files are not corrected; in them, treat a negative `duration_minutes` as `0.0` and a `post_length` below 1 as `1` to obtain the values now written.

For multi-semester runs, validation uses concatenated observed engagement histories across terms. `engagement_trend` in `outcomes.csv` uses each student's last attended term. With enrollment off, `weekly_engagement.csv` also starts at that term's first week. With enrollment on it follows the full calendar, with blanks for gaps. The internal validation field `mean_engagement` is not an `outcomes.csv` column. Interactions and dropout weeks use the global simulation timeline. The returned report also contains `report_path` and, when applicable, `llm_costs`, which are added after the JSON file is written.

`network_summary` in `pipeline_report.json` describes the peer network at the end of the run over every student of the run, including students who withdrew and students without a link. In multi-semester runs it is the network at the end of the last semester.

Link strength decays before each week's new links form. A link that reaches the minimum survives until another decay takes it below the minimum. With the default weekly decay of 0.02 and minimum of 0.01, a live-session link (0.03) lasts for two peer steps and a forum link (0.05) for three, including the week of formation, unless strengthened or interrupted by a semester break.

The comparison scales the numerical allowance from [#229](https://github.com/theaiagent/SynthEd/issues/229) (`1e-12`) to the minimum strength, or to the decay amount for a zero minimum. It allows at least one floating-point step of the input strength to account for rounding when two nearly equal values are subtracted. A cap of half a decay step keeps consecutive steps distinct. A zero or negative result never counts as a positive minimum.

| Key | Meaning |
|-----|---------|
| `total_nodes` | Students of the run |
| `isolates` | Students whose `network_degree` is 0 |
| `mean_degree`, `max_degree` | Mean and maximum of `network_degree` over all students |
| `unique_edges` | Linked pairs of students, each pair counted once |
| `link_type_distribution` | Linked pairs by the activity that formed the link (`forum`, `live_session`); a pair formed by both is counted under both |
| `dropout_neighbor_overlap` | Linked pairs in which both students withdrew |
| `total_link_events` | Link attempts across all semesters, counting both directions of each proposed tie, including attempts to strengthen an existing link and attempts refused by the degree cap |

#### Cohort size and peer exposure

The engine links students within courses. It does not split them into
fixed-size tutor groups. Compare degree, social integration and social
presence at matched cohort sizes, calendars and participation settings.
Dividing degree by cohort size cannot correct for the degree cap.

The table shows **legacy results**. These 15 one-term runs on `f8d5383` used
`model_enrollment=False`, 14 weeks and seeds 42, 7 and 123. New runs have
used `model_enrollment=True` by default since [#327](https://github.com/theaiagent/SynthEd/pull/327).
Each seed contributes equally to the means. See the [measurement record](measurements/README.md#model-assumption-studies).
Final degree includes isolates.
Week 4 uses students who reached that week's peer step. The boost is
the proposed social integration increment per active student-week,
before clipping the resulting state.

| N | Final degree 42 | 7 | 123 | Mean | Week 4 mean | Mean boost | Mean dropout |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 50 | 0.680 | 0.280 | 0.920 | 0.627 | 3.84 | 0.00617 | 30.67% |
| 100 | 0.720 | 1.080 | 1.460 | 1.087 | 6.65 | 0.00822 | 29.00% |
| 200 | 1.990 | 1.510 | 1.290 | 1.597 | 9.99 | 0.00936 | 25.00% |
| 500 | 4.944 | 2.656 | 3.588 | 3.729 | 12.80 | 0.01024 | 25.60% |
| 1000 | 5.590 | 4.592 | 5.218 | 5.133 | 12.79 | 0.01087 | 26.43% |

The larger cohorts had more peers on average at term close. Week 4
degree did not rise at every size. Dropout did not move monotonically
with cohort size. No behavioral parameter was changed.

`network_degree` in `outcomes.csv` counts the peers in a student's own link list.
Forum and live-session ties are mutual. A new pair needs a free place on both
students' lists of up to 25 peers each. Existing ties can strengthen even when
both lists are full. When the group can exceed a student's remaining capacity,
the simulator shuffles proposals with its seeded generator so the first
students in the list do not always get priority. The result still depends on
encounters and seed. The engine orders network inputs by `display_id`. Direct calls without a generator use encounter order.

Immediately before peer influence, after individual behavior and network formation, the engine takes one snapshot of engagement and dropout phase. Neighbors read this snapshot throughout the update. Each student's own dropout step sees their new bounded engagement. In three trials of 200 students, reversing a cohort with unique labels changed zero final states with peers enabled. Adding a student changed 75, 183 and 7 of the original states (0, 1 and 0 dropout decisions). It can alter the network itself. See [order and membership](RANDOM_STREAMS.md#sensitivity-to-student-order-and-cohort-membership).

In a network formed by these activities, the sum of degrees equals twice
`unique_edges`.

Older runs can have one-way links when only one student reached the cap.
Direct calls to `SocialNetwork.add_link()` also create directed links. In these
networks a student with degree zero can still appear on someone else's list.
The summary counts the pair once, and only students listing a peer count that
peer in their own degree.

Earlier versions summarised only the students who held a link: `isolates` was always 0, `total_nodes` and `mean_degree` left out the students without links, `unique_edges`, `link_type_distribution` and `dropout_neighbor_overlap` counted a pair once per direction, and an empty network returned other keys (`total_edges`). To read an earlier report, take `isolates`, `mean_degree` and `max_degree` from the `network_degree` column of the same run's `outcomes.csv`. An earlier `unique_edges` is the sum of that column; the number of pairs is between half of it and all of it, and the exact value needs a new run.

**Validation input coverage:** Pipeline and dashboard validation receive persona `backstory` and the outcomes of every course enrollment (`course_outcomes`, one list per student over all semesters). The optional references `ReferenceStatistics.pass_rate` and `distinction_rate` are shares of enrollments, the unit of OULAD, and give the checks `course_pass_rate` and `course_distinction_rate`; before 2.0 they were compared with shares of students, so re-derive references that were set for students. Pass excludes Distinction, and both rates include Fail/Withdrawn in the denominator. Any enrollment without an outcome (final outside the simulated weeks), an unknown label, a student without the list or an empty input produces `not_assessed` with counts, not a measured 0%: in a run that ends before a final only the students who stayed lack an outcome, so the rest would consist mostly of withdrawals. The rates in `simulation_summary["course_outcomes"]` still leave such enrollments out; read them with `enrollments_without_outcome`. The enrollments of one student are not independent, and the checks compare with a fixed tolerance, not with a significance test. Backstory checks are always visible: no text produces two N/A rows, while partial text coverage uses all student rows and relevance uses only non-empty texts. See [Validation Suite](THEORY.md#-validation-suite) for thresholds and pass criteria.

### Optional HTML/PDF Reports

`ReportGenerator` is separate from the default pipeline export. Install its dependencies with the `report` extra, and the browser once:

```bash
pip install "synthedu[report]"        # from a source checkout: pip install -e ".[report]"
python -m playwright install chromium
```

```python
from synthed.report import ReportGenerator

document = ReportGenerator(report, lang="en")  # report returned by pipeline.run()
document.save_html("output/report.html")
document.save_pdf("output/report.pdf")
```

Chromium is used for chart images as well as PDF rendering. The `detailed` option is reserved for future use.

Rendering is strict. If a chart or the PDF cannot be rendered, for example because Playwright or its Chromium browser is missing, `render_html()`, `render_pdf()`, `save_html()` and `save_pdf()` raise `synthed.report.ReportRenderingError` with the original error as its cause; no report with empty images is returned. The browser is never downloaded at run time. `save_html()` and `save_pdf()` render the whole document first and then replace the target file in one step, so a failed run leaves an existing file as it was and writes no partial file.

Read the figures of the report as follows. The dashboard shows the same cards and charts, except those of the population.

- **Final-Week Engagement (retained students, mean)** is the engagement of the last simulated week averaged over students who did not drop out. It is not the cohort's engagement during the term: the mean over all student-weeks is about twice as high in default runs, and the value is not comparable between runs with different dropout rates. A retained student without a simulated week has no final engagement; such students are left out of the mean and counted in `simulation_summary["retained_without_engagement"]` (0 in pipeline runs). A run without a retained student has no mean, shown as a dash.
- **Mean Cumulative GPA (students with a grade)** covers the `simulation_summary["students_with_gpa"]` students that have at least one graded item, as does the GPA chart.
- **Charts are drawn from the simulated values.** The report dictionary carries exact counts for them: `population_summary["age_histogram"]`, and in `simulation_summary` the weekly counts `dropouts_by_week` and the histograms `final_engagement_histogram` (bins of 0.005) and `final_gpa_histogram` (bins of 0.01). A histogram is `{"bin_width", "start", "counts"}`: `counts[i]` is the number of values from `start + i * bin_width` up to the next bin, and a value exactly at the upper end of the scale (engagement 1, GPA 4) is counted in the last bin below it, so a drawn value is within half a bin of the simulated one. `std_final_gpa` and `median_final_engagement` accompany the means.
- **Reports written by an earlier version** hold only means and standard deviations. Their age, engagement and dropout charts are normal curves shaped from those two numbers and carry the note "Approximation"; they do not show the simulated students. Such a report records no GPA spread, no employed headcount and, for a run of several semesters, sometimes no dropout timing that fits its weeks; the chart then says "Not recorded in this report" instead of assuming a value.
- **Cumulative GPA chart:** cumulative GPA is the mean of a student's graded items on the 0-4 scale. A course outcome is set by other rules (the weighted course grade, an exam hurdle or a relative scale), so no GPA value is a pass or distinction boundary and the chart draws none. `synthed.dashboard.charts.gpa_distribution()` still draws a marker where a caller passes `pass_threshold` or `distinction_threshold`, which are positions in GPA units (0 to 4) and are not converted.
- **Employment chart:** the bars are `population_summary["employed_count"]` and the remaining students. A student counts as employed with an `employment_intensity` of at least `employment_status_threshold` (0.05, the lowest intensity the generator gives an employed student); `employment_rate` in the same summary is that count over all students. This is a marker inside the model, not a measure of real employment status. `employment_intensity_mean` is the mean intensity over all students and is not a share of students.
- **Validation radar:** one axis per validation level of the [Validation Suite](THEORY.md#-validation-suite), showing the share of that level's assessed checks that passed. A level without an assessed check has no axis; a check that is in no level, such as one of a report from another tool, is under "Other". For a report whose rows record their level, the values equal `passed / assessed_tests` of `validation["summary"]["by_level"]`; rows of an earlier version are placed by their check name.
- **Semester timeline.** With enrollment enabled, the report plots current dropout and the share who ever left at each semester close. Otherwise the timeline covers the full run week by week. The header uses `config["n_semesters"]` or the length of `semester_summary`, and shows a dash when neither is available.
- **Gender chart:** one bar per gender category of the population.

---

## 🔧 Customization

### Custom Institution Profile (JSON)

Save this CLI profile as `institution.json`, then run `python run_pipeline.py --config institution.json`:

```json
{
  "persona_config": {
    "age_range": [22, 60],
    "employment_rate": 0.69,
    "dropout_base_rate": 0.75
  },
  "reference_statistics": {
    "age_mean": 32.0,
    "dropout_rate": 0.312
  },
  "simulation": {"n_students": 300, "seed": 42, "use_llm": false}
}
```

This example explicitly supplies `age_mean`, so it emits a warning. The age check uses whole years from the configured range [22, 60). The report shows the supplied mean of 32 alongside the observed mean and states that the descriptive values do not affect the decision. See [Failed validation checks](#failed-validation-checks).

`--config` reads `persona_config`, `reference_statistics`, `carry_over_config`, `enrollment_config` and selected `simulation` fields (`n_students`, `seed`, `use_llm`, `llm_model`, `n_semesters`, `model_enrollment`). Command-line options (`--n`, `--seed`, `--llm` or `--no-llm`, `--model`) override their corresponding file values. The defaults are 200 students, seed 42, no LLM, `gpt-4o-mini` and one semester.

To record [enrollment history](#enrollment-history), save this
profile as `enrollment.json` and run `python run_pipeline.py --config enrollment.json`.

```json
{
  "persona_config": {"parameter_semantics": "population"},
  "simulation": {"model_enrollment": true, "n_semesters": 4, "seed": 42},
  "enrollment_config": {"return_threshold": 0.40, "removal_after": 4}
}
```

The CLI also accepts `model_enrollment` at the top level and
`enrollment_config` inside `simulation`. Specify each key only once.
Put both policy values inside `enrollment_config`. The switch must be a
JSON boolean. Omission in a file means off. Without a file the switch is
on. Use `--target-dropout` to request a range. The separate `--benchmark`
path assesses the fixed profile without targeting.

For a four-semester run, use this profile with `python run_pipeline.py --config institution.json`. The example shows the existing break assumptions explicitly.

```json
{
  "persona_config": {"parameter_semantics": "population"},
  "simulation": {"n_semesters": 4, "model_enrollment": true},
  "carry_over_config": {
    "cost_benefit_recovery": 0.03,
    "engagement_recovery": null,
    "engagement_recovery_cap": 0.80,
    "dropout_phase_regression": 1
  }
}
```

`simulation.n_semesters` must be a positive integer. The optional top-level `carry_over_config` object accepts the fields of `SemesterCarryOverConfig`. Missing fields keep their defaults. Omitting the object or setting it to `null` keeps all defaults. The settings apply only between semesters. Earlier CLI versions ignored both settings. OULAD export supports one semester only.

If you put `n_semesters` at the top level or `carry_over_config` inside `simulation`, the CLI warns on stderr and ignores the misplaced value. Move `n_semesters` into `simulation` and `carry_over_config` to the top level, as shown above. If both locations contain a value, the CLI uses the one in the correct location.

The CLI warns if `simulation.semester_weeks` is present and ignores it. Use `ODLEnvironment.total_weeks` in the Python API to set term length. The CLI profile, a full `PipelineConfig.to_dict()` export and the dashboard JSON format are separate formats.

### Override Engine Constants

The [shared decline](THEORY.md#shared-engagement-decline) retains the names
`engine._TINTO_DECAY_BASE` and `engine._DECAY_DAMPING_FACTOR` for existing
configurations. The former remains in the Sobol selection. Both affect
the common deduction. Adjusting them does not restore a term-local clock.
Tinto integration has separate academic and social weights.

`MultiSemesterRunner` supplies the number of earlier calendar weeks as
`week_offset` to `SimulationEngine.run()`. Independent calls start at zero,
even when reusing an engine. Returning students share the current run week.
The offset is a run position, separate from the random stream and the
local week used for deadlines.

Engine constants are stored in a frozen `EngineConfig` dataclass. Overrides are applied internally via `dataclasses.replace()` with field-name validation — unknown fields are logged and ignored.

```python
from synthed.analysis._sim_runner import run_simulation_with_overrides
from synthed.agents.persona import PersonaConfig

metrics = run_simulation_with_overrides(
    overrides={
        "config.employment_rate": 0.90,
        "engine._TINTO_DECAY_BASE": 0.08,
        "bean._FINANCIAL_PENALTY": 0.025,
    },
    n_students=200, seed=42,
    default_config=PersonaConfig(),
)
```

You can also pass `EngineConfig` directly to the pipeline:

```python
from synthed.pipeline import SynthEdPipeline
from synthed.simulation.engine_config import EngineConfig
from dataclasses import replace

custom_cfg = replace(EngineConfig(), _TINTO_DECAY_BASE=0.08, _DECAY_DAMPING_FACTOR=0.7)
pipeline = SynthEdPipeline(config=PipelineConfig(
    engine_config=custom_cfg, output_dir="./output", seed=42,
))
```

`EngineConfig` raises `ValueError` for a value that is not a finite number and for a negative value of any constant except `_MISSED_IMPACT`. `_EXAM_TAKE_HIGH_ENG_PROB`, `_LIVE_EMPLOYED_PENALTY` and `_NETWORK_DECAY_RATE` must not exceed 1, `_MISSED_STREAK_CAP` must be a positive integer and `_GPA_SCALE` must be 4.0, the scale of `prior_gpa`. It also checks the order of three pairs of constants, the sums of the assignment-quality and exam-quality weights and the upper limit of 1 for the sum of the submission weights. Other large values are accepted.

The engine applies each student's engagement floor and then the configured range
(`_ENGAGEMENT_CLIP_LO` to `_ENGAGEMENT_CLIP_HI`) after the individual update and
after peer influence. The configured upper bound takes precedence over a higher
personal floor. The dropout decision and weekly history use the bounded value.

The peer step also clips the pull toward the peer mean before subtracting the
dropout contagion penalty. It uses the engine range by default. An explicit
override of either `epstein._ENGAGEMENT_CLIP_LO` or `epstein._ENGAGEMENT_CLIP_HI`
selects the theory's pair for these intermediate calculations. The final engine
bounds still apply. Community of Inquiry social presence uses the Garrison
presence limits after the network degree boost (0.01 to 0.95 by default).

### Parameter Naming Convention

| Prefix | Target | Example |
|--------|--------|---------|
| `config.*` | PersonaConfig | `config.employment_rate` |
| `engine.*` | EngineConfig | `engine._TINTO_DECAY_BASE` |
| `tinto.*` | TintoIntegration | `tinto._ACADEMIC_EROSION` |
| `bean.*` | BeanMetznerPressure | `bean._EMPLOYMENT_PRESSURE_FACTOR` |
| `kember.*` | KemberCostBenefit | `kember._QUALITY_FACTOR` |
| `baulke.*` | BaulkeDropoutPhase | `baulke._DECISION_RISK_MULTIPLIER` |
| `sdt.*` | SDTMotivationDynamics | `sdt._INTRINSIC_THRESHOLD` |
| `rovai.*` | RovaiPersistence | `rovai._FLOOR_SCALE` |
| `garrison.*` | GarrisonCoI | `garrison._SOCIAL_DECAY` |
| `gonzalez.*` | GonzalezExhaustion | `gonzalez._ENGAGEMENT_IMPACT` |
| `epstein.*` | EpsteinAxtellPeerInfluence | `epstein._FORUM_LINK_WEIGHT` |
| `moore.*` | MooreTransactionalDistance | `moore._STRUCTURE_WEIGHT` |
| `grading.*` | GradingConfig | `grading.pass_threshold` |
| `inst.*` | InstitutionalConfig | `inst.technology_quality` |

Theory constants set by name, in a parameter dictionary, a custom range or a sample matrix, are checked before the simulation starts. A value must be a finite Python or numpy number (`bool` does not count), and the name must be a numeric constant, not a method. Paired limits must be in order, where a member that is not set counts at its default:

| Limits | Rule |
|--------|------|
| `tinto._ACADEMIC_CLIP_LO` / `_HI`, `tinto._SOCIAL_CLIP_LO` / `_HI`, `kember._CLIP_LO` / `_HI`, `sdt._NEED_CLIP_LO` / `_HI`, `garrison._PRESENCE_CLIP_LO` / `_HI`, `epstein._ENGAGEMENT_CLIP_LO` / `_HI`, `epstein._ENGAGEMENT_CLIP_LO` / `epstein._SOCIAL_CLIP_HI` | lower limit below the upper limit |
| `bean._SHOCK_MIN_DURATION` / `_MAX_DURATION` (compared as integers), `bean._SHOCK_MIN_MAGNITUDE` / `_MAX_MAGNITUDE` | minimum not above the maximum |

Whether a finite single value makes sense for its constant is not checked. A name with an unknown prefix or an attribute that the module does not have is skipped with a warning.

---

## 🔍 Troubleshooting

> Find your error in the Quick Reference table, then jump to the detailed entry. Each entry follows the **Error-Context-Action** pattern.

### Quick Reference

| Error / Symptom | Jump to |
|---|---|
| `{name} must be between {lo} and {hi}` | [Range violation](#personaconfig-range-violation) |
| `{name} must sum to 1.0` | [Distribution sum](#distribution-does-not-sum-to-1) |
| `ModuleNotFoundError: No module named 'synthed'` | [Missing package](#missing-package) |
| Import/type errors on an older Python | [Python version](#python-version-mismatch) |
| Many validation checks fail | [Failed validation checks](#failed-validation-checks) |
| Dropout rate too low/high | [Dropout mismatch](#dropout-rate-outside-expectations) |
| `Unknown PersonaConfig field` | [Sobol typo](#unknown-parameter-in-sobol) |
| `auto_bounds()` returns empty | [Auto bounds edge case](#auto_bounds-returns-empty) |
| `openai.OpenAIError: Missing credentials` | [API key missing](#openai-api-key-missing) |
| `LLM enrichment blocked: cost exceeds threshold` | [Cost threshold](#llm-cost-threshold) |
| `base_url must use http or https scheme` | [Ollama URL](#ollama-base_url-validation) |
| `studentInfo.csv missing columns` | [OULAD columns](#oulad-csv-missing-columns) |
| Windows CRLF warnings | [CRLF warnings](#windows-crlf-warnings) |
| `ConstantInputWarning` from scipy | [Constant input](#constantinputwarning) |

### Prerequisites Checklist

- [ ] Python 3.14: `python --version`
- [ ] Package installed: `pip install -e ".[dev]"`
- [ ] Dependencies OK: `python -c "import numpy, scipy, SALib, optuna; print('OK')"`
- [ ] (LLM only) `OPENAI_API_KEY` set
- [ ] (OULAD calibration only) OULAD CSV files present: `studentInfo.csv`, `assessments.csv`, `studentAssessment.csv`, `studentVle.csv`

---

### Installation

#### Missing package

**Error:**
```
ModuleNotFoundError: No module named 'synthed'
```

**Context:** Package not installed.

**Action:**
1. `cd SynthEd`
2. `pip install -e ".[dev]"`
3. Verify: `python -c "import synthed; print('OK')"`

#### Python version mismatch

**Error:**
```
ERROR: Package 'synthedu' requires a different Python: 3.12.13 not in '>=3.14'
```

**Context:** SynthEd 2 and 3 require Python 3.14. `pip install synthedu` on Python 3.10–3.12 selects the latest 1.x release instead of failing; a source checkout of 2.x or 3.x is refused with the message above.

**Action:**
1. `python --version` -- must be 3.14
2. Install Python 3.14, or stay on the older interpreter with `pip install "synthedu<2"`

---

### Configuration Errors

#### PersonaConfig range violation

**Error:**
```
ValueError: employment_rate must be between 0.0 and 1.0, got 1.5
```

**Context:** Any numeric PersonaConfig field outside its valid range.

**Action:** Check valid ranges:

| Field | Min | Max |
|---|---|---|
| `employment_rate` | 0.0 | 1.0 |
| `has_family_rate` | 0.0 | 1.0 |
| `financial_stress_mean` | > 0 | < 1 |
| `prior_gpa_mean` | 0.0 | 4.0 |
| `digital_literacy_mean` | 0.0 | 1.0 |
| `self_regulation_mean` | 0.05 | 0.95 |
| `dropout_base_rate` | 0.01 | 1.0 |
| `unavoidable_withdrawal_rate` | 0.0 | 0.05 |
| `disability_rate` | 0.0 | 1.0 |

#### Distribution does not sum to 1

**Error:**
```
ValueError: gender_distribution must sum to 1.0, got 0.9
```

**Context:** Any categorical distribution (gender, motivation, socioeconomic, education, device, goal, learning style) must sum to 1.0. `PersonaConfig` accepts only what population generation can draw from: probabilities in [0, 1] whose sum differs from 1 by rounding alone, at most about 1.5e-8, the tolerance of numpy's `choice()`. Three categories of 0.333 are rejected; write `1/3`. Values are not rescaled for you.

The mean limits above refer to population mode. The two self-regulation endpoints require zero SD. Legacy inputs allow both means in [0, 1].

The category names are fixed for three distributions: `low`, `middle` and `high` (socioeconomic), `high_school`, `associate` and `bachelor` (prior education), and `intrinsic`, `extrinsic` and `amotivation` (motivation). A category may be left out. Gender labels are free unless the OULAD export is on.

`age_range` is (minimum, maximum) with a minimum of at least 18; the maximum itself is not reached. The limit of 18 is a modeling assumption without an external source: the model describes adult learners. The standard deviations `prior_gpa_std`, `digital_literacy_std` and `self_regulation_std` must be finite and not negative.

**Action:**
```python
config = PersonaConfig(
    gender_distribution={"male": 0.55, "female": 0.45},  # sums to 1.0
)
```

---

### Simulation Issues

#### Failed validation checks

**Symptom:** `Validation: 8/22 assessed tests passed; 2 not assessed; 24 total`

**Context:** Population too small for reliable statistics, or PersonaConfig far from reference defaults.

**Action:**
1. Use N >= 200 (N=500 recommended)
2. If using custom config, provide matching `ReferenceStatistics`
3. Check `pipeline_report.json` for per-test details and assessment coverage. `not_assessed` checks carry a reason and null measurements; they are counted separately from failures. `summary["by_level"]` gives the passed, failed and unassessed counts of each validation level. Reports carry no letter grade: since 2.0 the summary states counts only, because the checks are of different kinds and an unweighted share of them has no sourced cut-off.

**Age.** The pipeline checks whole years against the configured `age_range` and the generator's Beta(2, 5) shape. For standalone validation pass the same bounds as `SyntheticDataValidator(age_range=(22, 60))` if your generator uses those bounds. The test pools adjacent years using expected counts alone. Passing shows internal consistency. It cannot establish agreement with a real population. Both `age_mean` and `age_std` remain available for descriptive comparison alongside the observations. The unchanged `configs/default.json` values (28 and 8) load quietly. Both are [unverified descriptive assumptions](PARAMETER_PROVENANCE.md#validation-references), as are the benchmark mean of 30 and SD of 10. Changing either value triggers a warning that it no longer affects the decision. The built-in benchmark gives the same explanation in the row without repeating the warning.

**Prior GPA.** Supply `ReferenceStatistics(prior_gpa_mean=2.3, prior_gpa_std=0.8)` to use the shipped generator's pre-clipping parameters. Use an independent reference appropriate for your population if you change the generator. The discrete KS check accounts for clipping to [0, 4] and rounding to two decimal places. `gpa_mean` remains a benchmark calibration target for mean final GPA. The stored SD of 0.75 in `gpa_std` comes from assessment scores. **Final transcript GPA spread is unvalidated** pending a student-level reference in [#250](https://github.com/theaiagent/SynthEd/issues/250).

**Migrating GPA references.** Older configurations may set `gpa_mean` or `gpa_std` to customize `gpa_distribution`. Only `prior_gpa_mean` and `prior_gpa_std` now set the reference for that row. If either legacy value differs from its default and both prior fields are absent, loading the configuration warns and uses 2.3 and 0.8 for prior GPA. The legacy fields keep their supplied values. If the old values describe pre-enrolment grades, set the corresponding prior fields explicitly in the CLI's `reference_statistics` block or the Python API's `reference_stats`. An omitted prior field keeps its own default. Check the final GPA calibration target separately.

**Historical validation comparison.** Before the active-shock change, a one-semester comparison of 14-week runs assessed 22 checks and left two backstory checks unassessed. The table compares [the previous checks](https://github.com/theaiagent/SynthEd/commit/32571431ce2d7bbaf7e5861cf146b04fd13656ca) with the revised checks on the same simulated students. Age and prior GPA account for both additional passes in each run.

| Students | Seed 42 | Seed 7 | Seed 123 | Mean passed |
|---|---|---|---|---|
| 200 | 19 → 21 | 17 → 19 | 17 → 19 | 17.67 → 19.67 |
| 500 | 19 → 21 | 18 → 20 | 19 → 21 | 18.67 → 20.67 |
| 1,000 | 18 → 20 | 18 → 20 | 19 → 21 | 18.33 → 20.33 |

**Early attrition.** Repeating the nine default runs with the active-shock rule, `dropout_early_attrition` still failed in every run. Only 8.62% to 16.00% of departures occurred by the end of week 7, below the required 30%. This reflects when students left. Changing the age or prior GPA reference cannot change the timing. A longer run can pass because the midpoint moves with the planned duration.

The twelve level 2 relationship checks require the expected sign and a one-sided p-value below `significance_level` (default 0.05). In nine standard correlation rows the expected direction is a modeling assumption. JSON gives `expected_direction` and a null numeric `reference`. Keep that null distinct from zero. The report and dashboard display the direction. See [Validation Suite](THEORY.md#-validation-suite) for assumptions, measurement units and limitations.

> **Why:** With N < 100, stochastic variance dominates and the relationship rows have little power. The validator uses scale-adjusted alpha for N > 500 in the distribution checks to prevent overpowered tests; the relationship rows use `significance_level` unchanged.

`ReferenceStatistics` requires finite numeric rates in [0, 1] for employment, dropout, pass and distinction. Only pass/distinction may be `None`. A 0% or 100% employment reference (or dropout reference with `dropout_range=None`) passes only when the observed proportion agrees exactly; the report labels this `Exact binomial boundary`. Empty employment/dropout samples are unassessed. Interior references retain the existing Z-test, and configured dropout ranges retain the range check. See [validation methods](THEORY.md#-validation-suite).

#### Dropout rate outside expectations

**Symptom:** Dropout rate diverges from target.

**Action:**
1. Check the horizon and the target midpoint. For example, `python run_pipeline.py --target-dropout 0.40 0.60` requests a one-semester midpoint of 50%, above the measured range.
2. Inspect `estimated_base_rate`, `observed_dropout_range`, `clamped` and `actual_dropout_rate` in the report. With targeting enabled, the estimate replaces the base rate supplied in the profile.
3. Check whether your settings and cohort size match the [targeting measurements](#-dropout-targeting). Compare several independent seeds to assess variability.

> **Why:** `dropout_base_rate` is a scaling factor, not the literal rate. The built-in grid now covers base rates 0.01–0.95 for each of 1–4 semesters. Check `observed_dropout_range`, `clamped` and `actual_dropout_rate` in the report. These bounds describe observed means on the measured default-model grid, not universal achievable limits. Raising the base rate above about 0.8 adds little, because the individual risk is capped at 0.90; see [what the calibration estimates](DROPOUT_TARGETING.md#what-the-calibration-estimates) and [calibration measurements](DROPOUT_TARGETING.md).

---

### Calibration Issues

#### Unknown parameter in Sobol

**Error:**
```
ValueError: Unknown PersonaConfig field: 'emplyment_rate' in config.emplyment_rate
```

**Context:** Typo in custom `SobolParameter` name. Caught at setup time before simulations run.

**Action:**
1. Fix the spelling, or
2. Use `auto_bounds()` for auto-generated valid parameters

#### auto_bounds returns empty

**Symptom:** A custom `auto_bounds(...)` selection is empty or omits a parameter.

**Context:** Exclusion filters or clipping can remove candidate parameters. A small positive margin does not by itself imply an empty result; `margin=0` always gives one. `SobolAnalyzer` and `TraitCalibrator` reject an empty selection with `parameters must not be empty; use None for defaults`.

**Action:** Inspect `exclude`, the inclusion flags and the returned bounds. Start with `auto_bounds()` (default margin 0.5) and narrow the space deliberately.

---

### LLM Issues

#### OpenAI API key missing

**Error:**
```
openai.OpenAIError: Missing credentials. Please pass an `api_key`, [...] or set the `OPENAI_API_KEY` [...] environment variable.
```

**Action:**
```bash
export OPENAI_API_KEY="sk-..."
# For Ollama (any non-empty string works):
export OPENAI_API_KEY="not-needed"
python run_pipeline.py --llm --base-url http://localhost:11434/v1 --model "<installed-model-name>"
```

#### LLM cost threshold

**Error:**
```
LLM enrichment blocked: cost $1.2500 exceeds threshold $1.00. Pass confirm_callback=lambda _: True to override.
```

**Action:**
1. CLI: `--cost-threshold 5.0`
2. Python: `SynthEdPipeline(config=PipelineConfig(use_llm=True, cost_threshold=5.0), confirm_callback=your_confirmation_function)` — the callback receives the warning text and must return `True` to proceed
3. Use cheaper model: `--model gpt-4o-mini`

#### Ollama base_url validation

**Error:**
```
ValueError: base_url must use http or https scheme
```

**Action:** Use correct format: `--base-url http://localhost:11434/v1`

---

### Export Issues

#### OULAD CSV missing columns

**Error:**
```
ValueError: studentInfo.csv missing columns: ['disability', 'final_result']
```

**Context:** OULAD CSV files must contain specific columns for calibration target extraction.

**Action:**
1. Download official OULAD dataset: [Kuzilek et al. (2017)](https://doi.org/10.1038/sdata.2017.171)
2. Required columns in `studentInfo.csv`: `code_module`, `code_presentation`, `id_student`, `gender`, `disability`, `final_result`
3. Required columns in `assessments.csv`: `id_assessment`, `code_module`, `code_presentation`. The file itself is required; without it extraction stops with `OULAD assessment catalog missing`
4. Required columns in `studentAssessment.csv`: `id_assessment`, `id_student`, `score`
5. Required columns in `studentVle.csv`: `code_module`, `code_presentation`, `id_student`, `date`, `sum_click`

---

### Runtime Warnings

#### Windows CRLF warnings

```
warning: LF will be replaced by CRLF
```

Harmless. Suppress with: `git config core.autocrlf true`

#### ConstantInputWarning

```
ConstantInputWarning: An input array is constant
```

The validator now checks for constant inputs before computing correlations and emits `status="not_assessed"`, null measurements and a `constant_input` reason. Constant inputs can occur in small populations or when a configured process saturates at a bound. Inspect the affected arrays and repeat across seeds; increasing N alone does not guarantee variance. If this warning appears in an older report or another analysis path, treat the undefined correlation as missing evidence.

#### Student IDs differ between runs

UUIDv7 embeds wall-clock time. Use `display_id` (S-0001) to match students across runs. With fixed source revision, dependencies, seed and configuration, trajectories repeat after matching these labels. Generated UUIDs, timing and generated text can vary. Reordering a labelled cohort can reorder output rows.

`SynthEdPipeline.run()` restarts the random streams on each call. Direct `SimulationEngine.run()` and `StudentFactory` calls continue between calls. Use `reset_random_state()` to restart, never between terms of the same simulation. The caller's global random state stays untouched.

Under one root seed, the factory keeps its persona draws. Separate `SeedSequence` paths handle simulation and the random OULAD fields (`region`, `imd_band`, `date_registration`). The network has its own weekly stream. A separate [registration stream](RANDOM_STREAMS.md#registration-draws) uses the student key and elapsed week at term close. Student draws use a stable digest of the full `display_id` and a week counter that continues across semesters. Week 1 of term two follows week 14 in a 14-week term. An extra draw can still shift later draws for that student in the **same week**. Changed behavior can propagate through later state or ties.

Generated cohorts have unique labels. If any `display_id` is blank, missing or repeated in a multi-student cohort, the engine warns once and uses the original entry positions for the whole group, including across withdrawals. Each student gets a separate stream. Replay requires the same seed and entry order in this case. Supply unique labels to preserve personal streams across permutations. Internal student IDs must still be distinct because they identify the states and records.

#### Calibration data staleness

`CALIBRATION_DATA` and `LEGACY_CALIBRATION_DATA` in `calibration.py` come
from the [enrollment](measurements/dropout-horizons.json) and
[permanent withdrawal](measurements/legacy/dropout-horizons.json) runs.
After changes to behavior or random draws, follow the [measurement protocol](measurements/README.md#reproduce-the-curves)
for both modes. Use `--legacy` for permanent exits in both training and
independent checks. Each table contains 60 means. The pipeline uses its
built-in table. The holdout command checks the supplied evidence against
that table.

---

## ⚖️ Legal Disclaimer

> **SynthEd is under active development and is for research and simulation purposes only.**

The default generator creates **fictional synthetic personas** and simulated interactions from configurable distributions and theory-informed mechanisms. It does not start from individual student records. Custom reference data, user-supplied attributes and optional LLM-generated text require separate privacy assessment; the built-in checks do not establish a formal privacy guarantee.

**By using SynthEd, you acknowledge that:**

- You are **fully responsible** for any use you make of the generated outputs.
- Synthetic data should **not** be presented as real student data without clear disclosure.
- The simulation reflects theoretical models, not empirical observations of specific institutions or populations.
- Outputs are intended for **research, development, and educational purposes** -- not for making decisions about real individuals.
- SynthEd has published releases and is classified as **Beta / under active development**. APIs, default parameters and output formats may change between versions; pin a release or commit and dependencies for reproducible work.
- As with any actively developed software, **bugs, inaccuracies, or incomplete features may exist**. Generated data should be independently validated before use in publications or critical research decisions.
- If using the optional LLM enrichment feature, you are responsible for compliance with the LLM provider's terms of service and content policies.

## 🤝 Responsible Use

SynthEd is designed to **address** ethical challenges in educational data mining, not create them:

- **Fictional generation**: Default personas are sampled without a mapping to individual records. The validator's quasi-identifier grouping check is informational; it does not test linkage to an external dataset or provide differential privacy.
- **Bias awareness**: The simulation parameters (demographics, employment rates, dropout thresholds) reflect configurable assumptions. Users should critically evaluate whether default parameters are appropriate for their research context.
- **Transparency**: Source code, theoretical references and versioned measurement artifacts make the model inspectable. Many weights and thresholds remain modeling choices; a cited theory does not empirically identify every numeric constant.
- **No surveillance**: SynthEd is not designed for, and should not be used for, monitoring or evaluating real students.

## 🙏 Acknowledgments

This project is conceptually inspired by:
- [TinyTroupe](https://github.com/microsoft/tinytroupe) (Microsoft) -- Persona-based multi-agent simulation
- [MiroFish](https://github.com/666ghj/MiroFish) -- Scalable agent-based prediction engine with GraphRAG
- [Agent Lightning](https://github.com/microsoft/agent-lightning) -- RL-based agent optimization framework

OULAD reference data: [Kuzilek, J., Hlosta, M., & Zdrahal, Z. (2017). Open University Learning Analytics Dataset. *Scientific Data*, 4, 170171.](https://doi.org/10.1038/sdata.2017.171)
