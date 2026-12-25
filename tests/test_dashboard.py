"""Tests for SynthEd Dashboard config bridge, distribution normalization, and charts."""

import pytest

pytest.importorskip("shiny", reason="Dashboard tests require shiny (pip install -e '.[dashboard]')")
pytest.importorskip("plotly", reason="Dashboard tests require plotly (pip install -e '.[dashboard]')")

from synthed.pipeline import SynthEdPipeline
from synthed.pipeline_config import PipelineConfig
from synthed.dashboard.config_bridge import (
    config_to_dict,
    dict_to_config,
    normalize_distribution,
    get_description,
    check_warning,
    validate_output_dir,
    MAX_IMPORT_SIZE_BYTES,
    MAX_N_STUDENTS,
)
from synthed.dashboard.components.warnings import validate_config, warning_badge_count
from synthed.dashboard import charts
from synthed.dashboard.__main__ import _validate_port


class TestConfigBridgeRoundTrip:
    """Config → dict → Config round-trip preserves values."""

    def test_default_config_round_trip(self):
        original = PipelineConfig()
        flat = config_to_dict(original)
        rebuilt = dict_to_config(flat)
        assert rebuilt.seed == original.seed
        assert rebuilt.n_semesters == original.n_semesters
        assert rebuilt.persona_config.employment_rate == original.persona_config.employment_rate
        assert rebuilt.persona_config.dropout_base_rate == original.persona_config.dropout_base_rate
        assert rebuilt.institutional_config.support_services_quality == original.institutional_config.support_services_quality
        assert rebuilt.grading_config.pass_threshold == original.grading_config.pass_threshold
        assert rebuilt.engine_config._ENGAGEMENT_CLIP_LO == original.engine_config._ENGAGEMENT_CLIP_LO

    def test_custom_config_round_trip(self):
        from synthed.agents.persona import PersonaConfig
        pc = PersonaConfig(employment_rate=0.9, dropout_base_rate=0.5)
        original = PipelineConfig(seed=99, n_semesters=3, persona_config=pc)
        flat = config_to_dict(original)
        rebuilt = dict_to_config(flat)
        assert rebuilt.seed == 99
        assert rebuilt.n_semesters == 3
        assert rebuilt.persona_config.employment_rate == 0.9
        assert rebuilt.persona_config.dropout_base_rate == 0.5

    def test_flat_dict_has_prefixed_keys(self):
        flat = config_to_dict(PipelineConfig())
        assert "persona_employment_rate" in flat
        assert "inst_support_services_quality" in flat
        assert "grading_pass_threshold" in flat
        assert "engine__ENGAGEMENT_CLIP_LO" in flat
        assert "seed" in flat

    def test_all_persona_fields_present(self):
        flat = config_to_dict(PipelineConfig())
        persona_keys = [k for k in flat if k.startswith("persona_")]
        assert len(persona_keys) == 21

    def test_all_engine_fields_present(self):
        flat = config_to_dict(PipelineConfig())
        engine_keys = [k for k in flat if k.startswith("engine_")]
        assert len(engine_keys) == 70


class TestDistributionNormalization:
    """Auto-normalize keeps sum = 1.0."""

    def test_normalize_basic(self):
        dist = {"a": 0.3, "b": 0.3, "c": 0.4}
        result = normalize_distribution(dist, "a")
        assert abs(sum(result.values()) - 1.0) < 1e-6
        assert result["a"] == 0.3

    def test_normalize_increase(self):
        dist = {"intrinsic": 0.25, "extrinsic": 0.45, "amotivation": 0.30}
        result = normalize_distribution(dist, "intrinsic")
        assert abs(sum(result.values()) - 1.0) < 1e-6

    def test_normalize_to_zero(self):
        dist = {"a": 0.5, "b": 0.3, "c": 0.2}
        dist["a"] = 0.0
        result = normalize_distribution(dist, "a")
        assert result["a"] == 0.0
        assert abs(sum(result.values()) - 1.0) < 1e-6

    def test_normalize_to_one(self):
        dist = {"a": 0.5, "b": 0.3, "c": 0.2}
        dist["a"] = 1.0
        result = normalize_distribution(dist, "a")
        assert result["a"] == 1.0
        assert abs(sum(result.values()) - 1.0) < 1e-6


class TestFieldDescriptions:
    """Tooltip descriptions work."""

    def test_known_field(self):
        desc = get_description("persona_dropout_base_rate")
        assert "dropout" in desc.lower()

    def test_unknown_field(self):
        assert get_description("nonexistent_xyz") == ""

    def test_institutional_field(self):
        desc = get_description("inst_support_services_quality")
        assert "support" in desc.lower()


