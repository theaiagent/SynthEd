# Enrollment measurement record

## Reproduce the curves

Run from the repository root with Python 3.14.11, NumPy 2.5.5, SciPy 1.18.1
and uuid-utils 1.3.0. The experiments used five worker processes with one
BLAS thread each. The cohorts, base rates, requested interval and seed sets
were fixed in advance. They are experimental choices.

```bash
python scripts/measure_dropout_horizons.py --n-students 500 --seeds 42 43 44 45 46 --workers 5 --output output/dropout-horizons.json
python scripts/build_calibration_points.py output/dropout-horizons.json
```

Compare the 60 printed rows with `CALIBRATION_DATA`. The command only prints
the proposal. The pipeline always reads its own table. With matching rows,
run the independent check and the separate mechanism trace.

```bash
python scripts/measure_dropout_horizons.py --n-students 500 --seeds 142 143 144 145 146 --target-range 0.30 0.45 --workers 5 --curve-evidence output/dropout-horizons.json --output output/dropout-targeting-holdout.json
python -m scripts.diagnose_dropout_horizons --output output/enrollment-diagnostics.json
```

| Record | Units | Evidence |
|---|---|---|
| [Training curve](dropout-horizons.json) | 15 base rates × 5 seeds, 75 runs | 300 semester observations and 75 final validations |
| [Independent check](dropout-targeting-holdout.json) | 3 horizons × 5 different seeds, 15 runs | Actual lookup and final validation for every run |
| [Diagnostic trace](enrollment-diagnostics.json) | 5 training seeds, base 0.46 | Four terms, same model and separate mechanism observations |

The recorded git revision `8177d9a` is the parent of the working tree
with [aligned prevalence draws](../RATE_CHANGES.md). To reproduce these
runs use the changed factory and lookup in this revision. The first
75 runs supplied the new lookup. Repeating the grid with that lookup
installed reproduced all 75 run records exactly. The published training
and independent checks have the same full source manifest.
The SHA-256 digest of the model excluding only the generated lookup block
is `ccca806ef57e8d1202a9ffc68471608d0950b194fec281140e30c26d4b7a8b17`.
The [curve file](dropout-horizons.json) has normalized UTF-8 SHA-256
`30e9601e1fae65663069d65b322d96a3d8837f9a5a1c5b8e5802b76470adc866`.
Hashes normalize CRLF to LF. Regeneration at a different commit changes
the revision in the JSON and therefore the file hash. Check the source
manifest, dependencies, run identities and values separately.

A checkpoint contains only completed runs. The converter requires a complete
grid, valid manifests and consistent enrollment counts. A failed or
interrupted campaign cannot qualify a curve. Each lookup mean weights
seeds equally. Reusing each seed across base rates creates matched cohorts.
The four prefixes of one run are dependent. The [targeting results](../DROPOUT_TARGETING.md)
report the misses, repeated grid values and clamped estimates.

## Reading the evidence

`dropouts` counts the original cohort outside enrollment at term close.
`ever_left` counts students with any departure. `dropped` counts withdrawals
among actual entrants, the denominator for `conditional_dropout_rate`.
That fraction is null with zero entrants. Missed registrations create no
academic observations. GPA and perceived mastery include the most recent
observed academic state for students with evidence. Final engagement
includes term completers with observations. Standard deviations use the
population denominator. Course counts refer to registrations.

Every run retains its final validator rows. Correlation rows give the
coefficient, sample size, reported p-value and assessment status.
A displayed p-value of 0 can reflect rounding. The two backstory checks
were unassessed. The default reference is for a single term. Comparing
four terms with that reference cannot establish model fit. Targeted runs
check their requested interval. No threshold or reference was tuned.

We paired the 11 reported correlations per run with the corresponding
rows on [`8177d9a`](https://github.com/theaiagent/SynthEd/tree/8177d9a/docs/measurements)
by base rate or horizon, seed and test name. All 825 training and 165
independent pairs were assessed and kept their sign at the reported
precision. In training, 17 checks moved from failed to passed and 15
from passed to failed. In the independent runs one moved from passed to
failed. The repeated seeds make these comparisons dependent.

## Targeting regression checks

Seven existing tests on `2e9dd46` used the new lookups with their original
seeds, target ranges and tolerances. These checks are separate from the
independent runs with seeds 142–146. Values are percentages of the initial
cohort. Means use the unrounded fractions.

| Permanent withdrawals, N=500 | Seed 47 | Seed 48 | Seed 49 | Mean |
|---|---:|---:|---:|---:|
| 1 term | 37.4 | 35.6 | 34.8 | 35.93 |
| 2 terms | 39.4 | 35.8 | 36.8 | 37.33 |
| 4 terms | 35.4 | 35.0 | 35.4 | 35.27 |

The three two-term interim checks with permanent withdrawals used N=200.
For seeds 42, 7 and 123, cumulative dropout was 15.5%, 10.0% and 14.0%
after term one and 41.0%, 38.5% and 39.5% after term two. Each moved from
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
