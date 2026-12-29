"""The distance scale and the rules that read it share one neutral point (#205)."""
from itertools import product
from types import SimpleNamespace

import pytest

from synthed.agents.persona import StudentPersona
from synthed.simulation.engine_config import EngineConfig
from synthed.simulation.environment import Course, ODLEnvironment
from synthed.simulation.state import SimulationState
from synthed.simulation.theories.baulke import BaulkeDropoutPhase
from synthed.simulation.theories.kember import KemberCostBenefit
from synthed.simulation.theories.moore_td import MooreTransactionalDistance


def _course(structure, dialogue, responsiveness):
    return Course(id="C", name="C", structure_level=structure, dialogue_frequency=dialogue,
                  instructor_responsiveness=responsiveness)


def _distance(autonomy, *course):
    return MooreTransactionalDistance().calculate(StudentPersona(learner_autonomy=autonomy), _course(*course))


@pytest.mark.parametrize(("structure", "dialogue"), [(0.35, 0.30), (0.15, 0.45), (0.50, 0.15)])
def test_midpoint_inputs_are_neutral_for_any_weights(monkeypatch, structure, dialogue):
    monkeypatch.setattr(MooreTransactionalDistance, "_STRUCTURE_WEIGHT", structure)
    monkeypatch.setattr(MooreTransactionalDistance, "_DIALOGUE_WEIGHT", dialogue)
    assert _distance(0.5, 0.5, 0.5, 0.5) == pytest.approx(0.5)


def test_default_weights_span_the_unit_interval():
    values = [_distance(a, s, d, r) for a, s, d, r in product((0.0, 1.0), repeat=4)]
    assert min(values) == pytest.approx(0.0)
    assert max(values) == pytest.approx(1.0)


def test_neutral_point_and_threshold_lie_inside_the_default_course_range():
    env = ODLEnvironment()
    state = SimulationState(student_id="s", courses_active=[c.id for c in env.courses])
    moore = MooreTransactionalDistance()
    near, far = (moore.average(StudentPersona(learner_autonomy=a), state, env) for a in (1.0, 0.0))
    assert near < 0.5 < BaulkeDropoutPhase._NONFIT_TD_THRESHOLD < far


@pytest.mark.parametrize(("course", "sign"), [((0.9, 0.1, 0.2), -1), ((0.1, 0.9, 0.8), 1)])
def test_distant_course_lowers_and_close_course_raises_both_terms(course, sign):
    distance = _distance(0.5, *course)
    delta = MooreTransactionalDistance().contribute_engagement_delta(
        SimpleNamespace(avg_td=distance, cfg=EngineConfig()))
    state, neutral = (SimulationState(student_id="s") for _ in range(2))
    KemberCostBenefit().recalculate(None, state, {}, [], avg_td=distance)
    KemberCostBenefit().recalculate(None, neutral, {}, [], avg_td=0.5)
    assert delta * sign > 0
    assert (state.perceived_cost_benefit - neutral.perceived_cost_benefit) * sign > 0
