"""
Sensitivity analysis for SynthEd simulation parameters.

One-at-a-time (OAT) sweeps retain the first seed's grid of PersonaConfig
values. Parameter rankings use paired endpoint runs across simulation seeds.
"""

from __future__ import annotations

import logging
import shutil
import tempfile
import warnings
from collections.abc import Iterable
from dataclasses import dataclass, replace
from math import sqrt
from numbers import Integral
from statistics import fmean, stdev
from typing import Any

import numpy as np
from scipy.stats import t

from ._seeds import checked_seeds
from ..agents.persona import PersonaConfig
from ..agents.population_moments import SELF_MEAN_RANGE, STRESS_MEAN_RANGE
from ..pipeline import SynthEdPipeline
from ..pipeline_config import PipelineConfig
from ..utils.validation import is_finite_number

logger = logging.getLogger(__name__)

DEFAULT_SEEDS = (42, 7, 123, 456, 789)


@dataclass(frozen=True, init=False)
class SensitivityResult:
    """Result of a single parameter perturbation."""
    parameter: str
    base_value: float
    perturbed_value: float
    base_dropout_rate: float
    perturbed_dropout_rate: float
    delta: float
    point_slope: float

    def __init__(
        self, parameter: str, base_value: float, perturbed_value: float,
        base_dropout_rate: float, perturbed_dropout_rate: float, delta: float,
        normalized_sensitivity: float | None = None, *, point_slope: float | None = None,
    ):
        # Keep the original positional and keyword constructor. Inspection,
        # equality and sorting can then use the stored value without warnings.
        # replace(point, normalized_sensitivity=...) also passes the stored
        # point_slope. The explicit legacy value must win in that case.
        if normalized_sensitivity is not None:
            point_slope = normalized_sensitivity
        if point_slope is None:
            raise TypeError("A point_slope is required")
        object.__setattr__(self, "parameter", parameter)
        object.__setattr__(self, "base_value", base_value)
        object.__setattr__(self, "perturbed_value", perturbed_value)
        object.__setattr__(self, "base_dropout_rate", base_dropout_rate)
        object.__setattr__(self, "perturbed_dropout_rate", perturbed_dropout_rate)
        object.__setattr__(self, "delta", delta)
        object.__setattr__(self, "point_slope", point_slope)

    @property
    def normalized_sensitivity(self) -> float:
        """Absolute slope from the baseline to this grid point."""
        warnings.warn(
            "normalized_sensitivity is a single grid point's absolute slope. "
            "Use the sweep's .rankings for parameter comparisons.",
            DeprecationWarning, stacklevel=2,
        )
        return self.point_slope


@dataclass(frozen=True)
class SensitivityRanking:
    """High minus low dropout changes and signed slopes, in seed order."""

    parameter: str
    lower: float
    upper: float
    seeds: tuple[int, ...]
    dropout_changes: tuple[float, ...]
    mean_dropout_change: float
    slopes: tuple[float, ...]
    mean_slope: float
    slope_sd: float | None
    ci95: tuple[float, float] | None
    status: str
    rank_min: int | None = None
    rank_max: int | None = None

    @property
    def rank(self) -> int | None:
        """A unique rank exists only for a singleton rank range."""
        return self.rank_min if self.rank_min == self.rank_max else None


class SweepResult(list[SensitivityResult]):
    """The grid and tornado data use grid_seed only. Rankings use all seeds.

    Slicing, sorted() and list() return plain lists without the rankings.
    """

    def __init__(
        self, points: list[SensitivityResult], seeds: tuple[int, ...], rankings: tuple[SensitivityRanking, ...],
    ):
        super().__init__(points)
        self.grid_seed = seeds[0]
        self.seeds = seeds
        self.rankings = rankings


