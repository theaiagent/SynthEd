# Course grades after aligning the population draws

All 30 scenario and seed pairs in [the grading tests](../../tests/test_grading_characterization.py)
changed in **both** enrollment modes. The 60 old expectations passed on
`8177d9a` and failed after changing only the population generator. Running
the new code with the original populations restored every old course label
and raw grade exactly in all 60 cases. This isolates the change to the
cohort supplied to the simulation. The grading rules, seeds, N=20 per run
and absolute tolerance of `1e-12` stayed fixed.

## What changed

Previously the generator skipped a magnitude draw whenever employment,
family responsibilities or disability was absent. It now draws all three
magnitudes and uses only the applicable ones. Each earlier skipped draw
changes where later attributes start in the random stream.

- **Seed 42.** The first student had employment and family responsibilities
  but no disability. The additional severity draw at the end of that
  student's generation changed students 2–20. Student 1 retained the same
  attributes and had two indirect changes, described below.
- **Seeds 7 and 123.** Student 1 had no family responsibilities. Drawing
  that unused magnitude shifted the remaining attributes of student 1 and
  later students. All 20 generated profiles changed at each seed.

These results hold for the default and benchmark populations. The course
lists changed for 14, 15 and 17 of the 20 positions at seeds 42, 7 and 123
respectively (mean 15.33). The new cohorts also differ in assessment
participation and withdrawal. In the seven-week run, finals have yet to
occur. Changes there affect only enrollment counts and withdrawal labels.

### Why an unchanged student can get a different result

Both exceptions concern student 1 at seed 42. They occurred with enrollment
modeling both off and on.

- **Relative grading.** The raw EDU301 grade stayed at 0.337566. The graded
  course cohort grew from three students to five with enrollment off and
  six with it on. The T-score rose from 37.52 to 42.61 and 42.66,
  respectively. At the unchanged pass cutoff of 41, Fail became Pass.
  These small cohorts characterize the rule and are too small for stable
  estimates.
- **Continuous assessment.** Changed peers altered the weekly engagement
  history. The CS101 grade moved from 0.366245 to 0.374120 (Pass in both
  cases). MATH201 moved from 0.076369 to 0.369854 (Fail to Pass). In four
  diagnostic runs, disabling link formation for the old and new populations
  in each mode restored exact agreement between populations for this
  student's engagement history and all course outcomes.

## Counts across ten scenarios

Each seed contributes 200 student positions per mode across ten scenarios.
A position can change in both columns. The last column counts non-missing
course grades before and after the change. Means give each seed equal weight.

| Enrollment | Seed | Labels changed | Grades changed | Either changed | Recorded grades |
|---|---:|---:|---:|---:|---:|
| Off | 42 | 176 | 114 | 179 | 163 → 179 |
| Off | 7 | 186 | 121 | 186 | 140 → 170 |
| Off | 123 | 194 | 136 | 197 | 195 → 158 |
| Off | Mean | 185.33 | 123.67 | 187.33 | 166.00 → 169.00 |
| On | 42 | 176 | 118 | 179 | 181 → 194 |
| On | 7 | 187 | 131 | 187 | 173 → 172 |
| On | 123 | 194 | 139 | 197 | 201 → 161 |
| On | Mean | 185.67 | 129.33 | 187.67 | 185.00 → 175.67 |

## Affected student positions

Each number is the one-based student position within one run. A single
list applies to both modes. Where the lists differ, the order is **off / on**.
A dash means no changes. Labels include course count, withdrawals and
unassessed courses. A grade change includes a changed raw value or a grade
appearing or disappearing, matched by student position and course ID.
The [enabled fixture](../../tests/fixtures/enrollment_grading.json) and
the legacy expectations in the test retain full precision.

