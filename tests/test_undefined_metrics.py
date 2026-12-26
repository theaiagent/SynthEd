"""A mean over no observations is undefined: no analysis may read it as 0."""

from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor

import optuna
import pytest

from synthed.agents.persona import PersonaConfig
from synthed.analysis import nsga2_calibrator, oulad_validator, trait_calibrator
from synthed.analysis._sim_runner import (
    UndefinedMetricError,
    _extract_metrics,
    require_metrics,
    run_simulation_with_overrides,
)
from synthed.analysis.nsga2_calibrator import NSGAIICalibrationError, NSGAIICalibrator
from synthed.analysis.oulad_targets import OuladTargets
from synthed.analysis.oulad_validator import validate_against_oulad
from synthed.analysis.pareto_utils import ParetoSolution
from synthed.analysis.sobol_sensitivity import (
    InvalidSobolMetricError,
    SobolAnalyzer,
    SobolParameter,
    SobolRanking,
)
from synthed.analysis.trait_calibrator import TraitCalibrator

_DEFINED = {
    "dropout_rate": 0.3, "mean_engagement": 0.5, "std_engagement": 0.1, "mean_gpa": 2.5,
    "course_pass_rate": 0.4, "course_distinction_rate": 0.1, "course_fail_rate": 0.2,
}
_NO_GPA = {**_DEFINED, "mean_gpa": None}
_NO_ENGAGEMENT = {**_DEFINED, "dropout_rate": 1.0, "mean_engagement": None, "std_engagement": None}
_TARGETS = OuladTargets(
    overall_dropout_rate=0.31, module_dropout_rates={},
    score_mean=75.8, score_std=18.8, score_median=80.0,
    gpa_mean=3.03, gpa_std=0.75,
    engagement_mean=19.7, engagement_std=11.8, engagement_median=17.0, engagement_cv=0.5990,
    disability_rate=0.097, gender_male_rate=0.55, n_students=32593,
)
_PARAMETERS = (SobolParameter("config.dropout_base_rate", 0.5, 0.9, "test"),)
_RANKINGS = [SobolRanking(parameter="grading.grade_floor", s1=0.2, st=0.3, interaction=0.1, rank=1)]
_SOLUTION = ParetoSolution(
    params={"grading.grade_floor": 0.45}, dropout_error=0.01, gpa_error=0.1,
    achieved_dropout=0.3, achieved_gpa=2.5, achieved_engagement=0.5,
)


def _summary(**changes) -> dict:
    summary = {
        "dropout_rate": 0.3, "mean_final_engagement": 0.5, "std_final_engagement": 0.1,
        "mean_final_gpa": 2.5,
        "course_outcomes": {"total": {
            "pass_rate": 0.4, "distinction_rate": 0.1, "fail_rate": 0.2,
        }},
    }
    return {**summary, **changes}


def _sequence(results: list[dict]):
    """A stand-in simulation that returns the given results in call order."""
    remaining = list(results)

    def run(*args, **kwargs):
        return dict(remaining.pop(0))

    return run


def _capture_studies(monkeypatch) -> list[optuna.Study]:
    studies: list[optuna.Study] = []
    create_study = optuna.create_study

    def create(*args, **kwargs):
        studies.append(create_study(*args, **kwargs))
        return studies[-1]

    monkeypatch.setattr(optuna, "create_study", create)
    return studies


def _states(study: optuna.Study) -> list[str]:
    return [trial.state.name for trial in study.trials]


class TestExtractedMetrics:
    @pytest.mark.parametrize("summary_key, metric", [
        ("mean_final_engagement", "mean_engagement"),
        ("std_final_engagement", "std_engagement"),
        ("mean_final_gpa", "mean_gpa"),
    ])
    def test_undefined_summary_value_stays_undefined(self, summary_key, metric):
        assert _extract_metrics(_summary(**{summary_key: None}))[metric] is None

    @pytest.mark.parametrize("summary_key, metric", [
        ("mean_final_engagement", "mean_engagement"),
        ("std_final_engagement", "std_engagement"),
        ("mean_final_gpa", "mean_gpa"),
    ])
    def test_computed_zero_stays_zero(self, summary_key, metric):
        value = _extract_metrics(_summary(**{summary_key: 0.0}))[metric]
        assert value == 0.0 and value is not None

    def test_missing_summary_key_is_an_error(self):
        summary = _summary()
        del summary["mean_final_gpa"]
        with pytest.raises(KeyError, match="mean_final_gpa"):
            _extract_metrics(summary)


