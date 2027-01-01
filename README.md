# SynthEd: From synthetic data to simulated learners

[![GitHub release](https://img.shields.io/github/v/release/theaiagent/SynthEd)](https://github.com/theaiagent/SynthEd/releases/latest)
[![Python 3.14](https://img.shields.io/badge/python-3.14-blue.svg)](https://www.python.org/downloads/)
[![CI](https://github.com/theaiagent/SynthEd/actions/workflows/ci.yml/badge.svg)](https://github.com/theaiagent/SynthEd/actions/workflows/ci.yml)
[![pytest](https://img.shields.io/endpoint?url=https://gist.githubusercontent.com/theaiagent/cbf1abd6cdc2134e7e26374de286f2c9/raw/synthed-test-badge.json)](#test-suite)
[![Code style: ruff](https://img.shields.io/badge/code%20style-ruff-000000.svg)](https://github.com/astral-sh/ruff)
[![codecov](https://codecov.io/gh/theaiagent/SynthEd/graph/badge.svg)](https://codecov.io/gh/theaiagent/SynthEd)
[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.19334117.svg)](https://doi.org/10.5281/zenodo.19334117)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)

**Agent-based simulation environment for Open & Distance Learning (ODL) research.** SynthEd generates learning trajectories by combining persona-driven agent modeling with 10 theoretical anchors. Built for researchers in learning analytics, educational data mining, and dropout prediction.

```bash
pip install synthedu
python -c "from synthed.pipeline import SynthEdPipeline; SynthEdPipeline().run(n_students=200)"
```

SynthEd 2 and 3 require Python 3.14. The 1.x releases remain on PyPI for older interpreters:

| Your Python | SynthEd version | Install |
|-------------|-----------------|---------|
| 3.14 | 3.x | `pip install synthedu` |
| 3.10, 3.11, 3.12 | 1.x (final series for these versions) | `pip install "synthedu<2"` |
| 3.13 | 1.x installs, but is not tested on 3.13 | `pip install "synthedu<2"` |

Record both the SynthEd and the Python version with published results.

The [runtime checks](docs/RUNTIME_LIMITS.md) cover clean installations,
dashboard sessions and resource use for 100 and 500 students. A parallel
Sobol worker can keep running after a timeout. Two retries can leave more
than one extra worker alive.

See [Quick Start](#quick-start) for the repository scripts and development setup. The `main` branch can contain changes beyond the latest published package. Version 3.0.0 gives different results than 2.0.0 for the same seed. See the [changelog](CHANGELOG.md) for the measured differences and the changes that existing code may need.

**Results on this branch differ from 3.0.0 for the same seed.** The [transactional distance correction](docs/THEORY.md#scale-of-transactional-distance) allows distance to lower engagement and perceived value under the default courses. A separate change starts each term, including a return after a gap, from the current persona's engagement probability. Set `engagement_recovery` to `0.05` to keep the previous break rule.

**Registration and social integration change multi-term results.** Students who finish in phase 4 now miss the next registration with their individual dropout risk. A last-week behavioral decision in phase 5 still guarantees a miss. Each break moves social integration toward the student's first-term value. Both rules are [modeling assumptions](docs/THEORY.md#registration-at-term-close). In three untargeted cohorts of 1,000 students, mean four-term dropout was 63.97%. The [targeting curves](docs/DROPOUT_TARGETING.md) now include 30–45% for two and four terms. The one-term curve still ends at 37.12%, below the 37.5% midpoint.

**Replaying earlier work.** The same seed gives different results than in 2.0.0. Student generation, weekly simulation, network formation and OULAD export use separate random streams. A separate model change makes all students read the same pre-update peer values. Pin the revision and dependencies when reproducing earlier results. See the [three-stage comparison](docs/RANDOM_STREAMS.md) and [rules for student IDs](docs/GUIDE.md#student-ids-differ-between-runs).

SynthEd models each student's evolving motivations, decisions, and life context. Calibration fits selected aggregate outcomes; passing validation checks does not establish that every simulated trajectory matches a real learner.

---

## Why SynthEd?

| Research need | SynthEd support |
|---------------|-----------------|
| **Access to learner data** | Generate fictional agents from configurable population distributions |
| **Dropout scenarios** | Adjust model parameters or estimate a base rate from measured targeting curves |
| **Longitudinal data** | Generate weekly interactions from evolving persona, memory and network state |

---

## Key Features

### Simulation Engine
- **10 Theory Modules** -- Tinto, Bean & Metzner, Kember, SDT, Garrison CoI, Moore, Rovai, Baulke, Epstein & Axtell, Gonzalez (plus three simulation mechanisms for unavoidable withdrawal, positive events and shared engagement decline)
- **TheoryModule Protocol** -- 4-phase dispatch (individual, network, post-peer, engagement). Phase-method classes with no-argument constructors are auto-discovered; engagement-only classes require engine instantiation and inclusion in the engagement dispatch list
- **Continuous Persona Spectrum** -- Employment intensity, family responsibility and internet reliability use [0,1] scales. Employment and family responsibility combine zero-valued groups with Beta-distributed positive levels; the model also retains categorical states and decision thresholds
- **Multi-Semester Simulation** -- Carry GPA, coping and dropout phases across terms. Recompute starting engagement from the persona by default. Set `simulation.n_semesters` and optional `carry_over_config` in a [CLI profile](docs/GUIDE.md#custom-institution-profile-json).
- **Enrollment history** -- New runs model nonrenewal, return and removal. Dropout counts students outside enrollment at the reporting date. See [status and file formats](docs/GUIDE.md#enrollment-history). Earlier files without the switch keep the legacy model. Set `model_enrollment=False` to reproduce it explicitly.
- **Grade Feedback Loop** -- Raw perceived mastery informs cost-benefit, non-fit perception and competence beliefs. At [semester breaks](docs/THEORY.md#semester-breaks) the transcript GPA feeds into prior GPA, so the grade floor can change later raw scores.

### Calibration & Validation

Custom Sobol screens can require [ordered engagement thresholds](docs/GUIDE.md#optional-phase-ordering). The default screen keeps the original independent ranges.

- **[One-at-a-time sensitivity](docs/GUIDE.md#one-at-a-time-sensitivity)** -- Compare full-range slopes across five seeds with uncertainty and possible ranks. The grid and tornado chart use the first seed.
- **[OULAD comparison](docs/GUIDE.md#validate_against_oulad--reference-comparison)** -- Pass the fitted result to track the calibration modules and validate on separate simulation seeds.
- **Sobol Sensitivity** -- Rank 66 parameters by cross-seed total effects using seeds 42, 7 and 123 by default. See conditional intervals and per-seed estimates. Vary `--sample-seed` to check [ranking stability](docs/CALIBRATION_METHODOLOGY.md#cli-seeds-and-failure-behavior). Results depend on the [screening ranges](docs/CALIBRATION_METHODOLOGY.md#screening-domain-and-profile-limits), including parameters later held fixed.
- **Optional optimizer profile screen** -- Add `--screen-at-optimizer-profile` to calibration to vary only the 53 searchable parameters while holding the optimizer's population and institution fixed. See [scope and workload](docs/CALIBRATION_METHODOLOGY.md#screening-at-the-optimizer-profile).
- **NSGA-II Calibration** -- Multi-objective optimization with Pareto front, parallel `--workers N` support, adaptive parameter bounds
- **5-Level Validation Suite** -- Checks distributions, correlations, temporal coherence, synthetic-record uniqueness and backstories. Reports count passed, failed and unassessed checks. Whole-year ages and default prior GPA are generator consistency checks. Final transcript GPA spread remains unvalidated. Nine correlations use expected directions as model assumptions. See [validation methods](docs/THEORY.md#-validation-suite) and [how to read the results](docs/GUIDE.md#failed-validation-checks).

### Configuration
- **[Dashboard runs](docs/GUIDE.md#dashboard-simulation-jobs)** -- Keep editing the form while the simulation runs in a separate process. All sessions on the same app process share one simulation slot.
- **[Dashboard imports](docs/GUIDE.md#dashboard-configuration-files)** -- Restore the complete saved configuration, edit visible controls and retain the original calendar, references and semester carry-over settings. A pending import can be cancelled with Reset.
- **InstitutionalConfig** -- 5 institution-level quality parameters that modulate theory constants. `support_services_quality` scales 13 Baulke dropout phase thresholds
- **GradingConfig** -- Dual-hurdle pass requirements, exam-only and continuous assessment modes, relative grading with t-score cohort normalization
- **EngineConfig** -- 70 frozen engine constants with validation, overridable via `dataclasses.replace()`
- **PipelineConfig** -- Frozen dataclass grouping 18 pipeline settings. JSON reload automatically restores event-week keys and custom carry-over objects for reproducibility ([example](docs/GUIDE.md#pipelineconfig-recommended))

### Data & Integration
- **OULAD schema export** writes seven CSV tables for one semester. Keep `environment.semester_name` fixed to replay a presentation across dates. Use `studentInfo.final_result` for course outcomes. Assessment weights are placeholders. [Click counts](docs/GUIDE.md#replaying-and-interpreting-an-oulad-export) averaged 30.77 per active enrollment in three 500-student runs, with 12 of 22 sites unused. The simulated activity mix and volumes differ from OULAD. A combined export still fails before writing files. The [multi-semester design](docs/specs/multisemester-oulad.md) describes a proposed extension.
- **Optional LLM Enrichment** -- Add persona-grounded backstories via OpenAI, Ollama or a compatible provider while keeping the same simulated students and outcomes for a given seed
- **Benchmark Reports** -- The default profile uses seed 3. Pass `--benchmark --seed 0` to override it. Reserve benchmark cohorts separately from [calibration and validation](docs/CALIBRATION_METHODOLOGY.md#4-cross-seed-validation).

---

## Quick Start

```bash
git clone https://github.com/theaiagent/SynthEd.git
cd SynthEd
pip install -e ".[dev]"              # Dev install (no LLM)
pip install -e ".[dev,llm]"          # Dev install with LLM support
pip install -e ".[dev,report]"       # Dev install with HTML/PDF reports (then: python -m playwright install chromium)
python run_pipeline.py              # 200 students, 14 weeks
python run_pipeline.py --n 500      # Custom population
python run_pipeline.py --oulad      # OULAD-compatible export
python run_pipeline.py --benchmark  # Run default benchmark profile
python run_calibration.py --workers 4  # Parallel NSGA-II calibration
```

```python
from synthed.pipeline import SynthEdPipeline
from synthed.pipeline_config import PipelineConfig

config = PipelineConfig(output_dir="./output", seed=42)
pipeline = SynthEdPipeline(config=config)
report = pipeline.run(n_students=300)
print(f"Dropout: {report['simulation_summary']['dropout_rate']:.1%}")
```

---

## Population settings and reproducibility

The same seed now creates a different population than earlier versions.
Employment, family responsibility and disability prevalence experiments
preserve unrelated generated traits for each student. See the
[paired comparisons](docs/RATE_CHANGES.md) and pin the revision when replaying a cohort.

Match the cohort size when comparing peer networks. Larger classes offer more opportunities to connect. A demographic label in the export does not imply a causal effect on grades or dropout. See [attribute roles](docs/GUIDE.md#population-attributes-and-outcomes) and [network size](docs/GUIDE.md#cohort-size-and-peer-exposure).

The default self-regulation and financial stress settings now describe stored population values. Existing unmarked JSON files load with a warning and retain the old parameter meanings. Direct Python callers should [check their targets](docs/GUIDE.md#population-targets-and-saved-settings).

The new defaults preserve the draws for these two traits. **The same seed can still give different outcomes** because prior education and time away from study now depend on age. The corrected history feeds academic integration and skills. See the [assumptions and limits](docs/THEORY.md#population-model).

## Use Cases

1. **Dropout Prediction** -- Generate labeled training data with known ground-truth trajectories
2. **Intervention Simulation** -- Model "what-if" scenarios by adjusting population parameters
3. **Synthetic Benchmarking** -- Share clearly labeled simulated datasets and their configurations for reproducible research

---

## Documentation

| Document | Content |
|----------|---------|
| **[User Guide](docs/GUIDE.md)** | Installation, configuration, calibration pipeline, OULAD export, LLM enrichment, troubleshooting |
| **[Theory & Architecture](docs/THEORY.md)** | 10 theoretical anchors, factor clusters, architecture diagram, project structure, validation suite, test inventory |
| **[Dropout Targeting](docs/DROPOUT_TARGETING.md)** | Horizon-specific curves, measurement provenance, held-out seed checks and targeting limits |
| **[Calibration Methodology](docs/CALIBRATION_METHODOLOGY.md)** | Sobol and NSGA-II settings, sampling uncertainty and identifiability limits |
| **[Calibration Scope](docs/CALIBRATION_SCOPE.md)** | Paired grading policies, reference populations and loss components |
| **[Parameter sources](docs/PARAMETER_PROVENANCE.md)** | Published evidence, assumptions, measurement records and unresolved references |
| **[Scores and Engagement](docs/ENGAGEMENT_EVIDENCE.md)** | Score spread, grading modes and weekly engagement under both enrollment settings |
| **[Long-Horizon Diagnosis](docs/LONG_HORIZON_DIAGNOSIS.md)** | Engagement trajectories, mechanism ablations and the next calibration steps |
| **[Contributing](CONTRIBUTING.md)** | Development checks, theory registration and review requirements |

---

## Roadmap

- [x] Multi-semester simulation with carry-over
- [x] 10 theory modules (Tinto, Bean & Metzner, Kember, SDT, Garrison, Moore, Rovai, Baulke, Epstein & Axtell, Gonzalez)
- [x] Trait-based calibration (Sobol + Optuna + OULAD validation)
- [x] Benchmark reports with CLI (`--benchmark`)
- [x] OULAD-compatible 7-table export
- [x] LLM enrichment with cost control and streaming
- [x] Disability severity (Beta distribution)
- [x] InstitutionalConfig (5 quality parameters modulating theory constants)
- [x] NSGA-II multi-objective calibration with Pareto front
- [x] GradingConfig (configurable grading policy: dual-hurdle, exam-only)
- [x] EngineConfig (70 frozen engine constants with validation)
- [x] Relative grading (t-score cohort normalization)
- [x] PipelineConfig (frozen pipeline configuration with JSON serialization)
- [x] TheoryModule Protocol (phase-based dispatch with auto-discovery)
- [x] Engine modularization (state.py, grading.py, statistics.py)
- [x] Engagement protocol unification (4th phase: `contribute_engagement_delta`)
- [x] Spectrum refactoring (binary → continuous for employment/family/internet)
- [ ] GraphRAG integration (curriculum modeling)
- [ ] LLM-augmented mode (forum posts, assignment text)
- [ ] Parquet/Arrow export
- [x] PyPI package publication (`pip install synthedu`)
- [x] Interactive dashboard (Shiny + Plotly, dark/light themes, presets, validation)

---

## Legal Disclaimer

> **Privacy by design:** SynthEd's default generator creates fictional personas from configurable distributions, not from individual student records. If you supply your own data or enable LLM text, review that content separately. Outputs are intended for research, development, and educational purposes. SynthEd is under active development -- APIs and output formats may change between versions.

See full [Legal Disclaimer](docs/GUIDE.md#-legal-disclaimer) and [Responsible Use](docs/GUIDE.md#-responsible-use) guidelines.

---

## Contributing

Contributions welcome! See [CONTRIBUTING.md](CONTRIBUTING.md) for development setup and review requirements.

```bash
ruff check synthed/ tests/ --select E,F,W --ignore E501
python -m pytest tests/ -q --tb=short
python -m synthed.doc_facts
```

## Test Suite

With the development dependencies installed, pytest runs in parallel with up to
4 workers. Use `python -m pytest tests/ -n 0 -q --tb=short` for serial debugging;
see [CONTRIBUTING.md](CONTRIBUTING.md#development-setup) for worker controls.

[THEORY.md](docs/THEORY.md#-test-suite) contains the generated test inventory. `python -m synthed.doc_facts` checks the source-derived inventory and documented parameter counts. Actual pytest collection and skips depend on installed optional dependencies and browser availability. The CI test job installs the `report` extra and Chromium, so the report tests run there.

The pytest badge shows the latest usable JUnit report from `main`. Skipped tests count toward the total only. A failed test step turns the badge red, for example `6/9 passed (2 failed), 1 skipped`. If no usable report was written, the badge keeps the previous result. Check the CI status for the run itself.

---

## License

MIT License. See [LICENSE](LICENSE).

## Citation

If you use SynthEd in your research, please cite using the [CITATION.cff](CITATION.cff) file or the Zenodo DOI above.

## Contributors

| Contributor | Role |
|-------------|------|
| [Halis Aykut Cosgun](https://orcid.org/0000-0003-0166-6237) | Lead Developer, Data Scientist & AI Engineer, Researcher -- Yozgat Bozok University |
| [Evrim Genc Kumtepe](https://orcid.org/0000-0002-2568-8054) | Research Advisor -- Anadolu University |

## Acknowledgments

AI assistance was used for implementation, testing, code review, and documentation. The maintainers are responsible for all design decisions and results.

Conceptually inspired by [TinyTroupe](https://github.com/microsoft/tinytroupe) (Microsoft), [MiroFish](https://github.com/666ghj/MiroFish), and [Agent Lightning](https://github.com/microsoft/agent-lightning). OULAD reference data: [Kuzilek et al. (2017)](https://doi.org/10.1038/sdata.2017.171).