def _summarize(
    parameter: str, lower: float, upper: float, seeds: tuple[int, ...], changes: tuple[float, ...],
) -> SensitivityRanking:
    slopes = tuple(change / (upper - lower) for change in changes)
    mean = fmean(slopes)
    count = len(slopes)
    sd = stdev(slopes) if count > 1 else None
    ci = None
    status = "not_assessed"
    if sd is not None:
        # Two-sided 95% Student interval over independent seed-level slopes.
        half_width = float(t.ppf(0.975, df=count - 1)) * sd / sqrt(count)
        ci = (mean - half_width, mean + half_width)
        if count >= 3:
            status = "indistinguishable_from_noise" if ci[0] <= 0 <= ci[1] else "ranked"
    return SensitivityRanking(
        parameter, lower, upper, seeds, changes, fmean(changes), slopes, mean, sd, ci, status,
    )


def _rank(rows: list[SensitivityRanking]) -> tuple[SensitivityRanking, ...]:
    """Only disjoint absolute intervals determine a strict ordering."""
    intervals = {
        row.parameter: sorted(map(abs, row.ci95))
        for row in rows if row.status == "ranked" and row.ci95 is not None
    }
    ranked = []
    for row in rows:
        if row.parameter in intervals:
            low, high = intervals[row.parameter]
            stronger = sum(other_low > high for other_low, _ in intervals.values())
            weaker = sum(other_high < low for _, other_high in intervals.values())
            ranked.append(replace(row, rank_min=1 + stronger, rank_max=len(intervals) - weaker))
    ranked.sort(key=lambda row: abs(row.mean_slope), reverse=True)
    ranked.extend(row for row in rows if row.status != "ranked")
    return tuple(ranked)


# Sweepable PersonaConfig parameters and their low and high settings.
SWEEPABLE_PARAMS: dict[str, tuple[float, float]] = {
    "employment_rate": (0.3, 0.95),
    "financial_stress_mean": STRESS_MEAN_RANGE,
    "self_regulation_mean": SELF_MEAN_RANGE,
    "digital_literacy_mean": (0.3, 0.8),
    "dropout_base_rate": (0.4, 0.9),
    "has_family_rate": (0.2, 0.7),
}


