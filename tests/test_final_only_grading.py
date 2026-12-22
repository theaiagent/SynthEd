"""Final-only grading and the evidence a required midterm needs."""
from dataclasses import replace
from unittest.mock import patch
import pytest
from synthed.agents.persona import StudentPersona
from synthed.simulation.engine import SimulationEngine
from synthed.simulation.environment import Course, ODLEnvironment
from synthed.simulation.grading import (
    GradingConfig, _compute_midterm_aggregate, assign_outcomes,
)
from synthed.simulation.state import SimulationState

@pytest.mark.parametrize("policy", ["zero", "redistribute"])
@pytest.mark.parametrize("method", ["absolute", "relative"])
def test_final_only_and_required_midterm(policy, method):
    cfg = GradingConfig(assessment_mode="exam_only", midterm_weight=0.0,
                        final_weight=1.0, missing_policy=policy,
                        grading_method=method, grade_floor=0.0,
                        pass_threshold=0.5, distinction_threshold=0.75)
    states = {"a": SimulationState(student_id="a", final_score=0.8, gpa_count=1),
              "b": SimulationState(student_id="b", final_score=0.2, gpa_count=1)}
    with patch("synthed.simulation.grading._compute_midterm_aggregate",
               side_effect=AssertionError("unused midterm requested")):
        assign_outcomes(states, cfg)
    assert states["a"].outcome == ("Distinction" if method == "absolute" else "Pass")
    assert states["b"].outcome == "Fail"
    assert states["a"].semester_grade == pytest.approx(0.8)
    for required in (replace(cfg, dual_hurdle=True,
                             component_pass_thresholds={"midterm": 0.0}),
                     replace(cfg, exam_eligibility_threshold=0.0)):
        fresh = SimulationState(student_id="s", final_score=0.8, gpa_count=1)
        assign_outcomes({"s": fresh}, required)
        assert fresh.outcome == "Fail"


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


def _state(student_id="s", final_score=0.8, **fields) -> SimulationState:
    return SimulationState(
        student_id=student_id, final_score=final_score, gpa_count=1, **fields,
    )


@pytest.mark.parametrize("policy", ["zero", "redistribute"])
@pytest.mark.parametrize("method", ["absolute", "relative"])
def test_engine_grades_a_final_that_precedes_the_midterm(policy, method):
    course = Course(id="FINAL", name="Final only", has_forum=False,
                    assignment_weeks=[], midterm_week=7, final_week=1)
    cfg = GradingConfig(assessment_mode="exam_only", midterm_weight=0.0, final_weight=1.0,
                        missing_policy=policy, grading_method=method)
    engine = SimulationEngine(ODLEnvironment(courses=[course]), seed=42, grading_config=cfg)

    _, states, _ = engine.run([StudentPersona(id="s", enrolled_courses=1)], weeks=1)

    assert states["s"].midterm_exam_scores == []
    assert states["s"].final_score == pytest.approx(0.568508716184278)
    assert states["s"].semester_grade == states["s"].final_score
    assert states["s"].outcome == "Distinction"


@pytest.mark.parametrize("policy", ["zero", "redistribute"])
@pytest.mark.parametrize("student_ids", [("a",), ("a", "b")])
def test_relative_fallback_grades_finals_absolutely(policy, student_ids):
    # The t-score of a single or tied final is 50, which would be a Fail.
    cfg = _final_only_config(grading_method="relative", missing_policy=policy)
    states = {sid: _state(sid) for sid in student_ids}

    assign_outcomes(states, cfg)

    assert {s.outcome for s in states.values()} == {"Distinction"}


@pytest.mark.parametrize("policy", ["zero", "redistribute"])
@pytest.mark.parametrize("method", ["absolute", "relative"])
@pytest.mark.parametrize("hurdle,outcome", [(0.9, "Fail"), (0.7, "Pass")])
def test_final_hurdle_alone_does_not_request_the_midterm(policy, method, hurdle, outcome):
    cfg = _final_only_config(
        grading_method=method, missing_policy=policy, grade_floor=0.0,
        pass_threshold=0.5, distinction_threshold=0.95,
        dual_hurdle=True, component_pass_thresholds={"final": hurdle},
    )
    states = {"higher": _state("higher", 0.8), "lower": _state("lower", 0.2)}

    with patch("synthed.simulation.grading._compute_midterm_aggregate",
               side_effect=AssertionError("unused midterm requested")):
        assign_outcomes(states, cfg)

    assert (states["higher"].outcome, states["lower"].outcome) == (outcome, "Fail")


@pytest.mark.parametrize("policy", ["zero", "redistribute"])
@pytest.mark.parametrize("method", ["absolute", "relative"])
@pytest.mark.parametrize("requirement", ["hurdle", "eligibility"])
@pytest.mark.parametrize("scores", [{}, {"assignment_scores": [1.0]}],
                         ids=["no_scores", "zero_weight_scores_only"])
def test_required_midterm_without_evidence_fails(policy, method, requirement, scores):
    # The higher final (t-score 60) would pass both methods without the requirement.
    cfg = _final_only_config(
        grading_method=method, missing_policy=policy, pass_threshold=0.55,
        **_MIDTERM_REQUIREMENTS[requirement],
    )
    states = {"higher": _state("higher", 0.9, **scores), "lower": _state("lower", 0.7, **scores)}

    assign_outcomes(states, cfg)

    assert {s.outcome for s in states.values()} == {"Fail"}


