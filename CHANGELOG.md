# Changelog

All notable changes to SynthEd are documented here.

## [Unreleased]

### Changed

**Registration and social integration across terms.** Two modeling
assumptions without empirical sources change seeded multi-term results.
Related to [#255](https://github.com/theaiagent/SynthEd/issues/255) and
[#253](https://github.com/theaiagent/SynthEd/issues/253).

- A student finishing in phase 4 misses the next registration with
  probability `base_dropout_risk`. A last-week phase 5 decision still
  guarantees a miss. One-term dropout is unchanged, although a pending
  nonrenewal flag can differ.
- Each break, including a full term away, retains `social_integration_decay`
  of the difference from the student's first-term social integration.
  The saved name and default of 0.70 stay the same. This applies in both
  models. No setting restores the two previous rules.

[Paired dropout percentages](docs/measurements/README.md#registration-and-social-integration)
for 1,000 students per seed at the default base rate 0.46, without targeting,
compare `bff9b83` with both changes.

| Model and duration | Seed 42 | Seed 7 | Seed 123 | Mean |
|---|---:|---:|---:|---:|
| Enrollment, 1 term | 28.9 → 28.9 | 28.0 → 28.0 | 29.6 → 29.6 | 28.83 → 28.83 |
| Enrollment, 4 terms | 68.4 → 64.2 | 66.4 → 63.8 | 67.5 → 63.9 | 67.43 → 63.97 |
| Permanent withdrawals, 1 term | 35.1 → 35.1 | 32.0 → 32.0 | 35.3 → 35.3 | 34.13 → 34.13 |
| Permanent withdrawals, 4 terms | 68.2 → 64.8 | 66.9 → 62.5 | 68.7 → 64.7 | 67.93 → 64.00 |

At four terms the unchanged Bäulke phase 5 limit of 50% was exceeded
on seeds 42 and 123 and on 5 of 20 additional seeds (61001–61020).
None exceeded it before. The [enrollment curves](docs/DROPOUT_TARGETING.md)
now cover 30–45% at two and four terms. Untargeted four-term dropout
still averages **63.97%** on the three primary seeds. At the selected
four-term base rate, first-term dropout averaged only 5.08% on seeds
142–146. The timing of departures has not been compared with real data.
[#142](https://github.com/theaiagent/SynthEd/issues/142) stays open.

**The shared weekly engagement decline now follows the run calendar.**
This [modeling assumption](docs/THEORY.md#shared-engagement-decline)
has no empirical source. The deduction continues to shrink across
semester breaks, including terms spent outside enrollment. Tinto
integration contributes separately. The same coefficients and setting
names apply. No setting restores the restart at each term.
Related to [#251](https://github.com/theaiagent/SynthEd/issues/251).

[Paired default runs](docs/measurements/README.md#shared-engagement-decline)
with enrollment enabled, 1,000 students and no targeting gave the
following dropout percentages. One-term dropout was unchanged.

| Terms | Seed 42 | Seed 7 | Seed 123 | Mean |
|---|---:|---:|---:|---:|
| 1 | 28.9 → 28.9 | 28.0 → 28.0 | 29.6 → 29.6 | 28.83 → 28.83 |
| 4 | 74.8 → 68.4 | 75.9 → 66.4 | 75.4 → 67.5 | 75.37 → 67.43 |

Before the subsequent registration and social integration changes, the
[enrollment curves at `bff9b83`](https://github.com/theaiagent/SynthEd/blob/bff9b83/docs/DROPOUT_TARGETING.md)
had minimum means of 61.64% after two terms and 62.28% after four.

**Missed work changes seeded results.** Three unsourced modeling
assumptions revise [#251](https://github.com/theaiagent/SynthEd/issues/251)
items 3 and 4. Each course tracks its own streak and a submission clears
only that course. Engagement and SDT competence incur a streak penalty
based on the longest streak only in a week with a new miss. Without graded
work, SDT competence and Tinto academic integration lose ground from
inactivity only when an active course has an assignment, midterm or final
due. No setting restores the previous rules.

[Paired default runs](docs/measurements/README.md#missed-work) with
enrollment enabled, 1,000 students and no targeting gave these dropout
percentages at term close.

| Terms | Seed 42 | Seed 7 | Seed 123 | Mean |
|---|---:|---:|---:|---:|
| 1 | 37.2 → 28.9 | 36.2 → 28.0 | 37.7 → 29.6 | 37.03 → 28.83 |
| 4 | 82.6 → 74.8 | 81.6 → 75.9 | 84.9 → 75.4 | 83.03 → 75.37 |

The relationship between goal commitment and engagement weakened.
Over seeds 61001–61020 at N=500, mean four-term r fell from 0.241 to 0.150.
On the [missed-work curve](https://github.com/theaiagent/SynthEd/blob/958e65f/docs/DROPOUT_TARGETING.md), the
one-term maximum of 37.12% falls short of the 37.5% midpoint. A 30–45%
request now clamps to 0.95 with low confidence. All five independent
one-term runs still met the request. Before the shared decline change, the two- and four-term minima were 61.92% and 68.00%.

**Transactional distance changes seeded results.** [Transactional distance](docs/THEORY.md#scale-of-transactional-distance)
is 0.5 when all inputs are 0.5, even if the weights change. With the default
courses, the old scale gave every student a weekly engagement bonus and
raised perceived value at every recalculation. Both effects can now be
negative, and the distance condition for non-fit can be met. The private
constant `moore._OFFSET` was removed ([#205](https://github.com/theaiagent/SynthEd/issues/205)).

Dropout at term close (%) for 1,000 students with enrollment enabled and
no targeting. Each group lists seeds 42, 7 and 123 in order. The
[paired measurements](docs/measurements/distance-scale.json) use
`eca549b` as the baseline.

| Scale | 1 term | Mean | 4 terms | Mean |
| --- | --- | ---: | --- | ---: |
| Before | 26.5 / 23.8 / 25.5 | 25.27 | 74.1 / 73.1 / 75.6 | 74.27 |
| Distance correction alone | 37.2 / 36.2 / 37.7 | 37.03 | 88.9 / 86.1 / 88.8 | 87.93 |

Among students entering each term, mean within-term dropout changed from
25.3 / 14.5 / 19.6 / 22.9% to 37.0 / 21.6 / 30.7 / 31.6% in terms 1–4.

**New default for engagement at term start.** Continuing and returning
students now start from the carried persona's base engagement probability.
Omitting `engagement_recovery` or setting it to `null` in JSON selects this
modeling assumption. Set `"engagement_recovery": 0.05` in `carry_over_config`
to retain the old rule. A custom cap requires a numeric recovery value.
Related to [#253](https://github.com/theaiagent/SynthEd/issues/253) and
[#255](https://github.com/theaiagent/SynthEd/issues/255).

In the [paired comparison](docs/measurements/semester-engagement.json)
with the distance correction in place, four-term dropout for the same
seeds fell from 88.9 / 86.1 / 88.8% (mean 87.93%) to 82.6 / 81.6 / 84.9%
(mean 83.03%). One-term results stayed identical. The exam, workload,
cost-benefit and phase rules are unchanged.

Before the missed-work changes, the [earlier curves](https://github.com/theaiagent/SynthEd/blob/c11fd64/docs/DROPOUT_TARGETING.md)
gave enrollment minima of 68.60% and 78.00% for two and four terms. The five independent one-term
runs met the target and all ten longer runs exceeded it. With permanent
withdrawals (`model_enrollment=False`), all 15 independent runs met the
same target. The measurement script now accepts `--legacy` for this mode.
[#142](https://github.com/theaiagent/SynthEd/issues/142) remains open for
remeasurement after #253 and #255.

### Added

- [Runtime checks](docs/RUNTIME_LIMITS.md) for isolated installations, report rendering, two dashboard sessions, worker recovery and resource use ([#144](https://github.com/theaiagent/SynthEd/issues/144)). The dashboard accepted a new run after a worker died. In parallel Sobol timeout experiments on Windows and Linux, blocked workers survived both retries. [Cleanup remains open](https://github.com/theaiagent/SynthEd/issues/328).

### Fixed

- The [runtime checks](docs/RUNTIME_LIMITS.md) now keep pools alive while queued work is cancelled and poll for worker exit within the existing deadline. The [production cleanup issue](https://github.com/theaiagent/SynthEd/issues/328) remains open.
- The [dashboard](docs/GUIDE.md#dashboard-simulation-jobs) stays responsive during simulation. Each app process accepts one run at a time across all sessions. A second click reports that the simulation is busy. Only the session that started the run receives its result. If the worker exits unexpectedly, the next request can start a fresh worker. Interrupted runs are never replayed automatically ([#140](https://github.com/theaiagent/SynthEd/issues/140)).

## [3.0.0] - 2026-12-28

**The same seed gives a different cohort and different outcomes than in 2.0.0, also with default settings.** Do not combine data generated by the two versions. To reproduce earlier results, install the version that produced them, for example `pip install "synthedu==2.0.0"`. Like 2.x, this version requires Python 3.14.

Dropout in untargeted default runs, in percent at seeds 42, 7 and 123. In 3.0.0 it is the share of the starting cohort that is not enrolled at the end of the run, so students who return are not counted; in 2.0.0 every exit was permanent. Both versions ran on Python 3.14.6 with numpy 2.5.5 and scipy 1.18.1.

| Students | Semesters | 2.0.0 | Mean | 3.0.0 | Mean |
|---:|---:|---|---:|---|---:|
| 500 | 1 | 32.0 / 33.4 / 37.0 | 34.1 | 27.4 / 23.2 / 24.2 | 24.9 |
| 500 | 2 | 60.4 / 64.8 / 64.2 | 63.1 | 58.0 / 54.4 / 57.4 | 56.6 |
| 500 | 4 | 88.2 / 89.2 / 88.8 | 88.7 | 74.4 / 71.8 / 74.4 | 73.5 |
| 1,000 | 1 | 32.1 / 34.2 / 36.2 | 34.2 | 26.5 / 23.8 / 25.5 | 25.3 |
| 1,000 | 2 | 60.7 / 62.3 / 62.9 | 62.0 | 58.8 / 56.4 / 57.5 | 57.6 |
| 1,000 | 4 | 88.4 / 89.5 / 87.9 | 88.6 | 74.1 / 73.1 / 75.6 | 74.3 |

- New runs model enrollment between semesters: students can fail to register, return or be removed ([#287](https://github.com/theaiagent/SynthEd/issues/287), [#252](https://github.com/theaiagent/SynthEd/issues/252)). `model_enrollment=False` restores permanent withdrawal, but not the cohorts of earlier versions. A configuration saved by 2.0.0 has no such setting and loads with the enrollment model off.
- Population settings have a new meaning in direct Python calls ([#210](https://github.com/theaiagent/SynthEd/issues/210), [#234](https://github.com/theaiagent/SynthEd/issues/234)), prior education depends on age ([#211](https://github.com/theaiagent/SynthEd/issues/211)), and a changed prevalence rate no longer replaces unrelated student attributes ([#256](https://github.com/theaiagent/SynthEd/issues/256)).
- Dropout decisions, peer influence, weekly engagement and semester breaks follow corrected rules ([#252](https://github.com/theaiagent/SynthEd/issues/252), [#253](https://github.com/theaiagent/SynthEd/issues/253), [#227](https://github.com/theaiagent/SynthEd/issues/227), [#228](https://github.com/theaiagent/SynthEd/issues/228), [#231](https://github.com/theaiagent/SynthEd/issues/231)). Entries below that give a measurement state the revision or model it belongs to; several predate later changes in this release.
- Not solved: dropout after four semesters is still high, and the project has no sourced reference value for it. A target of 30–45% cannot be reached at two or four semesters with the default configuration, because the lowest measured means are 49.5% and 63.1% ([targeting](docs/DROPOUT_TARGETING.md)). The transactional distance scale does not match the neutral point and threshold of the rules that read it ([#205](https://github.com/theaiagent/SynthEd/issues/205), [description](docs/THEORY.md)).

### Breaking

- Changing employment, family responsibility or disability prevalence preserves unrelated student attributes (#256). The generator now draws all three magnitudes for every student. **The same seed produces a different cohort than earlier releases**, even at default rates or with enrollment modeling off. [Paired measurements](docs/RATE_CHANGES.md) include the grading and sensitivity changes. The untargeted benchmark at seed 3 moved from 26.5% to 31.2%, within the unchanged 20–45% range.
- Repeating the [targeting measurements](docs/DROPOUT_TARGETING.md) after the population change moved the one-term base rate for a 30–45% request from 0.95 to 0.90. Independent results within range were 4/5, 2/5 and 0/5 for one, two and four terms. The archived permanent-withdrawal lookup still uses its original cohorts.

- New runs enable enrollment history by default (#287, #252). A last-week behavioral decision now closes the term with grades, even in a one-term run. Identical seeds can produce different results. The next missed registration counts as a departure. Returns can reduce current dropout while the ever-left count persists. New CSV exports add status fields and `enrollment_history.csv`. Set `model_enrollment=False` for the legacy behavior. Saved files without the switch retain it.
- Targeting and calibration now support the enrollment model. The [initial enrollment curves](https://github.com/theaiagent/SynthEd/blob/8177d9a/docs/DROPOUT_TARGETING.md) used current dropout at the reporting date (#142). Before the population change in #256, four of five independent runs met the 30–45% range at one semester and none at two or four. The default untargeted benchmark at seed 3 (N=1,000) changed from 30.1% to 26.5% when enrollment was enabled. No profile limits, validation thresholds or model coefficients changed.

- The phase 4 financial-stress trigger has been retired. `auto_bounds()` no longer offers `baulke._TRIGGER_FINANCIAL_THRESHOLD`. Remove it from custom Sobol parameter lists before rerunning them. The analyzer rejects this obsolete name. The built-in 66-parameter screen is unchanged.

- With the default minimum age of 18 and education shares (50% high school, 30% associate, 20% bachelor), generation fails if the upper bound of `age_range` is 25 or lower. Use `age_range=(18, 26)` to keep those shares. To keep `(18, 25)`, for example, set `prior_education_distribution={"high_school": 0.55, "associate": 0.30, "bachelor": 0.15}`. See [education shares and age ranges](docs/GUIDE.md#education-shares-and-age-ranges) ([#211](https://github.com/theaiagent/SynthEd/issues/211)).
- Direct Python `PersonaConfig` calls now interpret `self_regulation_mean`, `self_regulation_std` and `financial_stress_mean` as population moments after clipping and two-decimal storage. Infeasible targets and positive SDs too close to a limit raise errors. The converted defaults preserve the original draws. See the [migration guide](docs/GUIDE.md#population-targets-and-saved-settings) ([#210](https://github.com/theaiagent/SynthEd/issues/210), [#234](https://github.com/theaiagent/SynthEd/issues/234)).

### Changed

- [Automatic sensitivity bounds](docs/GUIDE.md#generated-bounds-on-a-unit-scale) cap normalized thresholds and fractions at one ([#259, item 3](https://github.com/theaiagent/SynthEd/issues/259)). At the default margin this moves the upper bounds of `engine._HIGH_QUALITY_THRESHOLD`, `baulke._EXHAUSTION_THRESHOLD` and `baulke._WITHDRAWAL_WEEK_FRACTION` from 1.05 to 1.00. Rerunning a screen or trait calibration with `auto_bounds()` can change its results. The built-in 66-parameter screen, explicit ranges and simulation defaults are unchanged.

- The phase 4 dropout decision now counts a temporary environmental shock in every active week, including its arrival and last week ([#252, item 4](https://github.com/theaiagent/SynthEd/issues/252)). High financial stress still affects shock probability and other parts of the model. Exhaustion, low perceived cost-benefit and low mastery still count as separate triggers.
  - With 1,000 students, four 14-week semesters, no targeting and seeds 42, 7 and 123, mean dropout among each semester's entrants changed from 31.30%, 35.83%, 29.14% and 24.27% to 26.43%, 36.88%, 30.38% and 26.63%. The rise from the first semester to the second grew from 4.53 to 10.45 percentage points. Later exits offset most of the first-semester decrease. Four-semester cumulative dropout changed from 76.33% to 76.27%. These runs describe timing within the model and cannot establish whether it better reflects real students.
  - The default benchmark at seed 3 changed from 34.9% to 30.1% dropout, within the unchanged 20–45% range.
- Before the enrollment rollout, the [legacy targeting curves](https://github.com/theaiagent/SynthEd/blob/f8d5383/docs/DROPOUT_TARGETING.md) were remeasured with 500 students, the same 15 base rates and seeds 42–46. The same target can now select a different `dropout_base_rate`. For one semester, a 30–45% target now selects 0.95 instead of 0.597656. The requested midpoint exceeds the highest measured mean of 36.16%, so the mapper reports `clamped=true`.
  - Before the trigger change, [the previous model](https://github.com/theaiagent/SynthEd/commit/2448e88) with its original lookup already missed the 30–45% range in one of 15 independent runs on seeds 47–51. One-semester dropout at seed 51 was 29.4%. The active-shock model without enrollment also missed that case at 29.2%. The other 14 runs met the unchanged range.

- Unmarked saved settings, including v2.0.0 files, restore the original normal inputs with a warning in the CLI, configuration loader and dashboard. New JSON uses `parameter_semantics`. Benchmark and dashboard presets preserve their original trait draws. Sobol, OAT and trait calibration now use [converted ranges](docs/CALIBRATION_METHODOLOGY.md#population-parameters).
- The same seed can produce different outcomes because prior education now depends on age and the study gap respects the qualification's assumed completion age. Infeasible education shares raise an error during dashboard import, preflight and generation. The corrected history affects academic integration and skills in both parameter modes ([#211](https://github.com/theaiagent/SynthEd/issues/211)).
- The same seed now produces different results from the previous revision. Student generation, simulation and OULAD export use distinct streams under one seed. The engine assigns a separate stream to the network and one per student and absolute week. A draw can still shift later draws within that student-week. Multi-student cohorts with blank or repeated `display_id` values warn once and use entry positions throughout ([#241](https://github.com/theaiagent/SynthEd/issues/241), [#258](https://github.com/theaiagent/SynthEd/issues/258)).
- **Peer model change.** After network formation, students now read engagement and dropout phase from one snapshot just before peer influence. Stable network ordering removes the input-order effect for unique labels. The [three-stage measurements](docs/RANDOM_STREAMS.md) separate this change from the random streams.
- Full calibration reserves the union of screening and search seeds, then uses 0, 1, 2 for Pareto re-evaluation and ten other seeds for validation by default. The benchmark profile moves from seed 42 to 3. Explicit overlaps raise an error naming the seed. Calibration files include a configurable `seed_plan`. Benchmark reports record the effective seed and `--benchmark` honors an explicit `--seed`. OULAD comparisons can exclude extra cohorts via `reserved_seeds` ([#258](https://github.com/theaiagent/SynthEd/issues/258)).
- Sobol screening now uses cross-seed total effects by default with simulator seeds 42, 7 and 123. The same 34,816 design rows in full mode now require 104,448 simulations. Set `seeds` or `--seeds` to choose replicates. An explicit single seed retains the original estimator and reports that it contains seed noise. Signed, unrounded ST determines rank. The output includes per-seed indices, both averages, conditional intervals and flags for selected parameters whose interval contains zero. The 20-place budget and three reserved places are unchanged. See [cost estimates](docs/CALIBRATION_METHODOLOGY.md#computational-budget) and [#219](https://github.com/theaiagent/SynthEd/issues/219).
- For OAT grid points, `dataclasses.asdict(point)` now emits `point_slope` in place of `normalized_sensitivity`. The old attribute remains readable with a warning. Ranks compare only effects distinguishable from noise.
- OULAD comparisons now accept differences exactly on the absolute or relative tolerance boundary for each seed and the aggregate. All three tolerances are unchanged.
- `validate_against_oulad` now uses three simulation seeds outside the recorded calibration set by default. Repeating an old default call can change its values and grade. Pass the full calibration result to retain fitted modules and seeds. Plain dictionaries without `calibration_seeds` warn that seed separation is unverified. Unknown modules display as unknown. Known seed overlap raises an error. Resuming a study now requires matching module and trial provenance ([#223](https://github.com/theaiagent/SynthEd/issues/223)).
- `run_oat_sweep()` now provides one summary per parameter in `.rankings` using signed endpoint slopes across seeds 42, 7, 123, 456 and 789. Uncertain effects have no rank or a range of possible ranks. Only the first seed supplies the original grid and tornado data. Four more seeds add 48 endpoint runs. For 200 students, six parameters and five steps the default increased from 31 simulations (21.06 s) to 79 (53.49 s) in one local comparison after warm-up. Reading `normalized_sensitivity` still returns the original point slope with a deprecation warning ([#244](https://github.com/theaiagent/SynthEd/issues/244)).
- The Sobol sample design now uses `seed` by default, including zero. Set `sample_seed` or `--sample-seed` to change the design while holding the simulation and bootstrap seeds fixed. The analyzer checks that supplied seeds are nonnegative integers. Results record both seeds. The CLI saves the dropout ranking used for calibration. Repeating a design can reproduce a ranking without establishing its reliability across designs ([#313](https://github.com/theaiagent/SynthEd/issues/313)).
- `SemesterCarryOverConfig` now rejects invalid values in the remaining nine settings at construction and identifies the field. Eight unit-scale settings require finite numbers in [0, 1]. Phase regression requires a nonnegative integer and stops at phase zero even for unsigned counts. Defaults are unchanged ([#312](https://github.com/theaiagent/SynthEd/issues/312)).
- The pipeline checks the current age range and prior GPA reference after the optional confirmation step. An invalid prior GPA reference now stops the run before it can replace an existing export.
- Prior GPA validation uses independent `prior_gpa_mean` and `prior_gpa_std` references. The discrete KS distance uses the exact clipped, rounded normal distribution and the p-value uses Monte Carlo sampling. The benchmark's `gpa_mean` still targets mean final GPA. The stored `gpa_std` measures assessment scores. Student-level final GPA spread remains unvalidated ([#201](https://github.com/theaiagent/SynthEd/issues/201), [#225](https://github.com/theaiagent/SynthEd/issues/225), [#250](https://github.com/theaiagent/SynthEd/issues/250)).
- **GPA reference migration.** Custom `gpa_mean` or `gpa_std` values without either prior GPA field now trigger a warning. Only `prior_gpa_mean` and `prior_gpa_std` set the reference for `gpa_distribution`. Older configurations retain their legacy values and use the prior defaults until updated. See the [migration note](docs/GUIDE.md#failed-validation-checks).
- Whole-year ages now undergo an internal consistency check against the configured Beta(2, 5) generator. Changing `age_mean` or `age_std` warns that these values are descriptive only. The report shows both alongside the observations. The unchanged `configs/default.json` and built-in benchmark load quietly. Age and prior GPA together added two passes out of 22 assessed checks in each [measured run](docs/GUIDE.md#failed-validation-checks), with identical student outcomes ([#204](https://github.com/theaiagent/SynthEd/issues/204)).
- Nine correlation rows keep their IDs and one-sided decision rules. The report and dashboard show expected directions. JSON records `expected_direction` with `reference: null`. Unsupported coefficients and attributions were removed ([#206](https://github.com/theaiagent/SynthEd/issues/206)).
- Named the fixed multipliers, thresholds and caps for academic exhaustion, opportunity cost, peer influence and positive events ([#191](https://github.com/theaiagent/SynthEd/issues/191)). Naming these constants preserved their values and the parameter sets available at that revision.
- **Community of Inquiry and entry risk.** The Community of Inquiry term of the engagement update is zero for a new student instead of negative, a semester break no longer moves the presences toward zero, and the dropout risk at entry no longer changes between semesters ([#253](https://github.com/theaiagent/SynthEd/issues/253) items 1 and 2, [#255](https://github.com/theaiagent/SynthEd/issues/255) item 4). At the time of [that change](https://github.com/theaiagent/SynthEd/pull/290), cumulative dropout after four semesters with default settings was 88.4%, 89.5% and 87.9% with 1,000 students at seeds 42, 7 and 123 (mean 88.6%) and became 76.3%, 77.1% and 76.1% (mean 76.5%). With 500 students, 88.2%, 89.2% and 88.8% (mean 88.7%) became 76.0%, 79.0% and 78.6% (mean 77.9%). After one semester, 32.1%, 34.2% and 36.2% with 1,000 students (mean 34.2%) became 29.5%, 32.9% and 33.9% (mean 32.1%). In the mean of the three seeds with 1,000 students, dropout among the students who entered each semester rose from the first to the third semester before (34.2%, 42.2%, 46.6% and 43.9%) and fell after the second (32.1%, 34.2%, 28.1% and 26.7%). The pattern varied by seed. Most students ended the semester below the starting presences. The measurements used no target fitting or multi-semester reference.
  - The Community of Inquiry term of the weekly engagement update is zero at the presences a new student starts with: `_COI_BASELINE_OFFSET` is 0.016 (the weighted starting presences 0.3, 0.4 and 0.5) instead of 0.02, which made the term negative for every new student. This holds at the default `teaching_presence_baseline` of 0.5; with another baseline a new student gets a constant weekly term of 0.01 × (baseline − 0.5), so the setting keeps its effect.
  - Cognitive presence decays only in a week in which the student has no assignment, no exam and no forum post. Before, it decayed every week, so that only above-average coursework could keep it level.
  - Over a semester break a presence keeps 60% (social), 70% (cognitive) or 80% (teaching) of its distance from the value a new student starts with, instead of 60%, 70% or 80% of the value itself. Before, a continuing student started every later semester below a new student. Teaching presence returns toward the institution's `teaching_presence_baseline`. The three shares are now the `SemesterCarryOverConfig` fields `coi_social_retention`, `coi_cognitive_retention` and `coi_teaching_retention`; they are model choices without an empirical source. A value outside [0, 1] raises `ValueError`.
  - `base_dropout_risk` keeps its first-semester value when a persona is rebuilt for the next semester. Before, it was recomputed from the academic integration, social integration and cost-benefit carried over the break, which changed the probability of the dropout decision in later semesters. `students.csv` and validation read the personas as generated and are not affected. Engagement probability is still recomputed. A held value outside 0.02 to 0.90 raises `ValueError`.
  - The earlier Community of Inquiry measurements used the curves then in effect. All 15 independent checks for the 30–45% target met the range at that revision. See the [current measurements](docs/DROPOUT_TARGETING.md) for the updated model.
  - Some validation rows passed less often at that revision. In one-semester default runs with 1,000 students at seeds 42, 7 and 123, 18, 18 and 19 of the 22 assessed checks passed (19, 18 and 19 before). At seed 42 the comparison of intrinsically motivated and amotivated students no longer reached significance (p = 0.0996). With 200 students the counts were 19, 17 and 15 (19, 17 and 18 before). Over 40 seeds with 200 students (42, 7, 123 and 1000 to 1036) the mean count went from 18.05 to 17.65. The motivation comparison failed in 19 runs instead of 13, and the correlation of goal commitment with engagement in 14 instead of 7. In four-semester runs with 1,000 students the counts rose from 16, 16 and 17 to 18, 17 and 18.
  - The break rules for cost-benefit, engagement and dropout phase remain modeling assumptions.
- `run_pipeline.py`, `run_simulation_with_overrides()` and `SensitivityAnalyzer` build the pipeline with `config=PipelineConfig(...)` ([#187](https://github.com/theaiagent/SynthEd/issues/187)). `python run_pipeline.py` no longer prints the `DeprecationWarning` for keyword arguments that the project's own call caused, and Sobol analysis, calibration and the one-at-a-time sweep no longer raise it once per simulation. Passing keyword arguments to `SynthEdPipeline` still works and still warns. Results are identical in the runs compared: the report values and the 12 exported files of `run_pipeline.py --n 200 --oulad` at seeds 42, 7 and 123, and the metrics of `run_simulation_with_overrides()` with and without overrides at the same seeds.
- The CI test job installs the `report` extra and a Chromium browser, so the HTML report tests and the four PNG and PDF tests run there ([#198](https://github.com/theaiagent/SynthEd/issues/198)). Before, the 38 tests of `tests/test_report.py` and five test cases of `tests/test_validation_consumers.py` were skipped in CI because `jinja2` was not installed, and a failure in report generation would have left it green. With `SYNTHED_REQUIRE_CHROMIUM=1`, which CI sets, the browser tests fail instead of being skipped when Chromium does not start.
- Count a student whose `employment_intensity` or `family_responsibility_level` is exactly 0.05 as employed or as having family responsibilities ([#235](https://github.com/theaiagent/SynthEd/issues/235)). 0.05 is the lowest value the generator gives such a student, and the strict comparison left these students out, so a cohort generated with `employment_rate=1.0` had a validated rate of 0.992, 0.996 and 0.994 (1,000 students, seeds 42, 7 and 123) and failed the check against a reference of 1.0. The validated employment rate of default runs rises by the share of students at the boundary: 0.670 to 0.677, 0.720 to 0.727 and 0.723 to 0.727 with 300 students at those seeds, without a change of a pass or fail. The backstory relevance check and the two LLM prompts use the same definition, so prompts for these students now say "employed". Simulated students, grades and dropout do not change.
- The validation radar of the report and the dashboard has one axis per validation level and shows the share of the level's assessed checks that passed ([#215](https://github.com/theaiagent/SynthEd/issues/215)). Checks were grouped by fragments of their names: the fragment `age` also matched `engagement`, so ten correlation and trajectory checks were under "Demographics" and no "Correlations" axis was drawn. The axis names are now those of the levels.
- The cumulative GPA chart draws no pass or distinction line ([#136](https://github.com/theaiagent/SynthEd/issues/136)). The report drew the grade thresholds 0.64 and 0.73 on the 0-4 axis and the dashboard drew four times the thresholds of the form, although no GPA value decides a course outcome. `gpa_distribution()` draws a marker only for a `pass_threshold` or `distinction_threshold` that is passed to it, reads it in GPA units and raises `ValueError` for a value outside 0 to 4 or a pass marker that is not below the distinction marker. The dashboard's two threshold switches for this chart are removed.
- The report's employment chart shows `employed_count` of the population summary and no longer multiplies the mean employment intensity by the number of students ([#135](https://github.com/theaiagent/SynthEd/issues/135)). A report without that count gets a chart that says so, and `employment_chart()` raises `ValueError` for a count that is negative, not whole or larger than the population.
- The report header shows the number of semesters the run had, and the dropout timeline of the report and the dashboard covers every week of the run ([#216](https://github.com/theaiagent/SynthEd/issues/216)). The header was the semester length divided by 14, so it showed 1 for every run of 14-week semesters and 2 for a single semester of 28 weeks, and the timeline pressed all dropouts into the weeks of the first semester. A run in which no student drops out now has a line at 0% instead of a chart without data.
- Label the engagement figure "Final-Week Engagement (retained students, mean)" and the GPA figure "Mean Cumulative GPA (students with a grade)" in both languages of the report and on the dashboard cards, and name the two distribution charts accordingly ([#239](https://github.com/theaiagent/SynthEd/issues/239)).

### Added

- Single-term OULAD exports with `model_enrollment=True` record `semester_name` and `code_presentation` in the pipeline report. The CSV files and legacy report format stay unchanged. The [guide](docs/GUIDE.md#replaying-and-interpreting-an-oulad-export) documents click volume and placeholder weights ([#257](https://github.com/theaiagent/SynthEd/issues/257)). The [multi-semester proposal](docs/specs/multisemester-oulad.md) and its reference fixture retain the one-semester limit ([#145](https://github.com/theaiagent/SynthEd/issues/145)).
- Optional [Sobol screening at the optimizer profile](docs/CALIBRATION_METHODOLOGY.md#screening-at-the-optimizer-profile) for [#259, item 1](https://github.com/theaiagent/SynthEd/issues/259). Use `--screen-at-optimizer-profile` or `SobolAnalyzer(optimizer_profile="default")`. The 53-coordinate design fixes population and institution as in NSGA-II. Unsampled grading fields keep runner defaults. The ordinary 66-coordinate design, seed plan and search budgets are unchanged.
- Add the optional `strict_phase_order=True` check for custom Sobol screens, generated bounds and standalone domain validation (#259). It rejects overlapping raw Baulke engagement gates before sampling, including conflicts with fixed defaults. The original parameter ranges and sampling policy remain the default.
- [Enrollment history](docs/GUIDE.md#enrollment-history) ([#287](https://github.com/theaiagent/SynthEd/issues/287), [#252](https://github.com/theaiagent/SynthEd/issues/252)). `SimulationEngine(model_enrollment=True)` records each student's status at every term close. A behavioral decision in the final calendar week keeps ordinary course grading even in a single term. That decision or ending in phase 4 schedules nonrenewal at the next registration. Life events still withdraw immediately.
- The enrollment model supports return and removal. Both `EnrollmentConfig` defaults are assumptions. After each complete term away, cost-benefit strictly above `return_threshold=0.40` allows return before another miss is counted. The fourth consecutive miss triggers removal (`removal_after=4`). Return preserves past grades, resets the streak and leaves `ever_left` true. See the [three return rules and measured effects](docs/THEORY.md#return-rule-comparison).
- `PipelineConfig`, [CLI profiles](docs/GUIDE.md#custom-institution-profile-json) and the dashboard now accept `model_enrollment` and both enrollment policy settings. With the option on, `outcomes.csv` adds `enrollment_status` and `ever_left`. The new `enrollment_history.csv` records every student and semester. Weekly engagement leaves gaps blank. Existing files without the switch keep the original files, columns and results.
- Enrollment-aware summaries, reports and dashboard charts show the four statuses, returns, current dropout and the share who ever left. Validation uses current non-enrollment and explains the limits of unchanged references, including the single-term reference in longer runs. Only single-term OULAD export is supported.
- Exact counts for charts in the report dictionary and `pipeline_report.json` ([#217](https://github.com/theaiagent/SynthEd/issues/217), [#216](https://github.com/theaiagent/SynthEd/issues/216), [#135](https://github.com/theaiagent/SynthEd/issues/135)): `config["n_semesters"]`; `employed_count`, `employment_rate`, `employment_status_threshold` and `age_histogram` in `population_summary`; `dropouts_by_week`, `final_engagement_histogram`, `final_gpa_histogram`, `std_final_gpa`, `students_with_gpa` and `median_final_engagement` in `simulation_summary`. Existing keys are unchanged.

### Fixed

- The Turkish HTML report shows the caption, headings and note of the enrollment table in Turkish. They were in English.
- [Dashboard imports](docs/GUIDE.md#dashboard-configuration-files) now apply every supported control and preserve settings without a widget across runs and exports ([#139](https://github.com/theaiagent/SynthEd/issues/139)). An import must fit the form, stay within the output directory policy and keep paid enrichment off. Run, export and presets wait for the browser to confirm all changes. Reset cancels an unfinished import. Midterm and final hurdles can be enabled independently. Saved dropout targets now select the measured curve for the chosen enrollment mode.
- Multi-term enrollment exports require the matching registration history before opening files. Course summaries count only actual attendance. The CLI reports conflicting or misplaced enrollment settings before writing output.
- `run_pipeline.py --config` now warns on stderr when it ignores a top-level `n_semesters` or a nested `simulation.carry_over_config`. Put the semester count in `simulation.n_semesters` and `carry_over_config` at the top level. The CLI still uses only correctly placed values.
- `run_pipeline.py --config` now reads `simulation.n_semesters` and the top-level `carry_over_config` block. Profiles that supplied these previously ignored settings can produce different results. The default remains one semester. The [break settings](docs/GUIDE.md#custom-institution-profile-json) and their default values are unchanged. The documentation explains the assumptions behind semester breaks, dropout timing, financial stress, exhaustion, institutional effects and scheduled events ([#252](https://github.com/theaiagent/SynthEd/issues/252), [#253](https://github.com/theaiagent/SynthEd/issues/253)).
- Weekly engagement now respects the personal floor and configured bounds after peer influence, and social presence uses the Garrison limits after its network boost ([#227](https://github.com/theaiagent/SynthEd/issues/227)). Dropout decisions, grades and exported histories can change.
- Forum and live-session ties now respect both students' 25-peer limits ([#228](https://github.com/theaiagent/SynthEd/issues/228)). A new tie forms in both directions or neither. The simulator shuffles proposals when places can run out. Existing ties can still strengthen at the limit.
- `outcomes.csv` now reports motivation from the student's initial SDT needs even when withdrawal precedes the first weekly update ([#207](https://github.com/theaiagent/SynthEd/issues/207)). The persona label in `students.csv` and its effects on engagement, dropout risk and goal commitment are unchanged.
- Sobol confidence intervals now repeat with the same sample matrix and seed, including zero ([#179](https://github.com/theaiagent/SynthEd/issues/179)). A bootstrap resample with identical base outputs raises `InvalidSobolMetricError` before any ranking. Sample generation is unchanged.
- NSGA-II now selects the knee by signed distance toward the ideal corner and removes dominated solutions after re-evaluation ([#221](https://github.com/theaiagent/SynthEd/issues/221)). Ties favor lower dropout error, then input order. This can change the calibration result. Default simulations and exports are unchanged.
- NSGA-II calibration now reserves three places for parameters that affect mean GPA and fills 17 places from the Sobol ranking in full mode or seven in quick mode ([#245](https://github.com/theaiagent/SynthEd/issues/245)). The CLI no longer forces `grading.pass_threshold` into the search because it changes course outcomes without changing any objective or constraint. Existing calibration files and simulation defaults are unchanged.
- `TraitCalibrator.run(study=...)` also records the installed SynthEd version and refuses a study from another version ([#311](https://github.com/theaiagent/SynthEd/issues/311)). A model change can give the same parameters another loss. A study whose settings were recorded without a version, which only unreleased code could write, is refused as well.
- `PipelineConfig(...)` now raises `TypeError` naming the field when `carry_over_config` is neither a `SemesterCarryOverConfig` nor `None` ([#310](https://github.com/theaiagent/SynthEd/issues/310)). Previously the run failed at the first semester break. Use `PipelineConfig.from_dict()` to load it from a dictionary.
- `TraitCalibrator.run(study=...)` now records the loss targets and weights, parameter names, bounds, steps and scales, seed and cohort size on the study ([#282](https://github.com/theaiagent/SynthEd/issues/282)). A change raises `ValueError` even with `n_trials=0`, so an earlier loss cannot be reported against new targets. Start a fresh study if trials have already run without a settings record.
- Dropout targeting now flags interpolation between base rates 0.010 and 0.025 as low coverage because the individual risk floor can flatten the response ([#208](https://github.com/theaiagent/SynthEd/issues/208)). The estimated rate and measured table are unchanged.
- Peer links that decay to the minimum strength now survive that step even when subtraction rounds just below the minimum ([#229](https://github.com/theaiagent/SynthEd/issues/229)). With 500 students over 14 weeks at seeds 42, 7 and 123, mean degree changed from 3.056, 2.604 and 2.322 (mean 2.661) to 2.778, 3.020 and 3.044 (mean 2.947). Dropout changed from 30.0%, 34.4% and 37.8% (mean 34.1%) to 33.6%, 33.0% and 32.4% (mean 33.0%). The direction varied by seed.
- `ODLEnvironment` now warns when the term extends beyond the last scheduled assignment or exam across all courses ([#200](https://github.com/theaiagent/SynthEd/issues/200)). The warning names the courses and weeks. At the start of a run, the engine checks for both short and long terms again if the term length or course dates changed. The calendar and simulation results are unchanged.
- With nonnegative `engagement_recovery`, semester breaks preserve engagement at or above `engagement_recovery_cap` ([#231](https://github.com/theaiagent/SynthEd/issues/231)). With 500 students over four 14-week semesters at seeds 42, 7 and 123, the cap lowered engagement on 2, 6 and 10 returns (mean 6) before this fix and none afterward. Cumulative dropout changed from 76.0%, 79.0% and 78.6% (mean 77.9%) to 74.6%, 77.0% and 80.0% (mean 77.2%). The direction varied by seed.
- Short terms keep the default positive events in order ([#233](https://github.com/theaiagent/SynthEd/issues/233)). When two events fall in the same week, the later event moves to the next free week. A term of one to three weeks takes the first one to three events. Custom calendars and default terms of eight weeks or more are unchanged. In seven-week simulations with 500 students at seeds 42, 7 and 123, dropout changed from 7.8%, 7.0% and 6.6% (mean 7.1%) to 3.0%, 3.8% and 4.4% (mean 3.7%). All three 14-week runs reproduced their previous results.
- Selecting a backstory template, life event and regional context now uses a separate random stream ([#242](https://github.com/theaiagent/SynthEd/issues/242)). Previously, even a failed LLM call shifted the attributes drawn for later students. With the same seed and settings, enrichment now preserves the cohort and its simulated outcomes. Runs without enrichment are unchanged. Earlier enriched datasets may differ when regenerated.
- In `students.csv`, `enrolled_courses` now counts courses at first-semester entry ([#212](https://github.com/theaiagent/SynthEd/issues/212)). The new `requested_courses` column preserves the persona value previously written there. In three default runs with 1,000 students at seeds 42, 7 and 123, the number of rows that overstated enrollment fell from 114, 106 and 99 (mean 106.3) to zero in every run. Simulation results are unchanged.
- Parallel NSGA-II records a failed simulation once and continues the search ([#222](https://github.com/theaiagent/SynthEd/issues/222)). Reporting the same failure twice to Optuna previously stopped the search for that optimizer seed.
- The pytest badge on `main` turns red when the test step fails and reports counts from JUnit ([#288](https://github.com/theaiagent/SynthEd/issues/288)). The job still fails. A missing or unreadable report leaves the previous badge in place.
- `PipelineConfig(...)` now raises `TypeError` naming the field when any of its six required configuration blocks has the wrong type ([#283](https://github.com/theaiagent/SynthEd/issues/283)). Previously the pipeline could fail later with an unrelated `AttributeError`. Use `PipelineConfig.from_dict()` to load blocks from dictionaries.
- `population_summary` lists the labels of `gender_distribution` and `motivation_distribution` in sorted order ([#266](https://github.com/theaiagent/SynthEd/issues/266)). The order followed a set of strings, so `pipeline_report.json` and the Configuration section of the HTML report could list them differently in two runs with the same seed and configuration. No value changes. Three error messages (invalid `midterm_components` keys, unknown keyword arguments of `SynthEdPipeline`, missing required theories) and the two log lines that name the selected OULAD modules and presentations now print their members as sorted lists, for the same reason.
- The CI test badge counts a test as passed only if it ran and neither failed nor raised an error ([#141](https://github.com/theaiagent/SynthEd/issues/141)). Skipped tests were counted as passed; the badge now reads, for example, `966/969 passed, 3 skipped`. The counts are computed by `scripts/test_badge.py`, which adds up the innermost test suites of the JUnit report and rejects a report with inconsistent counts.
- `test_late_submission_penalized` now compares a late submission with the same submission on time and fails when the late penalty is removed from the engine ([#195](https://github.com/theaiagent/SynthEd/issues/195)). It only checked that a run produced graded items. No production code changes.
- Draw the age, engagement, GPA and dropout charts of the report and the dashboard from the simulated values ([#217](https://github.com/theaiagent/SynthEd/issues/217)). They were normal curves around a mean; the GPA chart used a fixed standard deviation of 0.6 for all students, against 0.16 to 0.18 among the students who have a GPA in default runs. A report written by an earlier version still gets normal curves for age, engagement and dropout, now with the note "Approximation", and no GPA chart, because it records no GPA spread.

### Documentation
- Added a [parameter and evidence register](docs/PARAMETER_PROVENANCE.md) with reproducible source extraction, OULAD proxy checks and archived targeting counts. Clarified the additive transactional distance calculation and marked the forced-withdrawal values as assumptions without a numerical source. The `career_change` label, weights and simulated outcomes are unchanged ([#143](https://github.com/theaiagent/SynthEd/issues/143), [#193](https://github.com/theaiagent/SynthEd/issues/193)).
- Documented how the [semester break](docs/THEORY.md#semester-breaks) removes ordinary peer ties and carries transcript GPA into later raw scores. Distinguished calendar labels and descriptive course fields from assessment dates and behavioral triggers (#183, #189, #249).
- Explained [cohort size effects](docs/GUIDE.md#cohort-size-and-peer-exposure) on peer contacts and which [population attributes](docs/GUIDE.md#population-attributes-and-outcomes) affect the model (#254, #256 item 1).
- Compared [score spread, grading modes and weekly engagement](docs/ENGAGEMENT_EVIDENCE.md) with enrollment modeling on and off. The shared thresholds and behavioral assumptions are unchanged (#250, #251).
- Documented [calibration limits](docs/CALIBRATION_SCOPE.md) using paired grading policies, OULAD observation windows and loss contributions by seed. The comparisons distinguish legacy results from the current enrollment default. No model or optimizer settings changed (#260).
- `docs/LONG_HORIZON_DIAGNOSIS.md` identifies the changes that followed its measurements, `docs/THEORY.md` describes the initial motivation state, mutual peer ties and the engagement limits after peer influence, `docs/GUIDE.md` describes the motivation state after a semester break, and `README.md` says that `main` gives other results than 2.0.0 ([#314](https://github.com/theaiagent/SynthEd/issues/314)).
- Correct statements in `docs/` that did not match the code ([#261](https://github.com/theaiagent/SynthEd/issues/261)): the default `TraitCalibrator` weights are 40% dropout, 40% GPA and 20% engagement; reports carry no letter grade and `pass_rate` is `null` when no check was assessed; the example messages for failed checks, a missing API key and the cost threshold are the ones the program prints; the peer step has its own engagement bounds; the project structure lists the missing files and says that `oulad/` is not part of the repository.
- State two limits with measurements ([#261](https://github.com/theaiagent/SynthEd/issues/261)): increasing `dropout_base_rate` from 0.90 to 1.00 raises one-semester dropout only slightly under default settings, because individual risk is capped at 0.90, and the mean final engagement used by Sobol analysis and NSGA-II covers retained students only, so it also moves when a parameter changes who drops out.
- The docstrings of `benchmarks/profiles.py` and `auto_bounds()` say that profile parameters are set by hand and that only `PersonaConfig` fields are clipped to its validation ranges. No behaviour changes.

## [2.0.0] - 2026-12-25

SynthEd 2 requires Python 3.14. Users of Python 3.10, 3.11 and 3.12 stay on the 1.x releases with `pip install "synthedu<2"`.

**With default settings, the simulated students are the same as in 1.9.0 at the same seed; what is reported about them is not.** In 9 runs compared (500 students, seeds 42, 7 and 123, with 1, 2 and 4 semesters), `students.csv`, `weekly_engagement.csv` and every column that `outcomes.csv` had in 1.9.0 are identical in both versions, and so is `interactions.csv` apart from the times and durations that are now empty cells. Dropout is 32.0%, 33.4% and 37.0% (mean 34.1%) after one semester, 60.4%, 64.8% and 64.2% (mean 63.1%) after two and 88.2%, 89.2% and 88.8% (mean 88.7%) after four. Both versions ran on Python 3.14.6, 1.9.0 with numpy 2.4.6 and scipy 1.17.1 and 2.0.0 with numpy 2.5.5 and scipy 1.18.1. Report the SynthEd and Python versions with your results.

- Grades and outcomes now belong to course enrollments. The grade and the pass/fail label of the student as a whole are removed; `course_outcomes.csv` and four new columns of `outcomes.csv` replace them, and `final_result` in the OULAD export is the outcome of that course ([#170](https://github.com/theaiagent/SynthEd/issues/170)).
- Values that differ from 1.9.0: outcomes under relative grading ([#184](https://github.com/theaiagent/SynthEd/issues/184)); the number of validation checks passed, because the twelve relationship checks now also require significance, and reports carry no letter grade ([#248](https://github.com/theaiagent/SynthEd/issues/248)); scores, education labels and late submission dates in the OULAD export, which should be regenerated ([#202](https://github.com/theaiagent/SynthEd/issues/202), [#213](https://github.com/theaiagent/SynthEd/issues/213), [#214](https://github.com/theaiagent/SynthEd/issues/214)); `validate_against_oulad()`, which makes three checks instead of four ([#246](https://github.com/theaiagent/SynthEd/issues/246)); and Sobol indices, because the parameter space has 66 entries instead of 68 and two sampling ranges are narrower ([#185](https://github.com/theaiagent/SynthEd/issues/185), [#203](https://github.com/theaiagent/SynthEd/issues/203), [#243](https://github.com/theaiagent/SynthEd/issues/243)).
- Existing code may need changes: invalid settings raise `ValueError` before a run starts ([#203](https://github.com/theaiagent/SynthEd/issues/203), [#209](https://github.com/theaiagent/SynthEd/issues/209), [#218](https://github.com/theaiagent/SynthEd/issues/218), [#236](https://github.com/theaiagent/SynthEd/issues/236), [#243](https://github.com/theaiagent/SynthEd/issues/243), [#264](https://github.com/theaiagent/SynthEd/issues/264), [#265](https://github.com/theaiagent/SynthEd/issues/265), [#232](https://github.com/theaiagent/SynthEd/issues/232)), and `PipelineConfig.from_dict()` raises `TypeError` for a nested block of the wrong type ([#277](https://github.com/theaiagent/SynthEd/issues/277)); settings, constants and report fields without effect are removed ([#185](https://github.com/theaiagent/SynthEd/issues/185), [#186](https://github.com/theaiagent/SynthEd/issues/186), [#247](https://github.com/theaiagent/SynthEd/issues/247)); two mechanisms moved out of the theories package ([#192](https://github.com/theaiagent/SynthEd/issues/192)); a mean that a run cannot define is `None` instead of 0.0 ([#177](https://github.com/theaiagent/SynthEd/issues/177), [#278](https://github.com/theaiagent/SynthEd/issues/278)); a second `run()` on the same pipeline repeats the first ([#240](https://github.com/theaiagent/SynthEd/issues/240)); report generation stops when a chart cannot be rendered ([#137](https://github.com/theaiagent/SynthEd/issues/137)); the LLM cache is keyed by endpoint, so existing entries are not reused ([#138](https://github.com/theaiagent/SynthEd/issues/138)); command-line options override a `--config` file ([#258](https://github.com/theaiagent/SynthEd/issues/258)); and on Linux, parallel Sobol and NSGA-II scripts need an `if __name__ == "__main__":` guard.
- Not changed: model coefficients were not recalibrated, dropout over four semesters remains very high in the default configuration ([#252](https://github.com/theaiagent/SynthEd/issues/252), [#253](https://github.com/theaiagent/SynthEd/issues/253)), and the dropout targeting curves have not been remeasured ([#142](https://github.com/theaiagent/SynthEd/issues/142)).

### Changed
- **Breaking:** require Python 3.14. Python 3.10, 3.11 and 3.12 users stay on the 1.x releases with `pip install "synthedu<2"`. CI, linting and package builds use Python 3.14 only, and the test job is now named `test` instead of `test (3.12)`. In the runs compared, Python 3.12.13 and 3.14.6 with identical dependency versions gave identical results: 9 default-model runs (N=500, seeds 42, 7 and 123, 1/2/4 semesters), 38 runs of the archived measurement designs on their original sources, and small Sobol and NSGA-II runs with one and two workers.
- **Breaking on Linux:** Python 3.14 starts worker processes with `forkserver` instead of `fork`. Scripts that call `SobolAnalyzer` or `NSGAIICalibrator` with `n_workers` above 1 now need an `if __name__ == "__main__":` guard, as on Windows and macOS. `run_calibration.py` already has one. The Sobol retry tests now pass their marker directory to the workers as an argument, because environment variables set after the server process starts do not reach them.
- **Breaking:** move all dependencies to their current stable release series and remove the upper bounds on `numpy` and `scipy`. Lower bounds are now `numpy` 2.5.0, `scipy` 1.18.0, `uuid-utils` 1.3.0, `SALib` 1.6.0 and `optuna` 5.1.0; `openai` 3.0.0 for the `llm` extra; `shiny` 1.11.0, `plotly` 7.3.0 and `htmltools` 0.7.0 for the `dashboard` extra. Development and build tools are raised as well, and both CodeQL steps are pinned to `v4.39.7`. In the default-model runs compared (N=500, seeds 42, 7 and 123, four semesters), student-level results are identical to those with numpy 2.4.6 and scipy 1.17.1.
- Pass the reference distribution of the age check to `stats.kstest` as a CDF instead of a name with `args`. With numpy 2.5 and scipy 1.18 the old call stops with `ndtr() takes from 1 to 2 positional arguments but 3 were given`, which was the reason for the upper bounds. The statistic and p-value are unchanged.
- **Breaking:** move the unavoidable-withdrawal and positive-event mechanisms out of the theories package, because they are simulation mechanisms and not theories ([#192](https://github.com/theaiagent/SynthEd/issues/192)). Import `UnavoidableWithdrawal` from `synthed.simulation.unavoidable_withdrawal` and `PositiveEventHandler` and `EVENT_EFFECTS` from `synthed.simulation.positive_events`; the old imports through `synthed.simulation.theories` no longer work. Simulation results do not change.
- **Breaking:** `final_result` in the OULAD export is now the outcome of that student in that course ([#170](https://github.com/theaiagent/SynthEd/issues/170)). Before, one student-level outcome was repeated on every course row. In default runs with 200 students at seeds 42, 7 and 123, 35.6%, 30.1% and 30.5% (mean 32.1%) of the enrollments of students who did not withdraw end in `Pass` or `Distinction`, against 60.8%, 53.3% and 51.2% (mean 55.1%) of those students at student level. Most course failures are finals that were not sat. Regenerate existing exports.
- **Breaking:** a run with the OULAD export raises `ValueError`, before writing any file, when an enrollment has no finished course outcome. This includes runs that end before a course's final, for example a 7-week run with the default courses, which could be exported before. States passed to `OuladExporter.export_all()` directly need `course_outcomes` ([#170](https://github.com/theaiagent/SynthEd/issues/170)).
- **Breaking:** a run stops with `ValueError` before the first week when a course has its midterm in or after the week of its final, or when a course id is repeated in the environment or in a student's starting `courses_active`. Before, a shared week left the course without a final, and a repeated id failed only when finals were graded. Use week `0` for a course without that exam ([#170](https://github.com/theaiagent/SynthEd/issues/170)).
- **Breaking:** relative grading compares t-scores with cut-offs of its own, chosen by the class mean, instead of dividing them by 100 and comparing them with `pass_threshold` and `distinction_threshold`, which are floor-adjusted grades ([#184](https://github.com/theaiagent/SynthEd/issues/184)). The new `GradingConfig.relative_cutoff_table` holds rows of class mean, pass and distinction on 0-100 scales; the default is the CC and AA limits that two published university rules share, and the guide names the sources, the assumptions and the raw-score limits of those rules that are not applied. In runs with 200 students at seeds 42, 7 and 123, 133/379, 111/362 and 102/338 (mean 32.0%) of the course enrollments of students who did not withdraw pass, against 14/379, 10/362 and 9/338 (mean 3.0%) with the previous cut-offs. `relative_cutoff_table=((0, 64, 73),)` restores the previous default. Absolute grading does not change, and `pass_threshold` and `distinction_threshold` now affect relative grading only where it falls back to absolute grading.
- **Breaking:** remove the grade and the pass/fail label of the student as a whole; courses are graded, and a student has the courses taken and passed and the mean course grade instead ([#170](https://github.com/theaiagent/SynthEd/issues/170)). The guide lists the replacement of each name. Interaction records, random numbers, GPA, mastery, dropout, the network, `course_outcomes.csv` and the OULAD export are identical in the 30 runs compared (10 setups at seeds 42, 7 and 123, 200 students).
  - Removed from `SimulationState`: `outcome`, `semester_grade`, `final_score`, `midterm_exam_scores`, `assignment_scores`, `forum_scores`, `n_total_assignments` and `n_total_forums`. Passing one as a starting override raises `ValueError`.
  - Removed from `synthed.simulation.grading`: `assign_outcomes()`, `calculate_semester_grade()` and `aggregate_final_score()`. The checks of the final scores that the last one made now run before the courses are graded.
  - Removed from the top level of `simulation_summary`: `pass_rate`, `distinction_rate`, `fail_rate`, `withdrawn_rate` and `outcome_distribution`. The rates per enrollment are in `simulation_summary["course_outcomes"]`.
  - `ReferenceStatistics.pass_rate` and `distinction_rate` keep their names and are now compared with the share of course enrollments, not of students. The checks are named `course_pass_rate` and `course_distinction_rate` instead of `outcome_pass_rate` and `outcome_distinction_rate`; the tolerance of 15 percentage points is unchanged. They are `not_assessed` when any enrollment has no outcome, as in a run that ends before the finals. Rows passed to `SyntheticDataValidator` directly need `course_outcomes`, a list of labels, instead of `outcome`. No default or benchmark profile sets these references.
  - The simulation runner shared by sensitivity analysis and calibration returns `course_pass_rate`, `course_distinction_rate` and `course_fail_rate` instead of the student rates, and NSGA-II trials record the first two. A summary without them is an error; it was read as 0 before.
- **Breaking:** `studentAssessment.score` in the OULAD export now includes `grade_floor`, like `final_result`, `final_gpa` and the GPA that `extract_targets()` computes from a score ([#202](https://github.com/theaiagent/SynthEd/issues/202)). Before, it was the raw quality times 100. In default runs with 1,000 students at seeds 42, 7 and 123, `extract_targets()` on the run's own export gives a mean GPA of 2.883, 2.880 and 2.882 (mean 2.882) instead of 1.967, 1.961 and 1.966 (mean 1.965); the runs report 2.866, 2.864 and 2.864 (mean 2.864). No score is below `100 x grade_floor` rounded to a whole number, 45 by default. `OuladExporter` takes a new optional `grading_config`; code that calls it directly for a run with another `grade_floor` must pass it.
- **Breaking:** `highest_education` in the OULAD export keeps the order of prior education: `high_school` becomes `Lower Than A Level` and `associate` becomes `A Level or Equivalent` ([#213](https://github.com/theaiagent/SynthEd/issues/213)). Before, the two labels were the other way round. `bachelor` stays `HE Qualification`.
- **Breaking:** times and durations that are not simulated are empty cells in `interactions.csv` instead of `0.0` ([#214](https://github.com/theaiagent/SynthEd/issues/214)). This is `timestamp_offset_hours` for every event type except `lms_login`, and `duration_minutes` for `assignment_submit` and `exam`. The two fields of `InteractionRecord` default to `None` instead of `0.0`; a given `0.0` is still written.
- **Breaking:** in the OULAD export, `date_submitted` of a late assignment is one day after the assessment date, so that late submissions can be recognized as in OULAD ([#214](https://github.com/theaiagent/SynthEd/issues/214)). Before, every submission carried the assessment date. The one day is a marker, not a simulated delay.
- The four export changes above leave the simulation as it was. In 15 runs compared (200 students, five setups, seeds 42, 7 and 123), all other cells of the standard CSV files and OULAD tables, the summary and the validation results are identical.
- **Breaking:** invalid settings are rejected with a `ValueError` that names the field, instead of stopping a run far from the cause or changing its results without a message. Runs with valid settings give the same results: 12 runs compared (300 students, four setups, seeds 42, 7 and 123) are identical.
  - `GradingConfig` ([#203](https://github.com/theaiagent/SynthEd/issues/203)): `component_pass_thresholds` keys other than `midterm` and `final`; hurdle, eligibility and component weights outside [0, 1]; a `pass_threshold` at or below `grade_floor`; an empty `midterm_components` where coursework is used. Exam-only grading without an eligibility threshold or a midterm hurdle may still leave it empty.
  - `ODLEnvironment` ([#209](https://github.com/theaiagent/SynthEd/issues/209), [#218](https://github.com/theaiagent/SynthEd/issues/218)): a `total_weeks` that is not a positive integer, an empty `courses` list, and exam, assignment and event weeks that are not integers or are too low. The checks of exam order and repeated course ids now also run when the environment is built, so `PipelineConfig.from_dict()` applies them. A negative exam week no longer stands for "no such exam"; use `0`.
  - A run stops before the first week when a student's starting `courses_active` names a course that the environment does not have. Before, the course was missing from `course_outcomes.csv` without a message ([#209](https://github.com/theaiagent/SynthEd/issues/209)).
  - `PersonaConfig` ([#236](https://github.com/theaiagent/SynthEd/issues/236)): distributions that the population sampler cannot use, unknown socioeconomic, prior-education and motivation categories, negative or non-finite standard deviations, and an `age_range` that is reversed or starts below 18. A sum may differ from 1 only by rounding (about 1.5e-8); it was 0.01 before. The age limit is a modeling assumption.
  - `EngineConfig` ([#243](https://github.com/theaiagent/SynthEd/issues/243)): non-finite and non-numeric values, negative values except for `_MISSED_IMPACT`, probabilities and rates above 1, a `_MISSED_STREAK_CAP` that is not a positive integer, and a `_GPA_SCALE` other than 4.0. The message for `_LOGIN_DURATION_MIN` now says that 0 is allowed.
  - Theory constants set by name ([#264](https://github.com/theaiagent/SynthEd/issues/264), [#265](https://github.com/theaiagent/SynthEd/issues/265)): values that are not finite numbers (`bool` included), names that are not numeric constants, and reversed limits in seven clip pairs and two shock pairs. Custom ranges that allow such a combination are rejected as well.
  - `SobolAnalyzer.run()` ([#178](https://github.com/theaiagent/SynthEd/issues/178)): a `sample_matrix` with another shape, a cell that is not a finite number or theory limits out of order, and an `n_samples` that is not a positive integer, before the first simulation starts.
  - `NSGAIICalibrator.run()` ([#220](https://github.com/theaiagent/SynthEd/issues/220)): an empty parameter selection raises `NSGAIICalibrationError`.
- **Breaking:** `positive_events={}` and `scheduled_events={}` mean "no events". Before, an empty calendar was replaced by the default one; `None` now selects the defaults ([#218](https://github.com/theaiagent/SynthEd/issues/218)).
- **Breaking:** the OULAD export accepts only the gender labels `male` and `female`. Before, every label except `male` was written as `F`. `PipelineConfig` rejects other labels when `export_oulad=True`, and `gender_to_oulad()` raises `ValueError` for them ([#236](https://github.com/theaiagent/SynthEd/issues/236), [#237](https://github.com/theaiagent/SynthEd/issues/237)).
- Two sampling ranges lose the part that the new checks reject. `grading.pass_threshold` in `SOBOL_PARAMETER_SPACE` starts at 0.551 instead of 0.50, because `grade_floor` is sampled up to 0.55; the parameter does not affect dropout, engagement or GPA. `engine._EXAM_TAKE_HIGH_ENG_PROB` in `auto_bounds()` ends at 1.0 instead of 1.425, so new indices from that space are not comparable with earlier ones ([#203](https://github.com/theaiagent/SynthEd/issues/203), [#243](https://github.com/theaiagent/SynthEd/issues/243)). `auto_bounds()` also separates the two shock magnitude ranges from a margin of 0.54 ([#265](https://github.com/theaiagent/SynthEd/issues/265)).
- Exam and assignment weeks after the end of the term are logged as a warning that names the course and the weeks ([#209](https://github.com/theaiagent/SynthEd/issues/209)).
- Open the legal disclaimer in `README.md` with the privacy-by-design principle. The limits of the built-in privacy checks stay in the guide.
- **Breaking:** remove the five `GradingConfig` settings that no simulated grade used: `scale`, `distribution`, `dist_alpha`, `dist_beta` and `noise_std` ([#186](https://github.com/theaiagent/SynthEd/issues/186)). `GradingScale`, `piecewise_gpa()`, `convert_scale()`, `compute_grade()` and `sample_base_quality()` in `synthed.simulation.grading`, which only these settings fed, and the `grading_scale` entry of `simulation_summary` are removed with them; `summary_statistics()` in `synthed.simulation.statistics` no longer takes a scale value. The dashboard no longer shows the Distribution and Noise Std controls, and the default benchmark profile no longer sets `dist_alpha` and `dist_beta`. Passing one of the five settings to `GradingConfig` raises `TypeError`, and a `grading.` Sobol parameter with one of these names is rejected. `PipelineConfig.from_dict()` still loads a configuration saved by an earlier version: it leaves the five settings out and logs a warning that names them. The positions of the remaining `GradingConfig` fields change, so pass them by name.
- **Breaking:** take `kember._TIME_DISCOUNT_FACTOR` and `gonzalez._DROPOUT_THRESHOLD` out of the Sobol parameter space, which now has 66 entries instead of 68, and remove both constants ([#185](https://github.com/theaiagent/SynthEd/issues/185)). The simulation never read the first, and read the second only in `GonzalezExhaustion.exhaustion_accelerates_dropout()`, which nothing called and which is removed as well. Also removed, because nothing read them: `_NONFIT_GPA_THRESHOLD` and `_TRIGGER_GPA_THRESHOLD` of the Baulke module, which `auto_bounds()` offered, and `_GPA_SCALE` of the Kember and SDT modules. A custom Sobol parameter with one of these names raises `ValueError`; the other override paths (`TraitCalibrator`, `validate_against_oulad(calibrated_params=...)`) ignore such a name with a warning, as they do for any unknown name. A full calibration run now draws 34,816 Sobol rows instead of 35,840. The files in `calibration_output/` were produced with the 68-entry space; neither removed name is among their 20 parameters. They could not be reproduced one to one before either, because the Sobol sample matrix is scrambled and drawn without a seed; the Saltelli design of the 66-entry space differs as well. The descriptions of `kember._GPA_CB_FACTOR` and `sdt._COMPETENCE_GPA_FACTOR` now say perceived mastery instead of GPA.
- **Breaking:** remove `ParetoSolution.engagement_error` ([#247](https://github.com/theaiagent/SynthEd/issues/247)). It was the distance of the achieved engagement from 0.5, a target that nothing aimed at, and `run_calibration.py` filled it with the achieved engagement itself when it compared two knee points. Engagement stays a constraint of the search only. Its floor of 0.1 is unchanged, has a name in the code and is marked as an assumption without an empirical source. No saved calibration file held the field.
- **Breaking:** `validate_against_oulad()` makes three checks instead of four ([#246](https://github.com/theaiagent/SynthEd/issues/246)). `score_mean_approx` is removed: it compared the simulated mean GPA times 25 with the OULAD mean score, which is the `gpa_mean` comparison on another scale, so GPA was counted twice. It was judged at 15% where `gpa_mean` is judged at 20%, so the only GPA criterion left is the 20% one: a run whose mean GPA is between 15% and 20% from the reference failed one of four checks before and now passes its GPA check. `ValidationMetric.relative_error` is now |error| / |OULAD value| for every check; for `dropout_rate` it held the absolute difference. `dropout_rate` is still judged on the absolute difference, and its `relative_error` is `None` where the OULAD dropout rate is 0. An OULAD mean GPA or engagement CV of 0, as in a selection with a single enrollment, raises `ValueError` before the simulation runs; before, the absolute difference was compared with the relative tolerance without a message. The three remaining tolerances (0.10, 20% and 30%) and the grade limits keep their values, and the tolerances are marked as assumptions without an empirical source. With three checks the grade is A for three passes, B for two and D for one or none. The unused `_DISABILITY_RATE_TOLERANCE` is removed.
- The four removals above leave the simulation as it was: in 12 runs compared at seeds 42, 7 and 123 (200 students with one and with two semesters, the default benchmark profile with 200 students, and 500 students over two semesters at student level), every exported CSV cell, the summary apart from `grading_scale`, the validation results and the student states are identical. Dropout in the one-semester runs stays at 35.0%, 32.5% and 37.5% (mean 35.0%).
- **Breaking:** the twelve relationship checks of the validator pass only when the relationship has the expected sign and a one-sided test in that direction is significant at the validator's `significance_level`, 0.05 by default ([#248](https://github.com/theaiagent/SynthEd/issues/248)). They are the nine correlations with dropout or engagement (seven persona traits, CoI composite and network degree), final GPA and dropout, engagement and final GPA, and the SDT group comparison. Before, the sign alone decided, which unrelated data meet about half the time. The `p_value` of these rows is now one-sided and their details say so; the coefficients are unchanged. Default runs pass 19, 17 and 18 of 22 assessed checks with 200 students and 19, 18 and 19 with 1,000 (seeds 42, 7 and 123; means 18.0 and 18.7), against 19, 19, 19 and 19, 18, 19 before. Two controls built from the same runs, personas permuted across students and outcomes drawn independently of the personas, pass on average 9.44, 9.54, 9.49 and 7.74, 7.65, 7.52 rows at N=200 (300 replicates per seed) and 9.59, 8.47, 9.32 and 7.63, 6.93, 7.61 at N=1,000 (100 replicates); under the old rule they passed 12.25 to 13.93. Cohorts of 50 and 100 students pass 19, 15, 16 and 16, 17, 16 rows, against 20, 20, 19 and 18, 19, 20 before.
- **Breaking:** validation reports carry no letter grade ([#248](https://github.com/theaiagent/SynthEd/issues/248)). `overall_quality` is removed from the validation summary, and `quality_grade()` and `SyntheticDataValidator._quality_grade()` are removed; the cut-offs of 90, 75, 60 and 40% had no source. The summary gains `by_level`, the passed, failed and unassessed counts of each of the five validation levels, and every result row gains `level`. The command-line summary, the pipeline log, the benchmark report, the HTML/PDF report and the dashboard card show counts, with one line or row per level where there is room; the dashboard outputs are named `validation_passed` and `validation_passed_sub`. A stored letter in an older summary-only report is not shown. The pipeline smoke step of CI checks that the counts are consistent instead of requiring 70% of all rows to pass.
- **Breaking:** a mean that a run cannot define stays undefined in sensitivity analysis, calibration and the OULAD comparison ([#177](https://github.com/theaiagent/SynthEd/issues/177)). `run_simulation_with_overrides()` returns `None` for mean and SD of engagement when no student is retained and for mean GPA when no student has a graded item, where it returned 0.0 with a warning. Sobol analysis stops with `InvalidSobolMetricError`; `TraitCalibrator` and NSGA-II record the trial as failed, log it and keep it out of the search, and `CalibrationResult.n_failed_trials` counts them; a failed trial still uses one of `n_trials` and, unlike the former 0.0, does not steer the sampler away from that region; a `TraitCalibrator` search without a completed trial raises the new `UndefinedMetricError` (a `ValueError`) and an NSGA-II search without one raises `NSGAIICalibrationError` with the number of failed trials; `validate_solution()`, `reevaluate_pareto_front()` and `validate_against_oulad()` raise `UndefinedMetricError` naming the metric and the seed. The dashboard cards show a dash for such a mean and no longer fail on it. One-student runs at seeds 8, 4 and 9 reach these cases.
- **Breaking:** `SynthEdPipeline.run()` restarts its random streams from the configured seed ([#240](https://github.com/theaiagent/SynthEd/issues/240)). A second `run()` on the same pipeline returns the same dataset as the first; before, it continued the stream and gave another one (70, 65 and 75 dropouts in the first run and 58, 65 and 71 in the second, 200 students, seeds 42, 7 and 123). `SimulationEngine.run()` and `StudentFactory` used directly still continue their stream; both gain `reset_random_state()`.
- **Breaking:** the LLM response cache keys an entry by the effective endpoint as well as the model, messages and sampling settings ([#138](https://github.com/theaiagent/SynthEd/issues/138)). Two providers or deployments that share a model name and a cache directory no longer serve each other's answers. The endpoint is the base URL with scheme and host in lower case and a default port and one trailing slash removed. A base URL with a user name, password or fragment, or without `http`/`https` and a host, is rejected when the client is built, also when it comes from `OPENAI_BASE_URL`; the message does not repeat the URL. `LLMClient` takes a new keyword `cache_namespace` for deployments behind one URL. Existing cache entries are not read any more and are neither migrated nor deleted, so the first calls after the upgrade are billed again.
- **Breaking:** report generation stops with `synthed.report.ReportRenderingError` when a chart or the PDF cannot be rendered ([#137](https://github.com/theaiagent/SynthEd/issues/137)). Before, a failed chart was logged and the report was written with empty images. `save_html()` and `save_pdf()` render first and replace the target file in one step, so a failure leaves an existing file untouched. The new `report` extra installs `jinja2`, `plotly` and `playwright`; the browser is still installed separately with `python -m playwright install chromium`.
- **Breaking:** interim reports of multi-semester runs with a target range name their value `final_range_position`, with `below`, `within` or `above`, instead of `status` with `below_target`, `on_track` or `above_target` ([#230](https://github.com/theaiagent/SynthEd/issues/230)). The value was and is the position of the cumulative dropout so far against the range for the end of the run, so a run that meets its target can be `below` or `within` before the last semester; the computation and the log line's numbers are unchanged.
- **Breaking:** `run_pipeline.py` lets `--n`, `--seed`, `--llm` and `--model` override the values of a `--config` file; before, the file won ([#258](https://github.com/theaiagent/SynthEd/issues/258)). `--no-llm` is new and switches off enrichment that the file enables. `configs/default.json` no longer has `simulation.semester_weeks`, which nothing read; a file that still has the key runs with a warning that it has no effect.
- `mean_final_engagement` and `std_final_engagement` leave out a retained student whose engagement history is empty instead of counting 0, and `simulation_summary` gains `retained_without_engagement`, the number of such students ([#226](https://github.com/theaiagent/SynthEd/issues/226)). Pipeline runs have none (0 at seeds 42, 7 and 123 with one and two semesters); only states built by hand are affected. The two other cases of the issue, rates over unlabelled outcomes, no longer occur since the rates are per course enrollment.
- SynthEd no longer seeds Python's global `random` module when a `SimulationEngine` is created ([#240](https://github.com/theaiagent/SynthEd/issues/240)). Nothing in the package draws from it, so results are unchanged, and the caller's own `random` stream is left as it was.
- **Breaking (report format):** `pass_rate` in the validation summary is `null` when no check was assessed ([#278](https://github.com/theaiagent/SynthEd/issues/278)). It was `0.0`, which reads as every assessed check having failed. The counts are unchanged, and the command line, the benchmark report, the HTML/PDF report and the dashboard show counts and no percentage, so their output does not change.
- **Breaking:** `PipelineConfig` rejects a `target_dropout_range` that the calibration map cannot use: the bounds must satisfy `0 < lower < upper < 1` ([#232](https://github.com/theaiagent/SynthEd/issues/232)). Ranges such as `(0.3, 0.3)` or `(0.0, 0.4)` were accepted by the configuration and by `from_dict()` and failed only when the pipeline was built.
- **Breaking:** `PipelineConfig.from_dict()` raises `TypeError` naming the key when a nested block is not a mapping or an object of its class, or when `carry_over_config` is not a mapping, a `SemesterCarryOverConfig` or `null` ([#277](https://github.com/theaiagent/SynthEd/issues/277)). Before, a list, string or number was kept and the run stopped later with an error that did not name the key; the dashboard import reported such a file as valid.
- **Breaking:** `TraitCalibrator.run(study=...)` raises `ValueError` before any trial runs when the supplied study does not minimize a single value, or a completed trial of it has other parameters than the calibrator, draws a parameter from another kind of distribution (not a float, or on the other of the linear and log scales) or lacks a finite number for a result its objective records ([#279](https://github.com/theaiagent/SynthEd/issues/279)). Before, such a trial could become the result, with 0.0 reported for the three losses, the dropout rate and the GPA. A study of an earlier `run()` with the same parameters is resumed as before; targets, weights, bounds, seed and number of students are not stored in a study and are still not compared.
- **Breaking:** a semester name without an OULAD presentation code raises `ValueError` ([#257](https://github.com/theaiagent/SynthEd/issues/257)). `semester_to_presentation()` accepts `Fall`, `Spring` or `Summer`, in any case, followed by a four-digit year. Before, `"2026 Fall"` was exported as `FallB`, a name that was not two words as `2026B`, and any other season as `B`. `PipelineConfig` rejects such a name when `export_oulad=True`, and `OuladExporter.validate()` and `export_all()` reject it before a file is written. The default name still follows the current date; that part of the issue is open.
- `output_dir=None` runs the pipeline without writing a file ([#190](https://github.com/theaiagent/SynthEd/issues/190)): the report is returned with an empty `exported_files` and without `report_path`. Before, such a run completed the simulation and then stopped with `RuntimeError`. `export_oulad=True` with `output_dir=None` is rejected when the configuration is built.
- The OULAD assessment catalogue has no midterm row for a course with `midterm_week=0` ([#275](https://github.com/theaiagent/SynthEd/issues/275)). Before, `assessments.csv` listed a midterm dated day -7 for such a course and the later assessment ids were one higher. Every default course has a midterm, so default exports are unchanged.
- The seven changes above leave valid default runs as they were: in 6 runs compared (300 students, seeds 42, 7 and 123, the semester name `Fall 2026`, one semester with the OULAD export and two semesters without), every exported CSV cell apart from the generated student ids, which were matched by order, and the report apart from timing, paths and the version string are identical, with dropout at 33.7%, 30.7% and 39.0% after one semester and 62.3%, 61.3% and 67.7% after two.
- Apart from the validation results and the new summary key, the changes of this group leave first runs as they were: students, interaction records, states, the network and the summaries are identical in 9 runs compared (200 students, 1, 2 and 4 semesters, seeds 42, 7 and 123).

### Added
- Grade, outcome and reason for every student, course and semester ([#170](https://github.com/theaiagent/SynthEd/issues/170)): `SimulationState.course_outcomes`, the new file `course_outcomes.csv` (a fifth standard CSV, listed under `course_outcomes` in the returned paths) and `simulation_summary["course_outcomes"]` with rates per enrollment, in total and per semester. A course whose final was offered and not sat is failed; a course that needs a final and has it outside the simulated weeks has no outcome. Relative grading uses one cohort per course. Interaction records, GPA, mastery, dropout and all other summary values are unchanged, and nothing was recalibrated.
- `courses_taken`, `courses_passed`, `courses_graded` and `mean_course_grade` in `outcomes.csv`, over all semesters, and their averages in `simulation_summary["student_courses"]` ([#170](https://github.com/theaiagent/SynthEd/issues/170)). The mean covers only courses with a grade; a course whose final was not sat has none and is not counted as zero.

### Fixed
- Show every gender category of the population in the report chart. Before, only `male` and `female` were drawn, with fallback shares of 55% and 45% when a label was missing ([#237](https://github.com/theaiagent/SynthEd/issues/237)).
- Point the DOI in `README.md` and `CITATION.cff` to the Zenodo record that covers all versions, `10.5281/zenodo.19334117`. The previous DOI, `10.5281/zenodo.19334118`, belongs to v0.1.1 only.

## [1.9.0] - 2026-12-24

This is the last planned feature release for Python 3.10, 3.11 and 3.12. The next major version, 2.0.0, will require Python 3.14.

**Results differ from 1.8.1 at the same seed.** Do not combine runs of the two versions in one analysis, and report the SynthEd and Python versions with your results.

- Every run can be affected: seeded peer sampling (#104), exhaustion workload (#106), Kember missed-assignment penalty (#107), shock duration (#129) and, for students with several finals, the semester final (#125).
- Affected only with the matching setup: multi-semester runs and dropout targeting (#104), continuous assessment (#127), courses with different exam weeks (#128), final-only grading or exam eligibility (#126), scores of exactly zero (#163), reloaded JSON configurations (#117) and benchmark profiles (#118).
- Validation reports count and label checks differently (#110-#115), so quality grades are not directly comparable. OULAD exports and targets should be regenerated (#120-#122, #124). Scores of exactly zero are now written to `interactions.csv` (#123).
- Existing code may need changes: `target_dropout_range` with more than four semesters raises `ValueError` instead of using the one-semester curve (#104), validation results can contain `not_assessed` rows with null measurements (#110), and `ReferenceStatistics` rejects gender proportions that do not sum to 1 and rates outside 0-1 (#112, #114).
- The `network_summary` block of `pipeline_report.json` (#188) and a few impossible cells in `interactions.csv` (#238) are corrected; the simulation itself does not change with them.
- Known limitations are listed below under Fixed, with links to the open issues.

### Changed
- Keep each course's final score (`SimulationState.final_scores_by_course`, `final_courses_expected`) and use their equally weighted aggregate, `aggregate_final_score()`, as the semester final, instead of the final of whichever course was processed last. A final that was expected but not sat is recorded as missing and left out of the mean under every `missing_policy`. Both fields are engine-owned and cannot be passed as starting overrides. Semester grades change for students who sat several finals, and so can their outcomes; under relative grading other students' outcomes can change as well because the curve uses the cohort; interaction records, GPA and mastery tracks are unchanged, and no recalibration was done (#125).
- Make the Sobol parallel-timeout retry test independent of how long a worker process takes to start: only the parallel pass runs under the shortened time budget, and the isolated retries use the production timeout. The test failed intermittently on a loaded machine; simulation and analysis code are unchanged (#164).
- Run pytest in parallel by default using `pytest-xdist`, with automatic worker selection capped at 4 and work-stealing scheduling. Share local/CI defaults, bound native numerical threads in the CI test job, retain full test selection and combined coverage/JUnit reports, and document the `-n 0` serial override.
- Allow `uuid-utils` 1.x alongside the supported 0.x releases. Student identifiers continue to use the compatible, no-argument `uuid7()` API.
- Update the test badge action to `v1.9.0` for its GitHub Gist API compatibility and awaited update requests.
- Update `actions/setup-python` to v7 in CI and package publishing workflows; the configured Python versions remain unchanged.
- Pin both CodeQL analysis steps to `v4.39.5`.
- Refer to automated review feedback in general terms in the contributing guide and pull request template.

### Added
- Keep each course's midterm, assignment and forum scores per course in the new `SimulationState.course_records`, together with whether its midterm falls inside the simulated horizon, how many assignment slots were processed and whether the course has a forum. The engine rebuilds the records at the start of each term and rejects them as starting overrides. Nothing reads them yet: grades, outcomes, interaction records and exports are unchanged (#170).
- **Long-horizon diagnostics:** add a reproducible engagement observer, bounded mechanism ablations, complete validation evidence across five seeds, and a staged plan for trajectory calibration. Production model coefficients are unchanged.

### Fixed
- Describe every student of the run in the `network_summary` block of `pipeline_report.json`. `SocialNetwork.network_statistics()` took its students from the link lists, so `isolates` was 0 in every run and `total_nodes` and `mean_degree` left out the students without a link: with 200 students at seeds 42, 7 and 123, 161, 163 and 165 students (mean 163) had no link while `mean_degree` read 4.46, 4.43 and 4.91 (mean 4.60) against 0.87, 0.82 and 0.86 (mean 0.85) over all students. `isolates`, `mean_degree` and `max_degree` now agree with `network_degree` in `outcomes.csv`. `unique_edges`, `link_type_distribution` and `dropout_neighbor_overlap` count a linked pair once instead of once per direction, so their values are at least half the earlier ones. `unique_edges` is exactly half where every link is held by both students and more than half where some links are held by one student only: it went from 174, 164 and 172 (mean 170) to 87, 82 and 86 (mean 85) with 200 students, and from 4094, 3999 and 3603 (mean 3899) to 2607, 2531 and 2265 (mean 2468) with 1,000. An empty network returns the same keys as any other (`total_edges` is removed), and the keys of `link_type_distribution` are sorted, because their order could differ between two runs of the same seed. The command-line summary printed the number of exported files as `Interactions: N files exported` and counted the seven OULAD tables as one file; it now prints `Exported CSV files: N` with every exported CSV file counted. Simulation results and exported CSV files are unchanged ([#188](https://github.com/theaiagent/SynthEd/issues/188)).
- Write no negative `duration_minutes` and no `post_length` below 1 in `interactions.csv`. Forum-post duration, live-session duration and `post_length` were written as drawn from a normal distribution, so default runs held a few impossible cells: with 1,000 students at seeds 42, 7 and 123, 0, 7 and 5 negative forum-post durations (mean 4.0) and 9, 3 and 8 post lengths of 0 or less (mean 6.7). A draw below the limit is now written as `0.0` minutes or a length of `1`. Nothing is drawn again, so the random stream is unchanged: apart from those cells, `interactions.csv`, the other standard files, the OULAD tables, the summary metrics and the validation results are identical at seeds 42, 7 and 123 for one and two semesters (OULAD tables: one semester). The exception is a run that sets the deep-post threshold of the Community of Inquiry module below 1 (default 100) through a custom `garrison._DEEP_POST_MIN_LENGTH` parameter: there a post written with length `1` counts as a deep post. No live-session duration was below zero in these runs; the limit covers configurations with a wider spread ([#238](https://github.com/theaiagent/SynthEd/issues/238)).
- State known limitations and correct wrong statements found in a review of the simulation, grading, validation, calibration and export; only documentation, comments and docstrings change, and simulation results stay the same. The code behind the limitations is unchanged and stays open in the issues linked here.
  - **Terms and courses:** the default course calendar is fixed at 14 weeks, so a shorter term fails every student who does not withdraw ([#200](https://github.com/theaiagent/SynthEd/issues/200)); course weeks and ids are not validated ([#209](https://github.com/theaiagent/SynthEd/issues/209)); an empty calendar or course list means the defaults ([#218](https://github.com/theaiagent/SynthEd/issues/218)).
  - **Population:** `self_regulation_mean` and `financial_stress_mean` are not the population means of the generated attributes ([#210](https://github.com/theaiagent/SynthEd/issues/210), [#234](https://github.com/theaiagent/SynthEd/issues/234)). In `students.csv`, `age`, `prior_education_level` and `years_since_last_education` are sampled independently, so some rows are impossible ([#211](https://github.com/theaiagent/SynthEd/issues/211)), and `enrolled_courses` is the requested load ([#212](https://github.com/theaiagent/SynthEd/issues/212)).
  - **Dropout targeting and semesters:** targets mapped to base rates between 0.010 and 0.025 tend to come out below the midpoint ([#208](https://github.com/theaiagent/SynthEd/issues/208)); the interim status compares with the end-of-run range ([#230](https://github.com/theaiagent/SynthEd/issues/230)); engagement above 0.80 is lowered at the break ([#231](https://github.com/theaiagent/SynthEd/issues/231)).
  - **Validation:** single-semester runs with the shipped references fail the age, prior-GPA and early-attrition checks and reach at most grade B; the prior-GPA reference describes in-course scores ([#201](https://github.com/theaiagent/SynthEd/issues/201)), the age check cannot be passed from 162 students upward ([#204](https://github.com/theaiagent/SynthEd/issues/204)), and the reference correlations have no literature source ([#206](https://github.com/theaiagent/SynthEd/issues/206)).
  - **OULAD export and reports:** exported scores are raw scores before `grade_floor` ([#202](https://github.com/theaiagent/SynthEd/issues/202)); the education order, the gender mapping and the placeholder columns are described ([#213](https://github.com/theaiagent/SynthEd/issues/213), [#237](https://github.com/theaiagent/SynthEd/issues/237)); the limits of the report's radar, timeline and distribution charts are listed ([#215](https://github.com/theaiagent/SynthEd/issues/215), [#216](https://github.com/theaiagent/SynthEd/issues/216), [#217](https://github.com/theaiagent/SynthEd/issues/217)).
  - **Calibration and sensitivity:** `grading.pass_threshold` affects no objective ([#245](https://github.com/theaiagent/SynthEd/issues/245)); total-order indices of weak parameters contain simulator noise ([#219](https://github.com/theaiagent/SynthEd/issues/219)); with several workers one failed trial stops the search ([#222](https://github.com/theaiagent/SynthEd/issues/222)); NSGA-II cannot use `auto_bounds()` ([#220](https://github.com/theaiagent/SynthEd/issues/220)); a default `validate_against_oulad()` call replays the calibration run ([#223](https://github.com/theaiagent/SynthEd/issues/223)).
  - **Reproducibility:** a second `run()` on one pipeline gives a different dataset ([#240](https://github.com/theaiagent/SynthEd/issues/240)), and enabling LLM enrichment changes the numeric cohort ([#242](https://github.com/theaiagent/SynthEd/issues/242)).
  - **Sources:** mechanisms that Rovai (2003), Epstein and Axtell (1996) and Gonzalez et al. (2025) do not contain are described as SynthEd constructs, and an unsupported 40-90% dropout range is removed from a comment.
- Align the documentation, comments and docstrings with the code ([#182](https://github.com/theaiagent/SynthEd/issues/182)); simulation results do not change. The guide now states that `network_link_decay` is subtracted as an absolute amount, that relative grading compares t-scores with the same fixed thresholds, that the `GradingConfig` distribution and noise settings do not affect the simulation, and that `scheduled_events` are descriptive labels. The theory page explains why the default age and prior-GPA checks fail and marks the unavoidable-withdrawal rate and reason weights as assumptions without a cited source; unavoidable withdrawal and positive events are described as simulation mechanisms, not theories. The remaining Turkish test comments are now in English ([#194](https://github.com/theaiagent/SynthEd/issues/194)).
- Recover a parallel Sobol run when the worker pool breaks while samples are still being submitted. The `BrokenProcessPool` error escaped before any result was collected, so the whole run stopped and no sample was retried. Submission now stops at the failing sample and logs its index and the number of samples not submitted; results of accepted samples are kept, and only samples without a result run again in isolation, in their original row order. The limit of two isolated retries is unchanged, a sample that still fails aborts the run before analysis, and a missing result raises `RuntimeError` with the row indices. Other submission errors are not retried, and workers that are still running are not killed (#134).
- Keep calibration ranges inside the order that `EngineConfig` requires for `_ENGAGEMENT_CLIP_LO`/`_HI`, `_LOW_QUALITY_THRESHOLD`/`_HIGH_QUALITY_THRESHOLD` and `_INST_QUALITY_SCALE_LOW`/`_HIGH`. The default `auto_bounds()` ranges of the last two pairs overlapped, so a study could stop midway with a configuration error. `auto_bounds()` now cuts a range that crosses the midpoint of the two defaults at that midpoint, even if the two ranges do not overlap, or limits it by the default of a member that is not sampled, and logs each change. `SobolAnalyzer` and `TraitCalibrator` reject supplied ranges that could break the order, non-finite bounds and repeated parameter names during setup instead of changing them. Indices from `auto_bounds()` describe the narrower ranges; `SOBOL_PARAMETER_SPACE` is unchanged (#133).
- Stop a Sobol analysis with the new `InvalidSobolMetricError` (a `ValueError`) when a metric is absent from a row's output, non-finite or constant, over all rows or over the base (A and B) rows whose variance normalises the indices, before any index is computed. A mean that cannot be computed (no surviving student, no graded item) is still reported by the simulation runner as 0.0 with a warning and analysed as 0.0. A metric with one NaN or infinite row, or a constant metric, was ranked as zero importance for every parameter and could steer the parameter selection for NSGA-II. Non-finite computed indices and confidence intervals are rejected too, which very few base samples can produce, and `rank()` rejects non-finite or incomplete index arrays and empty or repeated parameter names. Results for finite, varying metrics are unchanged, and finite negative indices are still clipped to zero. Small designs whose metric does not vary now stop with an error (#132).
- Reject an explicitly empty parameter selection in `SobolAnalyzer` and `TraitCalibrator` with `ValueError` before any sampling or simulation. An empty tuple or list, such as the result of `auto_bounds(margin=0)`, silently selected the whole default space and started a much larger run than asked for. Only `parameters=None` selects the defaults; code that passed an empty selection for that purpose must pass `None` (#131).
- Count parametrized tests in `synthed.doc_facts` when the values are a named list or tuple, defined in the test file or imported from the package. These were counted as one test each, so the `docs/THEORY.md` inventory was too low for seven test files. Values that cannot be counted from source now raise a warning instead of being silently counted as one (#196).
- Store an independent end-of-semester copy of the peer network in every `SemesterResult.network`, taken with the new `SocialNetwork.snapshot()`. All semester results shared one object with `final_network`, so earlier semesters showed the last semester's edges, and changing the final network changed them too. `final_network` is still the live network, now a different object from the last semester's result. Interaction records, final states, final network and random state were identical before and after at seeds 42, 7 and 123 (12 students in two 6-week semesters, 200 students in four 14-week semesters); only the per-semester networks differ. In the 200-student runs the copies held at most 230 edges per semester (#130).
- Penalise an environmental shock of duration D in D weeks, its arrival week included, unless the term ends or the student leaves first (an unfinished shock is not carried into the next term), instead of D+1, and keep its magnitude through the last active week so that a severe shock can still move a student from Baulke phase 2 to 3 in that week. A new shock can arrive in the week after the last active one. `SimulationState` gains `env_shock_active_week` and `env_shock_last_processed_week`, which start as `None` in every term and cannot be passed as starting overrides; `env_shock_remaining` now counts future weeks only. The shock step raises `ValueError` for a skipped or earlier week and is a no-op when the same week is repeated. Results differ from earlier versions at the same seed because hazard draws move to other weeks; repeated runs of this version are identical. For the default configuration (N=200, 14 weeks), penalised student-weeks fell from 111/110/87 to 70/86/60 and dropout moved from 32.0/30.5/38.5% to 35.0/32.5/37.5% at seeds 42/7/123, with the same validation checks passing and no correlation changing sign. Over 40 further seeds the mean paired change was -0.05 points in dropout (standard error 0.45) and -0.001 in GPA (standard error 0.001). Shock probabilities, durations, magnitudes and the 0.05 penalty factor are unchanged, and no recalibration was done (#129).
- Use the complete weighted component aggregate as the semester grade when `assessment_mode="continuous"`. The aggregate was still multiplied by `midterm_weight`, so with the default 0.4/0.6 weights full marks gave a raw grade of 0.4 instead of 1.0. `midterm_weight`, `final_weight` and `final_score` no longer affect this calculation; the configured weights are kept and apply again in `"mixed"` mode, and explicit eligibility and hurdle requirements still apply. Continuous semester grades differ from earlier runs unless `midterm_weight` was 1, and so do outcomes under absolute grading; relative grading ranks the same students, so its outcomes change only where it falls back to absolute. In 200-student, 14-week runs at seeds 42, 7 and 123 with default weights and absolute grading, the mean raw grade rose from 0.13-0.14 to 0.32-0.34 under `missing_policy="zero"` and from 0.15 to 0.37-0.38 under `"redistribute"`, and `Pass` or `Distinction` outcomes from none to 64-73 and 82-90 students. `pass_threshold` and `distinction_threshold` were not re-derived for the continuous grade scale. Mixed and exam-only results, interaction records, GPA and mastery tracks are unchanged, and nothing was recalibrated (#127).
- Limit exam-week effects to the courses each student is actively taking. The weekly `is_exam_week` flag was institution-wide, so the exam of a course a student did not take added exam stress and triggered Kember's cost-benefit recalculation. The engine now gives each student a copy of the weekly context with the flag derived from `courses_active`; the network step and institution-wide events are unchanged. Default-environment runs (n=200, 14 weeks, seeds 42, 7 and 123), where all courses share exam weeks, give the same measured results. Runs change where courses have different exam weeks: with the four default courses examined in weeks 5/11, 6/12, 7/13 and 8/14 (midterm/final), mean weekly engagement rose by 0.002 to 0.010, the dropout rate by 1.5 to 5.5 percentage points, and mean cost-benefit changed by -0.004 to +0.007 in the same setup. This is one calendar; the direction of the change depends on the calendar and the seed. No coefficient changed and no recalibration was done (#128).
- Grade final-only work without asking for a midterm. With `missing_policy="redistribute"`, a student who had a final but no midterm scores stopped an `"exam_only"` run with an `AssertionError` even when no midterm rule was configured, and so did runs in other modes with `exam_eligibility_threshold` set. A midterm requirement is now checked only for `exam_eligibility_threshold` or a `"midterm"` hurdle. Where such a rule applies, a student who has not withdrawn and has no score in any positively weighted midterm component gets `Fail` under every `missing_policy`, including at a threshold of 0; before, `"zero"` let the grade floor alone clear the rule. A real score of 0 still counts as evidence. In 200-student, 14-week runs at seeds 42, 7 and 123, no outcome changed in the compared configurations that ran before (mixed, final-only, relative, midterm hurdle 0.5, eligibility 0.5), and records, GPA and mastery were identical; other thresholds can produce more `Fail` outcomes. Thresholds and coefficients are unchanged (#126).
- Compute OULAD targets per module/presentation enrollment, joined through `assessments.csv`, so records from other modules or presentations of the same student no longer leak into the selected targets. `extract_targets()` gains `presentations`, treats an empty set as an empty selection, and raises `ValueError` for an empty selection or one without scores or engagement. Each enrollment is one score observation and one engagement observation. `validate_against_oulad()` gains `validation_presentations` and no longer replaces an empty module set with the default. `assessments.csv` is now required. CSV files with a byte-order mark are read. Targets and validation comparisons differ from earlier versions; no calibration was rerun, and the stored reference GPA (3.03, SD 0.75), derived from assessment rows of all modules, is unchanged (#124).
- Count an assignment or exam score of `0` in Kember's cost-benefit quality term. The recalculation selected graded records by `quality_score > 0`, so a real zero was dropped: a week whose only score was 0 applied no quality feedback at all, a score of 0.01 lowered `perceived_cost_benefit` while 0 did not, and a zero beside a positive score left the mean too high. Graded records are now selected by event type alone. Runs without zero scores are unchanged, which includes the default configuration at seeds 42, 7 and 123 (N=200). Runs with zeros can differ from earlier versions at the same seed; a `late_penalty` of 0.3 already produces occasional zeros. With many zeros (`late_penalty` 0.6 to 1.0) mean cost-benefit ends lower and withdrawals rise on average, but a single seed can move either way, so compare versions over several seeds. A week whose graded scores are all zero no longer falls through to the missed-assignment penalty, which was the larger charge. Coefficients are unchanged and were not recalibrated: the default, benchmark and calibration ranges keep `late_penalty` at 0.15 or below, so they were fitted essentially without zero scores, and results at high `late_penalty` lie outside the calibrated range (#163).
- Write `quality_score` in the standard `interactions.csv` for every scored event type (`assignment_submit`, `exam`, `forum_post`), including a real score of `0.0`, and leave it empty for every other type. A zero was written as an empty cell and read as missing data, so averages that skip blanks were too high. Presence now follows the event type, not the value. Columns, order and positive scores are unchanged, and records without a zero score, such as those of default runs at seeds 42, 7 and 123, export to the same file as before; existing files are not corrected and need a new simulation run (#123).
- Draw OULAD `id_student` values from one deterministic map shared by the four student tables: unique positive display numbers are kept and other students get the smallest unused positive integers by UUID order instead of `0`, so rows of different students no longer merge. `export_all()` rejects a repeated student UUID, states that do not match the exported students, and records of unknown students before writing. Ids of students with empty, malformed, zero or shared display ids differ from earlier exports (#122).
- Record each student's term-start course selection in the new `SimulationState.courses_enrolled` tuple and write OULAD `studentInfo`/`studentRegistration` rows from it, instead of one row for every course in the environment. The engine sets it once per run, after starting overrides, and rejects it as an override; it is not carried between semesters. `studied_credits` follows the recorded enrollment. `export_all()` rejects a missing or malformed enrollment record, a duplicate environment course id, and a record for a course outside an exported student's enrollment before writing. OULAD student tables have fewer rows than earlier exports; simulation results are unchanged (#121).
- Export the grading engine's `state.outcome` as OULAD `final_result` instead of re-deriving a label from transcript GPA and dropout flags, which turned `Fail` and `Distinction` decisions into `Pass`. `map_final_result()` now takes the outcome string and rejects anything outside `Withdrawn`/`Pass`/`Fail`/`Distinction`; its four-argument form is removed. `OuladExporter.export_all()` rejects a student without a state or without a finalized outcome before writing. Grading thresholds and outcomes are unchanged; `final_result` values in OULAD exports differ from earlier runs, which should be regenerated (#120).
- Reject OULAD export requests that do not fit one presentation instead of writing incomplete tables. `SynthEdPipeline.run()` raises `ValueError` for `export_oulad=True` with `n_semesters != 1` before generating students or writing any file, and `OuladExporter.export_all()` rejects a non-`1` semester label or a record/dropout week outside the term before creating its directory. Multi-semester runs without OULAD export and single-semester OULAD exports are unchanged; full multi-semester support is tracked separately. The dashboard pre-flight check reports the unsupported combination as an error, so the run does not start and no temporary output directory is created (#119, #145).
- Forward the benchmark profile's institutional and grading settings through `PipelineConfig`, alongside persona, environment, references, seed and output location. Keep automatic dropout targeting disabled and preserve the expected range as a result check. Benchmark results may differ from older runs that used pipeline defaults; profile coefficients and expected ranges are unchanged (#118).
- Limit the runtime privacy description to the measured age/gender/socioeconomic grouping. Remove the unconditional zero-risk claim and disclose that input provenance, formal anonymity and re-identification risk are not verified; custom inputs and LLM text need a separate assessment. Numeric grouping results, thresholds and grades are unchanged (#116).
- Calculate dropout engagement trends over histories with at least four finite observations, independently of the retained group. Report missing/short/invalid histories and cohort coverage, preserve explicit N/A for invalid long histories, align the displayed reference with the existing 0.50 decision threshold, and update diagnostic eligibility without changing simulation parameters (#115).
- Preserve every observed gender category during validation. Report unsupported, zero-probability and invalid labels as explicit support failures instead of crashing or dropping observations; retain zero/zero categories in diagnostics. Reject malformed reference distributions, handle empty/singleton support explicitly, and verify custom cohorts across three seeds without changing model parameters (#114).
- Make GPA validation independent of call history for fixed integer seeds. Recreate the clipped normal reference for each sample count, preserve first-call numeric results and KS/alpha settings, and disclose seed/count provenance. Verify repeated real pipeline reports across three seeds; document the finite-reference and clipped-distribution limits (#113).
- Assess 0% and 100% employment/dropout references using exact binomial boundary rules instead of silently passing impossible observations. Report empty samples as unassessed, reject malformed reference proportions and invalid sample counts, and fail explicitly on undefined interior standard errors. Support accepted real scalars in calculation and strict JSON reports without mutating references. Preserve ordinary Z-tests, dropout range checks and model parameters; verify boundary reporting across three seeds (#112).
- Restore integer event-week keys and typed custom carry-over settings when loading `PipelineConfig` JSON. Reject invalid or colliding week keys before simulation, preserve caller input, and verify saved two-semester configurations against direct Python configurations across three seeds (#117).
- Forward actual outcome labels and persona backstories to pipeline validation. Require complete valid labels for configured pass/distinction rates; report missing labels or absent text as unassessed, and use the entire cohort for backstory coverage. Verify engine counts and text forwarding across three seeds without changing model parameters or validation tolerances (#111).
- Report undefined validation checks as `not_assessed`, with a reason and null measurements, instead of emitting NaN, silently omitting correlations, or treating missing evidence as failure. Quality uses assessed checks only; CLI, dashboard, HTML and benchmark reports show assessment coverage. Pipeline and horizon-measurement JSON reject non-finite numbers. Historical reports remain supported. This changes quality-report semantics without changing simulation or calibration parameters (#110).
- **Documentation consistency:** align usage examples with `PipelineConfig`, distinguish CLI/dashboard JSON formats, correct theory and literature claims, qualify validation/calibration evidence and OULAD semantics, and update security and contribution guidance. Refresh the Zenodo description while preserving released citation metadata.
- **Kember missed-assignment penalty:** require a new miss in the current week before charging the existing cost-benefit penalty. Preserve the streak threshold, graded-item precedence and ongoing feedback. Add event-timing regressions, multi-seed GPA/correlation comparisons, and refreshed targeting curves with independent-seed checks.
- **Enrolled assignment workload:** count only due assignments in each student's active courses when updating exhaustion. Add enrollment-isolation regressions, before/after GPA and correlation measurements, and refreshed dropout-targeting curves with independent-seed checks.
- **Dropout targeting across semesters:** replace the one-semester fallback with measured curves for 1–4 semesters, including the valid low-base-rate region. Interpolation follows adjacent parameter measurements and reports ambiguous or clamped estimates, configuration mismatches, and actual target attainment. Reproducible measurements and independent-seed checks accompany the curves.
- **Multi-semester state continuity:** apply configured engagement recovery after persona initialization and retain raw mastery accumulators alongside transcript GPA. Report semester-specific and cumulative dropout separately.
- **Seeded peer sampling:** preserve participant encounter order when deduplicating activity groups, preventing UUID labels and hash order from changing simulation trajectories.
- **Multi-semester validation:** use complete observed engagement histories and the full simulation horizon for global dropout timing. Clarify the scope of validation grades and replace stale GUIDE targeting figures with measured results.

## [1.8.1] - 2026-06-29

### Fixed
- **`engagement_gpa_correlation` validation test silently never ran** (audit, Finding 1): `_prepare_validation_data` emitted only `final_engagement` in each outcome dict, but `SyntheticDataValidator` reads `o.get("mean_engagement")` for the engagement–GPA Pearson test. The field was always `None`, so the `len(eng_xs) > 10` guard was never satisfied and the engagement–GPA test never appeared in the validation report (proven by the new regression test, which failed before the fix). Fix adds a `mean_engagement` field — the semester mean of `weekly_engagement_history` — to the outcome dict. Mean rather than final-week engagement is used because final-week engagement is a single noisy snapshot truncated at each student's dropout week (so history length varies between students), whereas the semester mean is a stable, low-variance summary and the empirically stronger GPA predictor (the engine truncates history at dropout; it does not zero-pad, so there is no "~0 final-week" artifact). New regression test `test_pipeline_validation_includes_engagement_gpa_correlation`.
- **Sobol failed-sample handling no longer contaminates sensitivity indices** (audit, Finding 5; hardened after automated review): the parallel branch of `SobolAnalyzer._run_simulations` previously zero-filled any sample whose worker raised (`dropout_rate=0.0, mean_engagement=0.0, …`), blending fabricated zeros into the Saltelli matrix and silently skewing the S1/ST indices. Saltelli's rigid `n*(D+2)` row order forbids dropping a row, so the fix instead re-runs every sample that has no result. After the parallel pass, any slot still `None` — the worker raised, the process died (`BrokenProcessPool`), or the pass hit its time budget — is retried in isolation on a *fresh* single-worker executor (so a pool broken by one worker death cannot doom the whole run), up to `_MAX_SAMPLE_RETRY_ATTEMPTS` (2) times, then `RuntimeError` if still failing. Behaviour change: an unrecoverable sample aborts the run instead of returning contaminated indices. New `_result_with_retry` + `_run_sample_isolated` helpers, covered by four unit tests and four real-subprocess integration tests (worker-death recovery, fail-fast, output ordering, and timeout→isolated-retry recovery).
- **`TheoryModule` protocol docstring corrected** (audit, Finding 3): it stated that engagement-composition theories define `_PHASE_ORDER`; they define `_ENGAGEMENT_ORDER` (enforced in `engine.py`). `_PHASE_ORDER` governs phase-method *discovery* ordering. The docstring now documents both attributes accurately.
- **README & GUIDE "zero engine changes" claim narrowed** (audit, Finding 2): both implied any new theory needs no engine edit. Only phase-method theories are auto-discovered; the six engagement-composition theories (Bean, Kember, Moore, Rovai, Gonzalez, PositiveEvents) are still manually instantiated in `engine.py` (tracked by an in-code TODO). Wording in both docs now distinguishes the two cases.
- **PyPI classifier aligned with development stage** (audit, Finding 4): `Development Status :: 5 - Production/Stable` → `4 - Beta`, consistent with the README's "under active development — APIs and output formats may change between versions."
- **CI dependency caps** (`build`): pin `numpy<2.5` and `scipy<1.18` in `pyproject.toml`. scipy 1.18.0's array-API `ks_1samp` passes `where` positionally to `ndtr`, which numpy 2.5.0 rejects (`TypeError: ndtr() takes from 1 to 2 positional arguments but 3 were given`), breaking `stats.kstest`/`pearsonr` across the validation suite — CI's unbounded `scipy>=1.10.0`/`numpy>=1.24.0` had started resolving to that broken combo. scipy 1.17.x + numpy 2.4.x verified green against the full suite; lift the caps once fixed upstream.

## [1.8.0] - 2026-05-23

### Added
- **Calibrate tab named validation scorecard** (audit P1-1, PR B) replaces the placeholder inside `#calibrate_content_area` with a collapsible bslib-accordion table listing every test in `report["validation"]["results"]` by name, metric, synthetic value, reference, statistic, p-value, and pass/fail marker. Empty-state handling for "no simulation yet" and "no validation data" states. Interpretive footer on the multiple-testing regime (≈1.1 expected false positives at α=0.05 across ~22 tests under positive dependence). New module `synthed/dashboard/components/calibrate_panel.py`; `app.py` swaps `calibrate_placeholder_ui` for `calibrate_panel_ui` and adds one inline `calibrate_area` render that reads the existing `sim_results` reactive. No new reactives, no OULAD reads. OULAD reference overlay (audit P1-2) is deferred to PR B.2/B.3/B.4 after statistical review found unresolved scale-mismatch (engagement) and filter-parity (score) issues — see `docs/superpowers/specs/2026-04-19-calibrate-tab-pr-b-design.md` §7. Tests: new `tests/test_dashboard_calibrate.py` (31 tests); `tests/test_dashboard_nav.py::test_calibrate_placeholder_has_no_run_button` replaced by `test_calibrate_panel_swap_uses_new_component`. Post-review corrections: (1) `calibrate_area` now calls the shared `_get_validation_results` helper instead of inlining the dispatch (architect Q1); (2) `_scorecard_footer` rewritten to distinguish α-governed hypothesis tests from deterministic range/threshold/sign checks and to surface the `_effective_alpha(N) = max(0.05·√(200/N), 0.001)` scaling (statistician round-4 review); (3) non-dict entries now raise a visible Bootstrap-warning banner above the table instead of being silently dropped.
- **Dashboard accessibility pack** addresses the P1-6 / P1-7 / P1-10 / P3-2 findings deferred from the 2026-04-17 dashboard audit:
  - **P1-6 keyboard focus visibility** (WCAG 2.4.7): `theme.py` adds a `*:focus-visible` rule (2px solid `var(--accent)` + 2px offset) plus stronger 0.5-opacity focus shadows on `.btn`, `.accordion-button`, `.preset-btn`, and a 4px-ring slider-handle indicator. Mouse clicks keep the existing aesthetic via the `:focus-visible` UA heuristic; only keyboard tabbing paints the strong ring.
  - **P1-7 tooltip ARIA**: `_tooltip_icon()` in `components/param_panel.py` now emits `aria-label="Help: <description>"` + `role="img"` on the `?` glyph span, so screen readers announce the parameter help text on focus instead of "question mark" / nothing.
  - **P1-10 numeric-input locale**: `app.py` head injects a small JS that sets `document.documentElement.lang = 'en'` and walks every `input[type="number"]` to apply `lang="en"` + `inputmode="decimal"`. A `MutationObserver` re-applies on dynamically-mounted editors (`distribution_editors`, accordion expansion). Fixes "2,3" rendering for value 2.3 in TR Chrome.
  - **P3-2 section heading contrast**: new `.section-heading` class (uppercase, 700 weight, `--text-primary` color, 0.5 px tracking) restores the heading affordance on the three audit-named muted headings — "Distributions" (`app.py`), "Presets" (`components/param_panel.py`), and the per-distribution label (Gender / Region / Prior Education etc.) in `components/distribution_editor.py`. In-accordion sub-headings already had the `.accordion-body h6` override and are unchanged.
  - Tests: new `tests/test_dashboard_a11y.py` covers tooltip ARIA + locale script presence; `tests/test_dashboard_theme.py` extended with `test_focus_visible_outline_present` and `test_section_heading_class_defined` regression guards.
- **Phase 1.5 `synthed/analysis/` coverage uplift** raises the two laggard files into the safe zone: `nsga2_calibrator.py` 69% → 94% and `sobol_sensitivity.py` 83% → 98%. New tests cover the previously-uncovered `_run_parallel` paths in both modules (real `ProcessPoolExecutor` with `n_workers=2`, minimal `n_students`/`n_trials` for IPC + pickling fidelity), profile-as-`BenchmarkProfile`-object branches in `NSGAIICalibrator.run`/`validate_solution`/`reevaluate_pareto_front`, the no-feasible-solutions error path, sequential trial-exception handling, milestone progress logging, and the `inst.*`/`grading.*` field-validation errors in `SobolAnalyzer`. Aggregate `analysis/` component now **95%** (full suite, was 88%) — comfortably above the new blocking 85% codecov gate. Mocking subprocess workers is intentionally avoided — the parallel branches must exercise real pickling and IPC to catch issues that mocks would mask.
- `synthed/doc_facts.py` now counts `pytest.mark.parametrize` cardinality when tallying the test suite. The previous AST-only tally undercounted by one for every parametrized test (only `test_dashboard.py::test_port_validation_out_of_range[80,70000]` exists today, hence the 821-vs-822 drift between `doc_facts` and `pytest --collect-only`). Recognises the literal-list form of the second positional argument; non-literal forms still fall back to a single test (preserves prior behaviour for dynamic parametrize sources).
- **Auto-generated test inventory table** (issue [#87](https://github.com/theaiagent/SynthEd/issues/87)): `doc_facts.py` now auto-generates the `docs/THEORY.md` Test Suite inventory table from live test discovery. Sentinel comments (`<!-- BEGIN:test_inventory -->` / `<!-- END:test_inventory -->`) demarcate the table region. The Coverage column is extracted from each test file's module-level docstring via AST. Running `doc_facts --fix` regenerates the table; `--check` fails CI if it diverges. Three test files that lacked module docstrings (`test_institutional_config.py`, `test_nsga2_calibrator.py`, `test_pareto_utils.py`) gained them. Eliminates the recurring docs-drift source identified in the Phase 1.5 audit (13 drift points, 73 tests worth of stale table entries).
- `.codecov.yml` with project-tailored, per-component coverage targets calibrated to the actual structure of the codebase (theory modules 95%, simulation engine 90%, validation/utils/data_output/agents 88-90%, pipeline 95%, analysis 85% blocking after Phase 1.5 uplift, dashboard 70% informational). Project status uses `target: auto` with a 1 pp threshold; patch status is informational. CLI tooling (`synthed/doc_facts.py`) and root-level orchestration scripts (`run_*.py`) excluded from measurement.

### Changed
- **`ValidationResult.passed` contract tightened** (issue #93, follow-up from PR B): `ValidationResult.__post_init__` now rejects non-bool `passed` values with `TypeError`. `numpy.bool_` (emitted by validator comparisons like `ks_p > alpha`) is coerced to Python `bool` — numpy 2.x no longer subclasses `bool`, which would otherwise have tripped the strict check. All 19 `passed=` sites in `synthed/validation/validator.py` verified bool-compliant. Dashboard consumers (`validation_grade`, `scorecard_table` count) can now rely on strict-bool semantics without `is True` guards.
- **`_get_validation_results` becomes the single canonical normalizer** (issue #94, follow-up from PR B): the helper now filters non-dict rows internally and returns `tuple[list[dict], int]` where the second item is the count of malformed entries dropped. `scorecard_table`, `validation_grade`, `validation_grade_sub`, and `chart_validation` all drop their inline `isinstance(r, dict)` guards — four drift-prone filter stances collapse to one. `scorecard_table` signature becomes `(results, dropped=0)`; the dashboard's `calibrate_area` now calls `scorecard_table(*_get_validation_results(report))` to unpack the tuple.
- **Phase 1.5 documentation quality pass**: comprehensive audit and resync of public docs (`README.md`, `docs/THEORY.md`, `docs/CALIBRATION_METHODOLOGY.md`, `docs/GUIDE.md`) against current code. Surgical precision pass with ground-truth verification for every numeric and structural claim.
  - **`docs/GUIDE.md` §Calibration Pipeline restructured** from "Four-phase pipeline (Sobol → Bayesian → Validation → NSGA-II)" to "Standard Pipeline (Sobol → NSGA-II) + Optional Helpers". The prior framing misrepresented `run_calibration.py`, which only runs two phases; `TraitCalibrator` and `validate_against_oulad` are standalone utilities invoked only in `tests/test_trait_calibration.py`, never in production. All code blocks preserved; `analyzer.rank(..., top_n=20)` aligned with production default.
  - **`docs/CALIBRATION_METHODOLOGY.md` §6 Diagnostic Visualizations reframed** from prescriptive ("should accompany") to recommended; added §6.1 implementation status table showing, for each of the 7 listed diagnostics, whether v1.7.0 captures the raw data and whether a chart is rendered. None are rendered in v1.7.0; the Calibrate tab is an explicit placeholder. Chart rendering tracked as a Phase 2 deliverable in the private calibration roadmap.
  - **Validation test count corrected** from "21" to "22 (default; up to 24 with backstory validation)" across README, THEORY (three locations including Mermaid diagram), METHODOLOGY, GUIDE troubleshooting example. Actual breakdown: 3 demographics + 2 academic + 13 correlations + 3 temporal + 1 privacy = 22 default; + 2 backstory = 24 with LLM enrichment.
  - **`docs/THEORY.md` test inventory table resynced**: 10 per-file counts corrected (`persona` 26→27, `engine_grading` 6→14, `environment` 4→7, `dashboard` 42→41, `grading` 47→49, `nsga2_calibrator` 12→18, `pareto_utils` 10→19, `pipeline_integration` 11→25, `sobol` 26→37, `llm_client` 27→28); 3 missing files added (`test_report` 11, `test_dashboard_theme` 5, `test_dashboard_nav` 3). Top-level "811 tests across 46 files" now consistent with the internal table sum (previously summed to 738). L2 Correlations list gained missing `engagement-GPA` entry; L5 Backstory "consistency" split into actual two tests.
  - **`docs/THEORY.md` structural additions**: Table of Contents gained *Institutional Quality* and *Grading and Outcome Classification* entries (sections existed but were unlinked); Project Structure gained `synthed/dashboard/` and `synthed/report/` subtrees (`__main__`, `app`, `theme`, `charts`, `config_bridge`, `components/`; and `generator`, `charts`, `translations`, `templates/`). Factor Clusters table annotated that the three CoI presences (`social_presence`, `cognitive_presence`, `teaching_presence`) live on `SimulationState.coi_state`, not on `StudentPersona`.
  - **`docs/GUIDE.md` `GradingConfig` defaults corrected**: `pass_threshold` 0.50 → 0.64, `distinction_threshold` 0.85 → 0.73, `assessment_mode` `"continuous"` → `"mixed"`. Mode semantics clarified: `"mixed"` = midterm + final; `"continuous"` = midterm only, no final; `"exam_only"` = final only.
  - **`docs/GUIDE.md` multi-semester carry-over table corrected**: "Social integration (decayed 20%)" → "70% retained" (code has `social_integration_decay=0.70` retention factor, not decay fraction); "Exhaustion (reduced 70%)" → "reduced 60%" (code has `exhaustion_recovery=0.60`).
  - **`docs/GUIDE.md` Theory Protocol API documentation** gained missing 4th phase `contribute_engagement_delta` and clarified that execution order is governed by two attributes (`_PHASE_ORDER` for `on_individual_step` dispatch, `_ENGAGEMENT_ORDER` for engagement-phase dispatch).
  - **`docs/GUIDE.md` Parameter Naming Convention table** gained missing `kember.*` and `grading.*` rows; now covers all 13 active prefixes in `SOBOL_PARAMETER_SPACE`.
  - **`docs/CALIBRATION_METHODOLOGY.md` §5 workers clarification**: corrected from "workers = 8" (described as default) to "workers = 1 (CLI default); pass `--workers 8` on 16-core hosts". Added defaults note at the top of §5 distinguishing the production `run_calibration.py` invocation values (pop_size=200, n_trials=62000, n_samples=512) from the smaller class-method-signature defaults intended for quick local testing.
  - **Minor numeric/example fixes in `docs/GUIDE.md`**: 1-semester dropout estimate "~38%" preserved (matches `CalibrationMap` interpolation at `base=0.46`); troubleshooting calibrated range corrected to "~0.25 to ~0.48" (full 1-semester range across `CALIBRATION_DATA` grid); `Dashboard Calibrate tab` feature list gained "cross-seed distance comparison (42 vs 2024)" to match the placeholder at `synthed/dashboard/app.py:66-76`; troubleshooting example `Quality: D (12/21 tests passed)` updated to `12/22` for consistency with the new total.
  - **`synthed/analysis/sobol_sensitivity.py`** prefix convention comment synced with the actual parameter space: removed stale `"epstein."` entry (no entries exist in `SOBOL_PARAMETER_SPACE`); added missing `"grading."` entry (four entries exist at lines 154-158). No behavior change.
  - Follow-up issue [#87](https://github.com/theaiagent/SynthEd/issues/87) tracks auto-generating the `docs/THEORY.md` Test Suite inventory table via `doc_facts` to eliminate the drift source at the root.
- **SSQ integration test thresholds empirically calibrated** (issue [#86](https://github.com/theaiagent/SynthEd/issues/86)): 50-seed study (seeds 41–90, n=200) measured paired per-seed dropout effects: high-SSQ mean=0.0482 (p10=0.0140), low-SSQ mean=0.0687 (p10=0.0295). Both p10 ≥ 0.012 → `eps` lowered from 0.010 to 0.008 with >90% power; seed count unchanged at 10. `docs/CALIBRATION_METHODOLOGY.md` §7.2 expanded with measured distributions. Measurement script: `scripts/measure_ssq_effect.py`.

### Fixed
- **Flaky `test_high_ssq_lower_dropout` / `test_low_ssq_higher_dropout`** (`tests/test_baulke_institutional.py`): the 3-seed × n=200 design gave a per-seed dropout std ≈0.0337 (SE ≈0.0195 across 3 seeds), so the 0.005 assertion threshold was ~0.26σ — well within seed variance. CI observed `diff=0.002` on Python 3.10, triggering fail-fast that also cancelled the 3.12 job. Raised seed count to 10 (seeds 41..50) and epsilon to 0.010 symmetrically for both directional tests; new SE ≈0.011 puts the threshold at ~0.9σ — still directional, no longer flaky. Full suite: 812 passed in 124s locally.

### Removed
- `synthed/dashboard/app.py::_RUN_SIMULATION_INPUT_ID` constant. It was a workaround introduced for `tests/test_dashboard_nav.py::test_calibrate_placeholder_has_no_run_button`, which sliced the module source on `def calibrate_placeholder_ui` / `\ndef ` boundaries and would have hit the `"run_simulation"` literal anywhere in the intervening lines. The test now uses `ast.get_source_segment` to extract only the `calibrate_placeholder_ui` body, so the literal at the call site (`ui.input_action_button("run_simulation", ...)` and `@reactive.event(input.run_simulation)`) no longer needs to be hidden behind a constant. Behaviour-equivalent — the input ID stays `"run_simulation"`.
- `calibration_output/nsga2_default.json` — stale 4 KB artifact from a pre-v1.7.0 quick test (Apr 12 timestamp, 500 evaluations) that was not referenced anywhere in the methodology documentation. The two seed-specific files (`nsga2_default_seed42.json`, `nsga2_default_seed2024.json`) and their combined `nsga2_all_profiles.json` are the v1.7.0 release artifacts and remain.

## [1.7.0] - 2026-04-18

### Changed
- **Calibration knee-point cross-seed log demoted to informational**: the previous binary "ROBUST/DIVERGENT" verdict against a 0.1 normalized-RMS threshold was a heuristic, not a Fisher Information–derived gate. Cross-seed parameter scatter is the expected signature of the model's structural non-identifiability (20 free parameters × 2 scalar objectives), not an optimizer regression.
- **`docs/CALIBRATION_METHODOLOGY.md` reworked**: added §7 "Limitations & Identifiability" documenting the parameter null space, Monte Carlo noise floor (~1.5–2 pp dropout σ at n=1000), parameter-interpretation caveats, and the planned identifiability improvements. Saltelli (2002) citation corrected (*Computer Physics Communications* 145(2):280-297, with DOI). §1 parameter-scope clarified (68 Sobol candidates / 70 EngineConfig fields / 20 NSGA-II actively optimized). Computational budget table updated with measured wall-clock times. §3 framing aligned with §7 (single non-identifiability story). §7.4 GPA-weight cross-seed numerical claim corrected after data re-check.
- **`docs/GUIDE.md` numerical corrections**: default benchmark profile expected dropout 35-60% → 20-45% (matches `expected_dropout_range=(0.20, 0.45)` in code), 1-semester default dropout estimate ~41% → ~38% (matches `CalibrationMap` interpolation), `CALIBRATION_DATA` measurement date 2026-03-31 → 2026-04-14, removed obsolete TraitCalibrator-era "GPA gap in calibration" troubleshooting entry (NSGA-II achieves `gpa_error=0.004`, the entry's 8.6% gap advice was stale).
- **Dashboard mode split (PR A skeleton)**: renamed the "Configure" nav tab to "Research" and added a new "Calibrate" nav tab with a placeholder describing upcoming calibration tooling. No behavior change — all current functionality is preserved under Research. The Calibrate tab is inert in this release; follow-up work will add OULAD-indexed calibration features (reference overlays, validation test scorecard, Pareto viewer, HV convergence).
- **Spectrum refactoring**: 3 binary + 1 integer persona field converted to 3 continuous [0,1] floats — `is_employed`+`weekly_work_hours` → `employment_intensity`, `has_family_responsibilities` → `family_responsibility_level`, `has_reliable_internet` → `internet_reliability`
- Factory uses Beta distributions: Beta(2.5,3) employment, Beta(2,4) family, Beta(8,2)/Beta(4,3) internet (SES-dependent)
- Bean & Metzner: `_OVERWORK_PENALTY` → `_EMPLOYMENT_PRESSURE_FACTOR` (0.04), `_OVERWORK_THRESHOLD_HOURS` removed, continuous pressure formulas
- Kember: `_OC_STRESS_THRESHOLD` removed, fully continuous opportunity cost via `employment_intensity * financial_stress * _OC_FACTOR`
- Academic Exhaustion: 1.5x scaling compensation for employment /40→/60 domain shift
- Engine: probability-weighted login hours, continuous live session attendance penalty
- Sobol parameter space: 69 → 68 params (`_OC_STRESS_THRESHOLD` removed, `_OVERWORK_PENALTY` renamed)
- `CALIBRATION_DATA` re-measured post spectrum refactoring (dropout rates shifted ~22% lower)
- README Key Features reorganized into 4 categories, Zenodo description restructured

### Fixed
- **Calibration result aggregation bug**: `nsga2_all_profiles.json` now contains all calibration seeds with an explicit `seed` field for disambiguation. Previously `all_results` was reset inside the per-seed loop in `run_calibration.py`, so the combined-profile JSON only retained the last seed's results.
- **Dashboard light theme navbar** (was invisible, 1.1:1 contrast): migrated `page_navbar` off deprecated `bg=`/`inverse=True` to `navbar_options(class_="navbar-adaptive")`. Dropping `inverse=True` removes `data-bs-theme="dark"` from the nav element which was defeating `body.light-mode` background override via Bootstrap source order. Logo + active tab now render 17:1+ contrast in both themes.
- **Dashboard tablet 768px run-bar overlap**: replaced fixed 3× `ui.column(4, ...)` row with `ui.layout_columns(col_widths={"sm":12,"lg":4})` so run button, preflight check, and status stack vertically below 992px (sidebar stays side-by-side at 768px — no media query collapses it — so main area drops below 600px and can't fit three horizontal columns).
- **Dashboard run-bar status text contrast**: Bootstrap's default `.text-secondary` color (dark gray) was winning over our CSS variable on the dark navbar, producing ~1.88:1 contrast for the "N=..., seed=..." status text (WCAG AA fail). Added an explicit `color: var(--text-secondary) !important` rule to `.text-end.text-secondary` so the status text now uses our theme variable, and raised `TEXT_SECONDARY` from `#94A3B8` (7.4:1 on `--bg`) to `#B0BCC8` (9.8:1) for consistent above-AA margin across all custom `var(--text-secondary)` usages (labels, `h6`, nav links, tooltips).
- GPA calibration target corrected: gpa_mean 2.3→3.03 (actual OULAD score proxy 75.80/100×4.0)
- NSGA-II force-include: grading params (grade_floor, pass_threshold, GPA weights) always included in optimization
- **OULAD reference statistics**: dropout 0.42→0.312 (Withdrawn only, Fail≠Dropout), gender male 0.48→0.55, employment 0.78→0.69, dropout_base_rate 0.80→0.46, dropout_range (0.35,0.55)→(0.20,0.45)
- `configs/default.json` synced with corrected PersonaConfig/ReferenceStatistics defaults
- `CALIBRATION_DATA` re-measured with corrected PersonaConfig defaults (2026-04-14)
- `docs/CALIBRATION_METHODOLOGY.md` power analysis recalculated with p=0.312 (SE, MDE, NAF, CI tables)
- Sobol/NSGA-II weight normalization: constrained weight groups (assignment, exam, submit) now normalized in `_sim_runner.py` before EngineConfig creation, preventing crash when parameters are sampled independently
- Calibration parameters: `n_students` 100→500, `n_samples` 128→512, `n_trials` 12,800→62,000, `pop_size` 160→200, validation seeds 3→10
- Sequential calibration path refactored from `study.optimize()` to manual ask/tell loop with per-generation HV tracking

### Added
- **HV convergence tracking**: `compute_hypervolume()` in `pareto_utils.py` tracks hypervolume per NSGA-II generation, stored in `ParetoResult.hv_history`
- **Pareto front re-evaluation**: `reevaluate_pareto_front()` re-evaluates solutions at N=2,000 with 3 seeds for noise-free knee-point selection
- **Replicated calibration**: 2 independent NSGA-II seeds (42, 2024) with `compare_knee_points()` for robustness comparison
- **Calibration methodology**: `docs/CALIBRATION_METHODOLOGY.md` — reference document with power analysis, NAF framework, 18 citations (now including Brun et al. 2001 and Gutenkunst et al. 2007 for the identifiability discussion)

### Removed
- Internal UI/UX audit document (`docs/dashboard-ui-audit-2026-04-17.md`) removed from the public repository. Findings have been incorporated into the relevant implementation PRs.

## [1.6.0] - 2026-04-12

### Changed
- `contribute_engagement_delta(ctx: TheoryContext) -> float` added to `TheoryModule` Protocol as engagement composition phase — 9 theories now return engagement deltas via protocol dispatch instead of inline engine calls
- `_ENGAGEMENT_ORDER` class attribute on engagement theories (Tinto=100, BeanMetzner=200, PositiveEvents=300, Rovai=400, SDT=500, Moore=600, Garrison=700, Gonzalez=800, Kember=900)
- `_update_engagement` refactored from 110-line monolith to 27-line protocol dispatch loop (engine.py 590→520 lines)

## [1.5.0] - 2026-04-09

### Added
- `TheoryModule` Protocol with phase-based dispatch (`on_individual_step`, `on_network_step`, `on_post_peer_step`)
- `TheoryContext` frozen dataclass as uniform argument envelope for theory modules
- `discover_theories()` auto-discovery function replacing hardcoded theory imports
- Engine Phase 1/2 loops now iterate over discovered theories via protocol dispatch
- `_PHASE_ORDER` class attribute on migrated theories (Tinto=10, Garrison=20, SDT=30, Epstein=40, Baulke=50)

## [1.4.0] - 2026-04-08

### Added
- `InstitutionalConfig.support_services_quality` modulates Baulke dropout phase thresholds via `scale_by()` — 13 thresholds scaled, better institutions produce lower dropout
- `PipelineConfig` frozen dataclass — groups 16 pipeline params with JSON `to_dict()`/`from_dict()` serialization
- Deprecation bridge: legacy `SynthEdPipeline(seed=42)` kwargs still work with `DeprecationWarning`

## [1.3.0] - 2026-04-05

### Added
- `grading_method="relative"` support — t-score standardization with cohort-relative outcome classification, automatic fallback for small cohorts
- `normalize_t_scores()` utility for t-score to 0-1 conversion
- `SobolAnalyzer` parallel execution via `n_workers` parameter (ProcessPoolExecutor)
- Warning when `n_students < 100` (calibration reliability)

### Changed
- `SimulationEngine._simulate_student_week` split into 5 focused methods
- `_assign_outcomes` refactored into absolute/relative dispatcher with shared eligibility filter
- `_validate_correlations` uses declarative test table via `_correlation_test` helper
- `ODLEnvironment.get_course_by_id` uses O(1) dict lookup
- Calibration mode skips temp directory I/O
- `ReferenceStatistics` and `ValidationResult` extracted to `validation/types.py`

## [1.2.0] - 2026-04-05

### Added
- **EngineConfig**: Frozen dataclass holding all 70 engine tuning constants — assignment/exam quality weights, engagement deltas, interaction parameters — with `__post_init__` validation (weight sums, ordering constraints, positivity guards)
- **`--workers N` CLI flag** for `run_calibration.py` — parallel NSGA-II calibration via ProcessPoolExecutor
- **`doc_facts --fix`**: Auto-update stale numeric metrics (test count, Sobol params) across README, THEORY, .zenodo.json
- **Codecov coverage test** for `openai` ImportError branch

### Changed
- Engine override mechanism: `setattr()` replaced with `dataclasses.replace()` on frozen `EngineConfig` — field-name allowlisting prevents arbitrary attribute injection
- `_sim_runner.py`: Cached `_ENGINE_FIELDS` / `_INST_FIELDS` frozensets at module level (was recomputing per call)
- Theory module overrides: `__dunder__` and unknown-attribute guards added to `setattr` path
- `inst_overrides` now validated against `InstitutionalConfig` fields (was unfiltered)
- Sobol threshold fix: `pass_threshold` and `distinction_threshold` sorted when both sampled independently
- Calibration output: stale old-profile JSON files removed, new `nsga2_default.json` added (12,800 trials, IN RANGE)

### Fixed
- Sobol sampling could generate `distinction_threshold < pass_threshold`, violating GradingConfig invariant

## [1.1.0] - 2026-04-03

### Added
- **GradingConfig**: Configurable institution-level grading policy (18 parameters) — Beta/Normal/Uniform distributions, weighted semester grades, dual-hurdle pass requirements, exam-only and continuous assessment modes, late penalty, exam eligibility threshold
- **Outcome classification**: Distinction/Pass/Fail/Withdrawn assignment at end of simulation run, with floor-adjusted transcript scale thresholds
- **ProcessPoolExecutor parallelism** for NSGA-II calibration — 4-8x speedup via Optuna ask/tell API
- **Sobol grading parameters**: pass_threshold, distinction_threshold, late_penalty in sensitivity analysis
- **Validation tests**: outcome distribution (pass_rate/distinction_rate) and engagement-GPA correlation
- **Automated PR review** configuration

### Changed
- Consolidated 4 benchmark profiles into single "default" profile (mega university parameters) — users customize via PersonaConfig/InstitutionalConfig/GradingConfig
- `summary_statistics` extracted to `synthed/simulation/statistics.py` (engine.py 800→740 lines)
- Default pass_threshold=0.64, distinction_threshold=0.73 (empirically calibrated from simulation percentiles)
- CalibrationMap re-measured post engine changes (forum quality RNG, scale_by modulation)
- Sobol space: removed dead dist_alpha/dist_beta, added outcome-affecting params (69 total)
- T-score standardization uses population std (ddof=0) instead of sample std

### Removed
- Benchmark profiles "high_dropout_developing", "moderate_dropout_western", "low_dropout_corporate", "mega_university" replaced by single "default" profile
- `_DeprecatedProfileDict` backward compatibility wrapper

### Fixed
- Grade floor now applied before outcome classification (was comparing raw quality against transcript-scale thresholds)
- Division-by-zero guard in summary_statistics for empty states
- dual_hurdle with final_score=None now fails the hurdle (was silently passing)
- grading_method="relative" rejected with clear error (was silently ignored)
- Float tolerance for weight sums: 1e-9 → 1e-6 (prevents false rejection of valid floats)

## [1.0.0] - 2026-04-02

### Added
- Dual-track GPA system: transcript GPA (grade floor applied) and perceived mastery (raw quality)
- Opportunity cost mechanism in Kember cost-benefit analysis for employed, stressed students
- Environmental shocks: stochastic life events (job loss, health crisis, family emergency) via Bean & Metzner
- InstitutionalConfig: 5 institution-level quality parameters modulating theory constants
  - instructional_design_quality, teaching_presence_baseline, support_services_quality
  - technology_quality, curriculum_flexibility
- NSGA-II multi-objective calibration via Optuna NSGAIISampler
  - 2 objectives (dropout error, GPA error), 3 constraints
  - Pareto front with geometric knee-point selection
  - Per-profile calibration with Sobol parameter selection
- Calibration mode flag for faster simulation runs (skips CSV export)
- 4 benchmark profiles with institutional quality parameters

### Changed
- Sobol parameter space expanded from 52 to 66 parameters
- Benchmark profiles include InstitutionalConfig (required field)
- Pipeline accepts optional institutional_config parameter

### Removed
- 4 unused ODLEnvironment fields (lms_availability, support_responsiveness, peer_interaction_density, institutional_dialogue_norm)

## [0.7.0] - 2026-04-02

### Added
- Benchmark report generation via `--benchmark` CLI flag with markdown comparison table and JSON results
- `--benchmark-profile` flag for running a single institutional profile
- Structural grade floor (`_GRADE_FLOOR=0.45`) reducing GPA calibration gap from 8.6% to 3.3% vs OULAD
- GitHub Sponsors support (FUNDING.yml)
- Community files: CONTRIBUTING.md, SECURITY.md, Code of Conduct, CODEOWNERS, issue/PR templates

### Changed
- Benchmark profiles recalibrated with hybrid approach (adjusted dropout_base_rate + realistic expected_dropout_range)
- Loss weight rebalance: dropout 0.50 to 0.40, GPA 0.30 to 0.40, engagement 0.20
- `CALIBRATION_DATA` re-measured post grade-floor (N=500, 5 seeds, 11 data points)
- `_GRADE_FLOOR` added to Sobol parameter space (53 params total)

## [0.6.3] - 2026-04-01

### Added
- 8 new coverage tests: auto_bounds edge cases, pipeline OULAD export, cost check blocking, Baulke GPA triggers, LLM HTTP warning, invalid scores

### Changed
- GPA gap reduced from 15% to 8.6% with 80 Optuna trials (sweet spot identified)
- Calibration documentation updated with trial count comparison table

## [0.6.2] - 2026-04-01

### Added
- GPA-dropout correlation validation test (point-biserial)
- Dropout early attrition timing validation test
- Edge case tests for auto_bounds (margin=0, missing columns)
- Empty CSV guards in OULAD target extraction

### Changed
- Dropout rate default changed from point estimate (0.50) to range-based (0.35-0.55)
- Age distribution KS test now uses deterministic one-sample kstest against theoretical CDF
- README restructured via Diataxis framework: slimmed from 578 to 127 lines
- Content reorganized into User Guide (docs/GUIDE.md) and Theory & Architecture (docs/THEORY.md)
- CI pipeline-smoke N increased to 100 for stability

### Fixed
- Stale parameter count comment corrected to 52

## [0.6.1] - 2026-04-01

### Added
- `auto_bounds()` function for adaptive Sobol parameter space generation from PersonaConfig defaults
- Configurable margin, validation range clipping, non-tuneable constant exclusion
- Per-source filtering (include_config, include_engine, include_theories)
- USAGE.md comprehensive user manual (14 sections)

## [0.6.0] - 2026-04-01

### Added
- Sobol sensitivity analysis (SALib): variance decomposition across 51 parameters with S1 and ST indices
- Bayesian optimization (Optuna TPE): weighted composite loss (50% dropout + 30% GPA + 20% engagement CV)
- OULAD comparative validation with held-out module split and letter grading
- `select_top_parameters()` bridging Sobol rankings to Optuna search space
- Shared simulation runner (`_sim_runner.py`) for DRY between Sobol and Optuna
- Assignment/exam quality weights added to Sobol parameter space (7 new GPA-driving parameters)
- `std_final_engagement` in engine summary statistics
- Column validation on OULAD CSV reads
- Dependencies: SALib>=1.4.0, optuna>=3.0.0

## [0.5.0] - 2026-03-31

### Added
- LLM backstory cluster: 7 templates, 12 life events, 8 regions, base_url for local/Ollama providers, cache TTL/LRU, cost warning, streaming
- Optional name generation: 10 regional name pools (488 first, 235 last names), off by default (`--names` to enable)
- GPA feedback loop: cumulative GPA feeds into Kember cost-benefit, Baulke non-fit/triggers, and SDT competence
- Multi-semester prior GPA update: earned GPA blends into prior_gpa (60/40 weighted) during carry-over
- Coping factor: state-level Bean & Metzner pressure attenuation with diminishing returns, 70% retention across semesters
- Zenodo metadata (.zenodo.json + CITATION.cff) with ORCID IDs

### Changed
- SeedSequence-based RNG isolation for name generation
- Log identifiers use persona.id instead of persona.name

## [0.4.2] - 2026-03-31

### Added
- 2 new validation tests: garrison_coi_engagement and epstein_network_degree_engagement correlation (19 tests total)
- README: multi-semester carry-over vs reset table, Use Cases section, behavioral fidelity positioning

### Changed
- Calibration data re-measured post-revert (N=500, 5 seeds)

### Fixed
- 2 validation tests were silently not executing (fields only in outcomes_data, validator looked in students_data)

### Removed
- Survivor resilience + pressure dampening carry-over (Approach C) reverted after architect review found theoretical grounding violations

## [0.4.1] - 2026-03-31

### Added
- 49 new tests boosting coverage from 95% to 100% (226 tests across 19 files)
- Default Calibration Targets table in README
- CalibrationMap added to architecture diagram

### Changed
- `CALIBRATION_DATA` re-measured post-v0.4.0 (N=500, 5 seeds) to account for RNG sequence shift from withdrawal feature

### Fixed
- `TypeError` in `summary_statistics()` when sorting mixed str/int keys in dropout phase distribution

## [0.4.0] - 2026-03-31

### Added
- Configurable dropout targeting: `target_dropout_range=(0.40, 0.55)` with automatic dropout_base_rate estimation via piecewise linear interpolation
- `CalibrationMap` with 11 empirical data points
- Range-based validation (replaces z-test when target range is set)
- Per-semester interim reports (on_track / below_target / above_target)
- CLI flag `--target-dropout 0.40 0.55`
- `SynthEdPipeline.from_profile()` classmethod
- UUIDv7 student IDs (RFC 9562): time-sortable, collision-free
- Dual ID system: `id` (UUIDv7) and `display_id` (S-0001 sequential)
- Unavoidable withdrawal events: serious illness, family emergency, forced relocation, career change, military deployment, death, legal issues
- GPA computation: cumulative GPA (4.0 scale) from assignment and exam quality scores
- `dropout_base_rate` wired into simulation via `_dropout_risk_scale` (was dead code)

### Changed
- Student IDs changed from 8-character hex to 36-character UUIDv7
- `PersonaConfig.dropout_base_rate` minimum changed from 0.0 to 0.01
- New default: `PersonaConfig.unavoidable_withdrawal_rate = 0.003`
- `outcomes.csv` schema: new columns display_id, withdrawal_reason, final_gpa
- `students.csv` schema: new column display_id

## [0.3.0] - 2026-03-30

### Added
- Scale-adjusted validation: `_effective_alpha(n)` reduces significance for large populations
- CI/CD: Dependabot, CodeQL, Codecov, dynamic pytest badge, branch protection
- 106 tests across 15 test files (93% branch coverage)

### Fixed
- Network scaling for large groups (>40 students): O(n^2) to O(n*k)
- Degree cap: 20 peers per activity, 25 hard safety net
- Mean degree at N=10000 reduced from 145.3 to 15.4
- Performance at N=10000 improved from 103s to 26s

## [0.2.2] - 2026-03-30

### Added
- 5 configurable factory distributions via PersonaConfig: socioeconomic, prior_education, device, goal_orientation, learning_style
- Dynamic semester name auto-generated from current date
- Configurable LLM pricing with injectable `LLMClient(pricing={...})`

### Changed
- ~150 inline magic numbers extracted to class-level `_UPPERCASE` named constants across 10 theory modules and engine.py

### Fixed
- `setup.py`: `exec()` replaced with regex for version parsing
- Backstory assignment uses `dataclasses.replace()` for immutability

## [0.2.1] - 2026-03-30

### Added
- Dynamic pytest badge via Gist (schneegans/dynamic-badges-action)
- Contributing section, Legal Disclaimer, and Responsible Use sections in README

### Changed
- Centralized version: `__version__` in `synthed/__init__.py` as single source of truth
- Default config (`configs/default.json`) aligned with current ODL PersonaConfig defaults

### Fixed
- Immutability fix: `_enrich_with_llm` now uses `dataclasses.replace()` instead of direct mutation
- LLM enrichment: retry with exponential backoff and response validation
- README accuracy: test file count and test_persona count corrections

## [0.2.0] - 2026-03-30

### Added
- SDT dynamic motivation: motivation type evolves during simulation based on autonomy, competence, and relatedness
- Positive environmental events: financial aid disbursement, semester breaks, peer study groups
- CoI to Kember link: teaching presence and CoI composite influence perceived cost-benefit
- Network link decay: peer ties weaken by 0.02/week without reinforcement
- Academic exhaustion theory module (Gonzalez et al., 2025): cumulative exhaustion with recovery capacity degradation
- Multi-semester simulation with carry-over mechanics (engagement recovery, social decay, fresh start effect, exhaustion relief)
- Python logging replaces all print() statements
- Input validation on PersonaConfig and pipeline parameters
- LLM backstory export to students.csv
- Sensitivity analysis module for OAT parameter sweeps
- 4 benchmark profiles: developing country, western university, corporate training, mega university
- GitHub Actions CI/CD: tests across Python 3.10/3.11/3.12, ruff lint, pipeline smoke tests

### Changed
- Engine refactored from 725 to 427 lines: 11 theory modules extracted to `simulation/theories/`

## [0.1.1] - 2026-03-30

### Added
- CI/CD pipeline (GitHub Actions: tests, lint, smoke tests)
- Test Suite documentation section (46 tests across 9 files)
- Legal Disclaimer and Responsible Use sections
- Contributors section
- Status badges (CI, license, Python, tests, code style, active development)

### Fixed
- Validation example output aligned with current results
- README section order reorganized for readability

## [0.1.0] - 2026-03-30

### Added
- 11 theory modules: Tinto, Bean & Metzner, Kember, Moore (Transactional Distance), Deci & Ryan (SDT), Garrison (CoI), Rovai, Baulke (6-phase dropout), Epstein & Axtell (ABSS), Gonzalez (exhaustion), positive environmental events
- Multi-semester simulation with carry-over mechanics
- Peer social network: emergent link formation, engagement contagion, dropout cascades, link decay
- 17+ validation tests across all theoretical frameworks
- Sensitivity analysis: OAT parameter sweeps for dropout predictors
- 4 benchmark profiles: developing country, western university, corporate training, mega university
- CSV data export pipeline
