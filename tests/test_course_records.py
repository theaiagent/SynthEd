"""Per-course assessment records: what the engine stores for each enrolled course."""

from __future__ import annotations

from dataclasses import fields

import pytest

from synthed.agents.factory import StudentFactory
from synthed.agents.persona import StudentPersona
from synthed.simulation.engine import SimulationEngine
from synthed.simulation.engine_config import EngineConfig
from synthed.simulation.environment import Course, ODLEnvironment
from synthed.simulation.semester import MultiSemesterRunner
from synthed.simulation.state import InteractionRecord, SimulationState

_SEEDS = (42, 7, 123)
_N_STUDENTS = 40
_SHORT_RUN_WEEKS = 7
_AFTER_SHORT_RUN = 14
_SHORT_TERM_WEEKS = 3
_RECORDED_DECIMALS = 2
# Every student sits every exam.
_ALWAYS_SIT = EngineConfig(_EXAM_TAKE_HIGH_ENG_PROB=1.0, _EXAM_TAKE_ENG_THRESHOLD=0.0)
# State fields that existed before the per-course records, in positional order.
_EARLIER_FIELDS = (
    "student_id", "current_engagement", "academic_integration", "social_integration",
    "perceived_cost_benefit", "dropout_phase", "cumulative_gpa", "gpa_points_sum",
    "gpa_count", "perceived_mastery_sum", "perceived_mastery_count", "courses_active",
    "has_dropped_out", "dropout_week", "withdrawal_reason", "weekly_engagement_history",
    "missed_assignments_streak", "coi_state", "sdt_needs", "current_motivation_type",
    "exhaustion", "coping_factor", "env_shock_remaining", "env_shock_magnitude", "memory",
    "courses_enrolled", "final_scores_by_course", "final_courses_expected",
    "env_shock_active_week", "env_shock_last_processed_week",
)


def _run(seed: int, weeks: int | None = None):
    """Run the default courses; return the events and the states."""
    students = StudentFactory(seed=seed).generate_population(n=_N_STUDENTS)
    events, states, _ = SimulationEngine(ODLEnvironment(), seed=seed).run(students, weeks=weeks)
    return events, states


def _run_one(courses, *, weeks=_SHORT_TERM_WEEKS, active=None) -> SimulationState:
    """Run one student who takes ``courses``, or the ids in ``active`` if given."""
    student = StudentPersona(id="s", enrolled_courses=len(courses))
    engine = SimulationEngine(
        ODLEnvironment(courses=courses), seed=42, engine_config=_ALWAYS_SIT,
    )
    overrides = {"s": {"courses_active": active}} if active else None
    _, states, _ = engine.run([student], weeks=weeks, initial_state_overrides=overrides)
    return states["s"]


def _course(course_id: str, **settings) -> Course:
    defaults = {"midterm_week": 1, "final_week": _SHORT_TERM_WEEKS, "assignment_weeks": []}
    return Course(id=course_id, name=course_id, **{**defaults, **settings})


def _event_scores(
    events: list[InteractionRecord], kind: str, *, midterm_only: bool = False,
) -> dict[tuple[str, str], list[float]]:
    """Published (rounded) scores by student and course, in order."""
    scores: dict[tuple[str, str], list[float]] = {}
    for event in events:
        if event.interaction_type != kind:
            continue
        if midterm_only and event.metadata["exam_type"] != "midterm":
            continue
        scores.setdefault((event.student_id, event.course_id), []).append(event.quality_score)
    return scores


def _stored_scores(states: dict[str, SimulationState]) -> dict[str, dict]:
    """Stored scores by kind, then by student and course; empty lists left out."""
    stored: dict[str, dict] = {"assignment": {}, "forum": {}, "midterm": {}}
    for sid, state in states.items():
        for cid, record in state.course_records.items():
            midterm = [] if record.midterm_score is None else [record.midterm_score]
            for kind, scores in (("assignment", record.assignment_scores),
                                 ("forum", record.forum_scores), ("midterm", midterm)):
                if scores:
                    stored[kind][sid, cid] = list(scores)
    return stored


def _assert_matches_events(events, states) -> None:
    """Every stored score is the score of an event of the same student and course."""
    published = {
        "assignment": _event_scores(events, "assignment_submit"),
        "forum": _event_scores(events, "forum_post"),
        "midterm": _event_scores(events, "exam", midterm_only=True),
    }
    rounded = {
        kind: {key: [round(s, _RECORDED_DECIMALS) for s in scores]
               for key, scores in by_course.items()}
        for kind, by_course in _stored_scores(states).items()
    }
    assert all(published.values())
    assert rounded == published


def _assert_matches_graded_items(state: SimulationState) -> None:
    """The records and finals hold every item that the grade averages counted."""
    records = state.course_records.values()
    scores = [s for r in records for s in r.assignment_scores]
    scores += [r.midterm_score for r in records if r.midterm_score is not None]
    scores += state.final_scores_by_course.values()
    assert len(scores) == state.gpa_count == state.perceived_mastery_count
    assert sum(scores) == pytest.approx(state.perceived_mastery_sum)


