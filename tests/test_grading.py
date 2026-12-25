"""Tests for GradingConfig and grading utilities."""
from __future__ import annotations

import numpy as np
import pytest

from synthed.simulation import grading
from synthed.simulation.grading import (
    GradingConfig,
    apply_relative_grading,
    check_dual_hurdle_pass,
    classify_outcome,
    normalize_t_scores,
)

# Settings and helpers that never reached a simulated grade (#186).
REMOVED_FIELDS = ("scale", "distribution", "dist_alpha", "dist_beta", "noise_std")
REMOVED_HELPERS = (
    "GradingScale", "piecewise_gpa", "convert_scale", "compute_grade", "sample_base_quality",
)


class TestGradingConfig:
    def test_default_values(self):
        cfg = GradingConfig()
        assert cfg.midterm_weight == 0.40
        assert cfg.final_weight == 0.60
        assert cfg.grade_floor == 0.45
        assert cfg.pass_threshold == 0.64
        assert cfg.distinction_threshold == 0.73
        assert cfg.late_penalty == 0.05
        assert cfg.dual_hurdle is False
        assert cfg.exam_eligibility_threshold is None

    def test_weights_must_sum_to_one(self):
        with pytest.raises(ValueError, match="must sum to 1.0"):
            GradingConfig(midterm_weight=0.50, final_weight=0.60)

    def test_midterm_components_must_sum_to_one(self):
        with pytest.raises(ValueError, match="must sum to 1.0"):
            GradingConfig(midterm_components={"exam": 0.3, "assignment": 0.3})

    def test_invalid_component_key_raises(self):
        with pytest.raises(ValueError, match="Invalid midterm_components"):
            GradingConfig(midterm_components={"project": 0.5, "exam": 0.5})

    def test_threshold_ordering(self):
        with pytest.raises(ValueError, match="distinction_threshold.*pass_threshold"):
            GradingConfig(pass_threshold=0.90, distinction_threshold=0.50)

    def test_numeric_range_validation(self):
        with pytest.raises(ValueError):
            GradingConfig(grade_floor=1.5)

    def test_corporate_exam_only(self):
        cfg = GradingConfig(
            midterm_weight=0.0, final_weight=1.0,
            midterm_components={}, assessment_mode="exam_only",
        )
        assert cfg.final_weight == 1.0

    def test_continuous_no_final(self):
        cfg = GradingConfig(
            midterm_weight=1.0, final_weight=0.0,
            assessment_mode="continuous",
        )
        assert cfg.midterm_weight == 1.0

    def test_frozen(self):
        cfg = GradingConfig()
        with pytest.raises(AttributeError):
            cfg.grade_floor = 0.5

    def test_relative_grading_method_accepted(self):
        cfg = GradingConfig(grading_method="relative")
        assert cfg.grading_method == "relative"

    def test_invalid_grading_method_rejected(self):
        with pytest.raises(ValueError, match="Invalid grading_method"):
            GradingConfig(grading_method="curved")

    def test_dual_hurdle_requires_thresholds(self):
        with pytest.raises(ValueError, match="component_pass_thresholds"):
            GradingConfig(dual_hurdle=True)

    def test_float_tolerance_for_weights(self):
        """Independently set float weights should not crash on precision."""
        cfg = GradingConfig(midterm_weight=0.3, final_weight=0.7)
        assert cfg.midterm_weight == 0.3


class TestSettingsWithoutEffectAreRemoved:
    """GradingConfig offers no setting that the simulation ignores (#186)."""

    def test_fields_are_gone(self):
        from dataclasses import fields

        assert {f.name for f in fields(GradingConfig)} & set(REMOVED_FIELDS) == set()

    @pytest.mark.parametrize(("name", "value"), [
        ("scale", 4), ("distribution", "uniform"), ("dist_alpha", 0.2), ("dist_beta", 0.8),
        ("noise_std", 0.5),
    ])
    def test_passing_a_removed_setting_fails(self, name, value):
        with pytest.raises(TypeError, match=name):
            GradingConfig(**{name: value})

    @pytest.mark.parametrize("name", REMOVED_HELPERS)
    def test_helpers_are_gone(self, name):
        assert not hasattr(grading, name)

    def test_every_field_is_read_outside_its_own_validation(self):
        """A field that only __post_init__ touches cannot change a result.

        This matches attribute names only, so it is a lower bound: a field read
        for a label, or in a function that nothing calls, still counts as read.
        """
        import ast
        from dataclasses import fields
        from pathlib import Path

        import synthed

        read: set[str] = set()
        for path in Path(synthed.__file__).parent.rglob("*.py"):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            skipped = {
                id(node)
                for function in ast.walk(tree)
                if isinstance(function, ast.FunctionDef) and function.name == "__post_init__"
                for node in ast.walk(function)
            }
            read |= {
                node.attr for node in ast.walk(tree)
                if isinstance(node, ast.Attribute) and isinstance(node.ctx, ast.Load)
                and id(node) not in skipped
            }
        assert [f.name for f in fields(GradingConfig) if f.name not in read] == []


