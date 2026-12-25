"""NSGA-II calibration, Pareto front, knee-point, parallel branch, profile-object signatures."""
from __future__ import annotations

import optuna
import pytest

from synthed.analysis.nsga2_calibrator import (
    NSGAIICalibrationError,
    NSGAIICalibrator,
    select_nsga2_parameters,
)
from synthed.analysis.pareto_utils import ParetoResult, ParetoSolution
from synthed.analysis.sobol_sensitivity import SobolRanking

# The course rates that every simulation result carries.
_COURSE_RATES = {
    "course_pass_rate": 0.4, "course_distinction_rate": 0.1, "course_fail_rate": 0.2,
}


def _simulate_with_grade_floor_failure(*, overrides, **kwargs):
    """A module-level worker that can be pickled by the real process pool."""
    if overrides["grading.grade_floor"] > 0.50:
        raise RuntimeError("Synthetic worker failure")
    return {
        **_COURSE_RATES,
        "dropout_rate": 0.30,
        "mean_gpa": 2.5,
        "mean_engagement": 0.40,
    }


class TestSelectNsga2Parameters:
    def _make_rankings(self) -> list[SobolRanking]:
        return [
            SobolRanking(parameter="grading.grade_floor", s1=0.2, st=0.3, interaction=0.1, rank=1),
            SobolRanking(parameter="config.employment_rate", s1=0.15, st=0.25, interaction=0.1, rank=2),
            SobolRanking(parameter="inst.technology_quality", s1=0.1, st=0.2, interaction=0.1, rank=3),
            SobolRanking(parameter="kember._QUALITY_FACTOR", s1=0.08, st=0.15, interaction=0.07, rank=4),
            SobolRanking(parameter="baulke._RECOVERY_1_TO_0", s1=0.05, st=0.10, interaction=0.05, rank=5),
            SobolRanking(parameter="gonzalez._RECOVERY_BASE", s1=0.04, st=0.08, interaction=0.04, rank=6),
        ]

    def test_excludes_config_and_inst_prefixes(self):
        rankings = self._make_rankings()
        result = select_nsga2_parameters(rankings, top_n=10)
        names = [p.name for p in result]
        assert not any(n.startswith("config.") for n in names)
        assert not any(n.startswith("inst.") for n in names)

    def test_returns_top_n_engine_theory_params(self):
        rankings = self._make_rankings()
        result = select_nsga2_parameters(rankings, top_n=3)
        names = [p.name for p in result]
        assert "grading.grade_floor" in names

    def test_returns_tuple_of_sobol_parameters(self):
        rankings = self._make_rankings()
        result = select_nsga2_parameters(rankings, top_n=3)
        assert isinstance(result, tuple)

    def test_empty_rankings_returns_empty(self):
        result = select_nsga2_parameters([], top_n=5)
        assert result == ()

    def test_cli_leaves_a_slot_for_the_next_ranked_parameter(self):
        from run_calibration import GPA_FORCE_INCLUDE

        selected = select_nsga2_parameters(
            self._make_rankings(), top_n=4, force_include=GPA_FORCE_INCLUDE,
        )
        assert {p.name for p in selected} == {
            "grading.grade_floor", "engine._ASSIGN_GPA_WEIGHT", "engine._EXAM_GPA_WEIGHT",
            "kember._QUALITY_FACTOR",
        }

    def test_cli_forced_parameters_each_change_the_gpa_objective(self):
        from run_calibration import GPA_FORCE_INCLUDE
        from synthed.analysis._sim_runner import run_simulation_with_overrides
        from synthed.benchmarks.profiles import PROFILES

        profile = PROFILES["default"]
        fixed = NSGAIICalibrator()._build_fixed_overrides(profile)
        forced = select_nsga2_parameters([], force_include=GPA_FORCE_INCLUDE)
        assert forced
        for param in forced:
            # Compare the ends of the search interval on the same quick-mode cohort.
            errors = []
            for value in (param.lower, param.upper):
                result = run_simulation_with_overrides(
                    overrides={**fixed, param.name: value},
                    n_students=100, seed=42, default_config=profile.persona_config,
                    calibration_mode=True,
                )
                errors.append(abs(result["mean_gpa"] - profile.reference_stats.gpa_mean))
            assert errors[0] != pytest.approx(errors[1]), param.name

    def test_force_include_adds_params(self):
        """force_include surfaces a param that would NOT appear via ranking alone."""
        rankings = self._make_rankings()
        # top_n=1 would only pick kember (first non-excluded by rank)
        # grading.pass_threshold is not in rankings at all — force adds it
        result = select_nsga2_parameters(
            rankings, top_n=3,
            force_include=frozenset({"grading.pass_threshold"}),
        )
        names = [p.name for p in result]
        assert "grading.pass_threshold" in names

    def test_force_include_respects_total(self):
        rankings = self._make_rankings()
        force = frozenset({"grading.grade_floor", "grading.pass_threshold"})
        top_n = 5
        result = select_nsga2_parameters(
            rankings, top_n=top_n,
            force_include=force,
        )
        names = [p.name for p in result]
        assert force.issubset(names)
        non_forced = [n for n in names if n not in force]
        assert len(non_forced) <= top_n - len(force)
        assert len(names) == len(set(names))  # no duplicates

    def test_force_include_unknown_name_raises(self):
        rankings = self._make_rankings()
        with pytest.raises(ValueError, match="Unknown force_include"):
            select_nsga2_parameters(
                rankings, top_n=5,
                force_include=frozenset({"grading.__does_not_exist__"}),
            )

    def test_force_include_fixed_prefix_raises(self):
        rankings = self._make_rankings()
        with pytest.raises(ValueError, match="cannot contain fixed-prefix"):
            select_nsga2_parameters(
                rankings, top_n=5,
                force_include=frozenset({"config.employment_rate"}),
            )