| Scenario | Seed | Different outcome sequence | Different recorded grades |
|---|---:|---|---|
| `default` | 42 | 2–9, 11–13, 15–20 | 2–3, 5–8, 10–11, 13, 15, 17, 19–20 |
| `default` | 7 | 1–17, 19–20 | 1, 4, 6–9, 11, 13–17, 19–20 / 1, 4, 6–11, 13–17, 19–20 |
| `default` | 123 | 1–20 | 1–4, 6, 8, 10–11, 13–20 |
| `benchmark` | 42 | 2–13, 15–20 | 2, 5–8, 10–11, 13, 15, 17, 19–20 |
| `benchmark` | 7 | 1–13, 15–17, 19–20 / 1–17, 19–20 | 1–2, 4, 6–9, 11, 13, 15–17, 19–20 / 1–2, 4, 6–11, 13–17, 19–20 |
| `benchmark` | 123 | 1–20 | 1–4, 6, 10–11, 13–20 / 1–4, 6, 8, 10–11, 13–20 |
| `relative` | 42 | 1–13, 15–20 | 2–3, 5–8, 10–11, 13, 15, 17, 19–20 |
| `relative` | 7 | 1–17, 19–20 | 1, 4, 6–9, 11, 13–17, 19–20 / 1, 4, 6–11, 13–17, 19–20 |
| `relative` | 123 | 1–20 | 1–4, 6, 8, 10–11, 13–20 |
| `dual_hurdle` | 42 | 2–13, 15–20 | 2–3, 5–8, 10–11, 13, 15, 17, 19–20 |
| `dual_hurdle` | 7 | 1–17, 19–20 | 1, 4, 6–9, 11, 13–17, 19–20 / 1, 4, 6–11, 13–17, 19–20 |
| `dual_hurdle` | 123 | 1–10, 12–18, 20 | 1–4, 6, 8, 10–11, 13–20 |
| `exam_eligibility` | 42 | 2–13, 15–20 | 2–3, 6–8, 10–11, 15, 17, 19–20 |
| `exam_eligibility` | 7 | 1–17, 19–20 | 6–9, 11, 13–14, 16–17, 20 |
| `exam_eligibility` | 123 | 1–20 | 1, 3–4, 6, 10–11, 13–20 |
| `exam_only` | 42 | 2–13, 15–20 | 2–3, 5–8, 10–11, 13, 15, 17, 19–20 |
| `exam_only` | 7 | 1–17, 19–20 | 1, 4, 6–9, 11, 13–17, 19–20 / 1, 4, 6–11, 13–17, 19–20 |
| `exam_only` | 123 | 1–10, 12–20 | 1–4, 6, 8, 10–11, 13–20 |
| `continuous` | 42 | 1–9, 11–13, 15–20 | 1–15, 17–20 |
| `continuous` | 7 | 1–17, 19–20 | 1–4, 6–9, 11–17, 19–20 / 1–4, 6–17, 19–20 |
| `continuous` | 123 | 1–20 | 1–4, 6, 8, 10–11, 13–20 / 1–4, 6, 8–11, 13–20 |
| `redistribute` | 42 | 2–13, 15–20 | 2–3, 5–8, 10–11, 13, 15, 17, 19–20 |
| `redistribute` | 7 | 1–17, 19–20 | 1, 6–9, 11, 13–14, 16–17, 19–20 / 1, 6–11, 13–14, 16–17, 19–20 |
| `redistribute` | 123 | 1–20 | 1–4, 6, 8, 10–11, 13–20 |
| `seven_weeks` | 42 | 2, 4–7, 9, 11–13, 15–18, 20 | – |
| `seven_weeks` | 7 | 1–10, 12, 15–20 | – |
| `seven_weeks` | 123 | 1–5, 7–10, 12–18, 20 | – |
| `two_semesters` | 42 | 2–13, 15–20 | 3, 5–6, 10, 17, 19–20 / 2–3, 5–7, 10–11, 13, 17, 19–20 |
| `two_semesters` | 7 | 1–17, 20 | 2, 6–9, 11, 13–17, 20 / 2, 4, 6–11, 13–17, 20 |
| `two_semesters` | 123 | 1–20 | 1, 3, 6, 8, 11, 14–19 / 1–3, 6, 8, 11, 14–19 |

## Reproduction

Use the ten configurations in `_SCENARIOS` and both values of
`model_enrollment`. Each run covers one 14-week term except `seven_weeks`
(seven weeks) and `two_semesters` (two 14-week terms, last attended state
per student). Compare the course outcomes from `_final_states` on the base
revision and after the generator change. For the paired replay, generate
the original 20 students with the same scenario and seed and supply them to
the updated simulation in place of the new batch. Match by `display_id`
and exclude only generated UUIDs. The replay also matched the ordered course
IDs, coursework, outcome reasons, dropout weeks and weekly engagement.

The 180 comparison runs and four peer diagnostics used Python 3.12.10,
NumPy 2.1.3, SciPy 1.13.1 and uuid-utils 0.14.1. SHA-256 for
`synthed/agents/factory.py` with LF line endings was
`305720a4067623284ce2efa393ed005107d2f64fda4ac0b97d012ae6e3a621a3`
before and `361f18c51e15493a4ee92c627214569c55be5a40f5015bf223deb44c8dd421b4`
after the change.
