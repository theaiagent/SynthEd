# SynthEd Calibration Methodology

> Reference document for the NSGA-II calibration pipeline.

## 1. Overview

The [calibration scope study](CALIBRATION_SCOPE.md) separates the grading
policy from behavioral fit, compares the populations behind the OULAD
references and reports weighted loss components by seed.

SynthEd screens 66 tunable simulation parameters spanning 13 prefixes (engine, theory anchors, grading, institutional, persona), then optimizes 20 against the scalar OULAD reference targets stored in `synthed/benchmarks/profiles.py`. Persona/institutional float fields are fixed to profile values; non-selected engine/theory/grading fields retain implementation defaults. (Note: the dashboard's "Engine Constants" panel exposes all 70 fields of the `EngineConfig` dataclass; only 15 of those are in the Sobol candidate set.)

```
Sobol Global Sensitivity Analysis → NSGA-II Multi-Objective Optimization → Cross-Seed Validation
```

This document records the method choices, current source behavior, and limits
of the versioned evidence. The NSGA-II CLI does not read OULAD CSVs, select a
held-out institutional cohort, install its saved candidates into production
defaults, or regenerate the dropout lookup table. Production targeting is a
separate operation described in [Dropout Targeting](DROPOUT_TARGETING.md).
Historical calibration summaries predate the workload and Kember corrections,
the three-seed screen, the [random stream and peer changes](RANDOM_STREAMS.md) and the cohort separation below.

## 2. Why Sobol Global Sensitivity Analysis?

### Purpose

Screening limits the dimension of the search under the configured budget.
The default Sobol analysis estimates how the expected output varies over the
parameter space, averaging over simulator randomness. The total-order index
(ST) includes a parameter's direct contribution and all its interactions.

Two of the 66 entries change only the outcome labels. For `grading.pass_threshold`
and `grading.distinction_threshold`, replacing just that parameter leaves the
three analyzed metrics unchanged, so their ST estimates are zero.

Earlier versions had 68 entries. `kember._TIME_DISCOUNT_FACTOR` and `gonzalez._DROPOUT_THRESHOLD` were removed because neither changed a simulation result ([#185](https://github.com/theaiagent/SynthEd/issues/185)). The exhaustion threshold that acts on dropout is `baulke._EXHAUSTION_THRESHOLD`, which is outside the screen. The Saltelli design depends on the number and order of parameters. A fixed seed cannot make the 66-entry design reproduce a 68-entry run.

### Why Sobol over alternatives?

| Method | Pros | Cons | Verdict |
|--------|------|------|---------|
| **[One-at-a-time](GUIDE.md#one-at-a-time-sensitivity)** | Signed full-range slope and variation across seeds | Misses interactions and curvature between endpoints | Compare parameters on the same scale |
| **Morris screening** | Efficient for large D | Qualitative (ranks, not quantifies); no interaction decomposition | Screening only |
| **Sobol (variance-based)** | Estimates total contribution including interactions | Requires N × (D + 2) simulations per seed | **Selected** |
| **FAST/eFAST** | Efficient for first-order | Poor interaction estimation for high D | Not suitable |

Sobol was selected because:
1. **Total-order indices (ST)** capture both direct effects and all interactions with other parameters — critical for an Agent-Based Model (ABM) with nonlinear theory module interactions
2. **Model-free** — no assumptions about functional form
3. **Quantitative** — provides numerical variance fractions, not just rankings
4. **Well-established** in ABM calibration literature (Ligmann-Zielinska et al., 2020; Ten Broeke et al., 2016)

### Saltelli Sampling Scheme

The Saltelli (2002) sampling scheme uses `calc_second_order=False`. For each
of N base rows, a block contains A, D hybrids and B. Hybrid ABⱼ takes column j
from B and all other columns from A. All K simulator seeds evaluate exactly the
same rows in the same order.

```
Design rows = n_samples × (D + 2)
Total simulations = K × n_samples × (D + 2)
```

Here D = 66. Each simulation provides dropout rate, mean engagement and mean
GPA. The three metrics share the simulation budget.

**Reference:** Saltelli, A. (2002). "Making best use of model evaluations to compute sensitivity indices." *Computer Physics Communications*, 145(2), 280-297.

### Parameter: `n_samples = 512`

| Mode | Students per simulation | Base rows | Rows per seed | Simulations at default seeds (42, 7, 123) |
|------|------------------------:|----------:|--------------:|------------------------------------------:|
| Full CLI | 500 | 512 | 34,816 | 104,448 |
| Quick CLI | 100 | 128 | 8,704 | 26,112 |
| Direct `SobolAnalyzer().run()` | 200 | 128 | 8,704 | 26,112 |

These budgets give no fixed precision or detection guarantee. Check the
intervals and ranking stability for the study at hand.

### Screening at the optimizer profile

The ordinary design varies eight population and five institutional inputs
that search later holds fixed. With `--screen-at-optimizer-profile`, the
screen omits those 13 coordinates from the design. Each row starts with the
optimizer's profile persona and uses the same fixed overrides as NSGA-II.
All 53 remaining parameters keep their original order and bounds. Full
selection still uses 20 parameters, quick selection 10, with the same
three mandatory slots. The option changes the question to sensitivity
conditional on that population distribution and institution. It cannot
measure interactions with the excluded inputs.

The optimizer uses runner defaults for the environment and for unsampled
grading settings. For example, its coursework and final weights are
40% and 60%, while the standalone default benchmark uses 30% and 70%
and a different coursework mix. The screen follows the optimizer.
The `grading.*` coordinates still vary. The CLI and the independent
Python screen accept this option. An implicit screen started inside
`NSGAIICalibrator.run()` retains the ordinary design.

For three seeds the optional screen takes 84,480 simulations in full mode
(`3 × 512 × 55`) and 21,120 in quick mode (`3 × 128 × 55`). These are
screening counts only. A fixed design seed cannot pair all coordinates
when the number of dimensions changes.

**Matched row check.** These results predate both the [population draw change](RATE_CHANGES.md)
and the [transactional distance correction](THEORY.md#scale-of-transactional-distance).
We repeated the comparison on `dfacd54` with
`model_enrollment=True` in every run, 100 students, one 14-week term,
one worker and seeds 42, 7 and 123. Within each context we varied only
(`engine._TD_EFFECT_FACTOR`, `grading.grade_floor`) between the two
corners shown. The left numbers use the ordinary runner defaults, the
right the default optimizer context. Each mean gives equal weight to
the seeds. This checks the simulation inputs and cannot establish a
ranking or the effect of either coordinate separately.

| Pair | Metric | Seed 42 | Seed 7 | Seed 123 | Mean |
| --- | --- | --- | --- | --- | --- |
| 0.01, 0.30 | Dropout | 23% → 29% | 27% → 33% | 34% → 34% | 28.00% → 32.00% |
| 0.01, 0.30 | GPA | 2.5508 → 2.5409 | 2.5560 → 2.5437 | 2.5382 → 2.5419 | 2.5483 → 2.5422 |
| 0.01, 0.30 | Engagement | 0.1723 → 0.1762 | 0.1712 → 0.1715 | 0.1786 → 0.1754 | 0.1740 → 0.1744 |
| 0.06, 0.55 | Dropout | 23% → 28% | 26% → 29% | 25% → 24% | 24.67% → 27.00% |
| 0.06, 0.55 | GPA | 3.0893 → 3.0726 | 3.1000 → 3.0939 | 3.0906 → 3.1024 | 3.0933 → 3.0896 |
| 0.06, 0.55 | Engagement | 0.2174 → 0.2447 | 0.2696 → 0.2790 | 0.2815 → 0.2675 | 0.2562 → 0.2637 |

Six direct optimizer-context calls and six ordinary calls established
the baseline. Repeating both sets with the updated analyzer reproduced
all seven metrics on each row (24 simulations total). The
[measurement record](measurements/screening-domain.json) includes the
unrounded results, settings, dependencies and source hashes. No optimization
or full Sobol ranking was run for this comparison.

### Cross-seed estimates

Changing a parameter can change how many random draws a simulation consumes.
Later draws can then differ even with a fixed simulator seed. Squaring the
within-seed difference between A and ABⱼ counts this noise as sensitivity.
The default estimator instead multiplies differences from distinct seeds.
It assumes independent simulator replicates conditional on the design and
independently sampled parameters. Under this assumption, the product targets
the squared difference in expected outputs.

For one metric, let Aₛ, Bₛ and ABⱼₛ denote the N outputs for seed s on the
corresponding rows. Let Zₛ concatenate Aₛ and Bₛ. Define the following quantities
for each unordered pair of distinct seeds s and t. The means run over N blocks.
The covariance uses all 2N paired observations with divisor 2N.

```
V(s,t)   = cov(Zₛ, Zₜ)
Tⱼ(s,t)  = mean((Aₛ − ABⱼₛ) × (Aₜ − ABⱼₜ)) / 2
Cⱼ(s,t)  = mean((Bₛ − ABⱼₛ) × (Bₜ − ABⱼₜ)) / 2

STⱼ =     Σ Tⱼ(s,t) / Σ V(s,t)
S1ⱼ = 1 − Σ Cⱼ(s,t) / Σ V(s,t)
```

The sums pool all pairs before division. With `contains_seed_noise=false`,
the cross products remove the within-seed noise term in expectation.
Estimates still vary across finite sets of seeds. For the first-order index (S1), B
and ABⱼ share only parameter j, so the complement estimates its main effect.
With three seeds the three pairs share observations and cannot be treated as
three independent estimates. Finite samples can give negative estimates or
values above one. The output preserves these values. A negative ST does not
establish a negative variance contribution or a direction of effect.

### Intervals and the single-seed option

With at least two seeds, each of 10,000 bootstrap replicates samples N whole
blocks with replacement, using the same indices across seeds. It recomputes
both numerators and the denominator. The 2.5th and 97.5th percentiles give
the conditional 95% limits. `s1_conf` and `st_conf` are half the respective
interval lengths. Read `st_low` and `st_high` for the actual ST limits because
the percentile interval can be asymmetric around the estimate.

An explicit single seed keeps the original estimator and sets
`contains_seed_noise=true`. Its interval uses 100 paired resamples and
`ST ± st_conf`. A positive lower limit can arise from the disturbance of
one random realization even when expected dropout stays constant.

All intervals are conditional on the observed design and simulator seeds.
Resampling blocks does not preserve the full quasi-random structure. These
intervals describe sensitivity to the blocks in hand, with no guarantee of
95% coverage for new designs or seeds, or simultaneous coverage across all
parameters.

### Parameter: `sobol_top_n = 20`

The CLI uses the dropout ST ranking. It excludes 8 `config.*` and 5 `inst.*` candidates, leaving exactly 53 eligible parameters, and selects 20 in full mode or 10 in quick mode. The ordinary screen starts from `PersonaConfig()` and runner defaults. The [optional profile screen](#screening-at-the-optimizer-profile) fixes those inputs before sampling.

#### Screening domain and profile limits

The built-in screen varies the 13 population and institutional parameters
that calibration subsequently fixes. Its ranking averages over their
ranges. It cannot establish the ordering at any one profile. An earlier
experiment in [#259](https://github.com/theaiagent/SynthEd/issues/259)
reported a group total effect for dropout of 0.633, 0.647 and 0.617
(mean 0.632) at seeds 42, 7 and 123, with 100 students and 128 base rows.
That estimate includes interactions. The reported intervals were wide,
approximately 0.46 to 0.83. Those measurements used an earlier model and
screen. They do not quantify the current profile's effect or show that a
different set of parameters would be selected.

The phase thresholds also vary independently. Their default order for
non-fit and transitions 1→2, 2→3 and 3→4 is 0.40 > 0.36 > 0.32 > 0.25.
Under independent uniform draws, this order holds in 31.54% of the
built-in domain and 15.40% of the default `auto_bounds()` domain.
The hard non-fit threshold reaches or exceeds the soft threshold in
40.00% and 39.06% of the respective domains. In that case the hard
condition already covers the low-engagement region where mastery can
trigger non-fit.

These are volumes of parameter space computed from the bounds. For each
possible 1→2 threshold, multiply the probability of a higher hard cutoff
by the probability that the two remaining cutoffs descend below it, then
average over the 1→2 range. The built-in screen fixes 1→2 at 0.36 and the
soft cutoff at 0.45. For the second comparison, average the probability
of a hard cutoff at or above each soft value. These calculations describe
the raw parameters before institutional scaling. They give no frequency
of student transitions. The [unit-scale limits](GUIDE.md#generated-bounds-on-a-unit-scale)
apply only to automatically generated ranges and leave this ordering
unconstrained.

At the default margin, three of 165 generated upper bounds changed from
1.05 to 1.00. We checked each of these parameters separately at both
endpoints using 200 students, one 14-week term, enrollment enabled and
seeds 42, 7 and 123. The seven metrics agreed at both endpoints for each
seed on both revisions. Together with the unmodified controls this took
42 simulations. Narrowing a range still changes the distribution of
sampled values and can change a sensitivity ranking.

**Force-included parameters.** The CLI ranks parameters by their effect on dropout. To retain parameters that can change mean GPA even when they rank low for dropout, it reserves three places in the search.

- `grading.grade_floor` — most direct GPA lever: `floor + (1-floor) * quality`
- `engine._ASSIGN_GPA_WEIGHT` — prior GPA influence on assignment quality
- `engine._EXAM_GPA_WEIGHT` — prior GPA influence on exam quality

Full mode fills the other 17 places from the Sobol ranking for a total of 20 parameters. Quick mode fills seven for a total of ten. These budgets are operational choices.

Selection uses descending **unrounded, signed dropout ST**. Rounding is for
display only. A selected row with `interval_includes_zero=true` has an ST
interval containing zero, including equality at either end. It retains its
place in the search. The flag describes uncertainty and does not establish
that the effect is zero.

> **Note:** This force-include set is specific to the current SynthEd grading formula and OULAD calibration target. The authoritative list is maintained in `run_calibration.py::GPA_FORCE_INCLUDE`. If the engine's grading model is refactored or alternative institutional profiles with different GPA calculation strategies are introduced, this list should be reviewed for applicability.

Earlier versions also reserved a place for `grading.pass_threshold`. It changes
course outcomes while leaving dropout, mean GPA and mean engagement unchanged.
Neither objective nor any constraint therefore determines the threshold in
archived solutions. The threshold remains in the Sobol screen and is subject to
the same ranking rule as other unforced candidates.

ST includes interactions involving a parameter. Summing ST values can count the
same interaction more than once; it is not cumulative explained variance. The
CLI implements neither the previously described 90% cumulative-ST gate nor an
automatic dimension increase. The literature references in §8 provide background,
not evidence that this selection captures a specified share of simulator variance.

## 3. Why NSGA-II Multi-Objective Optimization?

### Purpose

Find engine constant values that simultaneously minimize:
1. **Dropout error:** |achieved_dropout - target_dropout| where target_dropout = 0.312 (stored profile reference)
2. **GPA error:** |achieved_gpa - target_gpa| where target_gpa = 3.03 (stored profile reference)

subject to constraints:
- engagement ≥ 0.1 (hard floor on the mean final engagement of retained students; the value is an assumption without an empirical source, and engagement has no target of its own)
- dropout_rate ∈ [0.20, 0.45] (feasibility range)

### Why NSGA-II over alternatives?

| Method | Pros | Cons | Verdict |
|--------|------|------|---------|
| **Grid search** | Exhaustive | Curse of dimensionality: 10^20 grid points for 20D | Infeasible |
| **Bayesian (TPE/GP)** | Surrogate-based search | Requires a different search design | Not evaluated here |
| **NSGA-II** | Native multi-objective; constraint handling; well-studied convergence | Requires population-level evaluation budget | **Selected** |
| **NSGA-III** | Better for 3+ objectives | Overkill for 2 objectives; similar cost | Unnecessary |
| **MOEA/D** | Good decomposition | Less intuitive knee-point selection | No advantage |

NSGA-II was selected because:
1. **Native bi-objective optimization** — produces a Pareto front of non-dominated solutions
2. **Constraint handling** via feasibility-first tournament selection
3. **Knee-point selection** — the geometric knee provides the implemented compromise rule, not a statistical optimality guarantee
4. **Well-established** in simulation calibration (Deb et al., 2002; Deb & Jain, 2014)

### Implementation

We use Optuna's `NSGAIISampler` with ask/tell API for batch parallelism:

```python
sampler = NSGAIISampler(seed=seed, population_size=pop_size,
                       constraints_func=constraints_func)
study = optuna.create_study(
    directions=["minimize", "minimize"],  # dropout_error, gpa_error
    sampler=sampler,
)
```

**Reference:** Deb, K., Pratap, A., Agarwal, S., & Meyarivan, T. (2002). "A fast and elitist multiobjective genetic algorithm: NSGA-II." *IEEE Transactions on Evolutionary Computation*, 6(2), 182-197.

### Measured quantities and effective overrides

The shared runner obtains these values from `simulation_summary`:

- Dropout is all departures divided by the original cohort, including unavoidable
  withdrawals.
- Mean GPA is mean `cumulative_gpa` among students with at least one graded item,
  including students who later withdrew. Transcript GPA applies
  `grade_floor + (1 - grade_floor) × raw_quality`, then the GPA scale. It differs
  from raw `perceived_mastery`, which theory modules use, and from the raw
  course grade. Default grade floor is **0.45**; absolute classification
  applies the floor to the course grade separately.
- Mean final engagement is computed over **retained students** using their last
  observed engagement; this aggregate excludes dropouts. A run with no retained student has no
  mean engagement and a run with no graded item has no mean GPA: the runner returns `None`,
  never 0.0. Sobol analysis then stops with `InvalidSobolMetricError`; `TraitCalibrator` and
  NSGA-II record that trial as failed, log it and leave it out of the search (the result's
  `n_failed_trials` counts them for `TraitCalibrator`). A failed trial still uses one of `n_trials`, and the sampler is no longer steered away from that region as it was by the former 0.0, so many failed trials mean that the bounds or the cohort are unsuitable. A `TraitCalibrator` search without one completed trial raises
  `UndefinedMetricError` (a `ValueError`) and an NSGA-II search without one raises
  `NSGAIICalibrationError` with the number of failed trials. `validate_solution()`,
  `reevaluate_pareto_front()` and `validate_against_oulad()` raise `UndefinedMetricError`
  naming the metric and the seed, because a mean over the remaining seeds would describe another design.
- Mean final engagement is therefore conditional on staying: a parameter that changes who
  drops out moves it even without a comparable change of engagement itself. Raising
  `baulke._DECISION_RISK_MULTIPLIER` from 0.10 to 0.50, its Sobol range, changed the mean over
  retained students by +0.0145, +0.0158 and +0.0261 (mean +0.0188), and the mean of the last
  observed engagement over all students by -0.0025, -0.0017 and +0.0056 (mean +0.0005), with
  1,000 students and one semester at seeds 42, 7 and 123 (revision `f433d50`). The Sobol indices for
  `mean_engagement` and the NSGA-II engagement constraint use the retained-student mean, so
  they include this selection effect.
- `TraitCalibrator.run(study=...)` continues a study of an earlier `run()` with the same
  settings. Before any trial runs, the supplied study must minimize a single value, and every
  completed trial of it must have exactly the calibrator's parameter names, each drawn from a
  float distribution on the same scale (linear or log) as the calibrator's, and a finite number
  for each of the five recorded results (`dropout_loss`, `gpa_loss`, `engagement_loss`,
  `achieved_dropout`, `achieved_gpa`); otherwise `run()` raises `ValueError` naming what is
  wrong. A trial that another objective wrote has no measured dropout rate or GPA, and none is
  reported in its place.
- On first use, `run()` records the three loss targets (`overall_dropout_rate`, `gpa_mean`,
  `engagement_cv`), their weights, each parameter's name, bounds, step and log scale,
  the simulation seed, the number of students and the installed SynthEd version
  (`synthed.__version__`) in the Optuna study's
  `synthed.trait_calibrator.settings` user attribute. Each subsequent call checks those
  settings before optimizing or returning an earlier result, even for `n_trials=0`.
  A mismatch raises `ValueError` naming the changed settings. This keeps losses comparable
  across calls. The version is checked because a model change can give the same parameters
  another loss; an editable install reports the version of its last installation, so source
  changes made after it are not detected. Trial budgets and timeouts can change. If a study
  has already started any trial and lacks the record, start a new study. This includes
  studies saved by older releases. Queued trials still waiting for their first evaluation are allowed.

`course_pass_rate` and `course_distinction_rate`, shares of course enrollments, are
recorded as Optuna trial attributes, but are not objectives or constraints.
Correlation-check results and the validation counts are also not optimization objectives or feasibility gates.

Every trial runs a fresh one-semester, default 14-week pipeline with the same
simulation seed as that optimizer run. This reduces one source of variation
between candidates but does not hold later random draws or peer interactions
fixed when model behavior changes.

`_build_fixed_overrides()` copies float fields from the profile's persona and
institutional configurations. `_sim_runner.py` does not forward the profile's
`environment`, `grading_config`, or `reference_stats` wholesale: it starts with
runner defaults and applies the sampled/fixed overrides. For example, the
profile declares `pass_threshold=0.65`, whereas plain `GradingConfig()` uses
**0.64**. The runner uses 0.64 unless the threshold is selected for sampling.
The scalar objective targets still come from the profile. This is not identical
to evaluating every setting of `SynthEdPipeline.from_profile()`.

Assignment and exam quality weight groups are normalized to sum to one when an
override affects them. Submission weights are scaled down only if their sum
exceeds one. Consequently, saved sampled weight values are **inputs to the
normalization**, not necessarily the final effective engine weights. Replay them
through the same override logic. When both classification thresholds are sampled,
the runner sorts them before constructing `GradingConfig`.

### Parameter: `n_students = 500`

Each NSGA-II evaluation simulates N students for 14 weeks. The historical budget
rationale used the independent-Bernoulli approximation:

```
SE(p) = √(p(1-p)/N)
```

The following arithmetic assumes independent observations and normal
approximations, p=0.312, α=0.05 and power=0.80. Students in SynthEd interact, so
these figures are **illustrative planning values**, not verified simulator SEs,
confidence intervals or minimum detectable effects. A simulation power study or
independent cohort/seed design is required to substantiate such claims.

**Standard error at selected N values:**

| N | SE | 95% CI half-width | MDE (power=0.80) |
|---|----|--------------------|-------------------|
| 100 | 4.63% | ±9.08% | 12.98 pp |
| 200 | 3.28% | ±6.42% | 9.18 pp |
| 300 | 2.67% | ±5.24% | 7.49 pp |
| **500** | **2.07%** | **±4.06%** | **5.80 pp** |
| 750 | 1.69% | ±3.32% | 4.74 pp |
| 1000 | 1.47% | ±2.87% | 4.10 pp |

**Trade-off:** N=500 limits per-evaluation cost. Larger cohorts and more independent
seeds can improve uncertainty assessment but cost more; these tables do not
establish an optimal N or a runtime guarantee.

**Reference:** Cochran, W.G. (1977). *Sampling Techniques*, 3rd ed. Wiley.

### Parameter: `pop_size = 200`

The NSGA-II population size determines genetic diversity and Pareto front coverage.
The full CLI uses 200 for 20 selected parameters. This is a configured search
choice, not a proven minimum or sufficiency rule of `10 × D` for this simulator.

### Parameter: `n_trials = 62,000`

The full run budgets 62,000 attempted trials per optimizer seed, giving 310
batches at population 200. Failed trials consume this budget. Quick mode uses
500 trials and population 20 (25 batches); direct `run()` defaults are 8,000
and 80, with no forced parameters unless supplied by the caller.

Hypervolume is recorded after batches with a nonempty best front, using reference
point (0.25, 2.0). There is no implemented 0.1% improvement gate, 20-generation
stability test or early stopping. Budget completion does not establish convergence.
The previous noise-amplification calculation assumed unmeasured signal variances;
it cannot establish 59,200 as a required budget or 62,000 as sufficient.

### Strengthening: Re-evaluation and Replication

**Re-evaluation (N=2,000):** Full mode evaluates each in-memory Pareto candidate at
the first three available seeds (0, 1, 2 by default), averages outputs and recomputes both absolute errors.
It removes dominated candidates from the returned front before selecting a new
knee. All evaluations still count. Feasibility constraints apply during the
search and are not checked again here. Averaging can reduce sampling variation
but cannot eliminate it. Quick mode skips re-evaluation.

`find_knee_point()` first excludes a candidate if another has no larger error
on either objective and a smaller error on at least one. Equal error pairs
remain eligible. Each error is scaled to [0, 1] across the remaining front.
For normalized dropout and GPA errors (x, y), the signed distance from the
line joining the extremes toward the ideal corner (0, 0) is
`(1 - x - y) / sqrt(2)`. The largest signed distance wins. Both extremes
score zero, so a point on the far side of the line cannot win.

A sole survivor wins directly. With two distinct survivors, or any tie in
distance, the smaller dropout error wins. For identical error pairs, input
order breaks the tie. This geometric rule does not establish statistical
optimality.

**Replicated calibration:** The full NSGA-II uses seeds 42 and 2024. The
`compare_knee_points < 0.1` rule is informational, not a release gate or a
Fisher Information-derived threshold. See §7.3 for the measured distance and
limits of the local identifiability argument.

## 4. Cross-Seed Validation

### Purpose

Describe how the selected candidate's outputs vary across simulation seeds. This provides a stability diagnostic; the seed design below determines its inferential limits.

### Parameter: `Validation N = 1,000`

Both CLI modes evaluate the selected knee at N=1,000. The binomial SE approximation
is 1.47 percentage points at p=0.312, with a normal half-width of 2.87 points;
these are not verified uncertainty estimates for the interacting agent model.
Direct `validate_solution()` defaults to N=500 and three unused seeds (4, 5, 6 after default re-evaluation).

### Parameter: `Validation seeds = 10`

Increasing population size with the same seed reuses personas. For seeds
42, 7 and 123, all 500 students matched the first 500 of a 1,000-student
population after excluding internal identifiers. The previous validation
list reused all three Pareto selection cohorts. In full mode the CLI now
allocates the following simulator seeds before screening.

| Stage | Default | CLI control |
| --- | --- | --- |
| Training, shared screen | 42, 7, 123 | `--seeds` or one `--seed` |
| Training, searches | 42, 2024 | `--optimizer-seeds` |
| Pareto re-evaluation and knee selection | 0, 1, 2 | `--reevaluation-seeds` |
| Final validation | 4, 5, 6, 8, 9, 10, 11, 12, 13, 14 | `--validation-seeds` |
| Reserved benchmark | 3 | `--benchmark-seeds` |

Only the two training stages can share cohorts. The sample design seed does
not generate students. An explicit collision across pools raises an error
naming the seed, including training on 3 while the default benchmark is
reserved. Explicit validation seeds take priority over automatic selection.
Automatic lists take the first unused nonnegative seeds, allocating selection
before validation. Quick mode skips selection, rejects a supplied selection
list and by default uses 0, 1, 2, 4, 5, 6, 8, 9, 10, 11 for validation.
The CLI reserves benchmark cohorts without running them. Run each separately
using `python run_pipeline.py --benchmark --seed 3` with the desired seed.

**When comparing calibrations with different training seeds, fix a common
validation list outside every training, selection and benchmark pool.**
Otherwise a change in available seeds can change the validation cohort.
Use the same selection list too when comparing the selection procedure.
Independence here means distinct simulator seeds. Repeated comparisons on
the same validation list can still turn it into part of model selection.

A selected `ParetoSolution` records the union of all known training and
selection seeds in `calibration_seeds`. When precomputed rankings lack
training history, validation warns that separation is unverified and still
rejects known collisions. For a separate OULAD comparison, see the
[provenance rules](GUIDE.md#validate_against_oulad--reference-comparison).

The CLI reports means and population SDs (`numpy.std`, ddof=0),
not individual observations, confidence intervals or tolerance intervals.
`validation.in_range` checks only mean dropout against 20–45%; it does not
certify every seed's range, GPA fit or success of all normal validation checks.

For a separate inferential design with independent, approximately normal seed
estimates, a mean interval would use the **sample** SD s (ddof=1):

```
CI = x̄ ± t_{α/2, k-1} × s / √k
```

The following t factors illustrate the dependence on seed count; they are not
intervals computed by the CLI.

**t-critical values and CI properties:**

| k (seeds) | df | t_{0.025, df} | CI factor (t/√k) | Relative width |
|-----------|-----|---------------|-------------------|----------------|
| 3 | 2 | 4.303 | 2.484 | 3.47× |
| 5 | 4 | 2.776 | 1.242 | 1.74× |
| **10** | **9** | **2.262** | **0.715** | **1.00×** |
| 15 | 14 | 2.145 | 0.554 | 0.77× |
| 20 | 19 | 2.093 | 0.468 | 0.65× |
| 30 | 29 | 2.045 | 0.373 | 0.52× |

The former example s=0.0133 and 95/95 tolerance-width table are not supported by
the saved calibration summaries. Ten seeds alone do not justify a sub-1-point
mean interval or a 9-point band containing 95% of future seed outcomes.

The analysis runner suppresses exports with `_calibration_mode=True` but still
runs the normal validation suite. The wrapper returns aggregate simulation
metrics; the CLI does not persist the full validation reports.

Validation reports distinguish `passed`, `failed` and `not_assessed`. Undefined
or ineligible measurements remain visible with a reason and null numeric values;
they do not count as failures. The pass rate is `passed / assessed_tests`,
where `assessed_tests = passed + failed`; it is `null` when no check was assessed.
Always report `total_tests`, `assessed_tests` and `not_assessed` alongside it.
`assessment_complete` is false when any emitted check is unassessed, and the
pass rate then describes only the assessed subset. Reports carry no letter grade.
A summary-only report of an earlier version keeps the pass rate it stored, its
total is treated as assessed and its grade is not shown. Compare coverage before
comparing old and new counts.
This reporting change does not alter simulation parameters, optimization
objectives, correlation directions or hypothesis-test thresholds.

**References:**
- Law, A.M. (2015). *Simulation Modeling and Analysis* (5th ed.). McGraw-Hill Education.
- Howe, W.G. (1969). "Two-sided tolerance limits for normal populations." *JASA*, 64(326), 610-620.

## 5. Complete Parameter Configuration

### Population parameters

Each target below is a moment of the clipped, two-decimal population. The short decimal settings recover the original normal inputs within [the solver tolerance](THEORY.md#population-model). The dashboard retains their full precision. The benchmark uses its own family rate.

| Consumer | Family rate | Self-regulation mean | Self-regulation SD | Stress mean |
|---|---|---|---|---|
| Python, default JSON and dashboard Default | 0.52 | 0.460014563 | 0.1248617503 | 0.5979364874 |
| Benchmark `default`, including fixed calibration overrides | 0.55 | 0.4500205331 | 0.1248446835 | 0.5988802788 |
| Dashboard High Risk | 0.52 | 0.460014563 | 0.1248617503 | 0.8114199084 |
| Dashboard Low Dropout | 0.52 | 0.59990955 | 0.124641711 | 0.313832869 |

The fixed Sobol screen, one-at-a-time (OAT) sweeps and `TraitCalibrator` use the same converted endpoints. Self-regulation changes from input locations [0.20, 0.70] to population means [0.35033088, 0.59990955]. Stress changes from [0.20, 0.80] to [0.2702826074, 0.8114199084]. These are the old endpoint means at the default family rate 0.52. The family rate itself ranges from 0.20 to 0.70. Joint draws therefore need not reproduce old draws. Self-regulation SD now stays at its requested value as the mean changes. The main calibration keeps persona fields fixed after screening.

OAT with a legacy base configuration still sweeps the original input locations. Explicit OAT ranges use the base configuration's units. Automatic search bounds convert legacy centers to population units, then narrow generated intervals as needed so every mean and SD in the rectangle can coexist. Supplied incompatible ranges and invalid sample rows raise an error before simulation. No row is dropped. Use a fresh search for the new model and record the parameter units when comparing historical results.

> **Note on defaults.** The values in this section reflect the **production calibration invocation** in `run_calibration.py` (full run, not `--quick`), which is the authoritative configuration cited throughout §2–§4. Direct calls to `NSGAIICalibrator.run()`, `SobolAnalyzer.run()`, or `NSGAIICalibrator.validate_solution()` use smaller method-signature defaults (`pop_size=80`, `n_trials=8000`, `n_samples=128`, `validation n_students=500`) intended for quick local testing. When reading the methodology, assume the `run_calibration.py` values unless a quick-run is explicitly discussed.

### Calibration Parameters

```python
# Sobol global sensitivity analysis
sobol_n_samples = 512          # 512 × (66 + 2) = 34,816 design rows per seed
sobol_seeds = (42, 7, 123)     # 104,448 simulations across three seeds
sobol_sample_seed = 42         # Defaults to the first simulator seed
sobol_n_students = 500         # Students per Sobol simulation
sobol_top_n = 20               # Top parameters selected for NSGA-II
gpa_force_include = {           # Always included regardless of Sobol rank
    # Note: OULAD/GPA-specific. If calibrating to non-GPA profiles, review applicability.
    # Authoritative source: run_calibration.py::GPA_FORCE_INCLUDE
    "grading.grade_floor",      # Direct GPA lever
    "engine._ASSIGN_GPA_WEIGHT",# GPA → assignment quality
    "engine._EXAM_GPA_WEIGHT",  # GPA → exam quality
}

# NSGA-II multi-objective optimization
nsga2_n_students = 500         # Students per NSGA-II evaluation
nsga2_pop_size = 200           # Population per generation (10D for D=20)
nsga2_n_trials = 62_000        # Total evaluations (310 generations)
nsga2_seeds = [42, 2024]       # Replicated calibration

# Re-evaluation
reeval_n_students = 2_000      # Per Pareto solution re-scoring
reeval_per_solution_seeds = 3  # Seeds per re-evaluation

# Validation
validation_n_students = 1_000  # Students per validation run
validation_seeds = [4, 5, 6, 8, 9, 10, 11, 12, 13, 14]
benchmark_seeds = [3]

# Compute
workers = 1                    # CLI default; actual utilization depends on workload and hardware
```

### CLI, seeds and failure behavior

Sequential Sobol evaluation propagates the first simulation exception. Parallel
Sobol evaluation first submits all rows to a shared pool, preserving row order in
the results. Failed or unfinished rows receive up to **two isolated retries** in
fresh one-worker pools: at most one first-pass execution plus two retries per
row. Each isolated wait has a **300-second** timeout. The initial collection
budget is `min(300 × number_of_rows, 86400)` seconds. Running workers are not
forcibly killed by `shutdown(wait=False, cancel_futures=True)`.
In the [controlled timeout experiment](RUNTIME_LIMITS.md#worker-lifecycle),
both retry workers remained alive alongside the original blocked pool on
Windows and Linux. Cleanup is tracked in [#328](https://github.com/theaiagent/SynthEd/issues/328).
If the pool breaks while rows are still being submitted, submission stops, results
of the rows already accepted are still collected, and the rows without a result,
including those never submitted, receive the same two isolated retries.

An unrecovered row aborts the analysis. It is not dropped or replaced with zero;
the Saltelli matrix requires every row in the original order.

The analyzer checks dropout, mean engagement and mean GPA for each simulator
seed. A missing or non-finite metric or a constant output across all rows or
across the base A and B rows raises `InvalidSobolMetricError` (a `ValueError`).
The message identifies the metric, reason and stage. Missing or non-finite
values also identify the affected rows. A run without survivors has no mean
engagement and a run without graded items has no mean GPA. The runner returns
`None` in these cases. The analysis stops before optimization without retrying
the metric or substituting zero.

For each individual seed and the row-mean diagnostic the analyzer checks
all 100 paired bootstrap resamples.
If every A and B value in any one resample is identical, the run stops with
`zero_variance`. In cross-seed mode the sum of pairwise A/B covariances must
be finite and strictly positive in the original design and every bootstrap
resample. An invalid resample stops the analysis. Small designs and rare
outcomes are especially susceptible. Computed indices and interval limits must
be finite. Ranking keeps signed estimates.

| Simulator seeds | Python | CLI | Estimator |
|---|---|---|---|
| 42, 7, 123 (default) | `SobolAnalyzer()` | Omit both seed options | `cross_seed` |
| 42, 7 | `SobolAnalyzer(seeds=(42, 7))` | `--seeds 42 7` | `cross_seed` |
| 42 only | `SobolAnalyzer(seed=42)` | `--seed 42` | `single_seed` |

Use either `seed` or `seeds`. Supply an ordered, nonempty sequence of distinct
nonnegative integers for `seeds`. Zero is valid. The cross-seed estimator
requires at least two seeds. A one-element sequence uses the single-seed
estimator. The first simulator seed controls the bootstrap and, by default,
the scrambled design. An explicit `sample_seed` (`--sample-seed`) changes only
the design. Each metric uses the same resampled block indices. A supplied
`sample_matrix` bypasses sampling, so `SobolResult.sample_seed` is then `None`.
Otherwise it records the design seed used. `SobolResult.seed` identifies the
first seed and `SobolResult.seeds` records the full ordered sequence.

The recorded design seed initializes a separate random stream for scrambling.
Each call creates a fresh generator from `SeedSequence(sample_seed, spawn_key=(2,))`.
The simulator and bootstrap use the root stream, and the first two children
are reserved for names and backstories. This separation keeps the scramble
from reusing the bootstrap draws even when both recorded seeds are equal.

The same model, dependencies and settings reproduce one design and ranking
across processes. To assess ranking reliability, hold the simulator seeds
fixed and repeat with different `--sample-seed` values. Compare parameter
order and membership near the selection cutoff. To study simulator noise
separately, fix `--sample-seed` while varying the simulator seeds.

Full mode defaults to optimizer and trial seeds (42, 2024). By default in quick mode
the first simulator seed also selects the optimizer and trial seed. It
must fit the quick optimizer’s unsigned 32-bit random state.
`--workers` is clamped to [1, CPU count] (fallback ceiling 8). The CLI has no
semester-count, output-directory, trial-count or saved-matrix option. Its only
built-in profile is `default`; output files in `calibration_output/` may be
replaced by a new invocation.

Parallel NSGA-II asks for the whole batch before returning results in trial
order; sequential mode asks/evaluates/tells one trial at a time. The same seed
need not produce identical searches across worker modes. In both modes, if a
simulation raises an exception, NSGA-II records the trial as failed and continues
without retrying it. The failed trial counts against the trial budget. A process
pool failure or a timeout while collecting the batch can still abort the profile.
The CLI catches profile failures and writes `error` entries
to the combined JSON. Inspect these entries because old per-seed success files
can remain after a failure.

Quick mode uses N=100, 128 Sobol base samples, ten selected parameters, population
20 and 500 trials. It skips re-evaluation but retains the ten N=1,000 final runs.

### Computational Budget

When called without precomputed rankings, `NSGAIICalibrator.run()` uses
the default three simulator seeds or an explicit `sobol_seeds` sequence.
Its optimizer seed is configured separately. The result lists selected
parameters whose intervals include zero in `sobol_zero_interval_parameters`.

The two full searches share the same Sobol screen. Without failures or retries,
the default full run schedules **228,448** Sobol and search simulations
(104,448 + 2 × 62,000). Add three runs per original Pareto candidate across both
searches at 2,000 students and **20** final evaluations at 1,000 students.
With front sizes of three and four, as in the archived runs, this would total
**228,489** calls. Quick mode schedules **26,622** (26,112 + 500 + 10). The
archived runs used the 68-entry space of that time, with 35,840 Sobol rows.

**Measured screen.** The [#219](https://github.com/theaiagent/SynthEd/issues/219)
comparison used [revision f3339b2](https://github.com/theaiagent/SynthEd/commit/f3339b268dff48a878d2a557546325595ce10697),
**100 students, 64 base rows and 10 workers**. One semester lasted 14 weeks.
Design seed 42 gave 4,352 rows for each of the three simulator seeds, for
13,056 simulations in total. Times were 219.28 s (42), 220.05 s (7) and
227.19 s (123), averaging 222.18 s per seed. The timer excluded design
generation and subsequent statistical analysis. The single-seed indices,
row-mean estimates and cross-seed estimates reuse the same simulations.

**Full-size estimates.** The table assumes the same hardware and 10 workers.
It scales the mean time by (500 / 100) × (512 / 64) = 40 per seed and assumes
the same simulation throughput for the two searches. The CLI defaults to one
worker. These timings do not predict single-worker performance.

| Simulator seeds | Screen simulations | Estimated screen time | Estimated screen and search simulation time |
|---:|---:|---:|---:|
| 1 | 34,816 | 2 h 28 min | 11 h 16 min |
| 2 | 69,632 | 4 h 56 min | 13 h 44 min |
| 3 | 104,448 | 7 h 24 min | 16 h 12 min |

These times predate the [student-week random streams](RANDOM_STREAMS.md#runtime-cost),
which made a simulation about 19% slower in a separate measurement. Applying that
ratio to the three-seed row gives roughly 8 h 50 min for the screen and 19 h 20 min
in total. This scaled estimate has not been measured on the original hardware.

These projections cover simulation time only. They exclude analysis,
optimizer overhead, retries, Pareto re-evaluation and final validation.
Runtime can vary with cohort interactions and parameter
values. Adding a third seed costs an estimated 2 h 28 min at full scale.
In the comparison with **64 base rows** the median dropout ST interval width across
66 parameters was 0.005065 with three seeds, 40–47% narrower than the
medians for the three two-seed pairs. This improvement may differ on other
designs and does not apply equally to every parameter.

The historical seed summaries record **12,749.9 s** and **11,938.4 s** for
`calibration_time_s`. That timer covers `cal.run()`, excluding the separate CLI
Sobol stage, subsequent re-evaluation and final evaluation. Hardware, worker
count and end-to-end duration are not recorded there; a current runtime promise
cannot be derived from them.

**Trade-off:** these budgets bound search work while restricting the free
parameters. Larger cohorts, more seeds and saved trial-level evidence increase
cost and storage but improve uncertainty assessment and auditability. Neither
reducing dimensions nor increasing trials guarantees validity or convergence.

## 6. Diagnostic Visualizations

The CLI writes `nsga2_<profile>_seed<seed>.json` and a combined
`nsga2_all_profiles.json`. Successful summaries contain the original Pareto size,
attempted evaluation count, search duration, selected knee, parameter names,
hypervolume history, and aggregate final evaluation statistics. Each new summary
contains a `sobol` object with `seed`, `seeds`, effective `sample_seed`,
`estimator`, `contains_seed_noise`, `interval_scope` and `dropout_ranking`.
Each file records the optimizer seed as `seed` and the experiment-wide
reservations as `seed_plan`. It contains `sobol_seeds`, `optimizer_seeds`,
their ordered union `training_seeds`, `reevaluation_seeds`, `validation_seeds`
and `benchmark_seeds`. Successful summaries also list `validation.seeds`.
Failed profile entries keep `seed`, `profile`, `sobol`, `seed_plan` and `error`.
A plan alone does not establish which stages completed. Copy the files before varying the design seed to avoid overwriting them.

| Diagnostic | What the current CLI actually preserves |
|------------|----------------------------------------|
| HV trace | `hv_history`; both archived seeds contain 310 entries |
| Sobol results | The dropout ranking includes signed, unrounded indices, ST bounds, seed diagnostics and selection flags. The design matrix stays in memory |
| Full Pareto scatter / front overlay | JSON saves the original front size and the selected knee, which in full mode comes from the re-evaluated front |
| Seed stability boxplot | Individual evaluation observations are not saved; only means and SDs |
| Knee parameter comparison | Can be computed from the two saved parameter dictionaries |
| Complete validation scorecard / correlations | Evaluated inside the runner, not retained in these NSGA-II summaries |

Each dropout row records `st` for selection, `st_low` and `st_high` for the
interval, and three diagnostics calculated from the same simulation outputs.

| Field | Interpretation |
|---|---|
| `st_by_seed` | Single-seed ST values in the order of `sobol.seeds` |
| `st_seed_mean` | ST computed after averaging each row's output across seeds |
| `st_mean_of_indices` | Arithmetic mean of the separate single-seed ST values |

The two means can differ because ST is a ratio involving squared differences.
To identify selected parameters whose intervals include zero, filter for both
`selected` and `interval_includes_zero`. Plot ST with the recorded endpoints.
Summing ST would count shared interactions more than once. The summary files
cannot reconstruct full fronts, per-seed final evaluation boxplots or individual
trial failures. Historical files predate these screening diagnostics.

## 7. Limitations & Identifiability

### 7.1 Historical evidence and provenance

The tracked `calibration_output/nsga2_default_seed42.json` and
`nsga2_default_seed2024.json` were last updated in commit **73ec261**. Each reports
62,000 evaluations, 20 parameters and 310 HV entries; the combined file agrees
with the individual summaries. They were produced with the 68-entry Sobol space
that still held `kember._TIME_DISCOUNT_FACTOR` and `gonzalez._DROPOUT_THRESHOLD`;
neither name is among the 20 parameters of either file. The files cannot be
reproduced one to one. Those runs used an unseeded scrambled matrix and
the current 66-entry space has a different Saltelli design. The historical files
also predate the `sobol` output block.

Both stored NSGA-II runs fitted `engine._TD_EFFECT_FACTOR` on the old
transactional distance scale. With the default courses, a larger factor
increased engagement for every student. On the corrected scale it increases
the bonus below 0.5 and the penalty above 0.5. Refit this parameter before
using those results with the current model.

| Optimizer seed | Pareto size | Knee dropout / GPA | Final dropout mean / SD | Final GPA mean / SD |
|----------------|------------:|--------------------|-------------------------|---------------------|
| 42 | 3 | 0.2985 / 3.0263 | 0.2988 / 0.0196 | 3.0236 / 0.0028 |
| 2024 | 4 | 0.3292 / 3.0215 | 0.3224 / 0.0145 | 3.0204 / 0.0044 |

Against the stored reference targets, the final dropout means differ by **−1.32**
and **+1.04 percentage points**, and GPA by **−0.0064** and **−0.0096**. Passing the
20–45% mean-dropout range is a much weaker claim than matching both targets or
whole distributions.

These summaries lack generating-source hashes, dependencies, resolved configs,
per-trial results and individual final evaluation seeds/outcomes. Their values
cannot establish a current production result or verify the full historical run
design on their own. The later targeting and mechanism measurements have more
explicit manifests, but evaluate different configurations and questions.

### 7.2 Historical support-services effect report

Issue #86's 50-seed (41–90), N=200 support-services study is quoted in
`tests/test_baulke_institutional.py`: dropout at SSQ=0.5 minus SSQ=0.8 had mean
**0.0482**, SD **0.0325**, p10 **0.0140**; dropout at SSQ=0.2 minus SSQ=0.5 had mean
**0.0687**, SD **0.0308**, p10 **0.0295**. The second contrast describes the effect
of **lowering** support from 0.5 to 0.2, not increasing it from 0.2 to 0.5.

These are historical figures preserved in test documentation, without a tracked
raw measurement manifest in `docs/measurements/` or `calibration_output/`. The
integration assertions use a **0.008** margin on ten-seed means. A reported
empirical tenth percentile is not a power calculation for that test, and these
figures do not establish current effects after subsequent model changes.

### 7.3 Parameter identifiability

Twenty selected parameters are fitted to two scalar objectives. Where a smooth
local approximation is appropriate, the objective Jacobian has rank at most two
and hence at least **18 local first-order null directions**. This dimension count
does not prove a global equivalence manifold, quantify practical identifiability,
or account for nonsmooth simulation rules and active constraints.

Using the archived rounded dictionaries, `compare_knee_points()` returns
**0.378359**. It divides each difference by the larger absolute value in the pair,
then takes the RMS; it does not normalize by Sobol parameter bounds. Individual
normalized differences are **0.005967** for `grade_floor`, **0.045685** for
`pass_threshold`, **0.133947** for `_EXAM_GPA_WEIGHT`, and **0.424371** for
`_ASSIGN_GPA_WEIGHT`. The `pass_threshold` values (0.555 and 0.582) are arbitrary,
because the parameter affects neither objective nor any constraint (§2).

The CLI's **0.1** comparison threshold is informational. Agreement of two
optimizer runs, even for the grading fields, does not identify a physical or
institutional constant. Disagreement also does not by itself diagnose optimizer
failure. Effective normalized engine weights require the replay logic in §3.

### 7.4 Practical interpretation

Use the saved parameters as candidate simulation settings with a limited measured
scope. Marginal fit does not establish correlation fidelity, privacy, predictive
utility, institutional transportability, or multi-semester retention validity.
The production defaults are not automatically replaced by either saved knee.

The normal validator reports counts of passed, failed and unassessed checks, in
total and per level, and no letter grade. Twelve relationship checks require the expected sign and a
significant one-sided test at the validator's level. Nine standard correlations
report direction alone as the expectation. Passing them does not show that correlations are preserved across
code revisions. Read the individual checks and population/horizon definitions in
[Dropout Targeting](DROPOUT_TARGETING.md#what-the-validation-counts-mean).

The prior GPA row uses a discrete one-sample KS distance to the exact clipped,
rounded normal CDF. The validator seed (default 42) controls the Monte Carlo
p-value only. Its independent `prior_gpa_mean` and `prior_gpa_std` reference
parameters come from the default generator. The benchmark's `gpa_mean` still
targets mean final transcript GPA. The stored `gpa_std` of 0.75 describes
assessment scores. Transcript spread remains unvalidated pending a student-level
reference ([#250](https://github.com/theaiagent/SynthEd/issues/250)).
See [validation methods and measurements](THEORY.md#-validation-suite).

### 7.5 Possible future work (not implemented)

Additional objectives could include pass rate, distinction rate and withdrawal
timing, subject to suitable empirical references. Adding two outcome rates to the
current two objectives gives four; adding a timing statistic gives **five**.
Their dependence and information content must be assessed rather than assuming
each removes one unidentified direction.

More optimizer seeds can describe search variability. Their quantiles would be
**empirical optimizer-result bands**, not Bayesian posterior intervals. A new
cross-seed distance threshold, convergence criterion, statistical-power claim or
institutional acceptance margin needs a justified design and evidence. None is
established by the current summaries.

## 8. References

The original bibliography is retained as methodological background and historical
context. It is not evidence for the removed numerical power/convergence guarantees.
Current implementation claims above are checked against `run_calibration.py`,
`synthed/analysis/{sobol_sensitivity,_sobol_cross,nsga2_calibrator,_sim_runner,pareto_utils}.py`,
`synthed/simulation/statistics.py`, and `synthed/validation/validator.py`.

- Archer, G.E.B., Saltelli, A., & Sobol, I.M. (1997). Sensitivity measures, ANOVA-like techniques and the use of bootstrap. *JSCS*, 58(2), 99-120.
- Brun, R., Reichert, P., & Künsch, H.R. (2001). Practical identifiability analysis of large environmental simulation models. *Water Resources Research*, 37(4), 1015-1030.
- Cochran, W.G. (1977). *Sampling Techniques*, 3rd ed. Wiley.
- Deb, K., Pratap, A., Agarwal, S., & Meyarivan, T. (2002). A fast and elitist multiobjective genetic algorithm: NSGA-II. *IEEE TEC*, 6(2), 182-197.
- Deb, K. & Jain, H. (2014). An evolutionary many-objective optimization algorithm using reference-point-based nondominated sorting approach. *IEEE TEC*, 18(4), 577-601.
- Gutenkunst, R.N., Waterfall, J.J., Casey, F.P., Brown, K.S., Myers, C.R., & Sethna, J.P. (2007). Universally sloppy parameter sensitivities in systems biology models. *PLoS Computational Biology*, 3(10), e189.
- Howe, W.G. (1969). Two-sided tolerance limits for normal populations. *JASA*, 64(326), 610-620.
- Iooss, B. & Lemaître, P. (2015). A review on global sensitivity analysis methods. In G. Dellino & C. Meloni (Eds.), *Uncertainty Management in Simulation-Optimization of Complex Systems: Algorithms and Applications* (pp. 101-122). Springer. https://doi.org/10.1007/978-1-4899-7547-8_5
- Ishibuchi, H., Imada, R., Setoguchi, Y., & Nojima, Y. (2017). How to specify a reference point in hypervolume calculation. *GECCO 2017*.
- Jin, Y. & Branke, J. (2005). Evolutionary optimization in uncertain environments: A survey. *IEEE TEC*, 9(3), 303-317.
- Kuzilek, J., Hlosta, M., & Zdrahal, Z. (2017). Open university learning analytics dataset. *Scientific Data*, 4, 170171.
- Law, A.M. (2015). *Simulation Modeling and Analysis* (5th ed.). McGraw-Hill Education.
- Ligmann-Zielinska, A. et al. (2020). One size does not fit all: A roadmap of purpose-driven mixed-method pathways for sensitivity analysis of agent-based models. *JASSS*, 23(1), 6.
- Saltelli, A. (2002). Making best use of model evaluations to compute sensitivity indices. *Computer Physics Communications*, 145(2), 280-297. https://doi.org/10.1016/S0010-4655(02)00280-1
- Saltelli, A. et al. (2008). *Global Sensitivity Analysis: The Primer*. Wiley.
- Saltelli, A. et al. (2010). Variance based sensitivity analysis of model output. *CPC*, 181(2), 259-270.
- Ten Broeke, G., Van Voorn, G., & Ligtenberg, A. (2016). Which sensitivity analysis method should I use for my agent-based model? *JASSS*, 19(1), 5.
