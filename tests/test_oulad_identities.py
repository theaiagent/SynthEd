"""OULAD student identifiers: unique, deterministic, and shared by all student tables."""

from __future__ import annotations

import csv
from pathlib import Path

import pytest

from synthed.agents.factory import StudentFactory
from synthed.agents.persona import StudentPersona
from synthed.data_output.oulad_exporter import OuladExporter
from synthed.simulation.engine import SimulationEngine
from synthed.simulation.environment import Course, ODLEnvironment
from synthed.simulation.grading import GradingConfig
from synthed.simulation.state import CourseOutcome, InteractionRecord, SimulationState

_STUDENT_TABLES = ("studentInfo", "studentRegistration", "studentVle")
_SENTINEL_NAME = "keep.txt"
_SENTINEL_TEXT = "written before the rejected export"
_ASSIGNMENT_WEEK = 3
_SEEDS = (42, 7, 123)


def _uuid(number: int) -> str:
    return f"00000000-0000-7000-8000-{number:012d}"


def _persona(number: int, display_id: str) -> StudentPersona:
    return StudentPersona(id=_uuid(number), display_id=display_id, enrolled_courses=1)


def _state(student_id: str, outcome: str | None = "Fail") -> SimulationState:
    return SimulationState(
        student_id, courses_enrolled=("CS101",),
        course_outcomes={"CS101": CourseOutcome(outcome=outcome)},
    )


def _states(students: list[StudentPersona]) -> dict[str, SimulationState]:
    return {s.id: _state(s.id) for s in students}


def _env() -> ODLEnvironment:
    return ODLEnvironment(courses=[Course("CS101", "Test")])


def _record(
    student_id: str, interaction_type: str, score: float = 0.0,
    week: int = _ASSIGNMENT_WEEK,
) -> InteractionRecord:
    return InteractionRecord(
        student_id, week, "CS101", interaction_type, quality_score=score,
    )


