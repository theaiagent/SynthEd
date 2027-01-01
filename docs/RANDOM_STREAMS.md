# Random streams and peer influence

Population generation now draws employment, family and disability magnitudes
even when the corresponding flag is false. See [the prevalence comparison](RATE_CHANGES.md)
for the current rule. The historical measurements below predate that change
and use the permanent-withdrawal model.

The comparison separates two changes from [#241](https://github.com/theaiagent/SynthEd/issues/241) and [#258](https://github.com/theaiagent/SynthEd/issues/258). The first assigns distinct streams under one root seed to the simulation and OULAD export, keeping the original persona draws. Student streams use a stable label and an absolute week. Network draws use their own weekly stream. The second changes the peer model. See the [peer model](THEORY.md) and the [replay conditions](GUIDE.md#student-ids-differ-between-runs).

For the same 20 seeds, the largest mean dropout change from the baseline was −1.03 percentage points at 500 students over one semester. Three of the 36 exploratory intervals exclude zero. The evidence does not support attributing every change to seed noise. No model coefficient, decision threshold or validation tolerance was adjusted.

## Registration draws

With enrollment enabled, a phase 4 decision at the end of a full term
uses a separate `SeedSequence` path under the run seed. The path is
`(REGISTRATION, *student_key, weeks_elapsed)`, with `REGISTRATION = 5`.
The student key follows the [same identity rules](GUIDE.md#student-ids-differ-between-runs)
as weekly behavior. The elapsed week includes previous terms and absences.
At 14 weeks per term the first two decisions use weeks 14 and 28.

A draw below the student's entry risk schedules a missed registration.
Reading that risk as a per-term probability is a modeling assumption.
A final-week phase 5 decision always schedules a miss. Partial terms and
runs with enrollment disabled make no registration draw. This stream
does not advance weekly, network or export draws. Changes in who returns
can still affect later peer interactions.

## Outcomes by seed

Each cell shows **dropout / mean cumulative GPA / mean final engagement**. Dropout uses the starting cohort. GPA includes everyone with at least one graded item, including students who later left. Engagement uses retained students with a recorded history. These groups can differ across runs. The mean weights each of the three seeds equally.

All stages used four courses, 14 weeks per semester and the same default simulation settings. Validation ran on every cohort. The streams stage keeps the sequential peer update. The final stage orders network inputs by display ID and reads engagement and dropout phase from a shared snapshot taken just before the peer updates.

| N | Semesters | Seed | Main | Streams | Streams + peers |
| ---: | ---: | ---: | --- | --- | --- |
| 500 | 1 | 42 | 32.00% / 2.8643 / 0.1872 | 29.80% / 2.8713 / 0.1932 | 30.00% / 2.8717 / 0.1948 |
| 500 | 1 | 7 | 31.80% / 2.8743 / 0.1744 | 29.00% / 2.8811 / 0.1756 | 29.60% / 2.8812 / 0.1768 |
| 500 | 1 | 123 | 34.40% / 2.8628 / 0.1940 | 35.40% / 2.8711 / 0.1811 | 36.40% / 2.8705 / 0.1809 |
| 500 | 1 | **Mean** | 32.73% / 2.8672 / 0.1852 | 31.40% / 2.8745 / 0.1833 | 32.00% / 2.8745 / 0.1841 |
| 500 | 4 | 42 | 74.00% / 2.8463 / 0.1370 | 74.20% / 2.8542 / 0.1285 | 73.80% / 2.8549 / 0.1328 |
| 500 | 4 | 7 | 77.00% / 2.8584 / 0.1512 | 75.40% / 2.8637 / 0.1558 | 75.60% / 2.8640 / 0.1652 |
| 500 | 4 | 123 | 74.40% / 2.8502 / 0.1804 | 78.80% / 2.8536 / 0.1599 | 79.40% / 2.8538 / 0.1635 |
| 500 | 4 | **Mean** | 75.13% / 2.8516 / 0.1562 | 76.13% / 2.8572 / 0.1481 | 76.27% / 2.8576 / 0.1538 |
| 1000 | 1 | 42 | 30.90% / 2.8696 / 0.1707 | 29.80% / 2.8718 / 0.1782 | 30.60% / 2.8718 / 0.1785 |
| 1000 | 1 | 7 | 33.40% / 2.8680 / 0.1662 | 32.10% / 2.8705 / 0.1606 | 32.30% / 2.8708 / 0.1629 |
| 1000 | 1 | 123 | 35.10% / 2.8743 / 0.1739 | 34.10% / 2.8780 / 0.1766 | 34.30% / 2.8781 / 0.1799 |
| 1000 | 1 | **Mean** | 33.13% / 2.8706 / 0.1702 | 32.00% / 2.8734 / 0.1718 | 32.40% / 2.8736 / 0.1738 |
| 1000 | 4 | 42 | 77.30% / 2.8507 / 0.1245 | 74.80% / 2.8525 / 0.1248 | 74.90% / 2.8525 / 0.1228 |
| 1000 | 4 | 7 | 77.30% / 2.8500 / 0.1507 | 76.20% / 2.8527 / 0.1409 | 76.30% / 2.8532 / 0.1493 |
| 1000 | 4 | 123 | 76.70% / 2.8564 / 0.1551 | 78.20% / 2.8592 / 0.1525 | 78.10% / 2.8597 / 0.1606 |
| 1000 | 4 | **Mean** | 77.10% / 2.8524 / 0.1434 | 76.40% / 2.8548 / 0.1394 | 76.43% / 2.8551 / 0.1442 |

## Variation across 20 matched seeds

Each stage has 80 simulation runs across four settings. Each setting uses the same 20 seeds (0 through 17, 42 and 123), including the three above. The unit of replication is a seed. Each cell gives the mean paired change and its 95% Student t interval. Dropout changes use percentage points (pp). GPA and engagement use their original scales. The middle contrast isolates the added peer change with the new streams held fixed.

| Contrast | N | Semesters | Dropout (pp) | GPA | Engagement |
| --- | ---: | ---: | --- | --- | --- |
| Streams − main | 500 | 1 | -1.050 [-2.146, +0.046] | +0.00113 [-0.00103, +0.00329] | -0.00128 [-0.00616, +0.00361] |
| Streams − main | 500 | 4 | -0.410 [-1.332, +0.512] | +0.00117 [-0.00076, +0.00310] | -0.00067 [-0.00953, +0.00820] |
| Streams − main | 1000 | 1 | -0.365 [-1.126, +0.396] | -0.00053 [-0.00254, +0.00148] | +0.00086 [-0.00185, +0.00357] |
| Streams − main | 1000 | 4 | -0.205 [-0.829, +0.419] | -0.00020 [-0.00180, +0.00140] | +0.00299 [-0.00153, +0.00750] |
| Peers added | 500 | 1 | +0.020 [-0.236, +0.276] | +0.00008 [-0.00020, +0.00035] | **+0.00118 [+0.00022, +0.00213]** |
| Peers added | 500 | 4 | +0.130 [-0.096, +0.356] | +0.00012 [-0.00027, +0.00050] | +0.00471 [-0.00102, +0.01044] |
| Peers added | 1000 | 1 | +0.135 [-0.107, +0.377] | +0.00025 [-0.00004, +0.00054] | +0.00070 [-0.00023, +0.00163] |
| Peers added | 1000 | 4 | -0.120 [-0.272, +0.032] | **+0.00031 [+0.00003, +0.00060]** | +0.00019 [-0.00401, +0.00438] |
| Combined − main | 500 | 1 | **-1.030 [-2.049, -0.011]** | +0.00120 [-0.00104, +0.00345] | -0.00010 [-0.00481, +0.00461] |
| Combined − main | 500 | 4 | -0.280 [-1.204, +0.644] | +0.00129 [-0.00078, +0.00335] | +0.00404 [-0.00682, +0.01491] |
| Combined − main | 1000 | 1 | -0.230 [-0.974, +0.514] | -0.00027 [-0.00226, +0.00172] | +0.00156 [-0.00129, +0.00441] |
| Combined − main | 1000 | 4 | -0.325 [-0.888, +0.238] | +0.00011 [-0.00153, +0.00175] | +0.00317 [-0.00222, +0.00857] |

3 of 36 intervals exclude zero (bold). This suggests a shift under the tested settings. The other intervals are compatible with seed variability.

An interval containing zero does not establish equivalence. The limits use the paired mean ± 2.093 × sample SD of paired differences / √20 (19 degrees of freedom, critical value rounded here). This treats seeds as independent replicates and assumes approximately normal paired differences. The intervals are exploratory, with no adjustment for multiple comparisons. The same seeds occur across settings, so the contrasts are dependent.

## Validation checks

Each run assessed 22 of 24 checks. Both backstory checks were unassessed. Every one-semester run failed `dropout_early_attrition`. Every four-semester run failed `dropout_rate` and `baulke_phase_distribution`. The table includes these failures and all seed-specific ones. Each cell shows **passes overall** and, in parentheses, **level 2 passes** for 20 runs. Level 2 includes the phase distribution check.

| N | Semesters | Main | Streams | Streams + peers |
| ---: | ---: | --- | --- | --- |
| 500 | 1 | 412/440 (258/260) | 408/440 (254/260) | 408/440 (254/260) |
| 500 | 4 | 392/440 (238/260) | 387/440 (233/260) | 385/440 (231/260) |
| 1000 | 1 | 418/440 (259/260) | 418/440 (259/260) | 417/440 (258/260) |
| 1000 | 4 | 399/440 (240/260) | 399/440 (240/260) | 398/440 (239/260) |

Across 80 runs, level 2 passes fell from 995 to 982 of 1,040. Phase distribution failures stayed at 40. Failures rose from 3 to 9 for intrinsic motivation versus amotivation, 1 to 5 for goal commitment and engagement, 0 to 2 for CoI and engagement and 0 to 2 for cost-benefit and engagement. Conscientiousness and dropout failures fell from 1 to 0. These are repeated checks on shared runs.

## Benchmark profile

The default benchmark is a separate one-semester profile with 1,000 students. Its expected dropout range remained 20–45%. The range check alone does not imply that every validation check passed. The profile was run at all three comparison seeds and at the new default seed 3. The mean excludes seed 3. Cells use the same dropout / GPA / engagement format as the first table.

| Benchmark seed | Main | Streams | Streams + peers |
| ---: | --- | --- | --- |
| 42 | 37.60% / 2.8633 / 0.1645 | 35.60% / 2.8659 / 0.1669 | 35.80% / 2.8668 / 0.1665 |
| 7 | 38.10% / 2.8670 / 0.1607 | 36.90% / 2.8616 / 0.1597 | 37.00% / 2.8621 / 0.1615 |
| 123 | 38.10% / 2.8658 / 0.1693 | 37.90% / 2.8631 / 0.1661 | 37.70% / 2.8628 / 0.1652 |
| **Mean** | 37.93% / 2.8654 / 0.1648 | 36.80% / 2.8636 / 0.1642 | 36.83% / 2.8639 / 0.1644 |
| 3 | 39.00% / 2.8634 / 0.1611 | 36.40% / 2.8647 / 0.1606 | 36.60% / 2.8653 / 0.1619 |

## Measurement details

The stream-only and peer model snapshots correspond to commits `17574c1` and `1ab327c`. Both use base revision `6b04d8164ed82e3266baf0a230d2e8c4834d1125`. For each source snapshot, the table gives the SHA-256 of a sorted JSON mapping from repository-relative paths starting with `synthed/` to SHA-256 file digests. The mapping covers all `.py` files, using forward slashes and default JSON spacing. All sources remained unchanged during measurement.

| Snapshot | Files | SHA-256 |
| --- | ---: | --- |
| Main | 85 | `0116eb22bc52a07a9b57305fbc21e6b90a6a8a275446184ff47de37a2ac567e0` |
| Streams | 86 | `8a1b84c1b8c6475d4293658302c028571801c14db96034b5e2e863ac25bff28c` |
| Streams + peers | 86 | `088ce6f13fcbfedb8310b152d270ead8200016a86d702479f993a2a3353afdd1` |

The environment used Python 3.14.11 on Windows 11 with NumPy 2.5.5, SciPy 1.18.1 and pandas 3.1.2. Each stage used three workers, with one numerical library thread per worker. The two extra baseline benchmark runs for seeds 7 and 123 ran serially using the same source and measurement code.

The default pipeline ran as `SynthEdPipeline(config=PipelineConfig(seed=seed,n_semesters=k,output_dir=None)).run(n_students=n)` with the values in the tables. The benchmark runs replaced only the default profile seed. The comparisons cover 240 pipeline runs and 12 profile runs.

A further 12 pipeline and four benchmark runs with the calibration and benchmark code in place reproduced the corresponding outcomes and validation records exactly. The source digest for this repeat was `f1c43ec5e83ed52c9dfac6334ce9c7c8b97cee903092076d55331d8fb575fb87`.

## Runtime cost

The student-week streams make a simulation about 19% slower. The table gives CPU seconds per calibration run (`run_simulation_with_overrides` with default parameters, one 14-week semester). Each cell is the median of five repeats in separate processes. The three revisions alternated, one process at a time.

| N | Seed | Main | Streams | Streams + peers | Total change |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 100 | 42 | 0.591 | 0.680 | 0.689 | +17% |
| 100 | 7 | 0.464 | 0.551 | 0.565 | +22% |
| 100 | 123 | 0.415 | 0.485 | 0.495 | +19% |
| 100 | **Mean** | 0.490 | 0.572 | 0.583 | **+19%** |
| 500 | 42 | 2.383 | 2.899 | 2.903 | +22% |
| 500 | 7 | 2.124 | 2.615 | 2.577 | +21% |
| 500 | 123 | 2.181 | 2.493 | 2.504 | +15% |
| 500 | **Mean** | 2.229 | 2.669 | 2.662 | **+19%** |

Nearly all the cost comes from creating one generator per student and week. The peer snapshot adds little. This measurement used Python 3.14.6 on a four-core Linux machine, unlike the outcome runs above. The absolute times and the ratio can differ on other hardware. Changed dropout also changes the number of simulated student-weeks.

## Sensitivity to student order and cohort membership

Each stage used 18 engine runs (three seeds, peers on and off, three list variants) with the default 0.003 unavoidable-withdrawal probability. The reference list held the first 200 of 201 generated students. We compared the original 200 students with the same individuals after reversing their order or adding the 201st student. Each cell shows **students with a changed final state (students whose dropout decision changed)**, in seed order 42 / 7 / 123. The comparison used one 14-week semester. Disabling peer effects removed both network formation and peer influence.

| Peer effects | Change | Main | Streams | Streams + peers |
| --- | --- | --- | --- | --- |
| Off | Reverse order | 200 (37) / 200 (52) / 200 (34) | 0 (0) / 0 (0) / 0 (0) | 0 (0) / 0 (0) / 0 (0) |
| Off | Add one student | 200 (35) / 200 (52) / 199 (43) | 0 (0) / 0 (0) / 0 (0) | 0 (0) / 0 (0) / 0 (0) |
| On | Reverse order | 200 (38) / 200 (40) / 200 (45) | 186 (2) / 183 (4) / 177 (3) | 0 (0) / 0 (0) / 0 (0) |
| On | Add one student | 200 (42) / 200 (43) / 199 (42) | 92 (0) / 183 (0) / 10 (0) | 75 (0) / 183 (1) / 7 (0) |

With the final model, reversing the list changed none of the 600 matched student states, with or without peer effects. Adding a student with peer effects enabled changed 265 of 600 final states and one dropout decision. A new student can change group membership, network sampling and later peer interactions. The comparison used unique display IDs. The positional fallback for ambiguous IDs cannot preserve personal streams under reordering.
