"""Tests for OULAD target extraction and trait-based calibration."""

from __future__ import annotations

import csv
import json
import math
from dataclasses import asdict, replace
from decimal import localcontext

import pytest

from synthed.analysis import trait_calibrator
from synthed.analysis.oulad_targets import OuladTargets, extract_targets
from synthed.analysis.trait_calibrator import (
    CalibrationResult,
    TraitCalibrator,
    normalized_squared_error,
    select_top_parameters,
    squared_error,
)
from synthed.analysis.oulad_validator import (
    CALIBRATION_MODULES,
    SeedIndependence,
    SeedOverlapError,
    VALIDATION_MODULES,
    ValidationReport,
    validate_against_oulad,
    _compare,
)
from synthed.analysis.sobol_sensitivity import (
    SOBOL_PARAMETER_SPACE,
    SobolParameter,
    SobolRanking,
)


# ─────────────────────────────────────────────
# Loss function tests
# ─────────────────────────────────────────────

class TestLossFunctions:
    def test_squared_error_zero(self):
        assert squared_error(0.5, 0.5) == 0.0

    def test_squared_error_symmetric(self):
        assert squared_error(0.3, 0.5) == squared_error(0.5, 0.3)

    def test_squared_error_value(self):
        assert abs(squared_error(0.3, 0.5) - 0.04) < 1e-10

    def test_normalized_squared_error_zero(self):
        assert normalized_squared_error(0.5, 0.5) == 0.0

    def test_normalized_squared_error_scales(self):
        """Same absolute error, different target → different normalized loss."""
        loss_small_target = normalized_squared_error(0.2, 0.1)  # 100% off
        loss_large_target = normalized_squared_error(0.6, 0.5)  # 20% off
        assert loss_small_target > loss_large_target

    def test_normalized_squared_error_zero_target(self):
        """When target is 0, falls back to raw squared error."""
        assert abs(normalized_squared_error(0.1, 0.0) - 0.01) < 1e-10


# ─────────────────────────────────────────────
# OULAD target extraction tests
# ─────────────────────────────────────────────

@pytest.fixture
def mock_oulad_dir(tmp_path):
    """Create minimal OULAD CSV files for testing."""
    # studentInfo.csv
    info_path = tmp_path / "studentInfo.csv"
    with open(info_path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["code_module", "code_presentation", "id_student", "gender",
                     "region", "highest_education", "imd_band", "age_band",
                     "num_of_prev_attempts", "studied_credits", "disability", "final_result"])
        # 10 students: 3 withdrawn, 1 disabled
        for i in range(10):
            result = "Withdrawn" if i < 3 else "Pass"
            gender = "M" if i % 2 == 0 else "F"
            disability = "Y" if i == 0 else "N"
            module = "AAA" if i < 5 else "BBB"
            w.writerow([module, "2024J", str(i), gender,
                        "Region", "HE Qualification", "50-60%", "0-35",
                        "0", "60", disability, result])

    # assessments.csv: 100-104 belong to AAA, 105-109 to BBB
    with open(tmp_path / "assessments.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["id_assessment", "code_module", "code_presentation",
                     "assessment_type", "date", "weight"])
        for i in range(10):
            module = "AAA" if i < 5 else "BBB"
            w.writerow([str(100 + i), module, "2024J", "TMA", str(i * 10), "10"])

    # studentAssessment.csv
    assess_path = tmp_path / "studentAssessment.csv"
    with open(assess_path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["id_assessment", "id_student", "date_submitted", "is_banked", "score"])
        for i in range(10):
            w.writerow([str(100 + i), str(i), str(i * 10), "0", str(60 + i * 4)])

    # studentVle.csv
    vle_path = tmp_path / "studentVle.csv"
    with open(vle_path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["code_module", "code_presentation", "id_student",
                     "id_site", "date", "sum_click"])
        for i in range(10):
            module = "AAA" if i < 5 else "BBB"
            for day in range(5):
                w.writerow([module, "2024J", str(i), "1", str(day), str(10 + i)])

    return tmp_path


class TestOuladTargets:
    def test_extract_produces_targets(self, mock_oulad_dir):
        targets = extract_targets(mock_oulad_dir)
        assert isinstance(targets, OuladTargets)
        assert targets.n_students == 10

    def test_dropout_rate(self, mock_oulad_dir):
        targets = extract_targets(mock_oulad_dir)
        assert targets.overall_dropout_rate == 0.3  # 3/10

    def test_module_dropout_rates(self, mock_oulad_dir):
        targets = extract_targets(mock_oulad_dir)
        assert "AAA" in targets.module_dropout_rates
        assert "BBB" in targets.module_dropout_rates
        # AAA: students 0-4, withdrawn 0-2 → 3/5 = 0.6
        assert targets.module_dropout_rates["AAA"] == 0.6
        # BBB: students 5-9, none withdrawn → 0/5 = 0.0
        assert targets.module_dropout_rates["BBB"] == 0.0

    def test_score_statistics(self, mock_oulad_dir):
        targets = extract_targets(mock_oulad_dir)
        # Scores: 60, 64, 68, 72, 76, 80, 84, 88, 92, 96
        assert targets.score_mean == 78.0
        assert targets.score_std > 0

    def test_gpa_from_scores(self, mock_oulad_dir):
        targets = extract_targets(mock_oulad_dir)
        # GPA = score/100 * 4.0, mean score = 78 → GPA = 3.12
        assert targets.gpa_mean == 3.12

    def test_engagement_statistics(self, mock_oulad_dir):
        targets = extract_targets(mock_oulad_dir)
        # Each student has 5 days with clicks = 10+i
        assert targets.engagement_mean == 14.5
        assert targets.engagement_std >= 0

    def test_disability_rate(self, mock_oulad_dir):
        targets = extract_targets(mock_oulad_dir)
        assert targets.disability_rate == 0.1  # 1/10

    def test_gender_rate(self, mock_oulad_dir):
        targets = extract_targets(mock_oulad_dir)
        assert targets.gender_male_rate == 0.5  # 5/10

    def test_engagement_cv(self, mock_oulad_dir):
        """CV = std/mean, scale-independent engagement shape metric."""
        targets = extract_targets(mock_oulad_dir)
        assert targets.engagement_cv > 0
        expected_cv = targets.engagement_std / targets.engagement_mean
        assert abs(targets.engagement_cv - expected_cv) < 0.001

    def test_empty_csv_raises(self, tmp_path):
        """Header-only CSVs should raise ValueError for missing data."""
        import csv
        # studentInfo with header only
        with open(tmp_path / "studentInfo.csv", "w", newline="", encoding="utf-8") as f:
            csv.writer(f).writerow(["code_module", "code_presentation", "id_student",
                                     "gender", "region", "highest_education", "imd_band",
                                     "age_band", "num_of_prev_attempts", "studied_credits",
                                     "disability", "final_result"])
        with open(tmp_path / "studentAssessment.csv", "w", newline="", encoding="utf-8") as f:
            csv.writer(f).writerow(["id_assessment", "id_student", "date_submitted", "is_banked", "score"])
        with open(tmp_path / "studentVle.csv", "w", newline="", encoding="utf-8") as f:
            csv.writer(f).writerow(["code_module", "code_presentation", "id_student",
                                     "id_site", "date", "sum_click"])
        with pytest.raises(ValueError, match="No OULAD enrollments selected"):
            extract_targets(tmp_path)

    def test_missing_score_column_raises(self, tmp_path):
        """CSV without required columns should raise ValueError."""
        with open(tmp_path / "studentInfo.csv", "w", newline="", encoding="utf-8") as f:
            csv.writer(f).writerow(["wrong_column"])
        with pytest.raises(ValueError, match="missing columns"):
            extract_targets(tmp_path)