class TestNSGAIICalibrationError:
    def test_is_runtime_error(self):
        with pytest.raises(RuntimeError):
            raise NSGAIICalibrationError("test")


class TestNSGAIICalibrator:
    def test_init_stores_params(self):
        cal = NSGAIICalibrator(n_students=50, seed=99, n_workers=2)
        assert cal._n_students == 50
        assert cal._seed == 99
        assert cal._n_workers == 2

    def test_build_fixed_overrides_includes_float_fields(self):
        from synthed.benchmarks.profiles import PROFILES
        cal = NSGAIICalibrator()
        profile = PROFILES["default"]
        overrides = cal._build_fixed_overrides(profile)
        assert "config.employment_rate" in overrides
        assert "inst.technology_quality" in overrides
        assert overrides["inst.technology_quality"] == 0.60

    def test_build_fixed_overrides_excludes_bool_fields(self):
        from synthed.benchmarks.profiles import PROFILES
        cal = NSGAIICalibrator()
        profile = PROFILES["default"]
        overrides = cal._build_fixed_overrides(profile)
        assert "config.generate_names" not in overrides

    def test_build_fixed_overrides_all_values_are_float(self):
        from synthed.benchmarks.profiles import PROFILES
        cal = NSGAIICalibrator()
        profile = PROFILES["default"]
        overrides = cal._build_fixed_overrides(profile)
        for key, val in overrides.items():
            assert isinstance(val, float), f"{key} is not float: {type(val)}"

    def test_unknown_profile_raises(self):
        cal = NSGAIICalibrator()
        with pytest.raises(NSGAIICalibrationError, match="Unknown profile"):
            cal.run("nonexistent_profile", n_trials=10)


class TestHVTracking:
    @pytest.mark.slow
    def test_run_populates_hv_history(self, monkeypatch):
        import random
        rng = random.Random(42)

        def _mock_sim(**kwargs):
            return {
                **_COURSE_RATES,
                "dropout_rate": 0.20 + rng.random() * 0.25,
                "mean_gpa": 2.0 + rng.random() * 1.5,
                "mean_engagement": 0.3 + rng.random() * 0.4,
            }

        monkeypatch.setattr(
            "synthed.analysis.nsga2_calibrator.run_simulation_with_overrides",
            _mock_sim,
        )

        rankings = [
            SobolRanking(parameter="grading.grade_floor", s1=0.2, st=0.3, interaction=0.1, rank=1),
            SobolRanking(parameter="kember._QUALITY_FACTOR", s1=0.15, st=0.25, interaction=0.1, rank=2),
            SobolRanking(parameter="gonzalez._RECOVERY_BASE", s1=0.1, st=0.2, interaction=0.1, rank=3),
        ]

        recorded = set()
        set_user_attr = optuna.trial.Trial.set_user_attr

        def observe(trial, key, value):
            recorded.add((key, value))
            set_user_attr(trial, key, value)

        monkeypatch.setattr(optuna.trial.Trial, "set_user_attr", observe)
        cal = NSGAIICalibrator(n_students=30, seed=42)
        result = cal.run(
            profile="default",
            pop_size=5,
            n_trials=20,
            sobol_rankings=rankings,
            sobol_top_n=3,
        )

        assert len(result.hv_history) > 0
        assert {item for item in recorded if item[0].endswith("_rate")} == {
            ("course_pass_rate", 0.4), ("course_distinction_rate", 0.1),
        }
        assert all(hv >= 0 for hv in result.hv_history)


