"""Break effects on ties and raw quality, and the limits of calendar metadata."""

from dataclasses import replace
from unittest.mock import Mock

import pytest

from synthed.agents.factory import StudentFactory
from synthed.agents.persona import StudentPersona
from synthed.simulation.engine import SimulationEngine
from synthed.simulation.environment import ODLEnvironment
from synthed.simulation.grading import GradingConfig
from synthed.simulation.semester import MultiSemesterRunner, SemesterCarryOverConfig
from synthed.simulation.social_network import SocialNetwork
from synthed.simulation.state import InteractionRecord, SimulationState
from synthed.simulation.theories.epstein_axtell import EpsteinAxtellPeerInfluence


def test_break_removes_ordinary_ties_and_keeps_a_tie_at_the_minimum():
    """Real forum and live activities build weak ties and one tie of strength 0.31."""
    students = [StudentPersona(id=sid, display_id=sid) for sid in ("a", "b", "c")]
    states = {s.id: SimulationState(s.id) for s in students}
    records = {
        "a": [InteractionRecord("a", 14, "forum", "forum_post")],
        "b": [InteractionRecord("b", 14, "live", "live_session")],
        "c": [
            InteractionRecord("c", 14, "forum", "forum_post"),
            InteractionRecord("c", 14, "live", "live_session"),
        ],
    }
    # Five shared forums and two live sessions on distinct courses.
    for sid in ("a", "b"):
        for i in range(5):
            records[sid].append(InteractionRecord(sid, 14, f"extra-{i}", "forum_post"))
        for i in range(2):
            records[sid].append(InteractionRecord(sid, 14, f"extra-{i}", "live_session"))
    network = SocialNetwork()
    EpsteinAxtellPeerInfluence().update_network(14, records, network)
    assert network.get_link("a", "c").strength == 0.05
    assert network.get_link("b", "c").strength == 0.03
    assert network.get_link("a", "b").strength == pytest.approx(0.31)

    _, _, following = MultiSemesterRunner._apply_carry_over(
        students, states, network, SemesterCarryOverConfig(),
    )
    assert following.get_neighbors("c") == []
    for sid, peer in (("a", "b"), ("b", "a")):
        assert following.get_neighbors(sid) == [peer]
        assert following.get_link(sid, peer).strength == pytest.approx(0.01)


@pytest.mark.parametrize("seed", [42, 7, 123])
def test_transcript_floor_enters_second_term_scores_only_through_the_prior_blend(seed):
    """Compare identical students under the default blend and a no-blend control."""
    students = StudentFactory(seed=seed).generate_population(n=20)

    def run(floor, carry):
        engine = SimulationEngine(
            ODLEnvironment(), seed=seed, model_enrollment=True,
            grading_config=GradingConfig(grade_floor=floor),
        )
        return MultiSemesterRunner(engine, 2, carry_over=carry).run(students).semester_results

    first, second = run(0.45, SemesterCarryOverConfig())
    raw_first, raw_second = run(0.0, SemesterCarryOverConfig())
    assert first.records == raw_first.records
    assert any(s.cumulative_gpa != raw_first.states[sid].cumulative_gpa for sid, s in first.states.items())

    def scores(term):
        return {
            (r.student_id, r.week, r.course_id, r.interaction_type): r.quality_score
            for r in term.records if r.interaction_type in ("assignment_submit", "exam")
        }

    adjusted, raw = scores(second), scores(raw_second)
    assert any(adjusted[k] != raw[k] for k in adjusted.keys() & raw.keys())

    control = SemesterCarryOverConfig(prior_gpa_blend_alpha=0.0)
    assert run(0.45, control)[1].records == run(0.0, control)[1].records


@pytest.mark.parametrize("seed", [42, 7, 123])
def test_course_descriptions_and_scheduled_labels_do_not_change_student_behavior(seed, monkeypatch):
    """Vary catalog descriptions while keeping the actual assessment dates."""
    students = StudentFactory(seed=seed).generate_population(n=20)
    original = ODLEnvironment()
    courses = [
        replace(course, difficulty=1.0, weekly_workload_hours=2, num_assignments=0)
        for course in original.courses
    ]
    changed = replace(original, scheduled_events={1: "registration_withdrawal_deadline"}, courses=courses)
    assert original.get_week_context(1)["event"] != changed.get_week_context(1)["event"]
    assert original.get_week_context(1)["total_workload_hours"] != changed.get_week_context(1)["total_workload_hours"]
    context = changed.get_week_context
    monkeypatch.setattr(changed, "get_week_context", lambda w: {
        **context(w), "semester_progress": 0.0, "lms_available": False,
    })
    before = SimulationEngine(original, seed=seed).run(students)
    after = SimulationEngine(changed, seed=seed).run(students)
    assert before[:2] == after[:2]


@pytest.mark.parametrize("label_week", [1, 10])
def test_deadline_trigger_uses_week_nine_in_a_fourteen_week_term(label_week):
    """Only the simulated deadline produces a decision draw in this scenario."""
    env = ODLEnvironment(scheduled_events={label_week: "registration_withdrawal_deadline"})
    engine = SimulationEngine(env, seed=42)
    student = StudentPersona(id="s")
    for week in (1, 8, 9, 10):
        state = SimulationState("s", dropout_phase=4, current_engagement=0.25, perceived_cost_benefit=0.30)
        rng = Mock()
        rng.random.return_value = 0.0
        engine.baulke.advance_phase(student, state, week, env, lambda *_: 0.0, rng)
        assert rng.random.call_count == int(week == 9)
        assert state.dropout_phase == (5 if week == 9 else 4)
