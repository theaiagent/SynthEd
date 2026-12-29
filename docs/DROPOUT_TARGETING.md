# Dropout targeting and multi-semester interpretation

**The curves and independent-seed checks below predate the
[transactional distance correction](THEORY.md#scale-of-transactional-distance).**
The lookup values are unchanged. Targeted runs can now exceed the requested
range. [#142](https://github.com/theaiagent/SynthEd/issues/142) tracks
remeasurement of the curves and the independent checks.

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
Its [training](https://github.com/theaiagent/SynthEd/blob/f8d5383/docs/measurements/dropout-horizons.json)
and [independent checks](https://github.com/theaiagent/SynthEd/blob/f8d5383/docs/measurements/dropout-targeting-holdout.json)
remain available at the earlier revision. That historical table was trained
before the prevalence draws changed. Disabling enrollment restores the
permanent-withdrawal rules but cannot recreate those cohorts. Use the
original revision for exact replay.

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
For example, the lowest two four-term means are 63.08% and 63.32%.
A midpoint of 63.20% lies between them.

The individual risk is also capped at 0.90, so the parameter saturates at the upper end.
In default populations of 5,000 students (seeds 42, 7 and 123) the cap binds for nobody up
to a base rate of 0.61, for 1.5%, 1.4% and 1.2% of the students at 0.70, for 49% at 0.90
at each seed and for 76%, 78% and 76% at 1.00. One-semester dropout with 500 students at
the same seeds was 39.2%, 39.6% and 41.4% (mean 40.1%) at 0.90, and 40.4%, 43.2% and 41.4%
(mean 41.7%) at 1.00, the largest value `PersonaConfig` accepts. These figures were
measured at revision `f433d50` and predate the active-shock rule.
The current measured grid ends at 0.95.

Interpolation connects adjacent **base-rate** measurements. The current
curves have no downward steps. At one semester, base rates 0.90 and
0.95 both give 32.04%. For an exact match at this level, the mapper exposes both
candidates with `mapping_status=multiple_matches` and selects the lower rate. For a flat segment, its reported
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

The [measurement protocol](measurements/README.md) records both commands,
source fingerprints, counts and validation scope. The training sample has
75 simulation runs. Different base rates share seeds, and each four-term
run supplies four dependent observations. The 300 rows do not represent
independent cohorts.
The table below gives the mean percentage currently outside enrollment
for five cohorts of 500 at each base rate, seeds 42–46. Each seed has the
same weight. No smoothing or monotonicity adjustment was applied.

| Base rate | 14 weeks | 28 weeks | 42 weeks | 56 weeks |
|---:|---:|---:|---:|---:|
| 0.01 | 1.56% | 49.52% | 58.60% | 63.08% |
| 0.025 | 2.24% | 49.64% | 58.76% | 63.32% |
| 0.05 | 4.04% | 50.20% | 59.20% | 64.40% |
| 0.075 | 6.20% | 50.72% | 59.88% | 65.08% |
| 0.1 | 7.96% | 51.32% | 60.36% | 66.20% |
| 0.2 | 14.04% | 53.32% | 62.44% | 68.44% |
| 0.3 | 19.40% | 54.68% | 64.52% | 69.52% |
| 0.4 | 23.24% | 56.08% | 65.96% | 71.80% |
| 0.46 | 25.04% | 56.40% | 66.28% | 72.64% |
| 0.5 | 25.80% | 56.92% | 66.48% | 73.00% |
| 0.6 | 27.72% | 57.72% | 67.48% | 73.88% |
| 0.7 | 29.36% | 58.84% | 67.88% | 74.08% |
| 0.8 | 31.04% | 59.44% | 68.28% | 74.88% |
| 0.9 | 32.04% | 60.08% | 68.96% | 75.36% |
| 0.95 | 32.04% | 60.20% | 69.16% | 75.44% |

### Targeting on independent seeds

Every [holdout](measurements/dropout-targeting-holdout.json) used N=500
and a 30–45% request. Each of the following fifteen observations is shown
as a percentage of the original cohort.

| Terms | Selected base rate | 142 | 143 | 144 | 145 | 146 | Mean | Min–max | In range |
|---:|---:|---:|---:|---:|---:|---:|---:|:---|---:|
| 1 | 0.90 | 26.4 | 36.2 | 31.2 | 30.6 | 30.2 | 30.92 | 26.4–36.2 | 4/5 |
| 2 | 0.01 | 44.4 | 53.8 | 49.0 | 49.4 | 44.8 | 48.28 | 44.4–53.8 | 2/5 |
| 4 | 0.01 | 60.4 | 66.4 | 61.2 | 61.6 | 62.6 | 62.44 | 60.4–66.4 | 0/5 |

All fifteen lookups clamped. The requested midpoint of 37.5% exceeded
the one-term maximum of 32.04% and fell below the two- and four-term
minima of 49.52% and 63.08%. The one-term maximum occurs twice. The
mapper selected 0.90, the lower base rate, instead of the previous 0.95.
The other two horizons still use 0.01. Nine of the fifteen independent
runs missed the range, compared with eleven on [the previous curve](https://github.com/theaiagent/SynthEd/blob/8177d9a/docs/DROPOUT_TARGETING.md#targeting-on-independent-seeds).
These measurements do not support a
claim that the requested range can be reached reliably. The seeds and
the range were fixed before the experiment.

## Current and cumulative departures

The [diagnostic runs](measurements/enrollment-diagnostics.json) use the
default 0.46 setting. Conditional withdrawal divides withdrawals during
a term by that term's entrants. Missed registrations are excluded from
both. The table reports means of the five seed-level quantities.

| Term | Entrants | Returns | Conditional withdrawal | Current dropout | Ever left |
|---:|---:|---:|---:|---:|---:|
| 1 | 500.0 | 0.0 | 25.04% | 25.04% | 25.04% |
| 2 | 256.6 | 0.0 | 15.03% | 56.40% | 56.40% |
| 3 | 206.8 | 42.2 | 18.53% | 66.28% | 70.04% |
| 4 | 174.0 | 44.0 | 21.43% | 72.64% | 76.72% |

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

Every run assessed 22 of 24 checks. Two backstory checks were
unassessed. At the four-term training endpoint all 75 runs failed the
unchanged dropout reference and 33 failed the phase prevalence check.
The motivation comparison failed 19 times. Gender, age, employment
and the goal commitment–engagement correlation each failed 15 times.
Reusing each seed across the grid repeats the same initial population.
The single-term reference does not establish a suitable four-term
benchmark. The independent runs used the requested interval for
dropout and failed it nine times. Early attrition failed on all five
one-term runs. Employment failed six times, the motivation comparison
four times and the goal commitment–engagement correlation once.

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