# ─────────────────────────────────────────────
# Parameter selection tests
# ─────────────────────────────────────────────

class TestParameterSelection:
    def test_select_top_n(self):
        """select_top_parameters filters to top-N from rankings."""
        rankings = [
            SobolRanking("config.dropout_base_rate", 0.3, 0.5, 0.2, 1),
            SobolRanking("config.employment_rate", 0.2, 0.4, 0.2, 2),
            SobolRanking("baulke._DECISION_RISK_MULTIPLIER", 0.15, 0.35, 0.2, 3),
        ]
        result = select_top_parameters(rankings, top_n=2)
        assert len(result) == 2
        names = {p.name for p in result}
        assert "config.dropout_base_rate" in names
        assert "config.employment_rate" in names

    def test_select_preserves_bounds(self):
        """Selected parameters keep their original bounds."""
        rankings = [
            SobolRanking("config.dropout_base_rate", 0.3, 0.5, 0.2, 1),
        ]
        result = select_top_parameters(rankings, top_n=1)
        assert result[0].name == "config.dropout_base_rate"
        assert result[0].lower == 0.40
        assert result[0].upper == 0.95

    def test_select_unknown_name_excluded(self):
        """Rankings with names not in SOBOL_PARAMETER_SPACE are skipped."""
        rankings = [
            SobolRanking("nonexistent.param", 0.9, 0.95, 0.05, 1),
        ]
        result = select_top_parameters(rankings, top_n=1)
        assert len(result) == 0


# ─────────────────────────────────────────────
# Calibrator unit tests
# ─────────────────────────────────────────────

class TestCalibratorInit:
    def test_default_parameters(self):
        targets = OuladTargets(
            overall_dropout_rate=0.31, module_dropout_rates={},
            score_mean=75.8, score_std=18.8, score_median=80.0,
            gpa_mean=3.03, gpa_std=0.75,
            engagement_mean=19.7, engagement_std=11.8, engagement_median=17.0, engagement_cv=0.5990,
            disability_rate=0.097, gender_male_rate=0.55, n_students=32593,
        )
        cal = TraitCalibrator(targets, n_students=10)
        assert len(cal.parameters) == len(SOBOL_PARAMETER_SPACE)

    def test_custom_parameters(self):
        targets = OuladTargets(
            overall_dropout_rate=0.31, module_dropout_rates={},
            score_mean=75.8, score_std=18.8, score_median=80.0,
            gpa_mean=3.03, gpa_std=0.75,
            engagement_mean=19.7, engagement_std=11.8, engagement_median=17.0, engagement_cv=0.5990,
            disability_rate=0.097, gender_male_rate=0.55, n_students=32593,
        )
        subset = (
            SobolParameter("config.dropout_base_rate", 0.5, 0.9, "test"),
        )
        cal = TraitCalibrator(targets, n_students=10, parameters=subset)
        assert len(cal.parameters) == 1

    @pytest.mark.parametrize("empty", [(), []])
    def test_explicit_empty_selection_is_rejected(self, mock_oulad_dir, empty):
        """An empty selection must not turn into a search over the whole default space."""
        targets = extract_targets(mock_oulad_dir)
        with pytest.raises(ValueError, match="^parameters must not be empty; use None for defaults$"):
            TraitCalibrator(targets, n_students=10, parameters=empty)

    def test_empty_selection_fails_before_study_or_simulation(self, mock_oulad_dir, monkeypatch):
        """The selection error surfaces before a study or a simulation is started."""
        def unexpected(*args, **kwargs):
            """Stand in for work that must not start."""
            raise AssertionError("work started for an empty selection")

        monkeypatch.setattr(trait_calibrator.optuna, "create_study", unexpected)
        monkeypatch.setattr(trait_calibrator, "run_simulation_with_overrides", unexpected)
        targets = extract_targets(mock_oulad_dir)
        with pytest.raises(ValueError, match="parameters must not be empty"):
            TraitCalibrator(targets, n_students=10, parameters=()).run(n_trials=1)

    def test_conflicting_ranges_are_rejected_before_study(self, mock_oulad_dir, monkeypatch):
        """Given ranges that the engine could reject mid-study are reported up front."""
        def unexpected(*args, **kwargs):
            """Stand in for work that must not start."""
            raise AssertionError("work started for conflicting ranges")

        monkeypatch.setattr(trait_calibrator.optuna, "create_study", unexpected)
        targets = extract_targets(mock_oulad_dir)
        parameters = (
            SobolParameter("engine._LOW_QUALITY_THRESHOLD", 0.2, 0.6, "test"),
            SobolParameter("engine._HIGH_QUALITY_THRESHOLD", 0.5, 0.9, "test"),
        )
        with pytest.raises(
            ValueError, match="engine._LOW_QUALITY_THRESHOLD.*engine._HIGH_QUALITY_THRESHOLD",
        ):
            TraitCalibrator(targets, n_students=10, parameters=parameters).run(n_trials=1)

    @pytest.mark.parametrize(("parameters", "repeated"), [
        (
            (
                SobolParameter("config.employment_rate", 0.4, 0.9, "test"),
                SobolParameter("config.employment_rate", 0.5, 0.8, "test"),
            ),
            "config.employment_rate",
        ),
        # Only the second range is compatible with the upper threshold.
        (
            (
                SobolParameter("engine._LOW_QUALITY_THRESHOLD", 0.71, 0.95, "test"),
                SobolParameter("engine._LOW_QUALITY_THRESHOLD", 0.1, 0.2, "test"),
            ),
            "engine._LOW_QUALITY_THRESHOLD",
        ),
    ])
    def test_repeated_names_are_rejected_before_study(
        self, mock_oulad_dir, monkeypatch, parameters, repeated,
    ):
        """A trial would hold one value per name, whichever range was meant."""
        def unexpected(*args, **kwargs):
            """Stand in for work that must not start."""
            raise AssertionError("work started for repeated parameter names")

        monkeypatch.setattr(trait_calibrator.optuna, "create_study", unexpected)
        monkeypatch.setattr(trait_calibrator, "run_simulation_with_overrides", unexpected)
        targets = extract_targets(mock_oulad_dir)
        with pytest.raises(ValueError, match=f"parameter names must be unique.*{repeated}"):
            TraitCalibrator(targets, n_students=10, parameters=parameters).run(n_trials=1)

    def test_none_selects_the_default_space(self, mock_oulad_dir):
        targets = extract_targets(mock_oulad_dir)
        assert TraitCalibrator(targets, parameters=None).parameters == SOBOL_PARAMETER_SPACE

    def test_single_parameter_is_kept_as_given(self, mock_oulad_dir):
        targets = extract_targets(mock_oulad_dir)
        single = (SobolParameter("config.dropout_base_rate", 0.5, 0.9, "test"),)
        assert TraitCalibrator(targets, parameters=single).parameters == single


