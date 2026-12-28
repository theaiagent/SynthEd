"""Joint checks for the three independent screening changes."""

import pytest

from synthed.analysis.sobol_sensitivity import SOBOL_PARAMETER_SPACE, SobolAnalyzer


def test_profile_still_checks_order_on_the_full_space():
    with pytest.raises(ValueError, match="baulke.*must stay below"):
        SobolAnalyzer(optimizer_profile="default", strict_phase_order=True)


def test_profile_and_order_checks_preserve_a_valid_shared_design():
    selected = tuple(p for p in SOBOL_PARAMETER_SPACE if p.name == "engine._TD_EFFECT_FACTOR")
    assert len(selected) == 1
    ordinary = SobolAnalyzer(parameters=selected, optimizer_profile="default", seed=42)
    strict = SobolAnalyzer(parameters=selected, optimizer_profile="default", strict_phase_order=True, seed=42)
    assert (ordinary.generate_samples(8) == strict.generate_samples(8)).all()
