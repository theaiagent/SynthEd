"""Pareto dominance, front extraction, utilities."""
from __future__ import annotations

import pytest
from dataclasses import fields

import numpy as np
from synthed.analysis.pareto_utils import (
    ParetoSolution, ParetoResult, find_knee_point, compute_hypervolume,
    compare_knee_points,
)


def _sol(dropout_err: float, gpa_err: float, **kw) -> ParetoSolution:
    return ParetoSolution(
        params=kw.get("params", {}),
        dropout_error=dropout_err,
        gpa_error=gpa_err,
        achieved_dropout=kw.get("achieved_dropout", 0.3),
        achieved_gpa=kw.get("achieved_gpa", 2.5),
        achieved_engagement=kw.get("achieved_engagement", 0.5),
    )


class TestParetoSolution:
    def test_frozen(self):
        sol = _sol(0.1, 0.2)
        with pytest.raises(AttributeError):
            sol.dropout_error = 0.5

    def test_fields_present(self):
        sol = _sol(0.1, 0.2)
        names = {f.name for f in fields(sol)}
        assert names == {
            "params", "dropout_error", "gpa_error",
            "achieved_dropout", "achieved_gpa", "achieved_engagement",
            "training_seeds", "reevaluation_seeds", "benchmark_seeds", "training_seeds_incomplete",
        }

    def test_no_error_field_for_engagement(self):
        """Engagement is a constraint, not an objective: it has no target and no error."""
        with pytest.raises(TypeError, match="engagement_error"):
            ParetoSolution(
                params={}, dropout_error=0.1, gpa_error=0.2, engagement_error=0.34,
                achieved_dropout=0.3, achieved_gpa=2.5, achieved_engagement=0.16,
            )


class TestParetoResult:
    def test_frozen(self):
        sol = _sol(0.1, 0.2)
        result = ParetoResult(
            profile_name="test",
            pareto_front=(sol,),
            knee_point=sol,
            n_evaluations=100,
            parameter_names=("engine._X",),
        )
        with pytest.raises(AttributeError):
            result.profile_name = "other"

    def test_validation_fields_default_none(self):
        sol = _sol(0.1, 0.2)
        result = ParetoResult(
            profile_name="test",
            pareto_front=(sol,),
            knee_point=sol,
            n_evaluations=100,
            parameter_names=("engine._X",),
        )
        assert result.validation_dropout_mean is None
        assert result.validation_gpa_mean is None
        assert result.validation_seeds == ()


class TestFindKneePoint:
    def test_empty_front_raises(self):
        with pytest.raises(ValueError, match="at least one"):
            find_knee_point(())

    def test_single_solution(self):
        sol = _sol(0.1, 0.2)
        assert find_knee_point((sol,)) is sol

    @pytest.mark.parametrize("errors", [(float("nan"), 0), (0, float("inf"))])
    def test_non_finite_error_cannot_silently_drop_a_candidate(self, errors):
        with pytest.raises(ValueError, match="finite"):
            find_knee_point((_sol(0.1, 0.2), _sol(*errors)))

    def test_two_solutions_prefer_lower_dropout_error_in_either_order(self):
        s1, s2 = _sol(0.1, 0.5), _sol(0.5, 0.1)
        assert find_knee_point((s1, s2)) is s1
        assert find_knee_point((s2, s1)) is s1

    def test_point_bulging_away_from_ideal_loses_to_endpoints(self):
        a, b, c = _sol(0, 1), _sol(0.9, 0.9), _sol(1, 0)
        assert find_knee_point((a, b, c)) is a

    def test_only_non_dominated_candidate_wins(self):
        a, b, c = _sol(0.001, 0.001), _sol(0.020, 0.050), _sol(0.030, 0.002)
        assert find_knee_point((a, b, c)) is a

    def test_normalized_signed_distance_favors_ideal_side(self):
        # In normalized coordinates (0.125, 0.75) gains less on the ideal
        # side than (0.875, 0.625) loses on the far side.
        knee = _sol(0.125, 3.0)
        front = (_sol(1, 0), _sol(0.875, 2.5), knee, _sol(0, 4))
        assert find_knee_point(front) is knee

    def test_equal_objectives_keep_first_candidate(self):
        a = _sol(0.2, 0.2, params={"x": 1.0})
        b = _sol(0.2, 0.2, params={"x": 2.0})
        assert find_knee_point((a, b)) is a
        assert find_knee_point((b, a, a, _sol(0.2, 0.3))) is b

    def test_three_solutions_finds_elbow(self):
        s1 = _sol(0.0, 1.0)
        s2 = _sol(0.3, 0.3)
        s3 = _sol(1.0, 0.0)
        knee = find_knee_point((s1, s2, s3))
        assert knee.dropout_error == pytest.approx(0.3)
        assert knee.gpa_error == pytest.approx(0.3)

    def test_unsorted_front_still_finds_correct_knee(self):
        s1 = _sol(0.5, 0.3)
        s2 = _sol(0.9, 0.1)
        s3 = _sol(0.1, 0.9)
        knee = find_knee_point((s1, s2, s3))
        assert knee.dropout_error == pytest.approx(0.5)

    def test_collinear_points_returns_first_sorted(self):
        s1 = _sol(0.0, 1.0)
        s2 = _sol(0.5, 0.5)
        s3 = _sol(1.0, 0.0)
        knee = find_knee_point((s1, s2, s3))
        assert knee.dropout_error == pytest.approx(0.0)


