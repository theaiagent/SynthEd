# Score spread, grading modes and weekly engagement

On [revision f8d5383](https://github.com/theaiagent/SynthEd/commit/f8d5383), more than half of retained students in the 1,000-student runs ended exactly at their personal engagement floor on average. Among retained course enrollments with a final, the failure share ranged from 3.6% in exam-only grading to 45.3% in continuous grading with enrollment tracking on. The same student work was graded in all three modes.

These are model properties. The numerical mechanisms below remain **unverified assumptions**. The tables below preserve the historical measurements. The decisions for #251 items 3–5 supersede the earlier decisions to keep those rules. The changes are modeling assumptions without an empirical source.

## Current rules and open questions

| Item | Current assumption and evidence needed to change it |
|---|---|
| [#250](https://github.com/theaiagent/SynthEd/issues/250) · 1. Score spread | Keep the weighted score formulas and mean-only GPA target. The assignment and exam noise SDs after weighting are 0.0225 and 0.027 before clipping and penalties. No recorded graded score reached 0.90 in these runs. Validating spread needs a student-level transcript distribution with the same missing-grade and withdrawal rules. |
| #250 · 2. Thresholds | Keep the shared absolute pass and distinction thresholds of 0.64 and 0.73. They classify different quantities in different modes. A per-mode pair would require an institutional grading policy or matched outcomes for that mode. No mode-specific values are inferred from the observed shares. |
| [#251](https://github.com/theaiagent/SynthEd/issues/251) · 1. Floor | Keep the fixed lower bound. It is half the sum of self-regulation, commitment, efficacy and autonomy weighted by 0.15, 0.12, 0.10 and 0.08, with a disability adjustment when support is low. The engine bounds still apply. A student at the floor may have experienced adverse events. Estimating a time-varying floor requires repeated activity and exposure measurements. |
| #251 · 2. Submissions | Keep the engagement cap. The multiplier is 0.30 plus 0.30 times regulation, 0.20 times time management and 0.20 times conscientiousness. Conditional lateness probability is one minus time management. There is no calendar or workload term. Do not infer a target from a different submission definition. A matched study would need due dates, eligible registrations, submission timestamps and workload. |
| #251 · 3. Streak | Count consecutive misses by course and use the longest streak. Charge engagement and competence only in weeks with a new miss. This removes the dependence on course processing order and the repeated charge between deadlines. Phase triggers still read the persistent streak. See [missed work](THEORY.md#missed-work). |
| #251 · 4. Empty weeks | Apply no-grade erosion to competence and academic integration only when an active course had an assessment due. The historical tables include weeks with no opportunity to submit work. |
| #251 · 5. Shared decay | The earlier decision to restart the deduction every term is superseded. [Shared engagement decline](THEORY.md#shared-engagement-decline) now follows the run calendar, including absences. Tinto contributes only academic and social integration. A common time effect across terms remains an unsourced modeling assumption. |
| #251 · 6. Recovery | Keep conditional reverse transitions. None occurred in these twelve single-term runs. In [four-term runs](measurements/README.md#shared-engagement-decline) on `958e65f` (N=1,000, seeds 42, 7 and 123), reverse transitions began in term two. Of 2,464 such events, 2,432 (98.7%) occurred in the first two weeks of a term as engagement restarted. Constructed recovery cases in [the tests](../tests/test_coverage_boost.py) show these branches can execute. Between-term returns are distinct. Transition data would be needed to set defensible thresholds or remove branches. |

On [the revised model](measurements/README.md#missed-work), the direct
engagement charge in weeks without an assignment deadline was zero for
seeds 42, 7 and 123 (mean zero) in each enrollment mode at both N=200
and N=1,000. The total streak charge was positive in all twelve runs.
The tables below retain the earlier observations.

## Reproduction

Use `8177d9a` for the original population draws when reproducing these tables
with the included script. Later [changes to prevalence draws](RATE_CHANGES.md)
produce different cohorts at the same seeds.

The twelve runs on [`43ab6ed`](https://github.com/theaiagent/SynthEd/commit/43ab6ed) reproduced the original `f8d5383` aggregate records exactly with Python 3.14.11, NumPy 2.5.5 and SciPy 1.18.1. **On** means `model_enrollment=True`, the default for new runs since [#327](https://github.com/theaiagent/SynthEd/pull/327). **Off** means `model_enrollment=False`, the legacy setting. Tables without a mode column report values shared by both settings.

On the historical revision, run `python -m scripts.measure_engagement_evidence` from the repository root to reproduce the [aggregate run records](measurements/engagement-evidence.json). The twelve full pipeline runs include validation. Each covers 14 weeks with default settings except for cohort size, seed, enrollment mode and disabled file export. The observer wraps the existing phase step without drawing random numbers. All grading modes use copies of the same course records with default missing-score handling. Means weight the three seeds equally and use unrounded run values. The cohorts at the two sizes share seeds. These are descriptive results.

### Score spread

| N | Seed | Assignment mean | Assignment SD | Exam SD | GPA mean | GPA SD |
|---:|:---|---:|---:|---:|---:|---:|
| 200 | 42 | 0.503 | 0.087 | 0.075 | 2.874 | 0.166 |
| 200 | 7 | 0.501 | 0.093 | 0.080 | 2.868 | 0.167 |
| 200 | 123 | 0.496 | 0.092 | 0.081 | 2.861 | 0.163 |
| 200 | Mean | 0.500 | 0.091 | 0.079 | 2.868 | 0.165 |
| 1000 | 42 | 0.507 | 0.090 | 0.077 | 2.874 | 0.170 |
| 1000 | 7 | 0.505 | 0.088 | 0.078 | 2.870 | 0.170 |
| 1000 | 123 | 0.512 | 0.093 | 0.082 | 2.879 | 0.175 |
| 1000 | Mean | 0.508 | 0.091 | 0.079 | 2.874 | 0.172 |

These measures were identical across enrollment settings. Assignment and exam scores are rounded interaction qualities. GPA uses unrounded, floor-adjusted grades for every student with any graded item, including students who left. SD is the population standard deviation. No observed GPA fell below 2.0 or reached 3.5.

For comparison, [#250](https://github.com/theaiagent/SynthEd/issues/250) reports an OULAD GPA SD of 0.655 for per-registration means with scores. The separate [calibration study](CALIBRATION_SCOPE.md#reference-population-and-timing) reproduced this value with `extract_targets` on the [public tables](https://doi.org/10.1038/sdata.2017.171). The stored 0.75 uses assessment rows. Neither aggregate establishes a student transcript target.

### Absolute grading among enrollments with a final

| N | Enrollment | Seed | Mixed F | Mixed D | Exam F | Exam D | Continuous F | Continuous D |
|---:|:---|:---|---:|---:|---:|---:|---:|---:|
| 200 | Off | 42 | 18.2 | 17.7 | 2.0 | 42.4 | 45.8 | 5.4 |
| 200 | Off | 7 | 16.6 | 13.9 | 2.7 | 35.3 | 40.6 | 7.5 |
| 200 | Off | 123 | 19.8 | 17.5 | 4.0 | 32.8 | 49.2 | 4.0 |
| 200 | Off | Mean | 18.2 | 16.4 | 2.9 | 36.8 | 45.2 | 5.6 |
| 200 | On | 42 | 19.9 | 17.1 | 1.9 | 40.8 | 47.9 | 5.2 |
| 200 | On | 7 | 18.6 | 13.4 | 4.6 | 34.5 | 42.8 | 7.2 |
| 200 | On | 123 | 20.2 | 17.4 | 3.9 | 32.6 | 49.4 | 3.9 |
| 200 | On | Mean | 19.6 | 16.0 | 3.5 | 36.0 | 46.7 | 5.5 |
| 1000 | Off | 42 | 16.5 | 19.7 | 2.2 | 44.1 | 42.0 | 8.2 |
| 1000 | Off | 7 | 18.8 | 14.9 | 3.7 | 38.6 | 46.8 | 6.7 |
| 1000 | Off | 123 | 16.1 | 23.3 | 3.7 | 44.4 | 42.5 | 8.3 |
| 1000 | Off | Mean | 17.1 | 19.3 | 3.2 | 42.4 | 43.8 | 7.7 |
| 1000 | On | 42 | 18.3 | 18.9 | 2.6 | 42.4 | 44.1 | 7.8 |
| 1000 | On | 7 | 19.8 | 14.4 | 4.2 | 37.8 | 48.1 | 6.5 |
| 1000 | On | 123 | 17.2 | 22.6 | 3.9 | 43.5 | 43.8 | 8.1 |
| 1000 | On | Mean | 18.4 | 18.6 | 3.6 | 41.2 | 45.3 | 7.5 |

F and D are Fail and Distinction percentages. Each denominator counts retained **course enrollments** with an observed final in that course. A student can contribute more than once. Continuous grading ignores the final, but this comparison uses the same subset. The JSON includes counts for all retained courses as well. Including courses missing a final introduces automatic failures in mixed and exam-only grading.

### Activity and exposure

| N | Seed | First | All | Late | Weekly floor | Penalty | Empty | Reached 3+ |
|---:|:---|---:|---:|---:|---:|---:|---:|---:|
| 200 | 42 | 32.1 | 22.1 | 46.5 | 22.0 | 31.4 | 21.2 | 86.5 |
| 200 | 7 | 35.7 | 22.8 | 47.3 | 23.6 | 33.3 | 23.2 | 85.5 |
| 200 | 123 | 29.9 | 21.3 | 46.9 | 22.4 | 32.0 | 23.2 | 89.5 |
| 200 | Mean | 32.6 | 22.1 | 46.9 | 22.7 | 32.3 | 22.5 | 87.2 |
| 1000 | 42 | 32.8 | 22.5 | 49.5 | 18.5 | 32.0 | 21.8 | 86.5 |
| 1000 | 7 | 33.0 | 21.3 | 50.2 | 21.0 | 32.5 | 23.0 | 90.5 |
| 1000 | 123 | 32.4 | 22.3 | 49.0 | 18.9 | 31.8 | 22.2 | 87.7 |
| 1000 | Mean | 32.7 | 22.0 | 49.6 | 19.5 | 32.1 | 22.3 | 88.2 |

All columns are percentages and matched across enrollment settings. First and All divide submissions by active assignment slots at each course's first deadline and at all deadlines respectively. Late divides late flags by submissions. Weekly floor and Empty use recorded student-weeks. Empty means no assignment or exam scheduled in any active course. Penalty is the share of the direct streak charge applied in weeks with no assignment due, before engagement bounds. Reached 3+ counts entrants who reached at least phase 3.

### Engagement and progression

| N | Enrollment | Seed | Dropout | At floor | No submission | Phase 3–4 | Competence W1 | Competence W14 |
|---:|:---|:---|---:|---:|---:|---:|---:|---:|
| 200 | Off | 42 | 25.0 | 55.3 | 10.7 | 82.7 | 51.2 | 13.2 |
| 200 | Off | 7 | 25.0 | 59.3 | 9.3 | 80.7 | 49.9 | 13.1 |
| 200 | Off | 123 | 25.0 | 67.3 | 11.3 | 86.0 | 51.1 | 12.9 |
| 200 | Off | Mean | 25.0 | 60.7 | 10.4 | 83.1 | 50.7 | 13.1 |
| 200 | On | 42 | 20.5 | 56.6 | 11.3 | 78.0 | 50.8 | 12.5 |
| 200 | On | 7 | 21.5 | 60.5 | 8.9 | 77.1 | 49.7 | 12.9 |
| 200 | On | 123 | 24.0 | 67.8 | 11.2 | 84.9 | 50.8 | 12.7 |
| 200 | On | Mean | 22.0 | 61.6 | 10.5 | 80.0 | 50.4 | 12.7 |
| 1000 | Off | 42 | 25.9 | 51.8 | 10.9 | 81.9 | 51.4 | 15.2 |
| 1000 | Off | 7 | 26.2 | 60.8 | 10.2 | 87.4 | 50.9 | 13.4 |
| 1000 | Off | 123 | 27.2 | 53.4 | 9.5 | 83.4 | 51.9 | 15.1 |
| 1000 | Off | Mean | 26.4 | 55.4 | 10.2 | 84.2 | 51.4 | 14.6 |
| 1000 | On | 42 | 21.8 | 53.5 | 11.8 | 77.6 | 51.0 | 14.5 |
| 1000 | On | 7 | 22.9 | 61.1 | 10.0 | 83.7 | 50.8 | 13.0 |
| 1000 | On | 123 | 23.4 | 54.4 | 10.2 | 79.2 | 51.7 | 14.6 |
| 1000 | On | Mean | 22.7 | 56.3 | 10.6 | 80.2 | 51.2 | 14.0 |

All values are on a 0–100 scale. Dropout counts current departures among all entrants. With enrollment tracking on, a final-week behavioral decision is pending and the student receives grades. The other columns describe students retained at term close. They show the percentages exactly at the personal floor, with no submission, and ending in phase 3 or 4. The last two columns report mean competence times 100 after weeks 1 and 14 for that same retained group.
