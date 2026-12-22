"""OULAD final_result: the grading engine's outcome is exported unchanged."""

from __future__ import annotations

import csv
from collections import Counter
from pathlib import Path

import pytest

from synthed.agents.factory import StudentFactory
from synthed.agents.persona import StudentPersona
from synthed.data_output.oulad_exporter import OuladExporter
from synthed.data_output.oulad_mappings import student_id_to_int
from synthed.simulation.engine import SimulationEngine
from synthed.simulation.environment import Course, ODLEnvironment
from synthed.simulation.grading import GradingConfig, assign_outcomes
from synthed.simulation.state import InteractionRecord, SimulationState

_OUTCOMES = ("Withdrawn", "Pass", "Fail", "Distinction")
_SENTINEL_NAME = "keep.txt"
_SENTINEL_TEXT = "written before the rejected export"


def _student(number: int = 1) -> StudentPersona:
    return StudentPersona(display_id=f"S-{number:04d}", enrolled_courses=1)


def _one_course_env() -> ODLEnvironment:
    return ODLEnvironment(courses=[Course("CS101", "Test")])


def _final_results(paths: dict[str, str]) -> list[dict[str, str]]:
    with open(paths["studentInfo"], encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def _tree(root: Path) -> dict[str, bytes | None]:
    return {
        str(p.relative_to(root)): (p.read_bytes() if p.is_file() else None)
        for p in sorted(root.rglob("*"))
    }


class TestGradedOutcomeSurvivesExport:
    def test_missing_final_stays_fail_despite_passing_gpa(self, tmp_path):
        student = _student()
        state = SimulationState(
            student.id, cumulative_gpa=2.9, gpa_count=1,
            assignment_scores=[0.9], n_total_assignments=1,
            courses_active=["CS101"], courses_enrolled=("CS101",),
        )
        assign_outcomes({student.id: state}, GradingConfig())
        assert state.outcome == "Fail"

        paths = OuladExporter(str(tmp_path)).export_all(
            [student], [], {student.id: state}, _one_course_env(),
        )

        assert [row["final_result"] for row in _final_results(paths)] == ["Fail"]

    def test_completed_student_without_grades_stays_fail(self, tmp_path):
        student = _student()
        state = SimulationState(
            student.id, courses_active=["CS101"], courses_enrolled=("CS101",),
        )
        assign_outcomes({student.id: state}, GradingConfig())
        assert state.outcome == "Fail"

        paths = OuladExporter(str(tmp_path)).export_all(
            [student], [], {student.id: state}, _one_course_env(),
        )

        assert [row["final_result"] for row in _final_results(paths)] == ["Fail"]

    @pytest.mark.parametrize("outcome,overrides", [
        ("Distinction", {"cumulative_gpa": 2.5, "gpa_count": 5}),
        ("Distinction", {"cumulative_gpa": 0.0, "gpa_count": 0}),
        ("Pass", {"cumulative_gpa": 0.5, "gpa_count": 5}),
        ("Pass", {"cumulative_gpa": 3.9, "gpa_count": 5}),
        ("Fail", {"cumulative_gpa": 3.9, "gpa_count": 5}),
        ("Fail", {"cumulative_gpa": 0.0, "gpa_count": 0}),
        ("Withdrawn", {"cumulative_gpa": 3.0, "gpa_count": 5}),
        ("Pass", {"has_dropped_out": True, "dropout_week": 3}),
        ("Fail", {"withdrawal_reason": "serious_illness"}),
        ("Withdrawn", {"has_dropped_out": False, "withdrawal_reason": None}),
    ])
    def test_outcome_wins_over_gpa_and_withdrawal_flags(
        self, tmp_path, outcome, overrides,
    ):
        student = _student()
        state = SimulationState(
            student.id, outcome=outcome, courses_enrolled=("CS101",), **overrides,
        )

        paths = OuladExporter(str(tmp_path)).export_all(
            [student], [], {student.id: state}, _one_course_env(),
        )

        assert [row["final_result"] for row in _final_results(paths)] == [outcome]

    def test_outcome_is_repeated_for_every_course_row(self, tmp_path):
        env = ODLEnvironment()
        assert len(env.courses) > 1
        student = _student()
        state = SimulationState(
            student.id, outcome="Distinction",
            courses_enrolled=tuple(c.id for c in env.courses),
        )

        paths = OuladExporter(str(tmp_path)).export_all(
            [student], [], {student.id: state}, env,
        )

        rows = _final_results(paths)
        assert len(rows) == len(env.courses)
        assert {row["final_result"] for row in rows} == {"Distinction"}

    @pytest.mark.parametrize("seed", [42, 7, 123])
    @pytest.mark.parametrize("grading", [
        GradingConfig(),
        GradingConfig(pass_threshold=0.70, distinction_threshold=0.85),
        GradingConfig(grading_method="relative"),
    ], ids=["default", "strict-thresholds", "relative"])
    def test_real_run_exports_the_engine_outcome_per_student(
        self, tmp_path, seed, grading,
    ):
        env = ODLEnvironment()
        students = StudentFactory(seed=seed).generate_population(n=30)
        records, states, _ = SimulationEngine(
            environment=env, seed=seed, grading_config=grading,
        ).run(students)

        paths = OuladExporter(str(tmp_path), seed=seed).export_all(
            students, records, states, env,
        )

        exported: dict[int, set[str]] = {}
        for row in _final_results(paths):
            exported.setdefault(int(row["id_student"]), set()).add(row["final_result"])
        expected = {
            student_id_to_int(s.display_id): {states[s.id].outcome} for s in students
        }
        assert len(expected) == len(students)
        assert exported == expected
        assert Counter(states[s.id].outcome for s in students).keys() <= set(_OUTCOMES)


class TestUnfinishedOutcomeIsRejected:
    @pytest.mark.parametrize("outcome", [None, "", "pass", "Unknown", 1, ["Pass"]])
    def test_invalid_outcome_writes_nothing(self, tmp_path, outcome):
        student = _student()
        state = SimulationState(student.id, outcome=outcome)
        output = tmp_path / "absent"

        with pytest.raises(ValueError, match="Invalid OULAD outcome") as raised:
            OuladExporter(str(output)).export_all(
                [student], [], {student.id: state}, ODLEnvironment(),
            )

        assert student.id in str(raised.value)
        assert repr(outcome) in str(raised.value)
        assert not output.exists()

    def test_missing_state_writes_nothing(self, tmp_path):
        student = _student()
        output = tmp_path / "absent"

        with pytest.raises(ValueError, match="Invalid OULAD state owner") as raised:
            OuladExporter(str(output)).export_all(
                [student], [], {}, ODLEnvironment(),
            )

        assert student.id in str(raised.value)
        assert not output.exists()

    def test_last_student_invalid_leaves_existing_output_untouched(self, tmp_path):
        (tmp_path / "oulad").mkdir()
        (tmp_path / "oulad" / _SENTINEL_NAME).write_text(_SENTINEL_TEXT, encoding="utf-8")
        before = _tree(tmp_path)
        students = [_student(1), _student(2), _student(3)]
        states = {s.id: SimulationState(s.id, outcome="Pass") for s in students}
        states[students[-1].id].outcome = None

        with pytest.raises(ValueError, match="Invalid OULAD outcome") as raised:
            OuladExporter(str(tmp_path)).export_all(
                students, [], states, ODLEnvironment(),
            )

        assert students[-1].id in str(raised.value)
        assert _tree(tmp_path) == before

    def test_last_student_without_state_writes_nothing(self, tmp_path):
        output = tmp_path / "absent"
        students = [_student(1), _student(2)]
        states = {students[0].id: SimulationState(students[0].id, outcome="Pass")}

        with pytest.raises(ValueError, match="Invalid OULAD state owner") as raised:
            OuladExporter(str(output)).export_all(
                students, [], states, ODLEnvironment(),
            )

        assert students[-1].id in str(raised.value)
        assert not output.exists()

    def test_term_scope_is_checked_before_outcomes(self, tmp_path):
        student = _student()
        state = SimulationState(student.id, outcome=None)
        late = InteractionRecord(student.id, 17, "CS101", "forum_read")

        with pytest.raises(ValueError, match="OULAD single-term"):
            OuladExporter(str(tmp_path / "absent")).export_all(
                [student], [late], {student.id: state}, ODLEnvironment(),
            )

    def test_rejection_does_not_change_the_states(self, tmp_path):
        student = _student()
        state = SimulationState(
            student.id, outcome=None, cumulative_gpa=3.9, gpa_count=5,
        )

        with pytest.raises(ValueError, match="Invalid OULAD outcome"):
            OuladExporter(str(tmp_path / "absent")).export_all(
                [student], [], {student.id: state}, ODLEnvironment(),
            )

        assert state.outcome is None
        assert (state.cumulative_gpa, state.gpa_count) == (3.9, 5)
