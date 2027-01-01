# SynthEd Theoretical Foundations & Architecture

## Table of Contents

- [Architecture](#-architecture)
- [Theoretical Anchors](#-theoretical-anchors)
- [Factor Clusters](#-factor-clusters)
- [Design Decision: ODE is not Campus](#-design-decision-ode-is-not-campus)
- [Emergent Properties](#-emergent-properties)
- [Institutional Quality](#-institutional-quality)
- [Grading and Outcome Classification](#-grading-and-outcome-classification)
- [Project Structure](#-project-structure)
- [Validation Suite](#-validation-suite)
- [Test Suite](#-test-suite)

---

## 🏗️ Architecture

```mermaid
flowchart TD
    CM["CalibrationMap\ntarget dropout range -> params"]
    BP["Benchmark Profiles / JSON Config"]
    IC["InstitutionalConfig\n5 quality parameters"]
    PC["PersonaConfig\nadjusted parameters"]

    CM --> PC
    BP --> PC

    SF["Student Factory\n4 clusters (Rovai 2003)\nBig Five, SDT, Bean & Metzner, Moore"]
    PC --> SF
    IC --> engine

    SF -->|"N students\nwith UUIDv7 id + display_id"| engine

    subgraph engine ["Simulation Engine -- weekly loop (14 weeks by default)"]
        direction TB
        UW["Phase 1: Unavoidable Withdrawal Check\nBefore this week's individual activity"]
        P1["Individual Behavior\nLMS logins, forum activity, assignments\nLive sessions and exams\nUpdate transcript GPA and raw mastery on graded items"]
        TH["Individual Theory Updates\nTinto -> Garrison -> SDT\nExhaustion -> engagement composition"]
        P2["Phase 2: Social Network\nLink decay and formation\nPeer influence, engagement floor and range -> Baulke phase update\nRecord engagement and mark phase-5 dropout"]
        UW -->|"If retained"| P1 --> TH --> P2
    end

    SN["Social Network\nEpstein & Axtell\nLink formation, decay, contagion"]
    P2 <--> SN

    engine --> GR["End-of-run grade and outcome\nof each course enrollment"]
    GR --> EX

    subgraph EX ["Data Export"]
        direction LR
        E1["students.csv"]
        E2["interactions.csv"]
        E3["outcomes.csv"]
        E4["weekly_engagement.csv"]
        E5["course_outcomes.csv"]
    end

    GR --> VAL

    subgraph VAL ["Validation Suite -- conditional statistical and consistency checks"]
        direction LR
        V1["L1: Distributions"]
        V2["L2: Correlations"]
        V3["L3: Temporal"]
        V4["L4: Privacy"]
        V5["L5: Backstory"]
    end
```

`SimulationEngine.run()` returns `(records, states, network)`: a list of `InteractionRecord`, a dictionary of `SimulationState` keyed by student ID, and a `SocialNetwork`. `MultiSemesterRunner` repeats the engine with carry-over between semesters. One live network runs through all semesters and is returned as `final_network`; each `SemesterResult.network` is a separate end-of-semester snapshot (`SocialNetwork.snapshot()`) that later decay or new links do not change. Unavoidable withdrawal skips that student's remaining weekly activity; GPA and mastery are updated during assignment/exam processing, before the individual theory updates. Weekly engagement is recorded after peer influence and the Baulke update.

The environment produces one institution-wide context per week. The `TheoryContext` built for each student holds a copy whose `is_exam_week` flag is true only when a course in that student's current `courses_active` list has its midterm or final that week, whether or not the student sits the exam. Exam-week stress and Kember's cost-benefit recalculation both read this flag. The collective network step keeps the institution-wide context, and events such as `positive_event` still apply to every student.

In a normal run, the pipeline exports the five standard CSV files, validates dictionaries prepared from the in-memory personas and states, and returns a report dictionary (also saved as `pipeline_report.json` when an output directory is configured). With `output_dir=None` neither the CSV files nor the report file are written, and the report dictionary is returned all the same. Validation does not read the exported CSVs. `students.csv` contains initial persona values, including the requested load (`requested_courses`), and the count of courses recorded at first-semester entry (`enrolled_courses`). Evolved values are in `outcomes.csv`.

`CalibrationMap` estimates `dropout_base_rate` from the requested end-of-run dropout range and simulation horizon. Its built-in curves describe the default model; changing the institution, grading, population configuration, or environment can invalidate that transfer. The pipeline reports whether observed dropout falls within the requested range. Targeting is an estimate, and checking that same target range is not independent empirical validation of the model.

---

## 📚 Theoretical Anchors

The [source inventory](PARAMETER_PROVENANCE.md) distinguishes evidence about a mechanism from estimates of its parameters. Unless a numerical source is identified there, treat the coefficients as modeling assumptions.

SynthEd's persona attributes and simulation mechanics draw on ten theoretical anchors from student-persistence, psychology, online/distance learning, and agent-based simulation research. The equations and coefficients are SynthEd's operationalizations of these anchors, rather than a direct reproduction of each publication's model:

| # | Anchor | Origin | Role in SynthEd |
|---|--------|--------|-----------------|
| 1 | **Tinto's Student Integration Model** (1975) | Sociology (Durkheim) | Academic and social integration contribute to engagement with respective weights of 0.06 and 0.02. The [shared decline](#shared-engagement-decline) is a separate mechanism. |
| 2 | **Bean & Metzner** (1985) | Non-traditional students | Work, family and financial pressures reduce engagement; coping and temporary environmental shocks model stress responses. A shock of duration D lowers engagement in D weeks, its arrival week included, unless the term ends or the student leaves first (an unfinished shock is not carried into the next term); a severe one can move a student from Baulke phase 2 to 3 in any of those weeks, the last one too, and a new shock can arrive in the following week at the earliest. A separate unavoidable-withdrawal process can end participation immediately, independently of Baulke phase progression. |
| 3 | **Kember's Process Model** (1989) | Distance education | Dynamic `perceived_cost_benefit` recalculated on graded items, exam weeks or persistent missed streaks. The missed-event penalty requires a longest course streak of at least two, a new miss and no graded assignment or exam that week. Previous effects persist. Every assignment and exam score of the week enters the quality term, including a score of 0. |
| 4 | **Moore's Transactional Distance** (1993) | Distance education | Moore relates greater structure and less dialogue to more autonomy required of learners. SynthEd measures each input relative to 0.5. Greater structure raises distance, while greater dialogue, learner autonomy and instructor responsiveness lower it. There is no interaction term. |
| 5 | **Self-Determination Theory** (Deci & Ryan, 1985) | Psychology | Intrinsic/extrinsic motivation and amotivation predict persistence. The motivation state is classified from the composite of the three needs, at the start of each semester from their initial values and then after every weekly update. The persona's `motivation_type` stays a trait and does not set this state. |
| 6 | **Community of Inquiry** (Garrison et al., 2000) | Online learning | Three presences (social, cognitive, teaching) co-evolve with Tinto's integration. Cognitive presence decays only in a week without an assignment, an exam and a forum post. The engagement term is zero at a new student's default presences, and over a semester break the presences move back toward those values. |
| 7 | **Rovai's Persistence Model** (2003) | Online/distance learning | Student skills such as computing and time management, and the grouping of attributes into factor clusters. Self-regulation and the engagement floor are SynthEd constructs motivated by this model, which does not list self-regulation as a component. |
| 8 | **Baulke et al. Phase Model** (2022) | Psychology | SynthEd implements states 0-5: baseline -> non-fit perception -> thoughts -> deliberation -> info search -> decision, with recovery transitions before the final decision. Phase thresholds modulated by `support_services_quality` via `scale_by()`. |
| 9 | **Epstein & Axtell ABSS** (1996) | Computational social science | Bottom-up agent-based approach. The peer network, engagement contagion and dropout contagion are SynthEd constructs motivated by it, not rules taken from the book. Forum and live-session ties are mutual, and a new one needs a free place in both students' lists of up to 25 peers. The engagement floor and the configured engagement range also hold after peer influence. |
| 10 | **Academic Exhaustion** (Gonzalez et al., 2025) | Psychology | Inspired by the study's mediation model of dropout intention. SynthEd accumulates exhaustion from assignments due in the student's active courses and other stressors, models recovery, and links exhaustion to engagement and Baulke transitions. |

### Shared engagement decline

SynthEd subtracts the same amount from every active student's proposed
engagement each week, before applying individual floors and bounds.
`SharedEngagementDecline` runs immediately after Tinto integration.
The timing and magnitude are **modeling assumptions without an empirical
source**. This mechanism is separate from the ten theory modules.

For local week `w` starting at 1 and `k` calendar weeks in earlier terms,
the deduction is

`_TINTO_DECAY_BASE / (1 + _DECAY_DAMPING_FACTOR × sqrt(k + w − 1))`.

The existing [engine defaults](../synthed/simulation/engine_config.py)
are 0.05 and 0.5 respectively. Summing the deductions over four complete
14-week terms gives 0.347, 0.216, 0.178 and 0.156, rounded to three decimals.
The previous rule repeated 0.347 every term. These totals precede other
contributions and clipping.

The clock includes terms spent outside enrollment. A student returning
in term three after missing term two sees the same week 29 as continuing
students. No deductions are applied during the absence. The [paired
comparison](measurements/README.md#shared-engagement-decline) also reports
the alternative of counting only attended terms. No setting restores the
old restart rule.

### Missed work

The following three rules are modeling assumptions without an empirical
source. They revise [items 3 and 4](ENGAGEMENT_EVIDENCE.md#current-rules-and-open-questions)
of the engagement review.

1. Each course counts consecutive missed assignments within the term. A submission
   resets only that course. The student's `missed_assignments_streak` is the
   maximum across courses. Two first misses in different courses give one.
2. With a maximum of at least two, engagement and SDT competence each incur
   their streak penalty once in a week with a new assignment miss in any course.
   Graded work elsewhere does not cancel those charges. Bäulke still reads the
   persistent maximum between deadlines. Kember retains the additional condition
   in the table above.
3. Without a graded assignment or exam, SDT competence and Tinto academic
   integration each lose 0.02 only if an active course had an assignment,
   midterm or final due. The amounts come from `_COMPETENCE_EROSION` and
   `_ACADEMIC_EROSION`. Efficacy, raw mastery and other weekly effects still apply.

The engine starts each term with an empty `missed_streak_by_course` and rejects
overrides of that field. A scalar `missed_assignments_streak` override lasts
until the first assignment, when the engine recomputes it from course history.
Direct calls to `update_needs` and `update_integration` default to
`assessment_due=True`. The engine supplies the student's active calendar.
No setting restores the previous rules.

### Scale of transactional distance

With the default weights, each student-course pair has distance

`0.5 + 0.35 × (structure_level − 0.5) − 0.30 × (dialogue_frequency − 0.5) − 0.25 × (learner_autonomy − 0.5) − 0.10 × (instructor_responsiveness − 0.5)`.

SynthEd clips each result to [0, 1] before averaging over active courses. With no active courses the average defaults to 0.5. When all four inputs are 0.5, the result is 0.5 even when Sobol sampling varies the weights. This anchors the midpoint without forcing the population mean to 0.5.

An average below 0.5 contributes positively to Moore's weekly engagement update and each of Kember's cost-benefit recalculations. Above 0.5, both contributions are negative. With the default courses, student averages can fall on either side of both 0.5 and 0.55. In Baulke phase 0, an average strictly above 0.55 can trigger non-fit when engagement is below the soft threshold. The four weights, the neutral point of 0.5 and the 0.55 threshold are modeling assumptions without a numerical source.

---

## 🧩 Factor Clusters

Organized using Rovai's (2003) composite persistence model:

| Cluster | Attributes | Source |
|---------|------------|--------|
| **Student Characteristics** | personality (Big Five), goal_commitment, ode_beliefs | Tinto, Kember, Costa & McCrae |
| **Student Skills** | self_regulation, digital_literacy, time_management, learner_autonomy | Rovai (digital literacy, time management), Moore (autonomy); self_regulation is a SynthEd addition |
| **External Factors** | employment_intensity, family_responsibility_level, financial_stress | Bean & Metzner, Economic Rationality |
| **Internal Factors** | academic_integration, social_integration, self_efficacy, motivation_type | Tinto, Bandura, Deci & Ryan |
| **Emergent Properties** | `social_presence`, `cognitive_presence`, `teaching_presence` (emergent; stored on `SimulationState.coi_state`, not on `StudentPersona`) | Garrison et al. |
| **Network Properties** | network_degree, peer influence, dropout contagion | Epstein & Axtell |

---

### Population model

[Attribute roles](GUIDE.md#population-attributes-and-outcomes) distinguish
descriptive labels from variables that influence the equations. The model
does not infer educational differences from gender, device or learning style.

**Conditional draws.** Employment, family responsibility and disability
each have a prevalence draw and a potential magnitude. The factory draws
both before masking the magnitude to zero for absent cases. This preserves
the original conditional distributions and clips while matching each
student's unrelated random inputs across prevalence scenarios. It does
not require a fixed number of raw generator words for a beta variate.
The same variate is requested in either branch. Earlier draws that
depend on other settings remain outside this guarantee.
See the [seeded comparison](RATE_CHANGES.md). The original trait and
semester-break studies below predate the change to conditional draws.

**Self-regulation.** Let C be conscientiousness, drawn from a normal distribution with mean 0.5 and SD 0.15, clipped to [0.05, 0.95]. Before clipping the traits, the original model implied `r = 0.5 × 0.15 / 0.125 = 0.60`. This is a modeling assumption inherited from the original parameters. No numerical source supports it.

For independent standard normal Z, the input is `m + (r s / 0.15)(C − 0.5) + s sqrt(1 − r²) Z`. The solver finds m and s by matching the mean and SD after clipping to [0.05, 0.95] and rounding to hundredths. It integrates over C, including the probability at both ends, and sums probabilities across half-cent thresholds. The default m = 0.46 and s = 0.125 recover a loading of 0.5 and residual SD of 0.10. The default and preset calculations retain the original arithmetic order.

Clipping C, clipping the result and rounding can change observed correlations. At the default target mean, N=1,000 and seeds 42, 7 and 123, the mean observed correlations at target SDs 0.08, 0.125 and 0.20 were 0.5993, 0.6002 and 0.5974. No sample correlation is enforced. A constant score has undefined correlation.

For target mean μ between two neighboring hundredths a and b, the lowest possible variance on that grid is `(μ − a)(b − μ)` (zero on a grid point). The upper bound is `(μ − 0.05)(0.95 − μ)`. Both are strict bounds for a positive finite input SD. The upper SD is approached only as s tends to infinity. The solver rejects positive targets within `MIN_SD_CLEARANCE = sqrt(machine epsilon)` (about 1.49 × 10⁻⁸ score units) of either SD limit. A separate constant-score case permits SD zero at a grid point. `MOMENT_ATOL = 1e-10` is the absolute acceptance tolerance for each stored moment, one hundred-millionth of a stored step. The solver rejects unresolved residuals. These numerical safeguards do not change validation thresholds.

**Financial stress.** For the configured socioeconomic mix and family rate, solve for the normal location giving the requested stored mean. The SD of 0.18, offsets of +0.25/0/−0.20 for low/middle/high socioeconomic status and addition of 0.10 times the recorded family responsibility level are modeling assumptions. This level is zero without family duties. Otherwise it follows Beta(2,4) with a floor of 0.05 and rounding to hundredths. The solver averages over these discrete offsets and the rounding thresholds after clipping stress to [0, 1]. Normal tails exclude exact population means of 0 and 1.

At the defaults, 5.04% of students had recorded stress 1.00 in both versions. Raw draws at or above 1 accounted for 4.84% of all students and rounding from below 1 for 0.20%. The corresponding low-SES shares were 14.82% and 0.59% (15.41% total). These are averages of seed-specific proportions for 5,000 students per seed, 42, 7 and 123. The mass at 1.00 remains part of the model.

**Education and time away.** The completion ages 17 (high school), 19 (associate) and 21 (bachelor) are modeling assumptions. The 50% high school, 30% associate and 20% bachelor shares and four-year exponential scale are also assumptions. They have no population benchmark here.

Age follows the existing whole-year Beta(2,5) law. Write x for the probability of ages below 19 and z for ages 21 and above. A requested school/associate/bachelor mix (h, a, b) is feasible exactly when x ≤ h and b ≤ z. The youngest group must take school and the oldest takes bachelor with conditional probability b/z when z is positive. Allocate the remaining places in both eligible groups in proportion to h − x and a. The remaining table has no prohibited cells, so independence there minimizes relative entropy from the independent age and degree model. This preserves the requested shares in expectation and agrees with independent iterative proportional fitting.

For a student aged A with minimum completion age M, the gap is the integer part of an exponential draw conditioned to be below A − M + 1. This retains the original probabilities relative to one another among feasible integer years. The resulting gap feeds the existing academic integration penalty of 0.02 per year up to ten years. Education also feeds academic skills. These paths can change later outcomes at a fixed seed.

## ⚖️ Design Decision: ODE is not Campus

Following Bean & Metzner's emphasis on non-traditional students, SynthEd **weights external/environmental factors higher than social integration** in the initial `base_dropout_risk` formula:

- Social integration is capped at 0.80 in population generation and weekly integration updates. Its coefficient is 0.04 in initial `base_engagement_probability`; the default weekly Tinto engagement coefficient is 0.02.
- The external-risk block has nominal coefficients totaling 0.30 for work, family, finances **and internet reliability**. Input transformations, scaling and clipping mean this is not a fixed 30% share of an individual's risk or of observed dropouts.
- These are modeling choices for the ODL context. Actual withdrawal emerges from weekly dynamics, the Baulke decision process and the separate unavoidable-withdrawal process.
- Unavoidable withdrawal, positive events and shared engagement decline are simulation mechanisms. Their modules are in `synthed/simulation/`, outside `theories/`. The default withdrawal rate (0.003 per semester) and the weights of the withdrawal reasons are modeling assumptions without a cited source.
- The [withdrawal assumptions](PARAMETER_PROVENANCE.md#forced-withdrawal) section keeps `career_change` as the existing label for a work change assumed to prevent continued study. The mechanism cannot distinguish voluntary job changes.

**Ongoing pressure and shocks.** Coping reduces the weekly engagement loss from ongoing pressures. A temporary shock adds a separate loss, independent of coping. Employment, family responsibilities and financial stress influence how often shocks start. The model draws a duration and magnitude without assigning a specific cause. Financial stress also affects initial engagement, entry risk, perceived cost-benefit, ongoing pressure, opportunity cost and academic exhaustion.

**Shock timing in the dropout decision.** The phase 2 → 3 shortcut requires a shock magnitude above 0.70 by default. In phase 4, after the recovery check, an active shock of any magnitude contributes one trigger to the weekly decision. Both rules are modeling assumptions. A three-week shock starting in week 2 counts in weeks 2, 3 and 4, including the final week when the remaining counter has reached zero. A one-week shock counts only on arrival. A new shock may start the following week. The active signal ends at the term boundary.

Financial stress above 0.70 used to contribute a trigger every eligible week. The new rule replaces only that trigger. Low engagement, missed assignments, low cost-benefit, exhaustion, low perceived mastery and the withdrawal deadline still contribute separately. Scheduled positive events and unavoidable withdrawals are separate mechanisms.

**Positive events.** The four default events in a 14-week term give each participating student the same nominal increments. Across all four, these total +0.08 engagement, +0.035 social integration, +0.03 perceived cost-benefit and +0.03 teaching presence. These are assumptions before clipping. Students who leave early miss later events. Each event also contributes to exhaustion recovery. An empty `positive_events` mapping disables the schedule. The separate `scheduled_events` calendar supplies descriptive labels only.

### Phase thresholds in sensitivity designs

The model allows independent engagement gates. When the hard non-fit
threshold reaches or exceeds the soft threshold, the hard condition
already covers every engagement level that can activate the soft
condition, including the mastery pathway.

For independent uniform draws over the raw bounds at `dfacd54`, the order
hard non-fit > 1→2 > 2→3 > 3→4 holds in 31.54% of the built-in domain
and 15.40% of the default generated domain. Separately, hard ≥ soft in
40.00% and 39.06% respectively. The first calculation integrates the
probability of a higher hard gate times the probability of two lower,
descending gates over the 1→2 range. The second integrates the probability
of hard ≥ soft over the soft range. Unsampled coordinates are fixed at
their defaults. These are parameter-space volumes before institutional
scaling. They say nothing about the frequency of student transitions.
The [optional order check](GUIDE.md#optional-phase-ordering) enforces
both order constraints across the whole supplied domain.

### Registration at term close

The [enrollment model](GUIDE.md#enrollment-history) uses a separate
registration record for each student and term. The following transitions are
modeling assumptions. With the option off, phase 5 still means immediate
withdrawal, including in the last week.

With enrollment enabled, students who finish the term in phase 4 receive
ordinary grades. Each misses the next registration with probability
`base_dropout_risk`. The same entry risk scales the weekly phase 4 → 5
decision when triggers fire. Interpreting it directly as a probability
**per term** at registration is a modeling assumption without an empirical
source. A [separate draw](RANDOM_STREAMS.md#registration-draws) replaces
the previous automatic miss. Students who register continue through an
ordinary break. Partial terms never trigger a registration decision.

A behavioral transition to phase 5 in the last calendar week always
schedules nonrenewal and keeps ordinary grades, an exception to
[#170 K6](https://github.com/theaiagent/SynthEd/issues/170).
The term's `dropout_phase` stays at 5 and `dropout_week` stays empty.
A pending miss affects dropout only at the next registration. Earlier
behavioral withdrawals remain permanent. All unavoidable events retain their withdrawal in the event term.
Death is permanent. Serious illness, family emergency, forced relocation,
career change, military deployment and legal issues start an absence at the
next registration. Eligibility to return after those six events is an assumption.

**Return.** Each completed semester away contributes one application of the
[break rules](#semester-breaks) to cost-benefit, social integration, exhaustion,
coping and the three presences. By default, engagement starts from the updated persona
when the student returns. With numeric recovery, each full term away
applies one capped adjustment. There is no extra step on return.
Return requires cost-benefit strictly above the configurable `return_threshold`
(default 0.40, an assumption). A return resets the phase to 0 and preserves
identity, entry `base_dropout_risk`, transcript GPA and raw mastery. Passed
courses and their grades stay in the original term records. The same course
catalog can be taken again, as for continuing students. The live peer network
still decays weekly and once per break. Returning students keep any surviving
links. No absent weeks are added to academic or engagement histories.

**Removal.** Before another missed registration can count, a qualifying
student returns and the streak resets. Otherwise the Nth consecutive miss
ends enrollment. At N = 1 the first miss triggers removal before any full
term away. There is no return after removal. The institutional setting
`removal_after` defaults to four as a modeling assumption.
It does not represent a legal requirement.

**Measurement.** At the end of each semester, current dropout is the number
of students in `not_registered`, `withdrawn` or `removed` divided by the
original cohort size. A returning student who finishes enrolled leaves that
numerator. The share who have ever left can only increase or stay constant.
A return and another withdrawal in one term contribute one return event and
one current withdrawal. The [reporting guide](GUIDE.md#enrollment-history)
lists the validation groups and the limits of the unchanged references.

The [measured curve](DROPOUT_TARGETING.md) uses current dropout. At the
default base rate of 0.46, the five training cohorts averaged 27.28%,
53.84%, 60.60% and 62.64% over terms 1–4. At term four, 68.20% had
left at least once. Each cohort contained 500 students. With enrollment
modeling off, the permanent withdrawal means at the same base rate were
32.28%, 49.52%, 58.52% and 63.24%. Both curves include the
[shared engagement decline](#shared-engagement-decline) and the updated
social integration rule.

### Return rule comparison

This comparison predates the change to phase 4 registration and social integration.
The experiment at `f5dedb4` used 1,000 students, eight 14-week terms and
the same cohorts for each rule. Percentages are means of the separate rates
for seeds 42, 7 and 123. Only A is the default rule in the enrollment model.
B and C were comparisons. C also required engagement above the existing
phase 4 to 3 recovery cutoff (0.35 at the default institution).

| Rule | Return after 1 / 2 / 3 missed terms | Total returned | Withdrew in first term back | Out at term 4 | Out at term 8 |
| --- | --- | --- | --- | --- | --- |
| A · cost-benefit > 0.40 | 31.46% / 20.11% / 16.46% | 68.03% | 56.67% | 74.40% | 83.47% |
| B · cost-benefit > 0.45 | 1.05% / 14.50% / 23.35% | 38.90% | 37.46% | 76.60% | 83.47% |
| C · B plus engagement | 0.65% / 0.14% / 0.26% | 1.04% | 19.44% | 79.00% | 86.63% |

The first two columns of rates follow the students recorded as `not_registered`
in term 2 through return or removal in term 5. Under A, returns concentrated
early. Of those who returned in this group, 75.92% did so after one or two
missed terms. The withdrawal column covers everyone's first return through
term 8, including later absences. More than half of A's returnees withdrew
in their first term back. C had just 11 first returnees across the three seeds,
of whom two withdrew that term. Its seed mean is particularly unstable.
The last two columns count everyone outside enrollment at term close as a
share of the original cohort. Different rules admit different students.

Counting **all** students who did not enter term 2, including permanent withdrawals, 16.76% returned in term 3 under A (82/466, 81/497 and 78/476). This simulated rate has no population benchmark and is not a calibration target.

### Semester breaks

Engagement can restart from the carried persona while the [weekly
decline](#shared-engagement-decline) continues from the start of the run.
Changing `engagement_recovery` affects the starting level only. Course
calendars, event weeks and phase timing still use the local term week.

The following `SemesterCarryOverConfig` defaults are modeling assumptions. The changes apply once per break to students continuing into the next term.

| Setting | Effect |
|---|---|
| `cost_benefit_recovery` | Add 0.03 to perceived cost-benefit and clip to [0.01, 0.95]. |
| `engagement_recovery` | Default `None`. Initialize engagement from the carried persona's `base_engagement_probability`, as in term one. This modeling assumption has no numerical source. A numeric value adds that amount to the previous engagement instead. Set `0.05` for the earlier rule. |
| `engagement_recovery_cap` | Default 0.80. With numeric recovery, cap the gain without reducing engagement already above the cap. The lower bound is 0.01. A custom cap requires numeric recovery. |
| `dropout_phase_regression` | Move back one phase, stopping at phase 0. |
| `social_integration_decay` | Keep 70% of the distance from the student's first-term value. Each break, including each full term away, applies `initial + 0.70 × (current − initial)`, then clips to [0.01, 0.95]. The reference stays fixed even as the carried persona changes. |
| `coping_retention` | Keep 70% of the current coping value before clipping. |
| `exhaustion_recovery` | Remove 60% of exhaustion. Recovery capacity carries over unchanged. |
| `network_link_decay` | Subtract 0.30 from each link strength in absolute units. Remove links that fall below 0.01. |
| `prior_gpa_blend_alpha` | With at least one graded item, use 60% cumulative transcript GPA and 40% of the previous prior GPA. Otherwise keep the previous prior GPA. In both cases store the result on the 0–4 scale to two decimal places. |

The social integration rule uses the same form as the presence rules.
It is a modeling assumption without an empirical source. Earlier versions
retained a share of the value itself, moving it toward zero. No setting
restores the earlier registration or social integration rule. See the
[paired measurements](measurements/README.md#registration-and-social-integration).

The [paired runs](measurements/README.md#engagement-at-term-start) show how
the change affects engagement, registration and validation. The peer and
transcript studies below used the earlier break rule.

**Peer ties.** Posting in the same forum adds 0.05 and attending the same live session adds
0.03. At the first break the measured network lost every link. For 200
students, seeds 42, 7 and 123 had 199, 151 and 129 mutual pairs before
the break (mean 159.67), with maximum strengths 0.05, 0.08 and 0.08
(mean 0.07). At 500 students the maxima were 0.11, 0.08 and 0.08 (mean
0.09), and at 1,000 they were 0.12, 0.09 and 0.09 (mean 0.10).
These results held with enrollment modeling both on and off.

**Transcript feedback.** Assignment and exam quality depend on
`prior_gpa / 4`. The blend therefore transmits the grade floor to raw
scores after a break. At 500 students the table compares mean second-term
raw quality over submitted assignments and exams taken, before rounding.
Term 1 interaction records matched across floors. Setting the blend weight
to zero also made term 2 interaction records identical across floors.
The last column counts a rise in prior GPA among students entering term 2.

| Seed | Floor 0.45 | Floor 0 | Either floor, blend weight 0 | Higher prior GPA |
| ---: | ---: | ---: | ---: | ---: |
| 42 | 0.5170 | 0.4876 | 0.4960 | 77.62% |
| 7 | 0.5159 | 0.4869 | 0.4998 | 78.11% |
| 123 | 0.5149 | 0.4883 | 0.4990 | 74.80% |
| Mean | 0.5159 | 0.4876 | 0.4983 | 76.84% |

At 1,000 students, the table follows the same people in each term to
separate changes in prior GPA from changes in attendance. It includes only
students who entered all four terms. SD uses the population denominator.

| Seed | Students | Prior GPA means, terms 1–4 | Prior GPA SDs, terms 1–4 |
| ---: | ---: | --- | --- |
| 42 | 245 | 2.397, 2.729, 2.856, 2.903 | 0.799, 0.414, 0.261, 0.193 |
| 7 | 217 | 2.436, 2.746, 2.858, 2.899 | 0.738, 0.378, 0.240, 0.182 |
| 123 | 217 | 2.454, 2.760, 2.874, 2.917 | 0.787, 0.418, 0.278, 0.213 |
| Mean | 226.33 | 2.429, 2.745, 2.863, 2.906 | 0.775, 0.403, 0.259, 0.196 |

These measurements use `f8d5383` and 14-week terms. Both GPA tables explicitly
enable `model_enrollment=True`, now the default for new runs.
Other settings use their defaults unless specified. Means give equal weight
to each seed before rounding. These are simulated effects of model assumptions.

---

## 🌐 Emergent Properties

**Group size.** Each week, forum posters and live attendees form separate
groups per course and activity. Below 40 distinct members all pairs are
proposed. At 40 or more each member proposes 20 peers. An incoming
proposal can add another neighbor, subject to the limit of 25 on both
students' lists. The model keeps this cohort dependence because students
share the course activity. It assumes no separate tutorial sections.
For degree `d`, proposed weekly increases are `min(0.003 × d, 0.02)`
for social integration and `min(0.005 × d, 0.03)` for social presence.
These values and group rules are assumptions. See the
[cohort size comparison](GUIDE.md#cohort-size-and-peer-exposure).

SynthEd implements peer mechanisms inspired by Epstein & Axtell's ABSS framework that can produce **emergent collective phenomena**:

- **Dropout clustering:** Connected students influence each other's engagement; neighbors in dropout phases 4 or 5 add an engagement penalty. Unavoidable withdrawal alone does not advance the dropout phase.
- **Unequal connectivity:** Links form through shared forum posting and live-session attendance. Work and family pressures can reduce engagement and thus opportunities to connect; fewer connections are a possible outcome, not a fixed rule.
- **Social presence reinforcement:** Network degree boosts social integration and CoI social presence. Teaching presence is updated from course dialogue, instructor responsiveness and support access; the network does not directly amplify teaching presence.

**Random streams.** Persona draws retain the root stream. Child paths separate names, backstory selection, the screening design, simulation and OULAD export. Weekly simulation uses one network path and stable student paths indexed by absolute week across terms. This isolates draw positions. An earlier outcome can still affect later behavior through state and ties.

**Timing of peer influence.** The engine processes individual behavior first, then forms the network in stable display-label order. Immediately before peer influence it copies engagement and dropout phase once for the entire cohort. Both peer channels read those values for the whole step. Each student's own subsequent dropout update sees that student's new bounded engagement. This synchronous model replaces the earlier sequential exposure to already updated neighbors. It is a separate modeling assumption. See the [measured changes](RANDOM_STREAMS.md).

**Attendance and bounds.** At full employment, `_LIVE_EMPLOYED_PENALTY` is the fraction of live-session attendance probability retained. Its assumed default is 0.40. Raising it increases attendance probability for employed students, all else equal. Peer updates use `EngineConfig`'s `_ENGAGEMENT_CLIP_LO` and `_ENGAGEMENT_CLIP_HI` (default assumptions 0.01 and 0.99). When called without the engine configuration or with an explicit peer override, the module uses its own pair. The engine still enforces its bounds after peer changes.

---

## 🏛️ Institutional Quality

Institutional conditions are represented as configurable influences on student dynamics. [Gonzalez et al. (2025)](https://doi.org/10.1371/journal.pone.0327643) studied 1,402 Portuguese university students in a cross-sectional survey: their model explained **51% of variance in dropout intention**, with academic exhaustion as the strongest predictor. These findings concern dropout intention in that sample; they do not quantify a share of actual dropouts caused by institutional factors. SynthEd's five `InstitutionalConfig` parameters are modeling choices, not coefficients estimated in that study:

| Parameter | Implemented Mechanism |
|-----------|----------------------|
| `instructional_design_quality` | Scales assignment/exam quality weights and Kember's response to graded quality |
| `teaching_presence_baseline` | Directly initializes CoI teaching presence |
| `support_services_quality` | Scales exhaustion recovery and Baulke transition/recovery thresholds |
| `technology_quality` | Scales literacy-floor terms in LMS-login and forum-reading rates |
| `curriculum_flexibility` | Inversely scales exhaustion from assignments due in active courses |

Each parameter ranges from 0 to 1. The `scale_by()` function multiplies a constant by `low + (high - low) * inst_param`. At 0.5 the multiplier is `(low + high) / 2`, which equals 1 for the assumed default bounds of 0.7 and 1.3. Changing only one of `_INST_QUALITY_SCALE_LOW` and `_INST_QUALITY_SCALE_HIGH` therefore changes assignment and exam quality weights even at 0.5. Teaching presence initialization uses the baseline directly.

Technology quality can affect engagement through forum reading and Tinto's social integration update. Curriculum flexibility changes the exhaustion attributed to assignments due in active courses. Exhaustion is a deterministic index given that schedule, the student's traits, prior state, institutional settings and positive events. It ignores actual weekly activity records, including whether the student submitted the assignments. These indirect paths alone do not establish the size of any effect on dropout.

---

## 📊 Grading and Outcome Classification

SynthEd supports two grading methods via `GradingConfig`:

- **Absolute grading** (default): Eligible enrollments are classified against fixed thresholds (`pass_threshold`, `distinction_threshold`) after applying `grade_floor + (1 - grade_floor) * raw_course_grade`.
- **Relative grading** (`grading_method="relative"`): Applies t-score standardization to the raw grades of one course's eligible enrollments and classifies the t-scores with cut-offs that depend on the mean floor-adjusted grade of the cohort (`relative_cutoff_table`). The default cut-offs are taken from two published university rules; mapping their letter grades CC and AA to `Pass` and `Distinction` is a modeling assumption (see the [guide](GUIDE.md#relative-grading-curve-based)). Automatically falls back to absolute grading with fewer than 2 graded enrollments or zero or near-zero raw-score variance (std < 1e-9). Optional dual-hurdle checks still use floor-adjusted component scores.

Under both methods a midterm requirement is checked only when an eligibility threshold or a midterm hurdle is configured, so without either rule final-only (`exam_only`) grading needs no midterm work; mixed and continuous grades still use the midterm components. When it is required, an enrollment that is not withdrawn and has no score in any positively weighted midterm component gets `Fail` under every `missing_policy`; a real score of 0 counts as evidence and is floor-adjusted.

The engine keeps two performance tracks: `cumulative_gpa` is the mean floor-adjusted assignment/exam quality on a 4.0 scale, while `perceived_mastery` is the raw mean quality on [0, 1] (0.5 before any graded items). Kember, SDT competence and Baulke's mastery conditions use the raw track. Neither is a course grade, and none is computed from the other. The course grade is a separate raw [0, 1] value or `None`, calculated per enrollment from the configured assessment mode and components. Continuous grading returns the complete weighted component aggregate; outer midterm/final weights and the final score are ignored in this calculation, while explicit eligibility and hurdle requirements still apply. The engine keeps each enrolled course's unrounded midterm, assignment and forum scores in `SimulationState.course_records` and its final in `final_scores_by_course`, rebuilt at every term start and not accepted as starting overrides. Outcomes are `Withdrawn`, `Fail`, `Pass` or `Distinction`; withdrawal takes precedence, and missing required grading inputs or unmet eligibility requirements produce `Fail`.

The standard `outcomes.csv` exports transcript GPA as `final_gpa` (blank when no items were graded) and the student's course totals. It does not export `perceived_mastery`. The pipeline report and the optional OULAD export use the course outcomes.

In OULAD output, `studentInfo.final_result` carries the course decision. The placeholder `assessments.weight` omits forum contributions and assigns a weight of zero to midterms. Click counts are export assumptions. See the [measurement and replay notes](GUIDE.md#replaying-and-interpreting-an-oulad-export) before interpreting either field.

The engine assigns a grade, an outcome and a reason to every enrollment, defined as student x course x semester (`SimulationState.course_outcomes`, `course_outcomes.csv`). The same grading policy is applied to one course's evidence at a time. A component the course does not offer is left out under both missing policies, while a missed one follows `missing_policy`. In the modes that require a final, a course whose final was offered and not sat is failed. A course that needs a final, through the mode or a final hurdle, has no outcome if that final lies outside the simulated weeks. Relative grading forms one cohort per course. A student as a whole has no outcome: the courses taken, passed and graded and the mean course grade are reported instead, and the mean leaves out courses without a grade. These are modeling decisions without an empirical source. See the [guide](GUIDE.md#course-outcomes) for the reasons, their order and the default results.

---

## 📁 Project Structure

```
SynthEd/
├── synthed/
│   ├── agents/
│   │   ├── persona.py          # StudentPersona, PersonaConfig, BigFiveTraits
│   │   ├── factory.py          # Calibrated population generation
│   │   ├── name_pools.py       # Culturally diverse name generation
│   │   └── backstory_templates.py  # 7 templates, 12 life events, 8 contexts
│   ├── simulation/
│   │   ├── engine.py            # Orchestrator (delegates to theories/)
│   │   ├── engagement_decline.py # Common weekly deduction across terms
│   │   ├── enrollment.py        # Registration status and pending nonrenewal
│   │   ├── engine_config.py     # EngineConfig frozen dataclass (70 constants)
│   │   ├── grading.py           # GradingConfig + outcome classification
│   │   ├── course_grading.py    # Grade, outcome and reason of each course enrollment
│   │   ├── state.py             # SimulationState + state management (extracted from engine)
│   │   ├── statistics.py        # summary_statistics (extracted from engine)
│   │   ├── environment.py       # ODL course structure + positive events
│   │   ├── positive_events.py   # Positive-event effects (mechanism, not a theory)
│   │   ├── unavoidable_withdrawal.py # Life-event withdrawal (mechanism, not a theory)
│   │   ├── social_network.py    # Peer network with link decay
│   │   ├── semester.py          # Multi-semester with carry-over
│   │   ├── institutional.py     # InstitutionalConfig (5 quality parameters)
│   │   └── theories/            # 10 theory modules + protocol
│   ├── data_output/
│   │   ├── exporter.py          # CSV export (5 standard files)
│   │   ├── oulad_exporter.py    # OULAD-compatible 7-table export
│   │   └── oulad_mappings.py    # OULAD schema mappings
│   ├── validation/
│   │   ├── validator.py         # Conditional distribution, correlation, temporal, privacy and backstory checks
│   │   ├── report_contract.py   # Check statuses, validation levels and summary counts
│   │   └── types.py             # ReferenceStatistics, ValidationResult
│   ├── analysis/
│   │   ├── sensitivity.py       # OAT grid and multi-seed endpoint slopes
│   │   ├── _calibration_seeds.py # Training and holdout cohorts
│   │   ├── _seeds.py            # Validation of simulation seed lists
│   │   ├── _sobol_cross.py      # Cross-seed indices and paired bootstrap intervals
│   │   ├── sobol_sensitivity.py # Sobol screening and signed parameter ranks (66 params)
│   │   ├── trait_calibrator.py  # Optuna Bayesian optimization
│   │   ├── oulad_targets.py     # OULAD reference data extraction
│   │   ├── oulad_validator.py   # Per-seed and aggregate checks against OULAD
│   │   ├── auto_bounds.py       # Adaptive parameter bounds
│   │   ├── parameter_constraints.py # Ordered engine constants: range checks and narrowing
│   │   ├── nsga2_calibrator.py  # NSGA-II multi-objective calibration
│   │   ├── pareto_utils.py      # Pareto front utilities
│   │   └── _sim_runner.py       # Shared simulation runner
│   ├── benchmarks/
│   │   ├── profiles.py          # Default benchmark profile
│   │   └── generator.py         # Benchmark dataset generator + report
│   ├── dashboard/
│   │   ├── __main__.py          # `python -m synthed.dashboard` entry point
│   │   ├── app.py               # Reactive UI, session tasks and result delivery
│   │   ├── jobs.py              # Single simulation worker shared across sessions
│   │   ├── theme.py             # Dark/light theme color palette (WCAG AA contrast)
│   │   ├── charts.py            # Plotly chart builders (on-screen)
│   │   ├── config_bridge.py     # Validated dashboard imports, control bindings and saved configuration
│   │   └── components/          # param_panel, distribution_editor, warnings, results_panel, calibrate_panel
│   ├── report/
│   │   ├── generator.py         # HTML/PDF report generator (optional deps: jinja2, playwright)
│   │   ├── charts.py            # Print-friendly chart builders (white bg, dark text)
│   │   ├── chart_data.py        # Values the report and dashboard charts are drawn from
│   │   ├── errors.py            # ReportRenderingError and its messages
│   │   ├── translations.py      # i18n strings (EN/TR)
│   │   └── templates/report.html
│   ├── utils/
│   │   ├── histogram.py         # Exact binned counts of a sample, for charts
│   │   ├── llm.py               # OpenAI wrapper with cache, cost, streaming
│   │   ├── llm_memory.py        # Immutable ConversationMemory
│   │   ├── log_config.py        # Logging configuration
│   │   ├── random_streams.py    # Component and student stream keys
│   │   └── validation.py        # Input validation utilities
│   ├── calibration.py           # CalibrationMap: target dropout -> params
│   ├── doc_facts.py             # Documentation consistency checker
│   ├── pipeline_config.py       # PipelineConfig frozen dataclass (18 params)
│   └── pipeline.py              # End-to-end orchestrator
├── tests/                       # 3971 pytest tests across 130 files
├── docs/
│   ├── GUIDE.md                 # User guide
│   ├── THEORY.md                # This file
│   ├── CALIBRATION_METHODOLOGY.md # Sobol and NSGA-II calibration: design, results, limits
│   ├── DROPOUT_TARGETING.md     # Dropout targeting curves and their measurement
│   ├── LONG_HORIZON_DIAGNOSIS.md # Why dropout is high over several semesters
│   ├── RUNTIME_LIMITS.md        # Installation, worker failures and measured resource use
│   └── measurements/            # Raw JSON measurements behind these documents
├── calibration_output/          # Stored results of the NSGA-II calibration runs
├── configs/default.json         # Example configuration for --config
├── scripts/                     # Model measurements, runtime checks and CI test badge
├── oulad/                       # Not in the repository: put the downloaded OULAD CSV files here — Kuzilek et al. (2017) doi:10.1038/sdata.2017.171
├── run_pipeline.py              # CLI entry point
├── run_calibration.py           # Sobol + NSGA-II calibration entry point
└── README.md
```

---

## ✅ Validation Suite

`SyntheticDataValidator` emits 24 checks with default reference settings when temporal assessment is requested, including 2 backstory checks. Without non-empty text, both backstory checks are `not_assessed`; text absence does not establish whether enrichment was attempted. Configuring pass/distinction reference rates adds up to 2 checks (26 in total). Missing, insufficient, constant or non-finite correlation inputs produce visible `not_assessed` rows with a reason and null measurements. Omitting temporal input (`weekly_engagement=None`) omits its 3 checks; requesting it with an empty mapping emits them as unassessed. Not every check is a statistical hypothesis test. Checks span 5 levels:

| Level | Tests | Method |
|-------|-------|--------|
| **L1: Distributions** | age, gender, employment, prior GPA, dropout | Discrete one-sample KS, chi-squared, proportion Z-test, exact binomial boundary, range check |
| **L2: Correlations and outcomes** | conscientiousness-dropout, self-efficacy-engagement, self-regulation-engagement, financial-stress-dropout, goal-commitment-engagement, autonomy-engagement, CoI-engagement, network-engagement, cost-benefit-engagement, final GPA-dropout, engagement-final GPA, SDT motivation, Baulke phases; optional pass/distinction rates per course enrollment | One-sided point-biserial r, Pearson r and t-test at the validator's significance level; phase-proportion and outcome-rate checks |
| **L3: Temporal** | engagement divergence, negative trend, early attrition | Mean difference, proportion, timing |
| **L4: Privacy** | k-anonymity approximation | Grouping by age, gender and socioeconomic level; an informational check, not a general privacy guarantee |
| **L5: Backstory** | non-empty rate, attribute relevance | Whole-cohort text coverage and keyword relevance among non-empty texts; N/A when no text is available |

**Validation inputs:** `_prepare_validation_data()` forwards persona `backstory` and the outcomes of each student's course enrollments over all semesters. The optional outcome-rate checks use the enrollment as their unit and all enrollments as their denominator; Pass excludes Distinction, while Fail and Withdrawn remain in the denominator. Labels must be exactly `Pass`, `Distinction`, `Fail` or `Withdrawn`. Any enrollment without an outcome (its final lies outside the simulated weeks), an unknown label, a student without the list or an empty input makes each configured rate `not_assessed`, with counts and null measurements; only students who stayed can lack an outcome, so dropping those enrollments would bias the rates towards withdrawal. Each check passes only when its absolute reference difference is strictly below 15 percentage points; a `None` reference omits that check.

**Reference proportions:** `employment_rate`, `dropout_rate`, `pass_rate` and `distinction_rate` must be finite real numbers in [0, 1]; strings, booleans and nonscalar values are rejected. Only the optional pass/distinction references accept `None`. Accepted real scalars, including fractions, use floating-point arithmetic and report values without mutating the supplied references. Employment and dropout without a configured `dropout_range` retain the proportion Z-test for interior reference rates. At reference 0 or 1, the exact degenerate binomial null gives p=1 only for complete agreement, otherwise p=0; no Z-statistic is defined. These rows use the metric `Exact binomial boundary` and the existing effective-alpha pass rule. Empty employment/dropout samples are `not_assessed`, with `reason=empty_sample; n=0` and null measurements. A zero or non-finite interior standard error raises `ValueError`. The configured dropout range check and its strict constructor bounds (`0 < lower < upper < 1`) are unchanged.

A student counts as employed when `employment_intensity` is at least 0.05, the lowest value the generator gives an employed student; a student without employment has 0. The same rule holds for `family_responsibility_level` and family responsibilities. The validator, the population summary, the report and the prompts use this one definition, so a population generated with `employment_rate=1.0` has a validated rate of 1.0. It is a marker inside the model and makes no claim about real employment status.

Backstory coverage uses all student rows, including missing, whitespace-only and non-text values. Keyword relevance uses only non-empty strings. Existing passing thresholds remain 50% coverage and 30% relevance; the displayed reference values are 80% and 50%, respectively. These checks describe text coverage and keyword matches, not narrative fidelity or enrichment success. Adding visible N/A rows changes total counts without increasing assessed counts; passing text checks change the assessed counts.

**Summary:** the report states counts and no letter grade. `summary` exposes `total_tests`, `assessed_tests`, `passed`, `failed`, `not_assessed`, `pass_rate` (passed over assessed, `null` with no assessed check; a summary-only report of an earlier version keeps the value it stored), `assessment_complete` (false whenever an emitted check is unassessed) and `by_level`, one entry per level with the same five counts; every row carries its `level`. `not_assessed` is separate from failure. The checks are of different kinds: four rows pass when a null hypothesis is not rejected, twelve pass when a relationship is significant in the expected direction, and the rest meet a fixed heuristic. An unweighted share of such rows has no sourced cut-off, so the A to F grade of earlier versions (cut-offs 90, 75, 60 and 40%) was removed in 2.0 together with `overall_quality` and `quality_grade()`. Tables and radar charts disclose coverage, and radar scores exclude unassessed checks. Historical rows without a status derive it from their boolean `passed` and have no level; summary-only historical reports keep their counts, treat their total as assessed, and their stored letter is not shown. New pipeline JSON forbids NaN/Infinity.

**Whole-year ages.** This is a generator consistency check. Agreement with a real population needs separate evidence. For bounds `lo < hi`, the probability below integer age k is the Beta(2, 5) CDF at (k − lo)/(hi − lo), bounded to [0, 1]. Differences at successive boundaries give the age probabilities. The pipeline uses the generator's configured `age_range`. Ages outside its whole-year support fail, and a single possible age needs only a support check.

Starting at the youngest age, pool adjacent years until each group expects at least five observations. Merge a smaller final tail into the preceding group. Only the sample size and the reference distribution determine the groups. With fewer than two usable groups the comparison is unassessed. Otherwise Pearson's chi-squared test uses one fewer degree of freedom than the number of groups. The [conventional approximation rule](https://docs.scipy.org/doc/scipy/reference/generated/scipy.stats.chisquare.html#notes) refers to both observed and expected counts. SynthEd uses the expected counts alone to fix groups before observing the sample. Pooling reduces sensitivity to differences within a group. The observed mean and SD appear alongside descriptive `age_mean` and `age_std`. Neither reference number enters the decision.

**Prior GPA.** The independent `ReferenceStatistics.prior_gpa_mean` and `prior_gpa_std` default to the shipped `PersonaConfig` normal parameters (2.3 and 0.8) for internal consistency. They describe the draw before clipping. At k hundredths, k = 0 through 399, the exact CDF equals the normal CDF at (k + 0.5)/100. At 4 it equals one. This includes both clipped tails and rounding. An SD of zero gives a single rounded value. Values outside the two-decimal grid fail the support check.

The one-sample KS statistic is the largest absolute gap between the two cumulative proportions on the 401 possible values. Only the p-value uses simulation. Draw 9,999 multinomial count vectors under that exact CDF with the validator seed (default 42), following the [standard Monte Carlo budget](https://docs.scipy.org/doc/scipy/reference/generated/scipy.stats.monte_carlo_test.html). The [upper-tail estimate](https://docs.scipy.org/doc/scipy/reference/generated/scipy.stats.goodness_of_fit.html#notes) is (1 + number of simulated distances at least as large as observed)/10,000. Ties count in the tail. This removes the single reference sample from the distance. The p-value still has Monte Carlo uncertainty and resolution 0.0001. If no simulated distance reaches the observation and alpha is below that resolution, the row is unassessed. An SD of zero gives exact probabilities. Age and prior GPA retain the existing effective alpha, including the adjustment above 500 observations.

**Final transcript GPA spread remains unvalidated.** On [the measured baseline](https://github.com/theaiagent/SynthEd/commit/32571431ce2d7bbaf7e5861cf146b04fd13656ca), default cohorts of 1,000 students over one 14-week semester had population SDs of **0.170303, 0.171183 and 0.172429** for seeds 42, 7 and 123 (mean **0.171305**). This is `std_final_gpa` over students with graded items. These values describe the validation-only revision and predate the stream and peer changes. The stored `gpa_std` of 0.75 describes individual OULAD assessment scores on a GPA scale. Validating transcript spread requires a sourced student-level reference ([#250](https://github.com/theaiagent/SynthEd/issues/250)). The benchmark's `gpa_mean` of 3.03 remains the calibration target for mean final GPA. Changing the prior reference leaves that target and the generated grades intact.

The twelve relationship rows (seven correlations of a persona trait with dropout or engagement, two correlations of an end-of-run state, CoI composite and network degree, with engagement, final GPA and dropout, engagement and final GPA, and the SDT group comparison) pass when the correlation or the difference of group means has the expected sign **and** the one-sided test in that direction gives p below the validator's `significance_level` (0.05 by default, not scaled with N). Their `p_value` is that one-sided p, and the row's details say so; the point-biserial rows are computed as the Pearson correlation of the 0/1 outcome, which is the same statistic. Before 2.0 the sign alone decided, which independent data meet about half the time.

**Historical control experiment.** The following totals predate the changes to the age and prior GPA checks. In two controls built from default runs (personas permuted across students; real personas with outcomes drawn independently of them), 300 replicates per seed at N=200 and 100 at N=1,000, the default model passed 19, 17 and 18 of 22 rows at N=200 and 19, 18 and 19 at N=1,000 (seeds 42, 7 and 123), the permuted-persona control 9.44, 9.54 and 9.49 on average at N=200 and 9.59, 8.47 and 9.32 at N=1,000, and the independent-outcome control 7.74, 7.65 and 7.52, and 7.63, 6.93 and 7.61; no control replicate reached the default model's count (largest 14). Of the twelve relationship rows the controls passed 2.3 to 2.6 and 0.5 to 0.7 on average: two of the twelve use only variables of the outcome rows and are untouched by the permutation. About 7 of the 22 rows pass in the default model and in both controls alike, so the whole difference lies in the twelve relationship rows. The second control also changes the marginal distributions (dropout near 35%, uniform engagement, final GPA from a narrow normal distribution), so it is not a pure no-relationship contrast. A relationship that exists can fail in a small cohort for lack of power: the default model passed 12, 10 and 11 of the twelve rows at N=200 and all twelve at N=1,000.

Read these rows with four limits. (1) Significant is not large: with a fixed level the smallest passing correlation shrinks with the cohort, so inspect the observed coefficient and its practical importance. (2) The twelve rows share outcomes and no correction for multiple tests is applied; the count of passed rows makes no family-wise claim, and false passes can cluster (one permuted-persona replicate passed 7 of the twelve). (3) `final_engagement` is the last observed week, which for a student who withdrew is the week before leaving, so the engagement rows also reflect who withdrew. Among retained students only, at N=1,000 and seeds 42, 7 and 123, goal commitment correlated with final engagement at 0.02, 0.02 and 0.04 (0.12, 0.12 and 0.16 over all students) and cost-benefit at 0.07, 0.06 and 0.08 (0.20, 0.19 and 0.22), and the SDT group means were 0.172 and 0.161, 0.170 and 0.162, and 0.167 and 0.168; the other engagement rows kept their size. (4) The GPA and dropout row covers only students with a graded item, and the SDT comparison uses a pooled-variance t-test on right-skewed engagement values. A high count therefore summarizes these implemented checks, not comprehensive empirical or literature validation. Counts from older reports are not directly comparable: reports before 2.0 passed the relationship rows on sign alone, and still older ones counted undefined checks as failures; compare coverage as well.

**Expected directions.** The nine standard correlation rows report the observed coefficient, a one-sided p-value and a direction chosen as a modeling assumption. JSON stores `reference: null` and `expected_direction` as `positive` or `negative`. A missing coefficient stays empty. Historical row identifiers are stable for downstream readers. [Bean and Metzner (1985, pp. 502–503)](https://doi.org/10.3102/00346543055004485) discuss reported financial difficulty and attrition, including mixed findings. This gives context for the expected positive direction only. Sourcing comparable effect sizes remains open in [#143](https://github.com/theaiagent/SynthEd/issues/143).

**Early attrition.** `dropout_early_attrition` measures the share of departures that occur on or before the midpoint of the planned simulation. The displayed reference of 50% and the passing threshold of 30% are modeling assumptions. In all nine default single-semester runs, too few students who left did so by week 7 of 14. The [phase progression and the run length](DROPOUT_TARGETING.md#what-the-validation-counts-mean) affect how to interpret this check. The table gives the reported shares and their arithmetic means across seeds.

| Students | Seed 42 | Seed 7 | Seed 123 | Mean |
|---|---:|---:|---:|---:|
| 200 | 16.00% | 12.00% | 14.00% | 14.00% |
| 500 | 11.29% | 8.62% | 13.19% | 11.04% |
| 1,000 | 10.04% | 8.78% | 12.87% | 10.56% |

The check can pass over a longer horizon. With two 14-week semesters, for example, the first half includes all departures through week 14.

**Dropout engagement trend:** `dropout_negative_trend_rate` counts declines only among dropout outcome rows with at least four finite engagement observations; a retained group is not required. A decline means the second half's mean is strictly below the first half's mean, splitting odd-length histories at `len(history) // 2`; ties are not declines. The reported reference and inclusive passing threshold are both 0.50, preserving the existing decision policy and correcting the former displayed 0.60. Four observations and 0.50 are model consistency policies, not empirical population estimates. Details expose `total_dropout`, `with_history`, `assessable`, `short_or_missing`, `invalid_history`, `negative`, `coverage=assessable/total_dropout` and the threshold. Missing histories remain in the total cohort; unmatched history IDs are excluded. Short histories, including short non-finite ones, are unassessable. Any history of at least four observations containing a non-finite value makes the whole trend row `not_assessed` (`reason=non_finite_history`); valid-history counts remain visible but no rate is reported. With no assessable history, the row is `not_assessed` with `reason=no_assessable_history`; zero dropout rows have zero coverage. This conditional rate can pass with low coverage and must not be read as a rate for all dropout students. Compared with older reports, the corrected denominator can change trend decisions and the count of passed checks without changing simulation outcomes; compare coverage and the trend row alongside that count. Divergence and dropout-timing policies are unchanged.

---

**Gender category support:** reference distributions require nonempty string labels and finite, non-boolean real probabilities in [0, 1], summing to 1 with only a machine-rounding allowance (`len(distribution) * math.ulp(1.0)`, using `math.fsum`). Invalid references raise `ValueError` at construction and are rechecked before assessment because their dictionary is mutable. Observed and reference categories are both retained in deterministic diagnostic order, including zero/zero categories. Missing, null, empty or non-string observed labels are counted separately; they fail with `reason=invalid_category`. Positive observations outside the reference fail with `reason=unexpected_category`, or `reason=zero_probability_category` if the reference explicitly assigns zero. These rows use `Category support check`, p=0, null statistic/synthetic values, and total/category counts; p=0 is a support-failure marker, not a chi-square p-value for malformed observations. A mixed failure reports all problems with invalid labels taking primary-reason precedence, then unexpected categories, then explicit zero probabilities. No observation is dropped or category renamed. NumPy string scalars are displayed as their literal strings.

For supported observations, zero/zero categories are excluded only from the numerical arrays; absent categories with positive reference probability still contribute expected counts. Expected counts are scaled to the full N to remove accepted machine rounding while retaining SciPy's sum consistency check. A single positive reference category with complete agreement yields statistic=0 and p=1. An empty cohort is `not_assessed`, with null measurements. Other supported cases retain Pearson chi-square and the effective-alpha rule; small expected counts still limit the asymptotic p-value approximation. This change supplies no empirical calibration, category-merging policy or evidence of population equivalence.

Accepted positive real probabilities that underflow to zero in floating-point calculation retain their exact representation in diagnostics. A supported sample then becomes `not_assessed` with `reason=unrepresentable_reference_probability` and null measurements, rather than treating a possible category as a structural zero. The supplied reference is unchanged. Ordinary representable references retain floating-point chi-square; extremely small expected counts can still overflow its statistic and trigger the existing undefined-statistic N/A handling.

Unrepresentable rational probabilities use an exact hexadecimal numerator/denominator diagnostic (`Rational(0x.../0x...)`). This avoids Python's decimal integer-to-string limit without changing interpreter settings; non-rational real values retain their representation.

Invalid observed labels also use guarded diagnostic rendering. If ordinary text conversion fails, rational values retain an exact hexadecimal ratio; other values carry an explicit `representation_unavailable` marker while remaining in the invalid count. The privacy summary uses the same safe fallback only when its ordinary gender-label conversion fails; if no representation is available, it returns `not_assessed` with `reason=unrepresentable_gender_label`. Normal quasi-identifier grouping and privacy thresholds are unchanged. Rejected reference probabilities retain field-specific error context even when the invalid value itself cannot be rendered.

Accepted string subclasses (including string enums) retain their underlying literal string payload for counting and diagnostics, even if their display method returns a different name. The original observation and reference objects are not modified.

## 🧪 Test Suite

3971 pytest tests across 130 files:

<!-- BEGIN:test_inventory -->
| Test File | Tests | Coverage |
|-----------|-------|----------|
| `test_auto_bounds.py` | 62 | auto_bounds parameter generation |
| `test_backstory_templates.py` | 17 | backstory template selection and prompt building |
| `test_baulke_institutional.py` | 11 | Baulke institutional modulation via InstitutionalConfig. |
| `test_benchmarks.py` | 20 | benchmark profiles and generator |
| `test_break_rules.py` | 22 | Registration after phase 4 and social integration over the semester break |
| `test_calibration.py` | 31 | CalibrationMap interpolation and estimation |
| `test_calibration_seed_output.py` | 20 | Calibration output distinguishes Sobol design and simulation seeds from optimizer seeds |
| `test_calibration_seed_plan.py` | 22 | Disjoint calibration, Pareto re-evaluation, validation and benchmark cohorts |
| `test_carry_over_validation.py` | 33 | Construction guards for inter-semester recovery, retention and phase regression |
| `test_chart_data.py` | 57 | What the report and dashboard charts are drawn from, and the statuses they count |
| `test_cli_summary.py` | 49 | The command-line summary reports the number of exported files as files |
| `test_coi_dynamics.py` | 52 | Community of Inquiry dynamics within a term and across the semester break |
| `test_config_api_callers.py` | 7 | The project's own callers build the pipeline from a PipelineConfig |
| `test_config_checks.py` | 81 | Values that GradingConfig, EngineConfig and PersonaConfig refuse when they are built |
| `test_continuous_grading.py` | 28 | Continuous grading gives each course its full weighted component aggregate |
| `test_correlation_references.py` | 5 | Public correlation reports distinguish expected directions from magnitudes |
| `test_course_calendar.py` | 16 | Course definitions the engine refuses to run: exam order and repeated ids |
| `test_course_outcomes.py` | 54 | Grade, outcome and reason of every student x course x semester enrollment |
| `test_course_records.py` | 39 | Per-course assessment records: what the engine stores for each enrolled course |
| `test_coverage_boost.py` | 35 | boost coverage from 93% to 95%+. |
| `test_coverage_gaps.py` | 8 | close remaining coverage gaps |
| `test_dashboard.py` | 75 | SynthEd Dashboard config bridge, distribution normalization, and charts |
| `test_dashboard_a11y.py` | 5 | dashboard (audit P1-6/P1-7/P1-10/P3-2). |
| `test_dashboard_calibrate.py` | 40 | the Calibrate tab UI components (PR B scorecard) |
| `test_dashboard_import.py` | 46 | Atomic dashboard imports, typed controls and preserved hidden settings |
| `test_dashboard_jobs.py` | 18 | Check event-loop progress, dashboard job capacity and ownership |
| `test_dashboard_nav.py` | 3 | the two-tab mode-split skeleton (PR A). |
| `test_dashboard_theme.py` | 7 | dashboard theme & layout fixes (v1.7.0). |
| `test_distance_scale.py` | 7 | The distance scale and the rules that read it share one neutral point (#205) |
| `test_doc_facts.py` | 21 | the source-derived test counts in doc_facts |
| `test_dual_track_gpa.py` | 12 | dual-track GPA: transcript GPA vs perceived mastery |
| `test_education_history.py` | 31 | Age-eligible education histories, marginal shares and conditional study gaps |
| `test_engagement_evidence.py` | 3 | Guard the denominators and passive observations in the decision record |
| `test_engine.py` | 30 | the SimulationEngine |
| `test_engine_config.py` | 19 | EngineConfig frozen dataclass |
| `test_engine_grading.py` | 19 | GradingConfig |
| `test_enrollment_dashboard.py` | 20 | Enrollment settings, status counts and point-in-time plots in the UI |
| `test_enrollment_output_guards.py` | 20 | Enrollment exports use complete snapshots and actual semesters of attendance |
| `test_enrollment_reporting.py` | 7 | Reconcile enrollment reports against the files a consumer actually reads |
| `test_enrollment_status.py` | 9 | Term-end decisions, registration history and withdrawals under model_enrollment |
| `test_environment.py` | 22 | ODLEnvironment |
| `test_environment_checks.py` | 77 | Weeks, course ids and calendars that ODLEnvironment refuses or reports at build and run time |
| `test_environmental_shocks.py` | 26 | Environmental Shocks (Bean & Metzner Phase 3 — stochastic life events) |
| `test_exam_context_scope.py` | 13 | Exam-week effects are limited to each student's active courses |
| `test_factory.py` | 38 | StudentFactory population generation |
| `test_final_aggregation.py` | 37 | Per-course final scores and the finals each course is expected to have |
| `test_final_only_grading.py` | 37 | Final-only grading and the evidence a required midterm needs |
| `test_gender_labels.py` | 19 | Gender labels other than male and female in the OULAD export and the report chart |
| `test_gpa.py` | 9 | GPA/academic success computation |
| `test_gpa_report_details.py` | 2 | The scope of the GPA check is visible in both report tables |
| `test_grading.py` | 43 | GradingConfig and grading utilities |
| `test_grading_characterization.py` | 60 | Course grades and outcomes pinned across the grading configurations and run shapes |
| `test_hash_seed_independence.py` | 15 | Key order of the population summary and set members in messages do not depend on the hash seed |
| `test_horizon_diagnostics.py` | 20 | Guard the diagnostic observer against changing the stochastic model |
| `test_institutional_config.py` | 15 | InstitutionalConfig validation, scale_by, defaults |
| `test_institutional_integration.py` | 5 | InstitutionalConfig wired into SimulationEngine |
| `test_interaction_bounds.py` | 28 | Exported durations are never negative and a forum post has a length of at least 1 |
| `test_interaction_scores.py` | 17 | Standard interactions CSV: a score cell is present for scored event types, including zero |
| `test_kember_events.py` | 18 | Kember current-week missed events, persistent feedback and engine integration |
| `test_kember_zero_scores.py` | 16 | Kember cost-benefit feedback counts a graded score of zero as a score |
| `test_llm_cache.py` | 56 | LLM cache TTL expiry and LRU eviction |
| `test_llm_client.py` | 28 | LLMClient with mocked OpenAI API |
| `test_llm_cost_warning.py` | 11 | LLM cost estimation and warning system |
| `test_llm_enrichment.py` | 19 | LLM enrichment feature: backstory generation, export, and error handling |
| `test_llm_memory.py` | 14 | ConversationMemory and LLM streaming |
| `test_measurement_contract.py` | 9 | Default enrollment targeting, measurement completeness and provenance |
| `test_missed_work.py` | 12 | Course-local misses, weekly event charges and assessment opportunities |
| `test_name_pools.py` | 11 | name_pools module |
| `test_network_scaling.py` | 17 | network scaling: sampling, degree caps, backward compatibility |
| `test_network_snapshots.py` | 8 | Independent end-of-semester network snapshots in multi-semester runs |
| `test_network_summary.py` | 12 | The report's network summary describes the same students as outcomes.csv |
| `test_nsga2_calibrator.py` | 34 | NSGA-II calibration, Pareto front, knee-point, parallel branch, profile-object signatures |
| `test_opportunity_cost.py` | 5 | Kember opportunity cost mechanism |
| `test_optimizer_screen.py` | 11 | Sobol rows in the fixed context used by the NSGA-II search |
| `test_oulad_enrollments.py` | 35 | Term-start course enrollments: recorded by the engine, exported as registrations |
| `test_oulad_export.py` | 65 | OULAD-compatible export |
| `test_oulad_export_scope.py` | 38 | OULAD export scope: one term only, and no output when a request is rejected |
| `test_oulad_identities.py` | 36 | OULAD student identifiers: unique, deterministic, and shared by all student tables |
| `test_oulad_multisemester.py` | 2 | Reference rows for the proposed multi-semester export (#145). |
| `test_oulad_outcomes.py` | 39 | OULAD final_result: each course row carries the outcome of that course |
| `test_oulad_presentation.py` | 8 | Presentation provenance in the single-term pipeline report (#257) |
| `test_oulad_target_scope.py` | 37 | OULAD target extraction is scoped to selected module/presentation enrollments |
| `test_oulad_values.py` | 28 | Exported values: OULAD score scale, late submissions, and times that are not simulated |
| `test_override_checks.py` | 169 | Checks of parameter values, custom ranges and sample matrices before a simulation starts |
| `test_parameter_inventory.py` | 33 | Reconcile documented parameter identities with source and archived measurements |
| `test_parameter_space_reads.py` | 13 | Every constant offered for sensitivity analysis is read by the simulation |
| `test_pareto_utils.py` | 26 | Pareto dominance, front extraction, utilities |
| `test_peer_snapshot.py` | 4 | Synchronous peer exposure after individual behavior and network formation |
| `test_persona.py` | 27 | StudentPersona and BigFiveTraits |
| `test_persona_settings_migration.py` | 26 | Persona settings migration and precise population inputs across interfaces |
| `test_pipeline_config.py` | 157 | PipelineConfig frozen dataclass |
| `test_pipeline_integration.py` | 76 | SynthEdPipeline |
| `test_population_moments.py` | 48 | Population means and dispersions after clipping and storage at hundredths |
| `test_population_targets.py` | 19 | Population target compatibility and feasible screening designs |
| `test_prior_gpa_reference.py` | 24 | Regression tests for pre-enrolment GPA validation and transcript targets |
| `test_random_state.py` | 26 | Random-state ownership: the host's ``random`` module and repeated runs |
| `test_random_streams.py` | 16 | Component streams and stable per-student simulation weeks |
| `test_reference_warnings.py` | 12 | Migration warnings for legacy GPA settings and descriptive age references |
| `test_registration.py` | 35 | Return, missed registrations and academic history across gaps |
| `test_relative_cutoffs.py` | 36 | Relative grading compares t-scores with cut-offs chosen by the class mean |
| `test_report.py` | 68 | SynthEd report generation module |
| `test_runtime_qualification.py` | 9 | Externally supervised worker failures and bounded cleanup of the experiment |
| `test_screening_combination.py` | 2 | Joint checks for the three independent screening changes |
| `test_semester.py` | 29 | MultiSemesterRunner carry-over and multi-semester logic |
| `test_semester_assumptions.py` | 9 | Break effects on ties and raw quality, and the limits of calendar metadata |
| `test_sensitivity.py` | 29 | sensitivity analysis module |
| `test_shared_decline.py` | 12 | Shared weekly engagement decline across independent runs, terms and absences |
| `test_shock_lifecycle.py` | 20 | Environmental shock lifecycle: penalised weeks, the Baulke signal, repeats and term limits |
| `test_sobol.py` | 135 | Sobol sensitivity analysis |
| `test_sobol_cross_estimator.py` | 10 | Exact reference functions and resampling checks for the cross-seed screen |
| `test_sobol_cross_screen.py` | 25 | Seed noise, signed ranks and selection in the Sobol screen |
| `test_sobol_seeds.py` | 21 | Sample design, simulation and bootstrap seeds in the Sobol analysis |
| `test_social_network.py` | 42 | SocialNetwork |
| `test_student_courses.py` | 38 | Courses taken, passed and graded per student, which replace a student-level label |
| `test_summary_engagement.py` | 10 | A retained student without a simulated week has no final engagement, not 0 |
| `test_test_badge.py` | 20 | The CI badge counts a test as passed only when it ran and did not fail |
| `test_test_execution.py` | 3 | Integration checks for bounded parallel defaults and the serial override |
| `test_theories.py` | 35 | individual theory modules |
| `test_theory_protocol.py` | 34 | TheoryModule Protocol, TheoryContext, and auto-discovery |
| `test_trait_calibration.py` | 132 | OULAD target extraction and trait-based calibration |
| `test_unavoidable_withdrawal.py` | 9 | the UnavoidableWithdrawal simulation mechanism |
| `test_undefined_metrics.py` | 41 | A mean over no observations is undefined: no analysis may read it as 0 |
| `test_utils.py` | 17 | shared utility modules: validation and log_config |
| `test_validation_age.py` | 32 | Whole-year age validation through the public report, pipeline and its consumers |
| `test_validation_assessment.py` | 11 | Regression checks for undefined validation measurements and coverage |
| `test_validation_consumers.py` | 22 | Regression tests for assessment coverage in rendered reports and exports |
| `test_validation_report_contract.py` | 18 | Coverage and legacy compatibility for the shared validation report contract |
| `test_validation_sign_rows.py` | 25 | Sign rows need a significant relationship, and the summary carries no letter |
| `test_validation_types.py` | 94 | synthed.validation.types dataclasses |
| `test_validator.py` | 159 | SyntheticDataValidator |
<!-- END:test_inventory -->

CI runs the tests on **Python 3.14** via [GitHub Actions](https://github.com/theaiagent/SynthEd/actions/workflows/ci.yml).
