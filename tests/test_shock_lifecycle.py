"""Environmental shock lifecycle: penalised weeks, the Baulke signal, repeats and term limits."""
from unittest.mock import Mock, patch
import pytest
from synthed.agents.persona import StudentPersona
from synthed.simulation.engine import SimulationEngine
from synthed.simulation.environment import ODLEnvironment
from synthed.simulation.semester import MultiSemesterRunner
from synthed.simulation.social_network import SocialNetwork
from synthed.simulation.state import SimulationState

_SHORT_TERM_WEEKS = 4


@pytest.mark.parametrize("duration", [1, 2, 3])
def test_arrival_counts_and_last_week_reaches_baulke(duration):
    student = StudentPersona(id="s", employment_intensity=0.0,
                             family_responsibility_level=0.0, financial_stress=0.0,
                             disability_severity=0.0)
    state = SimulationState(student_id="s", current_engagement=0.4, dropout_phase=2)
    engine = SimulationEngine(ODLEnvironment(), seed=42)
    engine.network = SocialNetwork()
    deltas = []
    with patch.object(engine.bean_metzner, "stochastic_pressure_event",
                      side_effect=[(duration, 0.8), (0, 0.0)]) as draw:
        for week in range(1, duration + 2):
            ctx = engine._make_ctx(student, state, [], week,
                                  engine.env.get_week_context(week), {"s": state}, {})
            delta = engine.bean_metzner.contribute_engagement_delta(ctx)
            deltas.append(delta)
            remaining = state.env_shock_remaining
            again = engine.bean_metzner._advance_shock(student, state, week, engine.rng)
            assert again == pytest.approx(delta)
            assert state.env_shock_remaining == remaining
            state.dropout_phase = 2
            engine.baulke.on_post_peer_step(ctx)
            assert state.dropout_phase == (3 if week <= duration else 2)
            assert draw.call_count == (1 if week <= duration else 2)
    assert deltas == pytest.approx([-0.04] * duration + [0.0])
    assert state.env_shock_remaining == 0
    assert state.env_shock_magnitude == 0.0
    shocks = [item for item in state.memory if item["event_type"] == "env_shock"]
    assert len(shocks) == 1
    assert f"duration={duration}w" in shocks[0]["details"]


# ── helpers for the remaining rows ──────────────────────────────────────────


def _pressure_free_student():
    """No pressure of its own, so every engagement change comes from a shock."""
    return StudentPersona(id="s", employment_intensity=0.0,
                          family_responsibility_level=0.0, financial_stress=0.0,
                          disability_severity=0.0)


def _phase_two_state(**shock_fields):
    """Engagement sits between the 2->3 and 2->1 thresholds: only a shock can move it."""
    return SimulationState(student_id="s", current_engagement=0.4, dropout_phase=2,
                           **shock_fields)


def _engine():
    engine = SimulationEngine(ODLEnvironment(), seed=42)
    engine.network = SocialNetwork()
    return engine


def _contribute(engine, state, week):
    """One production Bean & Metzner contribution; returns (delta, context)."""
    ctx = engine._make_ctx(_pressure_free_student(), state, [], week,
                           engine.env.get_week_context(week), {"s": state}, {})
    return engine.bean_metzner.contribute_engagement_delta(ctx), ctx


def _shock_weeks(state):
    return [item["week"] for item in state.memory if item["event_type"] == "env_shock"]


# ── matrix rows ─────────────────────────────────────────────────────────────


@pytest.mark.parametrize("duration", [1, 2, 3])
def test_phase_four_draws_only_from_shock_arrival_through_last_active_week(duration):
    engine = _engine()
    # Neither recovery nor any other trigger applies in weeks 1 through 5.
    state = SimulationState(student_id="s", dropout_phase=4, current_engagement=0.25,
                            perceived_cost_benefit=0.30)
    rng = Mock()
    rng.random.return_value = 0.0
    with patch.object(engine.bean_metzner, "stochastic_pressure_event",
                      side_effect=[(0, 0.0), (duration, 0.3), (0, 0.0)]):
        for week in range(1, duration + 3):
            state.dropout_phase = 4
            _, ctx = _contribute(engine, state, week)
            rng.reset_mock()
            engine.baulke.advance_phase(ctx.student, state, week, engine.env, lambda *_: 0.0, rng)
            active = 2 <= week <= duration + 1
            assert state.dropout_phase == (5 if active else 4)
            assert rng.random.call_count == int(active)
            if week == duration + 1:
                assert state.env_shock_remaining == 0


def test_phase_four_counts_an_active_shock_as_exactly_one_trigger():
    engine = _engine()
    student = _pressure_free_student()
    state = SimulationState(student_id="s", dropout_phase=4, current_engagement=0.25,
                            perceived_cost_benefit=0.30, env_shock_active_week=1,
                            env_shock_magnitude=0.8)
    rng = Mock()
    # A draw halfway between the one- and two-trigger probabilities detects double counting.
    single_trigger = student.base_dropout_risk * engine.baulke._DECISION_RISK_MULTIPLIER
    rng.random.return_value = 1.5 * single_trigger

    engine.baulke.advance_phase(student, state, 1, engine.env, lambda *_: 0.0, rng)

    assert state.dropout_phase == 4
    rng.random.assert_called_once_with()


