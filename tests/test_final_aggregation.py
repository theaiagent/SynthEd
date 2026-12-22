"""Per-course final scores and their equally weighted semester aggregate."""

from __future__ import annotations

import math
from unittest.mock import Mock

import pytest

from synthed.agents.factory import StudentFactory
from synthed.agents.persona import StudentPersona
from synthed.simulation.engine import SimulationEngine
from synthed.simulation.engine_config import EngineConfig
from synthed.simulation.environment import Course, ODLEnvironment
from synthed.simulation.grading import (
    GradingConfig, aggregate_final_score, assign_outcomes, calculate_semester_grade,
)
from synthed.simulation.semester import SemesterCarryOverConfig, _build_state_overrides
from synthed.simulation.state import SimulationState

_SEEDS = (42, 7, 123)
_POLICIES = ("zero", "redistribute")
_SHORT_TERM_WEEKS = 3
# Every student sits every exam / no student sits any exam.
_ALWAYS_SIT = EngineConfig(_EXAM_TAKE_HIGH_ENG_PROB=1.0, _EXAM_TAKE_ENG_THRESHOLD=0.0)
_NEVER_SIT = EngineConfig(_EXAM_TAKE_HIGH_ENG_PROB=0.0, _EXAM_TAKE_ENG_THRESHOLD=0.0)


def _course(course_id: str, final_week: int = _SHORT_TERM_WEEKS, midterm_week: int = 1) -> Course:
    return Course(
        id=course_id, name=course_id, midterm_week=midterm_week,
        final_week=final_week, assignment_weeks=[],
    )


def _state(expected, scores=None, **fields) -> SimulationState:
    return SimulationState(
        student_id="s", final_courses_expected=expected,
        final_scores_by_course=scores or {}, **fields,
    )


def _run_one(courses, *, weeks=_SHORT_TERM_WEEKS, engine_config=_ALWAYS_SIT, overrides=None):
    student = StudentPersona(id="s", enrolled_courses=len(courses))
    engine = SimulationEngine(
        ODLEnvironment(courses=courses), seed=42, engine_config=engine_config,
    )
    _, states, _ = engine.run(
        [student], weeks=weeks,
        initial_state_overrides={"s": overrides} if overrides else None,
    )
    return states["s"]


@pytest.mark.parametrize("mode", ["mixed", "exam_only"])
@pytest.mark.parametrize("order", [("A", "B"), ("B", "A")])
def test_both_finals_survive(mode, order):
    student = StudentPersona(id="s", prior_gpa=2.0, self_efficacy=0.5,
                             academic_reading_writing=0.5, enrolled_courses=2)
    cfg = GradingConfig(assessment_mode=mode, midterm_components={"exam": 1.0})
    courses = {cid: Course(id=cid, name=cid) for cid in order}
    engine = SimulationEngine(ODLEnvironment(courses=list(courses.values())),
                              grading_config=cfg)
    state = SimulationState(student_id="s", courses_active=list(order),
                            courses_enrolled=tuple(order),
                            final_courses_expected=tuple(order),
                            midterm_exam_scores=[0.5])
    for cid in order:
        engine.rng = Mock(random=Mock(return_value=0.0),
                          normal=Mock(return_value={"A": 0.1, "B": 0.9}[cid]))
        engine._sim_exam(student, state, courses[cid], 0.5, 14)
    assign_outcomes({"s": state}, cfg)
    assert state.final_scores_by_course == pytest.approx({"A": 0.44, "B": 0.56})
    assert state.final_score == pytest.approx(0.5)
    assert state.semester_grade == pytest.approx(0.5)
    assert state.outcome == "Pass"
    assert state.gpa_count == state.perceived_mastery_count == 2
    assert state.perceived_mastery == pytest.approx(0.5)
    assert state.cumulative_gpa == pytest.approx(2.9)


