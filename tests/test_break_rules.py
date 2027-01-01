"""Registration after phase 4."""

from __future__ import annotations

import numpy as np
import pytest

from synthed.agents.persona import StudentPersona
from synthed.simulation.engine import SimulationEngine
from synthed.simulation.environment import ODLEnvironment
from synthed.simulation.semester import MultiSemesterRunner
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
