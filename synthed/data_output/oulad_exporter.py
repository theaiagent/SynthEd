"""
OuladExporter: Export simulation data in OULAD-compatible 7-table format.

Produces CSV files matching the Open University Learning Analytics Dataset
schema (file names, column names and order). This is schema compatibility only:
several columns are placeholders or heuristics, and ``studentAssessment.score`` includes
the grade floor, so values are not comparable with OULAD. See
"OULAD-Compatible Export" in docs/GUIDE.md.
"""

from __future__ import annotations

import csv
import logging
import re
from collections import Counter
from pathlib import Path
from typing import TYPE_CHECKING

from ..simulation.enrollment import EnrollmentFinalRoster
from ..simulation.grading import GradingConfig
from ..utils import random_streams
from .oulad_mappings import (
    COURSES_COLUMNS, ASSESSMENTS_COLUMNS, VLE_COLUMNS,
    STUDENT_INFO_COLUMNS, STUDENT_REGISTRATION_COLUMNS,
    STUDENT_ASSESSMENT_COLUMNS, STUDENT_VLE_COLUMNS,
    semester_to_presentation, age_to_band, gender_to_oulad,
    education_to_oulad, select_region, select_imd_band,
    map_final_result, map_activity_type, click_heuristic,
)

if TYPE_CHECKING:
    from ..agents.persona import StudentPersona
    from ..simulation.state import InteractionRecord, SimulationState
    from ..simulation.environment import ODLEnvironment

logger = logging.getLogger(__name__)

_SINGLE_TERM_SEMESTER = 1
_FIRST_TERM_WEEK = 1
# Existing exporter mapping from a course to OULAD studied_credits; not an
# empirical estimate.
_CREDITS_PER_COURSE = 30
# A display id that names a number: factory form "S-0001" or bare digits.
# [0-9] rather than \d keeps non-ASCII digits out.
_DISPLAY_ID_PATTERN = re.compile(r"(?:S-)?([0-9]+)")
# id_student 0 would read as "no student", so numbering starts at 1.
_FIRST_STUDENT_ID = 1
_DAYS_PER_WEEK = 7
_HOURS_PER_DAY = 24
_MAX_SCORE = 100
# Smallest whole number of days that OULAD's "late" (date_submitted after the
# assessment date) can show. A marker: how late a submission is, is not simulated.
_LATE_MARKER_DAYS = 1


def _event_day(record: InteractionRecord) -> int:
    """Day since presentation start; the first day of the week without a time."""
    offset_days = int((record.timestamp_offset_hours or 0) / _HOURS_PER_DAY)
    return max(0, (record.week - 1) * _DAYS_PER_WEEK + offset_days)


def _submission_day(record: InteractionRecord) -> int:
    """Day of submission; a late one falls after the first day of its week.

    The assessment catalog dates an assessment on that first day.
    """
    day = _event_day(record)
    if not record.metadata.get("is_late", False):
        return day
    return max(day, (record.week - 1) * _DAYS_PER_WEEK + _LATE_MARKER_DAYS)


def _is_term_week(week: object, last_week: int) -> bool:
    """True for a plain ``int`` week inside the term; ``bool`` is not a week."""
    return type(week) is int and _FIRST_TERM_WEEK <= week <= last_week


def _enrollment_message(owner: str, detail: str) -> str:
    return f"Invalid OULAD enrollment: {owner}: {detail}"


def _enrollment_problem(enrolled: object, known_courses: set[str]) -> str | None:
    """Describe why ``enrolled`` is not a usable enrollment record, if it is not."""
    if type(enrolled) is not tuple:
        return f"courses_enrolled must be a tuple, got {enrolled!r}"
    for course_id in enrolled:
        if not isinstance(course_id, str):
            return f"course id {course_id!r} is not a string"
        if course_id not in known_courses:
            return f"course {course_id!r} is not in the environment"
    if len(set(enrolled)) != len(enrolled):
        return f"repeated course in {enrolled!r}"
    return None


def _single_term_message(student_id: str, field: str, value: object, rule: str) -> str:
    return (
        f"OULAD single-term export cannot use student {student_id!r}: "
        f"{field}={value!r} {rule}; multi-semester support is tracked in TRACK-04"
    )


def _display_id_candidate(display_id: str) -> int | None:
    """Return the positive integer a display id names, or ``None``."""
    if not isinstance(display_id, str):
        return None
    match = _DISPLAY_ID_PATTERN.fullmatch(display_id)
    if match is None:
        return None
    return int(match.group(1)) or None