class TestRealRuns:
    """Exercise missing means on the public one-student simulation path."""

    @staticmethod
    def _run(seed: int) -> dict:
        return run_simulation_with_overrides({}, 1, seed, PersonaConfig(), calibration_mode=True)

    def test_no_retained_student_has_no_mean_engagement(self):
        metrics = self._run(8)
        assert metrics["dropout_rate"] == 1.0
        assert metrics["mean_engagement"] is None
        assert metrics["std_engagement"] is None

    def test_no_graded_student_has_no_mean_gpa(self, monkeypatch):
        from synthed.simulation.environment import Course, ODLEnvironment

        # Seed 4 can now submit work. Use a real course with no graded events
        # to keep this missing-value check independent of random attendance.
        ungraded = Course("audit", "Audit", num_assignments=0, assignment_weeks=[],
                          midterm_week=0, final_week=0)
        monkeypatch.setattr(ODLEnvironment, "_default_courses", lambda self: [ungraded])
        assert self._run(4)["mean_gpa"] is None

    def test_both_can_be_undefined(self, first_week_withdrawal):
        metrics = self._run(9)
        assert metrics["dropout_rate"] == 1.0
        assert metrics["mean_engagement"] is None
        assert metrics["mean_gpa"] is None

    def test_a_larger_run_defines_every_mean(self):
        metrics = run_simulation_with_overrides({}, 60, 42, PersonaConfig(), calibration_mode=True)
        assert all(isinstance(metrics[name], float) for name in (
            "mean_engagement", "std_engagement", "mean_gpa",
        ))


class TestRequireMetrics:
    def test_returns_the_values_in_order(self):
        assert require_metrics(_DEFINED, ("mean_gpa", "mean_engagement"), "a test") == (2.5, 0.5)

    def test_zero_is_a_value(self):
        assert require_metrics({**_DEFINED, "mean_gpa": 0.0}, ("mean_gpa",), "a test") == (0.0,)

    def test_names_every_undefined_metric_and_the_context(self):
        with pytest.raises(UndefinedMetricError) as error:
            require_metrics(
                {**_NO_ENGAGEMENT, "mean_gpa": None},
                ("mean_gpa", "mean_engagement", "std_engagement"), "trial 3",
            )
        message = str(error.value)
        assert "mean_gpa, mean_engagement, std_engagement undefined in trial 3" in message

    def test_is_a_value_error(self):
        assert issubclass(UndefinedMetricError, ValueError)


class TestSobolStops:
    @pytest.mark.parametrize("undefined, metric", [
        (_NO_GPA, "mean_gpa"), (_NO_ENGAGEMENT, "mean_engagement"),
    ])
    def test_undefined_sample_is_not_analysed(self, monkeypatch, undefined, metric):
        analyzer = SobolAnalyzer(n_students=5, seed=42, parameters=_PARAMETERS)
        n_rows = len(analyzer.generate_samples(4))
        outputs = [
            {**_DEFINED, "dropout_rate": 0.2 + 0.01 * i, "mean_gpa": 2.0 + 0.05 * i,
             "mean_engagement": 0.4 + 0.01 * i, "std_engagement": 0.1 + 0.001 * i,
             "course_pass_rate": 0.3 + 0.01 * i, "course_distinction_rate": 0.1 + 0.001 * i,
             "course_fail_rate": 0.2 + 0.001 * i}
            for i in range(n_rows)
        ]
        outputs[2] = {**outputs[2], **{k: v for k, v in undefined.items() if v is None}}
        monkeypatch.setattr(
            "synthed.analysis.sobol_sensitivity.run_simulation_with_overrides",
            _sequence(outputs),
        )
        with pytest.raises(InvalidSobolMetricError, match=metric) as error:
            analyzer.run(n_samples=4)
        assert "non-finite" in str(error.value) or "non_finite" in str(error.value)