class TestRecordSetup:
    @pytest.mark.parametrize("seed", _SEEDS)
    def test_every_enrolled_course_has_a_record(self, seed):
        _, states = _run(seed)

        for state in states.values():
            assert tuple(state.course_records) == state.courses_enrolled
            assert all(r.midterm_expected and r.has_forum for r in state.course_records.values())

    def test_course_unknown_to_the_environment_has_no_record(self):
        state = _run_one([_course("A"), _course("B")], active=["UNKNOWN", "B"])

        assert state.courses_enrolled == ("UNKNOWN", "B")
        assert set(state.course_records) == {"B"}

    def test_midterm_is_expected_only_inside_the_horizon(self):
        courses = [
            _course("LAST_WEEK", midterm_week=_SHORT_RUN_WEEKS, final_week=_AFTER_SHORT_RUN),
            _course("LATER", midterm_week=_SHORT_RUN_WEEKS + 1, final_week=_AFTER_SHORT_RUN),
            _course("NO_MIDTERM", midterm_week=0),
        ]

        state = _run_one(courses, weeks=_SHORT_RUN_WEEKS)

        expected = {cid: r.midterm_expected for cid, r in state.course_records.items()}
        assert expected == {"LAST_WEEK": True, "LATER": False, "NO_MIDTERM": False}
        assert state.course_records["LATER"].midterm_score is None

    def test_forum_flag_follows_the_course(self):
        state = _run_one([_course("FORUM"), _course("NO_FORUM", has_forum=False)])

        assert {cid: r.has_forum for cid, r in state.course_records.items()} == {
            "FORUM": True, "NO_FORUM": False,
        }
        assert state.course_records["NO_FORUM"].forum_scores == []

    def test_records_cannot_be_supplied_as_an_override(self):
        student = StudentPersona(id="s")

        with pytest.raises(ValueError, match="course_records is engine-owned"):
            SimulationEngine(ODLEnvironment(), seed=42).run(
                [student], weeks=1, initial_state_overrides={"s": {"course_records": {}}},
            )

    def test_earlier_fields_keep_their_positions(self):
        values = [object() for _ in _EARLIER_FIELDS]

        state = SimulationState(*values)

        assert tuple(f.name for f in fields(SimulationState))[:len(values)] == _EARLIER_FIELDS
        assert all(
            getattr(state, name) is value
            for name, value in zip(_EARLIER_FIELDS, values, strict=True)
        )


class TestRecordedScores:
    @pytest.mark.parametrize("weeks", [None, _SHORT_RUN_WEEKS])
    @pytest.mark.parametrize("seed", _SEEDS)
    def test_records_add_up_to_the_graded_items(self, seed, weeks):
        _, states = _run(seed, weeks)

        for state in states.values():
            _assert_matches_graded_items(state)

    @pytest.mark.parametrize("weeks", [None, _SHORT_RUN_WEEKS])
    @pytest.mark.parametrize("seed", _SEEDS)
    def test_every_assignment_slot_is_counted_as_due(self, seed, weeks):
        _, states = _run(seed, weeks)
        env = ODLEnvironment()
        staying = [s for s in states.values() if not s.has_dropped_out]

        assert staying
        for state in staying:
            for course_id, record in state.course_records.items():
                slots = env.get_course_by_id(course_id).assignment_weeks
                assert record.assignments_due == sum(
                    week <= (weeks or env.total_weeks) for week in slots)

    @pytest.mark.parametrize("seed", _SEEDS)
    def test_scores_belong_to_the_course_of_their_event(self, seed):
        events, states = _run(seed)

        _assert_matches_events(events, states)

    @pytest.mark.parametrize("kind", ["assignment", "forum", "midterm"])
    @pytest.mark.parametrize("seed", _SEEDS)
    def test_scores_are_not_rounded(self, seed, kind):
        _, states = _run(seed)

        scores = [s for by_course in _stored_scores(states)[kind].values() for s in by_course]
        assert any(score != round(score, _RECORDED_DECIMALS) for score in scores)

    def test_assignment_slots_are_counted_per_course(self):
        courses = [
            _course("MANY", assignment_weeks=[1, 2, 3]),
            _course("ONE", assignment_weeks=[2]),
            _course("LATER", assignment_weeks=[_SHORT_TERM_WEEKS + 1]),
        ]

        state = _run_one(courses)

        assert not state.has_dropped_out
        due = {cid: r.assignments_due for cid, r in state.course_records.items()}
        assert due == {"MANY": 3, "ONE": 1, "LATER": 0}

    @pytest.mark.parametrize("seed", _SEEDS)
    def test_missed_midterm_has_no_score_but_stays_expected(self, seed):
        events, states = _run(seed)
        sat = set(_event_scores(events, "exam", midterm_only=True))

        missed = [
            record for sid, state in states.items() if not state.has_dropped_out
            for cid, record in state.course_records.items() if (sid, cid) not in sat
        ]

        assert missed
        assert all(r.midterm_expected and r.midterm_score is None for r in missed)

    def test_course_without_a_record_is_skipped(self):
        course = _course("A", assignment_weeks=[1])
        engine = SimulationEngine(
            ODLEnvironment(courses=[course]), seed=42, engine_config=_ALWAYS_SIT,
        )
        state = SimulationState("s", courses_active=["A"])

        engine._simulate_student_week(StudentPersona(id="s"), state, 1, {})

        # The midterm and the assignment were simulated, submitted or not.
        assert {item["event_type"] for item in state.memory} & {"assignment", "missed_assignment"}
        assert "exam" in {item["event_type"] for item in state.memory}
        assert state.course_records == {}


@pytest.mark.parametrize("seed", _SEEDS)
def test_each_semester_has_its_own_records(seed):
    students = StudentFactory(seed=seed).generate_population(n=_N_STUDENTS)
    engine = SimulationEngine(ODLEnvironment(), seed=seed)

    result = MultiSemesterRunner(engine, n_semesters=2).run(students)

    first, second = result.semester_results
    assert set(first.states) & set(second.states)
    for semester in (first, second):
        _assert_matches_events(semester.records, semester.states)
