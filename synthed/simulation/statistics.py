"""Aggregate statistics computed from simulation states."""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

import numpy as np

from ..utils.histogram import value_histogram
from .enrollment import EnrollmentRecord, current_dropouts

if TYPE_CHECKING:
    from .state import SimulationState

# Widths of the histograms in the summary: presentation resolution for the
# charts, finer than any bin a chart draws, and not model parameters.
_ENGAGEMENT_BIN_WIDTH = 0.005
_GPA_BIN_WIDTH = 0.01

_OUTCOME_LABELS = ("Distinction", "Pass", "Fail", "Withdrawn")
_PASSING_OUTCOMES = frozenset({"Distinction", "Pass"})


@dataclass(frozen=True)
class StudentCourseTotals:
    """What one student took, passed and was graded in."""

    taken: int                 # enrollments with an outcome, withdrawn ones included
    passed: int                # enrollments with Pass or Distinction
    graded: int                # enrollments with a grade
    mean_grade: float | None   # raw [0-1] mean over the graded ones, None without any


def student_course_totals(states: Iterable[SimulationState]) -> StudentCourseTotals:
    """Count one student's course enrollments over the states of their semesters.

    An enrollment whose final could not be offered inside the horizon has no
    outcome and is not counted as taken. In such a run a withdrawn student can
    have more courses taken than one who stayed. The mean gives every graded enrollment
    the same weight, a design decision (the model has no course credits). An
    enrollment without a grade, such as one whose final was not sat, is left out
    of the mean and is not a zero, so read ``mean_grade`` together with
    ``graded`` and ``taken``.
    """
    results = [result for state in states for result in state.course_outcomes.values()]
    # Sums are exact, so the mean does not depend on the order of the courses.
    grades = [result.grade for result in results if result.grade is not None]
    return StudentCourseTotals(
        taken=sum(result.outcome is not None for result in results),
        passed=sum(result.outcome in _PASSING_OUTCOMES for result in results),
        graded=len(grades),
        mean_grade=math.fsum(grades) / len(grades) if grades else None,
    )


def student_course_summary(
    semester_states: Sequence[dict[str, SimulationState]],
) -> dict[str, Any]:
    """Average the course totals over the students of all semesters.

    Every student has the same weight, whatever the number of their courses, and
    withdrawn students are included. ``mean_course_grade`` averages the students
    who have a grade; ``students_without_grade`` counts the others.
    """
    by_student: dict[str, list[SimulationState]] = {}
    for states in semester_states:
        for sid, state in states.items():
            by_student.setdefault(sid, []).append(state)
    totals = [student_course_totals(states) for states in by_student.values()]
    means = [t.mean_grade for t in totals if t.mean_grade is not None]
    n = len(totals)
    return {
        "students": n,
        "mean_courses_taken": sum(t.taken for t in totals) / n if n else None,
        "mean_courses_passed": sum(t.passed for t in totals) / n if n else None,
        "mean_courses_graded": sum(t.graded for t in totals) / n if n else None,
        "students_without_grade": n - len(means),
        "mean_course_grade": math.fsum(means) / len(means) if means else None,
    }


def _enrollment_rates(states: Iterable[SimulationState]) -> dict[str, Any]:
    """Outcome shares over the course enrollments of the given states."""
    results = [result for state in states for result in state.course_outcomes.values()]
    outcomes = Counter(result.outcome for result in results if result.outcome is not None)
    reasons = Counter(result.reason for result in results if result.reason is not None)
    assessed = outcomes.total()
    rates = {
        f"{label.lower()}_rate": outcomes[label] / assessed if assessed else None
        for label in _OUTCOME_LABELS
    }
    return {
        "enrollments": assessed,
        "enrollments_without_outcome": len(results) - assessed,
        **rates,
        "outcome_distribution": {label: outcomes[label] for label in _OUTCOME_LABELS},
        "reason_distribution": dict(sorted(reasons.items())),
    }


def course_outcome_summary(
    semester_states: Sequence[dict[str, SimulationState]],
) -> dict[str, Any]:
    """Outcome rates per course enrollment, in total and for each semester.

    The unit is student x course x semester, so a student counts once for every
    course taken in every term. Enrollments whose final could not be offered
    inside the horizon have no outcome; they are reported apart and enter no
    rate. A rate is ``None`` when no enrollment has an outcome. One student's
    enrollments are not independent observations.
    """
    return {
        "total": _enrollment_rates(
            state for states in semester_states for state in states.values()
        ),
        "by_semester": [
            {"semester": number, **_enrollment_rates(states.values())}
            for number, states in enumerate(semester_states, start=1)
        ],
    }


