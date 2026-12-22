"""Continuous grading returns the full weighted component aggregate."""
from dataclasses import asdict, replace
import pytest
from synthed.simulation.grading import (
    GradingConfig, assign_outcomes, calculate_semester_grade,
)
from synthed.simulation.state import SimulationState

@pytest.mark.parametrize("weights", [(0.4, 0.6), (1.0, 0.0), (0.0, 1.0)])
@pytest.mark.parametrize("policy", ["zero", "redistribute"])
def test_continuous_full_aggregate_preserves_config(weights, policy):
    cfg = GradingConfig(assessment_mode="continuous", midterm_weight=weights[0],
                        final_weight=weights[1], missing_policy=policy)
    before = asdict(cfg)
    state = SimulationState(student_id="s", midterm_exam_scores=[1.0],
                            assignment_scores=[1.0], forum_scores=[1.0],
                            n_total_assignments=1, n_total_forums=1, gpa_count=2)
    assign_outcomes({"s": state}, cfg)
    assert state.semester_grade == pytest.approx(1.0)
    assert state.outcome == "Distinction"
    assert asdict(cfg) == before
    for final in (None, 0.0, 1.0):
        assert calculate_semester_grade(cfg, [1.0], [1.0], [1.0], final, 1, 1) == 1.0

@pytest.mark.parametrize("policy, expected", [("zero", 0.5), ("redistribute", 1.0)])
def test_continuous_missing_component_policy(policy, expected):
    cfg = GradingConfig(assessment_mode="continuous", missing_policy=policy)
    assert calculate_semester_grade(cfg, [1.0], [], [], None) == pytest.approx(expected)

def test_mixed_weights_are_preserved():
    cfg = GradingConfig(midterm_components={"exam": 1.0})
    assert calculate_semester_grade(cfg, [0.8], [], [], 0.2) == pytest.approx(0.44)


@pytest.mark.parametrize("gpa_count", [0, 1], ids=["no_work", "only_a_final"])
@pytest.mark.parametrize("policy, expected", [("zero", 0.0), ("redistribute", None)])
def test_continuous_without_component_scores_fails(policy, expected, gpa_count):
    cfg = GradingConfig(assessment_mode="continuous", missing_policy=policy)
    final_score = 1.0 if gpa_count else None
    state = SimulationState(student_id="s", final_score=final_score, gpa_count=gpa_count)

    assign_outcomes({"s": state}, cfg)

    assert calculate_semester_grade(cfg, [], [], [], final_score) == expected
    assert state.outcome == "Fail"


@pytest.mark.parametrize("policy", ["zero", "redistribute"])
def test_continuous_counts_unsubmitted_assignments(policy):
    cfg = GradingConfig(assessment_mode="continuous", missing_policy=policy,
                        midterm_components={"assignment": 1.0})
    grade = calculate_semester_grade(cfg, [], [0.8, 0.8], [], None, n_total_assignments=4)
    assert grade == pytest.approx(0.4)


def test_outer_weights_apply_again_after_switching_to_mixed():
    continuous = GradingConfig(assessment_mode="continuous", midterm_components={"exam": 1.0})
    mixed = replace(continuous, assessment_mode="mixed")

    assert calculate_semester_grade(continuous, [0.8], [], [], 0.2) == pytest.approx(0.8)
    assert (mixed.midterm_weight, mixed.final_weight) == (0.4, 0.6)
    assert calculate_semester_grade(mixed, [0.8], [], [], 0.2) == pytest.approx(0.44)


@pytest.mark.parametrize("policy", ["zero", "redistribute"])
def test_final_hurdle_still_fails_a_continuous_student_without_a_final(policy):
    cfg = GradingConfig(assessment_mode="continuous", missing_policy=policy,
                        midterm_components={"exam": 1.0},
                        dual_hurdle=True, component_pass_thresholds={"final": 0.5})
    state = SimulationState(student_id="s", midterm_exam_scores=[0.9], gpa_count=1)

    assign_outcomes({"s": state}, cfg)

    assert state.semester_grade == pytest.approx(0.9)
    assert state.outcome == "Fail"


def test_exam_only_ignores_default_outer_weights():
    cfg = GradingConfig(assessment_mode="exam_only")
    assert calculate_semester_grade(cfg, [1.0], [1.0], [1.0], 0.7, 1, 1) == pytest.approx(0.7)


@pytest.mark.parametrize("policy", ["zero", "redistribute"])
@pytest.mark.parametrize("component", ["assignment", "forum"])
def test_continuous_outcome_counts_unsubmitted_work_from_the_state(policy, component):
    cfg = GradingConfig(assessment_mode="continuous", missing_policy=policy,
                        midterm_components={component: 1.0})
    state = SimulationState(student_id="s", gpa_count=2, **{
        f"{component}_scores": [0.8, 0.8], f"n_total_{component}s": 4,
    })

    assign_outcomes({"s": state}, cfg)

    assert state.semester_grade == pytest.approx(0.4)
