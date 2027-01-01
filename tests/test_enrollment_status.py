"""Term-end decisions, registration history and withdrawals under model_enrollment."""
from dataclasses import FrozenInstanceError

import pytest

from synthed.agents.persona import StudentPersona
from synthed.simulation.engine import SimulationEngine
from synthed.simulation.environment import ODLEnvironment
from synthed.simulation.semester import MultiSemesterRunner
from synthed.simulation.statistics import summary_statistics
from synthed.simulation.unavoidable_withdrawal import UnavoidableWithdrawal


def _engine(monkeypatch, decisions, *, enabled=True):
    engine = SimulationEngine(ODLEnvironment(), seed=42, model_enrollment=enabled)

    def advance(ctx):
        event = decisions.get(ctx.student.id)
        if event and ctx.week == event[0]:
            ctx.state.dropout_phase = event[1]

    monkeypatch.setattr(engine.baulke, "on_post_peer_step", advance)
    # Phase 4 leads to nonrenewal here. The draw itself is tested in test_break_rules.py.
    monkeypatch.setattr(engine, "_misses_registration", lambda student: True)
    return engine


def _students(*ids):
    return [StudentPersona(id=i, display_id=i) for i in ids]


def test_final_week_decision_uses_ordinary_course_grading(monkeypatch):
    students = _students("last")
    _, control, _ = _engine(monkeypatch, {}).run(students)
    _, observed, _ = _engine(monkeypatch, {"last": (14, 5)}).run(students)
    state = observed["last"]
    assert state.course_outcomes == control["last"].course_outcomes
    assert not state.has_dropped_out and state.dropout_week is None
    assert state.dropout_phase == 5
    assert state.enrollment.status == "enrolled"
    assert state.enrollment.pending_nonrenewal


def test_only_phase_four_and_final_decisions_skip_registration(monkeypatch):
    students = _students("stays", "phase4", "last", "early")
    engine = _engine(monkeypatch, {
        "stays": (14, 3), "phase4": (14, 4), "last": (14, 5), "early": (13, 5),
    })
    result = MultiSemesterRunner(engine, 3).run(students)
    first, second, third = result.semester_results
    assert set(second.states) == {"stays"}
    assert {r.student_id for r in second.records} <= {"stays"}
    assert list(third.states) == ["stays", "phase4", "last"]
    assert {sid for sid, row in third.enrollment.items() if row.returned} == {"phase4", "last"}
    assert set(first.states) == {s.id for s in students}
    assert first.states["early"].dropout_week == 13
    assert all(c.outcome == "Withdrawn" for c in first.states["early"].course_outcomes.values())
    assert {sid for sid, row in first.enrollment.items() if row.pending_nonrenewal} == {"phase4", "last"}
    assert first.enrollment["early"].status == "withdrawn"
    assert first.enrollment["last"].status == first.enrollment["phase4"].status == "enrolled"
    assert {sid: row.status for sid, row in second.enrollment.items()} == {
        "stays": "enrolled", "phase4": "not_registered",
        "last": "not_registered", "early": "withdrawn",
    }
    assert not any(row.pending_nonrenewal for row in second.enrollment.values())
    assert third.enrollment["early"].status == "withdrawn"
    assert [sum(r.ever_left for r in term.enrollment.values()) for term in (first, second, third)] == [1, 3, 3]
    assert first.enrollment is not second.enrollment
    assert second.enrollment is not third.enrollment
    assert result.final_states["last"] is third.states["last"]
    assert len(result.engagement_histories["last"]) == 28
    with pytest.raises(FrozenInstanceError):
        first.enrollment["last"].status = "withdrawn"


