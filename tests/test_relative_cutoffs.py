"""Relative grading compares t-scores with cut-offs chosen by the class mean."""

from __future__ import annotations

import json
from dataclasses import replace

import pytest

from synthed.dashboard.config_bridge import config_to_dict, dict_to_config
from synthed.pipeline_config import PipelineConfig
from synthed.simulation.course_grading import assign_course_outcomes
from synthed.simulation.grading import (
    GradingConfig,
    assign_outcomes,
    classify_t_score,
    relative_cutoffs,
)
from synthed.simulation.state import CourseAssessmentRecord, SimulationState

_RELATIVE = GradingConfig(assessment_mode="exam_only", grading_method="relative")


class TestTable:
    # Lower limit of the class mean, then the CC and AA limits of the source tables.
    @pytest.mark.parametrize(("class_mean", "expected"), [
        (1.0, (37.0, 57.0)), (0.80, (37.0, 57.0)), (0.7999, (39.0, 59.0)), (0.70, (39.0, 59.0)),
        (0.625, (41.0, 61.0)), (0.575, (43.0, 63.0)), (0.525, (45.0, 65.0)),
        (0.475, (47.0, 67.0)), (0.425, (49.0, 69.0)), (0.4249, (51.0, 71.0)), (0.0, (51.0, 71.0)),
    ])
    def test_default_row_is_chosen_by_the_class_mean(self, class_mean, expected):
        assert relative_cutoffs(GradingConfig(), class_mean) == expected

    @pytest.mark.parametrize(("t_score", "expected"), [
        (46.99, "Fail"), (47.0, "Pass"), (66.99, "Pass"), (67.0, "Distinction"),
    ])
    def test_cutoffs_are_inclusive(self, t_score, expected):
        assert classify_t_score(t_score, (47.0, 67.0)) == expected

    @pytest.mark.parametrize(("table", "message"), [
        ((), "at least one row"),
        ((0, 47, 67), "sequence of rows"),
        (None, "sequence of rows"),
        (((0, 40),), "three numbers"),
        (((0, 60, 40),), "0 <= pass < distinction <= 100"),
        (((0, 40, 40),), "0 <= pass < distinction <= 100"),
        (((0, 40, 101),), "0 <= pass < distinction <= 100"),
        (((0, float("nan"), 60),), "finite"),
        (((10, 40, 60),), "last row must start at 0"),
        (((0, 40, 60), (50, 30, 50)), "strictly descending"),
        (((50, 40, 60), (50, 30, 50), (0, 45, 65)), "strictly descending"),
        (((101, 40, 60), (0, 45, 65)), "outside"),
    ])
    def test_invalid_table_is_rejected(self, table, message):
        with pytest.raises(ValueError, match=message):
            GradingConfig(relative_cutoff_table=table)

    def test_table_survives_every_configuration_round_trip(self):
        config = PipelineConfig(grading_config=GradingConfig(
            relative_cutoff_table=((60, 40, 55), (0, 50, 70)),
        ))
        via_json = PipelineConfig.from_dict(json.loads(json.dumps(config.to_dict())))
        assert via_json.grading_config == config.grading_config
        assert dict_to_config(config_to_dict(config)).grading_config == config.grading_config

    def test_configuration_saved_without_the_table_gets_the_default(self):
        raw = PipelineConfig().to_dict()
        del raw["grading_config"]["relative_cutoff_table"]
        assert PipelineConfig.from_dict(raw).grading_config == GradingConfig()


def _state(sid, final):
    return SimulationState(
        sid, final_score=final, gpa_count=1, courses_enrolled=("A",),
        final_courses_expected=("A",), final_scores_by_course={"A": final},
        course_records={"A": CourseAssessmentRecord(midterm_expected=True, midterm_score=0.5)},
    )


def _outcomes(finals, config):
    """Outcomes of one group, graded as a student cohort and as a course cohort."""
    states = {f"s{i}": _state(f"s{i}", final) for i, final in enumerate(finals)}
    assign_outcomes(states, config)
    assign_course_outcomes(states, config)
    student = [s.outcome for s in states.values()]
    assert student == [s.course_outcomes["A"].outcome for s in states.values()]
    return student


class TestClassification:
    # t-scores 37.75, 50 and 62.25 at every level.
    _SPREAD = (0.0, 0.1, 0.2)

    @pytest.mark.parametrize(("level", "expected"), [
        # Transcript mean 0.45 + 0.55 * 0.8 = 0.89: row 80+, limits 37 and 57.
        (0.7, ["Pass", "Pass", "Distinction"]),
        # Transcript mean 0.505: row 47.5+, limits 47 and 67.
        (0.0, ["Fail", "Pass", "Pass"]),
    ])
    def test_same_spread_is_judged_by_the_class_mean(self, level, expected):
        finals = [level + step for step in self._SPREAD]
        assert _outcomes(finals, _RELATIVE) == expected

    def test_tie_with_a_cutoff_passes_despite_float_rounding(self):
        # Transcript mean 56.55: limits 45 and 65. The four equal grades have an
        # exact t-score of 45, which floating point puts just below it.
        assert _outcomes((0.2, 0.2, 0.25, 0.2, 0.2), _RELATIVE) == [
            "Pass", "Pass", "Distinction", "Pass", "Pass",
        ]

    def test_weak_class_needs_more_than_the_mean(self):
        # Without a floor the class mean is 0.1: limits 51 and 71.
        assert _outcomes(self._SPREAD, replace(_RELATIVE, grade_floor=0.0)) == [
            "Fail", "Fail", "Pass",
        ]

    def test_absolute_thresholds_do_not_decide_relative_results(self):
        config = replace(_RELATIVE, pass_threshold=0.98, distinction_threshold=0.99)
        assert _outcomes((0.7, 0.8, 0.9), config) == ["Pass", "Pass", "Distinction"]

    def test_fallback_uses_the_absolute_thresholds(self):
        config = replace(_RELATIVE, pass_threshold=0.98, distinction_threshold=0.99)
        assert _outcomes((0.9, 0.9), config) == ["Fail", "Fail"]

    def test_table_does_not_affect_absolute_grading(self):
        config = replace(_RELATIVE, grading_method="absolute")
        other = replace(config, relative_cutoff_table=((0, 1, 2),))
        finals = (0.1, 0.4, 0.9)
        assert _outcomes(finals, config) == _outcomes(finals, other) == [
            "Fail", "Pass", "Distinction",
        ]
