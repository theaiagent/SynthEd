"""Weeks, course ids and calendars that ODLEnvironment refuses or reports at build and run time."""

from __future__ import annotations

import json
import logging

import numpy as np
import pytest

from synthed.agents.persona import StudentPersona
from synthed.pipeline_config import PipelineConfig
from synthed.simulation.engine import SimulationEngine
from synthed.simulation.environment import Course, ODLEnvironment


def _course(course_id: str = "A", **settings) -> Course:
    return Course(id=course_id, name=course_id, **settings)


def _saved(course: dict, **environment) -> dict:
    return {"environment": {"courses": [{"id": "A", "name": "A", **course}], **environment}}


_BAD_WEEKS = [
    ("final_week", 13.5), ("midterm_week", 7.5), ("final_week", -4), ("midterm_week", -1),
    ("final_week", float("nan")), ("final_week", "14"), ("midterm_week", True), ("final_week", None),
    ("assignment_weeks", [0, -2, 15, 40]), ("assignment_weeks", [3, 0]), ("assignment_weeks", [2.5]),
    ("assignment_weeks", 3), ("assignment_weeks", None),
]


class TestCourseWeeks:
    @pytest.mark.parametrize("name,value", _BAD_WEEKS)
    def test_invalid_week_is_rejected_at_build(self, name, value):
        with pytest.raises(ValueError, match=rf"course 'A': {name}"):
            ODLEnvironment(courses=[_course(**{name: value})])

    @pytest.mark.parametrize("name,value", _BAD_WEEKS)
    def test_invalid_week_is_rejected_in_a_saved_configuration(self, name, value):
        with pytest.raises(ValueError, match=rf"course 'A': {name}"):
            PipelineConfig.from_dict(_saved({name: value}))

    @pytest.mark.parametrize("name,value", [
        ("midterm_week", 30), ("final_week", 30), ("assignment_weeks", [3, 15, 40]),
    ])
    @pytest.mark.parametrize("saved", [False, True])
    def test_week_after_the_term_is_reported(self, name, value, saved, caplog):
        settings = {"midterm_week": 0, "final_week": 0, name: value}
        with caplog.at_level(logging.WARNING, logger="synthed.simulation.environment"):
            if saved:
                PipelineConfig.from_dict(_saved(settings, total_weeks=14))
            else:
                ODLEnvironment(total_weeks=14, courses=[_course(**settings)])

        [message] = [r.getMessage() for r in caplog.records]
        late = [w for w in (value if isinstance(value, list) else [value]) if w > 14]
        assert "'A'" in message and name in message and "14" in message
        assert all(str(week) in message for week in late)

    def test_other_integer_types_and_sequences_are_accepted(self):
        courses = [
            _course("RANGE", assignment_weeks=range(2, 14)),
            _course("NUMPY", assignment_weeks=list(np.arange(2, 14)), final_week=np.int64(14)),
            _course("TUPLE", assignment_weeks=(3, 6)),
        ]
        environment = ODLEnvironment(total_weeks=np.int64(14), courses=courses)
        _, states, _ = SimulationEngine(environment, seed=42).run([StudentPersona(id="s")])
        assert set(states["s"].courses_enrolled) == {"RANGE", "NUMPY", "TUPLE"}

    def test_default_environment_is_not_reported(self, caplog):
        with caplog.at_level(logging.WARNING):
            ODLEnvironment()
        assert not caplog.records

    @pytest.mark.parametrize(("weeks", "warning"), [(7, "final_week=14"), (20, "weeks 15 through 20")])
    def test_run_reports_changed_horizon_once(self, weeks, warning, caplog):
        env = ODLEnvironment()
        engine = SimulationEngine(env, seed=42)
        env.total_weeks = weeks
        with caplog.at_level(logging.WARNING, logger="synthed.simulation.environment"):
            engine.run([StudentPersona(id="s")])
            assert warning in caplog.text
            caplog.clear()
            engine.run([StudentPersona(id="s")])
            assert warning not in caplog.text

    def test_run_rechecks_in_place_assignment_edits_when_calendar_is_restored(self, caplog):
        course = _course(final_week=0, assignment_weeks=[14])
        with caplog.at_level(logging.WARNING, logger="synthed.simulation.environment"):
            env = ODLEnvironment(total_weeks=20, courses=[course])
            assert "weeks 15 through 20" in caplog.text
            engine = SimulationEngine(env, seed=42)
            caplog.clear()
            engine.run([StudentPersona(id="s")])
            assert "weeks 15 through 20" not in caplog.text
            course.assignment_weeks.append(20)
            engine.run([StudentPersona(id="s")])
            assert "weeks 15 through 20" not in caplog.text
            course.assignment_weeks.pop()
            engine.run([StudentPersona(id="s")])
            assert "weeks 15 through 20" in caplog.text

    @pytest.mark.parametrize("weeks", [6, 7])
    def test_default_courses_report_exams_past_a_short_term(self, weeks, caplog):
        with caplog.at_level(logging.WARNING, logger="synthed.simulation.environment"):
            env = ODLEnvironment(total_weeks=weeks)
        for course in env.courses:
            [message] = [r.message for r in caplog.records if course.id in r.message]
            assert "final_week=14" in message
            assert ("midterm_week=7" in message) == (weeks == 6)

    @pytest.mark.parametrize("weeks", [20, 28])
    def test_default_courses_report_weeks_after_the_last_exam(self, weeks, caplog):
        with caplog.at_level(logging.WARNING, logger="synthed.simulation.environment"):
            env = ODLEnvironment(total_weeks=weeks)
        [message] = [r.message for r in caplog.records]
        assert all(course.id in message for course in env.courses)
        assert f"weeks 15 through {weeks}" in message
        assert "no assignments or exams" in message

    @pytest.mark.parametrize("settings", [
        {"assignment_weeks": [16, 20]}, {"midterm_week": 20}, {"final_week": 20},
    ])
    def test_any_course_can_reach_the_end_of_the_term(self, settings, caplog):
        dates = {"midterm_week": 0, "final_week": 0, "assignment_weeks": [], **settings}
        with caplog.at_level(logging.WARNING, logger="synthed.simulation.environment"):
            ODLEnvironment(total_weeks=20, courses=[_course("A"), _course("B", **dates)])
        assert not caplog.records

    def test_last_assignment_can_follow_the_last_exam(self, caplog):
        with caplog.at_level(logging.WARNING, logger="synthed.simulation.environment"):
            ODLEnvironment(total_weeks=20, courses=[_course("A", assignment_weeks=[17, 10]), _course("B")])
        [message] = [r.message for r in caplog.records]
        assert "weeks 18 through 20" in message

    def test_no_exams_or_assignments_leaves_the_whole_term_available(self, caplog):
        course = _course(midterm_week=0, final_week=0, assignment_weeks=[])
        with caplog.at_level(logging.WARNING, logger="synthed.simulation.environment"):
            env = ODLEnvironment(courses=[course])
        assert "weeks 1 through 14" in caplog.text
        assert env.courses == [course]

    def test_exam_order_and_repeated_ids_are_checked_at_build(self):
        with pytest.raises(ValueError, match="midterm must come before the final"):
            ODLEnvironment(courses=[_course(midterm_week=14, final_week=14)])
        with pytest.raises(ValueError, match="repeats course id 'A'"):
            ODLEnvironment(courses=[_course(), _course()])

    def test_course_changed_after_the_build_is_checked_at_the_run(self):
        environment = ODLEnvironment(courses=[_course()])
        environment.courses[0].final_week = 13.5
        engine = SimulationEngine(environment, seed=42)
        before = engine.rng.bit_generator.state

        with pytest.raises(ValueError, match="course 'A': final_week"):
            engine.run([StudentPersona(id="s")])

        assert engine.rng.bit_generator.state == before


