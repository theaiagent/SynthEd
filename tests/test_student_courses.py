"""Courses taken, passed and graded per student, which replace a student-level label."""

from __future__ import annotations

import csv
from dataclasses import fields
from statistics import mean

import pytest

from synthed.agents.factory import StudentFactory
from synthed.agents.persona import StudentPersona
from synthed.analysis._sim_runner import _extract_metrics
from synthed.data_output.exporter import DataExporter
from synthed.pipeline import SynthEdPipeline
from synthed.pipeline_config import PipelineConfig
from synthed.simulation.engine import SimulationEngine
from synthed.simulation.environment import ODLEnvironment
from synthed.simulation.state import CourseOutcome, SimulationState
from synthed.simulation.statistics import student_course_summary, student_course_totals

_SEEDS = (42, 7, 123)
_REMOVED_FIELDS = (
    "outcome", "semester_grade", "final_score", "midterm_exam_scores",
    "assignment_scores", "forum_scores", "n_total_assignments", "n_total_forums",
)
_REMOVED_RATES = (
    "pass_rate", "distinction_rate", "fail_rate", "withdrawn_rate", "outcome_distribution",
)
_COLUMNS = ("courses_taken", "courses_passed", "courses_graded", "mean_course_grade")


def _state(sid, **outcomes) -> SimulationState:
    return SimulationState(sid, course_outcomes=outcomes)


def _two_semesters():
    """s1 stays, s2 has only a final outside the weeks, s3 withdraws in the first term."""
    first = {
        "s1": _state(
            "s1", A=CourseOutcome(grade=0.8, outcome="Distinction"),
            B=CourseOutcome(outcome="Fail", reason="final_not_sat"),
            C=CourseOutcome(grade=0.0, outcome="Fail", reason="below_pass_threshold"),
        ),
        "s2": _state("s2", A=CourseOutcome(reason="final_not_offered")),
        "s3": _state("s3", A=CourseOutcome(outcome="Withdrawn", reason="withdrawn")),
    }
    second = {"s1": _state("s1", A=CourseOutcome(grade=0.4, outcome="Pass"))}
    return [first, second]


def _rows(path):
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


class TestRemovedLabel:
    @pytest.mark.parametrize("name", _REMOVED_FIELDS)
    def test_state_has_no_pooled_field(self, name):
        assert name not in {field.name for field in fields(SimulationState)}

    @pytest.mark.parametrize("name", _REMOVED_FIELDS)
    def test_removed_field_is_rejected_as_a_starting_override(self, name):
        """Setting it would add an attribute that nothing reads."""
        engine = SimulationEngine(ODLEnvironment(), seed=42)
        with pytest.raises(ValueError, match=f"{name} is no longer a state field"):
            engine.run(
                [StudentPersona(id="s")], initial_state_overrides={"s": {name: None}},
            )

    def test_summary_has_no_student_level_rates(self):
        summary = SimulationEngine(ODLEnvironment(), seed=42).summary_statistics(
            {"s": SimulationState("s")},
        )
        assert not set(summary) & set(_REMOVED_RATES)


class TestTotals:
    def test_every_semester_counts(self):
        totals = student_course_totals([s["s1"] for s in _two_semesters()])
        assert (totals.taken, totals.passed, totals.graded) == (4, 2, 3)
        # The real 0.0 counts; the course without a final has no grade to average.
        assert totals.mean_grade == pytest.approx((0.8 + 0.0 + 0.4) / 3)

    @pytest.mark.parametrize("sid,taken", [("s2", 0), ("s3", 1)])
    def test_without_a_grade_the_mean_is_none(self, sid, taken):
        totals = student_course_totals([_two_semesters()[0][sid]])
        assert (totals.taken, totals.passed, totals.graded) == (taken, 0, 0)
        assert totals.mean_grade is None

    def test_mean_does_not_depend_on_course_order(self):
        results = {c: CourseOutcome(grade=g, outcome="Fail")
                   for c, g in (("A", 0.1), ("B", 0.2), ("C", 0.3))}
        backward = dict(reversed(results.items()))
        assert (student_course_totals([_state("s", **results)])
                == student_course_totals([_state("s", **backward)]))


class TestSummary:
    def test_students_are_weighted_equally(self):
        assert student_course_summary(_two_semesters()) == {
            "students": 3,
            "mean_courses_taken": pytest.approx(5 / 3),
            "mean_courses_passed": pytest.approx(2 / 3),
            "mean_courses_graded": pytest.approx(1.0),
            "students_without_grade": 2,
            "mean_course_grade": pytest.approx(0.4),
        }

    def test_no_student_gives_no_means(self):
        assert student_course_summary([{}]) == {
            "students": 0, "mean_courses_taken": None, "mean_courses_passed": None,
            "mean_courses_graded": None,
            "students_without_grade": 0, "mean_course_grade": None,
        }