class TestAggregateFinalScore:
    @pytest.mark.parametrize("policy,expected,scores,result", [
        ("zero", ("A", "B"), {"A": 0.8}, 0.4),
        ("redistribute", ("A", "B"), {"A": 0.8}, 0.8),
        ("zero", ("A", "B"), {"A": 0.0, "B": 0.8}, 0.4),
        ("redistribute", ("A", "B"), {"A": 0.0, "B": 0.8}, 0.4),
    ])
    def test_missing_finals_follow_the_policy(self, policy, expected, scores, result):
        cfg = GradingConfig(missing_policy=policy)
        assert aggregate_final_score(_state(expected, scores), cfg) == pytest.approx(result)

    @pytest.mark.parametrize("policy", _POLICIES)
    @pytest.mark.parametrize("expected", [(), ("A", "B")])
    def test_no_final_taken_has_no_aggregate(self, policy, expected):
        # The stale scalar must not stand in for finals known to be missing.
        state = _state(expected, final_score=0.9)
        assert aggregate_final_score(state, GradingConfig(missing_policy=policy)) is None

    @pytest.mark.parametrize("policy", _POLICIES)
    def test_scalar_without_provenance_is_kept(self, policy):
        state = SimulationState(student_id="s", final_score=0.7)
        assert aggregate_final_score(state, GradingConfig(missing_policy=policy)) == 0.7

    @pytest.mark.parametrize("policy", _POLICIES)
    def test_result_does_not_depend_on_order(self, policy):
        cfg = GradingConfig(missing_policy=policy)
        scores = {"A": 0.1, "B": 0.2, "C": 0.3}
        ids = tuple(scores)
        forward = _state(ids, scores)
        backward = _state(ids[::-1], dict(reversed(scores.items())))
        assert aggregate_final_score(forward, cfg) == aggregate_final_score(backward, cfg)

    @pytest.mark.parametrize("expected,scores,message", [
        (None, {"A": 0.5}, "require expected-course provenance"),
        (("A", "A"), {"A": 0.5}, "invalid expected final course IDs"),
        (("A",), {"B": 0.5}, "invalid expected final course IDs"),
        ((), {"A": 0.5}, "invalid expected final course IDs"),
        (("A",), {"A": math.nan}, "must be finite values"),
        (("A",), {"A": math.inf}, "must be finite values"),
        (("A",), {"A": -0.1}, "must be finite values"),
        (("A",), {"A": 1.1}, "must be finite values"),
    ])
    def test_invalid_input_is_rejected(self, expected, scores, message):
        with pytest.raises(ValueError, match=message):
            aggregate_final_score(_state(expected, scores), GradingConfig())


class TestOutcomes:
    @pytest.mark.parametrize("mode", ["mixed", "exam_only"])
    @pytest.mark.parametrize("policy", _POLICIES)
    def test_all_finals_missed_is_a_fail(self, mode, policy):
        cfg = GradingConfig(
            assessment_mode=mode, missing_policy=policy, midterm_components={"exam": 1.0},
        )
        state = _state(("A", "B"), midterm_exam_scores=[1.0], final_score=1.0)

        assign_outcomes({"s": state}, cfg)

        assert state.final_score is None
        assert state.semester_grade is None
        assert state.outcome == "Fail"

    def test_one_of_two_finals_halves_the_final_component(self):
        cfg = GradingConfig(missing_policy="zero", midterm_components={"exam": 1.0})
        state = _state(("A", "B"), {"A": 0.8}, midterm_exam_scores=[0.5])

        assign_outcomes({"s": state}, cfg)

        assert state.final_score == pytest.approx(0.4)
        assert state.semester_grade == calculate_semester_grade(cfg, [0.5], [], [], 0.4)
        assert state.semester_grade == pytest.approx(0.44)

    @pytest.mark.parametrize("method", ["absolute", "relative"])
    def test_final_hurdle_uses_the_aggregate(self, method):
        # Floor-adjusted: aggregate .55 -> .7525 clears .70, the scalar .2 -> .56 does not.
        cfg = GradingConfig(
            grading_method=method, midterm_components={"exam": 1.0},
            pass_threshold=0.55, distinction_threshold=0.9,
            dual_hurdle=True, component_pass_thresholds={"final": 0.70},
        )
        higher = _state(("A", "B"), {"A": 0.2, "B": 0.9}, midterm_exam_scores=[0.5],
                        final_score=0.2)
        lower = _state(("A", "B"), {"A": 0.1, "B": 0.1}, midterm_exam_scores=[0.5],
                       final_score=0.1)

        assign_outcomes({"higher": higher, "lower": lower}, cfg)

        assert (higher.outcome, lower.outcome) == ("Pass", "Fail")