@pytest.mark.parametrize("policy", ["zero", "redistribute"])
@pytest.mark.parametrize("method", ["absolute", "relative"])
@pytest.mark.parametrize("requirement", ["hurdle", "eligibility"])
def test_real_zero_midterm_clears_a_requirement_below_the_floor(policy, method, requirement):
    cfg = _final_only_config(
        grading_method=method, missing_policy=policy, **_MIDTERM_REQUIREMENTS[requirement],
    )
    state = _state(midterm_exam_scores=[0.0])

    assign_outcomes({"s": state}, cfg)

    assert state.outcome == "Distinction"


@pytest.mark.parametrize("policy", ["zero", "redistribute"])
@pytest.mark.parametrize("method", ["absolute", "relative"])
def test_real_zero_midterm_does_not_waive_the_final_hurdle(policy, method):
    cfg = _final_only_config(
        grading_method=method, missing_policy=policy, dual_hurdle=True,
        component_pass_thresholds={"midterm": _THRESHOLD_BELOW_FLOOR, "final": 0.95},
    )
    state = _state(midterm_exam_scores=[0.0])

    assign_outcomes({"s": state}, cfg)

    assert state.outcome == "Fail"


@pytest.mark.parametrize("policy", ["zero", "redistribute"])
@pytest.mark.parametrize("method", ["absolute", "relative"])
@pytest.mark.parametrize("mode", ["exam_only", "continuous"])
def test_missing_required_final_fails(policy, method, mode):
    # Continuous mode still computes a grade, so only the hurdle can reject it.
    midterm_weight = 1.0 if mode == "continuous" else 0.0
    cfg = _final_only_config(
        assessment_mode=mode, midterm_weight=midterm_weight, final_weight=1.0 - midterm_weight,
        grading_method=method, missing_policy=policy,
        dual_hurdle=True, component_pass_thresholds={"final": 0.0},
    )
    state = _state(final_score=None, midterm_exam_scores=[1.0])

    assign_outcomes({"s": state}, cfg)

    assert state.outcome == "Fail"


@pytest.mark.parametrize("policy", ["zero", "redistribute"])
@pytest.mark.parametrize("method", ["absolute", "relative"])
@pytest.mark.parametrize("requirement", ["hurdle", "eligibility"])
def test_withdrawal_takes_precedence_over_a_missing_midterm(policy, method, requirement):
    cfg = _final_only_config(
        grading_method=method, missing_policy=policy, **_MIDTERM_REQUIREMENTS[requirement],
    )
    state = _state(has_dropped_out=True)

    assign_outcomes({"s": state}, cfg)

    assert state.outcome == "Withdrawn"


@pytest.mark.parametrize("policy", ["zero", "redistribute"])
def test_real_zero_score_is_midterm_evidence(policy):
    cfg = _final_only_config(missing_policy=policy)
    assert _compute_midterm_aggregate(_state(midterm_exam_scores=[0.0]), cfg) == 0.0


@pytest.mark.parametrize("policy", ["zero", "redistribute"])
def test_zero_weight_scores_are_not_midterm_evidence(policy):
    cfg = _final_only_config(missing_policy=policy)
    assert _compute_midterm_aggregate(_state(assignment_scores=[1.0]), cfg) is None


@pytest.mark.parametrize("policy", ["zero", "redistribute"])
@pytest.mark.parametrize("requirement", ["hurdle", "eligibility"])
@pytest.mark.parametrize("component", ["assignment", "forum"])
def test_assignment_or_forum_score_is_midterm_evidence(policy, requirement, component):
    cfg = _final_only_config(
        midterm_components={"exam": 0.5, "assignment": 0.3, "forum": 0.2},
        missing_policy=policy, **_MIDTERM_REQUIREMENTS[requirement],
    )
    state = _state(**{f"{component}_scores": [0.0]})

    assign_outcomes({"s": state}, cfg)

    assert state.outcome == "Distinction"


@pytest.mark.parametrize("method", ["absolute", "relative"])
def test_thresholds_are_ignored_while_dual_hurdle_is_off(method):
    cfg = _final_only_config(
        grading_method=method, grade_floor=0.0, pass_threshold=0.5,
        distinction_threshold=0.95, dual_hurdle=False,
        component_pass_thresholds={"midterm": 0.9, "final": 0.9},
    )
    states = {"higher": _state("higher", 0.8), "lower": _state("lower", 0.2)}

    assign_outcomes(states, cfg)

    assert (states["higher"].outcome, states["lower"].outcome) == ("Pass", "Fail")


@pytest.mark.parametrize("policy,outcome", [("zero", "Fail"), ("redistribute", "Distinction")])
def test_midterm_hurdle_follows_the_missing_policy_for_an_empty_component(policy, outcome):
    # One of two equal components is empty: 0.5 under "zero", 1.0 under "redistribute".
    cfg = _final_only_config(
        midterm_components={"exam": 0.5, "assignment": 0.5}, missing_policy=policy,
        grade_floor=0.0, dual_hurdle=True, component_pass_thresholds={"midterm": 0.6},
    )
    state = _state(midterm_exam_scores=[1.0])

    assign_outcomes({"s": state}, cfg)

    assert state.outcome == outcome


@pytest.mark.parametrize("n_total,outcome", [(2, "Distinction"), (4, "Fail")])
def test_midterm_hurdle_counts_unsubmitted_assignments(n_total, outcome):
    # Two 0.8 submissions: 0.8 of two assignments, 0.4 of four.
    cfg = _final_only_config(
        midterm_components={"assignment": 1.0}, grade_floor=0.0,
        dual_hurdle=True, component_pass_thresholds={"midterm": 0.6},
    )
    state = _state(assignment_scores=[0.8, 0.8], n_total_assignments=n_total)

    assign_outcomes({"s": state}, cfg)

    assert state.outcome == outcome
