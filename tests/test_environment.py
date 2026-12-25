"""Tests for ODLEnvironment."""

import pytest

from synthed.simulation.environment import ODLEnvironment


class TestODLEnvironment:
    def test_default_courses_created(self):
        env = ODLEnvironment()
        assert len(env.courses) == 4

    def test_week_context_exam_weeks(self):
        env = ODLEnvironment()
        ctx_7 = env.get_week_context(7)
        assert ctx_7["is_exam_week"] is True  # midterm week
        ctx_14 = env.get_week_context(14)
        assert ctx_14["is_exam_week"] is True  # final week
        ctx_5 = env.get_week_context(5)
        assert ctx_5["is_exam_week"] is False

    @pytest.mark.parametrize(("weeks", "event_weeks"), [
        (1, (1,)), (2, (1, 2)), (3, (1, 2, 3)),
        (4, (1, 2, 3, 4)), (5, (1, 2, 3, 4)), (6, (1, 2, 3, 4)),
        (7, (1, 2, 3, 5)), (8, (1, 2, 4, 6)), (9, (1, 2, 4, 6)),
        (10, (1, 2, 5, 7)), (11, (1, 2, 5, 8)), (12, (1, 3, 6, 9)),
        (13, (1, 3, 6, 9)), (14, (1, 3, 7, 10)),
    ])
    def test_default_positive_events_keep_their_order(self, weeks, event_weeks):
        env = ODLEnvironment(total_weeks=weeks)
        events = ("orientation_welcome", "financial_aid_disbursement", "semester_break", "peer_study_group")
        expected = dict(zip(event_weeks, events[:weeks], strict=True))
        assert env.positive_events == expected
        for week, event in expected.items():
            assert env.get_week_context(week)["positive_event"] == event

    @pytest.mark.parametrize("calendar", [{}, {1: "peer_study_group"}])
    def test_short_term_preserves_custom_positive_events(self, calendar):
        env = ODLEnvironment(total_weeks=2, positive_events=calendar.copy())
        assert env.positive_events == calendar

    def test_get_course_by_id(self):
        env = ODLEnvironment()
        course = env.get_course_by_id("CS101")
        assert course is not None
        assert course.name == "Introduction to Computer Science"
        assert env.get_course_by_id("NONEXIST") is None

    def test_get_course_by_id_returns_correct_course(self):
        env = ODLEnvironment()
        course = env.get_course_by_id("MATH201")
        assert course is not None
        assert course.id == "MATH201"
        assert course.name == "Statistics for Social Sciences"

    def test_course_index_exists(self):
        env = ODLEnvironment()
        assert hasattr(env, "_course_index")
        assert isinstance(env._course_index, dict)
        assert len(env._course_index) == len(env.courses)
        for c in env.courses:
            assert c.id in env._course_index

    def test_get_course_by_id_nonexistent_returns_none(self):
        env = ODLEnvironment()
        assert env.get_course_by_id("DOES_NOT_EXIST") is None
        assert env.get_course_by_id("") is None