class TestNSGAIIIntegration:
    """Integration test with a very small NSGA-II run."""

    @pytest.mark.slow
    def test_small_nsga2_produces_pareto_result(self, monkeypatch):
        """Minimal run: pop=5, n_trials=20, n_students=30.

        Mocks the simulation runner to return controllable values that
        satisfy all constraints (engagement >= 0.3, dropout in range).
        This tests the NSGA-II machinery end-to-end without depending
        on full simulation behavior with tiny populations.
        """
        import random

        rng = random.Random(42)

        def _mock_sim(**kwargs):
            return {
                **_COURSE_RATES,
                "dropout_rate": 0.20 + rng.random() * 0.25,  # 0.20-0.45
                "mean_gpa": 2.0 + rng.random() * 1.5,        # 2.0-3.5
                "mean_engagement": 0.3 + rng.random() * 0.4,  # 0.3-0.7
            }

        monkeypatch.setattr(
            "synthed.analysis.nsga2_calibrator.run_simulation_with_overrides",
            _mock_sim,
        )

        rankings = [
            SobolRanking(parameter="grading.grade_floor", s1=0.2, st=0.3, interaction=0.1, rank=1),
            SobolRanking(parameter="kember._QUALITY_FACTOR", s1=0.15, st=0.25, interaction=0.1, rank=2),
            SobolRanking(parameter="gonzalez._RECOVERY_BASE", s1=0.1, st=0.2, interaction=0.1, rank=3),
            SobolRanking(parameter="baulke._DECISION_RISK_MULTIPLIER", s1=0.08, st=0.15, interaction=0.07, rank=4),
            SobolRanking(parameter="engine._TINTO_ACADEMIC_WEIGHT", s1=0.05, st=0.10, interaction=0.05, rank=5),
        ]

        cal = NSGAIICalibrator(n_students=30, seed=42)
        result = cal.run(
            profile="default",
            pop_size=5,
            n_trials=20,
            sobol_rankings=rankings,
            sobol_top_n=5,
        )

        assert isinstance(result, ParetoResult)
        assert result.profile_name == "default"
        assert len(result.pareto_front) > 0
        assert result.knee_point is not None
        assert result.n_evaluations == 20
        assert len(result.parameter_names) == 5

    @pytest.mark.slow
    def test_validate_solution_returns_stats(self):
        """Test validate_solution returns (dropout_mean, dropout_std, gpa_mean, gpa_std)."""
        cal = NSGAIICalibrator(n_students=30, seed=42)
        solution = ParetoSolution(
            params={"grading.grade_floor": 0.45},
            dropout_error=0.05,
            gpa_error=0.1,
            achieved_dropout=0.30,
            achieved_gpa=2.5,
            achieved_engagement=0.5,
        )
        d_mean, d_std, g_mean, g_std = cal.validate_solution(
            solution,
            profile="default",
            n_students=30,
            seeds=(42, 123),
        )
        assert 0.0 <= d_mean <= 1.0
        assert d_std >= 0.0
        assert 0.0 <= g_mean <= 4.0
        assert g_std >= 0.0


