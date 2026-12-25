"""Values that GradingConfig, EngineConfig and PersonaConfig refuse when they are built."""

from __future__ import annotations

import json
from dataclasses import fields
from pathlib import Path

import numpy as np
import pytest

from synthed.agents.factory import StudentFactory
from synthed.agents.persona import PersonaConfig
from synthed.simulation.engine_config import EngineConfig
from synthed.simulation.grading import GradingConfig

NAN, INF = float("nan"), float("inf")


class TestGradingConfig:
    @pytest.mark.parametrize("key", ["exam", "assignment", "Final", "final_exam"])
    def test_unknown_hurdle_key_is_rejected(self, key):
        with pytest.raises(ValueError, match="component_pass_thresholds") as raised:
            GradingConfig(dual_hurdle=True, component_pass_thresholds={key: 0.5})
        assert repr(key) in str(raised.value)

    def test_unknown_hurdle_key_is_rejected_while_the_hurdle_is_off(self):
        with pytest.raises(ValueError, match="component_pass_thresholds"):
            GradingConfig(component_pass_thresholds={"exam": 0.5})

    @pytest.mark.parametrize("value", [5.0, -0.1, NAN, INF, "0.5", None, True])
    def test_hurdle_value_outside_the_unit_interval_is_rejected(self, value):
        with pytest.raises(ValueError, match=r"component_pass_thresholds\['final'\]"):
            GradingConfig(dual_hurdle=True, component_pass_thresholds={"midterm": 0.5, "final": value})

    @pytest.mark.parametrize("value", [7.0, -0.1, NAN])
    def test_eligibility_outside_the_unit_interval_is_rejected(self, value):
        with pytest.raises(ValueError, match="exam_eligibility_threshold"):
            GradingConfig(exam_eligibility_threshold=value)

    @pytest.mark.parametrize("components", [
        {"exam": 1.5, "forum": -0.5}, {"exam": NAN, "forum": 0.5},
    ])
    def test_component_weight_outside_the_unit_interval_is_rejected(self, components):
        with pytest.raises(ValueError, match=r"midterm_components\['"):
            GradingConfig(midterm_components=components)

    @pytest.mark.parametrize("settings", [
        {"assessment_mode": "mixed"}, {"assessment_mode": "continuous"},
        {"assessment_mode": "exam_only", "exam_eligibility_threshold": 0.5},
        {"assessment_mode": "exam_only", "dual_hurdle": True,
         "component_pass_thresholds": {"midterm": 0.5}},
    ])
    def test_empty_components_are_rejected_where_coursework_is_read(self, settings):
        with pytest.raises(ValueError, match="midterm_components"):
            GradingConfig(midterm_components={}, **settings)

    def test_exam_only_grading_needs_no_components(self):
        assert GradingConfig(assessment_mode="exam_only", midterm_components={}).midterm_components == {}

    @pytest.mark.parametrize("pass_threshold", [0.30, 0.45])
    def test_pass_threshold_at_or_below_the_floor_is_rejected(self, pass_threshold):
        with pytest.raises(ValueError, match="pass_threshold .* grade_floor"):
            GradingConfig(pass_threshold=pass_threshold, distinction_threshold=0.70, grade_floor=0.45)

    def test_limits_of_the_unit_interval_are_accepted(self):
        config = GradingConfig(
            dual_hurdle=True, component_pass_thresholds={"midterm": 0.0, "final": 1},
            exam_eligibility_threshold=0.0, midterm_components={"exam": 1.0, "forum": 0.0},
        )
        assert config.component_pass_thresholds == {"midterm": 0.0, "final": 1}