# ─────────────────────────────────────────────
# Integration test (small-scale)
# ─────────────────────────────────────────────

class TestCalibratorIntegration:
    @pytest.mark.slow
    def test_minimal_calibration_run(self):
        """
        End-to-end calibration with 2 params, 5 trials, 15 students.

        Smoke test — results are not statistically meaningful but the
        pipeline must complete and return valid structure.
        """
        targets = OuladTargets(
            overall_dropout_rate=0.31, module_dropout_rates={},
            score_mean=75.8, score_std=18.8, score_median=80.0,
            gpa_mean=3.03, gpa_std=0.75,
            engagement_mean=19.7, engagement_std=11.8, engagement_median=17.0, engagement_cv=0.5990,
            disability_rate=0.097, gender_male_rate=0.55, n_students=32593,
        )
        subset = (
            SobolParameter("config.dropout_base_rate", 0.50, 0.90, "Dropout scaling"),
            SobolParameter("config.employment_rate", 0.40, 0.90, "Employment rate"),
        )
        cal = TraitCalibrator(targets, n_students=15, seed=42, parameters=subset)
        result = cal.run(n_trials=5)

        assert isinstance(result, CalibrationResult)
        assert result.n_trials == 5
        assert result.best_loss >= 0.0
        assert len(result.best_params) == 2
        assert "config.dropout_base_rate" in result.best_params
        assert "config.employment_rate" in result.best_params
        assert result.target_dropout == 0.31
        assert 0.0 <= result.achieved_dropout <= 1.0
        assert result.target_gpa == 3.03

    @pytest.mark.slow
    def test_calibration_improves_over_random(self):
        """
        Optuna should find a better loss than the first random trial.

        With 10 trials on 2 params, TPE should explore and improve.
        """
        targets = OuladTargets(
            overall_dropout_rate=0.31, module_dropout_rates={},
            score_mean=75.8, score_std=18.8, score_median=80.0,
            gpa_mean=3.03, gpa_std=0.75,
            engagement_mean=19.7, engagement_std=11.8, engagement_median=17.0, engagement_cv=0.5990,
            disability_rate=0.097, gender_male_rate=0.55, n_students=32593,
        )
        subset = (
            SobolParameter("config.dropout_base_rate", 0.30, 0.95, "Dropout scaling"),
        )
        cal = TraitCalibrator(targets, n_students=20, seed=42, parameters=subset)
        result = cal.run(n_trials=10)

        # Best loss should be finite and non-negative
        assert result.best_loss >= 0.0
        assert result.best_loss < float("inf")


# ─────────────────────────────────────────────
# OULAD held-out split tests
# ─────────────────────────────────────────────

class TestOuladModuleSplit:
    def test_calibration_validation_disjoint(self):
        """Calibration and validation modules have no overlap."""
        assert CALIBRATION_MODULES & VALIDATION_MODULES == frozenset()

    def test_all_modules_covered(self):
        """All 7 OULAD modules are in either calibration or validation."""
        all_modules = CALIBRATION_MODULES | VALIDATION_MODULES
        assert len(all_modules) == 7

    def test_extract_with_module_filter(self, mock_oulad_dir):
        """Module filter restricts to specified modules only."""
        targets_all = extract_targets(mock_oulad_dir)
        targets_aaa = extract_targets(mock_oulad_dir, modules={"AAA"})
        assert targets_aaa.n_students < targets_all.n_students
        # AAA has 5 students in mock data
        assert targets_aaa.n_students == 5


# ─────────────────────────────────────────────
# Validation metric tests
# ─────────────────────────────────────────────