class TestWarnings:
    """Field warnings and cross-field validation."""

    def test_high_dropout_warns(self):
        msg = check_warning("persona_dropout_base_rate", 0.95)
        assert msg is not None
        assert "dropout" in msg.lower()

    def test_normal_dropout_no_warning(self):
        assert check_warning("persona_dropout_base_rate", 0.5) is None

    def test_cross_field_threshold_error(self):
        vals = config_to_dict(PipelineConfig())
        vals["grading_pass_threshold"] = 0.8
        vals["grading_distinction_threshold"] = 0.7
        issues = validate_config(vals)
        errors = [i for i in issues if i["level"] == "error"]
        assert any("pass_threshold" in e["message"] for e in errors)

    def test_valid_config_no_errors(self):
        vals = config_to_dict(PipelineConfig())
        issues = validate_config(vals)
        errors = [i for i in issues if i["level"] == "error"]
        assert len(errors) == 0


class TestChartBuilders:
    """Plotly chart functions return valid figures."""

    def test_dropout_timeline(self):
        fig = charts.dropout_timeline([5, 10, 8, 12, 6], 200)
        assert fig is not None
        assert len(fig.data) == 1

    def test_engagement_distribution(self):
        import numpy as np
        rng = np.random.default_rng(42)
        engagements = rng.uniform(0, 1, 100).tolist()
        fig = charts.engagement_distribution(engagements)
        assert fig is not None
        assert len(fig.data) == 1

    def test_gpa_distribution(self):
        import numpy as np
        rng = np.random.default_rng(42)
        gpas = rng.normal(2.5, 0.8, 100).tolist()
        fig = charts.gpa_distribution(gpas, 0.64, 0.73)
        assert fig is not None

    def test_validation_radar(self):
        scores = {"Demographics": 0.9, "Correlations": 0.8, "Temporal": 1.0,
                  "Privacy": 0.7, "Backstory": 0.5}
        fig = charts.validation_radar(scores)
        assert fig is not None
        assert len(fig.data) == 1


# ── T1: Warnings + badge count ──


class TestWarningsExtended:
    """Additional validation and badge count tests."""

    def test_weight_sum_error(self):
        vals = config_to_dict(PipelineConfig())
        vals["grading_midterm_weight"] = 0.3
        vals["grading_final_weight"] = 0.3
        issues = validate_config(vals)
        errors = [i for i in issues if i["level"] == "error"]
        assert any("must be 1.0" in e["message"] for e in errors)

    def test_distribution_that_the_configuration_refuses_is_an_error(self):
        vals = config_to_dict(PipelineConfig())
        vals["persona_gender_distribution"] = {"male": 0.55, "female": 0.455}
        [issue] = validate_config(vals)
        assert issue["level"] == "error" and "1.005" in issue["message"]

    def test_pass_threshold_on_the_floor_is_an_error(self):
        vals = config_to_dict(PipelineConfig())
        vals["grading_pass_threshold"] = vals["grading_grade_floor"]
        [issue] = validate_config(vals)
        assert issue["level"] == "error" and "grade_floor" in issue["message"]

    def test_clip_bounds_error(self):
        vals = config_to_dict(PipelineConfig())
        vals["engine__ENGAGEMENT_CLIP_LO"] = 0.5
        vals["engine__ENGAGEMENT_CLIP_HI"] = 0.3
        issues = validate_config(vals)
        errors = [i for i in issues if i["level"] == "error"]
        assert any("CLIP_LO" in e["message"] for e in errors)

    def test_badge_count(self):
        vals = config_to_dict(PipelineConfig())
        vals["grading_pass_threshold"] = 0.9
        vals["grading_distinction_threshold"] = 0.7
        vals["persona_dropout_base_rate"] = 0.95
        issues = validate_config(vals)
        assert warning_badge_count(issues) == len(issues)
        assert warning_badge_count(issues) >= 2

    def test_oulad_export_with_several_semesters_is_an_error(self):
        vals = config_to_dict(PipelineConfig())
        vals["export_oulad"] = True
        vals["n_semesters"] = 2
        errors = [i for i in validate_config(vals) if i["level"] == "error"]
        assert [e["field"] for e in errors] == ["OULAD export"]
        assert "single semester" in errors[0]["message"]
        assert "2" in errors[0]["message"]

    @pytest.mark.parametrize("n_semesters,export_oulad", [
        (1, True), (2, False), (1, False),
    ])
    def test_supported_oulad_and_semester_choices_have_no_error(
        self, n_semesters, export_oulad,
    ):
        vals = config_to_dict(PipelineConfig())
        vals["export_oulad"] = export_oulad
        vals["n_semesters"] = n_semesters
        errors = [i for i in validate_config(vals) if i["level"] == "error"]
        assert errors == []

    @pytest.mark.parametrize("n_semesters,export_oulad", [
        (1, True), (2, True), (3, True), (2, False),
    ])
    def test_oulad_error_matches_what_the_pipeline_rejects(
        self, tmp_path, monkeypatch, n_semesters, export_oulad,
    ):
        vals = config_to_dict(PipelineConfig())
        vals.update(
            export_oulad=export_oulad, n_semesters=n_semesters,
            output_dir=str(tmp_path / "out"),
        )
        flagged = any(
            i["level"] == "error" and i["field"] == "OULAD export"
            for i in validate_config(vals)
        )

        class _ReachedGeneration(Exception):
            pass

        def stop_at_generation(*args, **kwargs):
            raise _ReachedGeneration

        pipeline = SynthEdPipeline(config=dict_to_config(vals))
        monkeypatch.setattr(pipeline.factory, "generate_population", stop_at_generation)
        expected = pytest.raises(ValueError, match="n_semesters=1 only") if flagged \
            else pytest.raises(_ReachedGeneration)
        with expected:
            pipeline.run(n_students=100)
        assert flagged == (export_oulad and n_semesters != 1)


