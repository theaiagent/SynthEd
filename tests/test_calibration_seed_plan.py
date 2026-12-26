"""Disjoint calibration, Pareto re-evaluation, validation and benchmark cohorts."""

from dataclasses import replace

import pytest

from synthed.analysis import nsga2_calibrator as nsga
from synthed.analysis.pareto_utils import ParetoSolution
from synthed.analysis.sobol_sensitivity import SobolRanking
from synthed.benchmarks.profiles import PROFILES


_PROFILE = replace(PROFILES["default"], seed=3)
_RANKING = [SobolRanking("grading.grade_floor", 0.1, 0.1, 0.0, 1)]
_LEGACY = ParetoSolution({"grading.grade_floor": 0.45}, 0.01, 0.05, 0.30, 3.08, 0.4)


@pytest.fixture
def calls(monkeypatch):
    seen = []

    def simulate(*, seed, n_students, **kwargs):
        seen.append((seed, n_students))
        return {"dropout_rate": 0.30, "mean_engagement": 0.40, "mean_gpa": 3.08,
                "course_pass_rate": 0.4, "course_distinction_rate": 0.1, "course_fail_rate": 0.2}

    monkeypatch.setattr(nsga, "run_simulation_with_overrides", simulate)
    return seen


def test_direct_defaults_do_not_reuse_training_or_selection_cohorts(calls):
    cal = nsga.NSGAIICalibrator(seed=42)
    fitted = cal.run(_PROFILE, pop_size=2, n_trials=2, sobol_rankings=_RANKING)
    chosen = cal.reevaluate_pareto_front(fitted.pareto_front, _PROFILE)
    result = cal.validate_solution(chosen.knee_point, _PROFILE, n_students=1000)

    by_size = {n: {seed for seed, size in calls if size == n} for n in (500, 2000, 1000)}
    assert by_size[500] == {42}
    assert by_size[2000].isdisjoint(by_size[500])
    assert by_size[1000].isdisjoint(by_size[500] | by_size[2000] | {_PROFILE.seed})
    assert len(by_size[2000]) == len(by_size[1000]) == 3
    assert len(result) == 4


def test_optimizer_cannot_train_on_benchmark_cohort(calls):
    with pytest.raises(ValueError, match="3"):
        nsga.NSGAIICalibrator(seed=3).run(_PROFILE, pop_size=2, n_trials=2, sobol_rankings=_RANKING)
    assert calls == []


def test_automatic_search_records_all_simulator_seeds(monkeypatch, calls):
    def responses(self, samples):
        return [dict(dropout_rate=x, mean_engagement=x, mean_gpa=x) for x in samples[:, 0]]

    monkeypatch.setattr(nsga.SobolAnalyzer, "_run_simulations", responses)
    cal = nsga.NSGAIICalibrator(seed=2024)
    fitted = cal.run(_PROFILE, pop_size=2, n_trials=2, sobol_top_n=1)
    assert fitted.knee_point.training_seeds == (42, 7, 123, 2024)
    assert fitted.knee_point.benchmark_seeds == (3,)
    selected = cal.reevaluate_pareto_front(fitted.pareto_front, _PROFILE)
    assert selected.knee_point.reevaluation_seeds == (0, 1, 2)
    assert selected.knee_point.calibration_seeds == (42, 7, 123, 2024, 0, 1, 2)
    cal.validate_solution(selected.knee_point, _PROFILE)
    assert calls[-3:] == [(4, 500), (5, 500), (6, 500)]


def test_invalid_auto_screen_rejected_before_any_simulation(monkeypatch, calls):
    monkeypatch.setattr(nsga.SobolAnalyzer, "run", lambda _: pytest.fail("started screen"))
    with pytest.raises(ValueError, match="3"):
        nsga.NSGAIICalibrator().run(_PROFILE, sobol_seeds=(0, 3))
    assert calls == []


def test_legacy_history_is_unverified_but_new_selection_is_known(calls):
    cal = nsga.NSGAIICalibrator()
    with pytest.warns(UserWarning, match="unverified"):
        cal.validate_solution(_LEGACY, _PROFILE, seeds=(42,))
    with pytest.warns(UserWarning, match="unverified"):
        selected = cal.reevaluate_pareto_front((_LEGACY,), _PROFILE, seeds=(42, 123))
    assert selected.knee_point.calibration_seeds is None
    assert selected.knee_point.reevaluation_seeds == (42, 123)
    with pytest.raises(ValueError, match="123"):
        cal.validate_solution(selected.knee_point, _PROFILE, seeds=(123,))
    assert [seed for seed, _ in calls] == [42, 42, 123]


def test_precomputed_rankings_preserve_known_optimizer_even_when_screen_is_unknown(calls):
    cal = nsga.NSGAIICalibrator(seed=0)
    solution = cal.run(_PROFILE, pop_size=2, n_trials=2, sobol_rankings=_RANKING).knee_point
    assert solution.calibration_seeds is None
    with pytest.warns(UserWarning, match="unverified"):
        cal.validate_solution(solution, _PROFILE)
    assert calls[-3:] == [(1, 500), (2, 500), (4, 500)]
    with pytest.raises(ValueError, match="0"):
        cal.validate_solution(solution, _PROFILE, seeds=(0,))


