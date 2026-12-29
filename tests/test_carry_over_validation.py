"""Construction guards for inter-semester recovery, retention and phase regression."""

import numpy as np
import pytest

from synthed.pipeline_config import PipelineConfig
from synthed.simulation.semester import SemesterCarryOverConfig, _build_state_overrides
from synthed.simulation.state import SimulationState


_UNIT_FIELDS = (
    "engagement_recovery", "engagement_recovery_cap", "social_integration_decay",
    "network_link_decay", "exhaustion_recovery", "cost_benefit_recovery",
    "prior_gpa_blend_alpha", "coping_retention",
)


@pytest.mark.parametrize("field", _UNIT_FIELDS)
def test_invalid_break_settings_fail_during_construction(field):
    invalid = [np.nan, np.inf, -np.inf, -0.1, 1.1, True, np.bool_(False), "x", 10**400, np.timedelta64(1, "D")]
    if field != "engagement_recovery":
        invalid.append(None)
    for value in invalid:
        with pytest.raises(ValueError, match=rf"\b{field}\b"):
            SemesterCarryOverConfig(**{field: value})


def test_custom_cap_requires_numeric_engagement_recovery():
    with pytest.raises(ValueError, match="engagement_recovery_cap"):
        SemesterCarryOverConfig(engagement_recovery_cap=0.6)
    with pytest.raises(ValueError, match="engagement_recovery_cap"):
        SemesterCarryOverConfig(engagement_recovery=None, engagement_recovery_cap=0.6)
    carry = SemesterCarryOverConfig(engagement_recovery=0.0, engagement_recovery_cap=0.6)
    assert carry.engagement_recovery_cap == 0.6


@pytest.mark.parametrize("value", [0.5, 1.0, -1, True, np.bool_(False), "1", None, np.inf, np.nan, np.timedelta64(1, "D")])
def test_phase_regression_requires_a_nonnegative_integer(value):
    with pytest.raises(ValueError, match="dropout_phase_regression"):
        SemesterCarryOverConfig(dropout_phase_regression=value)


@pytest.mark.parametrize("field", ["engagement_recovery", "dropout_phase_regression"])
def test_invalid_setting_names_the_field_even_for_unprintable_integers(field):
    with pytest.raises(ValueError, match=field):
        SemesterCarryOverConfig(**{field: -(10**5000)})


@pytest.mark.parametrize("field,value", [
    ("network_link_decay", -0.3), ("exhaustion_recovery", 5.0),
    ("prior_gpa_blend_alpha", 3.0), ("dropout_phase_regression", 0.5),
])
def test_saved_config_identifies_the_invalid_break_setting(field, value):
    with pytest.raises(ValueError, match=rf"\b{field}\b"):
        PipelineConfig.from_dict({"n_semesters": 2, "carry_over_config": {field: value}})


@pytest.mark.parametrize("value", [0.0, 1.0, np.float64(0.5)])
def test_break_setting_bounds_are_inclusive(value):
    config = SemesterCarryOverConfig(**dict.fromkeys(_UNIT_FIELDS, value))
    assert all(getattr(config, field) == value for field in _UNIT_FIELDS)


@pytest.mark.parametrize("steps", [0, 1, np.int64(4)])
def test_valid_regression_counts_are_preserved(steps):
    assert SemesterCarryOverConfig(dropout_phase_regression=steps).dropout_phase_regression == steps


def test_unsigned_phase_count_still_stops_at_zero():
    state = SimulationState("s", dropout_phase=2)
    config = SemesterCarryOverConfig(dropout_phase_regression=np.uint64(4))
    assert _build_state_overrides(state, config)["dropout_phase"] == 0


def test_explicit_defaults_match_an_omitted_break_configuration():
    assert SemesterCarryOverConfig() == SemesterCarryOverConfig(
        engagement_recovery=None, engagement_recovery_cap=0.80, social_integration_decay=0.70,
        network_link_decay=0.30, dropout_phase_regression=1, exhaustion_recovery=0.60,
        cost_benefit_recovery=0.03, prior_gpa_blend_alpha=0.60, coping_retention=0.70,
    )