class TestTraitCalibratorFailsTheTrial:
    def _calibrator(self) -> TraitCalibrator:
        return TraitCalibrator(_TARGETS, n_students=5, parameters=_PARAMETERS)

    @pytest.mark.parametrize("undefined", [_NO_GPA, _NO_ENGAGEMENT])
    def test_undefined_trial_is_failed_and_not_the_best(self, monkeypatch, caplog, undefined):
        studies = _capture_studies(monkeypatch)
        monkeypatch.setattr(
            trait_calibrator, "run_simulation_with_overrides",
            _sequence([_DEFINED, undefined, {**_DEFINED, "dropout_rate": 0.31}]),
        )
        with caplog.at_level(logging.WARNING, logger="synthed.analysis.trait_calibrator"):
            result = self._calibrator().run(n_trials=3)
        assert _states(studies[0]) == ["COMPLETE", "FAIL", "COMPLETE"]
        assert result.n_failed_trials == 1
        assert result.n_trials == 3
        assert studies[0].best_trial.number != 1
        assert "1 of 3 trials had an undefined mean" in caplog.text

    def test_no_failure_is_reported_when_every_mean_is_defined(self, monkeypatch):
        monkeypatch.setattr(
            trait_calibrator, "run_simulation_with_overrides", _sequence([_DEFINED] * 2),
        )
        assert self._calibrator().run(n_trials=2).n_failed_trials == 0

    def test_only_undefined_trials_is_an_error(self, monkeypatch):
        monkeypatch.setattr(
            trait_calibrator, "run_simulation_with_overrides", _sequence([_NO_GPA] * 3),
        )
        with pytest.raises(UndefinedMetricError, match="no completed trial: 3 of 3 trials"):
            self._calibrator().run(n_trials=3)

    def test_other_errors_still_stop_the_search(self, monkeypatch):
        def broken(*args, **kwargs):
            raise RuntimeError("simulation broke")

        monkeypatch.setattr(trait_calibrator, "run_simulation_with_overrides", broken)
        with pytest.raises(RuntimeError, match="simulation broke"):
            self._calibrator().run(n_trials=2)

    def test_real_one_student_search_does_not_optimise_on_zero(self):
        """Seed 8 with one student withdraws in every trial of this search."""
        calibrator = TraitCalibrator(_TARGETS, n_students=1, seed=8, parameters=(
            SobolParameter("grading.grade_floor", 0.40, 0.50, "test"),
        ))
        with pytest.raises(UndefinedMetricError, match="no completed trial"):
            calibrator.run(n_trials=2)


class TestNsga2FailsTheTrial:
    _RESULTS = [
        {**_DEFINED, "dropout_rate": 0.30, "mean_gpa": 2.4},
        _NO_GPA,
        _NO_ENGAGEMENT,
        {**_DEFINED, "dropout_rate": 0.33, "mean_gpa": 2.6},
    ]

    def _run(self, monkeypatch, n_workers: int, results: list[dict]):
        studies = _capture_studies(monkeypatch)
        monkeypatch.setattr(
            nsga2_calibrator, "run_simulation_with_overrides", _sequence(results),
        )
        if n_workers > 1:
            # One thread keeps the call order; workers of a real pool cannot be patched.
            monkeypatch.setattr(
                nsga2_calibrator, "ProcessPoolExecutor",
                lambda max_workers: ThreadPoolExecutor(max_workers=1),
            )
        calibrator = NSGAIICalibrator(n_students=5, seed=42, n_workers=n_workers)
        outcome = calibrator.run(
            profile="default", pop_size=2, n_trials=len(results),
            sobol_rankings=_RANKINGS, sobol_top_n=1,
        )
        return outcome, studies[0]

    @pytest.mark.parametrize("n_workers", [1, 2])
    def test_undefined_trial_is_failed_and_kept_off_the_front(
        self, monkeypatch, caplog, n_workers,
    ):
        with caplog.at_level(logging.WARNING, logger="synthed.analysis.nsga2_calibrator"):
            result, study = self._run(monkeypatch, n_workers, self._RESULTS)
        assert _states(study) == ["COMPLETE", "FAIL", "FAIL", "COMPLETE"]
        assert all(solution.achieved_gpa in (2.4, 2.6) for solution in result.pareto_front)
        assert all(solution.achieved_engagement == 0.5 for solution in result.pareto_front)
        assert "mean_gpa undefined in NSGA-II trial 1" in caplog.text
        assert "mean_engagement undefined in NSGA-II trial 2" in caplog.text
        assert "2 of 4 trials failed" in caplog.text

    @pytest.mark.parametrize("n_workers", [1, 2])
    def test_only_undefined_trials_is_an_error(self, monkeypatch, n_workers):
        with pytest.raises(NSGAIICalibrationError, match="4 of them failed"):
            self._run(monkeypatch, n_workers, [_NO_GPA] * 4)


