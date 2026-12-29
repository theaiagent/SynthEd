"""Tests for PipelineConfig frozen dataclass."""
from __future__ import annotations

import json

import pytest


@pytest.mark.parametrize("recovery", [None, 0.05, 0.12])
def test_json_roundtrip_restores_event_weeks_and_custom_carry_over(recovery):
    """Loading a saved config must preserve calendars and typed carry-over."""
    from synthed.pipeline_config import PipelineConfig
    from synthed.simulation.semester import SemesterCarryOverConfig

    original = PipelineConfig(n_semesters=2, carry_over_config=SemesterCarryOverConfig(engagement_recovery=recovery))
    wire = json.loads(json.dumps(original.to_dict()))
    assert wire["carry_over_config"]["engagement_recovery"] == recovery
    restored = PipelineConfig.from_dict(wire)
    assert restored == original
    assert restored.environment.scheduled_events.get(7) == original.environment.scheduled_events.get(7)
    assert isinstance(restored.carry_over_config, SemesterCarryOverConfig)
    assert restored.carry_over_config.engagement_recovery == recovery


@pytest.mark.parametrize("field", ["scheduled_events", "positive_events"])
@pytest.mark.parametrize("bad_key", [True, False, 0, -1, "0", "-1", "7.0", "07"])
def test_invalid_event_week_is_rejected_with_field_context(field, bad_key):
    """Invalid calendar keys must fail before silently disappearing at runtime."""
    from synthed.pipeline_config import PipelineConfig

    with pytest.raises(ValueError, match=field):
        PipelineConfig.from_dict({"environment": {field: {bad_key: "exam_week"}}})


@pytest.mark.parametrize("field", ["scheduled_events", "positive_events"])
def test_event_week_normalization_rejects_collisions(field):
    """Distinct serialized keys must not silently overwrite the same week."""
    from synthed.pipeline_config import PipelineConfig

    with pytest.raises(ValueError, match=field):
        PipelineConfig.from_dict({"environment": {field: {7: "a", "7": "b"}}})


def test_loading_config_preserves_input_and_weeks_beyond_the_horizon():
    """Canonical keys normalize without mutating the caller's nested mapping."""
    import copy
    from synthed.pipeline_config import PipelineConfig

    wire = {"environment": {"scheduled_events": {"100": "exam_week"},
                            "positive_events": {"3": "support_boost"}}, "carry_over_config": None}
    unchanged = copy.deepcopy(wire)
    first = PipelineConfig.from_dict(wire)
    assert wire == unchanged
    assert PipelineConfig.from_dict(wire) == first
    assert first.environment.scheduled_events == {100: "exam_week"}
    assert first.environment.positive_events == {3: "support_boost"}
    assert first.carry_over_config is None


def test_unknown_carry_over_fields_are_not_silently_dropped():
    """A misspelled recovery setting must fail typed reconstruction."""
    from synthed.pipeline_config import PipelineConfig

    with pytest.raises(TypeError, match="unknown_recovery"):
        PipelineConfig.from_dict({"carry_over_config": {"unknown_recovery": 0.1}})


# The five GradingConfig settings that 1.x wrote into every saved config (#186).
_REMOVED_GRADING_SETTINGS = {
    "scale": 100, "distribution": "beta", "dist_alpha": 5.0, "dist_beta": 3.0, "noise_std": 0.05,
}


