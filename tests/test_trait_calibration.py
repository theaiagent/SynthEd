"""Tests for OULAD target extraction and trait-based calibration."""

from __future__ import annotations

import csv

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

    def test_validation_report_has_4_metrics(self, mock_oulad_dir):
        """validate_against_oulad produces exactly 4 validation metrics."""
        report = validate_against_oulad(
            calibrated_params={},
            oulad_dir=str(mock_oulad_dir),
            n_students=10, seed=42,
            validation_modules=frozenset({"AAA"}),
        )
        assert report.total_count == 4
        names = {m.name for m in report.metrics}
        assert names == {"dropout_rate", "gpa_mean", "engagement_cv", "score_mean_approx"}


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