class TestMultiSeedReevaluationRaises:
    def test_validate_solution_names_the_metric_and_the_seed(self, monkeypatch):
        monkeypatch.setattr(
            nsga2_calibrator, "run_simulation_with_overrides",
            _sequence([_DEFINED, _NO_GPA, _DEFINED]),
        )
        with pytest.raises(UndefinedMetricError, match="mean_gpa undefined .* seed 7 "):
            NSGAIICalibrator().validate_solution(
                _SOLUTION, "default", n_students=5, seeds=(42, 7, 123),
            )

    @pytest.mark.parametrize("undefined, metric", [
        (_NO_GPA, "mean_gpa"), (_NO_ENGAGEMENT, "mean_engagement"),
    ])
    def test_reevaluation_names_the_metric_and_the_seed(self, monkeypatch, undefined, metric):
        monkeypatch.setattr(
            nsga2_calibrator, "run_simulation_with_overrides",
            _sequence([_DEFINED, _DEFINED, undefined]),
        )
        with pytest.raises(UndefinedMetricError, match=f"{metric} undefined .* seed 123 "):
            NSGAIICalibrator().reevaluate_pareto_front(
                (_SOLUTION,), "default", n_students=5, seeds=(42, 7, 123),
            )

    def test_defined_runs_are_averaged_as_before(self, monkeypatch):
        monkeypatch.setattr(
            nsga2_calibrator, "run_simulation_with_overrides",
            _sequence([{**_DEFINED, "mean_gpa": gpa} for gpa in (2.0, 2.5, 3.0)]),
        )
        mean_dropout, _, mean_gpa, _ = NSGAIICalibrator().validate_solution(
            _SOLUTION, "default", n_students=5, seeds=(42, 7, 123),
        )
        assert mean_dropout == pytest.approx(0.3)
        assert mean_gpa == pytest.approx(2.5)


class TestOuladComparisonRaises:
    @pytest.mark.parametrize("undefined, metric", [
        (_NO_GPA, "mean_gpa"), (_NO_ENGAGEMENT, "mean_engagement, std_engagement"),
    ])
    def test_no_report_is_built_from_an_undefined_mean(self, monkeypatch, undefined, metric):
        monkeypatch.setattr(oulad_validator, "extract_targets", lambda *a, **k: _TARGETS)
        monkeypatch.setattr(
            oulad_validator, "run_simulation_with_overrides", _sequence([undefined]),
        )
        with pytest.raises(UndefinedMetricError, match=f"{metric} undefined .*seed 7, 5 students"):
            validate_against_oulad({}, "unused", n_students=5, seed=7)

    def test_real_one_student_run_is_not_graded(self, monkeypatch):
        monkeypatch.setattr(oulad_validator, "extract_targets", lambda *a, **k: _TARGETS)
        with pytest.raises(UndefinedMetricError, match="mean_engagement"):
            validate_against_oulad({}, "unused", n_students=1, seed=8)


