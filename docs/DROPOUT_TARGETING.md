# Dropout targeting and multi-semester interpretation

## What the calibration estimates

The curves below use the [active environmental shock rule](#effect-of-the-active-shock-rule)
for the phase 4 decision, along with the current semester break settings,
[student-week streams and synchronous peer update](RANDOM_STREAMS.md) and
[age-conditioned education model](THEORY.md#population-model).
The same target can now select a different base rate. For example, the one-term
target of 30–45% previously selected 0.597656. The new lookup selects 0.95,
the upper end of its measured grid. The requested midpoint of 37.5% exceeds
the highest measured one-term mean of 36.16%. These measurements describe
the simulator. Choosing an empirical target remains open in
[#142](https://github.com/theaiagent/SynthEd/issues/142) and
[#260](https://github.com/theaiagent/SynthEd/issues/260).

`target_dropout_range` describes cumulative dropout at the end of the configured
run. The mapper estimates a `dropout_base_rate` from simulator measurements for
that horizon. It does not estimate a real institution's dropout risk.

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

Interim reports place the cumulative dropout so far against the range for the end of
the run in `final_range_position`: `below`, `within` or `above`. The value is a
position, not a forecast. Cumulative dropout cannot fall, so before the last semester
`below` is what a run that will meet its target can still show, and `within` means
that the final range is already reached with semesters still to come. Only the last semester's value says
whether the target was met.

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
The lower two four-term points now give means of 21.16% and 26.24%.
For example, a four-term midpoint of 24% lies inside this interval.
A historical example at revision `aec5f04` mapped the 25–35% target to
0.0176. That mapping used an earlier curve.

The individual risk is also capped at 0.90, so the parameter saturates at the upper end.
In default populations of 5,000 students (seeds 42, 7 and 123) the cap binds for nobody up
to a base rate of 0.61, for 1.5%, 1.4% and 1.2% of the students at 0.70, for 49% at 0.90
at each seed and for 76%, 78% and 76% at 1.00. One-semester dropout with 500 students at
the same seeds was 39.2%, 39.6% and 41.4% (mean 40.1%) at 0.90, and 40.4%, 43.2% and 41.4%
(mean 41.7%) at 1.00, the largest value `PersonaConfig` accepts. These figures were
measured at revision `f433d50` and predate the active-shock rule.
The current measured grid ends at 0.95.

Interpolation connects adjacent **base-rate** measurements. The current
curves have no downward steps. At three semesters, both 0.90 and 0.95
give 72.48% dropout. For that target the report exposes both candidates
with `mapping_status=multiple_matches` and selects 0.90. For a flat segment, its reported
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
python run_pipeline.py --n 500 --seed 47 --target-dropout 0.30 0.45
```

`PipelineConfig` requires `0 < lower < upper < 1`. For a multi-semester
CLI run, set `simulation.n_semesters` in the file passed to `--config`
and supply the range with `--target-dropout`. There is no separate
semester-count flag. The Python API also supports a four-semester target.

```python
from synthed.pipeline import SynthEdPipeline
from synthed.pipeline_config import PipelineConfig

config = PipelineConfig(
    seed=47, n_semesters=4, target_dropout_range=(0.30, 0.45),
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

Run from an editable repository installation:

```bash
python -m scripts.measure_dropout_horizons --n-students 500 --seeds 42 43 44 45 46 --output output/dropout-horizons.json
```

The committed [raw measurements](measurements/dropout-horizons.json) contain all
75 runs, semester risk-set sizes, dropout counts, validation summaries, dependency
versions, resolved default settings and generating-source hashes. The Git revision
and the hashes identify the Python files used. Each four-semester run supplies its earlier prefixes;
regression tests compare those prefixes with standalone shorter runs.

The current measurements include the peer network corrections, the
engagement bounds and the active-shock decision. Earlier snapshots in
[the long-horizon diagnosis](LONG_HORIZON_DIAGNOSIS.md) document the
effects of correcting assignment load and missed-event accounting.

The sweep uses explicit base rates, so estimating its means does not depend
on a previous lookup. The final sweep was run separately for each base
rate with the same script and the five seeds above. The output combines
the unchanged run records in grid order. All runs used the same revision,
settings, dependency versions and source files. The independent runs
used the updated built-in lookup.

The curve and holdout files have no `complete` or `expected_runs` fields. Their
completeness must be checked from the design: exactly **15 base rates × 5 seeds
= 75** unique curve runs, four semester records per run, and **3 horizons × 5
seeds = 15** unique holdout runs. The counts, risk sets and saved fractions
were checked against the semester records. For each of the 60 lookup means,
the cumulative count across five cohorts was divided by 2,500. Both modes of
`measure_dropout_horizons.py` save completed-run checkpoints by direct writes,
not the atomic replacement used by
the diagnosis/comparison scripts. A readable partial file is not proof of a
finished sweep.

The measurement checkout and both JSON files use LF line endings.
The holdout's `curve_sha256` matches the committed curve file. Both files
record the same source hashes, including the final `synthed/calibration.py`.
A checkout that converts line endings to CRLF gives different byte hashes.

Validation is run on each completed four-semester cohort, using complete observed
histories and the explicit 56-week horizon. Histories are not padded after dropout
or passed back into theory state. Measurements fail on execution errors rather
than inserting missing or fabricated observations.

### Targeting on independent seeds

The [holdout results](measurements/dropout-targeting-holdout.json) use seeds 47–51,
N=500, default settings, and target `(0.30, 0.45)`. The artifact records the curve
file's SHA-256 checksum, configuration, dependencies and generating-source hashes.
Repeat the design with the current source using:

```bash
python -m scripts.measure_dropout_horizons --n-students 500 --target-range 0.30 0.45 --seeds 47 48 49 50 51 --curve-evidence output/dropout-horizons.json --output output/dropout-targeting-holdout.json
```

Validation remains enabled; only exports are suppressed.

`--curve-evidence` fingerprints the named JSON; it does not load its values into
the mapper or verify that the runtime lookup was derived from it. The holdout
uses `synthed/calibration.py`'s built-in table. Independently checking all 60
lookup means against the curve counts is therefore necessary provenance work.
The script also accepts any distinct supplied seeds; it does not enforce
disjointness from the curve seeds. The archived sets 42–46 and 47–51 are disjoint.

The previous and current base rates below use the same 30–45% target.
The final columns describe the new model with the new lookup.

| Terms | Previous base rate | Current base rate | Mean dropout | Sample SD (pp) | In range |
|---|---:|---:|---:|---:|---:|
| 1 | 0.597656 | 0.950000 | 36.08% | 3.97 | 4/5 |
| 2 | 0.133032 | 0.178267 | 39.12% | 2.38 | 5/5 |
| 4 | 0.034775 | 0.044880 | 39.48% | 2.61 | 5/5 |

| Terms | Seed 47 | Seed 48 | Seed 49 | Seed 50 | Seed 51 |
|---|---:|---:|---:|---:|---:|
| 1 | 37.4% | 36.4% | 38.6% | 38.8% | **29.2%** |
| 2 | 40.2% | 39.2% | 40.8% | 40.4% | 35.0% |
| 4 | 41.4% | 39.8% | 38.8% | 42.0% | 35.4% |

Before the trigger change, [the previous model](https://github.com/theaiagent/SynthEd/commit/2448e88)
with its previous lookup already missed the range in one of 15 runs.
One semester at seed 51 gave 29.4%. The updated model and lookup also
met the range in 14 of 15 runs. The same case gave 29.2%. At one semester
the mapper reports `clamped=true` for all five seeds. This describes the
requested midpoint relative to the measured means. Individual runs can
still fall inside the range. No setting was adjusted after the check.

Sample SD uses the five seed rates and denominator four. Students interact
within a run. The results describe variation between seeds for one target
and one configuration. The three-term curve has no independent targeting
check in this design. Each holdout run assessed 22 checks, of which 20 to
22 passed. The files preserve validation summaries, without individual
coefficients or check details.

## Why cumulative dropout grows

For semester `t`, conditional dropout is the number leaving during that semester
divided by the number who entered it. Cumulative dropout counts all departures
against the original cohort. With permanent dropout, cumulative dropout cannot
decrease. Conditional rates need not decline.

In the published measurements at default base rate 0.46, seeds 42–46 gave:

| Semester | Mean cumulative dropout | Cumulative seed SD (percentage points) | Conditional dropout, pooled risk sets |
|----------|-------------------------|---------------------------------------|--------------------------------------|
| 1 | 28.20% | 2.31 | 28.20% |
| 2 | 54.12% | 3.58 | 36.10% |
| 3 | 67.64% | 5.36 | 29.47% |
| 4 | 75.40% | 4.92 | 23.98% |

The [semester break rules](THEORY.md#semester-breaks) and their default values
are modeling assumptions. The conditional rate can rise or fall as the
remaining cohort and its state change.

## Effect of the active shock rule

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
unchanged 20–45% range.

The [long-horizon diagnosis](LONG_HORIZON_DIAGNOSIS.md) retains the eight-scenario
pre-fix analysis, records the workload and Kember corrections' before/after
comparisons, and specifies the remaining mechanism audit and empirical
calibration steps.

## What the validation counts mean

The current curve and holdout files use counts by level, including separate
`not_assessed` counts. They have no letter grade. The default runs here
request temporal assessment and supply no backstories, so two backstory
checks are unassessed. The earlier studies in
[the long-horizon diagnosis](LONG_HORIZON_DIAGNOSIS.md) retain the
reporting conventions of their revisions.

With targeting enabled, the dropout reference is the user's requested range.
Meeting that cumulative target leaves the timing of departures unconstrained.
In nine default 14-week runs with the active-shock rule,
[early attrition](THEORY.md#-validation-suite) failed the 30% threshold.
Only 8.62% to 16.00% of departures occurred by the end of week 7.
New entrants start in phase 0 and can advance at most one phase each week.
The earliest behavioral exit is therefore week 5. Unavoidable withdrawal
can occur from week 1. Returning students can resume above phase 0 and reach
phase 5 sooner in their next term. The check uses the midpoint of the entire
run, so with four 14-week terms it counts departures through week 28.
Passing then says little about departures in the first seven weeks.
The separate `baulke_phase_distribution` check requires
terminal-phase prevalence of at most 50%.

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