def _build_student_id_map(students: list[StudentPersona]) -> dict[str, int]:
    """Give every student a unique positive OULAD id, whatever the input order.

    A display number is kept only when one student claims it. Favouring the
    first claimant would make the result depend on the order of ``students``.
    """
    id_counts = Counter(s.id for s in students)
    duplicated = [sid for sid, count in id_counts.items() if count > 1]
    if duplicated:
        raise ValueError(f"Duplicate OULAD student UUID: {min(duplicated)}")
    candidates = {s.id: _display_id_candidate(s.display_id) for s in students}
    claims = Counter(c for c in candidates.values() if c is not None)
    id_map = {sid: c for sid, c in candidates.items() if claims[c] == 1}
    used = set(id_map.values())
    candidate = _FIRST_STUDENT_ID
    for sid in sorted(s.id for s in students if s.id not in id_map):
        while candidate in used:
            candidate += 1
        id_map[sid] = candidate
        used.add(candidate)
    return id_map


class OuladExporter:
    """Export simulation data in OULAD-compatible 7-table format.

    Args:
        output_dir: Directory in which the ``oulad`` folder is created.
        seed: Seed of the placeholder columns.
        grading_config: Grading configuration of the simulated run, whose
            ``grade_floor`` puts the scores on the scale of ``final_result``
            and the GPA. ``None`` uses the defaults, as the engine does.
    """

    def __init__(
        self, output_dir: str, seed: int = 42, grading_config: GradingConfig | None = None,
    ):
        self.output_dir = Path(output_dir) / "oulad"
        self.rng = random_streams.generator(seed, random_streams.OULAD)
        self.grading_config = GradingConfig() if grading_config is None else grading_config

    def _score(self, quality: float) -> int:
        """Floor-adjusted score from 0 to 100 of a raw [0-1] quality."""
        floor = self.grading_config.grade_floor
        score = round((floor + (1.0 - floor) * quality) * _MAX_SCORE)
        return min(_MAX_SCORE, max(0, score))

    def _validate_single_term(
        self,
        records: list[InteractionRecord],
        states: dict[str, SimulationState],
        environment: ODLEnvironment,
    ) -> None:
        """Reject data that one OULAD presentation cannot hold.

        The catalogs cover a single term, so a later semester or a week past
        ``environment.total_weeks`` would be dropped or dated outside the
        presentation instead of exported.
        """
        # With no later attendees, even a multi-term run has only first-term events.
        if isinstance(states, EnrollmentFinalRoster):
            raise ValueError("OULAD requires a single semester. Multi-semester support is tracked in TRACK-04.")
        last_week = environment.total_weeks
        for record in records:
            semester = record.metadata.get("semester", _SINGLE_TERM_SEMESTER)
            if type(semester) is not int or semester != _SINGLE_TERM_SEMESTER:
                raise ValueError(_single_term_message(
                    record.student_id, "metadata['semester']", semester,
                    f"must be the integer {_SINGLE_TERM_SEMESTER} when present",
                ))
            if not _is_term_week(record.week, last_week):
                raise ValueError(_single_term_message(
                    record.student_id, "week", record.week,
                    f"must be an integer from {_FIRST_TERM_WEEK} to {last_week}",
                ))
        for student_id, state in states.items():
            dropout_week = state.dropout_week
            if dropout_week is not None and not _is_term_week(dropout_week, last_week):
                raise ValueError(_single_term_message(
                    student_id, "dropout_week", dropout_week,
                    f"must be None or an integer from {_FIRST_TERM_WEEK} to {last_week}",
                ))

    def _validate_student_references(
        self,
        students: list[StudentPersona],
        records: list[InteractionRecord],
        states: dict[str, SimulationState],
        id_map: dict[str, int],
    ) -> None:
        """Require states and records to belong to the exported students.

        Without this, a row could carry an ``id_student`` that no student
        table holds.
        """
        offenders = {student.id for student in students} ^ set(states)
        offenders.update(
            key for key, state in states.items() if state.student_id != key
        )
        if offenders:
            raise ValueError(f"Invalid OULAD state owner: {min(offenders)}")
        for record in records:
            if record.student_id not in id_map:
                raise ValueError(f"Unknown OULAD record owner: {record.student_id}")

    def _validate_outcomes(
        self,
        students: list[StudentPersona],
        states: dict[str, SimulationState],
    ) -> None:
        """Require a finalized outcome for every recorded course enrollment.

        Checked for all students before anything is written, so an unfinished
        last student cannot leave the earlier students' rows on disk. Each
        course needs its own result; nothing stands in for a missing one.
        """
        for student in students:
            state = states[student.id]
            for course_id in state.courses_enrolled:
                where = f"student {student.id}, course {course_id!r}"
                result = state.course_outcomes.get(course_id)
                if result is None:
                    raise ValueError(f"Missing OULAD course outcome: {where}")
                try:
                    map_final_result(result.outcome)
                except ValueError as exc:
                    raise ValueError(
                        f"Invalid OULAD outcome for {where}: {result.outcome!r}"
                        + (f" ({result.reason})" if result.reason else "")
                    ) from exc

    def _validate_enrollments(
        self,
        students: list[StudentPersona],
        records: list[InteractionRecord],
        states: dict[str, SimulationState],
        environment: ODLEnvironment,
    ) -> None:
        """Require a usable term-start enrollment record for every student.

        Registrations are written from ``state.courses_enrolled`` alone. An
        unknown history is an error, never a fallback to every course.
        """
        course_ids = [course.id for course in environment.courses]
        known_courses = set(course_ids)
        if len(known_courses) != len(course_ids):
            repeated = sorted({c for c in course_ids if course_ids.count(c) > 1})
            raise ValueError(_enrollment_message(
                "environment", f"duplicate course ids {repeated!r}",
            ))
        enrolled_by_student: dict[str, frozenset[str]] = {}
        for student in students:
            enrolled = states[student.id].courses_enrolled
            if enrolled is None:
                raise ValueError(f"Missing OULAD enrollment history: {student.id}")
            problem = _enrollment_problem(enrolled, known_courses)
            if problem is not None:
                raise ValueError(_enrollment_message(student.id, problem))
            enrolled_by_student[student.id] = frozenset(enrolled)
        for record in records:
            enrolled_courses = enrolled_by_student[record.student_id]
            if record.course_id not in enrolled_courses:
                raise ValueError(_enrollment_message(
                    record.student_id,
                    f"week {record.week} {record.interaction_type} record for "
                    f"{record.course_id!r}, which is not in the recorded enrollment",
                ))

    def validate(
        self,
        students: list[StudentPersona],
        records: list[InteractionRecord],
        states: dict[str, SimulationState],
        environment: ODLEnvironment,
    ) -> dict[str, int]:
        """Raise ``ValueError`` if :meth:`export_all` would refuse this data.

        Writes nothing. Returns the OULAD integer id of every student id.
        """
        semester_to_presentation(environment.semester_name)
        self._validate_single_term(records, states, environment)
        id_map = _build_student_id_map(students)
        for student in students:
            gender_to_oulad(student.gender)
        self._validate_student_references(students, records, states, id_map)
        self._validate_enrollments(students, records, states, environment)
        self._validate_outcomes(students, states)
        return id_map

    def export_all(
        self,
        students: list[StudentPersona],
        records: list[InteractionRecord],
        states: dict[str, SimulationState],
        environment: ODLEnvironment,
    ) -> dict[str, str]:
        """Export all 7 OULAD tables. Returns dict of table_name -> filepath.

        Raises:
            ValueError: If the semester name has no presentation code, the
                data does not fit one term, a student id is
                repeated, a student's gender has no OULAD value, a state does not belong to an exported student, a
                record belongs to a student who is not exported, a student's
                recorded enrollment is missing, malformed or contradicted by a
                record, or an enrollment has no finalized course outcome, for
                example because its final lies outside the simulated weeks.
                Nothing is written.
        """
        id_map = self.validate(students, records, states, environment)

        presentation = semester_to_presentation(environment.semester_name)

        # Build catalogs (assessment IDs, VLE site IDs)
        assessment_catalog = self._build_assessment_catalog(environment, presentation)
        vle_catalog = self._build_vle_catalog(environment, presentation)
        self.output_dir.mkdir(parents=True, exist_ok=True)

        paths = {}
        paths["courses"] = self._export_courses(environment, presentation)
        paths["assessments"] = self._export_assessments(assessment_catalog)
        paths["vle"] = self._export_vle(vle_catalog)
        paths["studentInfo"] = self._export_student_info(
            students, states, presentation, id_map,
        )
        paths["studentRegistration"] = self._export_student_registration(
            students, states, presentation, id_map,
        )
        paths["studentAssessment"] = self._export_student_assessment(
            records, assessment_catalog, id_map,
        )
        paths["studentVle"] = self._export_student_vle(
            records, vle_catalog, presentation, id_map,
        )

        logger.info("OULAD export: 7 tables written to %s", self.output_dir)
        return paths

    # -----------------------------------------
    # Catalog builders
    # -----------------------------------------

    def _build_assessment_catalog(
        self, env: ODLEnvironment, presentation: str,
    ) -> list[dict]:
        """Build assessment catalog with unique IDs for each assessment."""
        catalog = []
        assessment_id = 1
        for course in env.courses:
            # TMA assessments (assignments)
            n_assignments = len(course.assignment_weeks)
            tma_weight = round(100 / n_assignments) if n_assignments > 0 else 0
            for i, week in enumerate(course.assignment_weeks):
                catalog.append({
                    "code_module": course.id,
                    "code_presentation": presentation,
                    "id_assessment": assessment_id,
                    "assessment_type": "TMA",
                    "date": (week - 1) * 7,
                    "weight": tma_weight,
                    "_week": week,
                    "_type": "assignment_submit",
                })
                assessment_id += 1
            # Midterm as TMA; midterm_week 0 means the course has none
            if course.midterm_week >= 1:
                catalog.append({
                    "code_module": course.id,
                    "code_presentation": presentation,
                    "id_assessment": assessment_id,
                    "assessment_type": "TMA",
                    "date": (course.midterm_week - 1) * 7,
                    "weight": 0,  # midterm often separate from TMA weights
                    "_week": course.midterm_week,
                    "_type": "exam",
                })
                assessment_id += 1
            # Final exam
            catalog.append({
                "code_module": course.id,
                "code_presentation": presentation,
                "id_assessment": assessment_id,
                "assessment_type": "Exam",
                "date": "",  # OULAD convention: final exam date often empty
                "weight": 100,
                "_week": course.final_week,
                "_type": "exam",
            })
            assessment_id += 1
        return catalog

    def _build_vle_catalog(
        self, env: ODLEnvironment, presentation: str,
    ) -> list[dict]:
        """Build VLE material catalog with unique site IDs."""
        catalog = []
        site_id = 1
        for course in env.courses:
            # One VLE entry per interaction type per course
            activity_types = ["homepage", "forumng", "oucontent", "resource", "subpage"]
            if course.has_live_sessions:
                activity_types.append("oucollaborate")
            for activity in activity_types:
                catalog.append({
                    "id_site": site_id,
                    "code_module": course.id,
                    "code_presentation": presentation,
                    "activity_type": activity,
                    "week_from": 1,
                    "week_to": env.total_weeks,
                })
                site_id += 1
        return catalog

    # -----------------------------------------
    # Export methods (one per OULAD table)
    # -----------------------------------------

    def _export_courses(self, env: ODLEnvironment, presentation: str) -> str:
        filepath = self.output_dir / "courses.csv"
        with open(filepath, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=COURSES_COLUMNS, quoting=csv.QUOTE_ALL)
            writer.writeheader()
            for course in env.courses:
                writer.writerow({
                    "code_module": course.id,
                    "code_presentation": presentation,
                    "module_presentation_length": env.total_weeks * 7,
                })
        return str(filepath)

    def _export_assessments(self, catalog: list[dict]) -> str:
        filepath = self.output_dir / "assessments.csv"
        with open(filepath, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=ASSESSMENTS_COLUMNS, quoting=csv.QUOTE_ALL)
            writer.writeheader()
            for entry in catalog:
                writer.writerow({
                    "code_module": entry["code_module"],
                    "code_presentation": entry["code_presentation"],
                    "id_assessment": entry["id_assessment"],
                    "assessment_type": entry["assessment_type"],
                    "date": entry["date"],
                    "weight": entry["weight"],
                })
        return str(filepath)

    def _export_vle(self, catalog: list[dict]) -> str:
        filepath = self.output_dir / "vle.csv"
        with open(filepath, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=VLE_COLUMNS, quoting=csv.QUOTE_ALL)
            writer.writeheader()
            for entry in catalog:
                writer.writerow(entry)
        return str(filepath)

    def _export_student_info(
        self,
        students: list[StudentPersona],
        states: dict[str, SimulationState],
        presentation: str,
        id_map: dict[str, int],
    ) -> str:
        filepath = self.output_dir / "studentInfo.csv"
        with open(filepath, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=STUDENT_INFO_COLUMNS, quoting=csv.QUOTE_ALL)
            writer.writeheader()
            for student in students:
                state = states[student.id]
                student_int_id = id_map[student.id]
                region = select_region(self.rng)
                imd_band = select_imd_band(self.rng, student.socioeconomic_level)
                disability = "Y" if student.disability_severity > 0 else "N"
                # One row per recorded enrollment -- OULAD convention
                for course_id in state.courses_enrolled:
                    writer.writerow({
                        "code_module": course_id,
                        "code_presentation": presentation,
                        "id_student": student_int_id,
                        "gender": gender_to_oulad(student.gender),
                        "region": region,
                        "highest_education": education_to_oulad(student.prior_education_level),
                        "imd_band": imd_band,
                        "age_band": age_to_band(student.age),
                        "num_of_prev_attempts": 0,
                        "studied_credits": len(state.courses_enrolled) * _CREDITS_PER_COURSE,
                        "disability": disability,
                        "final_result": map_final_result(
                            state.course_outcomes[course_id].outcome,
                        ),
                    })
        return str(filepath)

    def _export_student_registration(
        self,
        students: list[StudentPersona],
        states: dict[str, SimulationState],
        presentation: str,
        id_map: dict[str, int],
    ) -> str:
        filepath = self.output_dir / "studentRegistration.csv"
        with open(filepath, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=STUDENT_REGISTRATION_COLUMNS, quoting=csv.QUOTE_ALL)
            writer.writeheader()
            for student in students:
                state = states[student.id]
                student_int_id = id_map[student.id]
                reg_date = int(self.rng.integers(-180, -10))
                unreg_date = ""
                if state.has_dropped_out and state.dropout_week is not None:
                    unreg_date = state.dropout_week * 7
                elif state.withdrawal_reason is not None and state.dropout_week is not None:
                    unreg_date = state.dropout_week * 7
                for course_id in state.courses_enrolled:
                    writer.writerow({
                        "code_module": course_id,
                        "code_presentation": presentation,
                        "id_student": student_int_id,
                        "date_registration": reg_date,
                        "date_unregistration": unreg_date,
                    })
        return str(filepath)

    def _export_student_assessment(
        self,
        records: list[InteractionRecord],
        assessment_catalog: list[dict],
        id_map: dict[str, int],
    ) -> str:
        """Export graded interactions (assignments, exams) to studentAssessment."""
        # Build lookup: (course_id, week, type) -> id_assessment
        assessment_lookup: dict[tuple[str, int, str], int] = {}
        for entry in assessment_catalog:
            key = (entry["code_module"], entry["_week"], entry["_type"])
            assessment_lookup[key] = entry["id_assessment"]

        filepath = self.output_dir / "studentAssessment.csv"
        with open(filepath, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=STUDENT_ASSESSMENT_COLUMNS, quoting=csv.QUOTE_ALL)
            writer.writeheader()
            for record in records:
                if record.interaction_type not in ("assignment_submit", "exam"):
                    continue
                key = (record.course_id, record.week, record.interaction_type)
                assessment_id = assessment_lookup.get(key)
                if assessment_id is None:
                    continue  # No matching assessment in catalog
                student_int_id = id_map[record.student_id]
                writer.writerow({
                    "id_assessment": assessment_id,
                    "id_student": student_int_id,
                    "date_submitted": _submission_day(record),
                    "is_banked": 0,
                    "score": self._score(record.quality_score),
                })
        return str(filepath)

    def _export_student_vle(
        self,
        records: list[InteractionRecord],
        vle_catalog: list[dict],
        presentation: str,
        id_map: dict[str, int],
    ) -> str:
        """Export non-graded interactions (logins, forum, live sessions) to studentVle."""
        # Build lookup: (course_id, activity_type) -> id_site
        site_lookup: dict[tuple[str, str], int] = {}
        for entry in vle_catalog:
            key = (entry["code_module"], entry["activity_type"])
            if key not in site_lookup:  # first match wins
                site_lookup[key] = entry["id_site"]

        filepath = self.output_dir / "studentVle.csv"
        with open(filepath, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=STUDENT_VLE_COLUMNS, quoting=csv.QUOTE_ALL)
            writer.writeheader()
            for record in records:
                activity = map_activity_type(record.interaction_type)
                if activity is None:
                    continue  # assignment/exam goes to studentAssessment
                site_key = (record.course_id, activity)
                site_id = site_lookup.get(site_key)
                if site_id is None:
                    continue
                student_int_id = id_map[record.student_id]
                clicks = click_heuristic(
                    record.interaction_type,
                    record.duration_minutes or 0,
                    record.metadata or {},
                )
                writer.writerow({
                    "code_module": record.course_id,
                    "code_presentation": presentation,
                    "id_student": student_int_id,
                    "id_site": site_id,
                    "date": _event_day(record),
                    "sum_click": clicks,
                })
        return str(filepath)
