"""
ODLEnvironment: Simulated Open and Distance Learning environment.

Models the structural elements of an ODL institution: courses, weekly
schedule, LMS interactions, forums, assignments, and examinations.
This is the "TinyWorld" equivalent for educational simulation.
"""

from __future__ import annotations

import datetime
import logging
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from numbers import Integral

logger = logging.getLogger(__name__)


def _default_semester_name() -> str:
    now = datetime.date.today()
    month = now.month
    year = now.year
    if month >= 8:
        return f"Fall {year}"
    elif month >= 6:
        return f"Summer {year}"
    else:
        return f"Spring {year}"


@dataclass
class Course:
    """A single course in the ODL program."""
    id: str
    name: str
    difficulty: float = 0.5  # 0-1
    weekly_workload_hours: float = 5.0
    has_forum: bool = True
    has_live_sessions: bool = False
    num_assignments: int = 4
    midterm_week: int = 7
    final_week: int = 14
    assignment_weeks: list[int] = field(default_factory=lambda: [3, 6, 10, 13])

    # Moore (1993): Transactional Distance Theory
    structure_level: float = 0.5  # 0-1; rigidity of course pacing/requirements
    dialogue_frequency: float = 0.3  # 0-1; instructor-initiated communication rate
    instructor_responsiveness: float = 0.5  # 0-1; speed/quality of instructor replies


def reject_repeated_ids(course_ids: Iterable[str], owner: str) -> None:
    """Raise when a course id occurs twice: results are stored once per id."""
    seen: set[str] = set()
    for course_id in course_ids:
        if course_id in seen:
            raise ValueError(f"{owner} repeats course id {course_id!r}; course ids must be unique")
        seen.add(course_id)


def _check_week(week: object, name: str, first: int) -> None:
    """Raise ValueError unless week is an integer of at least ``first``."""
    if not isinstance(week, Integral) or isinstance(week, bool) or week < first:
        raise ValueError(f"{name} must be an integer of at least {first}, got {week!r}")


def _check_course_weeks(course: Course) -> None:
    """Raise ValueError for a week that cannot occur or an exam order without a final."""
    owner = f"course {course.id!r}"
    _check_week(course.midterm_week, f"{owner}: midterm_week", first=0)
    _check_week(course.final_week, f"{owner}: final_week", first=0)
    if not isinstance(course.assignment_weeks, Sequence) or isinstance(course.assignment_weeks, str):
        raise ValueError(f"{owner}: assignment_weeks must be a list, got {course.assignment_weeks!r}")
    for week in course.assignment_weeks:
        _check_week(week, f"{owner}: assignment_weeks", first=1)
    if course.midterm_week >= 1 and 1 <= course.final_week <= course.midterm_week:
        raise ValueError(
            f"{owner}: the midterm must come before the final, got "
            f"midterm_week={course.midterm_week} and final_week={course.final_week}"
        )


