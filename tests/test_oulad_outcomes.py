"""OULAD final_result: each course row carries the outcome of that course."""

from __future__ import annotations

import csv
from pathlib import Path

import pytest

from synthed.agents.factory import StudentFactory
from synthed.agents.persona import StudentPersona
from synthed.data_output.oulad_exporter import OuladExporter
from synthed.data_output.oulad_mappings import student_id_to_int
from synthed.pipeline import SynthEdPipeline
from synthed.pipeline_config import PipelineConfig
from synthed.simulation.engine import SimulationEngine
from synthed.simulation.environment import Course, ODLEnvironment
from synthed.simulation.course_grading import assign_course_outcomes
from synthed.simulation.grading import GradingConfig
from synthed.simulation.state import (
    CourseAssessmentRecord, CourseOutcome, InteractionRecord, SimulationState,
)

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
            courses_enrolled=("CS101",), final_courses_expected=("CS101",),
            course_records={"CS101": CourseAssessmentRecord(
                assignment_scores=[0.9], assignments_due=1,
            )},
        )
        assign_course_outcomes({student.id: state}, GradingConfig())

        paths = OuladExporter(str(tmp_path)).export_all(
            [student], [], {student.id: state}, _one_course_env(),
        )

        assert [row["final_result"] for row in _final_results(paths)] == ["Fail"]

    def test_completed_student_without_grades_stays_fail(self, tmp_path):
        student = _student()
        state = SimulationState(
            student.id, courses_enrolled=("CS101",), final_courses_expected=("CS101",),
            course_records={"CS101": CourseAssessmentRecord()},
        )
        assign_course_outcomes({student.id: state}, GradingConfig())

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
            student.id, courses_enrolled=("CS101",),
            course_outcomes={"CS101": CourseOutcome(outcome=outcome)}, **overrides,
        )

        paths = OuladExporter(str(tmp_path)).export_all(
            [student], [], {student.id: state}, _one_course_env(),
        )

        assert [row["final_result"] for row in _final_results(paths)] == [outcome]

    def test_every_course_row_has_its_own_outcome(self, tmp_path):
        env = ODLEnvironment()
        expected = dict(zip((c.id for c in env.courses), _OUTCOMES, strict=True))
        student = _student()
        state = SimulationState(
            student.id, outcome="Distinction", courses_enrolled=tuple(expected),
            course_outcomes={cid: CourseOutcome(outcome=o) for cid, o in expected.items()},
        )

        paths = OuladExporter(str(tmp_path)).export_all(
            [student], [], {student.id: state}, env,
        )

        assert {
            row["code_module"]: row["final_result"] for row in _final_results(paths)
        } == expected

    @pytest.mark.parametrize("seed", [42, 7, 123])
    @pytest.mark.parametrize("grading", [
        GradingConfig(),
        GradingConfig(pass_threshold=0.70, distinction_threshold=0.85),
        GradingConfig(grading_method="relative"),
    ], ids=["default", "strict-thresholds", "relative"])
    def test_real_run_exports_the_engine_outcome_per_course(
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

        rows = _final_results(paths)
        exported = {
            (int(row["id_student"]), row["code_module"]): row["final_result"] for row in rows
        }
        assert len(exported) == len(rows)
        assert exported == {
            (student_id_to_int(s.display_id), course_id): result.outcome
            for s in students for course_id, result in states[s.id].course_outcomes.items()
        }
        assert set(exported.values()) <= set(_OUTCOMES)

    @pytest.mark.parametrize("seed", [42, 7, 123])
    def test_results_differ_within_a_student(self, tmp_path, seed):
        report = SynthEdPipeline(config=PipelineConfig(
            seed=seed, output_dir=str(tmp_path), export_oulad=True,
        )).run(n_students=60)

        by_student: dict[str, set[str]] = {}
        for row in _final_results(report["exported_files"]["oulad"]):
            by_student.setdefault(row["id_student"], set()).add(row["final_result"])
        assert any(len(results) > 1 for results in by_student.values())


def _enrolled(student: StudentPersona, outcome) -> SimulationState:
    """A student with a Pass at student level and ``outcome`` in the one course."""
    return SimulationState(
        student.id, outcome="Pass", courses_enrolled=("CS101",),
        course_outcomes={"CS101": CourseOutcome(outcome=outcome)},
    )


class TestUnfinishedOutcomeIsRejected:
    def test_student_outcome_does_not_replace_a_missing_course_outcome(self, tmp_path):
        student = _student()
        state = SimulationState(student.id, outcome="Pass", courses_enrolled=("CS101",))
        output = tmp_path / "absent"

        with pytest.raises(ValueError, match="Missing OULAD course outcome") as raised:
            OuladExporter(str(output)).export_all(
                [student], [], {student.id: state}, ODLEnvironment(),
            )

        assert student.id in str(raised.value)
        assert "'CS101'" in str(raised.value)
        assert not output.exists()

    def test_pipeline_leaves_the_output_directory_untouched(self, tmp_path):
        """A refused OULAD export must not put new CSVs beside an older data set."""
        (tmp_path / "students.csv").write_text("earlier run", encoding="utf-8")
        config = PipelineConfig(
            seed=42, output_dir=str(tmp_path), export_oulad=True,
            environment=ODLEnvironment(total_weeks=7),
        )

        with pytest.raises(ValueError, match="final_not_offered"):
            SynthEdPipeline(config=config).run(n_students=10)

        assert [p.name for p in tmp_path.iterdir()] == ["students.csv"]
        assert (tmp_path / "students.csv").read_text(encoding="utf-8") == "earlier run"

    def test_run_that_ends_before_the_finals_cannot_be_exported(self, tmp_path):
        env = ODLEnvironment(total_weeks=7)
        students = StudentFactory(seed=42).generate_population(n=10)
        records, states, _ = SimulationEngine(env, seed=42).run(students)
        output = tmp_path / "absent"

        with pytest.raises(ValueError, match="Invalid OULAD outcome.*final_not_offered"):
            OuladExporter(str(output)).export_all(students, records, states, env)

        assert not output.exists()

    @pytest.mark.parametrize("outcome", [None, "", "pass", "Unknown", 1, ["Pass"]])
    def test_invalid_outcome_writes_nothing(self, tmp_path, outcome):
        student = _student()
        state = _enrolled(student, outcome)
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
        states = {s.id: _enrolled(s, "Pass") for s in students}
        states[students[-1].id] = _enrolled(students[-1], None)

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
        state = _enrolled(student, None)
        state.cumulative_gpa, state.gpa_count = 3.9, 5

        with pytest.raises(ValueError, match="Invalid OULAD outcome"):
            OuladExporter(str(tmp_path / "absent")).export_all(
                [student], [], {student.id: state}, ODLEnvironment(),
            )

        assert state.course_outcomes == {"CS101": CourseOutcome()}
        assert (state.cumulative_gpa, state.gpa_count) == (3.9, 5)
