"""
SyntheticDataValidator: Multi-level validation of synthetic educational data.

Implements TinyTroupe-inspired statistical validation comparing synthetic
data distributions against real-world reference statistics, plus temporal
coherence checks and informational quasi-identifier grouping.
"""

from __future__ import annotations

import math
from collections import Counter
from typing import Any
from numbers import Integral, Rational, Real

import numpy as np
from scipy import stats

from ..agents.persona import PersonaConfig, _validate_age_range, has_family_responsibility, is_employed
from .age import age_bins
from .types import ReferenceStatistics, ValidationResult, _validate_proportion
from .report_contract import describe_enrollment_checks, summarize_results
from .prior_gpa import RESAMPLES, as_grade, prior_gpa_ks

# Preserved model policies: four observations and a 50% inclusive decision gate.
# These are consistency criteria, not empirical population estimates.
_DROPOUT_TREND_MIN_OBSERVATIONS = 4
_DROPOUT_NEGATIVE_TREND_THRESHOLD = 0.50

_COURSE_OUTCOME_LABELS = frozenset({"Pass", "Distinction", "Fail", "Withdrawn"})

# scipy's name for the one-sided test of each expected direction.
_ONE_SIDED_ALTERNATIVE = {"positive": "greater", "negative": "less"}

# ── Standard correlation tests (declarative table) ──
# Columns: attr_key, outcome_key, test_name, expected_direction, description, continuous
# Directions are model expectations. Historical test IDs are kept for report compatibility.
_STANDARD_TESTS: list[tuple] = [
    (
        "conscientiousness", "has_dropped_out",
        "tinto_conscientiousness_dropout", "negative",
        "Conscientiousness-dropout", False,
    ),
    (
        "self_efficacy", "final_engagement",
        "bandura_self_efficacy_engagement", "positive",
        "Self-efficacy-engagement", True,
    ),
    (
        "self_regulation", "final_engagement",
        "rovai_self_regulation_engagement", "positive",
        "Self-regulation-engagement", True,
    ),
    (
        "financial_stress", "has_dropped_out",
        "bean_metzner_financial_stress_dropout", "positive",
        "Financial stress-dropout", False,
    ),
    (
        "goal_commitment", "final_engagement",
        "tinto_goal_commitment_engagement", "positive",
        "Goal commitment-engagement", True,
    ),
    (
        "learner_autonomy", "final_engagement",
        "moore_autonomy_engagement", "positive",
        "Learner autonomy-engagement", True,
    ),
    (
        "coi_composite", "final_engagement",
        "garrison_coi_engagement", "positive",
        "CoI composite-engagement", True,
    ),
    (
        "network_degree", "final_engagement",
        "epstein_network_degree_engagement", "positive",
        "Network degree-engagement", True,
    ),
    (
        "perceived_cost_benefit", "final_engagement",
        "kember_cost_benefit_engagement", "positive",
        "Cost-benefit-engagement", True,
    ),
]
_STANDARD_DIRECTIONS = {name: direction for _, _, name, direction, _, _ in _STANDARD_TESTS}


