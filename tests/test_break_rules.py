"""Registration after phase 4 and social integration over the semester break."""

from __future__ import annotations

import numpy as np
import pytest

from synthed.agents.persona import StudentPersona
from synthed.simulation.engine import SimulationEngine
from synthed.simulation.environment import ODLEnvironment
from synthed.simulation.semester import (
    MultiSemesterRunner, SemesterCarryOverConfig, _create_carry_over_persona,
)
from synthed.simulation.state import SimulationState
from synthed.utils import random_streams


def _engine(monkeypatch, phase, *, seed=42, week=14):
    """Put every student in one phase in the given week of each term."""
    engine = SimulationEngine(ODLEnvironment(), seed=seed)

    def advance(ctx):
        if ctx.week == week:
            ctx.state.dropout_phase = phase

    monkeypatch.setattr(engine.baulke, "on_post_peer_step", advance)
    return engine


def _cohort(n, risk):
    return [StudentPersona(id=f"s{i}", display_id=f"s{i}", _held_dropout_risk=risk) for i in range(n)]


def _pending(engine, students):
    _, states, _ = engine.run(students)
    return {sid for sid, state in states.items() if state.enrollment.pending_nonrenewal}


@pytest.mark.parametrize("risk", [0.02, 0.50, 0.90])
@pytest.mark.parametrize("seed", [42, 7, 123])
def test_phase_four_share_that_leaves_follows_the_individual_risk(monkeypatch, risk, seed):
    n = 400
    share = len(_pending(_engine(monkeypatch, 4, seed=seed), _cohort(n, risk))) / n
    # Four binomial standard errors around the risk itself.
    assert abs(share - risk) <= 4 * np.sqrt(risk * (1 - risk) / n)


def test_the_draw_is_addressed_by_seed_student_and_term(monkeypatch):
    students = _cohort(30, 0.5)
    engine = _engine(monkeypatch, 4)
    expected = {
        sid for sid, key in random_streams.student_keys(students).items()
        if random_streams.generator(42, random_streams.REGISTRATION, *key, 14).random() < 0.5
    }
    assert 0 < len(expected) < 30
    assert _pending(engine, students) == expected
    assert _pending(_engine(monkeypatch, 4), students[::-1]) == expected


@pytest.mark.parametrize(("phase", "leaves"), [(3, False), (5, True)])
def test_other_phases_do_not_use_the_draw(monkeypatch, phase, leaves):
    risk = 0.02 if leaves else 0.90
    engine = _engine(monkeypatch, phase)
    monkeypatch.setattr(engine, "_misses_registration", lambda student: pytest.fail("unexpected draw"))
    assert len(_pending(engine, _cohort(30, risk))) == (30 if leaves else 0)


def test_a_partial_run_makes_no_registration_decision(monkeypatch):
    engine = _engine(monkeypatch, 4, week=7)
    monkeypatch.setattr(engine, "_misses_registration", lambda student: pytest.fail("unexpected draw"))
    _, states, _ = engine.run(_cohort(5, 0.9), weeks=7)
    assert not any(state.enrollment.pending_nonrenewal for state in states.values())


@pytest.mark.parametrize("registers", [True, False])
def test_a_phase_four_student_who_registers_continues_after_the_ordinary_break(monkeypatch, registers):
    students = _cohort(1, 0.5)
    engine = _engine(monkeypatch, 4)
    monkeypatch.setattr(engine, "_misses_registration", lambda student: not registers)
    first, second = MultiSemesterRunner(engine, 2).run(students).semester_results
    assert first.states["s0"].dropout_phase == 4
    assert first.enrollment["s0"].pending_nonrenewal is not registers
    assert second.enrollment["s0"].status == ("enrolled" if registers else "not_registered")
    assert not second.enrollment["s0"].returned
    assert second.enrollment["s0"].ever_left is not registers


def _state(student, social):
    return SimulationState(
        student_id=student.id, current_engagement=0.5, academic_integration=0.5,
        social_integration=social, perceived_cost_benefit=0.6,
    )


@pytest.mark.parametrize(("social", "expected"), [(0.40, 0.40), (0.10, 0.19), (0.80, 0.68)])
def test_social_integration_moves_toward_the_first_value(social, expected):
    student = StudentPersona(social_integration=0.40)
    carried = _create_carry_over_persona(student, _state(student, social), SemesterCarryOverConfig())
    assert carried.social_integration == pytest.approx(expected)


@pytest.mark.parametrize(("share", "expected"), [(0.0, 0.40), (1.0, 0.10)])
def test_social_retention_limits(share, expected):
    student = StudentPersona(social_integration=0.40)
    config = SemesterCarryOverConfig(social_integration_decay=share)
    assert _create_carry_over_persona(
        student, _state(student, 0.10), config).social_integration == pytest.approx(expected)


def test_every_break_uses_the_first_term_value(monkeypatch):
    """The carried persona changes each term, but the reference value does not."""
    engine = SimulationEngine(ODLEnvironment(), seed=42)
    starts = []
    run = engine.run

    def low_social(students, **kwargs):
        starts.append(students[0].social_integration)
        records, states, network = run(students, **kwargs)
        states["s0"].social_integration = 0.10
        states["s0"].dropout_phase = 0
        return records, states, network

    monkeypatch.setattr(engine, "run", low_social)
    monkeypatch.setattr(engine.baulke, "on_post_peer_step", lambda ctx: None)
    MultiSemesterRunner(engine, 4).run([StudentPersona(id="s0", display_id="s0", social_integration=0.40)])
    assert starts == pytest.approx([0.40, 0.19, 0.19, 0.19])


def test_each_term_away_moves_social_integration_toward_the_first_value(monkeypatch):
    engine = _engine(monkeypatch, 4)
    monkeypatch.setattr(engine, "_misses_registration", lambda student: True)
    original = engine.baulke.on_post_peer_step

    def leave_once(ctx):
        original(ctx)
        if ctx.week == 14 and engine._weeks_elapsed == 14:
            ctx.state.social_integration = 0.10
            ctx.state.perceived_cost_benefit = 0.35  # clears 0.40 after two terms away

    monkeypatch.setattr(engine.baulke, "on_post_peer_step", leave_once)
    student = StudentPersona(id="s0", display_id="s0", social_integration=0.40)
    seen = {}
    run = engine.run

    def record(students, **kwargs):
        seen[engine._weeks_elapsed] = [s.social_integration for s in students]
        return run(students, **kwargs)

    monkeypatch.setattr(engine, "run", record)
    MultiSemesterRunner(engine, 4).run([student])
    # 0.40 + 0.7**2 * (0.10 - 0.40)
    assert [v for v in seen.values() if v][-1] == pytest.approx([0.253])
