"""Return, missed registrations and academic history across gaps."""

from copy import deepcopy
from math import nextafter

import numpy as np
import pytest

from synthed.agents.persona import StudentPersona
from synthed.simulation.engine import SimulationEngine
from synthed.simulation.enrollment import EnrollmentConfig, enrollment_snapshot
from synthed.simulation.environment import ODLEnvironment
from synthed.simulation.semester import MultiSemesterRunner, SemesterCarryOverConfig
from synthed.simulation.statistics import student_course_totals


def _gap_engine(monkeypatch, values, *, seed=42, repeat=False):
    """Set cost-benefit at the first term close and let ordinary breaks act on it."""
    engine = SimulationEngine(ODLEnvironment(), seed=seed, model_enrollment=True)

    def decide(ctx):
        if ctx.week == 14 and ctx.student.id in values and (engine._weeks_elapsed == 14 or repeat):
            ctx.state.dropout_phase = 4
            ctx.state.perceived_cost_benefit = values[ctx.student.id]

    monkeypatch.setattr(engine.baulke, "on_post_peer_step", decide)
    # Phase 4 leads to nonrenewal here. The draw itself is tested in test_break_rules.py.
    monkeypatch.setattr(engine, "_misses_registration", lambda student: True)
    return engine


def _students(*ids):
    return [StudentPersona(id=sid, display_id=sid) for sid in ids]


def test_returnees_rejoin_in_original_cohort_order(monkeypatch):
    engine = _gap_engine(monkeypatch, {"z": 0.50, "a": 0.50})
    students = _students("z", "b", "a", "c")
    first, gap, back = MultiSemesterRunner(engine, 3).run(students).semester_results
    assert list(gap.states) == ["b", "c"]
    assert [sid for sid, row in back.enrollment.items() if row.returned] == ["z", "a"]
    assert list(back.states) == list(first.states) == ["z", "b", "a", "c"]


def test_snapshot_still_accepts_the_previous_semester(monkeypatch):
    engine = _gap_engine(monkeypatch, {"s": 0.50})
    first, gap, back = MultiSemesterRunner(engine, 3).run(_students("s")).semester_results
    assert enrollment_snapshot(first.states, previous=None) == first.enrollment
    assert enrollment_snapshot(gap.states, first) == gap.enrollment
    assert enrollment_snapshot(back.states, previous=gap) == back.enrollment
    assert back.states["s"].enrollment is back.enrollment["s"]


def test_return_precedes_the_fourth_missed_registration(monkeypatch):
    # Three completed breaks give 0.42 and 0.39 respectively. A missed
    # registration in term five would be the fourth for either student.
    values = {"returns": 0.33, "removed": 0.30}
    engine = _gap_engine(monkeypatch, values)
    terms = MultiSemesterRunner(engine, 6).run(_students(*values)).semester_results
    for term in terms[1:4]:
        assert not term.states and not term.records
        assert all(row.status == "not_registered" for row in term.enrollment.values())
    assert set(terms[4].states) == {"returns"}
    assert terms[4].enrollment["removed"].status == "removed"
    assert terms[4].enrollment["returns"].returned
    assert terms[4].enrollment["returns"].consecutive_misses == 0
    assert not terms[5].enrollment["returns"].returned
    for term in terms[4:]:
        assert term.enrollment["removed"].consecutive_misses == 4
        assert term.enrollment["removed"].status == "removed"
        assert term.enrollment["returns"].ever_left
    assert [term.enrollment["removed"].consecutive_misses for term in terms] == [0, 1, 2, 3, 4, 4]


def test_exact_threshold_does_not_qualify(monkeypatch):
    values = {"equal": 0.40, "above": nextafter(0.40, 1.0)}
    engine = _gap_engine(monkeypatch, values)
    config = SemesterCarryOverConfig(cost_benefit_recovery=0.0)
    result = MultiSemesterRunner(engine, 3, carry_over=config).run(_students(*values))
    first, gap, third = result.semester_results
    assert first.states["equal"].perceived_cost_benefit == 0.40
    assert not gap.states
    assert set(third.states) == {"above"}
    assert third.enrollment["equal"].status == "not_registered"
    assert third.enrollment["above"].returned


@pytest.mark.parametrize("invalid", [True, None, np.timedelta64(1), "0.4", -0.1, 1.1, np.nan, np.inf])
def test_return_threshold_must_be_a_finite_fraction(invalid):
    with pytest.raises(ValueError, match="return_threshold"):
        EnrollmentConfig(return_threshold=invalid)