def test_high_financial_stress_and_a_past_shock_do_not_trigger_a_decision():
    engine = _engine()
    student = StudentPersona(id="s", financial_stress=0.9)
    state = SimulationState(student_id="s", dropout_phase=4, current_engagement=0.25,
                            perceived_cost_benefit=0.30, env_shock_active_week=1,
                            env_shock_magnitude=0.8)
    rng = Mock()
    rng.random.return_value = 0.0
    engine.baulke.advance_phase(student, state, 2, engine.env, lambda *_: 0.0, rng)
    assert state.dropout_phase == 4
    rng.random.assert_not_called()


def test_repeated_week_without_a_shock_draws_no_second_hazard():
    engine, state = _engine(), _phase_two_state()

    first, _ = _contribute(engine, state, 1)
    rng_after_first = engine.rng.bit_generator.state
    second, _ = _contribute(engine, state, 1)

    assert first == second == 0.0
    assert engine.rng.bit_generator.state == rng_after_first
    assert state.memory == []


def test_new_shock_in_the_following_week_is_a_separate_event():
    engine, state = _engine(), _phase_two_state()

    with patch.object(engine.bean_metzner, "stochastic_pressure_event",
                      side_effect=[(1, 0.8), (1, 0.5), (0, 0.0)]):
        deltas = [_contribute(engine, state, week)[0] for week in (1, 2, 3)]

    assert deltas == pytest.approx([-0.04, -0.025, 0.0])
    assert _shock_weeks(state) == [1, 2]
    assert state.env_shock_active_week is None


def test_magnitude_at_the_severity_threshold_does_not_advance_the_phase():
    engine, state = _engine(), _phase_two_state()
    threshold = engine.baulke._SHOCK_SEVERITY_THRESHOLD

    with patch.object(engine.bean_metzner, "stochastic_pressure_event",
                      return_value=(2, threshold)):
        delta, ctx = _contribute(engine, state, 1)
    engine.baulke.on_post_peer_step(ctx)

    assert delta < 0.0
    assert state.dropout_phase == 2


@pytest.mark.parametrize("processed", [False, True], ids=["never", "earlier-week"])
def test_shock_not_processed_this_week_does_not_reach_baulke(processed):
    engine = _engine()
    state = _phase_two_state(env_shock_remaining=2, env_shock_magnitude=0.8)
    if processed:
        _contribute(engine, state, 1)
    ctx = engine._make_ctx(_pressure_free_student(), state, [], 2,
                           engine.env.get_week_context(2), {"s": state}, {})

    engine.baulke.on_post_peer_step(ctx)

    assert state.dropout_phase == 2


@pytest.mark.parametrize("week", [1, 4], ids=["backward", "skipped"])
def test_non_consecutive_week_is_rejected(week):
    engine, state = _engine(), _phase_two_state()
    _contribute(engine, state, 2)

    with pytest.raises(ValueError, match="shock weeks must be consecutive"):
        _contribute(engine, state, week)


def test_new_term_starts_without_the_previous_terms_shock():
    # This fixture intentionally stops before either academic term is complete.
    engine = SimulationEngine(ODLEnvironment(), seed=42, model_enrollment=False)
    runner = MultiSemesterRunner(engine, n_semesters=2, weeks_per_semester=_SHORT_TERM_WEEKS)

    with patch.object(engine.bean_metzner, "stochastic_pressure_event",
                      return_value=(3, 0.3)):
        result = runner.run([_pressure_free_student()])

    # The week-4 shock still has two weeks to go when the first term ends.
    assert [_shock_weeks(term.states["s"]) for term in result.semester_results] == [[1, 4], [1, 4]]


@pytest.mark.parametrize("name", ["env_shock_active_week", "env_shock_last_processed_week"])
def test_shock_week_records_cannot_be_supplied_as_overrides(name):
    with pytest.raises(ValueError, match=f"{name} is engine-owned"):
        SimulationEngine(ODLEnvironment(), seed=42).run(
            [_pressure_free_student()], weeks=1, initial_state_overrides={"s": {name: 1}})


def test_recovery_takes_priority_over_a_severe_active_shock():
    engine, state = _engine(), _phase_two_state()
    with patch.object(engine.bean_metzner, "stochastic_pressure_event",
                      return_value=(2, 0.8)):
        _, ctx = _contribute(engine, state, 1)
    state.current_engagement = 0.6

    engine.baulke.on_post_peer_step(ctx)

    assert state.env_shock_active_week == 1
    assert state.dropout_phase == 1


def test_negative_remaining_counter_is_not_an_active_shock():
    engine = _engine()
    state = _phase_two_state(env_shock_remaining=-1, env_shock_magnitude=0.8)
    with patch.object(engine.bean_metzner, "stochastic_pressure_event",
                      return_value=(0, 0.0)) as draw:
        delta, _ = _contribute(engine, state, 1)

    assert delta == 0.0
    assert draw.call_count == 1
    assert state.env_shock_active_week is None