class TestEngineStart:
    def test_expected_finals_follow_environment_order_within_the_horizon(self):
        courses = [
            _course("A"), _course("NO_FINAL", final_week=0), _course("B", final_week=2),
            _course("LATE", final_week=_SHORT_TERM_WEEKS + 1), _course("NOT_ENROLLED"),
        ]

        state = _run_one(courses, overrides={
            "courses_active": ["LATE", "B", "UNKNOWN", "NO_FINAL", "A"],
        })

        assert state.final_courses_expected == ("A", "B")
        assert set(state.final_scores_by_course) == {"A", "B"}

    def test_horizon_without_a_final_expects_none(self):
        state = _run_one([_course("A"), _course("B")], weeks=_SHORT_TERM_WEEKS - 1)

        assert state.final_courses_expected == ()
        assert state.final_score is None
        assert state.outcome == "Fail"

    @pytest.mark.parametrize("name,value", [
        ("final_courses_expected", ("A",)), ("final_scores_by_course", {"A": 0.5}),
    ])
    def test_final_records_cannot_be_supplied_as_overrides(self, name, value):
        with pytest.raises(ValueError, match=f"{name} is engine-owned"):
            _run_one([_course("A")], overrides={name: value})

    def test_supplied_scalar_final_does_not_reach_the_new_run(self):
        state = _run_one(
            [_course("A")], engine_config=_NEVER_SIT, overrides={"final_score": 0.9},
        )

        assert state.final_courses_expected == ("A",)
        assert state.final_scores_by_course == {}
        assert state.final_score is None

    def test_carry_over_does_not_pass_finals_on(self):
        state = _state(("A",), {"A": 0.5}, final_score=0.5)

        overrides = _build_state_overrides(state, SemesterCarryOverConfig())

        assert not {
            "final_score", "final_scores_by_course", "final_courses_expected",
        } & set(overrides)

    def test_midterm_in_the_final_week_leaves_the_final_missing(self):
        clash = _course("A", midterm_week=_SHORT_TERM_WEEKS)

        state = _run_one([clash, _course("B")])

        assert state.final_courses_expected == ("A", "B")
        assert set(state.final_scores_by_course) == {"B"}
        assert state.final_score == pytest.approx(state.final_scores_by_course["B"] / 2)

    def test_course_dropped_mid_run_stays_expected(self):
        student = StudentPersona(id="s", enrolled_courses=2)
        engine = SimulationEngine(
            ODLEnvironment(courses=[_course("A"), _course("B")]),
            seed=42, engine_config=_ALWAYS_SIT,
        )
        simulate_week = engine._simulate_student_week

        def drop_a_in_week_two(student, state, week, context):
            if week == 2:
                state.courses_active.remove("A")
            return simulate_week(student, state, week, context)

        engine._simulate_student_week = drop_a_in_week_two
        _, states, _ = engine.run([student], weeks=_SHORT_TERM_WEEKS)

        assert states["s"].final_courses_expected == ("A", "B")
        assert set(states["s"].final_scores_by_course) == {"B"}
        assert states["s"].final_score == pytest.approx(
            states["s"].final_scores_by_course["B"] / 2
        )

    @pytest.mark.parametrize("policy", _POLICIES)
    @pytest.mark.parametrize("seed", _SEEDS)
    def test_full_run_keeps_scores_and_aggregate_consistent(self, seed, policy):
        cfg = GradingConfig(missing_policy=policy)
        students = StudentFactory(seed=seed).generate_population(n=40)

        _, states, _ = SimulationEngine(
            ODLEnvironment(), seed=seed, grading_config=cfg,
        ).run(students)

        completed = [s for s in states.values() if not s.has_dropped_out]
        assert any(len(s.final_scores_by_course) > 1 for s in completed)
        for state in completed:
            assert state.final_courses_expected == state.courses_enrolled
            assert set(state.final_scores_by_course) <= set(state.final_courses_expected)
            assert state.final_score == aggregate_final_score(state, cfg)


@pytest.mark.parametrize("n_finals", [1, 2, 3])
def test_each_final_is_one_graded_item(n_finals):
    courses = [_course(f"C{i}") for i in range(n_finals)]
    engine = SimulationEngine(
        ODLEnvironment(courses=courses), seed=42, engine_config=_ALWAYS_SIT,
    )
    state = _state(tuple(c.id for c in courses))

    for course in courses:
        engine._sim_exam(StudentPersona(id="s"), state, course, 0.5, _SHORT_TERM_WEEKS)

    assert len(state.final_scores_by_course) == n_finals
    assert state.final_score == aggregate_final_score(state, engine.grading_config)
    assert state.gpa_count == state.perceived_mastery_count == n_finals
    assert state.perceived_mastery_sum == pytest.approx(
        sum(state.final_scores_by_course.values())
    )
