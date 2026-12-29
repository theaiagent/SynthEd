# Dropout targeting measurement record

## Reproduce the curves

Both sets of published runs used a clean checkout of
[`7ab0d51`](https://github.com/theaiagent/SynthEd/commit/7ab0d51a58b9793b36db2224d1e2bf60da2217f7),
Python 3.14.11, NumPy 2.6.0, SciPy 1.18.1 and uuid-utils 1.3.0.
Each experiment used five worker processes with one BLAS thread each.
Cohort size, base rates, target interval and seeds were fixed in advance
as experimental choices.

Each training command runs 15 base rates × 5 seeds for four 14-week terms.
The converter prints 60 rows per model. Compare the first set with
`CALIBRATION_DATA` and the second with `LEGACY_CALIBRATION_DATA` in
`synthed/calibration.py`.

```bash
python scripts/measure_dropout_horizons.py --n-students 500 --seeds 42 43 44 45 46 --workers 5 --output output/dropout-horizons.json
python scripts/build_calibration_points.py output/dropout-horizons.json
python scripts/measure_dropout_horizons.py --legacy --n-students 500 --seeds 42 43 44 45 46 --workers 5 --output output/legacy/dropout-horizons.json
python scripts/build_calibration_points.py output/legacy/dropout-horizons.json
```

Training is untargeted. When rebuilding the tables, install the printed
rows exactly, then repeat training with both tables in place. Both initial
runs used `2c42979`. The replay with both tables installed reproduced
all 75 records per model exactly. All first-term counts match the
[distance-only results](https://github.com/theaiagent/SynthEd/tree/64c842e/docs/measurements). Replays do not increase the sample size. Use the replay files
for the independent checks so the full source manifests match.

```bash
python scripts/measure_dropout_horizons.py --n-students 500 --seeds 142 143 144 145 146 --target-range 0.30 0.45 --workers 5 --curve-evidence output/dropout-horizons.json --output output/dropout-targeting-holdout.json
python scripts/measure_dropout_horizons.py --legacy --n-students 500 --seeds 142 143 144 145 146 --target-range 0.30 0.45 --workers 5 --curve-evidence output/legacy/dropout-horizons.json --output output/legacy/dropout-targeting-holdout.json
```

The pipeline reads its built-in lookup. The holdout command checks that
the training evidence matches the selected model, points, population,
sources and dependencies, and that no training seed is reused.

| Mode | 75 training runs, 300 term observations | 15 independent runs, 1/2/4 terms |
|---|---|---|
| Enrollment | [Training counts](dropout-horizons.json) | [Independent results](dropout-targeting-holdout.json) |
| Permanent withdrawals | [Training counts](legacy/dropout-horizons.json) | [Independent results](legacy/dropout-targeting-holdout.json) |

The common full source manifest SHA-256 is
`86ff1d3b5f5cd5279c99e9d70f092ab32a1a9dcf772b725676f08c75f0884e86`.
Each independent file records the normalized SHA-256 of its own training
file in `curve_sha256`. Hashes normalize CRLF to LF. Regeneration at a
different commit changes the revision in the JSON and therefore the file
hash. Compare source manifests, dependencies, run identities and values
separately. The previous permanent withdrawal data remain at
[`f8d5383`](https://github.com/theaiagent/SynthEd/tree/f8d5383/docs/measurements).
The separate [diagnostic trace](enrollment-diagnostics.json) predates the
distance correction and describes the earlier enrollment model.

A checkpoint contains only completed runs. The converter requires a complete
grid, valid manifests and consistent enrollment or cumulative withdrawal
counts. A failed or interrupted campaign cannot qualify a curve.
Each lookup mean weights
seeds equally. Reusing each seed across base rates creates matched cohorts.
The four prefixes of one run are dependent. The [targeting results](../DROPOUT_TARGETING.md)
show that 30–45% is out of reach on the two- and four-term enrollment
grids. The lowest means with both changes are 68.60% and 78.00%,
respectively. [#142](https://github.com/theaiagent/SynthEd/issues/142)
remains open for remeasurement after #253 and #255.

## Reading the evidence

With enrollment enabled, `dropouts` counts the original cohort outside
enrollment at term close and `ever_left` counts students with any departure.
With `--legacy`, `dropouts` counts students whose last observed state has
`has_dropped_out` set. Each permanent exit contributes once to the
cumulative count. In both modes, `dropped` counts withdrawals during the
term among actual entrants (`at_risk`), the denominator for
`conditional_dropout_rate`.
That fraction is null with zero entrants. Missed registrations create no
academic observations. GPA and perceived mastery include the most recent
observed academic state for students with evidence. Final engagement
includes term completers with observations. Standard deviations use the
population denominator. Course counts refer to registrations.

Every run retains its final validator rows. Correlation rows give the
coefficient, sample size, reported p-value and assessment status.
A displayed p-value of 0 can reflect rounding. The two backstory checks
were unassessed. All 22 remaining checks were assessed in every
current run. See the [validation counts](../DROPOUT_TARGETING.md#what-the-validation-counts-mean).
The default reference is for a single term. Comparing
four terms with that reference cannot establish model fit. Targeted runs
check their requested interval. No threshold or reference was tuned.

**Historical population comparison.** Before the distance correction, we
paired the 11 reported correlations per run in the [previous enrollment
archive](https://github.com/theaiagent/SynthEd/tree/a7782b6/docs/measurements) with the corresponding
rows on [`8177d9a`](https://github.com/theaiagent/SynthEd/tree/8177d9a/docs/measurements)
by base rate or horizon, seed and test name. All 825 training and 165
independent pairs were assessed and kept their sign at the reported
precision. In training, 17 checks moved from failed to passed and 15
from passed to failed. In the independent runs one moved from passed to
failed. The repeated seeds make these comparisons dependent.

## Engagement at term start

The [paired runs](semester-engagement.json) use enrollment, 1,000 students,
14-week terms and no targeting. Each setting uses seeds 42, 7 and 123
for one and four terms. We ran the two earlier revisions with three workers
and both settings on `7ab0d51` with two workers, 24 runs in total.
[Distance alone](distance-scale.json) remains a separate experiment.

The table compares `64c842e` → `7ab0d51`. A single value applies to both.
GPA includes students with graded items. Final engagement covers enrolled
students with observations. Means weight each seed equally.

| Terms | Seed | Dropout (%) | Transcript GPA | Final engagement |
|---:|:---|:---|:---|:---|
| 1 | 42 | 37.2 | 2.85112 | 0.13845 |
| 1 | 7 | 36.2 | 2.85454 | 0.13936 |
| 1 | 123 | 37.7 | 2.85349 | 0.14093 |
| 1 | Mean | 37.03 | 2.85305 | 0.13958 |
| 4 | 42 | 88.9 → 82.6 | 2.84030 → 2.85378 | 0.12686 → 0.16510 |
| 4 | 7 | 86.1 → 81.6 | 2.84417 → 2.85627 | 0.12037 → 0.14265 |
| 4 | 123 | 88.8 → 84.9 | 2.84298 → 2.85554 | 0.12725 → 0.15981 |
| 4 | Mean | 87.93 → 83.03 | 2.84248 → 2.85519 | 0.12483 → 0.15585 |

All three one-term runs matched at student level and in validation.
Setting `engagement_recovery=0.05` on `7ab0d51` reproduced all six
untargeted runs on `64c842e` by the same checks, after normalizing student
IDs. A targeted run also depends on the lookup in its revision.

The distance correction left more students at their personal engagement
floor. At term one, 447/735, 412/762 and 473/745 completers were exactly
at the floor on `a7782b6` (mean share 59.46%). On both later revisions
these counts were 501/628, 513/638 and 486/623 (79.40%). Completers
include students with a pending decision. The earlier break rule carried
low values forward with a capped gain. Starting from the carried persona
raised mean engagement at entry to term two from 0.21821 to 0.54963.
The share of term-two completers at the floor fell from 91.35% to 62.35%.

### Failures on the four-term grid

We counted failed validation rows by check in the [earlier enrollment
archive](https://github.com/theaiagent/SynthEd/blob/a7782b6/docs/measurements/dropout-horizons.json),
the [distance-only archive](https://github.com/theaiagent/SynthEd/blob/64c842e/docs/measurements/dropout-horizons.json)
and the [current runs](dropout-horizons.json). Each grid uses the same
five seeds at 15 base rates, so the 75 runs are dependent. A constant
input prevented assessment in 19 additional network checks.

| Enrollment check | Before distance (`a7782b6`) | Distance alone (`64c842e`) | Both changes (`7ab0d51`) |
|---|---:|---:|---:|
| Community of Inquiry and engagement | 0 | 46 | 0 |
| Conscientiousness and dropout | 0 | 30 | 0 |
| GPA and dropout | 0 | 21 | 0 |
| Network degree and engagement | 0 | 6 (19 unassessed) | 0 |
| Intrinsic motivation and amotivation | 19 | 7 | 0 |

On the 15 independent enrollment runs, failures from distance alone to
both changes went from 3 to 0 for Community of Inquiry and engagement,
4 to 0 for conscientiousness and dropout and 1 to 0 for GPA and dropout.
In permanent-withdrawal training, `engagement_trajectory_divergence`
failures rose from 0 to 1 (seed 45, base rate 0.010). These comparisons
describe this design. They cannot isolate dropout as a cause of the
correlation changes or establish empirical validity.

## Targeting regression checks

Seven existing tests passed on `7ab0d51` using the new lookups with their original
seeds, target ranges and tolerances. These checks are separate from the
independent runs with seeds 142–146. Values are percentages of the initial
cohort. Means use the unrounded fractions.

| Permanent withdrawals, N=500 | Seed 47 | Seed 48 | Seed 49 | Mean |
|---|---:|---:|---:|---:|
| 1 term | 37.4 | 35.6 | 34.8 | 35.93 |
| 2 terms | 39.4 | 35.8 | 40.0 | 38.40 |
| 4 terms | 37.4 | 38.2 | 36.8 | 37.47 |

The three two-term interim checks with permanent withdrawals used N=200.
For seeds 42, 7 and 123, cumulative dropout was 16.0%, 14.5% and 17.0%
after term one and 39.5%, 40.0% and 39.5% after term two. Each moved from
below the final 30–45% interval to within it.

With enrollment enabled, `SynthEdPipeline.from_profile("default")` measured
38.4% at N=1,000 and seed 3, inside the profile's 20–45% interval.
The separate untargeted benchmark measured 41.3% on the same seed.

## Paired defaults

This historical comparison predates the [population change](../RATE_CHANGES.md).
The left side is the default on `f8d5383` and the right side is the enrollment
default introduced in `d69bc6d`. Both use the same population seed. Runs used the standard
pipeline without targeting. These paired checks are separate from curve
training and qualification. GPA is transcript GPA. Engagement is the
end-of-term mean among enrolled students. Checks are passed / assessed,
with the two counts averaged separately on mean rows.

| N | Terms | Seed | Current dropout (%) | GPA | Engagement | Checks passed | Ever left (%) after |
|---:|---:|:---|:---|:---|:---|:---|---:|
| 200 | 1 | 42 | 25.00 → 20.50 | 2.8739 → 2.8739 | 0.1803 → 0.1763 | 21/22 → 21/22 | 20.50 |
| 200 | 1 | 7 | 25.00 → 21.50 | 2.8683 → 2.8683 | 0.1848 → 0.1808 | 21/22 → 20/22 | 21.50 |
| 200 | 1 | 123 | 25.00 → 24.00 | 2.8613 → 2.8613 | 0.1722 → 0.1713 | 18/22 → 18/22 | 24.00 |
| 200 | 1 | Mean | 25.00 → 22.00 | 2.8678 → 2.8678 | 0.1791 → 0.1762 | 20.00/22.00 → 19.67/22.00 | 22.00 |
| 200 | 4 | 42 | 76.50 → 78.00 | 2.8544 → 2.8549 | 0.1311 → 0.1375 | 17/21 → 19/22 | 79.50 |
| 200 | 4 | 7 | 74.00 → 70.50 | 2.8502 → 2.8534 | 0.1391 → 0.1452 | 19/22 → 21/22 | 76.00 |
| 200 | 4 | 123 | 80.00 → 77.00 | 2.8483 → 2.8484 | 0.2084 → 0.2400 | 19/22 → 17/22 | 80.50 |
| 200 | 4 | Mean | 76.83 → 75.17 | 2.8510 → 2.8523 | 0.1595 → 0.1742 | 18.33/21.67 → 19.00/22.00 | 78.67 |
| 1000 | 1 | 42 | 25.90 → 21.80 | 2.8742 → 2.8742 | 0.1803 → 0.1764 | 21/22 → 21/22 | 21.80 |
| 1000 | 1 | 7 | 26.20 → 22.90 | 2.8702 → 2.8702 | 0.1631 → 0.1606 | 20/22 → 20/22 | 22.90 |
| 1000 | 1 | 123 | 27.20 → 23.40 | 2.8789 → 2.8789 | 0.1751 → 0.1717 | 21/22 → 21/22 | 23.40 |
| 1000 | 1 | Mean | 26.43 → 22.70 | 2.8744 → 2.8744 | 0.1728 → 0.1696 | 20.67/22.00 → 20.67/22.00 | 22.70 |
| 1000 | 4 | 42 | 74.70 → 73.50 | 2.8540 → 2.8565 | 0.1362 → 0.1469 | 20/22 → 20/22 | 77.30 |
| 1000 | 4 | 7 | 76.40 → 74.50 | 2.8513 → 2.8528 | 0.1373 → 0.1478 | 19/22 → 20/22 | 79.70 |
| 1000 | 4 | 123 | 77.70 → 75.20 | 2.8587 → 2.8596 | 0.1607 → 0.1646 | 19/22 → 20/22 | 80.60 |
| 1000 | 4 | Mean | 76.27 → 74.40 | 2.8547 → 2.8563 | 0.1448 → 0.1531 | 19.33/22.00 → 20.00/22.00 | 79.20 |

The same 12 configurations were also run with each mode selected explicitly
on the other revision. All 24 matched their same-mode counterparts in
validation, summaries and CSV contents after replacing generated student
IDs with display IDs and excluding execution times. The disabled mode
emits neither the history file nor the added columns.

The [paired correlations](enrollment-correlations.csv) use the validator's
reported precision. Of 132 comparisons, 131 had two coefficients and none
reversed sign. At N=200, term four, seed 42, network degree versus engagement
was unassessed in the earlier run. The empty cells preserve that distinction.
Five other checks changed pass status, all at N=200. A failed significance
test alone does not establish the absence of a relationship.

## Model assumption studies

These studies also predate the change to prevalence draws. Reproduce
them at the listed revisions. They used Python 3.14.11, NumPy 2.5.5, SciPy 1.18.1,
uuid-utils 1.3.0, 14-week terms and seeds 42, 7 and 123. Enrollment
modeling was off by default at `f8d5383`. It is on by default from
`d69bc6d` onward. The studies explicitly distinguish the two settings.

| Study | Runs underlying the tables |
|---|---|
| [Semester breaks](../THEORY.md#semester-breaks) | 36 at `f8d5383` across both settings. N=200 over two terms and N=1,000 over four used the default floor and blend. N=500 over two terms crossed floors 0 and 0.45 with blend weights 0 and 0.60. The two GPA tables use the enabled runs. |
| [Peer exposure](../GUIDE.md#cohort-size-and-peer-exposure) | 15 legacy runs at `f8d5383` over one term with N=50, 100, 200, 500 and 1,000. |
| [Engagement](engagement-evidence.json) | 12 one-term runs per revision at `f8d5383` and `43ab6ed`, crossing N=200 and 1,000 with both settings. Regrading reused the same work. |
| [Calibration scope](calibration-scope.json) | 12 legacy runs at `f8d5383`, then 24 runs per revision at `d69bc6d` and `43ab6ed` across both settings. Each setting used one term with N=500 at three floors and N=200 at floor 0.45. |

The source digest covers the 90 Python files under `synthed/`. Use
`file_digest` from `scripts/build_calibration_points.py` on each file and
pass the mapping of repository-relative POSIX paths to hashes to
`manifest_digest`. Both helpers normalize the input for comparison
across checkouts. The observer in `scripts/measure_engagement_evidence.py`
has a separate file digest of
`41355c9c546625ce46c147b26417bd7830ffd37fb431aa040bc8a500d6d8c43f`.

| Revision | Source manifest SHA-256 |
|---|---|
| `f8d5383` | `589214692057006ad568fd2394dc9e15a4a3a136f52f843e6eaf2bf9efa6f494` |
| `d69bc6d` | `03b970016bb88292821e766a702c92214dbb1816bffb8c8fac1ad698569a7f39` |
| `43ab6ed` | `e296b0eaa06eecb632495db2e12283e1735130e02dcfc8b6cfd95a19341b0fc3` |