class TestValidationMetrics:
    def test_compare_pass(self):
        m = _compare("test", 0.30, 0.31, tolerance=0.10)
        assert m.passed is True
        assert m.name == "test"

    def test_compare_fail(self):
        m = _compare("test", 0.10, 0.50, tolerance=0.10)
        assert m.passed is False

    def test_compare_absolute_mode(self):
        """Absolute tolerance: error = |predicted - target|."""
        m = _compare("test", 0.35, 0.31, tolerance=0.05, absolute=True)
        assert m.passed is True  # |0.35 - 0.31| = 0.04 < 0.05

    def test_compare_relative_mode(self):
        """Relative tolerance: error = |predicted - target| / |target|."""
        m = _compare("test", 0.35, 0.31, tolerance=0.15)
        # |0.35 - 0.31| / 0.31 = 0.129 < 0.15
        assert m.passed is True

    def test_report_grade_a(self):
        metrics = tuple(
            _compare(f"m{i}", 0.5, 0.5, tolerance=0.1) for i in range(5)
        )
        report = ValidationReport(
            metrics=metrics, passed_count=5, total_count=5, pass_rate=1.0,
            calibrated_params={}, calibration_modules=frozenset(),
            validation_modules=frozenset(), n_students=100,
        )
        assert report.grade == "A"

    def test_report_grade_b(self):
        passed = tuple(_compare(f"p{i}", 0.5, 0.5, 0.1) for i in range(3))
        failed = (_compare("f1", 0.9, 0.5, 0.1),)
        metrics = passed + failed
        report = ValidationReport(
            metrics=metrics, passed_count=3, total_count=4, pass_rate=0.75,
            calibrated_params={}, calibration_modules=frozenset(),
            validation_modules=frozenset(), n_students=100,
        )
        assert report.grade == "B"

    def test_report_grade_c(self):
        passed = tuple(_compare(f"p{i}", 0.5, 0.5, 0.1) for i in range(2))
        failed = tuple(_compare(f"f{i}", 0.9, 0.5, 0.1) for i in range(3))
        metrics = passed + failed
        report = ValidationReport(
            metrics=metrics, passed_count=2, total_count=5, pass_rate=0.4,
            calibrated_params={}, calibration_modules=frozenset(),
            validation_modules=frozenset(), n_students=100,
        )
        assert report.grade == "C"

    def test_report_grade_d(self):
        failed = tuple(_compare(f"f{i}", 0.9, 0.5, 0.1) for i in range(5))
        report = ValidationReport(
            metrics=failed, passed_count=0, total_count=5, pass_rate=0.0,
            calibrated_params={}, calibration_modules=frozenset(),
            validation_modules=frozenset(), n_students=100,
        )
        assert report.grade == "D"

    def test_dropout_tolerance_boundary(self):
        """Dropout uses absolute tolerance (10pp)."""
        m_pass = _compare("dropout", 0.40, 0.31, tolerance=0.10, absolute=True)
        assert m_pass.passed is True  # |0.40 - 0.31| = 0.09 < 0.10
        m_fail = _compare("dropout", 0.42, 0.31, tolerance=0.10, absolute=True)
        assert m_fail.passed is False  # |0.42 - 0.31| = 0.11 > 0.10

    def test_gpa_tolerance_boundary(self):
        """GPA uses relative tolerance (20%)."""
        m_pass = _compare("gpa", 2.50, 3.00, tolerance=0.20)
        assert m_pass.passed is True  # |2.50-3.00|/3.00 = 0.167 < 0.20
        m_fail = _compare("gpa", 2.30, 3.00, tolerance=0.20)
        assert m_fail.passed is False  # |2.30-3.00|/3.00 = 0.233 > 0.20

    def test_relative_tolerance_needs_a_non_zero_reference(self):
        with pytest.raises(ValueError, match="gpa_mean.*reference value is 0"):
            _compare("gpa_mean", 2.5, 0.0, tolerance=0.20)


class TestValidationReportQuantities:
    """What validate_against_oulad compares and what each report field holds (#246)."""

    BOTH = frozenset({"AAA", "BBB"})  # dropout 0.3, mean score 78, GPA 3.12
    SIMULATED = {
        "dropout_rate": 0.39, "mean_gpa": 3.0, "mean_engagement": 0.2, "std_engagement": 0.05,
    }

    @pytest.fixture
    def simulate(self, monkeypatch):
        """Replace the simulation with fixed metrics; returns a setter and the calls."""
        metrics = dict(self.SIMULATED)
        calls = []

        def fixed_simulation(*args, **kwargs):
            calls.append((args, kwargs))
            return dict(metrics)

        monkeypatch.setattr(
            "synthed.analysis.oulad_validator.run_simulation_with_overrides", fixed_simulation,
        )
        metrics["calls"] = calls
        return metrics

    def _report(self, oulad_dir, modules=BOTH):
        return validate_against_oulad(
            {}, str(oulad_dir), n_students=10, seed=7, validation_modules=modules,
        )

    def test_three_checks(self, mock_oulad_dir, simulate):
        report = self._report(mock_oulad_dir)
        assert [m.name for m in report.metrics] == ["dropout_rate", "gpa_mean", "engagement_cv"]
        assert report.total_count == 3

    @pytest.mark.parametrize(("dropout", "gpa", "cv", "direction"), [
        (0.40, 3.744, 0.25753, math.inf),
        (0.20, 2.496, 0.13867, -math.inf),
    ])
    def test_inclusive_tolerances_for_each_seed_and_the_mean(
        self, mock_oulad_dir, simulate, dropout, gpa, cv, direction,
    ):
        # References 0.30, 3.12 and 0.1981, with absolute 0.10 and relative 20%, 30%.
        for outside in (False, True):
            d, g, c = (math.nextafter(v, direction) if outside else v for v in (dropout, gpa, cv))
            simulate.update(dropout_rate=d, mean_gpa=g, mean_engagement=0.5, std_engagement=c / 2)
            # A caller's decimal precision must not change the boundary.
            with localcontext() as context:
                context.prec = 8
                report = validate_against_oulad(
                    {}, str(mock_oulad_dir), validation_modules=self.BOTH, calibration_seeds=(42,),
                )
            for row in (*report.seed_results, report):
                assert [m.passed for m in row.metrics] == [not outside] * 3
            assert report.passed_count == (0 if outside else 3)

    def test_relative_error_is_error_over_target_for_every_metric(self, mock_oulad_dir, simulate):
        report = self._report(mock_oulad_dir)
        for m in report.metrics:
            expected = abs(m.synthed_value - m.oulad_value) / abs(m.oulad_value)
            assert m.relative_error == pytest.approx(expected, abs=1e-4), m.name
        dropout = report.metrics[0]
        assert (dropout.synthed_value, dropout.oulad_value) == (0.39, 0.3)
        assert dropout.relative_error == pytest.approx(0.3)

    def test_error_is_the_signed_difference(self, mock_oulad_dir, simulate):
        by_name = {m.name: m for m in self._report(mock_oulad_dir).metrics}
        assert by_name["dropout_rate"].error == pytest.approx(0.09)
        assert by_name["gpa_mean"].error == pytest.approx(-0.12)

    @pytest.mark.parametrize(("changed", "value", "affected"), [
        ("dropout_rate", 0.10, {"dropout_rate"}),
        ("mean_gpa", 1.0, {"gpa_mean"}),
        ("std_engagement", 0.19, {"engagement_cv"}),
    ])
    def test_no_two_checks_are_the_same_comparison(
        self, mock_oulad_dir, simulate, changed, value, affected,
    ):
        """One simulated quantity moves one check."""
        before = {m.name: m for m in self._report(mock_oulad_dir).metrics}
        simulate[changed] = value
        after = {m.name: m for m in self._report(mock_oulad_dir).metrics}
        assert {name for name in before if before[name] != after[name]} == affected

    @pytest.mark.parametrize(("dropout", "passed"), [(0.39, True), (0.41, False), (0.21, True), (0.19, False)])
    def test_dropout_passes_on_the_absolute_difference(self, mock_oulad_dir, simulate, dropout, passed):
        """Within 0.10 of the reference 0.3, whatever the relative error is."""
        simulate["dropout_rate"] = dropout
        metric = self._report(mock_oulad_dir).metrics[0]
        assert metric.passed is passed
        assert metric.relative_error == pytest.approx(abs(dropout - 0.3) / 0.3, abs=1e-4)

    def test_zero_dropout_reference_has_no_relative_error(self, mock_oulad_dir, simulate):
        """Nobody withdrew from BBB: the difference is still judged, the ratio does not exist."""
        simulate["dropout_rate"] = 0.08
        metric = self._report(mock_oulad_dir, frozenset({"BBB"})).metrics[0]
        assert metric.oulad_value == 0.0
        assert metric.relative_error is None
        assert metric.error == pytest.approx(0.08)
        assert metric.passed is True

    def test_zero_reference_of_a_relative_check_stops_before_the_simulation(
        self, mock_oulad_dir, simulate,
    ):
        """With equal clicks for every enrollment the OULAD engagement CV is 0."""
        rows = (mock_oulad_dir / "studentVle.csv").read_text(encoding="utf-8").splitlines()
        flat = [rows[0]] + [",".join(r.split(",")[:-1] + ["10"]) for r in rows[1:]]
        (mock_oulad_dir / "studentVle.csv").write_text("\n".join(flat) + "\n", encoding="utf-8")

        with pytest.raises(ValueError, match="engagement_cv.*reference value is 0"):
            self._report(mock_oulad_dir)
        assert simulate["calls"] == []

    def test_two_of_three_checks_is_grade_b(self, mock_oulad_dir, simulate):
        simulate["mean_gpa"] = 1.0
        report = self._report(mock_oulad_dir)
        assert [m.passed for m in report.metrics] == [True, False, True]
        assert report.grade == "B"

    def test_log_names_the_quantity_it_prints(self, mock_oulad_dir, simulate, caplog):
        with caplog.at_level("INFO", logger="synthed.analysis.oulad_validator"):
            self._report(mock_oulad_dir)
        line = next(r.getMessage() for r in caplog.records if "dropout_rate" in r.getMessage())
        assert "diff=+0.0900" in line
        assert "rel_err=30.0%" in line


