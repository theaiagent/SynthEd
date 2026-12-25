"""Exam-week effects are limited to each student's active courses."""

from copy import deepcopy
from unittest.mock import patch

import pytest

from synthed.agents.persona import StudentPersona
from synthed.simulation.engine import SimulationEngine
from synthed.simulation.environment import Course, ODLEnvironment
from synthed.simulation.social_network import SocialNetwork
from synthed.simulation.state import InteractionRecord, SimulationState


@pytest.mark.parametrize("seed", [42, 7, 123])
def test_unenrolled_exam_preserves_run(seed):
    student = StudentPersona(id="s", enrolled_courses=1)
    outputs = []
    for other_week in (7, 1):
        engine = SimulationEngine(ODLEnvironment(courses=[
            Course(id="A", name="A", assignment_weeks=[]),
            Course(id="B", name="B", assignment_weeks=[], midterm_week=other_week),
        ]), seed=seed)
        records, states, network = engine.run([student], weeks=1)
        outputs.append((records, states, deepcopy(network._adjacency),
                        deepcopy(engine.rng.bit_generator.state)))
    assert outputs[0] == outputs[1]


def test_context_isolation_and_kember_trigger():
    engine = SimulationEngine(ODLEnvironment(courses=[
        Course(id="A", name="A", midterm_week=7),
        Course(id="B", name="B", midterm_week=1),
    ]))
    engine.network = SocialNetwork()
    student = StudentPersona(id="s")
    shared = engine.env.get_week_context(1)
    before = deepcopy(shared)
    for active, expected in [(["A"], False), (["B"], True), ([], False)]:
        state = SimulationState(student_id="s", courses_active=active)
        ctx = engine._make_ctx(student, state, [], 1, shared, {"s": state}, {})
        assert ctx.context is not shared
        assert ctx.context["is_exam_week"] is expected
        with patch.object(engine.kember, "recalculate") as recalculate:
            engine.kember.contribute_engagement_delta(ctx)
        assert recalculate.call_count == int(expected)
        engine._engagement_theories = []
        state.current_engagement = 0.6
        engine._update_engagement(ctx)
        penalty = student.personality.neuroticism * engine.cfg._NEUROTICISM_EXAM_FACTOR
        assert state.current_engagement == pytest.approx(0.6 - penalty * expected)
    assert shared == before
    assert shared["is_exam_week"] is True
    collective = engine._make_ctx(None, None, None, 1, shared, {}, {})
    assert collective.context["is_exam_week"] is True


# Course A examines in week 1, course B in week 5, course C in neither.
_MIDTERM_WEEK = 1
_FINAL_WEEK = 5


def _staggered_engine():
    engine = SimulationEngine(ODLEnvironment(courses=[
        Course(id="A", name="A", midterm_week=_MIDTERM_WEEK),
        Course(id="B", name="B", midterm_week=0, final_week=_FINAL_WEEK),
        Course(id="C", name="C"),
    ]))
    engine.network = SocialNetwork()
    return engine


def _student_context(engine, week, active, shared=None, records=(), **state_fields):
    student = StudentPersona(id="s")
    state = SimulationState(student_id="s", courses_active=active, current_engagement=0.6,
                            perceived_cost_benefit=0.6, **state_fields)
    shared = engine.env.get_week_context(week) if shared is None else shared
    return engine._make_ctx(student, state, list(records), week, shared, {"s": state}, {})


@pytest.mark.parametrize("order", [("A", "B"), ("B", "A")])
def test_opposite_calendars_do_not_depend_on_student_order(order):
    """Contexts built from one shared week keep each student's own flag."""
    engine = _staggered_engine()
    shared = engine.env.get_week_context(_MIDTERM_WEEK)
    before = deepcopy(shared)
    contexts = {course: _student_context(engine, _MIDTERM_WEEK, [course], shared)
                for course in order}
    flags = {course: ctx.context["is_exam_week"] for course, ctx in contexts.items()}
    assert flags == {"A": True, "B": False}
    assert shared == before


def test_unattended_final_still_causes_stress_and_reappraisal():
    """An active course's final counts even when the student sat no exam."""
    engine = _staggered_engine()
    engine._engagement_theories = [engine.kember]
    ctx = _student_context(engine, _FINAL_WEEK, ["B"])
    engine._update_engagement(ctx)
    cost_benefit = ctx.state.perceived_cost_benefit
    assert ctx.context["is_exam_week"] is True
    assert cost_benefit != 0.6
    feedback = (cost_benefit - 0.5) * engine.cfg._CB_FEEDBACK_FACTOR
    stress = ctx.student.personality.neuroticism * engine.cfg._NEUROTICISM_EXAM_FACTOR
    assert ctx.state.current_engagement == pytest.approx(0.6 + feedback - stress)


def test_course_no_longer_active_does_not_set_the_flag():
    """The current active list decides, not the term-start enrollment."""
    ctx = _student_context(_staggered_engine(), _MIDTERM_WEEK, ["C"],
                           courses_enrolled=("A", "C"))
    assert ctx.context["is_exam_week"] is False


@pytest.mark.parametrize("records, streak", [
    ([InteractionRecord("s", _MIDTERM_WEEK, "C", "assignment_submit", quality_score=0.9)], 0),
    ([], 2),
])
def test_other_kember_triggers_work_without_own_exam(records, streak):
    """A graded record or a missed streak still causes a reappraisal."""
    engine = _staggered_engine()
    ctx = _student_context(engine, _MIDTERM_WEEK, ["C"], records=records,
                           missed_assignments_streak=streak)
    delta = engine.kember.contribute_engagement_delta(ctx)
    assert ctx.context["is_exam_week"] is False
    assert ctx.state.perceived_cost_benefit != 0.6
    assert delta != 0.0


def test_institution_context_is_preserved():
    """Only the exam flag is personal; the network step sees the whole week."""
    engine = _staggered_engine()
    shared = engine.env.get_week_context(_MIDTERM_WEEK)
    collective = engine._make_ctx(None, None, None, _MIDTERM_WEEK, shared, {}, {})
    ctx = _student_context(engine, _MIDTERM_WEEK, ["C"], shared)
    assert collective.context == engine.env.get_week_context(_MIDTERM_WEEK)
    assert ctx.context == {**shared, "is_exam_week": False}
    assert engine.positive_events.contribute_engagement_delta(ctx) > 0


@pytest.mark.parametrize("course_order", [("A", "C"), ("C", "A")])
def test_one_exam_among_several_active_courses_sets_the_flag(course_order):
    """Any active course's exam counts, wherever it sits in the course list."""
    exam_weeks = {"A": {"midterm_week": _MIDTERM_WEEK}, "C": {}}
    engine = SimulationEngine(ODLEnvironment(courses=[
        Course(id=course, name=course, **exam_weeks[course]) for course in course_order]))
    engine.network = SocialNetwork()
    ctx = _student_context(engine, _MIDTERM_WEEK, ["A", "C"])
    assert ctx.context["is_exam_week"] is True
