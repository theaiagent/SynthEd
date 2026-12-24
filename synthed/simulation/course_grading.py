"""Grade every course enrollment (student x course x term) on its own evidence.

The rules of :class:`~.grading.GradingConfig` are applied to one
:class:`~.state.CourseAssessmentRecord` at a time. There is no outcome per
student; see :func:`~.statistics.student_course_totals` for the counts.

These rules are design decisions of the model, not empirical coefficients.
"""

from __future__ import annotations

import logging
import math
from dataclasses import replace
from typing import TYPE_CHECKING

from .grading import (
    GradingConfig,
    apply_relative_grading,
    check_dual_hurdle_pass,
    classify_outcome,
    classify_t_score,
    relative_cutoffs,
)
from .state import CourseOutcome

if TYPE_CHECKING:
    from .state import CourseAssessmentRecord, SimulationState

logger = logging.getLogger(__name__)

# Why an enrollment has no passing outcome, in order of priority: the first
# reason that applies is the one stored. Written to course_outcomes.csv.
REASON_WITHDRAWN = "withdrawn"
REASON_FINAL_NOT_OFFERED = "final_not_offered"
REASON_FINAL_NOT_SAT = "final_not_sat"
REASON_NO_COURSEWORK = "no_coursework"
REASON_NOT_ELIGIBLE = "not_eligible"
REASON_HURDLE_NOT_MET = "hurdle_not_met"
REASON_BELOW_PASS_THRESHOLD = "below_pass_threshold"

_MODES_REQUIRING_FINAL = frozenset({"mixed", "exam_only"})
_MODES_REQUIRING_COURSEWORK = frozenset({"mixed", "continuous"})
# Weights that sum to 1 within this tolerance are not rescaled, so that float
# rounding alone (0.5 + 0.3 + 0.2 = 0.9999999999999999) cannot move a grade.
_WEIGHT_TOLERANCE = 1e-9
# apply_relative_grading() returns exactly the mean for every member of a cohort
# with fewer than two grades or no spread.
_MEAN_T_SCORE = 50.0
_T_SCORE_TOLERANCE = 1e-9


def _component_scores(
    record: CourseAssessmentRecord,
) -> dict[str, tuple[bool, list[float], int]]:
    """Map each coursework component to (offered, scores, number of slots)."""
    midterm = [] if record.midterm_score is None else [record.midterm_score]
    return {
        "exam": (record.midterm_expected, midterm, len(midterm)),
        "assignment": (record.assignments_due > 0, record.assignment_scores, record.assignments_due),
        "forum": (record.has_forum, record.forum_scores, len(record.forum_scores)),
    }


def coursework_total(record: CourseAssessmentRecord, cfg: GradingConfig) -> float | None:
    """Weighted mean of one course's midterm, assignments and forum, raw [0-1].

    A component the course did not offer is skipped under both policies and its
    weight goes to the others. A component that was offered but has no score is
    0 under ``"zero"`` and skipped under ``"redistribute"``. A missed assignment
    counts as 0 whenever another one was submitted. Returns ``None`` when no
    component with a positive weight is left.
    """
    components = _component_scores(record)
    total = 0.0
    active_weight = 0.0
    for name, weight in cfg.midterm_components.items():
        offered, scores, slots = components[name]
        if not offered or (not scores and cfg.missing_policy == "redistribute"):
            continue
        total += weight * (sum(scores) / slots if scores else 0.0)
        active_weight += weight
    if active_weight <= 0.0:
        return None
    if active_weight < 1.0 - _WEIGHT_TOLERANCE:
        total /= active_weight
    return total


def _requirement_score(
    record: CourseAssessmentRecord, cfg: GradingConfig, coursework: float | None,
) -> float | None:
    """Floor-adjusted coursework a midterm requirement is checked against.

    ``None`` when no positively weighted component has a score: missing
    evidence is not a zero that the grade floor could lift over a threshold.
    """
    components = _component_scores(record)
    has_evidence = any(
        weight > 0 and components[name][1] for name, weight in cfg.midterm_components.items()
    )
    if coursework is None or not has_evidence:
        return None
    return _apply_floor(coursework, cfg)


def _apply_floor(raw: float, cfg: GradingConfig) -> float:
    return cfg.grade_floor + (1.0 - cfg.grade_floor) * raw


def _course_grade(
    cfg: GradingConfig, coursework: float | None, final_score: float | None,
) -> float:
    """Raw [0-1] course grade; the caller has checked the required parts."""
    if cfg.assessment_mode == "exam_only":
        return final_score
    if cfg.assessment_mode == "continuous":
        return coursework
    return cfg.midterm_weight * coursework + cfg.final_weight * final_score


