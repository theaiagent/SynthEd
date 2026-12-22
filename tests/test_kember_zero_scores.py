"""Kember cost-benefit feedback counts a graded score of zero as a score."""

from __future__ import annotations

from unittest.mock import Mock

import pytest

from synthed.agents.persona import StudentPersona
from synthed.simulation.engine import SimulationEngine
from synthed.simulation.environment import ODLEnvironment
from synthed.simulation.grading import GradingConfig
from synthed.simulation.state import InteractionRecord, SimulationState
from synthed.simulation.theories.kember import KemberCostBenefit

_START = 0.6
_WEEK = 3
_GRADED_TYPES = ("assignment_submit", "exam")


def _record(kind: str, quality: float) -> InteractionRecord:
    return InteractionRecord("student", _WEEK, "CS101", kind, quality_score=quality)


def _after(records: list[InteractionRecord], **state_fields) -> float:
    """Cost-benefit after one recalculation from the same starting state."""
    state = SimulationState("student", perceived_cost_benefit=_START, **state_fields)
    KemberCostBenefit().recalculate(
        StudentPersona(id="student"), state, {}, records, avg_td=0.5, week=_WEEK,
    )
    return state.perceived_cost_benefit


@pytest.mark.parametrize("kind", _GRADED_TYPES)
def test_lone_zero_score_lowers_cost_benefit(kind):
    assert _after([_record(kind, 0.0)]) < _after([])


@pytest.mark.parametrize("kind", _GRADED_TYPES)
def test_zero_is_the_worst_score_without_a_jump(kind):
    zero = _after([_record(kind, 0.0)])
    near_zero = _after([_record(kind, 0.01)])

    # The response is linear down to zero: a hundredth of a point is worth a
    # hundredth of the quality factor. The old rule made 0.0 better than 0.01.
    assert near_zero - zero == pytest.approx(0.01 * KemberCostBenefit._QUALITY_FACTOR)


@pytest.mark.parametrize("kind", _GRADED_TYPES)
def test_zero_beside_a_positive_score_enters_the_mean(kind):
    mixed = _after([_record(kind, 0.0), _record(kind, 0.8)])

    assert mixed == pytest.approx(_after([_record(kind, 0.4)]))
    assert mixed < _after([_record(kind, 0.8)])


@pytest.mark.parametrize("kind", ["forum_post", "forum_read", "lms_login", "live_session"])
@pytest.mark.parametrize("quality", [0.0, 0.9])
def test_other_event_types_are_not_graded_feedback(kind, quality):
    assert _after([_record(kind, quality)]) == _after([])


def test_submitted_zero_is_judged_as_a_score_not_as_a_missed_assignment():
    missed_this_week = {
        "missed_assignments_streak": 3,
        "memory": [{"week": _WEEK, "event_type": "missed_assignment"}],
    }
    zero_exam = [_record("exam", 0.0)]

    assert _after(zero_exam, **missed_this_week) == pytest.approx(
        _after(zero_exam, missed_assignments_streak=3),
    )
    # Without a graded record the same state is charged for the miss.
    assert _after([], **missed_this_week) < _after([], missed_assignments_streak=3)


def test_real_late_assignment_zero_reaches_the_feedback():
    env = ODLEnvironment()
    engine = SimulationEngine(env, grading_config=GradingConfig(late_penalty=1.0))
    student = StudentPersona(time_management=0.0)
    rng = Mock()
    # Fixed draws select the "submitted" branch and then the "late" branch.
    rng.random.side_effect = [0.0, 1.0]
    rng.normal.return_value = 0.5
    engine.rng = rng

    records = engine._sim_assignment(
        student, SimulationState(student.id), env.courses[0], 1.0, _WEEK,
    )

    assert [r.quality_score for r in records] == [0.0]
    assert _after(records) < _after([])