@pytest.mark.parametrize("invalid", [False, True, 0, -2, 1.5, "4", np.timedelta64(1)])
def test_removal_requires_a_positive_integer(invalid):
    with pytest.raises(ValueError, match="removal_after"):
        EnrollmentConfig(removal_after=invalid)


@pytest.mark.parametrize("invalid", [False, {}, {"removal_after": 2}])
def test_invalid_enrollment_config_fails_before_the_first_week(invalid):
    engine = SimulationEngine(ODLEnvironment(), model_enrollment=True)
    with pytest.raises(TypeError, match="EnrollmentConfig"):
        MultiSemesterRunner(engine, 3, enrollment_config=invalid)


def test_explicit_threshold_and_removal_limit(monkeypatch):
    engine = _gap_engine(monkeypatch, {"late": 0.42})
    settings = EnrollmentConfig(return_threshold=0.50, removal_after=2)
    result = MultiSemesterRunner(engine, 4, enrollment_config=settings).run(_students("late"))
    rows = [t.enrollment["late"] for t in result.semester_results]
    assert [r.status for r in rows] == ["enrolled", "not_registered", "removed", "removed"]
    assert [r.consecutive_misses for r in rows] == [0, 1, 2, 2]
    assert not any(r.returned for r in rows)


def test_first_miss_is_immediate_removal_when_limit_is_one(monkeypatch):
    engine = _gap_engine(monkeypatch, {"s": 0.75})
    result = MultiSemesterRunner(engine, 3, enrollment_config=EnrollmentConfig(removal_after=1)).run(
        _students("s")
    )
    first, second, third = result.semester_results
    assert first.enrollment["s"].pending_nonrenewal
    assert not first.enrollment["s"].ever_left
    assert second.enrollment["s"].status == third.enrollment["s"].status == "removed"
    assert not second.states and not third.states
    assert result.final_states["s"] is first.states["s"]


def test_each_return_resets_the_streak_but_keeps_the_history(monkeypatch):
    engine = _gap_engine(monkeypatch, {"s": 0.45}, repeat=True)
    runner = MultiSemesterRunner(engine, 5, enrollment_config=EnrollmentConfig(removal_after=2))
    terms = runner.run(_students("s")).semester_results
    rows = [t.enrollment["s"] for t in terms]
    assert [r.consecutive_misses for r in rows] == [0, 1, 0, 1, 0]
    assert [r.returned for r in rows] == [False, False, True, False, True]
    assert [r.ever_left for r in rows] == [False, True, True, True, True]
    assert all(r.status != "removed" for r in rows)


def test_return_then_withdrawal_counts_as_one_return_and_stays_withdrawn(monkeypatch):
    engine = _gap_engine(monkeypatch, {"s": 0.50})
    decide = engine.baulke.on_post_peer_step

    def withdraw_on_return(ctx):
        decide(ctx)
        if engine._weeks_elapsed == 29:
            ctx.state.dropout_phase = 5

    monkeypatch.setattr(engine.baulke, "on_post_peer_step", withdraw_on_return)
    _, _, back, later = MultiSemesterRunner(engine, 4).run(_students("s")).semester_results
    assert back.enrollment["s"].returned and back.enrollment["s"].ever_left
    assert back.states["s"].enrollment is back.enrollment["s"]
    assert back.states["s"].dropout_week == 29
    assert back.enrollment["s"].status == later.enrollment["s"].status == "withdrawn"
    assert not later.enrollment["s"].returned and later.enrollment["s"].ever_left
    assert not later.states


def _observe_term_starts(monkeypatch, engine):
    """Observe engagement after initialization and before the first weekly update."""
    starts = []
    step = engine._simulate_student_week

    def capture(student, state, week, context):
        if week == 1:
            starts.append((state.current_engagement, student.base_engagement_probability))
        return step(student, state, week, context)

    monkeypatch.setattr(engine, "_simulate_student_week", capture)
    return starts


@pytest.mark.parametrize("seed", [42, 7, 123])
def test_second_term_starts_from_the_carried_persona_unless_recovery_is_numeric(monkeypatch, seed):
    engine = _gap_engine(monkeypatch, {}, seed=seed)
    starts = _observe_term_starts(monkeypatch, engine)
    MultiSemesterRunner(engine, 2).run(_students("s"))
    assert len(starts) == 2
    assert starts[1][0] == starts[1][1]

    engine = _gap_engine(monkeypatch, {}, seed=seed)
    starts = _observe_term_starts(monkeypatch, engine)
    carry = SemesterCarryOverConfig(engagement_recovery=0.05)
    first, _ = MultiSemesterRunner(engine, 2, carry_over=carry).run(_students("s")).semester_results
    previous = first.states["s"].current_engagement
    assert starts[1][0] == pytest.approx(min(previous + 0.05, max(previous, 0.80)))