def _check_finals(state: SimulationState) -> None:
    """Reject final scores that do not fit the finals recorded at term start.

    Raises:
        ValueError: If scores exist without provenance, an expected course id
            is repeated, a score belongs to an unexpected course, or a score
            is not a finite value in [0, 1].
    """
    expected = state.final_courses_expected
    scores = state.final_scores_by_course
    if expected is None:
        if scores:
            raise ValueError(
                f"final scores need expected-final provenance: {state.student_id}"
            )
        return
    if len(set(expected)) != len(expected) or set(scores) - set(expected):
        raise ValueError(f"invalid expected final course ids: {state.student_id}")
    if any(not math.isfinite(value) or not 0.0 <= value <= 1.0 for value in scores.values()):
        raise ValueError(f"final scores must be finite values in [0, 1]: {state.student_id}")


def _evaluate(state: SimulationState, course_id: str, cfg: GradingConfig) -> CourseOutcome:
    """Grade one enrollment up to the comparison with the pass thresholds.

    The result has either a grade and no outcome yet, or an outcome fixed by a
    rule that comes before the thresholds. An unmet hurdle keeps its grade,
    because the enrollment still belongs to the relative-grading cohort.
    """
    if state.has_dropped_out:
        return CourseOutcome(outcome="Withdrawn", reason=REASON_WITHDRAWN)
    if state.final_courses_expected is None:
        raise ValueError(f"course grading needs expected-final provenance: {state.student_id}")

    record = state.course_records[course_id]
    final_score = state.final_scores_by_course.get(course_id)
    coursework = coursework_total(record, cfg)
    mode_requires_final = cfg.assessment_mode in _MODES_REQUIRING_FINAL
    final_hurdle = cfg.dual_hurdle and "final" in cfg.component_pass_thresholds
    if course_id not in state.final_courses_expected and (mode_requires_final or final_hurdle):
        return CourseOutcome(coursework=coursework, reason=REASON_FINAL_NOT_OFFERED)
    if mode_requires_final and final_score is None:
        return CourseOutcome(coursework=coursework, outcome="Fail", reason=REASON_FINAL_NOT_SAT)
    if cfg.assessment_mode in _MODES_REQUIRING_COURSEWORK and coursework is None:
        return CourseOutcome(outcome="Fail", reason=REASON_NO_COURSEWORK)

    requirement = _requirement_score(record, cfg, coursework)
    if cfg.exam_eligibility_threshold is not None and (
        requirement is None or requirement < cfg.exam_eligibility_threshold
    ):
        return CourseOutcome(coursework=coursework, outcome="Fail", reason=REASON_NOT_ELIGIBLE)

    graded = CourseOutcome(
        coursework=coursework, grade=_course_grade(cfg, coursework, final_score),
    )
    adjusted_final = None if final_score is None else _apply_floor(final_score, cfg)
    if not check_dual_hurdle_pass(cfg, requirement, adjusted_final):
        return replace(graded, outcome="Fail", reason=REASON_HURDLE_NOT_MET)
    return graded


def _classify_cohort(
    course_id: str, grades: dict[str, float], cfg: GradingConfig,
) -> dict[str, str]:
    """Outcome of every grade in one course's cohort, before any hurdle.

    Relative grading compares t-scores with the cut-offs for the cohort's mean
    grade. Absolute grading, and relative grading without a usable spread,
    compares floor-adjusted grades with the fixed thresholds.
    """
    adjusted = {sid: _apply_floor(grade, cfg) for sid, grade in grades.items()}
    if cfg.grading_method == "relative":
        t_scores = apply_relative_grading(list(grades.values()), cohort=f"course {course_id!r}")
        if any(abs(t - _MEAN_T_SCORE) >= _T_SCORE_TOLERANCE for t in t_scores):
            cutoffs = relative_cutoffs(cfg, math.fsum(adjusted.values()) / len(adjusted))
            return {
                sid: classify_t_score(t, cutoffs) for sid, t in zip(grades, t_scores, strict=True)
            }
        logger.warning(
            "Relative grading: course %r has %d graded enrollment(s) without a usable "
            "spread, falling back to absolute", course_id, len(grades),
        )
    return {sid: classify_outcome(score, cfg) for sid, score in adjusted.items()}


def assign_course_outcomes(states: dict[str, SimulationState], cfg: GradingConfig) -> None:
    """Store the grade, outcome and reason of every recorded course enrollment.

    Relative grading forms one cohort per course from the enrollments of this
    term that have a grade. Only ``course_outcomes`` is written.

    Raises:
        ValueError: If a student's final scores do not fit the recorded finals.
    """
    for state in states.values():
        _check_finals(state)
    cohorts: dict[str, dict[str, float]] = {}
    for sid, state in states.items():
        state.course_outcomes = {
            course_id: _evaluate(state, course_id, cfg) for course_id in state.course_records
        }
        for course_id, evaluated in state.course_outcomes.items():
            if evaluated.grade is not None:
                cohorts.setdefault(course_id, {})[sid] = evaluated.grade
    for course_id, grades in cohorts.items():
        for sid, outcome in _classify_cohort(course_id, grades, cfg).items():
            evaluated = states[sid].course_outcomes[course_id]
            if evaluated.outcome is None:
                reason = REASON_BELOW_PASS_THRESHOLD if outcome == "Fail" else None
                states[sid].course_outcomes[course_id] = replace(
                    evaluated, outcome=outcome, reason=reason,
                )