class TestSavedConfigWithRemovedGradingSettings:
    """A config saved by 1.x still loads; the settings that never had an effect are dropped."""

    @staticmethod
    def _saved_by_1x(**grading):
        from synthed.pipeline_config import PipelineConfig

        wire = json.loads(json.dumps(PipelineConfig(seed=7).to_dict()))
        wire["grading_config"] = {**wire["grading_config"], **_REMOVED_GRADING_SETTINGS, **grading}
        return wire

    def test_loads_as_the_same_config_without_them(self, caplog):
        from synthed.pipeline_config import PipelineConfig

        wire = self._saved_by_1x(noise_std=0.5, scale=4, grade_floor=0.5)
        with caplog.at_level("WARNING", logger="synthed.pipeline_config"):
            restored = PipelineConfig.from_dict(wire)

        expected = PipelineConfig(seed=7)
        assert restored.grading_config.grade_floor == 0.5
        assert restored == PipelineConfig.from_dict(
            {**expected.to_dict(), "grading_config": {**expected.to_dict()["grading_config"], "grade_floor": 0.5}},
        )
        for name in _REMOVED_GRADING_SETTINGS:
            assert not hasattr(restored.grading_config, name)

    def test_warns_once_and_names_every_dropped_setting(self, caplog):
        from synthed.pipeline_config import PipelineConfig

        with caplog.at_level("WARNING", logger="synthed.pipeline_config"):
            PipelineConfig.from_dict(self._saved_by_1x())

        messages = [r.getMessage() for r in caplog.records if r.name == "synthed.pipeline_config"]
        assert len(messages) == 1
        for name in _REMOVED_GRADING_SETTINGS:
            assert name in messages[0]
        assert "no effect" in messages[0]

    def test_names_only_the_settings_that_were_present(self, caplog):
        from synthed.pipeline_config import PipelineConfig

        wire = PipelineConfig().to_dict()
        wire["grading_config"]["noise_std"] = 0.05
        with caplog.at_level("WARNING", logger="synthed.pipeline_config"):
            PipelineConfig.from_dict(wire)

        (message,) = [r.getMessage() for r in caplog.records if r.name == "synthed.pipeline_config"]
        assert "noise_std" in message
        assert "dist_alpha" not in message

    def test_current_config_loads_without_a_warning(self, caplog):
        from synthed.pipeline_config import PipelineConfig

        with caplog.at_level("WARNING", logger="synthed.pipeline_config"):
            PipelineConfig.from_dict(PipelineConfig().to_dict())

        assert [r for r in caplog.records if r.name == "synthed.pipeline_config"] == []

    def test_input_is_not_modified(self):
        from synthed.pipeline_config import PipelineConfig

        wire = self._saved_by_1x()
        before = json.dumps(wire, sort_keys=True)
        PipelineConfig.from_dict(wire)
        assert json.dumps(wire, sort_keys=True) == before

    def test_an_unknown_grading_setting_still_fails(self):
        from synthed.pipeline_config import PipelineConfig

        wire = self._saved_by_1x(nois_std=0.05)
        with pytest.raises(TypeError, match="nois_std"):
            PipelineConfig.from_dict(wire)

    def test_saved_config_no_longer_holds_them(self):
        from synthed.pipeline_config import PipelineConfig

        assert set(PipelineConfig().to_dict()["grading_config"]) & set(_REMOVED_GRADING_SETTINGS) == set()


class TestPipelineConfigCreation:
    """Default construction and field count."""

    def test_default_construction(self):
        from synthed.pipeline_config import PipelineConfig
        config = PipelineConfig()
        assert config.seed == 42
        assert config.n_semesters == 1
        assert config.use_llm is False
        assert config.export_oulad is False
        assert config.output_dir == "./output"
        assert config.llm_model == "gpt-4o-mini"
        assert config.cost_threshold == 1.0

    def test_enrollment_fields_follow_the_original_16_fields(self):
        """Contract test: PipelineConfig field count is part of the public API."""
        from dataclasses import fields
        from synthed.pipeline_config import PipelineConfig
        # Deliberate: adding/removing fields is a breaking change and must be reviewed
        assert [f.name for f in fields(PipelineConfig)[16:]] == ["model_enrollment", "enrollment_config"]

    def test_frozen(self):
        from synthed.pipeline_config import PipelineConfig
        config = PipelineConfig()
        with pytest.raises(AttributeError):
            config.seed = 99