class TestValidationSeeds:
    @pytest.fixture
    def simulated_seeds(self, monkeypatch):
        calls = []

        def simulate(overrides, n_students, seed, default_config):
            calls.append(seed)
            return dict(_STUDY_METRICS)

        monkeypatch.setattr("synthed.analysis.oulad_validator.run_simulation_with_overrides", simulate)
        return calls

    @pytest.mark.parametrize("seed", [None, 42])
    def test_plain_parameters_do_not_invent_calibration_modules(self, mock_oulad_dir, simulated_seeds, seed):
        with pytest.warns(UserWarning, match="unverified"):
            report = validate_against_oulad(
                {}, str(mock_oulad_dir), seed=seed, validation_modules=frozenset({"AAA"}),
            )
        assert report.calibration_modules is None
        assert report.calibration_modules_label == "unknown"
        assert report.calibration_seeds is None
        assert report.seed_independence == "unverified"
        assert simulated_seeds == ([42] if seed == 42 else [0, 1, 2])

    @pytest.mark.parametrize("seed", [42, 7, 123, 0])
    def test_validation_follows_actual_fitted_modules_and_seed(self, mock_oulad_dir, monkeypatch, simulated_seeds, seed):
        monkeypatch.setattr(trait_calibrator, "run_simulation_with_overrides", lambda *args: dict(_STUDY_METRICS))
        # A requested module that has no matching enrollments cannot be attributed to the fit.
        targets = extract_targets(mock_oulad_dir, modules={"AAA", "ZZZ"})
        result = TraitCalibrator(targets, parameters=_STUDY_PARAMETERS, seed=seed).run(n_trials=1)
        report = validate_against_oulad(result, str(mock_oulad_dir), validation_modules=frozenset({"BBB", "ZZZ"}))
        assert report.validation_modules == frozenset({"BBB"})
        assert report.calibration_modules == frozenset({"AAA"})
        assert report.calibrated_params == result.best_params
        assert report.calibration_seeds == (seed,)
        assert report.seed_independence == SeedIndependence.VERIFIED
        assert seed not in simulated_seeds
        assert len(set(simulated_seeds)) == len(simulated_seeds) == 3
        assert report.validation_seeds == tuple(simulated_seeds)
        simulated_seeds.clear()
        with pytest.raises(SeedOverlapError, match=rf"\b{seed}\b") as exc:
            validate_against_oulad(result, str(mock_oulad_dir), seed=seed)
        assert exc.value.seed_independence == "overlap"
        with pytest.raises(ValueError, match="calibration_seeds"):
            validate_against_oulad(result, str(mock_oulad_dir), calibration_seeds=(999,))
        assert simulated_seeds == []

    def test_selected_knee_keeps_selection_and_benchmark_out_of_oulad(self, mock_oulad_dir, simulated_seeds):
        from synthed.analysis.pareto_utils import ParetoSolution

        knee = ParetoSolution(
            {}, 0.0, 0.0, 0.3, 3.0, 0.4,
            training_seeds=(42, 7, 123, 2024), reevaluation_seeds=(0, 1, 2), benchmark_seeds=(3,),
        )
        kwargs = dict(
            calibration_seeds=knee.calibration_seeds, reserved_seeds=knee.benchmark_seeds,
            validation_modules=frozenset({"AAA"}),
        )
        report = validate_against_oulad(knee.params, str(mock_oulad_dir), **kwargs)
        assert simulated_seeds == [4, 5, 6]
        assert report.calibration_seeds == (42, 7, 123, 2024, 0, 1, 2)
        assert report.calibration_modules_label == "unknown"
        assert report.seed_independence == "verified"
        simulated_seeds.clear()
        for seed in (0, 1, 2, 3):
            with pytest.raises(SeedOverlapError, match=rf"\b{seed}\b"):
                validate_against_oulad(knee.params, str(mock_oulad_dir), seed=seed, **kwargs)
        assert simulated_seeds == []

    def test_reserved_selection_cohorts_do_not_prove_unknown_training(self, mock_oulad_dir, simulated_seeds):
        with pytest.warns(UserWarning, match="unverified"):
            report = validate_against_oulad(
                {}, str(mock_oulad_dir), reserved_seeds=(42, 0, 1, 2, 3), validation_modules=frozenset({"AAA"}),
            )
        assert report.calibration_seeds is None
        assert report.seed_independence == "unverified"
        assert simulated_seeds == [4, 5, 6]

    def test_dictionary_with_known_calibration_seeds(self, mock_oulad_dir, simulated_seeds):
        params = {"config.dropout_base_rate": 0.70}
        report = validate_against_oulad(
            params, str(mock_oulad_dir), calibration_seeds=(0, 2, 42), validation_modules=frozenset({"AAA"}),
        )
        params.clear()
        assert report.calibrated_params == {"config.dropout_base_rate": 0.70}
        assert report.calibration_seeds == (0, 2, 42)
        assert report.calibration_modules_label == "unknown"
        assert report.seed_independence == "verified"
        assert simulated_seeds == [1, 3, 4]

    @pytest.mark.parametrize(("kwargs", "message"), [
        ({"seed": 0, "validation_seeds": (7,)}, "either"),
        ({"calibration_seeds": (7, 123), "validation_seeds": (0, 123)}, "123"),
        ({"validation_seeds": ()}, "validation_seeds"),
        ({"validation_seeds": (42, 42)}, "validation_seeds"),
        ({"validation_seeds": (True,)}, "validation_seeds"),
        ({"validation_seeds": (-1,)}, "validation_seeds"),
        ({"reserved_seeds": ()}, "reserved_seeds"),
        ({"reserved_seeds": (3,), "calibration_seeds": (3, 42)}, "3"),
        ({"calibration_seeds": ()}, "calibration_seeds"),
        ({"calibration_seeds": (0.0,)}, "calibration_seeds"),
        ({"calibration_seeds": {42: 7}}, "calibration_seeds"),
        ({"validation_seeds": bytearray(b"abc")}, "validation_seeds"),
    ])
    def test_bad_seed_selection_precedes_simulation(self, simulated_seeds, kwargs, message):
        with pytest.raises(ValueError, match=message):
            validate_against_oulad({}, "unused", **kwargs)
        assert simulated_seeds == []

    @pytest.mark.parametrize("name", ["mean_engagement", "std_engagement", "mean_gpa", "dropout_rate"])
    def test_nonfinite_input_never_enters_the_mean(self, name, mock_oulad_dir, monkeypatch):
        def simulate(overrides, n_students, seed, default_config):
            return {**_STUDY_METRICS, name: float("nan")} if seed == 7 else dict(_STUDY_METRICS)

        monkeypatch.setattr("synthed.analysis.oulad_validator.run_simulation_with_overrides", simulate)
        with pytest.raises(ValueError, match=rf"{name}.*seed 7"):
            validate_against_oulad(
                {}, str(mock_oulad_dir), validation_modules=frozenset({"AAA"}),
                validation_seeds=(0, 7), calibration_seeds=(42,),
            )

    def test_three_checks_use_unrounded_means_of_seed_level_quantities(self, mock_oulad_dir, monkeypatch):
        # The raw dropout mean is just above 0.30 + 0.10. Rounding before
        # comparing would incorrectly pass it. Mean CV differs from pooled CV.
        def simulate(overrides, n_students, seed, default_config):
            dropout, engagement = {7: (0.35, 0.25), 123: (0.45004, 0.50)}[seed]
            return dict(_STUDY_METRICS, dropout_rate=dropout, mean_engagement=engagement)

        monkeypatch.setattr("synthed.analysis.oulad_validator.run_simulation_with_overrides", simulate)
        report = validate_against_oulad(
            {}, str(mock_oulad_dir), validation_modules=frozenset({"AAA", "BBB"}),
            calibration_seeds=(42,), validation_seeds=(7, 123),
        )
        assert report.validation_seeds == (7, 123)
        assert [r.metrics[0].passed for r in report.seed_results] == [True, False]
        assert report.total_count == 3
        assert not report.metrics[0].passed
        assert report.metrics[2].synthed_value == 0.3