class TestClassifyOutcome:
    def test_distinction(self):
        assert classify_outcome(0.90, GradingConfig()) == "Distinction"

    def test_pass(self):
        assert classify_outcome(0.68, GradingConfig()) == "Pass"

    def test_fail(self):
        assert classify_outcome(0.30, GradingConfig()) == "Fail"

    def test_boundary_pass(self):
        assert classify_outcome(0.64, GradingConfig()) == "Pass"

    def test_boundary_fail(self):
        assert classify_outcome(0.63, GradingConfig()) == "Fail"

    def test_custom_thresholds(self):
        cfg = GradingConfig(pass_threshold=0.50, distinction_threshold=0.90)
        assert classify_outcome(0.45, cfg) == "Fail"
        assert classify_outcome(0.50, cfg) == "Pass"
        assert classify_outcome(0.90, cfg) == "Distinction"


class TestRelativeGrading:
    def test_mean_50(self):
        adjusted = apply_relative_grading([30.0, 50.0, 70.0, 90.0, 60.0])
        assert abs(np.mean(adjusted) - 50.0) < 0.5

    def test_preserves_order(self):
        adjusted = apply_relative_grading([20.0, 40.0, 60.0, 80.0])
        assert adjusted[0] < adjusted[1] < adjusted[2] < adjusted[3]

    def test_single_student(self):
        assert apply_relative_grading([75.0]) == [50.0]

    def test_identical_scores(self):
        assert all(s == 50.0 for s in apply_relative_grading([60.0, 60.0, 60.0]))

    def test_uses_population_std(self):
        """ddof=0: population std (cohort is the population)."""
        scores = [40.0, 60.0]
        adjusted = apply_relative_grading(scores)
        assert len(adjusted) == 2
        # With ddof=0: std=10.0, T = 50 + 10*(x-50)/10 → [40.0, 60.0]
        # With ddof=1: std=14.14, T ≈ [42.93, 57.07]
        assert abs(adjusted[0] - 40.0) < 0.01  # confirms ddof=0


class TestNormalizeTScores:
    def test_normalize_t_scores_basic(self):
        assert normalize_t_scores([0, 50, 100]) == [0.0, 0.5, 1.0]

    def test_normalize_t_scores_empty(self):
        assert normalize_t_scores([]) == []


class TestDualHurdle:
    def test_dual_hurdle_check(self):
        cfg = GradingConfig(
            dual_hurdle=True,
            component_pass_thresholds={"midterm": 0.30, "final": 0.40},
        )
        assert check_dual_hurdle_pass(cfg, 0.35, 0.50) is True
        assert check_dual_hurdle_pass(cfg, 0.25, 0.50) is False  # midterm fail
        assert check_dual_hurdle_pass(cfg, 0.35, 0.35) is False  # final fail

    @pytest.mark.parametrize("thresholds,midterm,final,passes", [
        ({"midterm": 0.0}, None, 0.50, False),
        ({"final": 0.0}, 0.35, None, False),
        ({"final": 0.40}, None, 0.50, True),
        ({"midterm": 0.0}, 0.0, None, True),
    ])
    def test_dual_hurdle_missing_value_fails_only_where_required(
        self, thresholds, midterm, final, passes,
    ):
        cfg = GradingConfig(dual_hurdle=True, component_pass_thresholds=thresholds)
        assert check_dual_hurdle_pass(cfg, midterm, final) is passes