def test_final_week_life_events_keep_the_withdrawal_and_reason(monkeypatch):
    students = _students(*UnavoidableWithdrawal._EVENT_WEIGHTS)
    engine = _engine(monkeypatch, {})

    def withdraw(student, state, week, rng):
        if week != 14:
            return False
        state.has_dropped_out = True
        state.dropout_week = week
        state.withdrawal_reason = student.id
        return True

    monkeypatch.setattr(engine.unavoidable_withdrawal, "check_withdrawal", withdraw)
    result = MultiSemesterRunner(engine, 3).run(students)
    first, second, third = result.semester_results
    assert not second.states
    assert set(third.states) == set(UnavoidableWithdrawal._EVENT_WEIGHTS) - {"death"}
    for sid, state in first.states.items():
        assert state.has_dropped_out and state.dropout_week == 14
        assert state.withdrawal_reason == sid
        assert all(row.outcome == "Withdrawn" for row in state.course_outcomes.values())
        assert first.enrollment[sid].status == "withdrawn"
        assert not first.enrollment[sid].pending_nonrenewal
        expected = "withdrawn" if sid == "death" else "not_registered"
        assert second.enrollment[sid].status == expected
        assert third.enrollment[sid].status == "withdrawn"
        assert third.enrollment[sid].returned == (sid != "death")
        if sid != "death":
            assert third.states[sid].dropout_week == 42


def test_off_keeps_phase_four_and_withdraws_last_week_deciders(monkeypatch):
    engine = _engine(monkeypatch, {"phase4": (14, 4), "last": (14, 5)}, enabled=False)
    first, second = MultiSemesterRunner(engine, 2).run(_students("phase4", "last")).semester_results
    assert set(second.states) == {"phase4"}
    assert first.states["last"].has_dropped_out
    assert first.states["last"].dropout_week == 14
    assert first.enrollment is second.enrollment is None


def test_targeting_measures_nonrenewal_only_when_observed(monkeypatch):
    engine = _engine(monkeypatch, {"s": (14, 5)})
    result = MultiSemesterRunner(engine, 2, target_dropout_range=(0.3, 0.45)).run(_students("s"))
    assert [row.dropout_rate for row in result.interim_reports] == [0, 1]
    assert [row.final_range_position for row in result.interim_reports] == ["below", "above"]


def test_partial_run_does_not_turn_the_cutoff_into_a_registration_boundary(monkeypatch):
    engine = _engine(monkeypatch, {"early": (7, 5), "phase4": (7, 4)})
    students = _students("early", "phase4")
    _, states, _ = engine.run(students, weeks=7)
    assert states["early"].dropout_week == 7
    assert states["early"].enrollment.status == "withdrawn"
    assert not states["phase4"].enrollment.pending_nonrenewal
    with pytest.raises(ValueError, match="complete semesters"):
        MultiSemesterRunner(engine, 2, weeks_per_semester=7).run(students)


def test_empty_attendance_does_not_look_like_an_empty_cohort(monkeypatch):
    engine = _engine(monkeypatch, {"last": (14, 5)})
    _, second = MultiSemesterRunner(engine, 2).run(_students("last")).semester_results
    assert not second.states
    assert second.enrollment["last"].status == "not_registered"
    with pytest.raises(ValueError, match="model_enrollment"):
        summary_statistics(second.states)
    with pytest.raises(ValueError, match="model_enrollment"):
        engine.summary_statistics({})


def test_enrollment_is_set_by_the_engine():
    with pytest.raises(TypeError, match="boolean"):
        SimulationEngine(ODLEnvironment(), model_enrollment="false")
    engine = SimulationEngine(ODLEnvironment(), seed=42, model_enrollment=True)
    with pytest.raises(ValueError, match="enrollment is engine-owned"):
        engine.run(_students("s"), initial_state_overrides={"s": {"enrollment": None}})


def test_enrollment_cannot_extend_past_the_calendar(monkeypatch):
    engine = _engine(monkeypatch, {"last": (14, 5)})
    with pytest.raises(ValueError, match="model_enrollment.*total_weeks"):
        engine.run(_students("last"), weeks=15)
    assert engine._weeks_elapsed == 0
