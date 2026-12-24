"""Final-only grading and the evidence a required midterm needs."""
from dataclasses import replace

import pytest

from synthed.agents.persona import StudentPersona
from synthed.simulation.course_grading import assign_course_outcomes
from synthed.simulation.engine import SimulationEngine
from synthed.simulation.environment import Course, ODLEnvironment
from synthed.simulation.grading import GradingConfig
from synthed.simulation.state import CourseAssessmentRecord, SimulationState

_FLOOR = 0.45
# Below the floor: a missing midterm counted as zero would clear it.
_THRESHOLD_BELOW_FLOOR = 0.4
_MIDTERM_REQUIREMENTS = {
    "hurdle": {"dual_hurdle": True,
               "component_pass_thresholds": {"midterm": _THRESHOLD_BELOW_FLOOR}},
    "eligibility": {"exam_eligibility_threshold": _THRESHOLD_BELOW_FLOOR},
}


def _final_only_config(**changes) -> GradingConfig:
    base = GradingConfig(
        assessment_mode="exam_only", midterm_weight=0.0, final_weight=1.0,
        midterm_components={"exam": 1.0, "assignment": 0.0}, grade_floor=_FLOOR,
    )
    return replace(base, **changes)


def _state(student_id="s", final_score=0.8, *, dropped=False, **evidence) -> SimulationState:
    """One student in one course that offers every component."""
    record = CourseAssessmentRecord(**{
        "midterm_expected": True, "assignments_due": 1, "has_forum": True, **evidence,
    })
    return SimulationState(
        student_id, has_dropped_out=dropped, courses_enrolled=("A",),
        final_courses_expected=("A",), course_records={"A": record},
        final_scores_by_course={} if final_score is None else {"A": final_score},
    )


def _outcomes(cfg, *states) -> list[str | None]:
    assign_course_outcomes({s.student_id: s for s in states}, cfg)
    return [s.course_outcomes["A"].outcome for s in states]


@pytest.mark.parametrize("policy", ["zero", "redistribute"])
@pytest.mark.parametrize("method", ["absolute", "relative"])
def test_final_only_needs_no_midterm_unless_one_is_required(policy, method):
    cfg = GradingConfig(assessment_mode="exam_only", midterm_weight=0.0,
                        final_weight=1.0, missing_policy=policy,
                        grading_method=method, grade_floor=0.0,
                        pass_threshold=0.5, distinction_threshold=0.75)
    higher, lower = _state("a", 0.8), _state("b", 0.2)
    assert _outcomes(cfg, higher, lower) == [
        "Distinction" if method == "absolute" else "Pass", "Fail",
    ]
    assert higher.course_outcomes["A"].grade == pytest.approx(0.8)
    for required in (replace(cfg, dual_hurdle=True,
                             component_pass_thresholds={"midterm": 0.0}),
                     replace(cfg, exam_eligibility_threshold=0.0)):
        assert _outcomes(required, _state()) == ["Fail"]


@pytest.mark.parametrize("policy", ["zero", "redistribute"])
@pytest.mark.parametrize("method", ["absolute", "relative"])
def test_engine_grades_a_course_that_has_only_a_final(policy, method):
    course = Course(id="FINAL", name="Final only", has_forum=False,
                    assignment_weeks=[], midterm_week=0, final_week=1)
    cfg = GradingConfig(assessment_mode="exam_only", midterm_weight=0.0, final_weight=1.0,
                        missing_policy=policy, grading_method=method)
    engine = SimulationEngine(ODLEnvironment(courses=[course]), seed=42, grading_config=cfg)

    _, states, _ = engine.run([StudentPersona(id="s", enrolled_courses=1)], weeks=1)

    assert states["s"].course_records["FINAL"].midterm_score is None
    result = states["s"].course_outcomes["FINAL"]
    assert result.grade == states["s"].final_scores_by_course["FINAL"]
    assert result.outcome == "Distinction"


@pytest.mark.parametrize("student_ids", [("a",), ("a", "b")])
def test_relative_fallback_grades_finals_absolutely(student_ids):
    # The t-score of a single or tied final is 50, which would be a Fail.
    cfg = _final_only_config(grading_method="relative", missing_policy="redistribute")
    assert set(_outcomes(cfg, *(_state(sid) for sid in student_ids))) == {"Distinction"}


@pytest.mark.parametrize("method", ["absolute", "relative"])
@pytest.mark.parametrize("hurdle,outcome", [(0.9, "Fail"), (0.7, "Pass")])
def test_final_hurdle_alone_does_not_request_the_midterm(method, hurdle, outcome):
    cfg = _final_only_config(
        grading_method=method, missing_policy="redistribute", grade_floor=0.0,
        pass_threshold=0.5, distinction_threshold=0.95,
        dual_hurdle=True, component_pass_thresholds={"final": hurdle},
    )
    assert _outcomes(cfg, _state("higher", 0.8), _state("lower", 0.2)) == [outcome, "Fail"]


