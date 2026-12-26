"""Pareto front utilities for multi-objective calibration results."""
from __future__ import annotations

from dataclasses import dataclass
from math import isfinite

import numpy as np


@dataclass(frozen=True)
class ParetoSolution:
    """Single non-dominated solution from NSGA-II.

    Dropout and GPA are the two objectives and have an error against their target.
    Engagement is only a constraint of the search, so it has no error.
    """
    params: dict[str, float]
    dropout_error: float
    gpa_error: float
    achieved_dropout: float
    achieved_gpa: float
    achieved_engagement: float
    training_seeds: tuple[int, ...] = ()
    reevaluation_seeds: tuple[int, ...] = ()
    benchmark_seeds: tuple[int, ...] = ()
    training_seeds_incomplete: bool = False

    @property
    def calibration_seeds(self) -> tuple[int, ...] | None:
        """All seeds used for fitting and selection, or None for incomplete provenance."""
        if self.training_seeds_incomplete or not self.training_seeds:
            return None
        return (*self.training_seeds, *self.reevaluation_seeds)


@dataclass(frozen=True)
class ParetoResult:
    """Full NSGA-II calibration output for one profile."""
    profile_name: str
    pareto_front: tuple[ParetoSolution, ...]
    knee_point: ParetoSolution
    n_evaluations: int
    parameter_names: tuple[str, ...]
    validation_dropout_mean: float | None = None
    validation_dropout_std: float | None = None
    validation_gpa_mean: float | None = None
    validation_gpa_std: float | None = None
    validation_seeds: tuple[int, ...] = ()
    hv_history: tuple[float, ...] = ()
    sobol_zero_interval_parameters: tuple[str, ...] = ()


def find_knee_point(front: tuple[ParetoSolution, ...]) -> ParetoSolution:
    """Return the non-dominated solution farthest toward the ideal corner.

    Ties, including two-point fronts, favor the smaller dropout error.
    For identical errors the first input solution wins.
    """
    return pareto_front_and_knee(front)[1]


def pareto_front_and_knee(
    front: tuple[ParetoSolution, ...],
) -> tuple[tuple[ParetoSolution, ...], ParetoSolution]:
    """Filter dominated candidates before normalizing either objective."""
    if not front:
        raise ValueError("find_knee_point requires at least one solution")
    if any(not isfinite(s.dropout_error) or not isfinite(s.gpa_error) for s in front):
        raise ValueError("Pareto objective errors must be finite")

    # At increasing dropout error only a strictly better GPA error survives.
    # Equal objective pairs do not dominate each other, even for distinct params.
    kept: list[ParetoSolution] = []
    for solution in sorted(front, key=lambda s: (s.dropout_error, s.gpa_error)):
        if kept:
            best = kept[-1]
            if solution.gpa_error > best.gpa_error or (
                solution.gpa_error == best.gpa_error and solution.dropout_error > best.dropout_error
            ):
                continue
        kept.append(solution)

    left, right = kept[0], kept[-1]
    if len(kept) <= 2 or left.dropout_error == right.dropout_error:
        return tuple(kept), left

    # Normalization maps the extremes to (0, 1) and (1, 0). Maximizing signed
    # distance (1 - x - y) / sqrt(2) toward (0, 0) minimizes x + y.
    def normalized_error_sum(solution: ParetoSolution) -> float:
        x = (solution.dropout_error - left.dropout_error) / (right.dropout_error - left.dropout_error)
        y = (solution.gpa_error - right.gpa_error) / (left.gpa_error - right.gpa_error)
        return x + y

    return tuple(kept), min(kept, key=normalized_error_sum)


def compute_hypervolume(
    points: np.ndarray, reference_point: np.ndarray
) -> float:
    """2D hypervolume indicator via sweep-line (Fonseca et al., 2006).

    Computes the area dominated by *points* and bounded by *reference_point*.
    Both objectives are assumed to be minimised.

    Parameters
    ----------
    points : np.ndarray
        (N, 2) array of objective vectors.
    reference_point : np.ndarray
        (2,) reference (upper-bound) vector.

    Returns
    -------
    float
        Dominated hypervolume (area).  Zero when *points* is empty or no
        point strictly dominates the reference on both objectives.
    """
    if points.shape[0] == 0:
        return 0.0

    ref_x, ref_y = reference_point[0], reference_point[1]

    # Keep only points strictly below the reference on both objectives
    mask = (points[:, 0] < ref_x) & (points[:, 1] < ref_y)
    valid = points[mask]
    if valid.shape[0] == 0:
        return 0.0

    # Sort by first objective ascending
    order = np.argsort(valid[:, 0])
    sorted_pts = valid[order]

    volume = 0.0
    best_y = ref_y  # best (lowest) second-objective value seen so far

    for i in range(sorted_pts.shape[0]):
        x_i = sorted_pts[i, 0]
        y_i = sorted_pts[i, 1]
        best_y = min(best_y, y_i)
        x_next = (
            sorted_pts[i + 1, 0]
            if i + 1 < sorted_pts.shape[0]
            else ref_x
        )
        volume += (x_next - x_i) * (ref_y - best_y)

    return float(volume)


def compare_knee_points(
    a: ParetoSolution,
    b: ParetoSolution,
) -> float:
    """Normalized Euclidean distance between two knee-point param vectors.

    Each parameter's difference is divided by the range (max of abs values)
    of the two values. Returns the RMS of these normalized differences.
    If all params are identical, returns 0.0.
    """
    keys = sorted(a.params.keys())
    if not keys:
        return 0.0
    diffs = []
    for k in keys:
        va, vb = a.params[k], b.params[k]
        r = max(abs(va), abs(vb))
        if r == 0:
            diffs.append(0.0)
        else:
            diffs.append(((va - vb) / r) ** 2)
    return float(np.sqrt(sum(diffs) / len(diffs)))