def test_precomputed_training_and_benchmark_reservations_follow_the_solution(calls):
    cal = nsga.NSGAIICalibrator(seed=42)
    fitted = cal.run(
        _PROFILE, pop_size=2, n_trials=2, sobol_rankings=_RANKING,
        training_seeds=(42, 7, 123, 2024), benchmark_seeds=(0, 1),
    )
    selected = cal.reevaluate_pareto_front(fitted.pareto_front, _PROFILE)
    assert selected.knee_point.reevaluation_seeds == (2, 3, 4)
    assert selected.knee_point.benchmark_seeds == (0, 1)
    assert selected.knee_point.calibration_seeds == (42, 7, 123, 2024, 2, 3, 4)
    before = calls.copy()
    for seed in selected.knee_point.calibration_seeds + (0, 1):
        with pytest.raises(ValueError, match=rf"\b{seed}\b"):
            cal.validate_solution(selected.knee_point, _PROFILE, seeds=(seed,))
    assert calls == before


def test_reselection_reserves_history_of_all_candidates(calls):
    front = (replace(_LEGACY, training_seeds=(0, 1)), replace(_LEGACY, training_seeds=(1, 2)))
    cal = nsga.NSGAIICalibrator()
    with pytest.raises(ValueError, match="2"):
        cal.reevaluate_pareto_front(front, _PROFILE, seeds=(2,))
    assert calls == []
    first = cal.reevaluate_pareto_front(front, _PROFILE)
    second = cal.reevaluate_pareto_front(first.pareto_front, _PROFILE)
    assert second.knee_point.calibration_seeds == (0, 1, 2, 4, 5, 6, 7, 8, 9)
    assert second.knee_point.reevaluation_seeds == (4, 5, 6, 7, 8, 9)


def test_stage_plan_preserves_order_and_budgets():
    from synthed.analysis._calibration_seeds import calibration_seed_plan

    plan = calibration_seed_plan(sobol_seeds=(42, 7, 123), optimizer_seeds=(42, 2024), benchmark_seeds=(3,))
    assert plan.training_seeds == (42, 7, 123, 2024)
    assert plan.reevaluation_seeds == (0, 1, 2)
    assert plan.validation_seeds == (4, 5, 6, 8, 9, 10, 11, 12, 13, 14)

    quick = calibration_seed_plan(
        sobol_seeds=(0, 5), optimizer_seeds=(0,), benchmark_seeds=(1, 2), quick=True,
    )
    assert quick.reevaluation_seeds == ()
    assert quick.validation_seeds == (3, 4, 6, 7, 8, 9, 10, 11, 12, 13)
    explicit = calibration_seed_plan(
        sobol_seeds=(42,), optimizer_seeds=(42,), benchmark_seeds=(0, 2),
        reevaluation_seeds=(10, 1), validation_seeds=(8, 6),
    )
    assert explicit.reevaluation_seeds == (10, 1)
    assert explicit.validation_seeds == (8, 6)


@pytest.mark.parametrize(("overrides", "error"), [
    ({"benchmark_seeds": (42,)}, "42"), ({"benchmark_seeds": (2024,)}, "2024"),
    ({"benchmark_seeds": ()}, "benchmark_seeds"), ({"sobol_seeds": (True,)}, "sobol_seeds"),
    ({"reevaluation_seeds": (3,)}, "3"), ({"reevaluation_seeds": (7,)}, "7"),
    ({"validation_seeds": (42,)}, "42"), ({"validation_seeds": (3,)}, "3"),
    ({"reevaluation_seeds": (2,), "validation_seeds": (2,)}, "2"),
    ({"validation_seeds": (5, 5)}, "validation_seeds"), ({"optimizer_seeds": (2**32,)}, "32-bit"),
    ({"quick": True, "reevaluation_seeds": (4,)}, "quick"),
])
def test_conflicting_or_invalid_stage_seeds_are_rejected(overrides, error):
    from synthed.analysis._calibration_seeds import calibration_seed_plan

    args = dict(sobol_seeds=(42, 7, 123), optimizer_seeds=(42, 2024), benchmark_seeds=(3,))
    with pytest.raises(ValueError, match=error):
        calibration_seed_plan(**(args | overrides))


def test_preselected_validation_cohorts_reserved_before_automatic_reevaluation():
    from synthed.analysis._calibration_seeds import calibration_seed_plan

    plan = calibration_seed_plan(
        sobol_seeds=(42, 7, 123), optimizer_seeds=(0, 2024), benchmark_seeds=(3,),
        validation_seeds=(4, 1, 6),
    )
    assert plan.validation_seeds == (4, 1, 6)
    assert plan.reevaluation_seeds == (2, 5, 8)