@pytest.mark.parametrize("requirement,method", [
    ("hurdle", "absolute"), ("hurdle", "relative"), ("eligibility", "absolute"),
])
@pytest.mark.parametrize("scores", [{}, {"assignment_scores": [1.0]}],
                         ids=["no_scores", "zero_weight_scores_only"])
def test_required_midterm_without_evidence_fails(requirement, method, scores):
    # The higher final (t-score 60) would pass both methods without the requirement.
    # "zero" is the policy that used to let the grade floor clear the rule.
    cfg = _final_only_config(
        grading_method=method, missing_policy="zero", pass_threshold=0.55,
        **_MIDTERM_REQUIREMENTS[requirement],
    )
    states = (_state("higher", 0.9, **scores), _state("lower", 0.7, **scores))
    assert _outcomes(cfg, *states) == ["Fail", "Fail"]


@pytest.mark.parametrize("policy", ["zero", "redistribute"])
@pytest.mark.parametrize("requirement", ["hurdle", "eligibility"])
def test_real_zero_midterm_clears_a_requirement_below_the_floor(requirement, policy):
    cfg = _final_only_config(missing_policy=policy, **_MIDTERM_REQUIREMENTS[requirement])
    assert _outcomes(cfg, _state(midterm_score=0.0)) == ["Distinction"]


def test_real_zero_midterm_does_not_waive_the_final_hurdle():
    cfg = _final_only_config(
        dual_hurdle=True,
        component_pass_thresholds={"midterm": _THRESHOLD_BELOW_FLOOR, "final": 0.95},
    )
    assert _outcomes(cfg, _state(midterm_score=0.0)) == ["Fail"]


@pytest.mark.parametrize("mode", ["exam_only", "continuous"])
def test_missing_required_final_fails(mode):
    # Continuous mode still computes a grade, so only the hurdle can reject it.
    midterm_weight = 1.0 if mode == "continuous" else 0.0
    cfg = _final_only_config(
        assessment_mode=mode, midterm_weight=midterm_weight, final_weight=1.0 - midterm_weight,
        dual_hurdle=True, component_pass_thresholds={"final": 0.0},
    )
    assert _outcomes(cfg, _state(final_score=None, midterm_score=1.0)) == ["Fail"]


def test_withdrawal_takes_precedence_over_a_missing_midterm():
    cfg = _final_only_config(
        exam_eligibility_threshold=_THRESHOLD_BELOW_FLOOR, dual_hurdle=True,
        component_pass_thresholds={"midterm": _THRESHOLD_BELOW_FLOOR},
    )
    assert _outcomes(cfg, _state(dropped=True)) == ["Withdrawn"]


@pytest.mark.parametrize("requirement", ["hurdle", "eligibility"])
@pytest.mark.parametrize("component", ["assignment", "forum"])
def test_assignment_or_forum_score_is_midterm_evidence(requirement, component):
    cfg = _final_only_config(
        midterm_components={"exam": 0.5, "assignment": 0.3, "forum": 0.2},
        **_MIDTERM_REQUIREMENTS[requirement],
    )
    assert _outcomes(cfg, _state(**{f"{component}_scores": [0.0]})) == ["Distinction"]


def test_thresholds_are_ignored_while_dual_hurdle_is_off():
    cfg = _final_only_config(
        grading_method="relative", grade_floor=0.0, pass_threshold=0.5,
        distinction_threshold=0.95, dual_hurdle=False,
        component_pass_thresholds={"midterm": 0.9, "final": 0.9},
    )
    assert _outcomes(cfg, _state("higher", 0.8), _state("lower", 0.2)) == ["Pass", "Fail"]


@pytest.mark.parametrize("policy,outcome", [("zero", "Fail"), ("redistribute", "Distinction")])
def test_midterm_hurdle_follows_the_missing_policy_for_an_empty_component(policy, outcome):
    # One of two equal components is empty: 0.5 under "zero", 1.0 under "redistribute".
    cfg = _final_only_config(
        midterm_components={"exam": 0.5, "assignment": 0.5}, missing_policy=policy,
        grade_floor=0.0, dual_hurdle=True, component_pass_thresholds={"midterm": 0.6},
    )
    assert _outcomes(cfg, _state(midterm_score=1.0)) == [outcome]


@pytest.mark.parametrize("n_total,outcome", [(2, "Distinction"), (4, "Fail")])
def test_midterm_hurdle_counts_unsubmitted_assignments(n_total, outcome):
    # Two 0.8 submissions: 0.8 of two assignments, 0.4 of four.
    cfg = _final_only_config(
        midterm_components={"assignment": 1.0}, grade_floor=0.0,
        dual_hurdle=True, component_pass_thresholds={"midterm": 0.6},
    )
    assert _outcomes(cfg, _state(assignment_scores=[0.8, 0.8], assignments_due=n_total)) == [outcome]
