"""Seed noise, signed ranks and selection in the Sobol screen."""

from dataclasses import replace

import numpy as np
import pytest

from synthed.analysis.sobol_sensitivity import SobolAnalyzer, SobolParameter, SobolResult


_PARAMETERS = (
    SobolParameter("config.employment_rate", 0.0, 1.0, "signal"),
    SobolParameter("config.dropout_base_rate", 0.0, 1.0, "draw selector"),
)


def test_default_screen_separates_random_draws_from_signal(monkeypatch):
    """Changing the second input selects another iid draw with the same expectation."""
    calls = []

    def simulate(self, samples):
        calls.append(self.seed)
        rng = np.random.default_rng(self.seed)
        # The same signal value reuses a pair of draws across its hybrids.
        _, groups = np.unique(samples[:, 0], return_inverse=True)
        draws = rng.uniform(-0.25, 0.25, size=(groups.max() + 1, 2))
        y = 0.25 + samples[:, 0] / 2 + draws[groups, (samples[:, 1] >= 0.5).astype(int)]
        return [dict(dropout_rate=v, mean_engagement=v, mean_gpa=v) for v in y]

    monkeypatch.setattr(SobolAnalyzer, "_run_simulations", simulate)
    result = SobolAnalyzer(_PARAMETERS).run(n_samples=64)[0]
    assert calls == [42, 7, 123]
    assert result.n_simulations == 3 * 64 * 4
    assert result.st_low[1] <= 0 <= result.st_high[1]
    assert result.st_low[0] > 0
    assert result.seeds == (42, 7, 123)
    assert result.estimator == "cross_seed" and not result.contains_seed_noise
    assert all(row[1] > 0 for row in result.st_by_seed)
    assert result.st_mean_of_indices[1] > result.st_seed_mean[1] > result.st[1]
    for index, sim_seed in enumerate(result.seeds):
        single = SobolAnalyzer(_PARAMETERS, seed=sim_seed, sample_seed=42).run(n_samples=64)[0]
        assert result.st_by_seed[index] == single.st
        assert single.contains_seed_noise and single.estimator == "single_seed"
        assert single.st == single.st_seed_mean == single.st_mean_of_indices
    ranked = SobolAnalyzer().rank(result)
    assert ranked[1].interval_includes_zero
    assert not ranked[0].interval_includes_zero
    assert ranked[1].st_by_seed == tuple(row[1] for row in result.st_by_seed)


@pytest.mark.parametrize("seeds", [(), (7, 7), (True, 7), (-1,), {0, 1}, (1.0, 2)])
def test_invalid_seed_lists_are_rejected(seeds):
    with pytest.raises(ValueError, match="seeds"):
        SobolAnalyzer(seeds=seeds)


def test_explicit_seed_modes_are_exclusive():
    with pytest.raises(ValueError, match="seed"):
        SobolAnalyzer(seed=0, seeds=(42, 7))


def test_custom_seeds_reuse_one_external_design_in_order(monkeypatch):
    analyzer = SobolAnalyzer(_PARAMETERS, seeds=[0, 123])
    samples = analyzer.generate_samples(64)
    calls = []

    def simulate(self, matrix):
        assert matrix is samples
        calls.append(self.seed)
        return [dict(dropout_rate=x, mean_engagement=x, mean_gpa=x) for x in samples[:, 0]]

    monkeypatch.setattr(SobolAnalyzer, "_run_simulations", simulate)
    results = analyzer.run(sample_matrix=samples)
    assert calls == [0, 123]
    assert analyzer.seed == analyzer.sample_seed == 0
    for result in results:
        assert result.sample_seed is None
        assert result.seed == 0 and result.seeds == (0, 123)
        assert result.st[1] == 0
        assert result.st_low[1] == result.st_high[1] == 0
        assert analyzer.rank(result)[1].interval_includes_zero


def test_rank_uses_signed_unrounded_estimates():
    result = SobolResult(
        "dropout_rate", ("first", "second", "negative"), (0.0, 0.0, -0.02),
        (0.0,) * 3, (0.00179804, 0.00184203, -0.013), (0.0,) * 3, 64,
    )
    ranked = SobolAnalyzer().rank(result)
    assert [r.parameter for r in ranked] == ["second", "first", "negative"]
    assert [r.st for r in ranked] == [0.00184203, 0.00179804, -0.013]


@pytest.mark.parametrize("options, expected", [
    ({}, (42, 7, 123)), ({"sobol_seeds": (0, 7)}, (0, 7)), ({"sobol_seeds": (123,)}, (123,)),
])
def test_automatic_screen_is_independent_of_optimizer_seed(monkeypatch, options, expected):
    from synthed.analysis.nsga2_calibrator import NSGAIICalibrator

    def record_design(self):
        assert self.seeds == expected
        assert self.sample_seed == expected[0]
        raise RuntimeError("stop before search")

    monkeypatch.setattr(SobolAnalyzer, "run", record_design)
    with pytest.raises(RuntimeError, match="stop before search"):
        NSGAIICalibrator(seed=2024).run("default", **options)


@pytest.mark.parametrize("partial", [
    {"st_low": (np.nan, 0.01)}, {"st_high": (0.2,)}, {"st_by_seed": ((0.1,),)},
    {"st_low": (0.1, 0.2), "st_high": (0.0, 0.3)}, {"st_seed_mean": (np.inf, 0.1)},
])
def test_incomplete_or_nonfinite_diagnostics_are_not_ranked(partial):
    legacy = SobolResult("dropout_rate", ("a", "b"), (0.1, 0.2), (0.0,) * 2,
                         (0.1, 0.2), (0.0,) * 2, 64)
    with pytest.raises(ValueError, match="dropout_rate"):
        SobolAnalyzer().rank(replace(legacy, **partial))


def test_precomputed_ranking_and_screen_seeds_are_mutually_exclusive():
    from synthed.analysis.nsga2_calibrator import NSGAIICalibrator

    with pytest.raises(ValueError, match="sobol_rankings or sobol_seeds"):
        NSGAIICalibrator().run("default", sobol_rankings=[], sobol_seeds=(0, 7))


def test_direct_search_reports_selected_uncertain_parameters(monkeypatch):
    from synthed.analysis import nsga2_calibrator as nsga

    def simulate(**kwargs):
        return dict(dropout_rate=0.30, mean_engagement=0.40, mean_gpa=2.5,
                    course_pass_rate=0.4, course_distinction_rate=0.1, course_fail_rate=0.2)

    monkeypatch.setattr(nsga, "run_simulation_with_overrides", simulate)
    estimates = SobolResult(
        "dropout_rate", ("config.employment_rate", "grading.grade_floor", "baulke._RECOVERY_1_TO_0"),
        (0.0,) * 3, (0.0,) * 3, (0.1, 0.01, 0.0), (0.1,) * 3, 64,
    )
    rankings = SobolAnalyzer().rank(estimates)
    result = nsga.NSGAIICalibrator().run("default", pop_size=2, n_trials=2, sobol_rankings=rankings, sobol_top_n=1)
    assert result.parameter_names == ("grading.grade_floor",)
    assert result.sobol_zero_interval_parameters == ("grading.grade_floor",)


@pytest.mark.parametrize("seed", [None, False, 1.5, -1, 2**32])
def test_invalid_optimizer_seed_stops_before_automatic_screen(monkeypatch, seed):
    from synthed.analysis.nsga2_calibrator import NSGAIICalibrator

    monkeypatch.setattr(SobolAnalyzer, "run", lambda self: pytest.fail("screen started"))
    with pytest.raises(ValueError, match="seed"):
        NSGAIICalibrator(seed=seed).run("default")