class TestPipelineConfigValidation:
    """__post_init__ validation."""

    @pytest.mark.parametrize("value", [None, "false", 1, 0])
    def test_enrollment_requires_a_boolean(self, value):
        from synthed.pipeline_config import PipelineConfig

        with pytest.raises(TypeError, match="model_enrollment.*bool"):
            PipelineConfig(model_enrollment=value)

    def test_enrollment_targets_use_the_matching_calibration_table(self):
        from synthed.pipeline import SynthEdPipeline
        from synthed.pipeline_config import PipelineConfig
        from synthed.calibration import CalibrationMap, LEGACY_CALIBRATION_DATA

        for enabled, curve in ((True, CalibrationMap()), (False, CalibrationMap(LEGACY_CALIBRATION_DATA))):
            config = PipelineConfig(model_enrollment=enabled, target_dropout_range=(0.3, 0.45), n_semesters=4)
            pipeline = SynthEdPipeline(config=config, _calibration_mode=True)
            expected = curve.estimate_from_range((0.3, 0.45), 4)
            assert pipeline.persona_config.dropout_base_rate == expected.estimated_dropout_base_rate

    def test_seed_zero_valid(self):
        from synthed.pipeline_config import PipelineConfig
        config = PipelineConfig(seed=0)
        assert config.seed == 0

    def test_seed_negative_raises(self):
        from synthed.pipeline_config import PipelineConfig
        with pytest.raises(ValueError, match="seed"):
            PipelineConfig(seed=-1)

    def test_n_semesters_zero_raises(self):
        from synthed.pipeline_config import PipelineConfig
        with pytest.raises(ValueError, match="n_semesters"):
            PipelineConfig(n_semesters=0)

    def test_cost_threshold_negative_raises(self):
        from synthed.pipeline_config import PipelineConfig
        with pytest.raises(ValueError, match="cost_threshold"):
            PipelineConfig(cost_threshold=-1.0)

    def test_target_dropout_range_ordered_valid(self):
        from synthed.pipeline_config import PipelineConfig
        cfg = PipelineConfig(target_dropout_range=(0.35, 0.55))
        assert cfg.target_dropout_range == (0.35, 0.55)

    def test_target_dropout_range_inverted_raises(self):
        from synthed.pipeline_config import PipelineConfig
        with pytest.raises(ValueError, match="lo <= hi"):
            PipelineConfig(target_dropout_range=(0.60, 0.35))

    def test_target_dropout_range_out_of_domain_raises(self):
        from synthed.pipeline_config import PipelineConfig
        with pytest.raises(ValueError, match="within \\[0, 1\\]"):
            PipelineConfig(target_dropout_range=(-0.1, 0.5))

    def test_target_dropout_range_wrong_length_raises(self):
        from synthed.pipeline_config import PipelineConfig
        with pytest.raises(ValueError, match="2-tuple"):
            PipelineConfig(target_dropout_range=(0.1, 0.3, 0.5))


class TestPipelineConfigReplace:
    """dataclasses.replace() produces new instance."""

    def test_replace_seed(self):
        from dataclasses import replace
        from synthed.pipeline_config import PipelineConfig
        original = PipelineConfig(seed=42)
        modified = replace(original, seed=99)
        assert modified.seed == 99
        assert original.seed == 42