class TestComputeHypervolume:
    def test_single_point(self):
        points = np.array([[1.0, 2.0]])
        ref = np.array([3.0, 4.0])
        hv = compute_hypervolume(points, ref)
        assert hv == pytest.approx(4.0)  # (3-1) * (4-2)

    def test_two_points_non_overlapping(self):
        points = np.array([[1.0, 3.0], [2.0, 1.0]])
        ref = np.array([4.0, 4.0])
        hv = compute_hypervolume(points, ref)
        assert hv == pytest.approx(7.0)

    def test_empty_points_returns_zero(self):
        points = np.empty((0, 2))
        ref = np.array([1.0, 1.0])
        assert compute_hypervolume(points, ref) == 0.0

    def test_point_dominated_by_ref_only(self):
        points = np.array([[5.0, 5.0]])
        ref = np.array([3.0, 3.0])
        assert compute_hypervolume(points, ref) == 0.0

    def test_three_points_known_area(self):
        points = np.array([[1.0, 5.0], [3.0, 3.0], [5.0, 1.0]])
        ref = np.array([6.0, 6.0])
        hv = compute_hypervolume(points, ref)
        # Sweep-line: (3-1)*(6-5) + (5-3)*(6-3) + (6-5)*(6-1) = 2+6+5 = 13
        assert hv == pytest.approx(13.0)


class TestCompareKneePoints:
    def test_identical_knee_points_return_zero(self):
        s = _sol(0.1, 0.2, params={"a": 1.0, "b": 2.0})
        dist = compare_knee_points(s, s)
        assert dist == pytest.approx(0.0)

    def test_different_knee_points_return_positive(self):
        s1 = _sol(0.1, 0.2, params={"a": 0.0, "b": 0.0})
        s2 = _sol(0.3, 0.4, params={"a": 1.0, "b": 1.0})
        dist = compare_knee_points(s1, s2)
        assert dist > 0.0

    def test_normalized_distance_is_unit_scale(self):
        s1 = _sol(0.1, 0.2, params={"a": 0.0, "b": 0.0})
        s2 = _sol(0.3, 0.4, params={"a": 1.0, "b": 1.0})
        dist = compare_knee_points(s1, s2)
        assert dist == pytest.approx(1.0)


class TestParetoResultHvHistory:
    def test_hv_history_default_empty(self):
        sol = _sol(0.1, 0.2)
        result = ParetoResult(
            profile_name="test",
            pareto_front=(sol,),
            knee_point=sol,
            n_evaluations=100,
            parameter_names=("engine._X",),
        )
        assert result.hv_history == ()
