"""
DataExporter: Converts simulation records into research-ready datasets.

Exports are structured around four theoretical factor clusters (inspired by Rovai, 2003)
plus Bäulke et al.'s dropout phase model for outcome tracking.
"""

from __future__ import annotations

import csv
import warnings
from collections.abc import Sequence
from numbers import Integral
from pathlib import Path

from ..agents.persona import StudentPersona
from ..simulation.enrollment import (
    EnrollmentFinalRoster, EnrollmentRecord, EnrollmentState, SingleTermRoster,
    current_dropouts, enrollment_snapshot, require_legacy_states,
)
from ..simulation.state import InteractionRecord, SimulationState
from ..simulation.statistics import student_course_totals
from ..simulation.social_network import SocialNetwork


# Whether an event has a score is a property of its type, not of the value:
# a real 0 must stay distinguishable from an event that is never scored.
_SCORED_INTERACTION_TYPES: frozenset[str] = frozenset({"assignment_submit", "exam", "forum_post"})

_History = Sequence[dict[str, EnrollmentRecord]]
_Terms = Sequence[dict[str, SimulationState]]


def _check_history(
    students: list[StudentPersona], terms: _Terms, history: _History | None,
    final: dict[str, SimulationState] | None = None,
) -> _History | None:
    """Never mistake the last attended term for current registration."""
    if history is None and len(terms) == 1 and isinstance(terms[0], SingleTermRoster):
        history = [enrollment_snapshot(terms[0], None)]
    if history is None:
        require_legacy_states(final if final is not None else {}, terms)
        return None
    if not history or len(history) != len(terms):
        raise ValueError("enrollment_history must contain one snapshot per semester")
    cohort = {s.id for s in students}
    if final is not None and final.keys() != cohort:
        raise ValueError("Final states must match the enrollment_history cohort")
    for index, (states, snapshot) in enumerate(zip(terms, history)):
        if isinstance(states, EnrollmentFinalRoster):
            raise ValueError("Provide actual semester_states for each term, not the last attended states")
        if snapshot is None or snapshot.keys() != cohort or not states.keys() <= cohort:
            raise ValueError("Every enrollment_history snapshot must cover the starting cohort")
        for sid, row in snapshot.items():
            state = states.get(sid)
            attended = row.status == "enrolled" or (
                row.status == "withdrawn" and (not index or history[index - 1][sid].status != "withdrawn")
            )
            if attended != (state is not None) or (
                state is not None and (not isinstance(state, EnrollmentState) or state.enrollment != row)
            ):
                raise ValueError(f"enrollment_history disagrees with semester {index + 1} for {sid}")
    if final is not None:
        last_attended = {sid: state for term in terms for sid, state in term.items()}
        if final != last_attended:
            raise ValueError("With model_enrollment, final states must match each student's last attended term")
    return history


def _week_count(terms: _Terms, weeks_per_semester: int | None) -> int:
    """Check the calendar before any file is opened, even for an empty last term."""
    observed = max((len(s.weekly_engagement_history) for term in terms for s in term.values()), default=0)
    if len(terms) <= 1:
        return observed
    if (not isinstance(weeks_per_semester, Integral) or isinstance(weeks_per_semester, bool)
            or weeks_per_semester < max(1, observed)):
        raise ValueError("weeks_per_semester must be a positive integer covering all observed weeks")
    return len(terms) * int(weeks_per_semester)


def _departure_reason(
    current: EnrollmentRecord, previous: EnrollmentRecord | None, state: SimulationState | None,
) -> str:
    """Record an event only in its own term, including a withdrawal on return."""
    if current.status == "withdrawn" and state is not None:
        return state.withdrawal_reason or "behavioral_withdrawal"
    if previous is not None:
        if current.status == "removed" and previous.status != "removed":
            return "removal"
        if current.status == "not_registered" and previous.status == "enrolled":
            return "nonrenewal"
    return ""


def _blank_if_none(value: object) -> object:
    return "" if value is None else value