@dataclass
class ODLEnvironment:
    """
    Simulated ODL environment representing one academic semester.

    Defines the temporal structure (weeks), available courses,
    interaction channels, and event schedule.

    ``None`` for ``courses`` or an event calendar means "use the defaults". An empty
    calendar means "no events"; an empty course list is rejected.

    The default courses are a fixed 14-week calendar and are not rescaled with
    ``total_weeks``: supply courses that fit another term length, because a course
    whose final is not inside the term has no outcome in modes that require one.
    Warnings identify exams and assignments beyond the term and any weeks
    remaining after all courses' exams and assignments have ended.

    Raises:
        ValueError: If :meth:`validate` finds invalid weeks or course ids. The engine
            repeats that check when a run starts, because the fields can be changed.
    """
    semester_name: str = field(default_factory=_default_semester_name)
    total_weeks: int = 14
    courses: list[Course] | None = None

    # Events that occur at specific weeks (week -> event description)
    scheduled_events: dict[int, str] | None = None

    # Positive events that counter negative environmental pressure
    positive_events: dict[int, str] | None = None

    def __post_init__(self) -> None:
        _check_week(self.total_weeks, "total_weeks", first=1)
        if self.courses is None:
            self.courses = self._default_courses()
        if self.scheduled_events is None:
            self.scheduled_events = self._default_events()
        if self.positive_events is None:
            self.positive_events = self._default_positive_events()
        self._checked_schedule: tuple | None = None
        self.validate()
        self._course_index: dict[str, Course] = {c.id: c for c in self.courses}

    def validate(self) -> None:
        """Raise ``ValueError`` for weeks or course ids that a run cannot use.

        Weeks are integers. An exam week of 0 means that the course has no such exam;
        ``total_weeks``, assignment weeks and event weeks start at 1. A midterm comes
        before the final: in a shared week one exam draw would stand for both and the
        course could never have a final.
        """
        _check_week(self.total_weeks, "total_weeks", first=1)
        if not self.courses:
            raise ValueError("courses must not be empty; use None for the default courses")
        reject_repeated_ids((course.id for course in self.courses), "environment")
        for course in self.courses:
            _check_course_weeks(course)
        for name in ("scheduled_events", "positive_events"):
            calendar = getattr(self, name)
            if not isinstance(calendar, dict):
                raise ValueError(f"{name} must be a dictionary of week -> event, got {calendar!r}")
            for week in calendar:
                _check_week(week, name, first=1)

        # Freeze the dates so in-place edits are visible at the next run.
        # Remember matching calendars too, so a later mismatch is reported again.
        schedule = self.total_weeks, tuple(
            (c.id, c.midterm_week, c.final_week, tuple(c.assignment_weeks)) for c in self.courses
        )
        if schedule != self._checked_schedule:
            self._warn_about_course_horizon(self.courses)
            self._checked_schedule = schedule

    def _warn_about_course_horizon(self, courses: Sequence[Course]) -> None:
        """Report when the term ends before or after the course calendar."""
        last_week = 0
        for course in courses:
            last_assignment = max(course.assignment_weeks, default=0)
            last_week = max(last_week, course.midterm_week, course.final_week, last_assignment)
            late = []
            for name in ("midterm_week", "final_week"):
                if getattr(course, name) > self.total_weeks:
                    late.append(f"{name}={getattr(course, name)}")
            weeks = [week for week in course.assignment_weeks if week > self.total_weeks]
            if weeks:
                late.append(f"assignment_weeks={weeks}")
            if late:
                logger.warning(
                    "course %r: %s after the last week of the term (%d); "
                    "they do not take place", course.id, ", ".join(late), self.total_weeks,
                )
        if last_week < self.total_weeks:
            logger.warning(
                "Courses %r have no assignments or exams scheduled in weeks %d through %d",
                [course.id for course in courses], int(last_week) + 1, self.total_weeks,
            )

    def _default_courses(self) -> list[Course]:
        """Generate a default set of ODL courses."""
        return [
            Course(
                id="CS101", name="Introduction to Computer Science",
                difficulty=0.4, weekly_workload_hours=5, has_forum=True,
                has_live_sessions=True, num_assignments=4,
                structure_level=0.6, dialogue_frequency=0.5, instructor_responsiveness=0.6,
            ),
            Course(
                id="MATH201", name="Statistics for Social Sciences",
                difficulty=0.6, weekly_workload_hours=6, has_forum=True,
                has_live_sessions=False, num_assignments=5,
                assignment_weeks=[2, 5, 8, 11, 13],
                structure_level=0.7, dialogue_frequency=0.2, instructor_responsiveness=0.4,
            ),
            Course(
                id="EDU301", name="Foundations of Distance Education",
                difficulty=0.3, weekly_workload_hours=4, has_forum=True,
                has_live_sessions=True, num_assignments=3,
                assignment_weeks=[4, 9, 13],
                structure_level=0.3, dialogue_frequency=0.6, instructor_responsiveness=0.7,
            ),
            Course(
                id="PSY202", name="Educational Psychology",
                difficulty=0.5, weekly_workload_hours=5, has_forum=True,
                has_live_sessions=False, num_assignments=4,
                structure_level=0.5, dialogue_frequency=0.3, instructor_responsiveness=0.5,
            ),
        ]

    def _default_events(self) -> dict[int, str]:
        return {
            1: "semester_start",
            3: "first_assignment_deadline",
            7: "midterm_exams",
            10: "registration_withdrawal_deadline",
            13: "final_assignment_deadline",
            14: "final_exams",
        }

    def _default_positive_events(self) -> dict[int, str]:
        """Keep one event per week, in order, for as many events as fit.

        If a scaled week is taken, shift the later event to the next free week.
        """
        w = self.total_weeks
        events = (
            (1, "orientation_welcome"),
            (int(w * 0.25), "financial_aid_disbursement"),
            (int(w * 0.50), "semester_break"),
            (int(w * 0.75), "peer_study_group"),
        )
        calendar = {}
        previous = 0
        for week, event in events:
            week = max(week, previous + 1)
            if week > w:
                break
            calendar[week] = event
            previous = week
        return calendar

    def get_week_context(self, week: int) -> dict:
        """Get the environmental context for a given week."""
        active_assignments = []
        for course in self.courses:
            if week in course.assignment_weeks:
                active_assignments.append(course.id)

        is_exam_week = any(
            week == c.midterm_week or week == c.final_week
            for c in self.courses
        )

        return {
            "week": week,
            "semester_progress": week / self.total_weeks,
            "event": self.scheduled_events.get(week, "regular_week"),
            "active_assignments": active_assignments,
            "is_exam_week": is_exam_week,
            "total_workload_hours": sum(c.weekly_workload_hours for c in self.courses),
            "lms_available": True,  # Simplified; could model outages
            "positive_event": self.positive_events.get(week),
        }

    def get_course_by_id(self, course_id: str) -> Course | None:
        return self._course_index.get(course_id)