def _rows(path: str) -> list[dict[str, str]]:
    with open(path, encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def _tables(paths: dict[str, str]) -> dict[str, list[dict[str, str]]]:
    return {name: _rows(path) for name, path in paths.items()}


def _ids(rows: list[dict[str, str]]) -> set[str]:
    return {row["id_student"] for row in rows}


def _tree(root: Path) -> dict[str, bytes | None]:
    return {
        str(p.relative_to(root)): (p.read_bytes() if p.is_file() else None)
        for p in sorted(root.rglob("*"))
    }


def _export(
    output: Path, students: list[StudentPersona], records: list[InteractionRecord],
) -> dict[str, list[dict[str, str]]]:
    # Without a grade floor the exported score is the quality times 100, so it
    # can identify the student.
    exporter = OuladExporter(str(output), grading_config=GradingConfig(grade_floor=0.0))
    paths = exporter.export_all(
        students, records, _states(students), _env(),
    )
    return _tables(paths)


def _mapping(output: Path, students: list[StudentPersona]) -> dict[str, str]:
    """Return {uuid: id_student}, telling students apart by assignment score."""
    scores = {s.id: (index + 1) * 10 for index, s in enumerate(students)}
    records = [
        _record(s.id, "assignment_submit", scores[s.id] / 100) for s in students
    ]
    rows = _export(output, students, records)["studentAssessment"]
    by_score = {row["score"]: row["id_student"] for row in rows}
    assert len(rows) == len(students)
    return {sid: by_score[str(score)] for sid, score in scores.items()}


class TestIdentifierAllocation:
    def test_ids_are_stable_across_tables_and_input_order(self, tmp_path):
        students = [_persona(1, ""), _persona(2, "S-0007"), _persona(3, "")]
        records = [
            record
            for student, score in zip(students, (0.2, 0.8, 0.5))
            for record in (
                _record(student.id, "assignment_submit", score),
                _record(student.id, "lms_login"),
            )
        ]
        orders = ((students, records), (students[::-1], records[::-1]))

        for index, (ordered_students, ordered_records) in enumerate(orders):
            tables = _export(tmp_path / str(index), ordered_students, ordered_records)

            assessed = {
                row["score"]: row["id_student"] for row in tables["studentAssessment"]
            }
            assert assessed == {"20": "1", "80": "7", "50": "2"}
            for table in _STUDENT_TABLES:
                assert _ids(tables[table]) == {"1", "2", "7"}

    def test_empty_display_ids_get_distinct_positive_ids(self, tmp_path):
        students = [_persona(1, ""), _persona(2, "")]

        first = _mapping(tmp_path / "0", students)
        second = _mapping(tmp_path / "1", students[::-1])

        assert len(set(first.values())) == 2
        assert all(int(value) > 0 for value in first.values())
        assert first == second

    @pytest.mark.parametrize("step", [1, -1], ids=["forward", "reversed"])
    def test_shared_number_is_given_to_neither_student(self, tmp_path, step):
        students = [_persona(1, "S-0001"), _persona(2, "S-1"), _persona(3, "2")]

        mapping = _mapping(tmp_path, students[::step])

        assert mapping == {_uuid(1): "1", _uuid(2): "3", _uuid(3): "2"}

    @pytest.mark.parametrize("display_id", [
        "0", "S-0000", "-2", " ", " 7", "7 ", "s-7", "S-7a", "abc", "٧",
    ])
    def test_unusable_display_id_gets_a_fallback_number(self, tmp_path, display_id):
        alone = _export(tmp_path / "alone", [_persona(1, display_id)], [])
        pair = _mapping(
            tmp_path / "pair", [_persona(1, display_id), _persona(2, "S-0001")],
        )

        assert _ids(alone["studentInfo"]) == {"1"}
        assert pair == {_uuid(1): "2", _uuid(2): "1"}

    @pytest.mark.parametrize("display_id", ["42", "S-0042"])
    def test_positive_display_number_is_kept(self, tmp_path, display_id):
        tables = _export(tmp_path, [_persona(1, display_id)], [])

        assert _ids(tables["studentInfo"]) == {"42"}

    def test_kept_numbers_are_reserved_before_fallbacks(self, tmp_path):
        students = [_persona(9, "1"), _persona(1, "")]

        mapping = _mapping(tmp_path, students)

        assert mapping == {_uuid(9): "1", _uuid(1): "2"}

    @pytest.mark.parametrize("seed", _SEEDS)
    def test_real_run_keeps_factory_ids_and_links_every_table(self, tmp_path, seed):
        env = ODLEnvironment()
        students = StudentFactory(seed=seed).generate_population(n=30)
        records, states, _ = SimulationEngine(env, seed=seed).run(students)

        tables = _tables(OuladExporter(str(tmp_path), seed=seed).export_all(
            students, records, states, env,
        ))

        known = _ids(tables["studentInfo"])
        assert known == {str(int(s.display_id.replace("S-", ""))) for s in students}
        for table in ("studentInfo", "studentRegistration"):
            keys = [(r["code_module"], r["id_student"]) for r in tables[table]]
            assert len(set(keys)) == len(keys)
        for table in ("studentAssessment", "studentVle"):
            assert tables[table]
            assert _ids(tables[table]) <= known
        for table in (*_STUDENT_TABLES, "studentAssessment"):
            assert "0" not in _ids(tables[table])


class TestInvalidReferencesAreRejected:
    def _assert_rejected(self, tmp_path, students, records, states, match):
        output = tmp_path / "absent"
        with pytest.raises(ValueError, match=match) as raised:
            OuladExporter(str(output)).export_all(students, records, states, _env())
        assert not output.exists()
        return str(raised.value)

    def test_duplicate_student_uuid(self, tmp_path):
        students = [_persona(1, "S-0001"), _persona(1, "S-0002")]

        message = self._assert_rejected(
            tmp_path, students, [], _states(students),
            "Duplicate OULAD student UUID",
        )

        assert _uuid(1) in message

    @pytest.mark.parametrize("interaction_type", [
        "assignment_submit", "lms_login", "forum_read", "exam",
    ])
    def test_record_of_an_unknown_student(self, tmp_path, interaction_type):
        students = [_persona(1, "S-0001")]
        stray = _record("someone-else", interaction_type)

        message = self._assert_rejected(
            tmp_path, students, [stray], _states(students),
            "Unknown OULAD record owner",
        )

        assert "someone-else" in message

    def test_state_without_an_exported_student(self, tmp_path):
        students = [_persona(1, "S-0001")]
        states = {**_states(students), _uuid(8): _state(_uuid(8))}

        message = self._assert_rejected(
            tmp_path, students, [], states, "Invalid OULAD state owner",
        )

        assert _uuid(8) in message

    def test_state_key_differs_from_its_student_id(self, tmp_path):
        student = _persona(1, "S-0001")

        message = self._assert_rejected(
            tmp_path, [student], [], {student.id: _state(_uuid(8))},
            "Invalid OULAD state owner",
        )

        assert student.id in message

    def test_student_without_a_state(self, tmp_path):
        students = [_persona(1, "S-0001"), _persona(2, "S-0002")]

        message = self._assert_rejected(
            tmp_path, students, [], _states(students[:1]),
            "Invalid OULAD state owner",
        )

        assert students[1].id in message

    def test_existing_output_is_untouched(self, tmp_path):
        (tmp_path / "oulad").mkdir()
        (tmp_path / "oulad" / _SENTINEL_NAME).write_text(_SENTINEL_TEXT, encoding="utf-8")
        before = _tree(tmp_path)
        students = [_persona(1, "S-0001")]
        states = {**_states(students), _uuid(8): _state(_uuid(8))}

        with pytest.raises(ValueError, match="Invalid OULAD state owner"):
            OuladExporter(str(tmp_path)).export_all(students, [], states, _env())

        assert _tree(tmp_path) == before

    def test_term_scope_is_checked_before_record_ownership(self, tmp_path):
        students = [_persona(1, "S-0001")]
        stray = _record("someone-else", "forum_read", week=17)

        self._assert_rejected(
            tmp_path, students, [stray], _states(students), "OULAD single-term",
        )

    def test_term_scope_is_checked_before_student_ids(self, tmp_path):
        students = [_persona(1, "S-0001"), _persona(1, "S-0002")]
        late = _record(students[0].id, "forum_read", week=17)

        self._assert_rejected(
            tmp_path, students, [late], _states(students), "OULAD single-term",
        )

    @pytest.mark.parametrize(
        "builder", ["_build_assessment_catalog", "_build_vle_catalog"],
    )
    def test_catalog_failure_leaves_no_output_directory(
        self, tmp_path, monkeypatch, builder,
    ):
        def fail(*_args):
            raise RuntimeError("catalog failure")

        # Both catalogs are built after the preflight checks and must still
        # precede the first write.
        monkeypatch.setattr(OuladExporter, builder, fail)
        students = [_persona(1, "S-0001")]
        output = tmp_path / "absent"

        with pytest.raises(RuntimeError, match="catalog failure"):
            OuladExporter(str(output)).export_all(
                students, [], _states(students), _env(),
            )

        assert not output.exists()

    def test_record_ownership_is_checked_before_outcomes(self, tmp_path):
        student = _persona(1, "S-0001")
        stray = _record("someone-else", "forum_read")

        self._assert_rejected(
            tmp_path, [student], [stray], {student.id: _state(student.id, None)},
            "Unknown OULAD record owner",
        )

    def test_state_ownership_is_checked_before_record_ownership(self, tmp_path):
        students = [_persona(1, "S-0001")]
        states = {**_states(students), _uuid(8): _state(_uuid(8))}

        self._assert_rejected(
            tmp_path, students, [_record("someone-else", "forum_read")], states,
            "Invalid OULAD state owner",
        )

    def test_inputs_are_not_changed(self, tmp_path):
        students = [_persona(1, ""), _persona(2, "S-0007")]
        records = [_record(s.id, "lms_login") for s in students]
        states = _states(students)
        identities = [(s.id, s.display_id) for s in students]
        keys = list(states)

        OuladExporter(str(tmp_path / "ok")).export_all(students, records, states, _env())
        records.append(_record("someone-else", "lms_login"))
        self._assert_rejected(
            tmp_path, students, records, states, "Unknown OULAD record owner",
        )

        assert [(s.id, s.display_id) for s in students] == identities
        assert list(states) == keys
        assert len(records) == len(students) + 1
