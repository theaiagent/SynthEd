"""Continuous grading gives each course its full weighted component aggregate."""
from dataclasses import asdict, replace

import pytest

from synthed.simulation.course_grading import assign_course_outcomes
from synthed.simulation.grading import GradingConfig
from synthed.simulation.state import CourseAssessmentRecord, CourseOutcome, SimulationState


def _grade(cfg, *, final=None, **evidence) -> CourseOutcome:
    """Grade one course that offers a midterm, assignments, a forum and a final."""
    record = CourseAssessmentRecord(**{
        "midterm_expected": True, "assignments_due": 1, "has_forum": True, **evidence,
    })
    state = SimulationState(
        "s", courses_enrolled=("A",), final_courses_expected=("A",),
        final_scores_by_course={} if final is None else {"A": final},
        course_records={"A": record},
    )
    assign_course_outcomes({"s": state}, cfg)
    return state.course_outcomes["A"]


@pytest.mark.parametrize("weights", [(0.4, 0.6), (1.0, 0.0), (0.0, 1.0)])
@pytest.mark.parametrize("policy", ["zero", "redistribute"])
@pytest.mark.parametrize("final", [None, 0.0, 1.0])
def test_full_aggregate_ignores_outer_weights_and_the_final(weights, policy, final):
    cfg = GradingConfig(assessment_mode="continuous", midterm_weight=weights[0],
                        final_weight=weights[1], missing_policy=policy)
    before = asdict(cfg)

    result = _grade(cfg, final=final, midterm_score=1.0, assignment_scores=[1.0], forum_scores=[1.0])

    assert result.grade == pytest.approx(1.0)
    assert result.outcome == "Distinction"
    assert asdict(cfg) == before


@pytest.mark.parametrize("policy, expected", [("zero", 0.5), ("redistribute", 1.0)])
def test_missing_component_policy(policy, expected):
    cfg = GradingConfig(assessment_mode="continuous", missing_policy=policy)
    assert _grade(cfg, midterm_score=1.0).grade == pytest.approx(expected)


@pytest.mark.parametrize("final", [None, 1.0], ids=["no_work", "only_a_final"])
@pytest.mark.parametrize("policy, grade", [("zero", 0.0), ("redistribute", None)])
def test_course_without_component_scores_fails(policy, grade, final):
    cfg = GradingConfig(assessment_mode="continuous", missing_policy=policy)
    result = _grade(cfg, final=final)
    assert result.grade == grade
    assert result.outcome == "Fail"


def test_outer_weights_apply_again_after_switching_to_mixed():
    continuous = GradingConfig(assessment_mode="continuous", midterm_components={"exam": 1.0})
    mixed = replace(continuous, assessment_mode="mixed")

    assert _grade(continuous, final=0.2, midterm_score=0.8).grade == pytest.approx(0.8)
    assert (mixed.midterm_weight, mixed.final_weight) == (0.4, 0.6)
    assert _grade(mixed, final=0.2, midterm_score=0.8).grade == pytest.approx(0.44)


def test_final_hurdle_still_fails_a_course_without_a_final_score():
    cfg = GradingConfig(assessment_mode="continuous", midterm_components={"exam": 1.0},
                        dual_hurdle=True, component_pass_thresholds={"final": 0.5})
    result = _grade(cfg, midterm_score=0.9)
    assert result.grade == pytest.approx(0.9)
    assert result.outcome == "Fail"


def test_exam_only_ignores_default_outer_weights():
    cfg = GradingConfig(assessment_mode="exam_only")
    result = _grade(cfg, final=0.7, midterm_score=1.0, assignment_scores=[1.0], forum_scores=[1.0])
    assert result.grade == pytest.approx(0.7)


def test_unsubmitted_assignments_lower_the_grade():
    cfg = GradingConfig(assessment_mode="continuous", midterm_components={"assignment": 1.0})
    result = _grade(cfg, assignments_due=4, assignment_scores=[0.8, 0.8])
    assert result.grade == pytest.approx(0.4)