class TestCalendars:
    @pytest.mark.parametrize("name", ["scheduled_events", "positive_events"])
    def test_empty_calendar_means_no_events(self, name):
        environment = ODLEnvironment(**{name: {}})
        assert getattr(environment, name) == {}
        reloaded = PipelineConfig.from_dict({"environment": {name: {}}})
        assert getattr(reloaded.environment, name) == {}

    @pytest.mark.parametrize("name", ["courses", "scheduled_events", "positive_events"])
    def test_none_means_the_defaults(self, name):
        default = getattr(ODLEnvironment(), name)
        assert default
        assert getattr(ODLEnvironment(**{name: None}), name) == default
        assert getattr(PipelineConfig.from_dict({"environment": {name: None}}).environment, name) == default

    @pytest.mark.parametrize("seed", [42, 7, 123])
    def test_empty_calendar_runs_like_a_calendar_without_events_in_the_term(self, seed):
        def outcome(events):
            engine = SimulationEngine(ODLEnvironment(positive_events=events), seed=seed)
            _, states, _ = engine.run([
                StudentPersona(id=str(i), base_engagement_probability=0.3) for i in range(40)
            ])
            return [state.weekly_engagement_history for state in states.values()]

        assert outcome({}) == outcome({99: "none"})
        assert outcome({}) != outcome(None)

    @pytest.mark.parametrize("name", ["scheduled_events", "positive_events"])
    @pytest.mark.parametrize("week", [0, -1, 2.5, True, "3"])
    def test_invalid_event_week_is_rejected(self, name, week):
        with pytest.raises(ValueError, match=name):
            ODLEnvironment(**{name: {week: "event"}})

    @pytest.mark.parametrize("name", ["scheduled_events", "positive_events"])
    def test_calendar_that_is_not_a_dictionary_is_rejected(self, name):
        with pytest.raises(ValueError, match=f"{name} must be a dictionary"):
            ODLEnvironment(**{name: [3]})

    @pytest.mark.parametrize("weeks", [0, -5, 13.5, True, "14", None])
    def test_invalid_horizon_is_rejected(self, weeks):
        with pytest.raises(ValueError, match="total_weeks"):
            ODLEnvironment(total_weeks=weeks)

    def test_empty_course_list_is_rejected(self):
        with pytest.raises(ValueError, match="courses"):
            ODLEnvironment(courses=[])
        with pytest.raises(ValueError, match="courses"):
            PipelineConfig.from_dict({"environment": {"courses": []}})

    def test_configuration_without_events_survives_save_and_load(self):
        config = PipelineConfig(environment=ODLEnvironment(scheduled_events={}, positive_events={5: "x"}))
        restored = PipelineConfig.from_dict(json.loads(json.dumps(config.to_dict())))
        assert restored.environment == config.environment


class TestStartingCourseList:
    def test_course_that_the_environment_does_not_have_is_rejected(self):
        engine = SimulationEngine(ODLEnvironment(courses=[_course("A"), _course("B")]), seed=42)
        before = engine.rng.bit_generator.state

        with pytest.raises(ValueError, match="student 's'.*'UNKNOWN'"):
            engine.run(
                [StudentPersona(id="s", enrolled_courses=2)],
                initial_state_overrides={"s": {"courses_active": ["B", "UNKNOWN"]}},
            )

        assert engine.rng.bit_generator.state == before