def _course_outcome_cells(state: SimulationState, course_id: str) -> dict[str, object]:
    """Evidence and result cells of one enrollment in course_outcomes.csv."""
    record = state.course_records[course_id]
    result = state.course_outcomes[course_id]
    assignments, posts = record.assignment_scores, record.forum_scores
    return {
        "midterm_offered": int(record.midterm_expected),
        "midterm_score": _blank_if_none(record.midterm_score),
        "assignments_due": record.assignments_due,
        "assignments_submitted": len(assignments),
        # Over all slots due, so a missed assignment counts as 0.
        "assignment_score": (
            sum(assignments) / record.assignments_due if record.assignments_due else ""
        ),
        "forum_offered": int(record.has_forum),
        "forum_posts": len(posts),
        "forum_score": sum(posts) / len(posts) if posts else "",
        "coursework_score": _blank_if_none(result.coursework),
        "final_offered": int(course_id in (state.final_courses_expected or ())),
        "final_score": _blank_if_none(state.final_scores_by_course.get(course_id)),
        "course_grade": _blank_if_none(result.grade),
        "outcome": _blank_if_none(result.outcome),
        "reason": _blank_if_none(result.reason),
    }


class DataExporter:
    """
    Export simulation outputs to research-ready CSV files.

    Generates five standard datasets and an optional enrollment history:
    1. students.csv — Initial persona attributes and first-semester enrollment count
    2. interactions.csv — Timestamped LMS interaction logs
    3. outcomes.csv — Per-student final state (dropout phase, engagement trend) and course totals
    4. weekly_engagement.csv — Week-by-week engagement trajectories
    5. course_outcomes.csv — Grade, outcome and reason per student, course and semester
    6. enrollment_history.csv — Registration status and events for every student and semester
    """

    def __init__(self, output_dir: str | None = "./output"):
        self.output_dir = Path(output_dir) if output_dir is not None else None

    def _ensure_output_dir(self) -> None:
        """Create the output directory if it does not yet exist."""
        if self.output_dir is None:
            raise RuntimeError("DataExporter.output_dir is None — cannot write files")
        self.output_dir.mkdir(parents=True, exist_ok=True)

    def export_all(
        self, students: list[StudentPersona],
        records: list[InteractionRecord],
        states: dict[str, SimulationState],
        network: SocialNetwork | None = None,
        *,
        semester_states: _Terms | None = None,
        enrollment_history: _History | None = None,
        weeks_per_semester: int | None = None,
    ) -> dict[str, str]:
        """Write the requested CSV files and return their paths.

        ``states`` holds each student's last semester. For a multi-semester run
        pass the states of every semester, in order, as ``semester_states``;
        without it ``states`` is taken as the only semester. With enrollment
        modeling, include all snapshots and the semester length to locate gaps.
        """
        by_semester = [states] if semester_states is None else list(semester_states)
        enrollment_history = _check_history(students, by_semester, enrollment_history, states)
        if enrollment_history is not None:
            _week_count(by_semester, weeks_per_semester)
        self._ensure_output_dir()
        if enrollment_history is None and (self.output_dir / "enrollment_history.csv").exists():
            warnings.warn(
                "An existing enrollment_history.csv belongs to a previous run. "
                "It is unchanged and is not part of this export.",
                UserWarning, stacklevel=2,
            )
        paths = {}
        display_id_map = {s.id: s.display_id for s in students}
        paths["students"] = self.export_students(
            students, initial_states=by_semester[0] if by_semester else None,
        )
        paths["interactions"] = self.export_interactions(records, display_id_map=display_id_map)
        paths["outcomes"] = self.export_outcomes(
            students, states, network, semester_states=by_semester, enrollment_history=enrollment_history,
        )
        paths["weekly_engagement"] = self.export_weekly_engagement(
            students, states,
            semester_states=by_semester if enrollment_history is not None else None,
            weeks_per_semester=weeks_per_semester, enrollment_history=enrollment_history,
        )
        paths["course_outcomes"] = self.export_course_outcomes(
            students, by_semester, enrollment_history=enrollment_history,
        )
        if enrollment_history is not None:
            paths["enrollment_history"] = self._export_enrollment_history(
                students, by_semester, enrollment_history,
            )
        return paths

    def _export_enrollment_history(
        self, students: list[StudentPersona], terms: _Terms, history: _History,
    ) -> str:
        filepath = self.output_dir / "enrollment_history.csv"
        with open(filepath, "w", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, fieldnames=[
                "student_id", "display_id", "semester", "enrollment_status", "returned",
                "ever_left", "consecutive_misses", "pending_nonrenewal",
                "departure_reason", "departure_semester",
            ])
            writer.writeheader()
            previous: dict[str, EnrollmentRecord] = {}
            for semester, (states, snapshot) in enumerate(zip(terms, history), start=1):
                for student in students:
                    sid = student.id
                    row = snapshot[sid]
                    reason = _departure_reason(row, previous.get(sid), states.get(sid))
                    writer.writerow({
                        "student_id": sid, "display_id": student.display_id, "semester": semester,
                        "enrollment_status": row.status, "returned": int(row.returned),
                        "ever_left": int(row.ever_left), "consecutive_misses": row.consecutive_misses,
                        "pending_nonrenewal": int(row.pending_nonrenewal),
                        "departure_reason": reason, "departure_semester": semester if reason else "",
                    })
                previous = snapshot
        return str(filepath)

    def export_students(
        self, students: list[StudentPersona],
        *, initial_states: dict[str, SimulationState] | None = None,
    ) -> str:
        """Export initial persona attributes and first-semester enrollment counts.

        Note: Values like academic_integration, social_integration, and
        perceived_cost_benefit reflect the student's initial state before
        simulation. For evolved/final values, see outcomes.csv.

        ``requested_courses`` is the persona's requested load. ``enrolled_courses``
        counts the courses recorded at the start of the first semester in
        ``initial_states``. It is blank without a snapshot and zero for an empty one.
        ``age``, ``prior_education_level`` and
        ``years_since_last_education`` are sampled independently of each other.
        """
        self._ensure_output_dir()
        filepath = self.output_dir / "students.csv"
        initial_states = initial_states or {}
        fieldnames = [
            # Identity
            "student_id", "display_id", "name", "age", "gender",
            # Big Five
            "openness", "conscientiousness", "extraversion", "agreeableness", "neuroticism",
            # Cluster 1: Student Characteristics (Tinto, Kember)
            "prior_gpa", "prior_education_level", "years_since_last_education",
            "enrolled_courses", "goal_commitment", "ode_beliefs",
            "motivation_type", "goal_orientation",
            # Cluster 2: Student Skills (Rovai, Moore)
            "digital_literacy", "self_regulation", "time_management",
            "learner_autonomy",
            "academic_reading_writing", "internet_reliability", "disability_severity",
            "device_type",
            "preferred_learning_style",
            # Cluster 3: External Factors (Bean & Metzner)
            "employment_intensity", "family_responsibility_level",
            "financial_stress", "socioeconomic_level", "perceived_cost_benefit",
            # Cluster 4: Internal Factors (Tinto, Rovai)
            "academic_integration", "social_integration",
            "institutional_support_access", "self_efficacy",
            # Derived
            "base_engagement_probability", "base_dropout_risk",
            # LLM-generated (optional)
            "backstory",
            "requested_courses",
        ]

        with open(filepath, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            for s in students:
                state = initial_states.get(s.id)
                enrolled = state.courses_enrolled if state is not None else None
                row = {
                    "student_id": s.id, "display_id": s.display_id,
                    "name": s.name, "age": s.age, "gender": s.gender,
                    "openness": round(s.personality.openness, 3),
                    "conscientiousness": round(s.personality.conscientiousness, 3),
                    "extraversion": round(s.personality.extraversion, 3),
                    "agreeableness": round(s.personality.agreeableness, 3),
                    "neuroticism": round(s.personality.neuroticism, 3),
                    "prior_gpa": s.prior_gpa, "prior_education_level": s.prior_education_level,
                    "years_since_last_education": s.years_since_last_education,
                    "enrolled_courses": len(enrolled) if enrolled is not None else "",
                    "requested_courses": s.enrolled_courses,
                    "goal_commitment": s.goal_commitment, "ode_beliefs": s.ode_beliefs,
                    "motivation_type": s.motivation_type, "goal_orientation": s.goal_orientation,
                    "digital_literacy": s.digital_literacy, "self_regulation": s.self_regulation,
                    "time_management": s.time_management,
                    "learner_autonomy": round(s.learner_autonomy, 3),
                    "academic_reading_writing": s.academic_reading_writing,
                    "internet_reliability": round(s.internet_reliability, 3),
                    "disability_severity": s.disability_severity,
                    "device_type": s.device_type,
                    "preferred_learning_style": s.preferred_learning_style,
                    "employment_intensity": round(s.employment_intensity, 3),
                    "family_responsibility_level": round(s.family_responsibility_level, 3),
                    "financial_stress": s.financial_stress,
                    "socioeconomic_level": s.socioeconomic_level,
                    "perceived_cost_benefit": s.perceived_cost_benefit,
                    "academic_integration": s.academic_integration,
                    "social_integration": s.social_integration,
                    "institutional_support_access": s.institutional_support_access,
                    "self_efficacy": s.self_efficacy,
                    "base_engagement_probability": round(s.base_engagement_probability, 3),
                    "base_dropout_risk": round(s.base_dropout_risk, 3),
                    "backstory": s.backstory or "",
                }
                writer.writerow(row)
        return str(filepath)

    def export_interactions(
        self, records: list[InteractionRecord],
        display_id_map: dict[str, str] | None = None,
    ) -> str:
        self._ensure_output_dir()
        filepath = self.output_dir / "interactions.csv"
        _display_map = display_id_map or {}
        fieldnames = [
            "student_id", "display_id", "week", "course_id", "interaction_type",
            "timestamp_offset_hours", "duration_minutes", "quality_score",
            "device", "is_late", "exam_type", "post_length",
        ]
        with open(filepath, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            for r in records:
                writer.writerow({
                    "student_id": r.student_id,
                    "display_id": _display_map.get(r.student_id, ""),
                    "week": r.week,
                    "course_id": r.course_id, "interaction_type": r.interaction_type,
                    # A blank cell means "not simulated", never zero.
                    "timestamp_offset_hours": (
                        "" if r.timestamp_offset_hours is None
                        else round(r.timestamp_offset_hours, 2)
                    ),
                    "duration_minutes": (
                        "" if r.duration_minutes is None else r.duration_minutes
                    ),
                    "quality_score": (
                        r.quality_score if r.interaction_type in _SCORED_INTERACTION_TYPES else ""
                    ),
                    "device": r.metadata.get("device", ""),
                    "is_late": r.metadata.get("is_late", ""),
                    "exam_type": r.metadata.get("exam_type", ""),
                    "post_length": r.metadata.get("post_length", ""),
                })
        return str(filepath)

    def export_outcomes(
        self, students: list[StudentPersona], states: dict[str, SimulationState],
        network: SocialNetwork | None = None,
        *,
        semester_states: _Terms | None = None,
        enrollment_history: _History | None = None,
    ) -> str:
        """Export one row per student with their final state and course totals.

        ``states`` holds each student's last semester. The course columns count the
        enrollments of every semester in ``semester_states``, or of ``states`` when it
        is not given. ``mean_course_grade`` is raw, not rounded and empty without a
        grade; it covers only the ``courses_graded`` enrollments.

        Raises:
            ValueError: If ``semester_states`` has no state of an exported student.
        """
        by_semester = [states] if semester_states is None else list(semester_states)
        enrollment_history = _check_history(students, by_semester, enrollment_history, states)
        dropped_ids = current_dropouts(states, enrollment_history[-1] if enrollment_history else None)
        self._ensure_output_dir()
        filepath = self.output_dir / "outcomes.csv"
        # Built before the file is opened, so a rejected call leaves no partial file.
        course_totals = {}
        for student in students:
            if student.id not in states:
                continue
            own = [semester[student.id] for semester in by_semester if student.id in semester]
            if not own:
                raise ValueError(f"semester_states has no state of student {student.id}")
            course_totals[student.id] = student_course_totals(own)
        fieldnames = [
            "student_id", "display_id", "has_dropped_out", "dropout_week", "withdrawal_reason", "final_dropout_phase",
            "final_engagement", "final_gpa", "final_academic_integration", "final_social_integration",
            "final_perceived_cost_benefit", "courses_active_count",
            "engagement_trend",
            # Garrison et al. (2000): Community of Inquiry
            "final_social_presence", "final_cognitive_presence", "final_teaching_presence",
            # Deci & Ryan (1985): Self-Determination Theory
            "final_motivation_type",
            "final_autonomy_need", "final_competence_need", "final_relatedness_need",
            # Gonzalez et al. (2025): Academic exhaustion
            "final_exhaustion_level",
            # Epstein & Axtell (1996): Network properties
            "network_degree",
            "courses_taken", "courses_passed", "courses_graded", "mean_course_grade",
        ]
        if enrollment_history is not None:
            fieldnames.extend(["enrollment_status", "ever_left"])
        with open(filepath, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            for student in students:
                state = states.get(student.id)
                if not state:
                    continue
                history = state.weekly_engagement_history
                if len(history) >= 4:
                    q = len(history) // 4
                    diff = sum(history[-q:]) / q - sum(history[:q]) / q
                    trend = "positive" if diff > 0.05 else "negative" if diff < -0.05 else "stable"
                else:
                    trend = "unknown"
                courses = course_totals[student.id]
                enrollment = {}
                dropped = student.id in dropped_ids
                active = len(state.courses_active)
                if enrollment_history is not None:
                    latest = enrollment_history[-1][student.id]
                    enrollment = {"enrollment_status": latest.status, "ever_left": int(latest.ever_left)}
                    if dropped:
                        active = 0
                writer.writerow({
                    "student_id": student.id,
                    "display_id": student.display_id,
                    **enrollment,
                    "has_dropped_out": int(dropped),
                    "dropout_week": state.dropout_week or "",
                    "withdrawal_reason": state.withdrawal_reason or "",
                    "final_dropout_phase": state.dropout_phase,
                    "final_engagement": round(history[-1], 3) if history else "",
                    "final_gpa": round(state.cumulative_gpa, 2) if state.gpa_count > 0 else "",
                    "final_academic_integration": round(state.academic_integration, 3),
                    "final_social_integration": round(state.social_integration, 3),
                    "final_perceived_cost_benefit": round(state.perceived_cost_benefit, 3),
                    "courses_active_count": active,
                    "engagement_trend": trend,
                    # CoI (Garrison et al., 2000)
                    "final_social_presence": round(state.coi_state.social_presence, 3),
                    "final_cognitive_presence": round(state.coi_state.cognitive_presence, 3),
                    "final_teaching_presence": round(state.coi_state.teaching_presence, 3),
                    # SDT (Deci & Ryan, 1985)
                    "final_motivation_type": state.current_motivation_type,
                    "final_autonomy_need": round(state.sdt_needs.autonomy, 3),
                    "final_competence_need": round(state.sdt_needs.competence, 3),
                    "final_relatedness_need": round(state.sdt_needs.relatedness, 3),
                    # Gonzalez et al. (2025)
                    "final_exhaustion_level": round(state.exhaustion.exhaustion_level, 3),
                    # Network (Epstein & Axtell, 1996)
                    "network_degree": network.get_degree(student.id) if network else 0,
                    "courses_taken": courses.taken,
                    "courses_passed": courses.passed,
                    "courses_graded": courses.graded,
                    "mean_course_grade": _blank_if_none(courses.mean_grade),
                })
        return str(filepath)

    def export_weekly_engagement(
        self, students: list[StudentPersona], states: dict[str, SimulationState],
        *, semester_states: _Terms | None = None, weeks_per_semester: int | None = None,
        enrollment_history: _History | None = None,
    ) -> str:
        """Align observed weeks by calendar offset, leaving any missed weeks empty."""
        if semester_states is None:
            semester_states = [states]
        _check_history(students, semester_states, enrollment_history, states)
        max_weeks = _week_count(semester_states, weeks_per_semester)
        self._ensure_output_dir()
        filepath = self.output_dir / "weekly_engagement.csv"
        fieldnames = ["student_id", "display_id"] + [f"week_{w}" for w in range(1, max_weeks + 1)]
        with open(filepath, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            for student in students:
                if student.id not in states:
                    continue
                row = {"student_id": student.id, "display_id": student.display_id}
                for index, term in enumerate(semester_states):
                    if student.id in term:
                        start = index * int(weeks_per_semester or 0) + 1
                        for w, eng in enumerate(term[student.id].weekly_engagement_history, start):
                            row[f"week_{w}"] = round(eng, 3)
                writer.writerow(row)
        return str(filepath)

    def export_course_outcomes(
        self, students: list[StudentPersona],
        semester_states: _Terms,
        *, enrollment_history: _History | None = None,
    ) -> str:
        """Export one row per student, course and semester.

        Scores and grades are raw [0-1] values before ``grade_floor`` and are not
        rounded, because rounding can move a grade across a threshold. An empty
        cell means that there is no value, never a zero.
        """
        by_semester = list(semester_states)
        _check_history(students, by_semester, enrollment_history)
        self._ensure_output_dir()
        filepath = self.output_dir / "course_outcomes.csv"
        fieldnames = [
            "student_id", "display_id", "semester", "course_id",
            "midterm_offered", "midterm_score",
            "assignments_due", "assignments_submitted", "assignment_score",
            "forum_offered", "forum_posts", "forum_score",
            "coursework_score", "final_offered", "final_score",
            "course_grade", "outcome", "reason",
        ]
        with open(filepath, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            for semester, states in enumerate(by_semester, start=1):
                for student in students:
                    state = states.get(student.id)
                    if state is None:
                        continue
                    for course_id in state.course_outcomes:
                        writer.writerow({
                            "student_id": student.id,
                            "display_id": student.display_id,
                            "semester": semester,
                            "course_id": course_id,
                            **_course_outcome_cells(state, course_id),
                        })
        return str(filepath)