# ── T2: Chart edge cases ──


class TestChartEdgeCases:
    """Chart functions handle edge cases gracefully."""

    def test_dropout_timeline_empty(self):
        fig = charts.dropout_timeline([], 100)
        assert fig is not None
        assert len(fig.data) == 0  # no traces, just annotation

    def test_dropout_timeline_zero_students(self):
        fig = charts.dropout_timeline([1, 2, 3], 0)
        assert fig is not None
        # Should not raise ZeroDivisionError

    def test_engagement_single_value(self):
        fig = charts.engagement_distribution([0.5])
        assert fig is not None
        assert len(fig.data) == 1

    def test_radar_polygon_closes(self):
        scores = {"A": 0.8, "B": 0.6, "C": 0.9}
        fig = charts.validation_radar(scores)
        trace = fig.data[0]
        assert trace.theta[0] == trace.theta[-1]
        assert trace.r[0] == trace.r[-1]

    def test_engagement_vlines(self):
        import numpy as np
        rng = np.random.default_rng(42)
        engagements = rng.uniform(0, 1, 50).tolist()
        fig = charts.engagement_distribution(engagements)
        # vlines are added as shapes in plotly
        shapes = fig.layout.shapes
        assert len(shapes) >= 2  # mean + median


# ── T3: Config bridge edge cases ──


class TestConfigBridgeEdgeCases:
    """Config bridge handles boundary and unusual inputs."""

    def test_threshold_boundary_equal(self):
        vals = config_to_dict(PipelineConfig())
        vals["grading_pass_threshold"] = 0.7
        vals["grading_distinction_threshold"] = 0.7
        issues = validate_config(vals)
        errors = [i for i in issues if i["level"] == "error"]
        assert any("pass_threshold" in e["message"] for e in errors)

    def test_non_numeric_warning(self):
        result = check_warning("persona_dropout_base_rate", "not_a_number")
        assert result is None

    def test_single_key_distribution(self):
        dist = {"only": 1.0}
        result = normalize_distribution(dist, "only")
        assert abs(result["only"] - 1.0) < 1e-6



class TestGradingControlsHaveAnEffect:
    """The static grading panel offers none of the removed settings (#186)."""

    REMOVED = ("scale", "distribution", "dist_alpha", "dist_beta", "noise_std")

    @staticmethod
    def _control_ids() -> set[str]:
        import re

        from shiny import ui

        from synthed.dashboard.components.param_panel import grading_config_panel

        return set(re.findall(r'id="(grading_[a-z_]+)"', str(ui.accordion(grading_config_panel()))))

    def test_no_control_for_a_removed_setting(self):
        ids = self._control_ids()
        assert ids, "no grading control found: the id pattern no longer matches"
        assert ids & {f"grading_{name}" for name in self.REMOVED} == set()

    def test_every_control_is_a_grading_field(self):
        from dataclasses import fields

        from synthed.simulation.grading import GradingConfig

        names = {f"grading_{f.name}" for f in fields(GradingConfig)}
        assert self._control_ids() - names == set()

    def test_flat_values_and_descriptions_do_not_list_them(self):
        flat = config_to_dict(PipelineConfig())
        for name in self.REMOVED:
            assert f"grading_{name}" not in flat
            assert get_description(f"grading_{name}") == ""


# ── T4: Security validation tests ──


class TestSecurityValidation:
    """Security-related validations."""

    def test_path_traversal_rejected(self):
        with pytest.raises(ValueError, match="within the working directory"):
            validate_output_dir("../../etc/passwd")

    def test_path_traversal_backslash(self):
        # On Linux, backslashes are literal filename chars, not separators
        # Test with forward slashes which work cross-platform
        with pytest.raises(ValueError, match="within the working directory"):
            validate_output_dir("../../secrets")

    def test_absolute_path_outside_cwd(self):
        with pytest.raises(ValueError, match="within the working directory"):
            validate_output_dir("/tmp/evil_output")

    def test_valid_relative_path(self):
        from pathlib import Path
        result = validate_output_dir("./output")
        assert result == str((Path.cwd() / "output").resolve())

    def test_n_students_cap_constant(self):
        assert MAX_N_STUDENTS == 10_000

    def test_import_size_limit_constant(self):
        assert MAX_IMPORT_SIZE_BYTES == 512 * 1024

    def test_port_validation_valid(self):
        assert _validate_port("8080") == 8080
        assert _validate_port("1024") == 1024
        assert _validate_port("65535") == 65535

    @pytest.mark.parametrize("raw", ["80", "70000"])
    def test_port_validation_out_of_range(self, raw):
        with pytest.raises(ValueError, match="between"):
            _validate_port(raw)

    def test_port_validation_non_numeric(self):
        with pytest.raises(ValueError):
            _validate_port("abc")
