"""Sobol rows in the fixed context used by the NSGA-II search."""

from dataclasses import replace
import json

import numpy as np
import pytest

import run_calibration
from synthed.analysis._sim_runner import run_simulation_with_overrides
from synthed.analysis.nsga2_calibrator import NSGAIICalibrator
from synthed.analysis.sobol_sensitivity import (
    SOBOL_PARAMETER_SPACE, SobolAnalyzer, optimizer_screen_parameters,
)
from synthed.benchmarks.profiles import PROFILES
from synthed.simulation.grading import GradingConfig


_SAMPLE = tuple(p for p in SOBOL_PARAMETER_SPACE if p.name in {
    "engine._TD_EFFECT_FACTOR", "grading.grade_floor",
})


@pytest.mark.parametrize("seed", [42, 7, 123])
def test_screen_rows_match_the_search_runner(seed):
    analyzer = SobolAnalyzer(parameters=_SAMPLE, n_students=30, seed=seed, optimizer_profile="default")
    samples = np.array([[p.lower for p in _SAMPLE], [p.upper for p in _SAMPLE]])
    profile = PROFILES["default"]
    fixed = NSGAIICalibrator()._build_fixed_overrides(profile)
    expected = [
        run_simulation_with_overrides(
            {**fixed, **{p.name: x for p, x in zip(_SAMPLE, row, strict=True)}},
            30, seed, profile.persona_config, calibration_mode=True,
        )
        for row in samples
    ]
    assert analyzer._run_simulations(samples) == expected


def test_local_descriptions_do_not_change_the_optimizer_domain():
    labeled = replace(_SAMPLE[0], description="Distance coefficient in this experiment")
    assert optimizer_screen_parameters((labeled,)) == (labeled,)
    assert SobolAnalyzer(parameters=(labeled,), optimizer_profile="default").parameters == (labeled,)


def test_only_searchable_coordinates_vary_and_no_explicit_input_disappears():
    assert SobolAnalyzer().parameters == SOBOL_PARAMETER_SPACE
    assert len(SOBOL_PARAMETER_SPACE) == 66
    eligible = optimizer_screen_parameters()
    assert len(eligible) == 53
    assert eligible == tuple(p for p in SOBOL_PARAMETER_SPACE if not p.name.startswith(("config.", "inst.")))
    assert SobolAnalyzer(optimizer_profile="default").parameters == eligible
    for name in ("config.employment_rate", "inst.support_services_quality"):
        fixed = next(p for p in SOBOL_PARAMETER_SPACE if p.name == name)
        with pytest.raises(ValueError, match=name):
            SobolAnalyzer(parameters=(*_SAMPLE, fixed), optimizer_profile="default")
    with pytest.raises(ValueError, match="built-in"):
        SobolAnalyzer(parameters=(replace(_SAMPLE[0], lower=0.001),), optimizer_profile="default")
    with pytest.raises(ValueError, match="must not be empty"):
        SobolAnalyzer(parameters=(), optimizer_profile="default")
    with pytest.raises(ValueError, match="Unknown optimizer profile"):
        SobolAnalyzer(optimizer_profile="missing")


@pytest.mark.parametrize("outside", [0.001, 0.16])
def test_optimizer_checks_supplied_rows_before_any_simulation(monkeypatch, outside):
    matrix = np.array([[0.01, 0.30], [0.06, 0.55], [0.02, 0.45], [outside, 0.50]])
    analyzer = SobolAnalyzer(parameters=_SAMPLE, optimizer_profile="default")
    monkeypatch.setattr(SobolAnalyzer, "_run_simulations", lambda *_: pytest.fail("simulation started"))
    with pytest.raises(ValueError, match=r"row 3: engine\._TD_EFFECT_FACTOR.*0\.01.*0\.06"):
        analyzer.run(sample_matrix=matrix)
    SobolAnalyzer(parameters=_SAMPLE)._validate_sample_matrix(matrix)


def test_actual_pipeline_keeps_unsampled_optimizer_settings(monkeypatch):
    from synthed.pipeline import SynthEdPipeline

    profile = PROFILES["default"]
    assert profile.grading_config.midterm_weight != GradingConfig().midterm_weight
    captured = []
    run = SynthEdPipeline.run

    def observe(pipeline, *args, **kwargs):
        captured.append(pipeline.config)
        return run(pipeline, *args, **kwargs)

    monkeypatch.setattr(SynthEdPipeline, "run", observe)
    analyzer = SobolAnalyzer(parameters=_SAMPLE, n_students=12, seed=0, optimizer_profile="default")
    analyzer._run_simulations(np.array([[p.lower for p in _SAMPLE]]))
    [config] = captured
    assert config.persona_config == profile.persona_config
    assert config.institutional_config == profile.institutional_config
    assert config.grading_config == replace(GradingConfig(), grade_floor=0.30)
    assert config.seed == 0


def test_parallel_rows_and_isolated_retry_retain_profile_and_order(monkeypatch):
    serial = SobolAnalyzer(parameters=_SAMPLE, n_students=15, seed=7, optimizer_profile="default")
    parallel = SobolAnalyzer(parameters=_SAMPLE, n_students=15, seed=7, n_workers=2, optimizer_profile="default")
    samples = np.array([[p.upper for p in _SAMPLE], [p.lower for p in _SAMPLE]])
    expected = serial._run_simulations(samples)
    assert expected[0] != expected[1]
    collect = parallel._collect_outputs

    def lose_first_result(futures, n_total):
        results = collect(futures, n_total)
        assert results == expected
        results[0] = None
        return results

    monkeypatch.setattr(parallel, "_collect_outputs", lose_first_result)
    assert parallel._run_simulations(samples) == expected


@pytest.mark.parametrize("quick, budget", [(True, 10), (False, 20)])
def test_cli_records_screen_and_preserves_selection_budget(monkeypatch, tmp_path, quick, budget):
    def simulate(analyzer, samples):
        assert analyzer.optimizer_profile == "default"
        assert samples.shape == ((128 if quick else 512) * 55, 53)
        return [dict(dropout_rate=x, mean_gpa=x, mean_engagement=x) for x in samples[:, 0]]

    def calibrate(cal, name, rankings, pop_size, n_trials, top_n, **kwargs):
        assert top_n == budget
        return {"profile": name, "knee_point": {}}

    monkeypatch.setattr(SobolAnalyzer, "_run_simulations", simulate)
    monkeypatch.setattr(run_calibration, "OUTPUT_DIR", tmp_path)
    monkeypatch.setattr(run_calibration, "calibrate_profile", calibrate)
    monkeypatch.setattr(run_calibration, "_knee_solution", lambda knee: None)
    monkeypatch.setattr(run_calibration, "compare_knee_points", lambda a, b: 0.0)
    argv = ["run_calibration.py", "--screen-at-optimizer-profile", "--profile", "default", "--seed", "42"]
    monkeypatch.setattr("sys.argv", argv + (["--quick"] if quick else []))
    run_calibration.main()
    records = json.loads((tmp_path / "nsga2_all_profiles.json").read_text())
    for record in records:
        screen = record["sobol"]
        assert screen["optimizer_profile"] == "default"
        assert len(screen["dropout_ranking"]) == 53
        selected = {r["parameter"] for r in screen["dropout_ranking"] if r["selected"]}
        assert len(selected) == budget
        assert run_calibration.GPA_FORCE_INCLUDE <= selected
