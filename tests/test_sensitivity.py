"""Tests for sensitivity analysis module."""

from __future__ import annotations

import warnings
from dataclasses import asdict, replace
from math import sqrt

import numpy as np
import pytest

from synthed.agents.persona import PersonaConfig
from synthed.analysis.sensitivity import SWEEPABLE_PARAMS, SensitivityAnalyzer, SensitivityResult
from synthed.pipeline import SynthEdPipeline


def test_default_sweep_observes_both_endpoints_at_multiple_seeds(monkeypatch):
    observations = {}

    def collect(pipeline, n_students):
        config = pipeline.config
        observations.setdefault(config.seed, set()).add(config.persona_config.employment_rate)
        return {"simulation_summary": {"dropout_rate": 0.25}}

    monkeypatch.setattr(SynthEdPipeline, "run", collect)
    SensitivityAnalyzer().run_oat_sweep(n_steps=2, params={"employment_rate": (0.25, 0.75)})
    assert len(observations) >= 3
    assert all({0.25, 0.75} <= values for values in observations.values())


def test_legacy_grid_sensitivity_warns_and_preserves_value():
    with warnings.catch_warnings():
        warnings.simplefilter("error", DeprecationWarning)
        point = SensitivityResult("employment_rate", 0.5, 0.75, 0.2, 0.3, 0.1, normalized_sensitivity=0.4)
        assert point == SensitivityResult("employment_rate", 0.5, 0.75, 0.2, 0.3, 0.1, 0.4)
        assert point == SensitivityResult(**asdict(point)) == replace(point)
        assert replace(point, point_slope=0.0).point_slope == 0.0
        assert replace(point, normalized_sensitivity=0.5).point_slope == 0.5
        assert "employment_rate" in repr(point)
    with pytest.warns(DeprecationWarning, match=r"normalized_sensitivity.*\.rankings"):
        assert point.normalized_sensitivity == 0.4


def test_default_sweep_runs_only_the_endpoints_again(monkeypatch):
    calls = []

    def collect(pipeline, n_students):
        calls.append((pipeline.config.seed, pipeline.config.persona_config))
        return {"simulation_summary": {"dropout_rate": 0.4}}

    monkeypatch.setattr(SynthEdPipeline, "run", collect)
    sweep = SensitivityAnalyzer().run_oat_sweep()
    assert len(calls) == 79
    assert {seed for seed, _ in calls[:31]} == {42}
    assert [seed for seed, _ in calls[31:]] == [seed for seed in (7, 123, 456, 789) for _ in range(12)]
    for seed in (7, 123, 456, 789):
        replicas = [config for key, config in calls if key == seed]
        for name, (low, high) in SWEEPABLE_PARAMS.items():
            values = [getattr(config, name) for config in replicas]
            assert values.count(low) == values.count(high) == 1
    assert len(sweep) == 30
    assert len(sweep.rankings) == len(SWEEPABLE_PARAMS)
    assert sweep.grid_seed == 42
    assert sweep.seeds == (42, 7, 123, 456, 789)


def test_legacy_grid_order_and_tornado_use_first_seed_only(monkeypatch):
    def simulate(pipeline, n_students):
        config = pipeline.config
        value = config.persona_config.employment_rate
        if config.seed == 7:
            dropout = {0.625: 0.5, 0.25: 0.375, 0.5: 0.75, 0.75: 0.625}[value]
        else:
            dropout = {0.25: 0.0, 0.75: 1.0}[value]
        return {"simulation_summary": {"dropout_rate": dropout}}

    monkeypatch.setattr(SynthEdPipeline, "run", simulate)
    config = PersonaConfig(employment_rate=0.625)
    analyzer = SensitivityAnalyzer(base_config=config, seeds=(7, 0, 123))
    params = {"employment_rate": (0.25, 0.75)}
    with warnings.catch_warnings():
        warnings.simplefilter("error", DeprecationWarning)
        sweep = analyzer.run_oat_sweep(n_steps=3, params=params)
        assert isinstance(sweep, list)
        assert sweep.grid_seed == 7
        assert list(sweep) == [
            SensitivityResult("employment_rate", 0.625, 0.5, 0.5, 0.75, 0.25, 2.0),
            SensitivityResult("employment_rate", 0.625, 0.75, 0.5, 0.625, 0.125, 1.0),
            SensitivityResult("employment_rate", 0.625, 0.25, 0.5, 0.375, -0.125, 0.3333),
        ]
        assert sweep[0].perturbed_value == 0.5
        assert "employment_rate" in str(sweep)
        assert analyzer.tornado_chart_data(sweep)["employment_rate"] == {
            "min_dropout": 0.375, "max_dropout": 0.75, "base_dropout": 0.5,
        }
        assert sweep.rankings == analyzer.run_oat_sweep(n_steps=2, params=params).rankings
        assert sweep.rankings[0].slopes == (0.5, 2.0, 2.0)
        for copy in (list(sweep), sweep[:], sorted(sweep, key=lambda x: x.delta)):
            assert not hasattr(copy, "rankings")