def enrollment_summary(
    semester: int, entrants: int, enrollment: dict[str, EnrollmentRecord],
) -> dict[str, int | float]:
    """Count mutually exclusive statuses and overlapping events separately."""
    counts: Counter[str] = Counter(row.status for row in enrollment.values())
    total = len(enrollment)
    dropouts = total - counts["enrolled"]
    ever_left = sum(row.ever_left for row in enrollment.values())
    return {
        "semester": semester,
        "entrants": entrants,
        **{key: counts[key] for key in ("enrolled", "not_registered", "withdrawn", "removed")},
        "returned": sum(row.returned for row in enrollment.values()),
        "dropouts": dropouts,
        "dropout_rate": dropouts / total,
        "ever_left": ever_left,
        "ever_left_rate": ever_left / total,
    }


def summary_statistics(
    states: dict[str, SimulationState], *, enrollment: dict[str, EnrollmentRecord] | None = None,
) -> dict[str, Any]:
    """Compute aggregate statistics from simulation states.

    Course results are not part of it: see :func:`course_outcome_summary` and
    :func:`student_course_summary`.

    Parameters
    ----------
    states:
        Mapping of student ID to their final :class:`SimulationState`.

    ``mean_final_engagement``, ``median_final_engagement`` and
    ``std_final_engagement`` cover the retained students that have an
    engagement history, and are ``None`` when there is none.
    ``retained_without_engagement`` counts the retained students left out
    because their history is empty. ``mean_final_gpa`` and ``std_final_gpa``
    cover the ``students_with_gpa`` students that have a graded item.

    ``dropouts_by_week`` lists the dropouts of every week from week 1 to the
    last week with a dropout, on the timeline of the whole run.
    ``final_engagement_histogram`` and ``final_gpa_histogram`` count the same
    students as the means above (see :func:`synthed.utils.histogram.value_histogram`).
    """
    # Academic results are from the last attended term. Only the full snapshot
    # identifies retained students after a gap, return or removal.
    dropout_ids = current_dropouts(states, enrollment)
    total = len(states)
    dropouts = len(dropout_ids)
    dropout_weeks = [s.dropout_week for s in states.values() if s.dropout_week]
    retained = [s for sid, s in states.items() if sid not in dropout_ids]
    # A retained student without a simulated week has no final engagement;
    # such a student is counted separately instead of entering the mean as 0.
    final_engagements = [
        s.weekly_engagement_history[-1] for s in retained if s.weekly_engagement_history
    ]
    phase_dist: dict[str | int, int] = {}
    for s in states.values():
        if s.withdrawal_reason is not None:
            key = "unavoidable_withdrawal"
        elif s.has_dropped_out:
            key = 5  # Baulke phase 5 (decided)
        else:
            key = s.dropout_phase
        phase_dist[key] = phase_dist.get(key, 0) + 1

    # Unavoidable withdrawal breakdown
    withdrawal_reasons: dict[str, int] = {}
    for s in states.values():
        if s.withdrawal_reason is not None:
            withdrawal_reasons[s.withdrawal_reason] = (
                withdrawal_reasons.get(s.withdrawal_reason, 0) + 1
            )
    withdrawal_count = sum(withdrawal_reasons.values())

    # GPA statistics (only for students with graded items)
    gpa_values = [s.cumulative_gpa for s in states.values() if s.gpa_count > 0]
    mean_final_gpa = float(np.mean(gpa_values)) if gpa_values else None

    dropouts_by_week = [0] * max(dropout_weeks, default=0)
    for week in dropout_weeks:
        dropouts_by_week[week - 1] += 1

    return {
        "total_students": total,
        "dropout_count": dropouts,
        "dropout_rate": dropouts / total if total > 0 else 0,
        "mean_dropout_week": float(np.mean(dropout_weeks)) if dropout_weeks else None,
        "std_dropout_week": float(np.std(dropout_weeks)) if dropout_weeks else None,
        "mean_final_engagement": float(np.mean(final_engagements)) if final_engagements else None,
        "std_final_engagement": float(np.std(final_engagements)) if final_engagements else None,
        "median_final_engagement": float(np.median(final_engagements)) if final_engagements else None,
        "mean_final_gpa": mean_final_gpa,
        "std_final_gpa": float(np.std(gpa_values)) if gpa_values else None,
        "students_with_gpa": len(gpa_values),
        "dropouts_by_week": dropouts_by_week,
        "final_engagement_histogram": value_histogram(
            final_engagements, _ENGAGEMENT_BIN_WIDTH, upper=1.0),
        "final_gpa_histogram": value_histogram(gpa_values, _GPA_BIN_WIDTH, upper=4.0),
        "retained_students": total - dropouts,
        "retained_without_engagement": len(retained) - len(final_engagements),
        "dropout_phase_distribution": {
            (f"phase_{k}" if isinstance(k, int) else str(k)): v
            for k, v in sorted(phase_dist.items(), key=lambda x: (isinstance(x[0], str), x[0]))
        },
        "unavoidable_withdrawal_count": withdrawal_count,
        "unavoidable_withdrawal_reasons": withdrawal_reasons,
    }