class SyntheticDataValidator:
    """
    Validates synthetic educational data against reference statistics.

    Validation Levels:
    1. Marginal Distribution Match — KS-test, chi-squared test
    2. Correlation Structure — one-sided tests of Pearson and point-biserial
       correlations, group and rate checks
    3. Temporal Coherence — engagement divergence, dropout trend and dropout timing
    4. Privacy Assessment — k-anonymity approximation
    5. Backstory — text coverage and attribute keyword relevance
    """

    def __init__(
        self,
        reference: ReferenceStatistics | None = None,
        significance_level: float = 0.05,
        seed: int = 42,
        *,
        age_range: tuple[int, int] = PersonaConfig.age_range,
    ):
        self.age_range = age_range
        self.reference = reference or ReferenceStatistics()
        self.reference._validate_gender_reference()
        self.alpha = significance_level
        np.random.default_rng(seed)  # Preserve eager NumPy seed validation.
        self._seed = seed

    @property
    def age_range(self) -> tuple[int, int]:
        return self._age_range

    @age_range.setter
    def age_range(self, value: tuple[int, int]) -> None:
        _validate_age_range(value)
        self._age_range = (value[0], value[1])

    def validate_all(
        self,
        students_data: list[dict],
        outcomes_data: list[dict],
        weekly_engagement: dict[str, list[float]] | None = None,
        *,
        total_weeks: int | None = None,
        enrollment_semesters: int | None = None,
        dropout_targeted: bool = False,
    ) -> dict[str, Any]:
        """
        Run all validation checks and return a comprehensive report.

        Args:
            students_data: List of student attribute dictionaries.
            outcomes_data: List of outcome dictionaries.
            weekly_engagement: Dict mapping student_id to weekly engagement list.
            total_weeks: Planned simulation horizon, matching global dropout weeks.
                If omitted, infer it from the longest supplied trajectory.
            enrollment_semesters: Observation period when outcomes describe current enrollment.
            dropout_targeted: The requested range replaced the usual dropout reference.

        Returns:
            Validation report dictionary.
        """
        results: list[tuple[int, ValidationResult]] = []

        def add(level: int, level_results: list[ValidationResult]) -> None:
            results.extend((level, result) for result in level_results)

        # Level 1: Marginal distributions
        add(1, self._validate_demographics(students_data))
        add(1, self._validate_academic(students_data, outcomes_data))

        # Level 2: Correlation structure
        add(2, self._validate_correlations(students_data, outcomes_data))

        # Level 3: Temporal coherence
        if weekly_engagement is not None:
            add(3, self._validate_temporal(
                weekly_engagement, outcomes_data, total_weeks=total_weeks,
            ))

        # Level 4: Privacy
        add(4, self._validate_privacy(students_data))

        # Level 5: Backstory consistency, with explicit coverage when absent
        add(5, self._validate_backstories(students_data))

        # Compile report
        rows = [
                {
                    "test": r.test_name,
                    "level": level,
                    "metric": r.metric,
                    "synthetic": round(r.synthetic_value, 4) if r.synthetic_value is not None else None,
                    "reference": round(float(r.reference_value), 4) if r.reference_value is not None else None,
                    **({"expected_direction": _STANDARD_DIRECTIONS[r.test_name]}
                       if r.test_name in _STANDARD_DIRECTIONS else {}),
                    "statistic": round(r.statistic, 4) if r.statistic is not None else None,
                    "p_value": round(r.p_value, 4) if r.p_value is not None else None,
                    "passed": r.passed,
                    "status": r.status,
                    "details": r.details,
                }
                for level, r in results
            ]
        report = {"summary": summarize_results(rows), "results": rows}
        if enrollment_semesters is not None:
            describe_enrollment_checks(
                report, outcomes_data, enrollment_semesters,
                range_requested=dropout_targeted,
            )
        return report

    @staticmethod
    def _not_assessed(test_name: str, metric: str, reference: float | None,
                      reason: str) -> ValidationResult:
        """Represent an unavailable measurement with its explicit reason."""
        return ValidationResult(test_name, metric, None, reference,
                                passed=False, details=reason, status="not_assessed")

    def _effective_alpha(self, n: int) -> float:
        """Scale-adjusted significance level for large populations.

        At small N (<=500), returns configured alpha (default 0.05).
        At large N, reduces alpha to compensate for increased statistical
        power detecting trivially small deviations.
        """
        if n <= 500:
            return self.alpha
        adjusted = self.alpha * (200 / n) ** 0.5
        return max(adjusted, 0.001)

    def _validate_age_distribution(self, ages: list | np.ndarray) -> ValidationResult:
        """Test the configured generator, never fit its parameters to the observations."""
        name, metric = "age_distribution", "Whole-year age chi-squared"
        ref, n = self.reference, len(ages)
        details = (
            f"Generator internal consistency only (whole-year Beta(2, 5), age_range={self.age_range}, n={n}). "
            "This does not establish agreement with a real population. "
        )
        if not n or not np.all(np.isfinite(ages)):
            reason = "insufficient_population" if not n else "non_finite_input"
            return self._not_assessed(
                name, metric, ref.age_mean, f"reason={reason}. " + details
                + f"age_mean={ref.age_mean} and age_std={ref.age_std} are not used for the pass decision.",
            )

        values = np.asarray(ages)
        observed = float(values.mean())
        details += (
            f"Descriptive comparison (observed mean={observed:.4f}, age_mean={ref.age_mean}, "
            f"observed SD={values.std():.4f}, age_std={ref.age_std}). "
            "These summaries are not used for the pass decision. "
        )
        lo, hi = self.age_range
        first = math.floor(lo)
        last = max(first, math.ceil(hi) - 1)
        supported = np.all((values == np.floor(values)) & (values >= first) & (values <= last))
        if not supported or first == last:
            return ValidationResult(
                name, "Age support check", observed, ref.age_mean, passed=bool(supported),
                details=details + f"Whole-year support spans {first} through {last}.",
            )

        cuts, expected = age_bins(self.age_range, n)
        if not cuts:
            return self._not_assessed(name, metric, ref.age_mean, "reason=insufficient_expected_counts; " + details)
        counts = np.bincount(np.searchsorted(cuts, values, side="right"), minlength=len(expected))
        statistic, p = stats.chisquare(counts, expected)
        return self._measured_result(
            test_name=name, metric=metric, synthetic_value=observed, reference_value=ref.age_mean,
            statistic=float(statistic), p_value=float(p), passed=p > self._effective_alpha(n),
            details=details + f"Expected counts define {len(expected)} groups (df={len(cuts)}).",
        )

    def _validate_demographics(self, students: list[dict]) -> list[ValidationResult]:
        """Level 1: Validate demographic distributions."""
        results = [self._validate_age_distribution([s["age"] for s in students]),
                   self._validate_gender_distribution(students)]
        if not students:
            metric = ("Exact binomial boundary" if self.reference.employment_rate in (0.0, 1.0)
                      else "Proportion Z-test")
            results.append(self._not_assessed("employment_rate", metric, self.reference.employment_rate,
                                             "reason=empty_sample; n=0"))
            return results

        # Employment rate: the share of students the model treats as employed
        emp_rate = sum(1 for s in students if is_employed(s.get("employment_intensity", 0))) / len(students)
        z_stat, z_p = self._proportion_z_test(
            emp_rate, self.reference.employment_rate, len(students)
        )
        results.append(ValidationResult(
            test_name="employment_rate",
            metric="Exact binomial boundary" if self.reference.employment_rate in (0.0, 1.0) else "Proportion Z-test",
            synthetic_value=emp_rate,
            reference_value=self.reference.employment_rate,
            statistic=z_stat,
            p_value=z_p,
            passed=z_p > self._effective_alpha(len(students)),
            details=f"Employment: synth={emp_rate:.2%}, ref={float(self.reference.employment_rate):.2%}",
        ))

        return results

    def _validate_gender_distribution(self, students: list[dict]) -> ValidationResult:
        """Check category support before chi-square, retaining every observation.

        Invalid labels are counted separately before hashing. Zero/zero
        categories stay in the diagnostic but have no numerical contribution.
        Support failures are deterministic checks, not chi-square statistics.
        """
        self.reference._validate_gender_reference()
        reference = self.reference.gender_distribution
        counts: Counter[str] = Counter()
        invalid: Counter[str] = Counter()
        for student in students:
            if "gender" not in student:
                invalid["missing"] += 1
                continue
            category = student["gender"]
            if not isinstance(category, str) or not category:
                label = self._invalid_gender_detail(category)
                invalid[f"{type(category).__name__}: {label if label is not None else 'representation_unavailable'}"] += 1
            else:
                counts[str.__str__(category)] += 1
        categories = sorted({str.__str__(category) for category in set(counts) | set(reference)}, key=repr)
        float_reference = {category: float(reference.get(category, 0.0)) for category in categories}
        unrepresentable = [category for category in categories
                           if reference.get(category, 0.0) > 0.0 and float_reference[category] == 0.0]
        diagnostic = [dict(category=category, observed=counts[category],
                           reference=self._unrepresentable_probability_detail(reference[category]) if category in unrepresentable
                           else float_reference[category])
                      for category in categories]
        n = len(students)
        details = (f"n={n}; categories={diagnostic!r}; invalid_count={sum(invalid.values())}; "
                   f"invalid={dict(sorted(invalid.items()))!r}")
        if n == 0:
            return self._not_assessed("gender_distribution", "Chi-squared", 0.0,
                                      "reason=empty_sample; " + details)
        unexpected = [category for category in categories if counts[category] and category not in reference]
        zero_probability = [category for category in categories
                            if counts[category] and category in reference and reference[category] == 0.0]
        reason = ("invalid_category" if invalid else "unexpected_category" if unexpected
                  else "zero_probability_category" if zero_probability else None)
        if reason:
            return ValidationResult(
                "gender_distribution", "Category support check", None, 0.0,
                p_value=0.0, passed=False,
                details=f"reason={reason}; unexpected={unexpected!r}; "
                        f"zero_probability={zero_probability!r}; " + details,
            )
        if unrepresentable:
            return self._not_assessed(
                "gender_distribution", "Chi-squared", 0.0,
                f"reason=unrepresentable_reference_probability; unrepresentable={unrepresentable!r}; " + details,
            )
        supported = [category for category in categories if reference[category] > 0.0]
        if len(supported) == 1:
            chi2, chi2_p = 0.0, 1.0
        else:
            observed = [counts[category] for category in supported]
            probabilities = np.array([float_reference[category] for category in supported], dtype=float)
            # Remove only the machine rounding accepted by the reference guard;
            # preserve the observed total and SciPy's own sum consistency check.
            expected = n * probabilities / probabilities.sum()
            chi2, chi2_p = stats.chisquare(observed, expected)
        return self._measured_result(
            test_name="gender_distribution", metric="Chi-squared",
            synthetic_value=float(chi2), reference_value=0.0,
            statistic=float(chi2), p_value=float(chi2_p),
            passed=chi2_p > self._effective_alpha(n),
            details=f"Gender distribution check: p={chi2_p:.4f}; " + details,
        )

    @staticmethod
    def _unrepresentable_probability_detail(probability: Real) -> str:
        """Preserve rational values exactly without decimal integer string limits."""
        if isinstance(probability, Rational):
            return f"Rational({hex(probability.numerator)}/{hex(probability.denominator)})"
        return repr(probability)

    @staticmethod
    def _invalid_gender_detail(category: Any) -> str | None:
        """Render rejected labels safely; None explicitly marks unavailable text."""
        try:
            return repr(category)
        except Exception:
            # Formatting a rejected label must not abort an otherwise valid
            # report. Its unavailable representation is disclosed, not hidden.
            if isinstance(category, Rational):
                try:
                    return SyntheticDataValidator._unrepresentable_probability_detail(category)
                except Exception:
                    return None
            return None

    def _validate_academic(
        self, students: list[dict], outcomes: list[dict]
    ) -> list[ValidationResult]:
        """Validate prior GPA (a pre-enrolment input) and the dropout rate."""
        results = [self._validate_prior_gpa(students)]

        # Dropout rate
        if outcomes:
            dropout_rate = sum(1 for o in outcomes if o.get("has_dropped_out")) / len(outcomes)
            if self.reference.dropout_range is not None:
                lo, hi = self.reference.dropout_range
                passed = lo <= dropout_rate <= hi
                results.append(ValidationResult(
                    test_name="dropout_rate",
                    metric="Range check",
                    synthetic_value=dropout_rate,
                    reference_value=(lo + hi) / 2,
                    passed=passed,
                    details=f"Dropout: synth={dropout_rate:.2%}, target=[{lo:.2%}, {hi:.2%}]",
                ))

            else:
                z_stat, z_p = self._proportion_z_test(
                    dropout_rate, self.reference.dropout_rate, len(outcomes)
                )
                results.append(ValidationResult(
                    test_name="dropout_rate",
                    metric="Exact binomial boundary" if self.reference.dropout_rate in (0.0, 1.0) else "Proportion Z-test",
                    synthetic_value=dropout_rate,
                    reference_value=self.reference.dropout_rate,
                    statistic=z_stat,
                    p_value=z_p,
                    passed=z_p > self._effective_alpha(len(outcomes)),
                    details=f"Dropout: synth={dropout_rate:.2%}, ref={float(self.reference.dropout_rate):.2%}",
                ))
        else:
            if self.reference.dropout_range is not None:
                metric = "Range check"
                reference = sum(self.reference.dropout_range) / 2
            else:
                metric = "Exact binomial boundary" if self.reference.dropout_rate in (0.0, 1.0) else "Proportion Z-test"
                reference = self.reference.dropout_rate
            results.append(self._not_assessed("dropout_rate", metric, reference, "reason=empty_sample; n=0"))

        return results

    def _validate_prior_gpa(self, students: list[dict]) -> ValidationResult:
        """Check the pre-enrolment input independently of final GPA calibration."""
        self.reference._validate_prior_gpa_reference()
        mean = float(self.reference.prior_gpa_mean)
        sd = float(self.reference.prior_gpa_std)
        values = np.asarray([as_grade(s["prior_gpa"]) for s in students if "prior_gpa" in s], dtype=float)
        n = len(values)
        name, metric = "gpa_distribution", "Discrete one-sample KS"
        scope = "Final transcript GPA spread is not validated (student-level reference needed, #250)."
        if not n or not np.all(np.isfinite(values)):
            reason = "insufficient_gpa_observations" if not n else "non_finite_input"
            return self._not_assessed(name, metric, mean, f"{reason}; prior GPA n={n}. {scope}")
        result = prior_gpa_ks(values, mean, sd, self._seed)
        if result is None:
            return ValidationResult(
                name, "Prior GPA support check", None, mean, p_value=0.0, passed=False,
                details=f"Prior GPA outside the two-decimal grid [0, 4], n={n}. {scope}",
            )
        distance, p = result
        observed = float(np.mean(values, dtype=float))
        alpha = self._effective_alpha(n)
        if sd and alpha < 1 / (RESAMPLES + 1) and p == 1 / (RESAMPLES + 1):
            return self._not_assessed(
                name, metric, mean, f"Prior GPA n={n}. Monte Carlo resolution is insufficient "
                f"for alpha={alpha} (resamples={RESAMPLES}). {scope}",
            )
        method = (f"Monte Carlo p-value (seed={self._seed}, resamples={RESAMPLES})" if sd
                  else "Exact deterministic point mass")
        return self._measured_result(
            test_name=name, metric=metric, synthetic_value=observed, reference_value=mean,
            statistic=distance, p_value=p, passed=p > alpha,
            details=f"Prior GPA mean={observed:.4f}, n={n}. Exact clipped and rounded normal CDF "
                    f"(before clipping: mean={mean}, SD={sd}). {method}. {scope}",
        )

    def _correlation_test(
        self,
        students: list[dict],
        outcome_map: dict[str, dict],
        attr_key: str,
        outcome_key: str,
        test_name: str,
        expected_direction: str,
        reference_value: float | None,
        description: str,
        continuous: bool = True,
    ) -> ValidationResult:
        """Measure paired observations or report why no estimate is available."""
        xs, ys = [], []
        for s in students:
            sid = s.get("student_id")
            if sid in outcome_map and attr_key in s:
                val = outcome_map[sid].get(outcome_key)
                if val is not None and val != "":
                    xs.append(s[attr_key])
                    ys.append(float(val))
        return self._paired_correlation(xs, ys, test_name, expected_direction,
                                        reference_value, description, continuous)

    def _paired_correlation(self, xs: list, ys: list, test_name: str,
                            expected_direction: str, reference_value: float | None,
                            description: str, continuous: bool = True) -> ValidationResult:
        """Guard undefined pairs before applying the existing correlation rule."""
        metric = "Pearson r" if continuous else "Point-biserial r"
        n = len(xs)
        reason = None
        if n <= 10:
            reason = "insufficient_pairs"
        elif not np.all(np.isfinite(xs)) or not np.all(np.isfinite(ys)):
            reason = "non_finite_input"
        elif np.ptp(xs) == 0 or np.ptp(ys) == 0:
            reason = "constant_input"
        if reason:
            return self._not_assessed(test_name, metric, reference_value, f"{reason}; n={n}")
        # A point-biserial correlation is the Pearson correlation of a 0/1
        # variable with a continuous one, so one test serves both metrics.
        alternative = _ONE_SIDED_ALTERNATIVE.get(expected_direction)
        if alternative is None:
            corr, p_val = stats.pearsonr(xs, ys)
            passed = True
            p_note = f"two-sided p={p_val:.4f}"
        else:
            # The expected sign alone is met by chance about half the time when
            # there is no relationship, so the row also needs the one-sided test
            # in the expected direction to reject "no relationship".
            corr, p_val = stats.pearsonr(xs, ys, alternative=alternative)
            in_direction = corr > 0 if expected_direction == "positive" else corr < 0
            passed = bool(in_direction and p_val < self.alpha)
            p_note = f"one-sided p={p_val:.4f} (alpha={self.alpha:g})"

        return self._measured_result(
            test_name=test_name,
            metric=metric,
            synthetic_value=float(corr),
            reference_value=reference_value,
            statistic=float(corr),
            p_value=float(p_val),
            passed=passed,
            details=f"{description}: r={corr:.3f}; {p_note}; n={n}",
        )

    def _measured_result(self, **values) -> ValidationResult:
        """Turn undefined statistic outputs into explicit unassessed results."""
        for key in ("synthetic_value", "statistic", "p_value"):
            value = values.get(key)
            if value is not None and not np.isfinite(value):
                return self._not_assessed(values["test_name"], values["metric"],
                                          values["reference_value"],
                                          "undefined_statistic; " + values.get("details", ""))
        return ValidationResult(**values)

    def _course_rate_checks(self, outcomes: list[dict]) -> list[ValidationResult]:
        """Compare configured pass and distinction rates with the course enrollments.

        Each row lists the outcomes of that student's enrollments under
        ``course_outcomes``. ``None`` marks a course whose final lies outside the
        simulated weeks. Only students who stayed have it, because a withdrawal is
        an outcome of its own, so leaving it out would measure mostly withdrawals.
        The checks are therefore unassessed when any enrollment has no outcome, a
        row has no list, or a label is unknown.
        """
        configured = [
            (label, name, metric, reference)
            for label, name, metric, reference in (
                ("Pass", "course_pass_rate", "Course pass rate", self.reference.pass_rate),
                ("Distinction", "course_distinction_rate", "Course distinction rate",
                 self.reference.distinction_rate),
            )
            if reference is not None
        ]
        if not configured:
            return []
        lists = [row.get("course_outcomes") for row in outcomes]
        missing = sum(not isinstance(labels, (list, tuple)) for labels in lists)
        labels = [
            label for entry in lists if isinstance(entry, (list, tuple)) for label in entry
        ]
        without = sum(label is None for label in labels)
        valid = [x for x in labels if isinstance(x, str) and x in _COURSE_OUTCOME_LABELS]
        invalid = len(labels) - without - len(valid)
        results: list[ValidationResult] = []
        for label, name, metric, reference in configured:
            if missing or invalid or without or not valid:
                results.append(self._not_assessed(
                    name, metric, reference,
                    f"reason=incomplete_course_outcomes; enrollments={len(labels)}; "
                    f"valid={len(valid)}; invalid={invalid}; without_outcome={without}; "
                    f"students_without_data={missing}",
                ))
                continue
            observed = valid.count(label) / len(valid)
            results.append(ValidationResult(
                test_name=name,
                metric=metric,
                synthetic_value=observed,
                reference_value=reference,
                passed=abs(observed - reference) < 0.15,
                details=f"{metric}: {observed:.1%} of {len(valid)} enrollments "
                        f"(ref: {float(reference):.1%}, tolerance ±15pp)",
            ))
        return results

    def _validate_correlations(
        self, students: list[dict], outcomes: list[dict]
    ) -> list[ValidationResult]:
        """
        Level 2: Validate theory-grounded correlations in synthetic data.

        Emits, in this order:
        - the nine trait/state relationships declared in ``_STANDARD_TESTS``
          (expected sign, significant in a one-sided test)
        - SDT: engagement of intrinsic vs. amotivated students
        - GPA and dropout (negative)
        - Bäulke: share of students in the decided phase
        - pass and distinction rates per course enrollment, when the reference
          configures them
        - engagement and GPA (positive)
        """
        results = []
        outcome_map = {o["student_id"]: o for o in outcomes}

        for attr_key, outcome_key, test_name, direction, desc, continuous in _STANDARD_TESTS:
            result = self._correlation_test(
                students, outcome_map,
                attr_key, outcome_key,
                test_name, direction, None, f"{desc} (expected {direction})", continuous,
            )
            results.append(result)

        # ── SDT (Deci & Ryan, 1985): Intrinsic motivation → higher engagement ──
        intrinsic_eng = [
            outcome_map[s["student_id"]]["final_engagement"]
            for s in students if s.get("motivation_type") == "intrinsic"
            and s["student_id"] in outcome_map
            and outcome_map[s["student_id"]].get("final_engagement") is not None
        ]
        amotivation_eng = [
            outcome_map[s["student_id"]]["final_engagement"]
            for s in students if s.get("motivation_type") == "amotivation"
            and s["student_id"] in outcome_map
            and outcome_map[s["student_id"]].get("final_engagement") is not None
        ]
        group_reason = None
        if len(intrinsic_eng) < 5 or len(amotivation_eng) < 5:
            group_reason = "insufficient_groups"
        elif not np.all(np.isfinite(intrinsic_eng)) or not np.all(np.isfinite(amotivation_eng)):
            group_reason = "non_finite_input"
        elif np.ptp(intrinsic_eng) == 0 and np.ptp(amotivation_eng) == 0:
            group_reason = "constant_groups"
        if group_reason:
            results.append(self._not_assessed("sdt_intrinsic_vs_amotivation", "Independent t-test", None,
                                             f"{group_reason}; intrinsic_n={len(intrinsic_eng)}; amotivation_n={len(amotivation_eng)}"))
        else:
            intrinsic_mean = float(np.mean(intrinsic_eng))
            amotivation_mean = float(np.mean(amotivation_eng))
            # One-sided, like the correlation rows: a higher mean alone is met by
            # chance about half the time when the groups do not differ.
            t_stat, t_p = stats.ttest_ind(intrinsic_eng, amotivation_eng, alternative="greater")
            results.append(self._measured_result(
                test_name="sdt_intrinsic_vs_amotivation",
                metric="Independent t-test",
                synthetic_value=intrinsic_mean,
                reference_value=amotivation_mean,
                statistic=float(t_stat),
                p_value=float(t_p),
                passed=bool(intrinsic_mean > amotivation_mean and t_p < self.alpha),
                details=f"Intrinsic eng={intrinsic_mean:.3f} vs amotivation={amotivation_mean:.3f} "
                        f"(Deci & Ryan 1985: intrinsic > amotivation); "
                        f"one-sided p={t_p:.4f} (alpha={self.alpha:g}); "
                        f"intrinsic_n={len(intrinsic_eng)}; amotivation_n={len(amotivation_eng)}",
            ))

        # ── GPA → dropout (negative): Higher GPA students drop out less ──
        gpa_xs, gpa_ys = [], []
        for s in students:
            sid = s.get("student_id")
            if sid in outcome_map:
                final_gpa = outcome_map[sid].get("final_gpa")
                dropped = outcome_map[sid].get("has_dropped_out")
                if final_gpa is not None and dropped is not None:
                    gpa_xs.append(float(final_gpa))
                    gpa_ys.append(float(dropped))
        results.append(self._paired_correlation(gpa_xs, gpa_ys, "gpa_dropout_correlation",
                                               "negative", -0.2, "GPA-dropout", False))

        # ── Bäulke et al.: Dropout phase distribution ──
        phase_counts: dict[int, int] = {}
        for o in outcomes:
            phase = o.get("final_dropout_phase")
            if phase is not None:
                phase_counts[phase] = phase_counts.get(phase, 0) + 1
        if phase_counts and not all(np.isfinite(phase) for phase in phase_counts):
            results.append(self._not_assessed("baulke_phase_distribution", "Decided phase proportion", self.reference.dropout_rate,
                                             f"non_finite_input; n={sum(phase_counts.values())}"))
        elif phase_counts:
            total = sum(phase_counts.values())

            # In ODL context, many students experience non-fit (Bäulke model
            # was developed for campus universities). We check that the terminal
            # phase (decided) is a minority.
            decided_rate = phase_counts.get(5, 0) / total
            results.append(ValidationResult(
                test_name="baulke_phase_distribution",
                metric="Decided phase proportion",
                synthetic_value=decided_rate,
                reference_value=self.reference.dropout_rate,
                passed=decided_rate <= 0.50,
                details=f"Phase 5 (decided): {decided_rate:.0%}, "
                        f"dropout target: {float(self.reference.dropout_rate):.0%}",
            ))
        else:
            results.append(self._not_assessed("baulke_phase_distribution", "Decided phase proportion",
                                             self.reference.dropout_rate, "missing_phase_observations; n=0"))

        results.extend(self._course_rate_checks(outcomes))

        # ── Engagement-GPA positive correlation ──
        eng_xs: list[float] = []
        gpa_ys_eng: list[float] = []
        for o in outcomes:
            eng = o.get("mean_engagement")
            gpa = o.get("final_gpa")
            if eng is not None and gpa is not None:
                eng_xs.append(float(eng))
                gpa_ys_eng.append(float(gpa))
        results.append(self._paired_correlation(eng_xs, gpa_ys_eng, "engagement_gpa_correlation",
                                               "positive", 0.2, "Engagement-GPA"))

        return results

    def _validate_temporal(
        self,
        weekly_engagement: dict[str, list[float]],
        outcomes: list[dict],
        *,
        total_weeks: int | None = None,
    ) -> list[ValidationResult]:
        """Level 3: Validate temporal coherence of engagement trajectories."""
        results = []
        outcome_map = {o["student_id"]: o for o in outcomes}

        # Check: dropouts should show declining engagement before dropout
        dropout_trajectories = []
        retained_trajectories = []

        for sid, trajectory in weekly_engagement.items():
            if sid in outcome_map:
                if outcome_map[sid].get("has_dropped_out"):
                    dropout_trajectories.append(trajectory)
                else:
                    retained_trajectories.append(trajectory)

        dropout_observed = [t for t in dropout_trajectories if t]
        retained_observed = [t for t in retained_trajectories if t]
        finite_trajectories = all(np.all(np.isfinite(t)) for t in dropout_observed + retained_observed)
        if dropout_observed and retained_observed and finite_trajectories:
            # Mean final engagement should be lower for dropouts
            dropout_final = np.mean([t[-1] for t in dropout_observed])
            retained_final = np.mean([t[-1] for t in retained_observed])

            results.append(self._measured_result(
                test_name="engagement_trajectory_divergence",
                metric="Mean difference",
                synthetic_value=float(retained_final - dropout_final),
                reference_value=0.1,  # Expected positive gap
                passed=retained_final > dropout_final,
                details=f"Retained final eng: {retained_final:.3f}, Dropout final: {dropout_final:.3f}",
            ))

        else:
            reason = "insufficient_trajectory_groups" if finite_trajectories else "non_finite_input"
            results.append(self._not_assessed("engagement_trajectory_divergence", "Mean difference", 0.1, reason))

        # Trend is conditional on assessable dropout histories, independent of retained students.
        # Include every dropout outcome row so missing histories remain visible in coverage.
        trend_histories = [weekly_engagement.get(o["student_id"], [])
                           for o in outcomes if o.get("has_dropped_out")]
        total_dropout = len(trend_histories)
        with_history = sum(bool(t) for t in trend_histories)
        short_or_missing = sum(len(t) < _DROPOUT_TREND_MIN_OBSERVATIONS for t in trend_histories)
        long_histories = [t for t in trend_histories if len(t) >= _DROPOUT_TREND_MIN_OBSERVATIONS]
        assessable_histories = [t for t in long_histories if np.all(np.isfinite(t))]
        assessable = len(assessable_histories)
        invalid_history = len(long_histories) - assessable
        negative = sum(bool(np.mean(t[len(t)//2:]) < np.mean(t[:len(t)//2]))
                       for t in assessable_histories)
        coverage = assessable / total_dropout if total_dropout else 0.0
        trend_details = (
            f"total_dropout={total_dropout}; with_history={with_history}; assessable={assessable}; "
            f"short_or_missing={short_or_missing}; invalid_history={invalid_history}; negative={negative}; "
            f"coverage={coverage:.4f}; threshold={_DROPOUT_NEGATIVE_TREND_THRESHOLD:.2f} (model policy)"
        )
        if invalid_history or not assessable:
            reason = "non_finite_history" if invalid_history else "no_assessable_history"
            results.append(self._not_assessed(
                "dropout_negative_trend_rate", "Proportion", _DROPOUT_NEGATIVE_TREND_THRESHOLD,
                f"{trend_details}; reason={reason}",
            ))
        else:
            neg_trend_rate = negative / assessable
            results.append(ValidationResult(
                test_name="dropout_negative_trend_rate",
                metric="Proportion",
                synthetic_value=neg_trend_rate,
                reference_value=_DROPOUT_NEGATIVE_TREND_THRESHOLD,
                passed=neg_trend_rate >= _DROPOUT_NEGATIVE_TREND_THRESHOLD,
                details=trend_details,
            ))

        # Dropout timing: early attrition pattern (majority drop in first half)
        dropout_weeks = [
            outcome_map[sid].get("dropout_week")
            for sid in weekly_engagement
            if sid in outcome_map and outcome_map[sid].get("has_dropped_out")
            and outcome_map[sid].get("dropout_week") is not None
        ]
        if total_weeks is None:
            total_weeks = max((len(t) for t in weekly_engagement.values()), default=0)
        if dropout_weeks and total_weeks > 0 and np.all(np.isfinite(dropout_weeks)):
            midpoint = total_weeks / 2
            early_dropouts = sum(1 for w in dropout_weeks if w <= midpoint)
            early_rate = early_dropouts / len(dropout_weeks)
            results.append(ValidationResult(
                test_name="dropout_early_attrition",
                metric="Early dropout proportion",
                synthetic_value=early_rate,
                reference_value=0.50,
                passed=early_rate >= 0.30,  # at least 30% drop in first half
                details=f"{early_rate:.0%} of dropouts occur in first half of "
                        f"the {total_weeks}-week simulation",
            ))
        else:
            results.append(self._not_assessed("dropout_early_attrition", "Early dropout proportion", 0.5,
                                             "missing_or_non_finite_dropout_timing_or_horizon"))

        return results

    def _validate_privacy(self, students: list[dict]) -> list[ValidationResult]:
        """Level 4: Informational quasi-identifier grouping, without a privacy guarantee."""
        results = []
        if not students:
            return [self._not_assessed("k_anonymity", "Minimum k", None, "insufficient_population; n=0")]

        # Quasi-identifier k-anonymity check
        # Using age + gender + socioeconomic_level as quasi-identifiers
        qi_groups: dict[str, int] = {}
        for s in students:
            gender = s.get("gender")
            try:
                gender_label = str(gender)
            except Exception:
                gender_label = self._invalid_gender_detail(gender)
                if gender_label is None:
                    return [self._not_assessed("k_anonymity", "Minimum k", None,
                                              f"reason=unrepresentable_gender_label; n={len(students)}")]
            key = f"{s.get('age')}_{gender_label}_{s.get('socioeconomic_level')}"
            qi_groups[key] = qi_groups.get(key, 0) + 1

        min_k = min(qi_groups.values()) if qi_groups else 0
        avg_k = np.mean(list(qi_groups.values())) if qi_groups else 0

        # Groups records by the listed quasi-identifiers; source provenance and
        # text disclosure are not assessed. The pass flag reflects the existing
        # grouping policy, not a privacy guarantee.
        n = len(students)
        k_threshold = 2 if n >= 500 else 1
        results.append(ValidationResult(
            test_name="k_anonymity",
            metric="Minimum k",
            synthetic_value=float(min_k),
            reference_value=float(k_threshold),
            passed=min_k >= k_threshold or avg_k >= 2.0,
            details=f"Min k={min_k}, Avg k={avg_k:.1f} (N={n}). "
                    "Quasi-identifiers: age, gender, socioeconomic_level. "
                    "Informational grouping check only; it does not verify input provenance, "
                    "formal anonymity, or absence of re-identification risk. "
                    "Custom inputs and LLM-generated text require a separate privacy assessment.",
        ))

        return results

    def _validate_backstories(self, students: list[dict]) -> list[ValidationResult]:
        """Level 5: Report text coverage and keyword consistency with attributes.

        Emit two unassessed checks when no non-empty string is supplied. Missing
        text alone does not establish whether LLM enrichment was attempted.
        """
        results: list[ValidationResult] = []

        backstories = [
            s for s in students
            if s.get("backstory") and isinstance(s["backstory"], str) and s["backstory"].strip()
        ]
        if not backstories:
            reason = f"reason=no_nonempty_backstories; total={len(students)}; nonempty=0"
            return [self._not_assessed(name, metric, reference, reason)
                    for name, metric, reference in (
                        ("backstory_non_empty_rate", "Proportion non-empty", 0.8),
                        ("backstory_attribute_relevance", "Relevance rate", 0.5),
                    )]

        # Check 1: Text coverage includes every student, even absent fields.
        non_empty = len(backstories)
        nonempty_rate = non_empty / len(students)

        results.append(ValidationResult(
            test_name="backstory_non_empty_rate",
            metric="Proportion non-empty",
            synthetic_value=nonempty_rate,
            reference_value=0.8,
            passed=nonempty_rate >= 0.5,
            details=f"{non_empty}/{len(students)} backstories are non-empty "
                    f"({nonempty_rate:.0%})",
        ))

        # Check 2: Backstories should mention relevant persona attributes
        relevance_hits = 0
        for s in backstories:
            text = s["backstory"].lower()
            # Look for mentions of key persona attributes
            attribute_keywords = []
            if is_employed(s.get("employment_intensity", 0)):
                attribute_keywords.extend(["work", "job", "employ", "career"])
            if has_family_responsibility(s.get("family_responsibility_level", 0)):
                attribute_keywords.extend(["family", "child", "parent", "care"])
            motivation = s.get("motivation_type", "")
            if motivation == "intrinsic":
                attribute_keywords.extend(["passion", "interest", "curious", "love"])
            elif motivation == "extrinsic":
                attribute_keywords.extend(["career", "salary", "promotion", "certificate"])
            elif motivation == "amotivation":
                attribute_keywords.extend(["uncertain", "unsure", "pressure", "expect"])

            if any(kw in text for kw in attribute_keywords):
                relevance_hits += 1

        relevance_rate = relevance_hits / len(backstories) if backstories else 0
        results.append(ValidationResult(
            test_name="backstory_attribute_relevance",
            metric="Relevance rate",
            synthetic_value=relevance_rate,
            reference_value=0.5,
            passed=relevance_rate >= 0.3,
            details=f"{relevance_hits}/{len(backstories)} backstories mention "
                    f"relevant persona attributes ({relevance_rate:.0%})",
        ))

        return results

    @staticmethod
    def _proportion_z_test(
        p_observed: float, p_expected: float, n: int
    ) -> tuple[float | None, float | None]:
        """Assess finite proportions, using exact nulls at probability boundaries.

        With no sample, both measurements are None. At expected zero/one the
        binomial null has mass only at complete agreement, so p is one for a
        match and zero otherwise; no Z-statistic exists. Interior proportions
        retain the normal approximation and reject degenerate standard errors.
        """
        _validate_proportion(p_expected, "p_expected")
        _validate_proportion(p_observed, "p_observed")
        if isinstance(n, (bool, np.bool_)) or not isinstance(n, Integral) or n < 0:
            raise ValueError(f"n must be a nonnegative integer sample size, got {n!r}")
        if n == 0:
            return None, None
        if p_expected in (0.0, 1.0):
            return None, float(p_observed == p_expected)
        # Real includes Fraction; normalize only for interior numeric arithmetic.
        p_observed, p_expected = float(p_observed), float(p_expected)
        se = np.sqrt(p_expected * (1 - p_expected) / n)
        if not np.isfinite(se) or se <= 0:
            raise ValueError("Proportion Z-test requires a positive finite standard error")
        z = (p_observed - p_expected) / se
        p_value = 2 * (1 - stats.norm.cdf(abs(z)))
        return float(z), float(p_value)