def test_two_missed_terms_preserve_identity_transcript_and_passed_courses(monkeypatch):
    student = _students("last")[0]
    engine = _gap_engine(monkeypatch, {"last": 0.35})
    starts = _observe_term_starts(monkeypatch, engine)
    run = engine.run
    snapshots = []

    def capture(entrants, **kwargs):
        if len(snapshots) == 3:
            [back] = entrants
            assert (back.id, back.display_id) == (student.id, student.display_id)
            assert back.base_dropout_risk == student.base_dropout_risk
            assert back.perceived_cost_benefit == pytest.approx(0.41)
            state = snapshots[0]["last"]
            start = kwargs["initial_state_overrides"]["last"]
            assert start["dropout_phase"] == 0
            for key in ("cumulative_gpa", "gpa_count", "gpa_points_sum",
                        "perceived_mastery_sum", "perceived_mastery_count"):
                assert start[key] == getattr(state, key)
            assert "current_engagement" not in start
            assert start["exhaustion"].exhaustion_level == pytest.approx(
                state.exhaustion.exhaustion_level * 0.4 ** 2
            )
        records, states, network = run(entrants, **kwargs)
        snapshots.append(deepcopy(states))
        return records, states, network

    monkeypatch.setattr(engine, "run", capture)
    first, gap1, gap2, back = MultiSemesterRunner(engine, 4).run([student]).semester_results
    assert not gap1.states and not gap2.states
    assert len(starts) == 2
    assert starts[-1][0] == starts[-1][1]
    assert first.states["last"] == snapshots[0]["last"]
    assert first.states["last"].course_outcomes is not back.states["last"].course_outcomes
    before = student_course_totals(first.states.values())
    assert before.passed > 0 and before.graded > 0
    assert student_course_totals([first.states["last"], back.states["last"]]).passed == (
        before.passed + student_course_totals(back.states.values()).passed
    )
    assert back.enrollment["last"].returned
    assert back.states["last"].gpa_count >= first.states["last"].gpa_count > 0


def test_peer_links_decay_once_per_break_and_during_the_gap(monkeypatch):
    engine = _gap_engine(monkeypatch, {"absent": 0.50})
    run = engine.run
    observed = []

    def capture(entrants, **kwargs):
        if engine._weeks_elapsed == 28:
            link = kwargs["initial_network"].get_link("absent", "peer")
            observed.append(link.strength)
        records, states, network = run(entrants, **kwargs)
        if engine._weeks_elapsed == 14:
            network.add_link("absent", "peer", strength=1.0)
        return records, states, network

    monkeypatch.setattr(engine, "run", capture)
    first, gap, back = MultiSemesterRunner(engine, 3).run(_students("absent", "peer")).semester_results
    assert first.network.get_link("absent", "peer").strength == 1.0
    assert gap.network.get_link("absent", "peer").strength == pytest.approx(1.0 - 0.30 - 14 * 0.02)
    assert observed == pytest.approx([1.0 - 2 * 0.30 - 14 * 0.02])
    assert back.enrollment["absent"].returned


def test_an_enrollment_config_alone_never_enables_registration(monkeypatch):
    engine = _gap_engine(monkeypatch, {"s": 0.50})
    engine.model_enrollment = False
    result = MultiSemesterRunner(
        engine, 3, enrollment_config=EnrollmentConfig(removal_after=1),
    ).run(_students("s"))
    assert all(term.enrollment is None and "s" in term.states for term in result.semester_results)


@pytest.mark.parametrize("seed", [42, 7, 123])
def test_one_return_leaves_other_students_unchanged_without_peers(monkeypatch, seed):
    students = _students("first", "away", "last")

    def run(score):
        engine = _gap_engine(monkeypatch, {"away": score}, seed=seed)
        engine.theories = [t for t in engine.theories if t is not engine.epstein_axtell]
        return MultiSemesterRunner(engine, 4).run(students)

    back, absent = run(0.45), run(0.10)
    assert "away" in back.semester_results[2].states
    assert "away" not in absent.semester_results[2].states
    for left, right in zip(back.semester_results, absent.semester_results, strict=True):
        for sid in ("first", "last"):
            assert left.states[sid] == right.states[sid]
            assert left.enrollment[sid] == right.enrollment[sid]
        assert [r for r in left.records if r.student_id != "away"] == [
            r for r in right.records if r.student_id != "away"
        ]