class TestPipelineConfigSerialization:
    """to_dict / from_dict round-trip."""

    def test_to_dict_json_serializable(self):
        from synthed.pipeline_config import PipelineConfig
        config = PipelineConfig()
        d = config.to_dict()
        json_str = json.dumps(d)
        assert isinstance(json_str, str)

    def test_round_trip(self):
        from synthed.pipeline_config import PipelineConfig
        config = PipelineConfig()
        restored = PipelineConfig.from_dict(config.to_dict())
        assert restored == config

    def test_round_trip_custom_values(self):
        from synthed.pipeline_config import PipelineConfig
        from synthed.simulation.grading import GradingConfig
        config = PipelineConfig(
            seed=123,
            n_semesters=2,
            use_llm=True,
            grading_config=GradingConfig(pass_threshold=0.55),
        )
        restored = PipelineConfig.from_dict(config.to_dict())
        assert restored == config
        assert restored.grading_config.pass_threshold == 0.55

    def test_round_trip_with_courses(self):
        """ODLEnvironment with Course list round-trips correctly."""
        from synthed.pipeline_config import PipelineConfig
        from synthed.simulation.environment import Course, ODLEnvironment
        env = ODLEnvironment(courses=[
            Course(id="TEST1", name="Test Course", difficulty=0.7),
        ])
        config = PipelineConfig(environment=env)
        restored = PipelineConfig.from_dict(config.to_dict())
        assert len(restored.environment.courses) == 1
        assert restored.environment.courses[0].id == "TEST1"
        assert restored.environment.courses[0].difficulty == 0.7

    def test_nested_fields_registry(self):
        from synthed.pipeline_config import _NESTED_FIELDS
        assert set(_NESTED_FIELDS) == set(_REQUIRED_BLOCKS)

    @pytest.mark.parametrize("enabled", [True, False])
    def test_custom_enrollment_settings_survive_json(self, enabled):
        from synthed.pipeline_config import PipelineConfig
        from synthed.simulation.enrollment import EnrollmentConfig

        config = PipelineConfig(
            model_enrollment=enabled,
            enrollment_config=EnrollmentConfig(return_threshold=0.0, removal_after=2),
        )
        wire = json.loads(json.dumps(config.to_dict(), allow_nan=False))
        assert wire["model_enrollment"] is enabled
        assert wire["enrollment_config"] == {"return_threshold": 0.0, "removal_after": 2}
        assert PipelineConfig.from_dict(wire) == config

    def test_legacy_config_preserves_its_shape_and_stays_disabled(self):
        from synthed.pipeline_config import PipelineConfig
        from synthed.simulation.enrollment import EnrollmentConfig

        wire = PipelineConfig().to_dict()
        wire.pop("model_enrollment")
        wire.pop("enrollment_config")
        restored = PipelineConfig.from_dict(wire)
        assert restored.model_enrollment is False
        assert restored.enrollment_config == EnrollmentConfig()


class TestPipelineConfigEquality:
    """Equality semantics."""

    def test_equal_configs(self):
        from synthed.pipeline_config import PipelineConfig
        assert PipelineConfig() == PipelineConfig()

    def test_unequal_configs(self):
        from synthed.pipeline_config import PipelineConfig
        assert PipelineConfig(seed=1) != PipelineConfig(seed=2)


_REQUIRED_BLOCKS = (
    "persona_config", "environment", "institutional_config", "grading_config",
    "engine_config", "reference_stats", "enrollment_config",
)