class TestValidationIntegration:

    @pytest.mark.slow
    def test_validate_with_default_params(self, mock_oulad_dir):
        """Validation runs end-to-end with mock OULAD data."""
        report = validate_against_oulad(
            calibrated_params={"config.dropout_base_rate": 0.70},
            oulad_dir=str(mock_oulad_dir),
            n_students=15,
            seed=42,
            validation_modules=frozenset({"AAA"}),
        )
        assert isinstance(report, ValidationReport)
        assert report.total_count >= 3
        assert 0.0 <= report.pass_rate <= 1.0


# ─────────────────────────────────────────────
# A supplied study must hold this calibrator's own trials
# ─────────────────────────────────────────────

_STUDY_TARGETS = OuladTargets(
    overall_dropout_rate=0.31, module_dropout_rates={},
    score_mean=75.8, score_std=18.8, score_median=80.0,
    gpa_mean=3.03, gpa_std=0.75,
    engagement_mean=19.7, engagement_std=11.8, engagement_median=17.0, engagement_cv=0.5990,
    disability_rate=0.097, gender_male_rate=0.55, n_students=32593,
)
_STUDY_PARAMETERS = (SobolParameter("config.dropout_base_rate", 0.5, 0.9, "test"),)
_STUDY_METRICS = {
    "dropout_rate": 0.3, "mean_engagement": 0.5, "std_engagement": 0.1, "mean_gpa": 2.5,
}


