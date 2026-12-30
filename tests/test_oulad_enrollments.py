"""Term-start course enrollments: recorded by the engine, exported as registrations."""

from __future__ import annotations

import csv
from dataclasses import fields
from pathlib import Path

import pytest

from synthed.agents.factory import StudentFactory
from synthed.agents.persona import StudentPersona
from synthed.data_output.oulad_exporter import OuladExporter
from synthed.data_output.oulad_mappings import student_id_to_int
from synthed.simulation.engine import SimulationEngine
from synthed.simulation.environment import Course, ODLEnvironment
from synthed.simulation.semester import (
    MultiSemesterRunner, SemesterCarryOverConfig, _build_state_overrides,
)
from synthed.simulation.state import CourseOutcome, InteractionRecord, SimulationState

_STUDENT_TABLES = ("studentInfo", "studentRegistration")
_ALL_TABLES = (
    "courses", "assessments", "vle", "studentInfo", "studentRegistration",
    "studentAssessment", "studentVle",
)
_CREDITS_PER_COURSE = 30
_SENTINEL_NAME = "keep.txt"
_SENTINEL_TEXT = "written before the rejected export"
_SEEDS = (42, 7, 123)


def _student(number: int = 1, enrolled_courses: int = 1) -> StudentPersona:
    return StudentPersona(display_id=f"S-{number:04d}", enrolled_courses=enrolled_courses)


def _state(student: StudentPersona, courses_enrolled, outcome: str = "Pass") -> SimulationState:
    state = SimulationState(
        student.id, courses_enrolled=courses_enrolled,
    )
    if type(courses_enrolled) is tuple:
        state.course_outcomes = {
            cid: CourseOutcome(outcome=outcome) for cid in courses_enrolled if isinstance(cid, str)
        }
    return state