class TestExport:
    def test_students_csv_reports_the_simulated_load_in_a_short_catalogue(self, tmp_path):
        student = StudentPersona(id="s", enrolled_courses=6)
        environment = ODLEnvironment(courses=ODLEnvironment().courses[:1])
        records, states, network = SimulationEngine(environment, seed=42).run([student])

        paths = DataExporter(str(tmp_path)).export_all([student], records, states, network)
        row, = _rows(paths["students"])
        assert len(states["s"].courses_enrolled) == 1
        assert int(row["enrolled_courses"]) == len(states["s"].courses_enrolled)
        assert row["requested_courses"] == "6"

    def test_students_csv_uses_initial_enrollment_across_semesters(self, tmp_path):
        student = StudentPersona(id="s", enrolled_courses=4)
        first = {"s": SimulationState("s", courses_enrolled=("A", "B"), courses_active=[])}
        last = {"s": SimulationState("s", courses_enrolled=("C",), courses_active=["C"])}
        paths = DataExporter(str(tmp_path)).export_all(
            [student], [], last, semester_states=[first, last],
        )
        assert _rows(paths["students"])[0]["enrolled_courses"] == "2"

    def test_students_csv_distinguishes_empty_and_unknown_enrollment(self, tmp_path):
        students = [StudentPersona(id=sid, enrolled_courses=3) for sid in ("empty", "unknown", "absent")]
        states = {
            "empty": SimulationState("empty", courses_enrolled=()),
            "unknown": SimulationState("unknown", courses_enrolled=None),
        }
        exporter = DataExporter(str(tmp_path))
        paths = exporter.export_all(students, [], states)
        assert [r["enrolled_courses"] for r in _rows(paths["students"])] == ["0", "", ""]

        standalone = _rows(exporter.export_students(students))
        assert all(r["enrolled_courses"] == "" and r["requested_courses"] == "3" for r in standalone)

    def test_missing_grade_is_blank_and_counts_cover_all_semesters(self, tmp_path):
        semesters = _two_semesters()
        students = [StudentPersona(id=sid) for sid in ("s1", "s2", "s3")]
        last = {**semesters[0], **semesters[1]}

        with pytest.raises(ValueError, match="no state of student s1"):
            DataExporter(str(tmp_path)).export_outcomes(students, last, semester_states=[{}])
        assert not (tmp_path / "outcomes.csv").exists()

        path = DataExporter(str(tmp_path)).export_outcomes(
            students, last, semester_states=semesters,
        )
        cells = {r["student_id"]: tuple(r[c] for c in _COLUMNS) for r in _rows(path)}
        assert cells["s1"][:3] == ("4", "2", "3")
        assert float(cells["s1"][3]) == pytest.approx(0.4)
        assert cells["s2"] == ("0", "0", "0", "")
        assert cells["s3"] == ("1", "0", "0", "")


class TestCalibrationMetrics:
    _SUMMARY = {
        "dropout_rate": 0.3, "mean_final_engagement": 0.5, "mean_final_gpa": 2.5,
        "std_final_engagement": 0.1,
        "course_outcomes": {"total": {
            "pass_rate": 0.4, "distinction_rate": 0.1, "fail_rate": 0.2,
        }},
    }

    def test_rates_are_per_course_enrollment(self):
        metrics = _extract_metrics(self._SUMMARY)
        assert metrics["course_pass_rate"] == 0.4
        assert metrics["course_distinction_rate"] == 0.1
        assert metrics["course_fail_rate"] == 0.2
        assert not set(metrics) & set(_REMOVED_RATES)

    def test_missing_rates_are_an_error_not_a_zero(self):
        summary = {k: v for k, v in self._SUMMARY.items() if k != "course_outcomes"}
        with pytest.raises(KeyError, match="course_outcomes"):
            _extract_metrics(summary)


class TestSeededRuns:
    @pytest.mark.parametrize("n_semesters", [1, 2])
    @pytest.mark.parametrize("seed", _SEEDS)
    def test_outcomes_csv_agrees_with_course_outcomes_csv(self, tmp_path, seed, n_semesters):
        report = SynthEdPipeline(config=PipelineConfig(
            seed=seed, output_dir=str(tmp_path), n_semesters=n_semesters,
        )).run(n_students=60)
        by_student: dict[str, list[dict]] = {}
        for row in _rows(report["exported_files"]["course_outcomes"]):
            by_student.setdefault(row["student_id"], []).append(row)
        for row in _rows(report["exported_files"]["students"]):
            courses = by_student[row["student_id"]]
            assert int(row["enrolled_courses"]) == sum(c["semester"] == "1" for c in courses)
        students = _rows(report["exported_files"]["outcomes"])

        means = []
        for student in students:
            courses = by_student[student["student_id"]]
            grades = [float(c["course_grade"]) for c in courses if c["course_grade"]]
            assert int(student["courses_taken"]) == sum(c["outcome"] != "" for c in courses)
            assert int(student["courses_passed"]) == sum(
                c["outcome"] in ("Pass", "Distinction") for c in courses)
            assert int(student["courses_graded"]) == len(grades)
            assert (student["mean_course_grade"] == "") == (not grades)
            if grades:
                assert float(student["mean_course_grade"]) == pytest.approx(mean(grades))
                means.append(mean(grades))

        summary = report["simulation_summary"]["student_courses"]
        assert summary["students"] == len(students) == 60
        assert summary["students_without_grade"] == 60 - len(means)
        assert summary["mean_course_grade"] == pytest.approx(mean(means))
        assert summary["mean_courses_passed"] == pytest.approx(
            mean(int(s["courses_passed"]) for s in students))

    @pytest.mark.parametrize("seed", _SEEDS)
    def test_run_without_finals_in_reach_counts_no_course_as_taken(self, seed):
        students = StudentFactory(seed=seed).generate_population(n=30)
        _, states, _ = SimulationEngine(ODLEnvironment(total_weeks=7), seed=seed).run(students)
        staying = {k: v for k, v in states.items() if not v.has_dropped_out}
        assert staying
        assert student_course_summary([staying])["mean_courses_taken"] == 0