class SensitivityAnalyzer:
    """One-at-a-time (OAT) sensitivity analysis for SynthEd parameters."""

    def __init__(
        self,
        n_students: int = 200,
        seed: int | None = None,
        base_config: PersonaConfig | None = None,
        *,
        seeds: Iterable[int] | None = None,
    ):
        if seed is not None and seeds is not None:
            raise ValueError("Provide either seed or seeds")
        if seeds is None:
            seeds = DEFAULT_SEEDS if seed is None else (seed,)
        self.n_students = n_students
        self._seeds = checked_seeds(seeds, "seeds")
        self.base_config = base_config or PersonaConfig()

    @property
    def seeds(self) -> tuple[int, ...]:
        return self._seeds

    @property
    def seed(self) -> int:
        """The first grid seed. Explicitly assigning it requests a single seed."""
        return self.seeds[0]

    @seed.setter
    def seed(self, value: int) -> None:
        self._seeds = checked_seeds((value,), "seed")

    def run_oat_sweep(
        self,
        n_steps: int = 5,
        params: dict[str, tuple[float, float]] | None = None,
    ) -> SweepResult:
        """
        Run one-at-a-time sweep across all sweepable parameters.

        The list retains the first seed's points in their original order by
        absolute slope from baseline. Tornado ranges also use only that grid.
        Further seeds run just the endpoints for the per-parameter ``.rankings``.
        Slicing, sorted() and list() discard the rankings.
        """
        if not isinstance(n_steps, Integral) or isinstance(n_steps, np.timedelta64) or n_steps < 2:
            raise ValueError("n_steps must be an integer of at least two")
        n_steps = int(n_steps)
        if params is None:
            params = SWEEPABLE_PARAMS
            if self.base_config.parameter_semantics == "legacy":
                params = {**params, "self_regulation_mean": (0.20, 0.70), "financial_stress_mean": (0.20, 0.80)}
        if not params:
            raise ValueError("params must contain at least one parameter")
        grids = {}
        for name, (lo, hi) in params.items():
            if (any(isinstance(v, np.timedelta64) or not is_finite_number(v) for v in (lo, hi))
                    or lo >= hi):
                raise ValueError(f"{name} needs finite, strictly increasing bounds")
            # Retain the legacy grid arithmetic, including its last-bit rounding.
            step_size = (hi - lo) / (n_steps - 1)
            grids[name] = tuple(lo + i * step_size for i in range(n_steps))
            if grids[name][0] == grids[name][-1]:
                raise ValueError(f"{name} needs distinct endpoints")
            # Catch incompatible mean/SD pairs before paying for the baseline.
            for value in grids[name]:
                self._perturb(name, value)
        results: list[SensitivityResult] = []
        changes: dict[str, list[float]] = {name: [] for name in params}

        # Run baseline
        base_dropout = self._run_single(self.base_config)
        logger.info("Baseline dropout rate: %.1f%%", base_dropout * 100)

        for param_name, values in grids.items():
            base_val = getattr(self.base_config, param_name)
            rates = []

            for perturbed_val in values:
                config = self._perturb(param_name, perturbed_val)
                perturbed_dropout = self._run_single(config)
                rates.append(perturbed_dropout)

                delta = perturbed_dropout - base_dropout
                input_delta = perturbed_val - base_val
                norm_sens = abs(delta / input_delta) if input_delta != 0 else 0.0

                results.append(SensitivityResult(
                    parameter=param_name,
                    base_value=base_val,
                    perturbed_value=round(perturbed_val, 3),
                    base_dropout_rate=round(base_dropout, 4),
                    perturbed_dropout_rate=round(perturbed_dropout, 4),
                    delta=round(delta, 4),
                    point_slope=round(norm_sens, 4),
                ))

            changes[param_name].append(rates[-1] - rates[0])

        for seed in self.seeds[1:]:
            for name, values in grids.items():
                low = self._run_single(self._perturb(name, values[0]), seed=seed)
                high = self._run_single(self._perturb(name, values[-1]), seed=seed)
                changes[name].append(high - low)

        summaries = [
            _summarize(name, values[0], values[-1], self.seeds, tuple(changes[name]))
            for name, values in grids.items()
        ]
        results.sort(key=lambda r: r.point_slope, reverse=True)
        return SweepResult(results, self.seeds, _rank(summaries))

    def tornado_chart_data(
        self,
        results: list[SensitivityResult],
    ) -> dict[str, dict[str, float]]:
        """
        Compute tornado chart data: for each parameter, the min and max
        dropout rate observed across all perturbation levels.
        """
        param_ranges: dict[str, dict[str, float]] = {}
        for r in results:
            if r.parameter not in param_ranges:
                param_ranges[r.parameter] = {
                    "min_dropout": r.perturbed_dropout_rate,
                    "max_dropout": r.perturbed_dropout_rate,
                    "base_dropout": r.base_dropout_rate,
                }
            else:
                entry = param_ranges[r.parameter]
                entry["min_dropout"] = min(entry["min_dropout"], r.perturbed_dropout_rate)
                entry["max_dropout"] = max(entry["max_dropout"], r.perturbed_dropout_rate)

        return param_ranges

    def _perturb(self, param_name: str, value: float) -> PersonaConfig:
        """Create a new PersonaConfig with one parameter changed."""
        overrides: dict[str, Any] = {param_name: value}
        return replace(self.base_config, **overrides)

    def _run_single(self, config: PersonaConfig, *, seed: int | None = None) -> float:
        """Run a single pipeline and return dropout rate."""
        tmp_dir = tempfile.mkdtemp(prefix="synthed_sens_")
        try:
            pipeline = SynthEdPipeline(config=PipelineConfig(
                persona_config=config, output_dir=tmp_dir, seed=self.seed if seed is None else seed,
            ))
            report = pipeline.run(n_students=self.n_students)
            return report["simulation_summary"]["dropout_rate"]
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)