def test_extra_seeds_repeat_the_exact_first_grid_endpoints(monkeypatch):
    observations = {}

    def collect(pipeline, n_students):
        config = pipeline.config
        observations.setdefault(config.seed, []).append(config.persona_config.employment_rate)
        return {"simulation_summary": {"dropout_rate": 0.25}}

    monkeypatch.setattr(SynthEdPipeline, "run", collect)
    SensitivityAnalyzer(seeds=(7, 0)).run_oat_sweep(n_steps=4, params={"employment_rate": (0.1, 0.3)})
    # Original grid arithmetic reaches the next representable float above 0.3.
    assert observations[7][-1] == 0.30000000000000004
    assert observations[0] == [observations[7][1], observations[7][-1]]


def _sweep_with_endpoints(monkeypatch, seeds, high_dropouts):
    """At the lower endpoint, dropout is always 0.5."""
    def simulate(pipeline, n_students):
        config = pipeline.config
        for name, values in high_dropouts.items():
            if getattr(config.persona_config, name) == 0.75:
                return {"simulation_summary": {"dropout_rate": values[seeds.index(config.seed)]}}
        return {"simulation_summary": {"dropout_rate": 0.5}}

    monkeypatch.setattr(SynthEdPipeline, "run", simulate)
    analyzer = SensitivityAnalyzer(seeds=seeds)
    return analyzer.run_oat_sweep(n_steps=2, params={k: (0.25, 0.75) for k in high_dropouts})


def test_signed_seed_effects_and_student_interval(monkeypatch):
    sweep = _sweep_with_endpoints(monkeypatch, (0, 7, 123), {"employment_rate": (0.375, 0.5, 0.75)})
    row, = sweep.rankings
    assert row.seeds == (0, 7, 123)
    assert row.dropout_changes == (-0.125, 0.0, 0.25)
    assert row.mean_dropout_change == pytest.approx(1 / 24)
    assert row.slopes == (-0.25, 0.0, 0.5)
    assert row.mean_slope == pytest.approx(1 / 12)
    assert row.slope_sd == pytest.approx(sqrt(7 / 48))
    # For two degrees of freedom, 2 F(t) - 1 = t / sqrt(2 + t**2).
    critical = sqrt(2 * 0.95**2 / (1 - 0.95**2))
    width = critical * sqrt(7 / 144)
    assert row.ci95 == pytest.approx((1 / 12 - width, 1 / 12 + width))
    assert row.status == "indistinguishable_from_noise"
    assert row.rank is row.rank_min is row.rank_max is None


@pytest.mark.parametrize("seeds", [(0,), (7, 0)])
def test_fewer_than_three_seeds_cannot_rank(monkeypatch, seeds):
    row, = _sweep_with_endpoints(monkeypatch, seeds, {"employment_rate": (0.75, 0.75)}).rankings
    assert row.mean_slope == 0.5
    assert row.status == "not_assessed"
    assert row.rank is row.rank_min is row.rank_max is None
    if len(seeds) == 1:
        assert row.slope_sd is row.ci95 is None
    else:
        assert row.slope_sd == 0.0
        assert row.ci95 == (0.5, 0.5)


def test_zero_spread_and_touching_absolute_intervals(monkeypatch):
    rows = _sweep_with_endpoints(monkeypatch, (42, 7, 123), {
        "employment_rate": (0.5,) * 3,
        "digital_literacy_mean": (0.75,) * 3,
        "financial_stress_mean": (1.0,) * 3,
        "self_regulation_mean": (0.25,) * 3,
        "has_family_rate": (0.625,) * 3,
    }).rankings
    assert [row.mean_slope for row in rows] == [1.0, 0.5, -0.5, 0.25, 0.0]
    assert [row.rank for row in rows] == [1, None, None, 4, None]
    assert [(row.rank_min, row.rank_max) for row in rows[1:3]] == [(2, 3), (2, 3)]
    for row in rows:
        assert row.slope_sd == 0.0
        assert row.ci95 == (row.mean_slope, row.mean_slope)
    assert rows[-1].status == "indistinguishable_from_noise"
    assert rows[-1].rank_min is rows[-1].rank_max is None


def test_unequal_overlapping_effects_have_no_unique_rank(monkeypatch):
    rows = _sweep_with_endpoints(monkeypatch, (42, 7, 123), {
        "employment_rate": (0.75,) * 3,
        "digital_literacy_mean": (0.25, 0.1875, 0.125),
    }).rankings
    assert [row.mean_slope for row in rows] == [-0.625, 0.5]
    assert all((r.rank_min, r.rank_max, r.rank) == (1, 2, None) for r in rows)


