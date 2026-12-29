# Dropout targeting and multi-semester interpretation

**With enrollment enabled, the measured two- and four-term curves cannot
reach 30–45%.** Their lowest means rose from 49.52% and 63.08% on the
[previous grid](https://github.com/theaiagent/SynthEd/blob/a7782b6/docs/DROPOUT_TARGETING.md#reproducible-measurements)
to 68.92% and 82.60% after the
[transactional distance correction](THEORY.md#scale-of-transactional-distance).
Both enrollment and permanent withdrawal curves have been remeasured.
[#142](https://github.com/theaiagent/SynthEd/issues/142) remains open for
another measurement after #253 and #255.

## What the calibration estimates

The curves below use the [active environmental shock rule](#effect-of-the-active-shock-rule)
for the phase 4 decision, along with [aligned population draws](RATE_CHANGES.md),
the current semester break settings,
[student-week streams and synchronous peer update](RANDOM_STREAMS.md) and
[age-conditioned education model](THEORY.md#population-model).
New runs count everyone outside enrollment at the end of the requested
horizon. The denominator is the original cohort. Students who have returned
and remain enrolled are counted as enrolled. A decision in the final week
can be pending, with grades, until the following registration. A student
can leave again during the term of return. The separate ever-left fraction
tracks cumulative experience of departure.

The mapper estimates a `dropout_base_rate` for this simulated outcome.
Choosing an empirical target and comparable observation window remains
open in [#260](https://github.com/theaiagent/SynthEd/issues/260).
Existing JSON files without the enrollment switch and explicit
`model_enrollment=False` use the legacy permanent-withdrawal table.
Its [training](measurements/legacy/dropout-horizons.json) and
[independent checks](measurements/legacy/dropout-targeting-holdout.json)
use the same current model settings with enrollment disabled. To replay
the earlier permanent-withdrawal study, use the [training data](https://github.com/theaiagent/SynthEd/blob/f8d5383/docs/measurements/dropout-horizons.json)
and [independent checks](https://github.com/theaiagent/SynthEd/blob/f8d5383/docs/measurements/dropout-targeting-holdout.json)
at `f8d5383`. That version used earlier population draws and distance rules.

This mapper is separate from the NSGA-II parameter search described in
[Calibration Methodology](CALIBRATION_METHODOLOGY.md). It uses the midpoint of
the requested range to estimate one base rate before generating the cohort.
It replaces the persona configuration's base rate and the validator's dropout
reference/range; it does not change theory coefficients or individual outcomes
to force the requested result. A run outside the range emits a warning and
reports `target_achieved=false`; there is no automatic retry, seed selection,
or adjustment between semesters.

The pipeline log displays the mean `base_dropout_risk` as a percentage.
This index keeps its entry value across semesters. It scales the weekly
phase 4 → 5 decision when triggers fire. It does not predict the fraction
of the cohort that will leave. Earlier transitions use other inputs.
For example, phase 3 → 4 requires both engagement below its threshold and
`perceived_cost_benefit` below 0.40, an assumed threshold. Financial stress contributes
to the index and lowers the initial cost-benefit value, which can then
change with weekly experience. Scaling the index leaves these gates intact.

Interim reports place current dropout against the end-of-run range.
The field `final_range_position` can be `below`, `within` or `above`.
Returns can reduce the rate in later terms. Only the final value
determines whether the requested range was met.

The default data contain 15 base-rate measurements per horizon, covering 1–4
semesters of 14 weeks. Each point averages five N=500 cohorts, seeds 42–46.
Base rates 0.01, 0.025, 0.05 and 0.075 extend the previous grid into the valid
lower region of `PersonaConfig`. The 0.01 limit comes from that model's input
domain. Seed and grid selections are experimental choices, not theoretical
coefficients. The individual risk floor remains 0.02, so lowering the base rate
does not make every target attainable.

With the default population, every persona is on that floor for base rates below
about 0.014 (the exact value depends on the cohort), so the parameter has no effect
there. The map still interpolates linearly between the measured points 0.010 and
0.025. When a unique interpolation falls strictly inside this interval, the map
reports `mapping_status=risk_floor_interpolation`, `confidence=low` and
`clamped=false`. Exact measurements keep their usual status. This flag uses the
grid interval because there is no single cutoff for every cohort. Actual dropout
can fall below the requested midpoint.
For example, the first two four-term enrollment means are 82.60% and
82.64%. A midpoint of 82.62% lies between them.

The individual risk is also capped at 0.90, so the parameter saturates at the upper end.
In default populations of 5,000 students (seeds 42, 7 and 123) the cap binds for nobody up
to a base rate of 0.61, for 1.5%, 1.4% and 1.2% of the students at 0.70, for 49% at 0.90
at each seed and for 76%, 78% and 76% at 1.00. One-semester dropout with 500 students at
the same seeds was 39.2%, 39.6% and 41.4% (mean 40.1%) at 0.90, and 40.4%, 43.2% and 41.4%
(mean 41.7%) at 1.00, the largest value `PersonaConfig` accepts. These figures were
measured at revision `f433d50` and predate the active-shock rule.
The current measured grid ends at 0.95.

Interpolation connects adjacent **base-rate** measurements. The current
curves have no downward steps. At one semester, the enrollment means for
base rates 0.90 and 0.95 are now 46.16% and 46.28%. At three semesters,
0.46 and 0.50 both give 85.96%. For an exact match at this level, the
mapper exposes both candidates with `mapping_status=multiple_matches`
and selects the lower rate. For a flat segment, its reported
endpoints represent an interval of matching parameters. Outside the measured mean range,
the nearest observed mean is used with `clamped=true`. No horizon borrows another
horizon's curve. Custom configurations and population sizes other than the measured
N=500 are flagged as transfer estimates with low coverage confidence.

The retained `confidence` field is a compatibility label for mapping coverage.
It is not a confidence interval or a probability of target attainment. Consult
actual results, seed variation, and `target_achieved`.

### Invocation and configuration boundaries

For a one-semester CLI run:

```bash
python run_pipeline.py --n 500 --seed 142 --target-dropout 0.30 0.45
```

`PipelineConfig` requires `0 < lower < upper < 1`. For a multi-semester
CLI run, set `simulation.n_semesters` in the file passed to `--config`
and set `simulation.model_enrollment` to `true` for the current curve.
Supply the range with `--target-dropout`. There is no separate
semester-count flag. The Python API also supports a four-semester target.

```python
from synthed.pipeline import SynthEdPipeline
from synthed.pipeline_config import PipelineConfig

config = PipelineConfig(
    seed=142, n_semesters=4, target_dropout_range=(0.30, 0.45),
    output_dir="output/targeted-four-terms",
)
report = SynthEdPipeline(config=config).run(n_students=500)
```

`run_pipeline.py --config` reads its legacy `persona_config`,
`reference_statistics`, selected `simulation` settings and a top-level
`carry_over_config` object. Omitting that object or setting it to `null`
keeps the default semester break rules. The CLI does not load an arbitrary
`PipelineConfig.to_dict()` export. Use `PipelineConfig.from_dict()` through the Python
API for the full configuration schema, with the event-week key and carry-over
normalization shown in the [JSON loading example](GUIDE.md#pipelineconfig-recommended).

An unmeasured semester count raises `ValueError`; the pipeline does not fall
back to a neighboring curve. The standalone `CalibrationMap` accepts custom
points, but the pipeline currently constructs the built-in map internally and
has no public map-injection argument. A different term length still selects
by semester count and is flagged as a configuration transfer, not a newly
measured horizon.

`SynthEdPipeline.from_profile("default")` enables targeting using that
profile's 20–45% range. `BenchmarkGenerator.generate()` (also used by
`run_pipeline.py --benchmark`) follows a different path: it checks the observed
rate against the profile range after an untargeted run. Both entry points apply
the profile's persona, environment, reference, institutional and grading
settings; `BenchmarkGenerator` also uses the profile's seed and population size.
Because only one of them uses targeting, do not treat them as equivalent
calibration reproductions.

## Reproducible measurements

The [measurement protocol](measurements/README.md) records the commands,
source fingerprints, counts and validation scope. Each model uses 75
training runs. Different base rates share seeds, and each four-term run
supplies four dependent observations. At each base rate the tables show
the mean percentage of the initial cohort across five equally weighted
seeds (42–46), with 500 students per seed. All 60 measurements per model
enter the lookup without smoothing, exclusions or monotonicity adjustments.

### Current non-enrollment

| Base rate | 14 weeks | 28 weeks | 42 weeks | 56 weeks |
|---:|---:|---:|---:|---:|
| 0.01 | 2.44% | 68.92% | 80.32% | 82.60% |
| 0.025 | 3.16% | 68.96% | 80.52% | 82.64% |
| 0.05 | 6.16% | 69.36% | 81.04% | 83.16% |
| 0.075 | 9.36% | 69.76% | 81.56% | 83.72% |
| 0.1 | 11.96% | 70.32% | 82.04% | 84.32% |
| 0.2 | 20.56% | 71.96% | 83.48% | 85.88% |
| 0.3 | 27.52% | 73.32% | 84.84% | 86.88% |
| 0.4 | 33.12% | 74.88% | 85.56% | 87.88% |
| 0.46 | 35.52% | 75.56% | 85.96% | 88.16% |
| 0.5 | 36.76% | 75.80% | 85.96% | 88.64% |
| 0.6 | 40.00% | 76.84% | 86.52% | 89.08% |
| 0.7 | 42.52% | 77.76% | 87.12% | 89.80% |
| 0.8 | 44.96% | 78.40% | 87.76% | 90.00% |
| 0.9 | 46.16% | 78.88% | 87.92% | 90.28% |
| 0.95 | 46.28% | 79.44% | 87.96% | 90.36% |

### Cumulative permanent withdrawals

For `model_enrollment=False`, an exit counts from the term it occurs
through the end of the run. Students cannot return in this mode.

| Base rate | 14 weeks | 28 weeks | 42 weeks | 56 weeks |
|---:|---:|---:|---:|---:|
| 0.01 | 2.84% | 11.00% | 21.28% | 30.52% |
| 0.025 | 3.72% | 14.32% | 26.36% | 37.04% |
| 0.05 | 7.28% | 24.12% | 41.28% | 55.56% |
| 0.075 | 10.96% | 31.88% | 51.36% | 65.16% |
| 0.1 | 13.92% | 38.84% | 58.68% | 72.00% |
| 0.2 | 23.48% | 55.32% | 74.84% | 84.44% |
| 0.3 | 31.12% | 63.44% | 81.32% | 88.08% |
| 0.4 | 37.12% | 68.84% | 83.88% | 89.84% |
| 0.46 | 39.64% | 71.40% | 85.28% | 90.32% |
| 0.5 | 40.96% | 72.36% | 86.00% | 90.72% |
| 0.6 | 44.48% | 74.84% | 87.04% | 91.28% |
| 0.7 | 47.16% | 76.84% | 88.00% | 91.68% |
| 0.8 | 49.48% | 78.44% | 88.72% | 91.96% |
| 0.9 | 50.96% | 79.28% | 89.16% | 92.04% |
| 0.95 | 51.04% | 79.92% | 89.36% | 92.12% |

### Targeting on independent seeds

Each run used N=500 and a 30–45% request. Each seed column shows a
percentage of the original cohort. The lookup uses the unrounded base
rate. The tables display up to six decimal places.

**[Enrollment enabled](measurements/dropout-targeting-holdout.json)**

| Terms | Selected base rate | 142 | 143 | 144 | 145 | 146 | Mean | Min–max | In range |
|---:|---:|---:|---:|---:|---:|---:|---:|:---|---:|
| 1 | 0.52284 | 33.4 | 43.2 | 34.8 | 38.8 | 36.4 | 37.32 | 33.4–43.2 | 5/5 |
| 2 | 0.01 | 66.8 | 72.6 | 67.4 | 68.4 | 70.2 | 69.08 | 66.8–72.6 | 0/5 |
| 4 | 0.01 | 77.4 | 85.8 | 83.2 | 83.4 | 81.6 | 82.28 | 77.4–85.8 | 0/5 |

The 37.5% midpoint lies inside the one-term grid. At two and four terms
even the upper end of the request falls below the minimum mean. The
mapper clamps to 0.01 and all ten longer runs exceed 45%.

**[Permanent withdrawals](measurements/legacy/dropout-targeting-holdout.json)**

| Terms | Selected base rate | 142 | 143 | 144 | 145 | 146 | Mean | Min–max | In range |
|---:|---:|---:|---:|---:|---:|---:|---:|:---|---:|
| 1 | 0.409048 | 32.8 | 42.2 | 36.4 | 34.8 | 34.4 | 36.12 | 32.8–42.2 | 5/5 |
| 2 | 0.095187 | 33.2 | 36.8 | 33.8 | 37.8 | 37.8 | 35.88 | 33.2–37.8 | 5/5 |
| 4 | 0.025621 | 34.6 | 36.8 | 31.6 | 34.8 | 39.8 | 35.52 | 31.6–39.8 | 5/5 |

All three lookups interpolated the midpoint. All 15 runs were within
range. Five independent seeds per horizon give limited information about
future runs. The two models count different events and use different
base rates for the same requested interval.

## Current and cumulative departures

These [enrollment training runs](measurements/dropout-horizons.json)
use the default base rate of 0.46. Conditional withdrawal divides withdrawals during
a term by that term's entrants. Missed registrations are excluded from
both. The table reports means of the five seed-level quantities.

| Term | Entrants | Returns | Conditional withdrawal | Current dropout | Ever left |
|---:|---:|---:|---:|---:|---:|
| 1 | 500.0 | 0.0 | 35.52% | 35.52% | 35.52% |
| 2 | 159.6 | 0.0 | 23.42% | 75.56% | 75.56% |
| 3 | 101.2 | 35.0 | 30.83% | 85.96% | 89.08% |
| 4 | 85.8 | 38.6 | 31.09% | 88.16% | 92.12% |

A high second-term current dropout rate can coexist with a lower
conditional rate because many students do not register. Conditional
withdrawal rises after term two in this design. The [paired default
comparison](measurements/README.md#paired-defaults) uses different
seeds and cohort sizes from this training design.

## Effect of the active shock rule

This historical comparison predates the enrollment default and uses
the permanent-withdrawal definition.

Previously, financial stress above 0.70 counted in every eligible phase 4
decision. Now a temporary shock counts once each active week, including the
arrival and final active week. A one-week shock counts only on arrival.
The three triggers for exhaustion, low perceived cost-benefit and low
perceived mastery still operate. The separate phase 2 severity threshold
is unchanged. See [the model assumptions](THEORY.md).

The following comparison holds the model settings fixed and uses no targeting.
Each run begins with 1,000 students and covers four 14-week semesters.
Values are percentages **before → after** the change. The four term columns
use that term's entrants and the final column uses the original cohort.
The mean weights the three seeds equally.

| Seed | Term 1 | Term 2 | Term 3 | Term 4 | Cumulative |
|---|---|---|---|---|---|
| 42 | 29.20 → 25.90 | 36.02 → 35.36 | 27.59 → 29.23 | 22.56 → 25.37 | 74.60 → 74.70 |
| 7 | 31.10 → 26.20 | 37.45 → 38.62 | 29.23 → 30.02 | 22.62 → 25.55 | 76.40 → 76.40 |
| 123 | 33.60 → 27.20 | 34.04 → 36.68 | 30.59 → 31.89 | 27.63 → 28.98 | 78.00 → 77.70 |
| Mean | 31.30 → 26.43 | 35.83 → 36.88 | 29.14 → 30.38 | 24.27 → 26.63 | 76.33 → 76.27 |

Mean first-term dropout fell by 4.87 percentage points. Later exits offset
most of the decrease. The rise from term 1 to term 2 grew from 4.53 to 10.45
points. The model shifts the timing of exits. These measurements do not
establish that the new timing is more realistic.

The separate, untargeted default benchmark uses seed 3, 1,000 students
and its own profile. Dropout fell from 34.9% to 30.1%, within the
unchanged 20–45% range. Enabling enrollment later moved the result to
26.5%. The [new population draws](RATE_CHANGES.md#benchmark) moved it
to 31.2%. Correcting the distance scale then raised it to 41.3%, still
within the same range.

The [long-horizon diagnosis](LONG_HORIZON_DIAGNOSIS.md) retains the eight-scenario
pre-fix analysis, records the workload and Kember corrections' before/after
comparisons, and specifies the remaining mechanism audit and empirical
calibration steps.

## What the validation counts mean

Each run recorded all 24 checks. The two backstory checks were unassessed.
In each model, 19 of the 75 training runs also had a constant input for
the network degree–engagement correlation. Those runs assessed 21 checks.
The remaining 56 and all independent runs assessed 22.

The table counts failures per check. Training used the unchanged single-term
reference at the four-term endpoint. That comparison cannot establish a
suitable four-term benchmark. The independent runs used the requested
interval for dropout. A pass on that check measures target attainment.
Repeated seeds across the grid reuse the same starting population.

| Check | Enrollment training | Enrollment independent | Permanent training | Permanent independent |
|---|---:|---:|---:|---:|
| Dropout rate | 75 | 10 | 65 | 0 |
| Phase distribution | 40 | 0 | 65 | 0 |
| Early attrition | 0 | 5 | 1 | 6 |
| Gender distribution | 15 | 0 | 15 | 0 |
| Age distribution | 15 | 0 | 15 | 0 |
| Employment rate | 15 | 6 | 15 | 6 |
| Intrinsic motivation vs. amotivation | 7 | 0 | 5 | 0 |
| Community of Inquiry and engagement | 46 | 3 | 37 | 0 |
| Conscientiousness and dropout | 30 | 4 | 20 | 0 |
| GPA and dropout | 21 | 1 | 9 | 0 |
| Network degree and engagement | 6 | 1 | 12 | 4 |
| Financial stress and dropout | 0 | 0 | 1 | 0 |

A behavioral exit can first occur in week 5. Unavoidable withdrawal
can occur from week 1. A returning student restarts at phase 0. Early
attrition uses the midpoint of the entire run among current departures
with observed withdrawal weeks. A missed registration has no invented
withdrawal week. A passing four-term timing check says little about
the first seven weeks. See the [scope of each check](GUIDE.md#enrollment-history).

The revised checks use the configured whole-year age distribution and a
separate pre-enrolment GPA reference. Historical validation totals retain their
original meaning. See [Validation Suite](THEORY.md#-validation-suite).
Read individual results and their assumptions; a lower count across
horizons does not by itself demonstrate lower empirical validity.

The standard correlations use Pearson r for continuous outcomes and
point-biserial r for dropout. They need more than ten usable observations and
pass when the coefficient has the expected sign and its one-sided test is
significant at the validator's level. Nine standard correlation rows give an
expected direction as a
modeling assumption and leave the numeric reference empty. The engagement–GPA check
compares each learner's mean engagement over observed weeks with their
transcript GPA (rounded to two decimals in validation data); no post-dropout
weeks are imputed. Undefined coefficients must remain visible rather than being
interpreted as zero or as evidence of preserved correlations. Full comparison
artifacts in [Long-horizon diagnosis](LONG_HORIZON_DIAGNOSIS.md) serialize
non-finite validation fields as `null` and identify them explicitly; the regular
pipeline report is not subject to that additional serialization step.
