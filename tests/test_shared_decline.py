"""Shared weekly engagement decline across independent runs, terms and absences."""
from __future__ import annotations

from math import sqrt

import pytest

from scripts.diagnose_dropout_horizons import trace_engagement
from synthed.agents.persona import StudentPersona
from synthed.simulation.engine import SimulationEngine
from synthed.simulation.engine_config import EngineConfig
from synthed.simulation.environment import ODLEnvironment
from synthed.simulation.semester import MultiSemesterRunner


def _engine():
    return SimulationEngine(ODLEnvironment(), unavoidable_withdrawal_rate=0.0)


def _student(name="stays"):
    return StudentPersona(id=name, display_id=name)


@pytest.mark.parametrize("seed", [42, 7, 123])
def test_next_term_uses_elapsed_weeks_even_for_short_runs(seed):
    # Isolate the shared effect in the real weekly update. The first two
    # weeks have no assessments, so the inline grade and exam effects are zero.
    cfg = EngineConfig(_TINTO_ACADEMIC_WEIGHT=0.0, _TINTO_SOCIAL_WEIGHT=0.0)
    engine = SimulationEngine(ODLEnvironment(), seed=seed, engine_config=cfg,
                              model_enrollment=False, unavoidable_withdrawal_rate=0.0)
    engine._engagement_theories = [
        t for t in engine._engagement_theories if type(t).__name__ in ("TintoIntegration", "SharedEngagementDecline")
    ]
    engine.baulke.on_post_peer_step = lambda ctx: None
    first, second = MultiSemesterRunner(engine, 2, weeks_per_semester=2).run([_student()]).semester_results
    for previous, term in enumerate((first, second)):
        start, end = term.states["stays"].weekly_engagement_history
        # The second weeks of the two terms are weeks two and four of the run.
        assert start - end == pytest.approx(cfg._TINTO_DECAY_BASE / (1 + cfg._DECAY_DAMPING_FACTOR * sqrt(2 * previous + 1)))


def test_integration_contributes_only_the_two_weighted_states():
    engine = _engine()
    student = _student()
    _, states, _ = engine.run([student], weeks=1)
    state = states[student.id]
    ctx = engine._make_ctx(student, state, [], 1, {}, states, {})
    observed = engine.tinto.contribute_engagement_delta(ctx)
    assert observed == pytest.approx(state.academic_integration * engine.cfg._TINTO_ACADEMIC_WEIGHT
                                     + state.social_integration * engine.cfg._TINTO_SOCIAL_WEIGHT)


def test_reusing_engine_starts_a_new_clock_and_keeps_calendar_local():
    engine = _engine()
    with trace_engagement(engine) as trace:
        engine.run([_student()], weeks=1, week_offset=engine.env.total_weeks)
        _, states, _ = engine.run([_student()], weeks=1)
    first, second = [row["mean_raw_theory_delta"]["SharedEngagementDecline"] for row in trace.summaries()]
    assert second == -engine.cfg._TINTO_DECAY_BASE
    assert second < first < 0
    assert len(states["stays"].weekly_engagement_history) == 1


def test_returning_student_uses_same_clock_as_continuing_student(monkeypatch):
    engine = _engine()
    observations = {"stays": [], "back": []}

    def observe(ctx):
        if ctx.week == 1:
            observations[ctx.student.id].append(ctx.week_offset)
        if ctx.week == ctx.total_weeks and ctx.student.id == "back":
            ctx.state.dropout_phase = 4

    monkeypatch.setattr(engine.baulke, "on_post_peer_step", observe)
    result = MultiSemesterRunner(engine, 3).run([_student(), _student("back")])
    assert result.semester_results[-1].enrollment["back"].returned
    weeks = engine.env.total_weeks
    assert observations == {"stays": [0, weeks, 2 * weeks], "back": [0, 2 * weeks]}


@pytest.mark.parametrize("disabled, retained", [
    ("TintoIntegration", "SharedEngagementDecline"),
    ("SharedEngagementDecline", "TintoIntegration"),
])
def test_diagnostics_can_isolate_either_term(disabled, retained):
    engine = _engine()
    with trace_engagement(engine, disabled) as trace:
        engine.run([_student()], weeks=1)
    row = trace.summaries()[0]
    raw, applied = row["mean_raw_theory_delta"], row["mean_applied_theory_delta"]
    assert applied[disabled] == 0 and raw[disabled] != 0
    assert applied[retained] == raw[retained] != 0


@pytest.mark.parametrize("offset", [-1, True, 0.5, None])
def test_invalid_offset_is_rejected_before_advancing_the_engine(offset):
    engine = _engine()
    with pytest.raises(ValueError, match="week_offset"):
        engine.run([_student()], weeks=1, week_offset=offset)
    assert engine._weeks_elapsed == 0
