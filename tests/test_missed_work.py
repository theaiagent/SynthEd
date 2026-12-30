"""Course-local misses, weekly event charges and assessment opportunities."""

from unittest.mock import Mock

import pytest

from synthed.agents.persona import StudentPersona
from synthed.simulation.engine import SimulationEngine
from synthed.simulation.environment import Course, ODLEnvironment
from synthed.simulation.social_network import SocialNetwork
from synthed.simulation.state import SimulationState


@pytest.fixture
def learner():
    student = StudentPersona(id="s", self_efficacy=0.5)
    courses = [Course("A", "A", assignment_weeks=[1, 2]), Course("B", "B", assignment_weeks=[1, 2, 3])]
    engine = SimulationEngine(ODLEnvironment(courses=courses))
    engine.network = SocialNetwork()
    state = SimulationState(student.id, courses_active=["A", "B"])
    return engine, student, state


def test_two_courses_missed_together_do_not_make_a_streak(learner):
    engine, student, state = learner
    for course in engine.env.courses:
        engine._sim_assignment(student, state, course, 0.0, 1)
    assert state.missed_assignments_streak == 1
    assert state.missed_streak_by_course == {"A": 1, "B": 1}


@pytest.mark.parametrize("reverse", [False, True])
def test_submission_resets_only_its_course(learner, reverse):
    engine, student, state = learner
    a, b = engine.env.courses
    for course in (a, b):
        engine._sim_assignment(student, state, course, 0.0, 1)
    engine.rng = Mock(random=Mock(return_value=0.0), normal=Mock(return_value=0.5))
    for course in ((b, a) if reverse else (a, b)):
        engine._sim_assignment(student, state, course, float(course is b), 2)
    assert state.missed_assignments_streak == 2
    assert state.missed_streak_by_course == {"A": 2, "B": 0}


def test_engine_owns_course_history(learner):
    engine, student, _ = learner
    with pytest.raises(ValueError, match="missed_streak_by_course is engine-owned"):
        engine.run([student], weeks=1, initial_state_overrides={student.id: {"missed_streak_by_course": {}}})


def test_scalar_override_expires_at_first_assignment(learner):
    engine, student, state = learner
    state.missed_assignments_streak = 3
    engine._sim_assignment(student, state, engine.env.courses[0], 0.0, 1)
    assert state.missed_assignments_streak == 1


@pytest.mark.parametrize("event_week", [1, 2])
def test_streak_charges_only_on_a_new_miss(learner, event_week):
    engine, student, state = learner
    engine._engagement_theories = []
    state.missed_assignments_streak = 2
    state.memory = [{"event_type": "missed_assignment", "week": event_week}]
    ctx = engine._make_ctx(student, state, [], 2, {}, {}, {})
    competence = state.sdt_needs.competence - engine.sdt._COMPETENCE_EROSION
    engagement = state.current_engagement
    engine._update_engagement(ctx)
    engine.sdt.on_individual_step(ctx)
    if event_week == 2:
        competence -= engine.sdt._COMPETENCE_STREAK_PENALTY
        engagement -= engine.cfg._MISSED_STREAK_PENALTY
    assert (state.current_engagement, state.sdt_needs.competence) == pytest.approx((engagement, competence))
    assert state.missed_assignments_streak == 2


@pytest.mark.parametrize(("week", "due"), [(2, True), (3, False), (4, False), (7, True), (14, True)])
def test_no_grade_erosion_uses_only_active_assessments(learner, week, due):
    engine, student, state = learner
    state.courses_active = ["A"]
    ctx = engine._make_ctx(student, state, [], week, {}, {}, {})
    competence = state.sdt_needs.competence
    integration = state.academic_integration
    engine.sdt.on_individual_step(ctx)
    engine.tinto.on_individual_step(ctx)
    if due:
        competence -= engine.sdt._COMPETENCE_EROSION
        integration -= engine.tinto._ACADEMIC_EROSION
    assert (state.sdt_needs.competence, state.academic_integration) == pytest.approx((competence, integration))
