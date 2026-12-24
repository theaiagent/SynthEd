"""Per-course final scores and the finals each course is expected to have."""

from __future__ import annotations

import math
from unittest.mock import Mock

import pytest

from synthed.agents.factory import StudentFactory
from synthed.agents.persona import StudentPersona
from synthed.simulation.course_grading import assign_course_outcomes
from synthed.simulation.engine import SimulationEngine
from synthed.simulation.engine_config import EngineConfig
from synthed.simulation.environment import Course, ODLEnvironment
from synthed.simulation.grading import GradingConfig
from synthed.simulation.semester import SemesterCarryOverConfig, _build_state_overrides
from synthed.simulation.state import CourseAssessmentRecord, SimulationState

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
                            course_records={cid: CourseAssessmentRecord(
                                midterm_expected=True, midterm_score=0.5) for cid in order})
    for cid in order:
        engine.rng = Mock(random=Mock(return_value=0.0),
                          normal=Mock(return_value={"A": 0.1, "B": 0.9}[cid]))
        engine._sim_exam(student, state, courses[cid], 0.5, 14)
    assign_course_outcomes({"s": state}, cfg)
    finals = {"A": 0.44, "B": 0.56}
    assert state.final_scores_by_course == pytest.approx(finals)
    assert {cid: r.grade for cid, r in state.course_outcomes.items()} == pytest.approx(
        finals if mode == "exam_only" else {"A": 0.464, "B": 0.536})
    assert state.gpa_count == state.perceived_mastery_count == 2
    assert state.perceived_mastery == pytest.approx(0.5)
    assert state.cumulative_gpa == pytest.approx(2.9)


class TestInvalidFinals:
    @pytest.mark.parametrize("dropped", [False, True])
    @pytest.mark.parametrize("expected,scores,message", [
        (None, {"A": 0.5}, "need expected-final provenance"),
        (("A", "A"), {"A": 0.5}, "invalid expected final course ids"),
        (("A",), {"B": 0.5}, "invalid expected final course ids"),
        ((), {"A": 0.5}, "invalid expected final course ids"),
        (("A",), {"A": math.nan}, "must be finite values"),
        (("A",), {"A": math.inf}, "must be finite values"),
        (("A",), {"A": -0.1}, "must be finite values"),
        (("A",), {"A": 1.1}, "must be finite values"),
    ])
    def test_invalid_input_is_rejected(self, expected, scores, message, dropped):
        state = _state(expected, scores, has_dropped_out=dropped)
        with pytest.raises(ValueError, match=message):
            assign_course_outcomes({"s": state}, GradingConfig())
        assert state.course_outcomes == {}

    def test_limits_of_the_score_range_are_valid(self):
        state = _state(("A", "B"), {"A": 0.0, "B": 1.0}, course_records={
            cid: CourseAssessmentRecord() for cid in "AB"})
        assign_course_outcomes({"s": state}, GradingConfig(assessment_mode="exam_only"))
        assert [r.grade for r in state.course_outcomes.values()] == [0.0, 1.0]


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
        assert state.final_scores_by_course == {}
        assert {r.reason for r in state.course_outcomes.values()} == {"final_not_offered"}

    @pytest.mark.parametrize("name,value", [
        ("final_courses_expected", ("A",)), ("final_scores_by_course", {"A": 0.5}),
    ])
    def test_final_records_cannot_be_supplied_as_overrides(self, name, value):
        with pytest.raises(ValueError, match=f"{name} is engine-owned"):
            _run_one([_course("A")], overrides={name: value})

    def test_missed_final_is_expected_and_has_no_score(self):
        state = _run_one([_course("A")], engine_config=_NEVER_SIT)

        assert state.final_courses_expected == ("A",)
        assert state.final_scores_by_course == {}

    def test_carry_over_does_not_pass_finals_on(self):
        state = _state(("A",), {"A": 0.5})

        overrides = _build_state_overrides(state, SemesterCarryOverConfig())

        assert not {"final_scores_by_course", "final_courses_expected"} & set(overrides)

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
        assert states["s"].course_outcomes["A"].reason == "final_not_sat"
        assert states["s"].course_outcomes["B"].grade is not None

    @pytest.mark.parametrize("policy", _POLICIES)
    @pytest.mark.parametrize("seed", _SEEDS)
    def test_full_run_keeps_scores_and_grades_consistent(self, seed, policy):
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
            graded = {cid for cid, r in state.course_outcomes.items() if r.grade is not None}
            without_coursework = {
                cid for cid, r in state.course_outcomes.items() if r.reason == "no_coursework"
            }
            assert graded == set(state.final_scores_by_course) - without_coursework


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
    assert state.gpa_count == state.perceived_mastery_count == n_finals
    assert state.perceived_mastery_sum == pytest.approx(
        sum(state.final_scores_by_course.values())
    )