class TestDashboardCards:
    """A real withdrawn cohort reaches the dashboard as a dash, not as a crash or a 0."""

    @pytest.fixture(scope="class")
    def dashboard(self):
        pytest.importorskip("shiny", reason="needs the dashboard extra")
        pytest.importorskip("plotly", reason="needs the dashboard extra")
        from synthed.dashboard import app
        return app

    def test_real_report_without_a_mean_shows_a_dash(self, dashboard, tmp_path, first_week_withdrawal):
        from synthed.pipeline import SynthEdPipeline
        from synthed.pipeline_config import PipelineConfig

        report = SynthEdPipeline(config=PipelineConfig(
            seed=9, output_dir=str(tmp_path),
        )).run(n_students=1)
        assert report["simulation_summary"]["mean_final_engagement"] is None
        assert report["simulation_summary"]["mean_final_gpa"] is None
        for key, digits in (("mean_final_engagement", 3), ("mean_final_gpa", 2)):
            assert dashboard._format_mean(dashboard._summary_mean(report, key), digits) == "—"

    def test_zero_is_shown_as_zero(self, dashboard):
        report = {"simulation_summary": {"mean_final_engagement": 0.0, "mean_final_gpa": 0.0}}
        assert dashboard._format_mean(
            dashboard._summary_mean(report, "mean_final_engagement"), 3,
        ) == "0.000"
        assert dashboard._format_mean(dashboard._summary_mean(report, "mean_final_gpa"), 2) == "0.00"

    def test_report_without_the_key_shows_a_dash(self, dashboard):
        assert dashboard._summary_mean({"simulation_summary": {}}, "mean_final_gpa") is None
        assert dashboard._summary_mean({}, "mean_final_gpa") is None


class TestResumedTraitStudy:
    def test_failures_of_an_earlier_call_are_not_counted_again(self, monkeypatch):
        study = optuna.create_study(direction="minimize")
        calibrator = TraitCalibrator(_TARGETS, n_students=5, parameters=_PARAMETERS)
        monkeypatch.setattr(
            trait_calibrator, "run_simulation_with_overrides", _sequence([_NO_GPA, _DEFINED]),
        )
        assert calibrator.run(n_trials=2, study=study).n_failed_trials == 1
        monkeypatch.setattr(
            trait_calibrator, "run_simulation_with_overrides", _sequence([_DEFINED]),
        )
        assert calibrator.run(n_trials=1, study=study).n_failed_trials == 0

    def test_no_trial_is_not_reported_as_an_undefined_mean(self):
        calibrator = TraitCalibrator(_TARGETS, n_students=5, parameters=_PARAMETERS)
        with pytest.raises(ValueError, match="ran no trial") as error:
            calibrator.run(n_trials=0)
        assert not isinstance(error.value, UndefinedMetricError)

    def test_a_queued_trial_run_by_this_call_is_counted(self, monkeypatch):
        """Optuna evaluates a queued trial in place, so it is not appended."""
        study = optuna.create_study(direction="minimize")
        study.enqueue_trial({_PARAMETERS[0].name: 0.6})
        calibrator = TraitCalibrator(_TARGETS, n_students=5, parameters=_PARAMETERS)
        monkeypatch.setattr(
            trait_calibrator, "run_simulation_with_overrides", _sequence([_NO_GPA, _DEFINED]),
        )
        assert calibrator.run(n_trials=2, study=study).n_failed_trials == 1

    def test_a_queued_trial_without_a_mean_is_not_reported_as_no_trial(self, monkeypatch):
        study = optuna.create_study(direction="minimize")
        study.enqueue_trial({_PARAMETERS[0].name: 0.6})
        calibrator = TraitCalibrator(_TARGETS, n_students=5, parameters=_PARAMETERS)
        monkeypatch.setattr(
            trait_calibrator, "run_simulation_with_overrides", _sequence([_NO_GPA]),
        )
        with pytest.raises(UndefinedMetricError, match="1 of 1 trials"):
            calibrator.run(n_trials=1, study=study)