class TestNSGAIIBranches:
    """Coverage uplift for branches not exercised by existing integration tests."""

    @staticmethod
    def _rankings_for() -> list[SobolRanking]:
        return [
            SobolRanking(parameter="grading.grade_floor", s1=0.2, st=0.3, interaction=0.1, rank=1),
            SobolRanking(parameter="kember._QUALITY_FACTOR", s1=0.15, st=0.25, interaction=0.1, rank=2),
            SobolRanking(parameter="gonzalez._RECOVERY_BASE", s1=0.1, st=0.2, interaction=0.1, rank=3),
            SobolRanking(parameter="baulke._DECISION_RISK_MULTIPLIER", s1=0.08, st=0.15, interaction=0.07, rank=4),
            SobolRanking(parameter="engine._TINTO_ACADEMIC_WEIGHT", s1=0.05, st=0.10, interaction=0.05, rank=5),
        ]

    @pytest.mark.slow
    def test_run_accepts_profile_object(self, monkeypatch):
        """`profile` parameter accepts a BenchmarkProfile instance, not just a name."""
        import random
        from synthed.benchmarks.profiles import PROFILES

        rng = random.Random(42)

        def _mock_sim(**kwargs):
            return {
                **_COURSE_RATES,
                "dropout_rate": 0.20 + rng.random() * 0.25,
                "mean_gpa": 2.0 + rng.random() * 1.5,
                "mean_engagement": 0.3 + rng.random() * 0.4,
            }

        monkeypatch.setattr(
            "synthed.analysis.nsga2_calibrator.run_simulation_with_overrides",
            _mock_sim,
        )

        profile_obj = PROFILES["default"]
        cal = NSGAIICalibrator(n_students=20, seed=42)
        result = cal.run(
            profile=profile_obj,
            pop_size=4,
            n_trials=8,
            sobol_rankings=self._rankings_for(),
            sobol_top_n=3,
        )
        assert result.profile_name == profile_obj.name

    @pytest.mark.slow
    def test_no_feasible_solutions_raises(self, monkeypatch):
        """When every trial violates constraints, NSGA-II raises NSGAIICalibrationError."""
        # Engagement = 0.0 always violates the `0.1 - eng <= 0` constraint.
        def _infeasible_sim(**kwargs):
            return {
                **_COURSE_RATES,
                "dropout_rate": 0.30,
                "mean_gpa": 2.5,
                "mean_engagement": 0.0,
            }

        monkeypatch.setattr(
            "synthed.analysis.nsga2_calibrator.run_simulation_with_overrides",
            _infeasible_sim,
        )

        cal = NSGAIICalibrator(n_students=10, seed=42)
        with pytest.raises(NSGAIICalibrationError, match="no feasible solutions"):
            cal.run(
                profile="default",
                pop_size=4,
                n_trials=8,
                sobol_rankings=self._rankings_for(),
                sobol_top_n=3,
            )

    @pytest.mark.slow
    def test_sequential_trial_exception_is_handled(self, monkeypatch, caplog):
        """A simulation exception on one trial does not crash the run; trial is marked FAIL."""
        import logging
        import random
        rng = random.Random(7)
        call_count = {"n": 0}

        def _flaky_sim(**kwargs):
            call_count["n"] += 1
            if call_count["n"] == 2:
                raise RuntimeError("Synthetic worker failure")
            return {
                **_COURSE_RATES,
                "dropout_rate": 0.25 + rng.random() * 0.15,
                "mean_gpa": 2.4 + rng.random() * 0.6,
                "mean_engagement": 0.4 + rng.random() * 0.3,
            }

        monkeypatch.setattr(
            "synthed.analysis.nsga2_calibrator.run_simulation_with_overrides",
            _flaky_sim,
        )

        cal = NSGAIICalibrator(n_students=15, seed=42)
        with caplog.at_level(logging.WARNING, logger="synthed.analysis.nsga2_calibrator"):
            result = cal.run(
                profile="default",
                pop_size=4,
                n_trials=8,
                sobol_rankings=self._rankings_for(),
                sobol_top_n=3,
            )
        assert call_count["n"] >= 2
        assert isinstance(result.pareto_front, tuple)
        # Confirm the study.tell(state=TrialState.FAIL) branch in _run_sequential
        # ran by matching the warning that path emits.
        assert any(
            "Synthetic worker failure" in rec.message
            for rec in caplog.records
        )

    @pytest.mark.slow
    def test_parallel_trial_exception_is_recorded_once_and_search_continues(self, monkeypatch, caplog):
        """A failed simulation in the first batch must not abort the second."""
        from unittest.mock import Mock

        create_study = optuna.create_study
        study = None

        def enqueue_trials(**kwargs):
            nonlocal study
            study = create_study(**kwargs)
            study.tell = Mock(wraps=study.tell)
            for floor in (0.45, 0.55, 0.40, 0.35):
                study.enqueue_trial({"grading.grade_floor": floor})
            return study

        monkeypatch.setattr(optuna, "create_study", enqueue_trials)
        monkeypatch.setattr(
            "synthed.analysis.nsga2_calibrator.run_simulation_with_overrides",
            _simulate_with_grade_floor_failure,
        )
        result = NSGAIICalibrator(n_workers=2).run(
            profile="default", pop_size=2, n_trials=4,
            sobol_rankings=self._rankings_for(), sobol_top_n=1,
        )

        assert result.n_evaluations == 4
        assert [call.args[0].number for call in study.tell.call_args_list] == [0, 1, 2, 3]
        assert [trial.state.name for trial in study.trials] == [
            "COMPLETE", "FAIL", "COMPLETE", "COMPLETE",
        ]
        assert "Synthetic worker failure" in caplog.text

    @pytest.mark.slow
    def test_progress_log_emitted_at_milestone(self, monkeypatch, caplog):
        """A milestone progress log fires somewhere during the run.

        The exact cadence (currently `pop_size * 5` trials) is an implementation
        detail of `_run_sequential` / `_run_parallel`; this test asserts only the
        *contract* — at least one `Progress: N/n_trials trials` log is emitted.
        """
        import logging
        import random
        import re
        rng = random.Random(11)

        def _mock_sim(**kwargs):
            return {
                **_COURSE_RATES,
                "dropout_rate": 0.25 + rng.random() * 0.15,
                "mean_gpa": 2.4 + rng.random() * 0.6,
                "mean_engagement": 0.4 + rng.random() * 0.3,
            }

        monkeypatch.setattr(
            "synthed.analysis.nsga2_calibrator.run_simulation_with_overrides",
            _mock_sim,
        )

        # n_trials chosen large enough to exceed any plausible cadence so the
        # contract is exercised regardless of future tuning of the modulo.
        n_trials = 10
        cal = NSGAIICalibrator(n_students=15, seed=42)
        with caplog.at_level(logging.INFO, logger="synthed.analysis.nsga2_calibrator"):
            cal.run(
                profile="default",
                pop_size=2,
                n_trials=n_trials,
                sobol_rankings=self._rankings_for(),
                sobol_top_n=3,
            )
        progress = re.compile(rf"Progress:\s+\d+/{n_trials}\s+trials")
        assert any(progress.search(rec.message) for rec in caplog.records)

    @pytest.mark.slow
    def test_parallel_branch_minimal_real_run(self):
        """`_run_parallel` (n_workers=2) executes via real ProcessPoolExecutor.

        Use a small real simulation to exercise pickling + IPC + result aggregation.

        Tiny populations can produce all-infeasible Pareto fronts on a single
        seed; retry with a different seed before failing so that a
        deterministic regression in `_run_parallel` (e.g., a pickling break
        surfacing as `NSGAIICalibrationError` on every seed) still trips the
        test rather than being silently absorbed.
        """
        rankings = [
            SobolRanking(parameter="grading.grade_floor", s1=0.2, st=0.3, interaction=0.1, rank=1),
        ]
        last_error: NSGAIICalibrationError | None = None
        for seed in (42, 2024):
            cal = NSGAIICalibrator(n_students=30, seed=seed, n_workers=2)
            assert cal._n_workers == 2  # guard against silent fallback to sequential
            try:
                result = cal.run(
                    profile="default",
                    pop_size=2,
                    n_trials=4,
                    sobol_rankings=rankings,
                    sobol_top_n=1,
                )
            except NSGAIICalibrationError as exc:
                last_error = exc
                continue
            assert isinstance(result, ParetoResult)
            assert result.n_evaluations == 4
            return
        pytest.fail(
            f"`_run_parallel` produced no feasible solution on either retry seed; "
            f"last error: {last_error}"
        )

    @pytest.mark.slow
    def test_validate_solution_accepts_profile_object(self):
        from synthed.benchmarks.profiles import PROFILES
        cal = NSGAIICalibrator(n_students=20, seed=42)
        solution = ParetoSolution(
            params={"grading.grade_floor": 0.45},
            dropout_error=0.05, gpa_error=0.1,
            achieved_dropout=0.30, achieved_gpa=2.5, achieved_engagement=0.5,
        )
        d_mean, d_std, g_mean, g_std = cal.validate_solution(
            solution,
            profile=PROFILES["default"],
            n_students=20,
            seeds=(42,),
        )
        assert 0.0 <= d_mean <= 1.0
        assert 0.0 <= g_mean <= 4.0

    @pytest.mark.slow
    def test_reevaluate_pareto_front_accepts_profile_object(self):
        from synthed.benchmarks.profiles import PROFILES
        cal = NSGAIICalibrator(n_students=20, seed=42)
        sol = ParetoSolution(
            params={"grading.grade_floor": 0.45},
            dropout_error=0.05, gpa_error=0.1,
            achieved_dropout=0.37, achieved_gpa=2.5, achieved_engagement=0.5,
        )
        result = cal.reevaluate_pareto_front(
            pareto_front=(sol,),
            profile=PROFILES["default"],
            n_students=20,
            seeds=(42,),
        )
        assert isinstance(result, ParetoResult)
        assert result.profile_name == PROFILES["default"].name