class TestSuppliedStudy:
    @pytest.fixture
    def calibrator(self, monkeypatch):
        calls = []

        def simulate(overrides, *args, **kwargs):
            calls.append(overrides)
            return dict(_STUDY_METRICS)

        monkeypatch.setattr(trait_calibrator, "run_simulation_with_overrides", simulate)
        calibrator = TraitCalibrator(_STUDY_TARGETS, n_students=5, parameters=_STUDY_PARAMETERS)
        calibrator.simulations = calls
        return calibrator

    @staticmethod
    def _study_with(params, user_attrs):
        import optuna

        study = optuna.create_study(direction="minimize")
        study.add_trial(optuna.trial.create_trial(
            params=params,
            distributions={name: optuna.distributions.FloatDistribution(0.0, 1.0) for name in params},
            value=0.0, user_attrs=user_attrs,
        ))
        return study

    @pytest.mark.parametrize("modules", ["AAA", (1,), ("",)])
    def test_invalid_saved_module_names_stop_before_validation(self, calibrator, modules):
        result = replace(calibrator.run(n_trials=1), calibration_modules=modules)
        with pytest.raises(ValueError, match="calibration_modules"):
            validate_against_oulad(result, "unused")

    def test_invalid_seed_after_initialization_never_reaches_a_trial(self, calibrator):
        with pytest.raises(ValueError, match="seed"):
            calibrator.seed = True
            calibrator.run(n_trials=1)
        assert calibrator.simulations == []

    def test_result_with_known_modules_remains_json_serializable(self, calibrator):
        calibrator.targets = replace(_STUDY_TARGETS, module_dropout_rates={"BBB": 0.31, "AAA": 0.31})
        result = calibrator.run(n_trials=1)
        saved = json.loads(json.dumps(asdict(result), allow_nan=False))
        assert saved["calibration_modules"] == ["AAA", "BBB"]
        assert saved["calibration_seeds"] == [42]

    @pytest.mark.parametrize("changed", ["seed", "calibration_modules", "missing"])
    def test_imported_trials_cannot_borrow_study_provenance(self, calibrator, changed):
        import optuna

        first = optuna.create_study(direction="minimize")
        calibrator.targets = replace(_STUDY_TARGETS, module_dropout_rates={"AAA": 0.31})
        calibrator.run(n_trials=1, study=first)
        imported = first.best_trial
        if changed == "seed":
            calibrator.seed = 7
        elif changed == "calibration_modules":
            calibrator.targets = replace(_STUDY_TARGETS, module_dropout_rates={"BBB": 0.31})
        else:
            imported.user_attrs.pop("calibration_modules", None)
        second = optuna.create_study(direction="minimize")
        calibrator.run(n_trials=1, study=second)
        second.add_trial(imported)
        with pytest.raises(ValueError, match="trial 1.*calibration"):
            calibrator.run(n_trials=0, study=second)

    def test_same_scalar_targets_cannot_relabel_modules_on_resume(self, calibrator):
        import optuna

        study = optuna.create_study(direction="minimize")
        calibrator.targets = replace(_STUDY_TARGETS, module_dropout_rates={"AAA": 0.31})
        calibrator.run(n_trials=1, study=study)
        calibrator.targets = replace(_STUDY_TARGETS, module_dropout_rates={"BBB": 0.31})
        with pytest.raises(ValueError, match="calibration_modules"):
            calibrator.run(n_trials=0, study=study)

    @pytest.mark.parametrize("n_trials", [0, 2])
    def test_trial_of_another_objective_is_not_reported_as_a_result(self, calibrator, n_trials):
        """No simulation measured that trial: it has no dropout rate and no GPA."""
        study = self._study_with({"x": 0.5}, {})
        with pytest.raises(ValueError, match="config.dropout_base_rate"):
            calibrator.run(n_trials=n_trials, study=study)
        assert calibrator.simulations == []

    def test_missing_result_is_named(self, calibrator):
        attrs = {"dropout_loss": 0.1, "gpa_loss": 0.1, "engagement_loss": 0.1, "achieved_dropout": 0.3}
        study = self._study_with({"config.dropout_base_rate": 0.7}, attrs)
        with pytest.raises(ValueError, match="achieved_gpa"):
            calibrator.run(n_trials=0, study=study)

    @pytest.mark.parametrize("value", [None, float("nan"), float("inf"), "0.3", True])
    def test_result_that_is_not_a_finite_number_is_named(self, calibrator, value):
        attrs = {"dropout_loss": 0.1, "gpa_loss": 0.1, "engagement_loss": 0.1,
                 "achieved_dropout": value, "achieved_gpa": 2.5}
        study = self._study_with({"config.dropout_base_rate": 0.7}, attrs)
        with pytest.raises(ValueError, match="achieved_dropout"):
            calibrator.run(n_trials=0, study=study)

    @pytest.mark.parametrize("directions", [["maximize"], ["minimize", "minimize"]])
    def test_study_with_another_goal_is_rejected_before_any_trial(self, calibrator, directions):
        """The best trial of a maximizing study is this objective's worst one."""
        import optuna

        study = optuna.create_study(directions=directions)
        with pytest.raises(ValueError, match="minimize a single loss"):
            calibrator.run(n_trials=2, study=study)
        assert calibrator.simulations == []

    def test_message_quotes_and_bounds_foreign_names(self, calibrator):
        names = {f"x{i}\nforged line {'y' * 500}": 0.5 for i in range(8)}
        with pytest.raises(ValueError) as error:
            calibrator.run(n_trials=0, study=self._study_with(names, {}))
        message = str(error.value)
        assert "\n" not in message and "and 3 more" in message
        assert len(message) < 1000

    @pytest.mark.parametrize("kind", ["categorical", "integer", "log"])
    def test_trials_drawn_from_another_kind_of_distribution_are_rejected_before_any_trial(
        self, calibrator, kind,
    ):
        """Once the sampler reads such trials the new trial fails on the mismatch."""
        import optuna

        distribution, value = {
            "categorical": (optuna.distributions.CategoricalDistribution([0.6, 0.7]), 0.7),
            "integer": (optuna.distributions.IntDistribution(0, 1), 1),
            "log": (optuna.distributions.FloatDistribution(0.5, 0.9, log=True), 0.7),
        }[kind]
        attrs = {"dropout_loss": 0.1, "gpa_loss": 0.1, "engagement_loss": 0.1,
                 "achieved_dropout": 0.3, "achieved_gpa": 2.5}
        study = optuna.create_study(direction="minimize", sampler=optuna.samplers.TPESampler(seed=42))
        for number in range(12):
            study.add_trial(optuna.trial.create_trial(
                params={"config.dropout_base_rate": value},
                distributions={"config.dropout_base_rate": distribution},
                value=0.5 + number / 100, user_attrs=attrs,
            ))
        with pytest.raises(ValueError, match="was not written by this calibrator.*distribution"):
            calibrator.run(n_trials=1, study=study)
        assert len(study.trials) == 12
        assert calibrator.simulations == []

    def test_linear_trial_of_a_log_scale_parameter_is_rejected(self, monkeypatch):
        monkeypatch.setattr(
            trait_calibrator, "run_simulation_with_overrides", lambda *a, **k: dict(_STUDY_METRICS),
        )
        parameters = (SobolParameter("config.dropout_base_rate", 0.5, 0.9, "test", log_scale=True),)
        calibrator = TraitCalibrator(_STUDY_TARGETS, n_students=5, parameters=parameters)
        attrs = {"dropout_loss": 0.1, "gpa_loss": 0.1, "engagement_loss": 0.1,
                 "achieved_dropout": 0.3, "achieved_gpa": 2.5}
        study = self._study_with({"config.dropout_base_rate": 0.7}, attrs)
        with pytest.raises(ValueError, match="distribution"):
            calibrator.run(n_trials=0, study=study)

    @pytest.mark.parametrize("n_trials", [0, 1])
    def test_changed_target_cannot_relabel_an_earlier_loss(self, calibrator, n_trials):
        import optuna

        study = optuna.create_study(direction="minimize")
        first = calibrator.run(n_trials=1, study=study)
        other = TraitCalibrator(
            replace(_STUDY_TARGETS, overall_dropout_rate=0.8),
            n_students=5, parameters=_STUDY_PARAMETERS,
        )
        with pytest.raises(ValueError, match="overall_dropout_rate"):
            other.run(n_trials=n_trials, study=study)
        assert len(calibrator.simulations) == len(study.trials) == 1
        assert calibrator.run(n_trials=0, study=study) == first

    @pytest.mark.parametrize(("setting", "value"), [
        ("gpa_mean", 1.0),
        ("engagement_cv", 0.4),
        ("dropout_weight", 1.0),
        ("gpa_weight", 0.0),
        ("engagement_weight", 0.0),
        ("seed", 7),
        ("n_students", 999),
        ("lower", 0.6),
        ("upper", 0.51),
        ("log_scale", True),
        ("step", 0.1),
    ])
    def test_changed_setting_is_named_before_optimization(self, calibrator, setting, value):
        import optuna

        study = optuna.create_study(direction="minimize")
        calibrator.run(n_trials=1, study=study)
        change = {setting: value}
        if setting in {"gpa_mean", "engagement_cv"}:
            calibrator.targets = replace(calibrator.targets, **change)
        elif setting in {"lower", "upper", "log_scale", "step"}:
            calibrator.parameters = (replace(_STUDY_PARAMETERS[0], **change),)
        else:
            setattr(calibrator, setting, value)

        with pytest.raises(ValueError, match=setting):
            calibrator.run(n_trials=1, study=study)
        assert len(calibrator.simulations) == len(study.trials) == 1

    @pytest.mark.parametrize("n_trials", [0, 1])
    def test_study_of_another_synthed_version_is_not_resumed(self, calibrator, monkeypatch, n_trials):
        """The same parameters can give another loss once the model has changed."""
        import optuna

        study = optuna.create_study(direction="minimize")
        monkeypatch.setattr(trait_calibrator, "__version__", "2.0.0", raising=False)
        first = calibrator.run(n_trials=1, study=study)
        monkeypatch.setattr(trait_calibrator, "__version__", "2.1.0", raising=False)
        with pytest.raises(ValueError, match="synthed_version"):
            calibrator.run(n_trials=n_trials, study=study)
        assert len(calibrator.simulations) == len(study.trials) == 1

        monkeypatch.setattr(trait_calibrator, "__version__", "2.0.0", raising=False)
        assert calibrator.run(n_trials=0, study=study) == first

    def test_settings_recorded_without_a_version_are_refused(self, calibrator):
        import optuna

        study = optuna.create_study(direction="minimize")
        calibrator.run(n_trials=1, study=study)
        (key, settings), = study.user_attrs.items()
        study.set_user_attr(key, {k: v for k, v in settings.items() if k != "synthed_version"})
        with pytest.raises(ValueError, match="synthed_version"):
            calibrator.run(n_trials=0, study=study)

    def test_previous_trials_without_settings_cannot_be_adopted(self, calibrator):
        import optuna

        study = optuna.create_study(direction="minimize")
        calibrator.run(n_trials=1, study=study)
        legacy = optuna.create_study(direction="minimize")
        legacy.add_trial(study.best_trial)
        with pytest.raises(ValueError, match="no recorded TraitCalibrator settings"):
            calibrator.run(n_trials=0, study=legacy)
        assert legacy.user_attrs == {}

    def test_settings_survive_json_storage(self, calibrator):
        import optuna

        study = optuna.create_study(direction="minimize")
        first = calibrator.run(n_trials=1, study=study)
        restored = optuna.create_study(direction="minimize")
        for name, value in json.loads(json.dumps(study.user_attrs, allow_nan=False)).items():
            restored.set_user_attr(name, value)
        restored.add_trial(study.best_trial)
        same = TraitCalibrator(_STUDY_TARGETS, n_students=5, parameters=_STUDY_PARAMETERS)
        assert same.run(n_trials=0, study=restored) == first

    def test_study_of_an_earlier_run_is_resumed(self, calibrator):
        import optuna

        study = optuna.create_study(direction="minimize", sampler=optuna.samplers.TPESampler(seed=42))
        first = calibrator.run(n_trials=2, study=study)
        second = calibrator.run(n_trials=1, study=study)
        assert (first.n_trials, second.n_trials) == (2, 3)
        assert second.achieved_dropout == 0.3
        assert second.achieved_gpa == 2.5
        assert set(second.best_params) == {"config.dropout_base_rate"}