def _rows(path: str) -> list[dict[str, str]]:
    with open(path, encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def _keys(path: str) -> list[tuple[str, str]]:
    return [(row["code_module"], row["id_student"]) for row in _rows(path)]


def _tree(root: Path) -> dict[str, bytes | None]:
    return {
        str(p.relative_to(root)): (p.read_bytes() if p.is_file() else None)
        for p in sorted(root.rglob("*"))
    }


class TestEngineRecordsEnrollment:
    def test_unset_history_is_unknown_and_field_order_is_kept(self):
        assert SimulationState("s").courses_enrolled is None
        assert [f.name for f in fields(SimulationState)][-8:] == [
            "courses_enrolled", "final_scores_by_course", "final_courses_expected",
            "env_shock_active_week", "env_shock_last_processed_week", "course_records",
            "course_outcomes", "missed_streak_by_course",
        ]

    @pytest.mark.parametrize("seed", _SEEDS)
    def test_every_student_gets_the_courses_selected_at_term_start(self, seed):
        env = ODLEnvironment()
        students = StudentFactory(seed=seed).generate_population(n=30)

        _, states, _ = SimulationEngine(env, seed=seed).run(students)

        course_ids = [c.id for c in env.courses]
        assert {s.enrolled_courses for s in students} != {len(course_ids)}
        for student in students:
            enrolled = states[student.id].courses_enrolled
            assert type(enrolled) is tuple
            assert enrolled == tuple(course_ids[:student.enrolled_courses])

    @pytest.mark.parametrize("seed", _SEEDS)
    def test_dropout_keeps_the_term_start_enrollment(self, seed):
        env = ODLEnvironment()
        students = StudentFactory(seed=seed).generate_population(n=60)

        _, states, _ = SimulationEngine(env, seed=seed).run(students)

        dropped = [s for s in students if states[s.id].has_dropped_out]
        assert dropped
        course_ids = [c.id for c in env.courses]
        for student in dropped:
            assert states[student.id].courses_enrolled == tuple(
                course_ids[:student.enrolled_courses]
            )

    def test_later_change_to_active_courses_does_not_touch_the_record(self):
        student = _student()
        _, states, _ = SimulationEngine(ODLEnvironment(), seed=42).run([student], weeks=1)
        state = states[student.id]

        state.courses_active.clear()

        assert state.courses_enrolled == ("CS101",)

    def test_start_override_of_active_courses_is_the_recorded_selection(self):
        student = _student(enrolled_courses=3)
        selection = ["MATH201"]

        _, states, _ = SimulationEngine(ODLEnvironment(), seed=42).run(
            [student], weeks=1,
            initial_state_overrides={student.id: {"courses_active": selection}},
        )
        state = states[student.id]
        selection.append("PSY202")

        assert state.courses_enrolled == ("MATH201",)
        assert state.courses_active == ["MATH201"]

    def test_enrollment_cannot_be_supplied_as_an_override(self):
        student, other = _student(1), _student(2)
        engine = SimulationEngine(ODLEnvironment(), seed=42)

        with pytest.raises(ValueError, match="courses_enrolled is engine-owned"):
            engine.run(
                [student, other], weeks=1,
                initial_state_overrides={
                    student.id: {"current_engagement": 0.9},
                    other.id: {"courses_enrolled": ("PSY202",)},
                },
            )

    def test_carry_over_does_not_pass_either_course_list_on(self):
        state = SimulationState(
            "s", courses_active=["CS101"], courses_enrolled=("CS101",),
        )

        overrides = _build_state_overrides(state, SemesterCarryOverConfig())

        assert "courses_enrolled" not in overrides
        assert "courses_active" not in overrides

    @pytest.mark.parametrize("seed", _SEEDS)
    def test_each_semester_records_its_own_enrollment(self, seed):
        env = ODLEnvironment()
        students = StudentFactory(seed=seed).generate_population(n=30)
        engine = SimulationEngine(env, seed=seed)

        result = MultiSemesterRunner(engine, n_semesters=2).run(students)

        first, second = (r.states for r in result.semester_results)
        survivors = [sid for sid in second if sid in first]
        assert survivors
        for sid in survivors:
            assert first[sid] is not second[sid]
            assert type(first[sid].courses_enrolled) is tuple
            assert type(second[sid].courses_enrolled) is tuple
            recorded = first[sid].courses_enrolled
            second[sid].courses_active.clear()
            assert first[sid].courses_enrolled == recorded
            assert second[sid].courses_enrolled == recorded


class TestExportUsesRecordedEnrollment:
    def test_initial_enrollment_survives_active_list_change(self, tmp_path):
        student = _student()
        env = ODLEnvironment(semester_name="Fall 2026")
        records, states, _ = SimulationEngine(env, seed=42).run([student])
        states[student.id].courses_active.clear()

        paths = OuladExporter(str(tmp_path)).export_all([student], records, states, env)

        for table in _STUDENT_TABLES:
            assert _keys(paths[table]) == [("CS101", "1")]

    @pytest.mark.parametrize("seed", _SEEDS)
    def test_real_run_writes_one_row_per_recorded_enrollment(self, tmp_path, seed):
        env = ODLEnvironment()
        students = StudentFactory(seed=seed).generate_population(n=30)
        records, states, _ = SimulationEngine(env, seed=seed).run(students)

        paths = OuladExporter(str(tmp_path), seed=seed).export_all(
            students, records, states, env,
        )

        expected = [
            (course_id, str(student_id_to_int(s.display_id)))
            for s in students for course_id in states[s.id].courses_enrolled
        ]
        assert len(expected) == sum(len(states[s.id].courses_enrolled) for s in students)
        assert len(expected) < len(students) * len(env.courses)
        assert len(set(expected)) == len(expected)
        for table in _STUDENT_TABLES:
            assert _keys(paths[table]) == expected

    def test_studied_credits_follow_the_recorded_enrollment(self, tmp_path):
        student = _student(enrolled_courses=4)
        state = _state(student, ("CS101", "PSY202"))

        paths = OuladExporter(str(tmp_path)).export_all(
            [student], [], {student.id: state}, ODLEnvironment(),
        )

        rows = _rows(paths["studentInfo"])
        assert [row["code_module"] for row in rows] == ["CS101", "PSY202"]
        assert {row["studied_credits"] for row in rows} == {str(2 * _CREDITS_PER_COURSE)}

    def test_known_zero_enrollment_writes_headers_only(self, tmp_path):
        student = _student()

        paths = OuladExporter(str(tmp_path)).export_all(
            [student], [], {student.id: _state(student, ())}, ODLEnvironment(),
        )

        assert set(paths) == set(_ALL_TABLES)
        for table in _STUDENT_TABLES:
            assert _rows(paths[table]) == []

    def test_course_catalog_is_not_filtered_by_enrollment(self, tmp_path):
        env = ODLEnvironment()
        student = _student()

        paths = OuladExporter(str(tmp_path)).export_all(
            [student], [], {student.id: _state(student, ("CS101",))}, env,
        )

        assert [row["code_module"] for row in _rows(paths["courses"])] == [
            c.id for c in env.courses
        ]


class TestInvalidEnrollmentIsRejected:
    def _assert_rejected(self, tmp_path, students, records, states, env, match):
        output = tmp_path / "absent"
        with pytest.raises(ValueError, match=match) as raised:
            OuladExporter(str(output)).export_all(students, records, states, env)
        assert not output.exists()
        return str(raised.value)

    def test_unknown_history_is_not_all_courses(self, tmp_path):
        student = _student()
        state = SimulationState(student.id)

        message = self._assert_rejected(
            tmp_path, [student], [], {student.id: state}, ODLEnvironment(),
            "Missing OULAD enrollment history",
        )

        assert student.id in message

    @pytest.mark.parametrize("courses_enrolled,detail", [
        (["CS101"], "tuple"),
        ("CS101", "tuple"),
        (("CS101", "CS101"), "CS101"),
        (("CS101", "NOPE"), "NOPE"),
        ((1,), "1"),
        ((None,), "None"),
        ((["CS101"],), "not a string"),
    ])
    def test_malformed_enrollment(self, tmp_path, courses_enrolled, detail):
        student = _student()

        message = self._assert_rejected(
            tmp_path, [student], [], {student.id: _state(student, courses_enrolled)},
            ODLEnvironment(), "Invalid OULAD enrollment",
        )

        assert student.id in message
        assert detail in message

    def test_duplicate_course_id_in_the_environment(self, tmp_path):
        env = ODLEnvironment(courses=[Course("CS101", "First"), Course("CS102", "Second")])
        env.courses[1].id = "CS101"  # a repeated id is refused at the build
        student = _student()

        message = self._assert_rejected(
            tmp_path, [student], [], {student.id: _state(student, ("CS101",))}, env,
            "Invalid OULAD enrollment",
        )

        assert "CS101" in message

    @pytest.mark.parametrize("courses_enrolled", [("CS101",), ()])
    def test_record_for_a_course_the_student_did_not_enroll_in(
        self, tmp_path, courses_enrolled,
    ):
        student = _student()
        record = InteractionRecord(student.id, 1, "PSY202", "forum_read")

        message = self._assert_rejected(
            tmp_path, [student], [record],
            {student.id: _state(student, courses_enrolled)}, ODLEnvironment(),
            "Invalid OULAD enrollment",
        )

        assert student.id in message
        assert "PSY202" in message

    def test_last_student_invalid_leaves_existing_output_untouched(self, tmp_path):
        (tmp_path / "oulad").mkdir()
        (tmp_path / "oulad" / _SENTINEL_NAME).write_text(_SENTINEL_TEXT, encoding="utf-8")
        before = _tree(tmp_path)
        students = [_student(1), _student(2), _student(3)]
        states = {s.id: _state(s, ("CS101",)) for s in students}
        states[students[-1].id].courses_enrolled = None

        with pytest.raises(ValueError, match="Missing OULAD enrollment history") as raised:
            OuladExporter(str(tmp_path)).export_all(students, [], states, ODLEnvironment())

        assert students[-1].id in str(raised.value)
        assert _tree(tmp_path) == before

    def test_enrollment_is_checked_before_outcomes(self, tmp_path):
        student = _student()
        state = SimulationState(student.id)

        self._assert_rejected(
            tmp_path, [student], [], {student.id: state}, ODLEnvironment(),
            "Missing OULAD enrollment history",
        )

    def test_rejection_does_not_change_the_state(self, tmp_path):
        student = _student()
        enrollment = ["CS101"]
        state = _state(student, enrollment)

        self._assert_rejected(
            tmp_path, [student], [], {student.id: state}, ODLEnvironment(),
            "Invalid OULAD enrollment",
        )

        assert state.courses_enrolled is enrollment
        assert enrollment == ["CS101"]
