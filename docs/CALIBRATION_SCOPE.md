# Calibration scope and identifiability

This experiment addresses [#260](https://github.com/theaiagent/SynthEd/issues/260).
No objectives, default coefficients, trial budgets, thresholds or weights
changed. Keep the hand-set defaults. The archived knee points are historical
experiments. They do not determine the shipped model.

## A floor can meet the GPA target

The [24 one-term runs](measurements/calibration-scope.json) on
[`d69bc6d`](https://github.com/theaiagent/SynthEd/commit/d69bc6d904b74255dbd1114f5d6014d65fa11077)
use matched seeds. Every arrow reads **legacy → current default**.
The left side has `model_enrollment=False` and reproduces all 12 runs on
`f8d5383` exactly. The right side has `model_enrollment=True`, the default
for new runs since [#327](https://github.com/theaiagent/SynthEd/pull/327).
Repeating all 24 cases on `43ab6ed` gave the same results as `d69bc6d`.
The [change to population draws](RATE_CHANGES.md) came later. Pin the
revision to reproduce the numbers in these tables.

The first table covers 500 students, 14 weeks and three grade floors.
Rates are proportions. Pass and distinction use all course registrations
with an outcome, including withdrawals in the denominator. The separate
[grading comparison](ENGAGEMENT_EVIDENCE.md#absolute-grading-among-enrollments-with-a-final)
uses retained registrations with an observed final. Engagement covers
students retained with recorded engagement history.
Means weight the three seeds equally and use unrounded observations.

| Floor | Seed | Dropout | GPA | Engagement | Pass | Distinction |
|---:|---:|:---|:---|:---|:---|:---|
| 0.30 | 42 | 0.2480 → 0.2120 | 2.5667 → 2.5667 | 0.1995 → 0.1952 | 0.1034 → 0.1034 | 0.0055 → 0.0055 |
| 0.30 | 7 | 0.2320 → 0.2020 | 2.5725 → 2.5725 | 0.1786 → 0.1758 | 0.0690 → 0.0690 | 0.0099 → 0.0099 |
| 0.30 | 123 | 0.2880 → 0.2540 | 2.5641 → 2.5641 | 0.1776 → 0.1744 | 0.0846 → 0.0846 | 0.0084 → 0.0084 |
| 0.30 | Mean | 0.2560 → 0.2227 | 2.5678 → 2.5678 | 0.1852 → 0.1818 | 0.0856 → 0.0856 | 0.0079 → 0.0079 |
| 0.45 | 42 | 0.2480 → 0.2120 | 2.8738 → 2.8738 | 0.1995 → 0.1952 | 0.2389 → 0.2423 | 0.0760 → 0.0760 |
| 0.45 | 7 | 0.2320 → 0.2020 | 2.8784 → 2.8784 | 0.1786 → 0.1758 | 0.2085 → 0.2120 | 0.0563 → 0.0563 |
| 0.45 | 123 | 0.2880 → 0.2540 | 2.8718 → 2.8718 | 0.1776 → 0.1744 | 0.1964 → 0.2006 | 0.0748 → 0.0748 |
| 0.45 | Mean | 0.2560 → 0.2227 | 2.8747 → 2.8747 | 0.1852 → 0.1818 | 0.2146 → 0.2183 | 0.0690 → 0.0690 |
| 0.55 | 42 | 0.2480 → 0.2120 | 3.0786 → 3.0786 | 0.1995 → 0.1952 | 0.1218 → 0.1314 | 0.2533 → 0.2539 |
| 0.55 | 7 | 0.2320 → 0.2020 | 3.0823 → 3.0823 | 0.1786 → 0.1758 | 0.1120 → 0.1204 | 0.2077 → 0.2085 |
| 0.55 | 123 | 0.2880 → 0.2540 | 3.0769 → 3.0769 | 0.1776 → 0.1744 | 0.1139 → 0.1209 | 0.2068 → 0.2082 |
| 0.55 | Mean | 0.2560 → 0.2227 | 3.0793 → 3.0793 | 0.1852 → 0.1818 | 0.1159 → 0.1242 | 0.2226 → 0.2235 |

At each floor, mean dropout fell from 0.2560 to 0.2227 when enrollment
modeling was enabled. Final-week behavioral decisions are pending at the
reporting date. These students receive grades and still count as enrolled,
which also changes the group used for mean final engagement.

Let q be the mean of student-level raw quality averages, giving equal
weight to each student with at least one graded item. For these runs,
mean transcript GPA equals 4 × (q + floor × (1 − q)).
Solving for a GPA of 3.03 gives an implied floor of 0.526268, 0.524351
and 0.527120 for seeds 42, 7 and 123 (mean 0.525913). This is a diagnostic
identity. None of those values was installed. A one-term GPA fit alone
does not identify behavioral mechanisms. Course outcomes move even when
dropout and final engagement stay fixed. A separate carry-over path can
change behavior in later terms, so this identity is conditional on the
same raw-quality histories.

For a new study, separate grading policy from behavioral fitting. Report
the raw score distribution and course outcomes alongside dropout before
choosing another objective. Do not give a Pareto knee a behavioral
interpretation solely because two target means can be matched.

## Reference population and timing

Local [OULAD](https://doi.org/10.1038/sdata.2017.171) tables were joined on
module, presentation and student. The unit is one registration. There
were 10,156 Withdrawn labels among 32,593 registrations, or 31.16%, across
presentations lasting 234 to 269 days. Of those labels, 2,676 were dated
before day zero, 413 on day zero and 93 had no unregistration date. Nine
records with a date carried a Fail label. The following descriptive counts
retain the outcome label and flag the date discrepancies.

| Convention | Numerator | Denominator | Share |
|---|---:|---:|---:|
| Whole presentation, all labeled withdrawals | 10,156 | 32,593 | 31.16% |
| Exclude dated Withdrawn labels through day 0, keep undated labels | 7,067 | 29,504 | 23.95% |
| Known withdrawals on days 1–98, same denominator | 4,143 | 29,504 | 14.04% |
| Days 1–98, also exclude 93 undated withdrawals from denominator | 4,143 | 29,411 | 14.09% |

The 29,504 registrations include eight dated Fail labels through day 0.
Days 1–98 are a 14-week comparison convention. The numerator omits
events of unknown date. Neither denominator
establishes actual day-zero participation. The simulator starts with active
students and can record later returns. It has no pre-start withdrawal
process. Keep the stored 0.312 as a historical comparison only. A new
institutional benchmark needs a defined population, follow-up duration
and observable registration state. Avoid using this same reference to
claim validity for 14 weeks or several terms.

The 173,739 numeric assessment rows give 3.031983 after conversion to the
four-point scale. In contrast, `extract_targets` gives 2.911 by averaging
within registration before averaging across registrations with scores
(SD 0.655 on that scale).
It uses neither assessment weights nor the banked flag. Both quantities
are proxies and neither is an observed final transcript GPA.

## Sampling and loss

The following weighted squared relative errors use the original
`TraitCalibrator` weights of 0.40, 0.40 and 0.20, the extracted references
0.3116, 2.911 and 0.6079, and 200 students per run. Each comparison uses
a matched seed and reads **legacy → current default**. The weights are
modeling assumptions.

| Floor | Seed | Dropout contribution | GPA contribution | Engagement CV contribution |
|---:|---:|:---|:---|:---|
| 0.45 | 42 | 0.015632 → 0.046814 | 0.000065 → 0.000065 | 0.008032 → 0.008199 |
| 0.45 | 7 | 0.015632 → 0.038443 | 0.000086 → 0.000086 | 0.010890 → 0.011899 |
| 0.45 | 123 | 0.015632 → 0.021120 | 0.000117 → 0.000117 | 0.028601 → 0.028592 |
| 0.45 | Mean | 0.015632 → 0.035459 | 0.000089 → 0.000089 | 0.015841 → 0.016230 |

The engagement term compares the CV of final engagement among finishers
with that of clicks per observed day among registrations with clicks.
Dividing by a mean does not harmonize observation windows or populations.
Keep the historical loss for replay. Before changing weights, align
observations and estimate between-cohort variability of each matched
quantity. These three seeds cannot establish an optimal weighting.

A multi-seed sensitivity screen does not make each optimizer evaluation a
multi-cohort estimate. A future search should evaluate each candidate on
the same training cohorts and keep re-evaluation and final validation
cohorts disjoint. Three training cohorts cost three simulations per trial
instead of one. Preserve the candidate front and seed-level losses before
making a stopping-rule comparison. No new optimization was run.

## Reproduction

The runs used four worker processes. See the [measurement record](measurements/README.md#model-assumption-studies)
for source hashes and versions. For each seed, call `run_simulation_with_overrides` with
`{"grading.grade_floor": floor}`, cohort size, seed, `PersonaConfig()`
and `calibration_mode=True`. Omit the enrollment override on `f8d5383`.
On `d69bc6d` and `43ab6ed`, pass `"model_enrollment": True` or `False`
explicitly. This experiment uses the default population independently
of the profile used for sensitivity screening. Use
`extract_targets(oulad_dir)` and `normalized_squared_error` for the three
loss terms. Use `studentInfo.final_result` for the withdrawal label and
`studentRegistration.date_unregistration` for timing. The files contain
aggregate results only.
