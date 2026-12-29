# Matching students across prevalence settings

Changing an employment, family or disability rate used to change which
students consumed a draw for the corresponding magnitude. All later draws
could shift, including unrelated traits of the next student. The generator
now draws each magnitude for every student and stores zero when the trait
is absent. **Replaying an earlier seed produces a different cohort**, even
at unchanged default rates.

## Unrelated traits

For each seed, generate 500 students at the default rates and again with
one rate raised by 0.01. Each percentage compares students within the same
generator version, in original order with matching `display_id`. Arrows
show the old and new shares retaining **every unrelated attribute**.

| Rate | Change | Seed 42 | Seed 7 | Seed 123 | Mean |
|---|---|---:|---:|---:|---:|
| `employment_rate` | 0.69 → 0.70 | 56.2% → 100% | 94.8% → 100% | 33.0% → 100% | 61.33% → 100% |
| `has_family_rate` | 0.52 → 0.53 | 23.0% → 100% | 86.0% → 100% | 15.0% → 100% | 41.33% → 100% |
| `disability_rate` | 0.10 → 0.11 | 32.0% → 100% | 99.4% → 100% | 40.4% → 100% | 57.27% → 100% |

In seed order 42, 7, 123, the new generator added 5, 5 and 4 employment
cases, 4, 3 and 4 family cases, and 5, 7 and 3 disability cases. Existing
cases retained their magnitudes. The comparison excludes generated UUIDs,
the affected magnitude, derived engagement probability and dropout risk.
For family responsibility it also excludes financial stress and perceived
cost-benefit. For disability it also excludes digital literacy and time
management. See [the dependent attributes](GUIDE.md#comparing-prevalence-settings).
The test checks alignment at generation. It does not estimate statistical
bias or imply that simulated outcomes stay fixed.

The earlier [issue description](https://github.com/theaiagent/SynthEd/issues/256)
reported 95.4% for employment at seed 7 on an older revision. The baseline
here is `8177d9a` and the comparison above matched 474 of 500 students.

## Change to default populations

At unchanged default rates, the two versions share seeds but generate
different people. Both use `model_enrollment=True`, 14-week semesters
and no targeting. Dropout counts everyone outside enrollment at term
close. GPA covers students with a graded item. Engagement covers students
enrolled at term close with a recorded observation. The means weight each
seed equally before rounding, including separate averages of passed and
assessed validation counts.

| N | Terms | Seed | Dropout before → after | GPA before → after | Engagement before → after | Passed/assessed before → after |
|---:|---:|---|---:|---:|---:|---:|
| 200 | 1 | 42 | 20.50% → 29.00% | 2.8739 → 2.8653 | 0.1763 → 0.1861 | 21/22 → 18/22 |
| 200 | 1 | 7 | 21.50% → 24.00% | 2.8683 → 2.8902 | 0.1808 → 0.2141 | 20/22 → 21/22 |
| 200 | 1 | 123 | 24.00% → 23.50% | 2.8613 → 2.8636 | 0.1713 → 0.1767 | 18/22 → 19/22 |
| 200 | 1 | Mean | 22.00% → 25.50% | 2.8678 → 2.8730 | 0.1762 → 0.1923 | 19.67/22.00 → 19.33/22.00 |
| 200 | 4 | 42 | 78.00% → 76.50% | 2.8549 → 2.8555 | 0.1375 → 0.2320 | 19/22 → 18/22 |
| 200 | 4 | 7 | 70.50% → 70.00% | 2.8534 → 2.8738 | 0.1452 → 0.1691 | 21/22 → 20/22 |
| 200 | 4 | 123 | 77.00% → 77.50% | 2.8484 → 2.8472 | 0.2400 → 0.1256 | 17/22 → 18/21 |
| 200 | 4 | Mean | 75.17% → 74.67% | 2.8523 → 2.8588 | 0.1742 → 0.1756 | 19.00/22.00 → 18.67/21.67 |
| 500 | 1 | 42 | 21.20% → 27.40% | 2.8738 → 2.8739 | 0.1952 → 0.1906 | 19/22 → 21/22 |
| 500 | 1 | 7 | 20.20% → 23.20% | 2.8784 → 2.8769 | 0.1758 → 0.1791 | 20/22 → 21/22 |
| 500 | 1 | 123 | 25.40% → 24.20% | 2.8718 → 2.8581 | 0.1744 → 0.1692 | 21/22 → 20/22 |
| 500 | 1 | Mean | 22.27% → 24.93% | 2.8747 → 2.8697 | 0.1818 → 0.1796 | 20.00/22.00 → 20.67/22.00 |
| 500 | 4 | 42 | 71.20% → 74.40% | 2.8587 → 2.8612 | 0.1685 → 0.1862 | 19/22 → 20/22 |
| 500 | 4 | 7 | 73.60% → 71.80% | 2.8632 → 2.8587 | 0.1804 → 0.1679 | 20/22 → 21/22 |
| 500 | 4 | 123 | 75.00% → 74.40% | 2.8513 → 2.8422 | 0.1715 → 0.1366 | 20/22 → 20/22 |
| 500 | 4 | Mean | 73.27% → 73.53% | 2.8578 → 2.8540 | 0.1734 → 0.1636 | 19.67/22.00 → 20.33/22.00 |
| 1000 | 1 | 42 | 21.80% → 26.50% | 2.8742 → 2.8677 | 0.1764 → 0.1704 | 21/22 → 21/22 |
| 1000 | 1 | 7 | 22.90% → 23.80% | 2.8702 → 2.8707 | 0.1606 → 0.1749 | 20/22 → 21/22 |
| 1000 | 1 | 123 | 23.40% → 25.50% | 2.8789 → 2.8674 | 0.1717 → 0.1615 | 21/22 → 21/22 |
| 1000 | 1 | Mean | 22.70% → 25.27% | 2.8744 → 2.8686 | 0.1696 → 0.1689 | 20.67/22.00 → 21.00/22.00 |
| 1000 | 4 | 42 | 73.50% → 74.10% | 2.8565 → 2.8512 | 0.1469 → 0.1469 | 20/22 → 20/22 |
| 1000 | 4 | 7 | 74.50% → 73.10% | 2.8528 → 2.8522 | 0.1478 → 0.1392 | 20/22 → 20/22 |
| 1000 | 4 | 123 | 75.20% → 75.60% | 2.8596 → 2.8490 | 0.1646 → 0.1448 | 20/22 → 20/22 |
| 1000 | 4 | Mean | 74.40% → 74.27% | 2.8563 → 2.8508 | 0.1531 → 0.1436 | 20.00/22.00 → 20.00/22.00 |

One-term mean dropout rose at all three cohort sizes. Four-term changes
varied in direction across seeds and sizes. This comparison of three seeds
cannot establish a general effect on retention.

### Validation

Each column counts failures among nine runs per version at that horizon
(three sizes by three seeds). Only checks with a failure are listed.

| Check | One term before → after | Four terms before → after |
|---|---:|---:|
| `baulke_phase_distribution` | 0 → 0 | 5 → 8 |
| `dropout_early_attrition` | 9 → 9 | 0 → 0 |
| `dropout_rate` | 0 → 0 | 9 → 9 |
| `employment_rate` | 2 → 0 | 2 → 0 |
| `garrison_coi_engagement` | 0 → 0 | 0 → 1 |
| `gpa_dropout_correlation` | 1 → 0 | 0 → 0 |
| `kember_cost_benefit_engagement` | 1 → 0 | 1 → 0 |
| `sdt_intrinsic_vs_amotivation` | 2 → 3 | 2 → 1 |
| `tinto_conscientiousness_dropout` | 0 → 1 | 1 → 1 |
| `tinto_goal_commitment_engagement` | 2 → 2 | 2 → 0 |

Both backstory checks were unassessed throughout. After the change, all
200 students at four terms and seed 123 had zero final degree, making
`epstein_network_degree_engagement` unassessable. All other runs assessed
22 of 24 checks. The unchanged one-term dropout range does not cover the
four-term observation window. Phase 5 refers to the last attended term
and can include pending decisions. Its dropout reference is also an
imperfect comparison.

### Benchmark

The separate `default` profile used its own seed 3 and 1,000 students for
one term, with enrollment modeling enabled and no targeting. Dropout
changed from 26.5% to 31.2%, within the unchanged 20–45% expected range.
GPA changed from 2.8667 to 2.8547 and engagement from 0.1626 to 0.1589.
Both runs failed only `dropout_early_attrition` among assessed checks.

The subsequent [transactional distance correction](THEORY.md#scale-of-transactional-distance)
raised dropout from 31.2% to 41.3% on this same benchmark. The
[paired runs](measurements/distance-scale.json) used the same seed,
population settings and 20–45% expected range.

## Course outcomes

The [grading comparison](measurements/rate-grading.md) lists the affected
students for all 30 scenario and seed pairs in both enrollment modes.
Replaying the original cohorts through the updated pipeline reproduced
every original outcome and raw grade. The grading rules are unchanged.

## Sensitivity at matched endpoints

Each version ran the same 19 simulations with 200 students, one 14-week term
and enrollment enabled. The sweep uses the two existing endpoints per parameter
at each of three seeds, plus the baseline at seed 42. Slopes are changes in
dropout fraction per unit of the parameter. Ranks use all three seeds together.

| Parameter | Draws | 42 | 7 | 123 | Mean | Sample SD | 95% Student interval | Rank |
|---|---|---:|---:|---:|---:|---:|---|---|
| `financial_stress_mean` | Before | 0.4712 | 0.5821 | 0.5082 | 0.5205 | 0.0565 | [0.3803, 0.6608] | 1–2 |
| `financial_stress_mean` | Aligned | 0.6098 | 0.4712 | 0.5082 | 0.5297 | 0.0718 | [0.3515, 0.7080] | 1–2 |
| `self_regulation_mean` | Before | -0.4808 | -0.5609 | -0.5810 | -0.5409 | 0.0530 | [-0.6726, -0.4092] | 1–2 |
| `self_regulation_mean` | Aligned | -0.5008 | -0.5409 | -0.5409 | -0.5276 | 0.0231 | [-0.5850, -0.4701] | 1–2 |
| `has_family_rate` | Before | 0.0500 | -0.0300 | 0.1900 | 0.0700 | 0.1114 | [-0.2066, 0.3466] | unranked |
| `has_family_rate` | Aligned | 0.0400 | 0.0400 | 0.0400 | 0.0400 | 0.0000 | [0.0400, 0.0400] | 3 |

Across the family-rate endpoints (0.20 and 0.70), unrelated persona fields
matched for 0 of 200 students before and 200 of 200 after alignment at each
seed. The comparison excludes UUID, family responsibility level, financial
stress, perceived cost-benefit, base engagement probability and base dropout risk.
The change in dropout count across endpoints was +5, −3 and +19 before
alignment and +4 at every seed afterward. The aligned family slopes therefore
agree up to floating-point rounding. Their interval excludes zero and lies
below both leading magnitude intervals, so the unchanged rule assigns rank 3.
This coincidence in three cohorts gives no assurance of the same rank elsewhere.
The two leading intervals still overlap.

## Constant dropout in the small sensitivity test

The original one-parameter integration test varied only `dropout_base_rate` from
0.50 to 0.90 with N=10, seed 42 and 16 base rows. On `8177d9a`, the 48
design rows included three runs with zero departures, 21 with one and
24 with two. With the new cohort, all 48 rows had one departure. Both
versions used the identical design. Running each with one worker and
again with two gave identical ordered outputs within each version.

After the [distance correction](THEORY.md#scale-of-transactional-distance),
the same design produced dropout of 0.4 or 0.5. The regression test now
varies the base rate from 0.010 to 0.012. In this cohort every student's
risk stays at the 0.02 floor, so all 48 values are equal by construction.
Zero variance makes the index undefined. Both execution paths must reject
dropout with the same error message. This does not establish that the
parameter has no effect in larger populations. A separate two-parameter
case with 15 students still checks successful analysis and compares all
three results between sequential and parallel execution.

## Reproduction and limits

The baseline is [`8177d9a`](https://github.com/theaiagent/SynthEd/commit/8177d9a5bea972ee41d7b599db110aa7376ed190).
The first comparison changed only [the student factory](../synthed/agents/factory.py).
A third run set included the regenerated enrollment lookup. Its population
comparisons, simulation reports excluding timing, and benchmark range
checks matched the factory-only results exactly. These untargeted runs
never request the lookup. [Targeted runs](DROPOUT_TARGETING.md) require
separate evaluation.

Each of the three snapshots used 12 population generations (three seeds,
each at baseline and three single-rate increases), 18 full pipeline runs
with validation and one benchmark run. For population generation use a
fresh `StudentFactory(config=cfg, seed=seed)` for each `PersonaConfig`.
For the benchmark use `BenchmarkGenerator().generate("default")`. Run the
following grid at each snapshot.

```python
from synthed.pipeline import SynthEdPipeline
from synthed.pipeline_config import PipelineConfig

for n in (200, 500, 1000):
    for terms in (1, 4):
        for seed in (42, 7, 123):
            config = PipelineConfig(
                seed=seed, n_semesters=terms, model_enrollment=True, output_dir=None,
            )
            report = SynthEdPipeline(config=config).run(n_students=n)
```

The runs used Python 3.14.11, NumPy 2.5.5, SciPy 1.18.1 and uuid-utils 1.3.0.
Three worker processes ran the grid with one BLAS thread each. Source
digests follow the [package manifest procedure](measurements/README.md#model-assumption-studies)
over all 90 Python files under `synthed/`.

| Source | Manifest SHA-256 |
|---|---|
| `8177d9a` | `e296b0eaa06eecb632495db2e12283e1735130e02dcfc8b6cfd95a19341b0fc3` |
| Factory change only | `b18c4a0b30e2695649869a051d5a768879272215ce938a5186fae689ce36922b` |
| Factory and regenerated enrollment lookup | `2fd3e62f36bd57e4fb4e5a99c2994ed8634d6943cac7a57ee7b6ad9e3270e174` |
