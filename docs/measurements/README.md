# Dropout targeting measurement record

## Reproduce the curves

Both sets of archived runs used the simulation and measurement code at
[`84e3a5f`](https://github.com/theaiagent/SynthEd/commit/84e3a5fc80455669826c60baad628d52d74244fb),
Python 3.14.11, NumPy 2.6.0, SciPy 1.18.1 and uuid-utils 1.3.0.
Each experiment used four worker processes with one BLAS thread each.
Cohort size, base rates, target interval and seeds were fixed in advance
as experimental choices.

Each training command runs 15 base rates × 5 seeds for four 14-week terms.
The converter prints 60 rows per model. Compare the first set with
`CALIBRATION_DATA` and the second with `LEGACY_CALIBRATION_DATA` in
`synthed/calibration.py`.

```bash
python scripts/measure_dropout_horizons.py --n-students 500 --seeds 42 43 44 45 46 --workers 4 --output output/dropout-horizons.json
python scripts/build_calibration_points.py output/dropout-horizons.json
python scripts/measure_dropout_horizons.py --legacy --n-students 500 --seeds 42 43 44 45 46 --workers 4 --output output/legacy/dropout-horizons.json
python scripts/build_calibration_points.py output/legacy/dropout-horizons.json
```

Training is untargeted. When rebuilding the tables, install the printed
rows exactly, then repeat training with both tables in place. The initial
grids used `ac6df6d`. On `84e3a5f` the committed tables reproduced all
75 records per model exactly. Replays do not increase the sample size.
Use the replay files for the independent checks so the full source
manifests match.

```bash
python scripts/measure_dropout_horizons.py --n-students 500 --seeds 142 143 144 145 146 --target-range 0.30 0.45 --workers 4 --curve-evidence output/dropout-horizons.json --output output/dropout-targeting-holdout.json
python scripts/measure_dropout_horizons.py --legacy --n-students 500 --seeds 142 143 144 145 146 --target-range 0.30 0.45 --workers 4 --curve-evidence output/legacy/dropout-horizons.json --output output/legacy/dropout-targeting-holdout.json
```

The pipeline reads its built-in lookup. The holdout command checks that
the training evidence matches the selected model, points, population,
sources and dependencies, and that no training seed is reused.

| Mode | 75 training runs, 300 term observations | 15 independent runs, 1/2/4 terms |
|---|---|---|
| Enrollment | [Training counts](dropout-horizons.json) | [Independent results](dropout-targeting-holdout.json) |
| Permanent withdrawals | [Training counts](legacy/dropout-horizons.json) | [Independent results](legacy/dropout-targeting-holdout.json) |

The common full source manifest SHA-256 is
`273404b94eef72f9c016131f9c14c7233b7996384cc8015323b31a00ab5581fe`.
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
show that the two- and four-term enrollment grids now span 30–45%.
The one-term mean reaches at most 37.12%, so the 37.5% midpoint
still selects 0.95 with low confidence and clamping. Five of five
independent observations were in range for each horizon. [#142](https://github.com/theaiagent/SynthEd/issues/142)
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

## Registration and social integration

The [paired record](registration-and-social-break.json) compares
`bff9b83` with the [registration draw](../THEORY.md#registration-at-term-close)
alone (`96c7144`) and with both that draw and the new
[social integration rule](../THEORY.md#semester-breaks) (`ac6df6d`).
Both changes are modeling assumptions without an empirical source.
We used 1,000 students per seed, the default base rate of 0.46 and no
targeting. The 91 runs include 56 at baseline, 3 at the intermediate
revision and 32 with both changes. Baseline and final runs used four
workers. The registration-only runs used three. Each worker used one
BLAS thread. The record gives the configuration, revisions,
source digests, dependencies and validation results.

### Paired outcomes

Percentages are measured at term close, before → both changes. All runs
in this comparison used 14-week terms. Seeds have equal weight.

| Model and duration | Seed 42 | Seed 7 | Seed 123 | Mean |
|---|---:|---:|---:|---:|
| Enrollment, 1 term | 28.9 → 28.9 | 28.0 → 28.0 | 29.6 → 29.6 | 28.83 → 28.83 |
| Enrollment, 4 terms | 68.4 → 64.2 | 66.4 → 63.8 | 67.5 → 63.9 | 67.43 → 63.97 |
| Permanent withdrawals, 1 term | 35.1 → 35.1 | 32.0 → 32.0 | 35.3 → 35.3 | 34.13 → 34.13 |
| Permanent withdrawals, 4 terms | 68.2 → 64.8 | 66.9 → 62.5 | 68.7 → 64.7 | 67.93 → 64.00 |

With enrollment enabled, the registration change alone gave four-term
dropout of 67.5%, 66.8% and 67.3% (mean 67.20%). At term two, mean
dropout went from 65.83% to 57.07% with registration alone and to
56.23% with both changes. Pending nonrenewal can differ at term one
without changing that term's dropout, grades or engagement. All 54
one-term grading cases were identical across fresh runs. Only the six
two-term cases changed. The absolute tolerance stayed at `1e-12`.

The table uses the four decimals stored in validation JSON. A separate
three-decimal message can differ because the validator rounds the raw
coefficient directly. For example, the earlier network value for seed
123 reads 0.7245 in JSON and 0.724 in the message.

| Four-term enrollment check | Seed 42 | Seed 7 | Seed 123 | Mean |
|---|---:|---:|---:|---:|
| Community of Inquiry and engagement | 0.6991 → 0.6955 | 0.7236 → 0.7274 | 0.6791 → 0.6942 | 0.7006 → 0.7057 |
| Conscientiousness and dropout | −0.2617 → −0.3027 | −0.2682 → −0.2959 | −0.2599 → −0.2895 | −0.2633 → −0.2960 |
| GPA and dropout | −0.5288 → −0.5638 | −0.5209 → −0.5504 | −0.4923 → −0.5191 | −0.5140 → −0.5444 |
| Network degree and engagement | 0.7704 → 0.7402 | 0.7390 → 0.7966 | 0.7245 → 0.7382 | 0.7446 → 0.7583 |
| Goal commitment and engagement | 0.2170 → 0.2057 | 0.2168 → 0.2031 | 0.1626 → 0.1380 | 0.1988 → 0.1823 |

Among 20 additional paired cohorts (seeds 61001–61020), four-term
dropout with enrollment enabled went from 67.745% to 63.930%. The mean
reduction was 3.815 percentage points. The two-sided 95% Student t
interval was 3.45–4.18 points, using the 20 seed differences and 19
degrees of freedom. This measures seed variability for this configuration.
All correlation checks passed on both revisions in these cohorts.

The Bäulke check uses the phase in the last attended term. The number
in phase 5 changed from 426 / 383 / 433 to 518 / 472 / 504 on seeds
42 / 7 / 123. The unchanged 50% limit was exceeded on 42 and 123 and
on 5 of the 20 additional seeds (61003, 61004, 61010, 61016, 61017).
None of those 23 cohorts failed that check before the changes.
Seed 61020 finished exactly at 50% and passed. The single-term dropout
reference still failed in all 20 additional four-term runs.

### Term length

The baseline comparison used enrollment and the same three primary
seeds. With a proportional course calendar, each midterm, final and
assignment week was set to `round(original_week * weeks / 14)`, with
ties to even. Changing only `total_weeks` leaves the default courses
fixed. Both designs kept weekly effects unchanged and used the default
events for that term length. The 14-week runs are shared.

| Weeks | Proportional dropout (%) at seeds 42 / 7 / 123 | Mean | Fixed calendar mean |
|---:|---:|---:|---:|
| 7 | 4.4 / 4.5 / 3.5 | 4.13 | 0.47 |
| 10 | 15.0 / 12.9 / 13.6 | 13.83 | 6.37 |
| 14 | 28.9 / 28.0 / 29.6 | 28.83 | 28.83 |
| 20 | 38.6 / 37.3 / 39.0 | 38.30 | 53.33 |
| 28 | 48.9 / 47.7 / 48.8 | 48.47 | 63.70 |

### Four-term training checks

Each column compares failed checks in the [baseline archives](https://github.com/theaiagent/SynthEd/tree/bff9b83/docs/measurements)
and the [current grids](../DROPOUT_TARGETING.md#what-the-validation-counts-mean).
The 75 runs per model reuse five seeds across 15 base rates.

| Failed check | Enrollment | Permanent withdrawals |
|---|---:|---:|
| Dropout rate | 75 → 59 | 60 → 60 |
| Bäulke phase distribution | 16 → 22 | 50 → 50 |
| Goal commitment and engagement | 0 → 6 | 1 → 4 |
| Intrinsic motivation and amotivation | 16 → 19 | 15 → 22 |
| Early attrition | 0 → 3 | 3 → 1 |

## Shared engagement decline

The [paired record](shared-engagement-decline.json) compares `958e65f`
with `02dde86`. The [new rule](../THEORY.md#shared-engagement-decline)
is a modeling assumption. We used the default enrollment configuration
with N=1,000, 14-week terms, no targeting and no file export. Each
revision ran six primary and 20 additional cohorts with four workers
and one BLAS thread each. The record includes both source manifests'
digests and all final validation rows. Each run assessed 22 checks
and left the two backstory checks unassessed.

### Paired dropout and correlations

We ran one and four terms separately. Dropout counts students outside
enrollment at term close. The remaining rows give Pearson or
point-biserial r from the validator. Means weight the three seeds
equally, using coefficients at the recorded precision. A single value
applies to both revisions. All one-term validation rows matched.

| Terms | Measure | Seed 42 | Seed 7 | Seed 123 | Mean |
|---:|---|---:|---:|---:|---:|
| 1 | Dropout (%) | 28.90 | 28.00 | 29.60 | 28.83 |
| 1 | `tinto_conscientiousness_dropout` | -0.1743 | -0.2508 | -0.1808 | -0.2020 |
| 1 | `bandura_self_efficacy_engagement` | 0.2585 | 0.2368 | 0.2899 | 0.2617 |
| 1 | `rovai_self_regulation_engagement` | 0.3707 | 0.4227 | 0.3618 | 0.3851 |
| 1 | `bean_metzner_financial_stress_dropout` | 0.3579 | 0.3422 | 0.3243 | 0.3415 |
| 1 | `tinto_goal_commitment_engagement` | 0.1926 | 0.2156 | 0.1008 | 0.1697 |
| 1 | `moore_autonomy_engagement` | 0.2643 | 0.2675 | 0.2643 | 0.2654 |
| 1 | `garrison_coi_engagement` | 0.3111 | 0.3624 | 0.3283 | 0.3339 |
| 1 | `epstein_network_degree_engagement` | 0.3438 | 0.4108 | 0.3101 | 0.3549 |
| 1 | `kember_cost_benefit_engagement` | 0.2455 | 0.2453 | 0.2038 | 0.2315 |
| 1 | `gpa_dropout_correlation` | -0.2276 | -0.2441 | -0.2192 | -0.2303 |
| 1 | `engagement_gpa_correlation` | 0.5430 | 0.5460 | 0.5170 | 0.5353 |
| 4 | Dropout (%) | 74.80 → 68.40 | 75.90 → 66.40 | 75.40 → 67.50 | 75.37 → 67.43 |
| 4 | `tinto_conscientiousness_dropout` | -0.2554 → -0.2617 | -0.2047 → -0.2682 | -0.2270 → -0.2599 | -0.2290 → -0.2633 |
| 4 | `bandura_self_efficacy_engagement` | 0.2993 → 0.3258 | 0.2732 → 0.3201 | 0.3142 → 0.3295 | 0.2956 → 0.3251 |
| 4 | `rovai_self_regulation_engagement` | 0.3990 → 0.4263 | 0.4189 → 0.4665 | 0.3753 → 0.4019 | 0.3977 → 0.4316 |
| 4 | `bean_metzner_financial_stress_dropout` | 0.3038 → 0.3244 | 0.2661 → 0.3157 | 0.3261 → 0.3841 | 0.2987 → 0.3414 |
| 4 | `tinto_goal_commitment_engagement` | 0.2217 → 0.2170 | 0.2349 → 0.2168 | 0.1716 → 0.1626 | 0.2094 → 0.1988 |
| 4 | `moore_autonomy_engagement` | 0.2509 → 0.2886 | 0.3035 → 0.2956 | 0.2332 → 0.2440 | 0.2625 → 0.2761 |
| 4 | `garrison_coi_engagement` | 0.5721 → 0.6991 | 0.5909 → 0.7236 | 0.5214 → 0.6791 | 0.5615 → 0.7006 |
| 4 | `epstein_network_degree_engagement` | 0.7128 → 0.7704 | 0.6470 → 0.7390 | 0.6180 → 0.7245 | 0.6593 → 0.7446 |
| 4 | `kember_cost_benefit_engagement` | 0.2727 → 0.3105 | 0.2095 → 0.2619 | 0.2204 → 0.3180 | 0.2342 → 0.2968 |
| 4 | `gpa_dropout_correlation` | -0.4468 → -0.5288 | -0.3938 → -0.5209 | -0.3932 → -0.4923 | -0.4113 → -0.5140 |
| 4 | `engagement_gpa_correlation` | 0.6550 → 0.7222 | 0.6421 → 0.7203 | 0.6172 → 0.6906 | 0.6381 → 0.7110 |

**Clock choice.** A separate comparison used the same revised model
with the offset calculated from the number of terms each student
entered, multiplied by the term length. It gave four-term dropout
of 69.1%, 67.1% and 68.5% (mean 68.23%). The implemented calendar
includes terms spent away and gave 68.4%, 66.4% and 67.5% (mean 67.43%).

**Recovery.** On `958e65f` we compared dropout phases immediately before
and after the weekly Bäulke update, excluding registration changes.
No backward transitions occurred in term one. Of 802, 808 and 854
transitions across the remaining terms, 794, 796 and 842 occurred in
the first two weeks of a term. Across all three seeds that is 2,432 of
2,464 events (98.7%). This describes timing, without identifying a cause.

**Additional seeds.** For 61001–61020, mean four-term dropout fell by
7.025 percentage points (7.02 to two decimals with ties to even).
The two-sided 95% Student t interval for the mean paired difference
is 6.64–7.41 points, based on 20 paired cohorts. All 11 correlation
checks passed at every additional seed on both revisions. Across
the three primary seeds, the mean goal commitment and engagement
correlation nevertheless fell from 0.209 to 0.199.

**One-term checks.** The separate untargeted default benchmark
(N=1,000, seed 3) gave 34.7% on both revisions. All 30 first-term
grid means and all 150 first-term dropout counts also matched.
In the grading scenarios, separating the two additions changed some
last bits of floating-point grades. All 54 single-term cases kept their
original labels and passed the original absolute tolerance of `1e-12`
(maximum difference about `1.11e-16`). Only the six two-term expectations
were refreshed.

### Validation changes on the training grids

Each column compares the [training archives at 958e65f](https://github.com/theaiagent/SynthEd/tree/958e65f/docs/measurements)
with the [75 four-term runs at bff9b83](https://github.com/theaiagent/SynthEd/tree/bff9b83/docs/measurements). The grid reuses five seeds at 15
base rates. These counts describe repeated observations of those cohorts.

| Failed check | Enrollment | Permanent withdrawals |
|---|---:|---:|
| Goal commitment and engagement | 15 → 0 | 7 → 1 |
| Intrinsic motivation vs. amotivation | 15 → 16 | 15 → 15 |
| Phase distribution | 24 → 16 | 55 → 50 |
| Dropout rate | 75 → 75 | 62 → 60 |

On independent seeds 142–146, the permanent-withdrawal model had one
failed two-term motivation check (seed 146), previously zero. See the [historical failure counts](https://github.com/theaiagent/SynthEd/blob/bff9b83/docs/DROPOUT_TARGETING.md#what-the-validation-counts-mean).

## Missed work

The [paired measurements](missed-work.json) compare `c11fd64` with
`9128e80` under the [three modeling assumptions](../THEORY.md#missed-work).
We ran each horizon separately with enrollment enabled, the default
population and calendar, no targeting and no file export. Both revisions
used the versions above, three workers and one BLAS thread per worker.
The record includes source manifest hashes, final validation rows and
within-term backward phase transitions. To count transitions we compared
the phase immediately before and after each weekly Bäulke update, excluding
changes at registration. The six default runs and forty additional runs
per revision give 92 runs in all.

### Paired default outcomes

N=1,000. Each cell gives the earlier and revised values. Dropout counts
students outside enrollment at term close. The other rows give the
validator's Pearson or point-biserial r. Means weight seeds equally and
use the reported coefficients. Each run assessed 22 checks and left
the two backstory checks unassessed.

| Terms | Measure | Seed 42 | Seed 7 | Seed 123 | Mean |
|---:|---|---:|---:|---:|---:|
| 1 | Dropout (%) | 37.20 → 28.90 | 36.20 → 28.00 | 37.70 → 29.60 | 37.03 → 28.83 |
| 1 | `tinto_conscientiousness_dropout` | -0.1586 → -0.1743 | -0.2184 → -0.2508 | -0.1513 → -0.1808 | -0.1761 → -0.2020 |
| 1 | `bandura_self_efficacy_engagement` | 0.2492 → 0.2585 | 0.2291 → 0.2368 | 0.2660 → 0.2899 | 0.2481 → 0.2617 |
| 1 | `rovai_self_regulation_engagement` | 0.3813 → 0.3707 | 0.4052 → 0.4227 | 0.3844 → 0.3618 | 0.3903 → 0.3851 |
| 1 | `bean_metzner_financial_stress_dropout` | 0.3305 → 0.3579 | 0.3122 → 0.3422 | 0.3205 → 0.3243 | 0.3211 → 0.3415 |
| 1 | `tinto_goal_commitment_engagement` | 0.2241 → 0.1926 | 0.2660 → 0.2156 | 0.1985 → 0.1008 | 0.2295 → 0.1697 |
| 1 | `moore_autonomy_engagement` | 0.2734 → 0.2643 | 0.2836 → 0.2675 | 0.2884 → 0.2643 | 0.2818 → 0.2654 |
| 1 | `garrison_coi_engagement` | 0.2884 → 0.3111 | 0.3290 → 0.3624 | 0.2848 → 0.3283 | 0.3007 → 0.3339 |
| 1 | `epstein_network_degree_engagement` | 0.3509 → 0.3438 | 0.3001 → 0.4108 | 0.2749 → 0.3101 | 0.3086 → 0.3549 |
| 1 | `kember_cost_benefit_engagement` | 0.2360 → 0.2455 | 0.2338 → 0.2453 | 0.2370 → 0.2038 | 0.2356 → 0.2315 |
| 1 | `gpa_dropout_correlation` | -0.1887 → -0.2276 | -0.1895 → -0.2441 | -0.1689 → -0.2192 | -0.1824 → -0.2303 |
| 1 | `engagement_gpa_correlation` | 0.5325 → 0.5430 | 0.5133 → 0.5460 | 0.5103 → 0.5170 | 0.5187 → 0.5353 |
| 4 | Dropout (%) | 82.60 → 74.80 | 81.60 → 75.90 | 84.90 → 75.40 | 83.03 → 75.37 |
| 4 | `tinto_conscientiousness_dropout` | -0.2256 → -0.2554 | -0.1575 → -0.2047 | -0.1673 → -0.2270 | -0.1835 → -0.2290 |
| 4 | `bandura_self_efficacy_engagement` | 0.2682 → 0.2993 | 0.2782 → 0.2732 | 0.2810 → 0.3142 | 0.2758 → 0.2956 |
| 4 | `rovai_self_regulation_engagement` | 0.3645 → 0.3990 | 0.4603 → 0.4189 | 0.3874 → 0.3753 | 0.4041 → 0.3977 |
| 4 | `bean_metzner_financial_stress_dropout` | 0.2437 → 0.3038 | 0.2449 → 0.2661 | 0.2370 → 0.3261 | 0.2419 → 0.2987 |
| 4 | `tinto_goal_commitment_engagement` | 0.2497 → 0.2217 | 0.3464 → 0.2349 | 0.2853 → 0.1716 | 0.2938 → 0.2094 |
| 4 | `moore_autonomy_engagement` | 0.2474 → 0.2509 | 0.3349 → 0.3035 | 0.2782 → 0.2332 | 0.2868 → 0.2625 |
| 4 | `garrison_coi_engagement` | 0.4765 → 0.5721 | 0.4126 → 0.5909 | 0.3863 → 0.5214 | 0.4251 → 0.5615 |
| 4 | `epstein_network_degree_engagement` | 0.6000 → 0.7128 | 0.5987 → 0.6470 | 0.5975 → 0.6180 | 0.5987 → 0.6593 |
| 4 | `kember_cost_benefit_engagement` | 0.2067 → 0.2727 | 0.2531 → 0.2095 | 0.2358 → 0.2204 | 0.2319 → 0.2342 |
| 4 | `gpa_dropout_correlation` | -0.2930 → -0.4468 | -0.2707 → -0.3938 | -0.2727 → -0.3932 | -0.2788 → -0.4113 |
| 4 | `engagement_gpa_correlation` | 0.5876 → 0.6550 | 0.5584 → 0.6421 | 0.5598 → 0.6172 | 0.5686 → 0.6381 |

On `c11fd64`, the three four-term runs recorded no backward phase
transitions in term one. Term two recorded 341, 300 and 346 transitions
(mean 329). A student can contribute more than one event. This limits the
[single-term recovery observation](../ENGAGEMENT_EVIDENCE.md) to its
original horizon.

### Validation across base rates

The table counts failures in the 75 four-term training runs per model,
comparing the [archives at c11fd64](https://github.com/theaiagent/SynthEd/tree/c11fd64/docs/measurements)
(measured on `7ab0d51`) with the [training archives at 958e65f](https://github.com/theaiagent/SynthEd/tree/958e65f/docs/measurements).

| Check | Enrollment | Permanent withdrawals |
|---|---:|---:|
| Goal commitment and engagement | 0 → 15 | 0 → 7 |
| Intrinsic motivation vs. amotivation | 0 → 15 | 1 → 15 |
| Phase distribution | 35 → 24 | 60 → 55 |
| Early attrition | 0 → 0 | 1 → 3 |
| Engagement trajectory divergence | 0 → 0 | 1 → 0 |
| Dropout rate | 75 → 75 | 65 → 62 |

On `9128e80`, all failures in the first two rows occurred at seed 45.
That cohort appears at all 15 base rates and all observations are included.
On the independent seeds 142–146, each model had one failed one-term
motivation check (seed 146), previously zero.

### Additional four-term cohorts

We also paired 20 default enrollment cohorts outside training (seeds
61001–61020) at each of N=500 and N=1,000. At N=500 the goal commitment
check failed 1 → 0 times, the motivation comparison 2 → 1 times and
conscientiousness vs. dropout 2 → 0 times. The association between goal
commitment and engagement nevertheless weakened. Mean r fell from 0.241
to 0.150 at N=500 and from 0.237 to 0.153 at N=1,000. At N=500 the
associations of engagement with Community of Inquiry (0.41 → 0.56)
and network degree (0.48 → 0.65) strengthened, as did the negative
association of GPA with dropout (−0.30 → −0.41). These are descriptive
comparisons of simulated cohorts.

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
and the [term-start archive](https://github.com/theaiagent/SynthEd/blob/c11fd64/docs/measurements/dropout-horizons.json). Each grid uses the same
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

These historical checks used the lookups at `7ab0d51`. Seven existing
tests passed with their original seeds, target ranges and tolerances. These checks are separate from the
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