class TestNestedBlockTypes:
    """Only from_dict() converts mappings to nested configuration objects."""

    @pytest.mark.parametrize("key", _REQUIRED_BLOCKS)
    @pytest.mark.parametrize("value", [[1], "x", 3, None, {}])
    def test_constructor_rejects_wrong_block_type_by_name(self, key, value):
        from synthed.pipeline_config import PipelineConfig

        with pytest.raises(TypeError, match=key):
            PipelineConfig(**{key: value})

    @pytest.mark.parametrize("value", [[1], "x", 3, True, {}, {"engagement_recovery": 0.1}])
    def test_constructor_rejects_wrong_carry_over_type_by_name(self, value):
        from synthed.pipeline_config import PipelineConfig

        with pytest.raises(TypeError, match="carry_over_config.*SemesterCarryOverConfig or None"):
            PipelineConfig(n_semesters=2, carry_over_config=value)

    def test_constructor_accepts_carry_over_instance_and_none(self):
        from synthed.pipeline_config import PipelineConfig
        from synthed.simulation.semester import SemesterCarryOverConfig

        carry_over = SemesterCarryOverConfig()
        assert PipelineConfig(carry_over_config=carry_over).carry_over_config is carry_over
        assert PipelineConfig(carry_over_config=None).carry_over_config is None

    def test_constructor_checks_block_class_before_oulad_export_settings(self):
        from synthed.pipeline_config import PipelineConfig
        from synthed.simulation.grading import GradingConfig

        with pytest.raises(TypeError, match="environment"):
            PipelineConfig(environment=GradingConfig(), export_oulad=True)

    @pytest.mark.parametrize("key", [
        "persona_config", "environment", "institutional_config", "grading_config",
        "engine_config", "reference_stats", "enrollment_config", "carry_over_config",
    ])
    @pytest.mark.parametrize("value", [[1], "x", 3, 0.5, True])
    def test_value_that_is_not_a_mapping_is_rejected_by_name(self, key, value):
        from synthed.pipeline_config import PipelineConfig

        with pytest.raises(TypeError, match=key):
            PipelineConfig.from_dict({key: value})

    @pytest.mark.parametrize("key", _REQUIRED_BLOCKS)
    def test_missing_block_is_rejected_by_name(self, key):
        from synthed.pipeline_config import PipelineConfig

        with pytest.raises(TypeError, match=key):
            PipelineConfig.from_dict({key: None})

    def test_instances_and_absent_carry_over_are_kept(self):
        from synthed.pipeline_config import PipelineConfig
        from synthed.simulation.grading import GradingConfig
        from synthed.simulation.semester import SemesterCarryOverConfig

        grading, carry_over = GradingConfig(grade_floor=0.4), SemesterCarryOverConfig()
        config = PipelineConfig.from_dict({
            "grading_config": grading, "carry_over_config": carry_over,
        })
        assert config.grading_config is grading
        assert config.carry_over_config is carry_over
        assert PipelineConfig.from_dict({"carry_over_config": None}).carry_over_config is None

    def test_read_only_mapping_is_a_mapping(self):
        from types import MappingProxyType

        from synthed.pipeline_config import PipelineConfig

        config = PipelineConfig.from_dict({
            "grading_config": MappingProxyType({"grade_floor": 0.4}),
            "carry_over_config": MappingProxyType({"engagement_recovery": 0.12}),
        })
        assert config.grading_config.grade_floor == 0.4
        assert config.carry_over_config.engagement_recovery == 0.12

    def test_saved_configuration_loads_to_an_equal_one(self):
        from synthed.pipeline_config import PipelineConfig
        from synthed.simulation.semester import SemesterCarryOverConfig

        original = PipelineConfig(
            seed=7, n_semesters=2, target_dropout_range=(0.3, 0.45),
            carry_over_config=SemesterCarryOverConfig(engagement_recovery=0.12),
        )
        assert PipelineConfig.from_dict(json.loads(json.dumps(original.to_dict()))) == original


class TestTargetRangeRule:
    """The range has to be one the calibration map can use."""

    @pytest.mark.parametrize("target", [(0.3, 0.3), (0.0, 0.4), (0.4, 1.0), (0.0, 1.0)])
    def test_range_the_calibration_map_refuses_is_rejected(self, target):
        from synthed.pipeline_config import PipelineConfig

        with pytest.raises(ValueError, match="0 < lower < upper < 1"):
            PipelineConfig(target_dropout_range=target)
        with pytest.raises(ValueError, match="0 < lower < upper < 1"):
            PipelineConfig.from_dict({"target_dropout_range": list(target)})

    @pytest.mark.parametrize("target", [(0.01, 0.99), (0.3, 0.45)])
    def test_accepted_range_is_usable_by_the_calibration_map(self, target):
        from synthed.calibration import CalibrationMap
        from synthed.pipeline_config import PipelineConfig

        config = PipelineConfig(target_dropout_range=target)
        CalibrationMap().estimate_from_range(config.target_dropout_range, config.n_semesters)


class TestOutputDirectory:
    def test_oulad_export_needs_an_output_directory(self):
        from synthed.pipeline_config import PipelineConfig

        with pytest.raises(ValueError, match="output_dir"):
            PipelineConfig(output_dir=None, export_oulad=True)