@pytest.mark.parametrize("seeds", [(), (42, 42), (True,), (-1,), (3.5,), ("0",), (np.timedelta64(1, "D"),)])
def test_invalid_seed_collections_are_rejected(seeds):
    with pytest.raises(ValueError, match="seeds"):
        SensitivityAnalyzer(seeds=seeds)


def test_explicit_seed_is_a_single_run_and_cannot_be_combined_with_seeds():
    assert SensitivityAnalyzer(200, 0).seeds == (0,)
    assert SensitivityAnalyzer(seeds=[np.int64(7), 0]).seeds == (7, 0)
    with pytest.raises(ValueError, match="seed"):
        SensitivityAnalyzer(seed=0, seeds=(42, 7, 123))


def test_reassigning_the_legacy_seed_keeps_the_report_consistent():
    analyzer = SensitivityAnalyzer(seed=7)
    analyzer.seed = 0
    assert analyzer.seeds == (0,)


@pytest.mark.parametrize("steps", [1, 0, -1, 2.5])
def test_two_or_more_grid_points_required(steps):
    with pytest.raises(ValueError, match="n_steps"):
        SensitivityAnalyzer().run_oat_sweep(n_steps=steps)


@pytest.mark.parametrize("bounds", [(0.2, 0.2), (0.8, 0.2), (float("nan"), 0.8)])
def test_slope_needs_finite_increasing_bounds(bounds):
    with pytest.raises(ValueError, match="employment_rate"):
        SensitivityAnalyzer().run_oat_sweep(params={"employment_rate": bounds})


@pytest.mark.slow
def test_stress_and_self_regulation_share_the_top_two_ranks():
    names = ("financial_stress_mean", "self_regulation_mean", "has_family_rate")
    analyzer = SensitivityAnalyzer(seeds=(42, 7, 123))
    rows = analyzer.run_oat_sweep(n_steps=2, params={k: SWEEPABLE_PARAMS[k] for k in names}).rankings
    # The magnitude intervals overlap, so neither leading parameter has a unique rank.
    assert {r.parameter for r in rows[:2]} == {"financial_stress_mean", "self_regulation_mean"}
    assert rows[-1].parameter == "has_family_rate"
    # The family-rate interval crosses zero and cannot support a rank.
    assert [(r.rank_min, r.rank_max) for r in rows] == [(1, 2), (1, 2), (None, None)]
    assert rows[-1].status == "indistinguishable_from_noise"
    assert rows[-1].rank is None
    assert rows[-1].ci95 is not None and rows[-1].ci95[0] < 0 < rows[-1].ci95[1]
    slopes = {row.parameter: row.slopes for row in rows}
    for i, seed in enumerate(analyzer.seeds):
        stress = slopes["financial_stress_mean"][i]
        regulation = slopes["self_regulation_mean"][i]
        family = slopes["has_family_rate"][i]
        assert stress > 0, seed
        assert regulation < 0, seed
        assert abs(stress) > abs(family), seed
        assert abs(regulation) > abs(family), seed


class TestSensitivityAnalyzer:
    """OAT sensitivity sweep tests with minimal parameters for speed."""

    @pytest.mark.slow
    def test_oat_sweep_returns_results(self, tmp_path):
        """run_oat_sweep with tiny population returns non-empty result list."""
        analyzer = SensitivityAnalyzer(n_students=20, seed=42)
        # Sweep only one parameter with 2 steps for speed
        results = analyzer.run_oat_sweep(
            n_steps=2,
            params={"employment_rate": (0.3, 0.9)},
        )

        assert isinstance(results, list)
        assert len(results) > 0
        assert all(isinstance(r, SensitivityResult) for r in results)

        # Check result field structure
        r = results[0]
        assert hasattr(r, "parameter")
        assert hasattr(r, "base_value")
        assert hasattr(r, "perturbed_value")
        assert hasattr(r, "base_dropout_rate")
        assert hasattr(r, "perturbed_dropout_rate")
        assert hasattr(r, "delta")
        with pytest.warns(DeprecationWarning, match="normalized_sensitivity"):
            assert hasattr(r, "normalized_sensitivity")

    @pytest.mark.slow
    def test_tornado_chart_data(self, tmp_path):
        """tornado_chart_data returns dict with expected keys per parameter."""
        analyzer = SensitivityAnalyzer(n_students=20, seed=42)
        results = analyzer.run_oat_sweep(
            n_steps=2,
            params={"self_regulation_mean": (0.2, 0.7)},
        )

        tornado = analyzer.tornado_chart_data(results)

        assert isinstance(tornado, dict)
        assert "self_regulation_mean" in tornado
        entry = tornado["self_regulation_mean"]
        assert "min_dropout" in entry
        assert "max_dropout" in entry
        assert "base_dropout" in entry
        assert entry["min_dropout"] <= entry["max_dropout"]