class TestSobolStageFailure:
    def test_invalid_sobol_metric_stops_before_parameter_selection(self, monkeypatch):
        """An invalid metric in the built-in Sobol stage ends the calibration."""
        def outputs_with_nan(self, samples):
            """Varying outputs with one non-finite dropout rate."""
            rows = [
                {"dropout_rate": i / len(samples), "mean_engagement": i / len(samples), "mean_gpa": float(i)}
                for i in range(len(samples))
            ]
            rows[0]["dropout_rate"] = float("nan")
            return rows

        def unexpected(*args, **kwargs):
            """Stand in for parameter selection, which must not start."""
            raise AssertionError("parameter selection started after an invalid Sobol metric")

        monkeypatch.setattr(
            "synthed.analysis.sobol_sensitivity.SobolAnalyzer._run_simulations", outputs_with_nan,
        )
        monkeypatch.setattr("synthed.analysis.nsga2_calibrator.select_nsga2_parameters", unexpected)
        with pytest.raises(ValueError, match="dropout_rate.*non_finite"):
            NSGAIICalibrator(n_students=10).run(profile="default", pop_size=2, n_trials=2)


class TestReevaluatePareto:
    def test_filtered_front_and_knee_use_errors_after_averaging(self, monkeypatch):
        from synthed.benchmarks.profiles import PROFILES

        target = PROFILES["default"].reference_stats
        front = tuple(
            ParetoSolution(
                params={"grading.grade_floor": floor},
                dropout_error=dropout_error, gpa_error=gpa_error,
                achieved_dropout=0.35, achieved_gpa=2.5, achieved_engagement=0.5,
            )
            for floor, dropout_error, gpa_error in (
                (0.4, 0.01, 0.03), (0.45, 0.02, 0.02), (0.5, 0.03, 0.01),
            )
        )

        def simulate(*, overrides, seed, **kwargs):
            # Only the middle candidate hits both targets after averaging.
            floor = overrides["grading.grade_floor"]
            shift = 0.125 if seed == 42 else -0.125
            return {
                "dropout_rate": target.dropout_rate + (0.0625 if floor == 0.4 else shift),
                "mean_gpa": target.gpa_mean + (0.0625 if floor == 0.5 else shift),
                "mean_engagement": 0.5,
            }

        monkeypatch.setattr("synthed.analysis.nsga2_calibrator.run_simulation_with_overrides", simulate)
        result = NSGAIICalibrator().reevaluate_pareto_front(front, "default", seeds=(42, 7))
        assert result.n_evaluations == 6
        assert result.pareto_front == (result.knee_point,)
        assert result.knee_point.params == front[1].params
        assert result.knee_point.dropout_error == pytest.approx(0)
        assert result.knee_point.gpa_error == pytest.approx(0)

    @pytest.mark.slow
    def test_reevaluate_returns_new_pareto_result(self):
        cal = NSGAIICalibrator(n_students=30, seed=42)
        s1 = ParetoSolution(
            params={"grading.grade_floor": 0.45},
            dropout_error=0.05, gpa_error=0.1,
            achieved_dropout=0.37, achieved_gpa=2.5, achieved_engagement=0.5,
        )
        s2 = ParetoSolution(
            params={"grading.grade_floor": 0.50},
            dropout_error=0.08, gpa_error=0.05,
            achieved_dropout=0.34, achieved_gpa=2.7, achieved_engagement=0.47,
        )
        front = (s1, s2)
        result = cal.reevaluate_pareto_front(
            pareto_front=front,
            profile="default",
            n_students=30,
            seeds=(42, 123),
        )
        assert isinstance(result, ParetoResult)
        assert len(result.pareto_front) <= 2
        assert result.knee_point is not None
        assert result.profile_name == "default"