class TestEngineConfig:
    @pytest.mark.parametrize("value", [NAN, INF, -INF])
    def test_non_finite_value_is_rejected_for_every_field(self, value):
        for name in (f.name for f in fields(EngineConfig)):
            with pytest.raises(ValueError, match=rf"^{name}\b"):
                EngineConfig(**{name: value})

    @pytest.mark.parametrize("value", ["0.5", None, True, np.True_])
    def test_value_that_is_not_a_number_is_rejected(self, value):
        with pytest.raises(ValueError, match="_COI_DEGREE_CAP"):
            EngineConfig(_COI_DEGREE_CAP=value)

    def test_negative_value_is_rejected_for_every_field_but_the_memory_impact(self):
        for name in (f.name for f in fields(EngineConfig) if f.name != "_MISSED_IMPACT"):
            with pytest.raises(ValueError, match=rf"^{name}\b"):
                EngineConfig(**{name: -0.01})

    @pytest.mark.parametrize("name,value", [
        ("_EXAM_TAKE_HIGH_ENG_PROB", 1.7), ("_LIVE_EMPLOYED_PENALTY", 1.2),
        ("_NETWORK_DECAY_RATE", 1.01),
        ("_MISSED_STREAK_CAP", 2.5), ("_GPA_SCALE", 100.0),
    ])
    def test_value_outside_its_range_is_rejected(self, name, value):
        with pytest.raises(ValueError, match=rf"^{name}\b"):
            EngineConfig(**{name: value})

    def test_message_for_the_login_minimum_matches_its_test(self):
        assert EngineConfig(_LOGIN_DURATION_MIN=0)._LOGIN_DURATION_MIN == 0
        with pytest.raises(ValueError, match="_LOGIN_DURATION_MIN must be non-negative"):
            EngineConfig(_LOGIN_DURATION_MIN=-1)

    def test_limits_and_numpy_numbers_are_accepted(self):
        config = EngineConfig(
            _EXAM_TAKE_HIGH_ENG_PROB=np.float64(1.0), _LIVE_EMPLOYED_PENALTY=0,
            _MISSED_STREAK_CAP=np.int64(4), _MISSED_IMPACT=-1.0,
            _HIGH_QUALITY_THRESHOLD=1.05, _GPA_SCALE=4,
        )
        assert config._MISSED_STREAK_CAP == 4


class TestPersonaConfig:
    @pytest.mark.parametrize("name,value", [
        ("gender_distribution", {"a": 0.333, "b": 0.333, "c": 0.333}),
        ("motivation_levels", {"intrinsic": 0.255, "extrinsic": 0.45, "amotivation": 0.30}),
        ("gender_distribution", {"male": 0.55, "female": 0.445}),
        ("device_distribution", {}),
    ])
    def test_sum_that_the_sampler_refuses_is_rejected(self, name, value):
        with pytest.raises(ValueError, match=f"{name} must sum to 1"):
            PersonaConfig(**{name: value})

    @pytest.mark.parametrize("value", [-0.2, NAN, "0.4", True])
    @pytest.mark.parametrize("name", ["gender_distribution", "learning_style_distribution"])
    def test_probability_that_is_not_a_share_is_rejected(self, name, value):
        with pytest.raises(ValueError, match=rf"{name}\['x'\]"):
            PersonaConfig(**{name: {"x": value, "y": 1.2}})

    @pytest.mark.parametrize("name,value", [
        ("socioeconomic_distribution", {"low": 0.3, "middle": 0.5, "upper": 0.2}),
        ("prior_education_distribution", {"high_school": 0.8, "master": 0.2}),
        ("motivation_levels", {"intrinsic": 0.8, "identified": 0.2}),
    ])
    def test_category_that_the_factory_does_not_know_is_rejected(self, name, value):
        with pytest.raises(ValueError, match=name) as raised:
            PersonaConfig(**{name: value})
        assert repr(list(value)[-1]) in str(raised.value)

    @pytest.mark.parametrize("name", ["prior_gpa_std", "digital_literacy_std", "self_regulation_std"])
    @pytest.mark.parametrize("value", [-0.1, NAN, INF])
    def test_invalid_standard_deviation_is_rejected(self, name, value):
        with pytest.raises(ValueError, match=name):
            PersonaConfig(**{name: value})

    @pytest.mark.parametrize("value", [
        (55, 18), (5, 12), (17, 40), (18,), (18, 40, 55), (18, NAN), (18, INF), ("18", "55"), 18,
    ])
    def test_invalid_age_range_is_rejected(self, value):
        with pytest.raises(ValueError, match="age_range"):
            PersonaConfig(age_range=value)

    @pytest.mark.parametrize("settings", [
        {"age_range": [18, 55]}, {"age_range": (30, 30)},
        {"gender_distribution": {"a": 1 / 3, "b": 1 / 3, "c": 1 / 3}},
        {"device_distribution": {str(i): 0.1 for i in range(10)}},
        {"socioeconomic_distribution": {"middle": 1}},
        {"gender_distribution": {"male": np.float64(0.5), "female": 0.5, "other": 0.0}},
        {"prior_gpa_std": 0.0},
    ])
    def test_usable_values_generate_a_population(self, settings):
        students = StudentFactory(config=PersonaConfig(**settings), seed=42).generate_population(20)
        assert len(students) == 20

    def test_shipped_configuration_is_accepted(self):
        path = Path(__file__).parents[1] / "configs" / "default.json"
        shipped = json.loads(path.read_text(encoding="utf-8"))
        known = {f.name for f in fields(PersonaConfig)}
        persona = next(v for v in shipped.values() if isinstance(v, dict) and "age_range" in v)
        assert PersonaConfig(**{k: v for k, v in persona.items() if k in known})
