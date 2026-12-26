"""Population target compatibility and feasible screening designs."""

from dataclasses import replace

import numpy as np
import pytest

from synthed.agents.factory import StudentFactory
from synthed.agents.persona import PersonaConfig
from synthed.analysis.auto_bounds import auto_bounds
from synthed.analysis.sensitivity import SWEEPABLE_PARAMS, SensitivityAnalyzer
from synthed.analysis.sobol_sensitivity import SOBOL_PARAMETER_SPACE, SobolAnalyzer, SobolParameter
from synthed.benchmarks.profiles import PROFILES
from synthed.pipeline import SynthEdPipeline
from synthed.pipeline_config import PipelineConfig


def test_screen_and_sweep_endpoints_now_describe_populations():
    bounds = {p.name: (p.lower, p.upper) for p in SOBOL_PARAMETER_SPACE}
    for name, expected in (("self_regulation_mean", (0.35, 0.60)), ("financial_stress_mean", (0.27, 0.81))):
        # Old endpoint populations quoted to the nearest hundredth.
        actual = bounds["config." + name]
        assert tuple(round(x, 2) for x in actual) == expected
        assert SWEEPABLE_PARAMS[name] == actual


def test_combined_unreachable_range_rejected_before_sampling():
    with pytest.raises(ValueError, match="self_regulation"):
        SobolAnalyzer(parameters=(
            SobolParameter("config.self_regulation_mean", 0.20, 0.70, "mean"),
            SobolParameter("config.self_regulation_std", 0.10, 0.40, "SD"),
        ))


def test_unreachable_grid_refused_before_baseline(monkeypatch):
    analyzer = SensitivityAnalyzer()
    monkeypatch.setattr(analyzer, "_run_single", lambda *a, **kw: pytest.fail("simulation started"))
    with pytest.raises(ValueError, match="self_regulation"):
        analyzer.run_oat_sweep(params={"self_regulation_mean": (0.06, 0.60)})


def test_manual_matrix_validated_before_first_row(monkeypatch):
    analyzer = SobolAnalyzer(parameters=(SobolParameter("config.self_regulation_mean", 0.30, 0.60, "mean"),))
    monkeypatch.setattr(SobolAnalyzer, "_run_simulations", lambda *a: pytest.fail("simulation started"))
    with pytest.raises(ValueError, match="row 2.*self_regulation"):
        analyzer.run(sample_matrix=np.array([[0.3], [0.4], [0.06]]))


@pytest.mark.parametrize("seed", [42, 7, 123])
def test_default_and_profile_keep_original_draws_and_derived_fields(seed):
    for current, location in [(PersonaConfig(), 0.42), (PROFILES["default"].persona_config, 0.40)]:
        old = replace(current, parameter_semantics="legacy", self_regulation_mean=location,
                      self_regulation_std=0.20, financial_stress_mean=0.55)
        before = StudentFactory(old, seed=seed).generate_population(1000)
        after = StudentFactory(current, seed=seed).generate_population(1000)
        for a, b in zip(before, after, strict=True):
            assert replace(a, id=b.id) == b


def test_legacy_default_is_still_the_targeting_reference():
    config = PipelineConfig.from_dict({"persona_config": {"parameter_semantics": "legacy"}})
    pipeline = SynthEdPipeline(config=replace(config, target_dropout_range=(0.2, 0.4)))
    assert pipeline._calibration_reference_matches


def test_automatic_ranges_fit_together_even_at_a_large_margin():
    ranges = {p.name: (p.lower, p.upper) for p in auto_bounds(margin=1.0, include_engine=False, include_theories=False)}
    for m in ranges["config.self_regulation_mean"]:
        for s in ranges["config.self_regulation_std"]:
            StudentFactory(PersonaConfig(self_regulation_mean=m, self_regulation_std=s)).generate_population(1)
    for value in ranges["config.financial_stress_mean"]:
        assert 0 < value < 1


def test_changed_age_bounds_are_checked_before_drawing_a_cohort():
    factory = StudentFactory(PersonaConfig(prior_education_distribution={"high_school": 1.0}))
    factory.config.age_range = (16, 16)
    with pytest.raises(ValueError, match="age_range"):
        factory.generate_population(1)


@pytest.mark.parametrize("name,lower", [
    ("parameter_semantics", 0.0),
    ("self_regulation_mean", -1e308),
])
def test_invalid_population_domain_rejected_by_name(name, lower):
    with pytest.raises(ValueError, match=name):
        SobolAnalyzer(parameters=(SobolParameter("config." + name, lower, 0.50, "invalid"),))


def test_legacy_sweep_preserves_input_units(monkeypatch):
    old = PipelineConfig.from_dict({"persona_config": {"parameter_semantics": "legacy"}})
    analyzer = SensitivityAnalyzer(seed=42, base_config=old.persona_config)
    monkeypatch.setattr(analyzer, "_run_single", lambda *a, **kw: 0.0)
    rows = analyzer.run_oat_sweep(n_steps=2).rankings
    limits = {r.parameter: (r.lower, r.upper) for r in rows}
    assert limits["self_regulation_mean"] == (0.20, 0.70)
    assert limits["financial_stress_mean"] == (0.20, 0.80)


def test_bounds_from_legacy_defaults_describe_population_units():
    old = PipelineConfig.from_dict({"persona_config": {"parameter_semantics": "legacy"}})
    def ranges(cfg):
        return auto_bounds(config=cfg, margin=0.1, include_engine=False, include_theories=False)

    assert ranges(old.persona_config) == ranges(PersonaConfig())


@pytest.mark.parametrize("dtype", [np.float16, np.float32])
def test_scalar_precision_cannot_weaken_the_moment_tolerance(dtype):
    from synthed.agents import population_moments as moments

    mean, sd = dtype(0.7), dtype(0.2)
    actual = moments.self_moments(*moments.self_parameters(mean, sd))
    assert abs(actual[0] - float(mean)) <= moments.MOMENT_ATOL
    assert abs(actual[1] - float(sd)) <= moments.MOMENT_ATOL
    family_rate = dtype(0.1)
    ses = PersonaConfig().socioeconomic_distribution
    location = moments.stress_parameter(mean, family_rate, ses)
    observed = moments.stress_mean(location, float(family_rate), ses)
    assert abs(observed - float(mean)) <= moments.MOMENT_ATOL


@pytest.mark.parametrize("sd", [0.0, 0.05, 0.40])
def test_legacy_centers_allow_the_old_correlation_to_change(sd):
    from synthed.agents.population_moments import legacy_self_moments

    # Symmetry around 0.50. At low noise the old loading alone supplies
    # almost 0.075 of spread, whereas at high noise the spread exceeds 0.20.
    mean, spread = legacy_self_moments(0.5, sd)
    assert mean == pytest.approx(0.50, abs=1e-10)
    assert round(spread, 2) == {0.0: 0.07, 0.05: 0.08, 0.40: 0.21}[sd]
