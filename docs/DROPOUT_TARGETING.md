# Dropout targeting and multi-semester interpretation

## What the calibration estimates

The published curves and holdout measurements predate the change that preserves
engagement above the recovery cap at semester breaks ([#231](https://github.com/theaiagent/SynthEd/issues/231)).
They also predate the [student-week streams and synchronous peer update](RANDOM_STREAMS.md).
The [age-conditioned education model](THEORY.md#population-model) also changes initial skills and academic integration.
At N=1,000 over one term, mean dropout across 20 paired seeds fell by 0.735 percentage points
with this change alone. The new self-regulation and stress defaults preserved the earlier
trajectories in all 12 comparisons at N=500 and 1,000, one and four terms, seeds 42, 7 and 123.
Results at both horizons can therefore differ from the figures below. The lookup
table stays in use pending [remeasurement](https://github.com/theaiagent/SynthEd/issues/142).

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
For example, the target (0.25, 0.35) over four semesters maps to a base rate of 0.0176.
With 500 students at revision `aec5f04`, dropout was 0.234, 0.262 and 0.296
at seeds 42, 7 and 123 (mean 0.264) against the midpoint 0.300. One of the
three runs fell below the requested range.
Part of the difference is variation between seeds and the seeds used for the curve.

The individual risk is also capped at 0.90, so the parameter saturates at the upper end.
In default populations of 5,000 students (seeds 42, 7 and 123) the cap binds for nobody up
to a base rate of 0.61, for 1.5%, 1.4% and 1.2% of the students at 0.70, for 49% at 0.90
at each seed and for 76%, 78% and 76% at 1.00. One-semester dropout with 500 students at
the same seeds was 39.2%, 39.6% and 41.4% (mean 40.1%) at 0.90, and 40.4%, 43.2% and 41.4%
(mean 41.7%) at 1.00, the largest value `PersonaConfig` accepts. These figures were
measured at revision `f433d50`. With the other defaults
unchanged, `dropout_base_rate` alone therefore cannot produce a much higher
one-semester rate.

Interpolation connects adjacent **base-rate** measurements. Monte Carlo noise
can produce reversals or flat segments. The current curves have five reversed adjacent
pairs, all smaller than one percentage point: 0.7–0.8 and 0.9–0.95 for two semesters,
0.46–0.5 and 0.9–0.95 for three, and 0.8–0.9 for four. When several segments match the target,
the report exposes the candidate base rates and `mapping_status=multiple_matches`;
the lowest candidate is chosen deterministically. For a flat segment, its reported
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
python scripts/measure_dropout_horizons.py --output output/dropout-horizons.json
```

The committed [raw measurements](measurements/dropout-horizons.json) contain all
75 runs, semester risk-set sizes, dropout counts, validation summaries, dependency
versions, resolved default settings and generating-source hashes. The Git revision
and the hashes identify the Python files used. Each four-semester run supplies its earlier prefixes;
regression tests compare those prefixes with standalone shorter runs.

The curves and holdout results also predate three changes to the peer network and the weekly
engagement update. Each can change dropout even in a single semester:

- the [peer link decay correction](https://github.com/theaiagent/SynthEd/issues/229),
- the 25-peer limit that holds for [both students of a tie](https://github.com/theaiagent/SynthEd/issues/228),
- the personal floor and configured bounds of engagement, and the limits of social presence,
  that also hold [after the peer step](https://github.com/theaiagent/SynthEd/issues/227).

The lookup table awaits
[remeasurement](https://github.com/theaiagent/SynthEd/issues/142).

These curves were re-measured after the Community of Inquiry changes of the
engagement term, of the semester break and of the weekly decay, and after `base_dropout_risk` was held at
its first-semester value (Python 3.14.6, numpy 2.5.5, scipy 1.18.1). The recorded
revisions are commits of the branch on which the change was developed and are not
part of the repository history after the merge; only the source hashes identify the files.
The curve was written once more after a correction of the carry-over limits; all 75
runs were unchanged. The generating hash for `calibration.py` therefore records the
current lookup table, which this untargeted sweep does not consume. The 60 lookup
values equal the means of the saved counts; the holdout artifact fingerprints the
same table. Historical pre-fix measurements remain in Git and the
[workload](LONG_HORIZON_DIAGNOSIS.md#enrolled-assignment-workload-correction) and
[Kember event](LONG_HORIZON_DIAGNOSIS.md#kember-missed-assignment-event-correction)
comparisons.

The curve and holdout files have no `complete` or `expected_runs` fields. Their
completeness must be checked from the design: exactly **15 base rates × 5 seeds
= 75** unique curve runs, four semester records per run, and **3 horizons × 5
seeds = 15** unique holdout runs. These counts, sequential risk sets, saved
dropout fractions, and all **60** lookup means were checked against the
versioned files during this documentation correction. Both modes of
`measure_dropout_horizons.py` save completed-run checkpoints by direct writes,
not the atomic replacement used by
the diagnosis/comparison scripts. A readable partial file is not proof of a
finished sweep.

Both files were written in a checkout with LF line endings. The holdout's
`curve_sha256` matches the committed curve file, and its recorded source hashes,
`synthed/calibration.py` included, match the files of the revision that added it.
A checkout that converts line endings to CRLF gives other hashes for the same content.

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
python scripts/measure_dropout_horizons.py --target-range 0.30 0.45 --seeds 47 48 49 50 51 --curve-evidence docs/measurements/dropout-horizons.json --output output/dropout-targeting-holdout.json
```

Validation remains enabled; only exports are suppressed.

`--curve-evidence` fingerprints the named JSON; it does not load its values into
the mapper or verify that the runtime lookup was derived from it. The holdout
uses `synthed/calibration.py`'s built-in table. Independently checking all 60
lookup means against the curve counts is therefore necessary provenance work.
The script also accepts any distinct supplied seeds; it does not enforce
disjointness from the curve seeds. The archived sets 42–46 and 47–51 are disjoint.

| Semesters | Estimated base rate | Mean dropout | Seed SD (percentage points) | Observed seed range |
|-----------|---------------------|--------------|----------------------------|---------------------|
| 1 | 0.597656 | 35.12% | 3.25 | 30.0–38.4% |
| 2 | 0.133032 | 38.64% | 3.97 | 32.2–42.0% |
| 4 | 0.034775 | 37.96% | 3.06 | 32.8–40.2% |

All 15 runs met the requested range, and all three horizon means are inside it. The
holdout was not used to retune the lookup table. This checks one target and default
configuration, not arbitrary horizons, populations or targets. Students interact,
so seed-level variability is reported instead of treating all student outcomes as
independent Bernoulli observations. Re-measure after model or RNG changes.

The displayed seed SDs use the sample denominator **k−1** with k=5. The
three-semester curve is measured, but the saved independent-seed targeting
check covers only 1, 2 and 4 semesters. All 15 holdout runs assess 22 validation
checks; their pass counts range from **18 to 20**, so target attainment does
not mean every validation check passed. These artifacts preserve validation
summaries, not the individual coefficients or checks needed to audit each failure.

## Why cumulative dropout grows

For semester `t`, conditional dropout is the number leaving during that semester
divided by the number who entered it. Cumulative dropout counts all departures
against the original cohort. With permanent dropout, cumulative dropout cannot
decrease. Conditional rates need not decline.

In the published measurements at default base rate 0.46, seeds 42–46 gave:

| Semester | Mean cumulative dropout | Cumulative seed SD (percentage points) | Conditional dropout, pooled risk sets |
|----------|-------------------------|---------------------------------------|--------------------------------------|
| 1 | 33.76% | 2.67 | 33.76% |
| 2 | 57.16% | 3.05 | 35.33% |
| 3 | 69.92% | 2.76 | 29.79% |
| 4 | 77.36% | 2.65 | 24.73% |

These high default rates remain a modeling limitation, not an externally validated
retention curve. The changes repair known implementation problems: UUID-dependent
peer sampling, overwritten break engagement recovery, lost raw mastery
accumulators, exhaustion load from unenrolled courses, and repeated Kember
missed-event charges in weeks without a new miss. The last correction preserves
the existing streak threshold, graded-item precedence and ongoing cost-benefit
feedback. Later, the semester break stopped lowering the Community of Inquiry
presences of every continuing student below a new student's values, cognitive
presence stopped decaying in weeks with coursework or a forum post, and
`base_dropout_risk` stopped changing with the integration and cost-benefit values
carried between semesters, and the Community of Inquiry term of the engagement
update became zero at a new student's default presences;
before these four changes the four values were 35.60%, 63.48%, 80.28% and 88.60%.
The [semester break rules](THEORY.md#semester-breaks) and their default values
remain modeling assumptions without an empirical source. These fixes do not
impose a decreasing hazard or retune theory coefficients
to obtain an attractive curve. Real institutional cohort data and a justified
calibration objective are needed before making such claims.

The [long-horizon diagnosis](LONG_HORIZON_DIAGNOSIS.md) retains the eight-scenario
pre-fix analysis, records the workload and Kember corrections' before/after
comparisons, and specifies the remaining mechanism audit and empirical
calibration steps.

## What the validation counts mean

Current reports state how many checks passed, failed and were not assessed, in
total and per validation level; `not_assessed` rows are counted separately from
failures. They carry no letter grade. The archived measurements below predate
this reporting contract. Their counts and A to F grades are retained as recorded;
they are not external validation of a multi-year dropout trajectory.

Those archived grades used the cut-offs A ≥90%, B ≥75%, C ≥60%, D ≥40%, and F
below 40% of the executed checks, which have no source and were removed in 2.0.
With 22 executed checks, A needed at least 20 passes and B at least 17. Their
relationship rows passed on sign alone, so their counts are not comparable with
current ones.

Current default runs emit 24 rows when temporal assessment is requested,
including two unassessed backstory rows when no text is supplied. Configured
pass/distinction checks now use the outcomes of all course enrollments. The
archived files hold rates per student, which are no longer computed. These reporting
repairs do not change the stored targeting curves or regrade archived evidence;
see [Validation Suite](THEORY.md#-validation-suite).

With targeting enabled, the dropout reference is the user's requested range.
Meeting that cumulative target leaves the timing of departures unconstrained.
The `dropout_early_attrition` row failed in all nine measured default 14-week
runs because fewer than 30% of departures occurred by the end of week 7.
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
significant at the validator's level; the archived runs passed them on **sign
alone**. Nine standard correlation rows now give an expected direction as a
modeling assumption and leave the numeric reference empty. The engagement–GPA check
compares each learner's mean engagement over observed weeks with their
transcript GPA (rounded to two decimals in validation data); no post-dropout
weeks are imputed. Undefined coefficients must remain visible rather than being
interpreted as zero or as evidence of preserved correlations. Full comparison
artifacts in [Long-horizon diagnosis](LONG_HORIZON_DIAGNOSIS.md) serialize
non-finite validation fields as `null` and identify them explicitly; the regular
pipeline report is not subject to that additional serialization step.
