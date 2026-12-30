# Dropout targeting and multi-semester interpretation

**With enrollment enabled, the 30–45% request clamps at all three
tested horizons.** The one-term curve ends at 37.12%, just below the
37.5% midpoint. The upper grid point (0.95) still produced five results
in range on independent seeds. The two- and four-term minima are **61.64%
and 62.28%**. All ten longer runs exceeded 45%.

Both lookups use the [shared weekly decline](THEORY.md#shared-engagement-decline).
The [previous grids](https://github.com/theaiagent/SynthEd/blob/958e65f/docs/DROPOUT_TARGETING.md#reproducible-measurements)
restarted the deduction every term. All first-term points are unchanged.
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
For example, a one-term enrollment midpoint of 2% lies strictly
between the first two measured means of 1.68% and 2.20%.

The individual risk is also capped at 0.90, so the parameter saturates at the upper end.
In default populations of 5,000 students (seeds 42, 7 and 123) the cap binds for nobody up
to a base rate of 0.61, for 1.5%, 1.4% and 1.2% of the students at 0.70, for 49% at 0.90
at each seed and for 76%, 78% and 76% at 1.00. One-semester dropout with 500 students at
the same seeds was 39.2%, 39.6% and 41.4% (mean 40.1%) at 0.90, and 40.4%, 43.2% and 41.4%
(mean 41.7%) at 1.00, the largest value `PersonaConfig` accepts. These figures were
measured at revision `f433d50` and predate the active-shock rule.
The current measured grid ends at 0.95.

Interpolation connects adjacent **base-rate** measurements. The enrollment
curve has two small downward steps. From 0.70 to 0.80 the two-term
mean falls from 64.88% to 64.84%. From 0.80 to 0.90 the four-term mean
falls from 68.68% to 68.52%. Both reversals remain in the lookup.
For example, a two-term midpoint of 64.84% matches a base rate near
0.69167 by interpolation and the observed point at 0.80. The mapper
reports both candidates with `mapping_status=multiple_matches` and selects
the lower rate. Outside the measured mean range,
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
| 0.01 | 1.68% | 61.64% | 64.04% | 62.28% |
| 0.025 | 2.20% | 61.68% | 64.12% | 62.40% |
| 0.05 | 4.36% | 61.84% | 64.52% | 62.64% |
| 0.075 | 6.52% | 62.08% | 64.72% | 62.84% |
| 0.1 | 8.56% | 62.20% | 64.88% | 62.96% |
| 0.2 | 14.92% | 63.00% | 65.76% | 64.16% |
| 0.3 | 20.68% | 63.24% | 66.12% | 65.36% |
| 0.4 | 25.28% | 63.64% | 66.44% | 65.88% |
| 0.46 | 27.28% | 63.84% | 66.64% | 66.32% |
| 0.5 | 28.48% | 63.96% | 66.84% | 66.84% |
| 0.6 | 31.08% | 64.40% | 67.00% | 67.64% |
| 0.7 | 33.44% | 64.88% | 67.28% | 67.76% |
| 0.8 | 36.04% | 64.84% | 67.76% | 68.68% |
| 0.9 | 37.08% | 65.16% | 68.24% | 68.52% |
| 0.95 | 37.12% | 65.20% | 68.32% | 68.56% |

### Cumulative permanent withdrawals

For `model_enrollment=False`, an exit counts from the term it occurs
through the end of the run. Students cannot return in this mode.

| Base rate | 14 weeks | 28 weeks | 42 weeks | 56 weeks |
|---:|---:|---:|---:|---:|
| 0.01 | 2.12% | 5.88% | 12.44% | 17.76% |
| 0.025 | 2.68% | 7.56% | 15.08% | 21.52% |
| 0.05 | 5.44% | 14.76% | 24.60% | 33.12% |
| 0.075 | 8.04% | 20.84% | 32.76% | 41.84% |
| 0.1 | 10.52% | 24.72% | 37.56% | 46.92% |
| 0.2 | 18.12% | 37.28% | 50.88% | 58.48% |
| 0.3 | 24.88% | 44.72% | 56.80% | 63.60% |
| 0.4 | 30.08% | 48.96% | 59.92% | 65.68% |
| 0.46 | 32.28% | 51.44% | 61.16% | 66.20% |
| 0.5 | 33.76% | 52.44% | 61.92% | 67.48% |
| 0.6 | 36.68% | 54.88% | 64.08% | 69.12% |
| 0.7 | 39.20% | 57.32% | 65.40% | 69.48% |
| 0.8 | 41.72% | 58.88% | 66.56% | 70.48% |
| 0.9 | 43.00% | 60.12% | 67.52% | 70.64% |
| 0.95 | 43.08% | 60.48% | 67.96% | 71.04% |

### Targeting on independent seeds

Each run used N=500 and a 30–45% request. Each seed column shows a
percentage of the original cohort. The lookup uses the unrounded base
rate. The tables display up to six decimal places.

**[Enrollment enabled](measurements/dropout-targeting-holdout.json)**

| Terms | Selected base rate | 142 | 143 | 144 | 145 | 146 | Mean | Min–max | In range |
|---:|---:|---:|---:|---:|---:|---:|---:|:---|---:|
| 1 | 0.95 | 32.8 | 43.0 | 37.8 | 38.6 | 37.8 | 38.00 | 32.8–43.0 | 5/5 |
| 2 | 0.01 | 59.2 | 68.0 | 61.0 | 61.2 | 62.2 | 62.32 | 59.2–68.0 | 0/5 |
| 4 | 0.01 | 62.0 | 68.4 | 62.0 | 62.0 | 61.6 | 63.20 | 61.6–68.4 | 0/5 |

For one term the 37.5% midpoint exceeds the last measured mean by 0.38
percentage points. The mapper selects 0.95 with `clamped=true` and
`confidence=low`. This describes coverage of the midpoint even when all
five observations meet the requested interval. At two and four terms the
entire interval falls below the lowest measured mean, so the mapper selects
0.01 in both cases.

**[Permanent withdrawals](measurements/legacy/dropout-targeting-holdout.json)**

| Terms | Selected base rate | 142 | 143 | 144 | 145 | 146 | Mean | Min–max | In range |
|---:|---:|---:|---:|---:|---:|---:|---:|:---|---:|
| 1 | 0.63254 | 35.4 | 45.0 | 38.0 | 37.8 | 37.8 | 38.80 | 35.4–45.0 | 5/5 |
| 2 | 0.202957 | 35.0 | 39.6 | 35.4 | 39.4 | 37.0 | 37.28 | 35.0–39.6 | 5/5 |
| 4 | 0.062557 | 37.0 | 40.6 | 34.6 | 38.6 | 38.0 | 37.76 | 34.6–40.6 | 5/5 |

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
| 1 | 500.0 | 0.0 | 27.28% | 27.28% | 27.28% |
| 2 | 193.0 | 0.0 | 6.35% | 63.84% | 63.84% |
| 3 | 180.6 | 38.2 | 7.66% | 66.64% | 72.40% |
| 4 | 181.0 | 44.6 | 7.00% | 66.32% | 75.48% |

For every measured base rate up to and including 0.46, mean current
dropout falls between terms three and four. Returning students can
outnumber new departures. At 0.46 the share outside enrollment falls
from 66.64% to 66.32% even as the share that ever left rises from
72.40% to 75.48%. Permanent withdrawals can only accumulate.

The [paired default comparison](measurements/README.md#shared-engagement-decline)
uses different seeds and cohort sizes from this training design.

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
to 31.2%. Correcting the distance scale raised it to 41.3%. The
missed-work rules then reduced it to 34.7% on `958e65f`. The one-term
benchmark still gives 34.7% with the shared decline.

The [long-horizon diagnosis](LONG_HORIZON_DIAGNOSIS.md) retains the eight-scenario
pre-fix analysis, records the workload and Kember corrections' before/after
comparisons, and specifies the remaining mechanism audit and empirical
calibration steps.

## What the validation counts mean

Each run recorded 24 checks. Only the two backstory checks were unassessed.
The table counts failures among 75 training and 15 independent runs per
model. Checks with no failures across the four columns are omitted.
Training compared the four-term result with the unchanged single-term
reference. This cannot establish a suitable four-term benchmark.
The independent runs checked dropout against the requested interval.

| Check | Enrollment training | Enrollment independent | Permanent training | Permanent independent |
|---|---:|---:|---:|---:|
| Dropout rate | 75 | 10 | 60 | 0 |
| Phase distribution | 16 | 0 | 50 | 0 |
| Early attrition | 0 | 5 | 3 | 5 |
| Gender distribution | 15 | 0 | 15 | 0 |
| Age distribution | 15 | 0 | 15 | 0 |
| Employment rate | 15 | 6 | 15 | 6 |
| Goal commitment and engagement | 0 | 0 | 1 | 0 |
| Intrinsic motivation vs. amotivation | 16 | 1 | 15 | 2 |

The [paired comparison](measurements/README.md#shared-engagement-decline)
reports the four-term correlations. Of the 16 enrollment training
failures for motivation, 15 were on seed 45 and one was on seed 46.
The permanent-withdrawal model had 15 such failures, all on seed 45.
These grids reuse five cohorts across 15 base rates.

In the independent runs, seed 146 failed the motivation check after
one term in both models, as before. It also failed after two terms
in the permanent-withdrawal model, up from zero failures at that
horizon on `958e65f`.

Ablations in `scripts/diagnose_dropout_horizons.py` now separate the
two contributions. `without:TintoIntegration` suppresses the integration
contribution alone. `without:SharedEngagementDecline` suppresses the common
deduction. The [historical diagnosis](LONG_HORIZON_DIAGNOSIS.md) used
the combined contribution.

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