class TestEngagementIsAConstraintOnly:
    """Engagement enters the search as a floor; it has no target (#247)."""

    @staticmethod
    def _knee(engagement: float, floor: float) -> dict:
        return {
            "dropout_error": 0.01, "gpa_error": 0.02,
            "achieved_dropout": 0.31, "achieved_gpa": 3.0,
            "achieved_engagement": engagement,
            "params": {"grading.grade_floor": floor},
        }

    def test_cli_knee_comparison_holds_one_engagement_quantity(self, monkeypatch, tmp_path):
        """The solutions the script rebuilds carry the achieved engagement and nothing else for it."""
        import run_calibration

        knees = {42: self._knee(0.1554, 0.45), 2024: self._knee(0.1383, 0.47)}

        class FakeCalibrator:
            def __init__(self, n_students, seed, n_workers):
                self.seed = seed

        def fake_profile(cal, name, *args, **kwargs):
            return {"profile": name, "knee_point": knees[cal.seed]}

        compared = []

        def capture(a, b):
            compared.append((a, b))
            return 0.0

        monkeypatch.setattr(run_calibration, "run_sobol", lambda **kwargs: [])
        monkeypatch.setattr(run_calibration, "NSGAIICalibrator", FakeCalibrator)
        monkeypatch.setattr(run_calibration, "calibrate_profile", fake_profile)
        monkeypatch.setattr(run_calibration, "compare_knee_points", capture)
        monkeypatch.setattr(run_calibration, "OUTPUT_DIR", tmp_path / "calibration")
        monkeypatch.setattr("sys.argv", ["run_calibration.py"])
        run_calibration.main()

        assert len(compared) == 1
        for solution, knee in zip(compared[0], (knees[42], knees[2024])):
            assert solution.params == knee["params"]
            assert solution.achieved_engagement == knee["achieved_engagement"]
            assert not hasattr(solution, "engagement_error")

    @staticmethod
    def _run(monkeypatch, engagement: float, n_trials: int = 8):
        def fake_sim(overrides, **kwargs):
            floor = overrides["grading.grade_floor"]
            return {
                **_COURSE_RATES,
                "dropout_rate": 0.25 + floor / 5, "mean_gpa": 2.0 + 2 * floor,
                "mean_engagement": engagement,
            }

        monkeypatch.setattr("synthed.analysis.nsga2_calibrator.run_simulation_with_overrides", fake_sim)
        ranking = [SobolRanking(parameter="grading.grade_floor", s1=0.2, st=0.3, interaction=0.1, rank=1)]
        return NSGAIICalibrator(n_students=10, seed=42).run(
            profile="default", pop_size=4, n_trials=n_trials, sobol_rankings=ranking, sobol_top_n=1,
        )

    def test_solutions_of_a_run_have_no_engagement_error(self, monkeypatch):
        """A search returns the achieved engagement of each solution, without an error to a target."""
        result = self._run(monkeypatch, engagement=0.16)
        assert len(result.pareto_front) >= 1
        for solution in result.pareto_front:
            assert solution.achieved_engagement == 0.16
            assert not hasattr(solution, "engagement_error")

    def test_engagement_at_the_floor_is_feasible(self, monkeypatch):
        """The floor of 0.1 on the mean engagement of retained students is inclusive."""
        assert len(self._run(monkeypatch, engagement=0.1).pareto_front) >= 1

    def test_engagement_below_the_floor_is_infeasible(self, monkeypatch):
        with pytest.raises(NSGAIICalibrationError, match="no feasible solutions"):
            self._run(monkeypatch, engagement=0.0999)
