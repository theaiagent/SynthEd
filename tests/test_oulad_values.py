"""Exported values: OULAD score scale, late submissions, and times that are not simulated."""

from __future__ import annotations

import csv
from pathlib import Path

import pytest

from synthed.agents.persona import StudentPersona
from synthed.analysis.oulad_targets import extract_targets
from synthed.data_output.exporter import DataExporter
from synthed.data_output.oulad_exporter import OuladExporter
from synthed.pipeline import SynthEdPipeline
from synthed.pipeline_config import PipelineConfig
from synthed.simulation.environment import Course, ODLEnvironment
from synthed.simulation.grading import GradingConfig
from synthed.simulation.state import CourseOutcome, InteractionRecord, SimulationState

_SEEDS = [42, 7, 123]
_N_STUDENTS = 60
_GRADED = ("assignment_submit", "exam")
_COURSE = "CS101"
_ASSIGNMENT_WEEK = 3
# A score is rounded twice: the quality to 0.01, then the score to 1 point.
_MAX_SCORE_ERROR = 0.5 + 0.5
_MAX_GPA_ERROR = _MAX_SCORE_ERROR / 25 + 0.005


def _rows(path: Path) -> list[dict[str, str]]:
    with open(path, encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def _run(output: Path, seed: int, **config) -> dict:
    pipeline = SynthEdPipeline(config=PipelineConfig(
        seed=seed, output_dir=str(output), export_oulad=True, **config,
    ))
    return pipeline.run(n_students=_N_STUDENTS)


def _one_course_env() -> ODLEnvironment:
    return ODLEnvironment(courses=[Course(
        id=_COURSE, name="Course", assignment_weeks=[_ASSIGNMENT_WEEK, 5, 10],
    )])


def _export_records(output: Path, records: list[InteractionRecord], **kwargs) -> dict[str, list]:
    student = StudentPersona(id="student", display_id="S-0001")
    state = SimulationState(
        student.id, courses_enrolled=(_COURSE,),
        course_outcomes={_COURSE: CourseOutcome(outcome="Pass")},
    )
    paths = OuladExporter(str(output), **kwargs).export_all(
        [student], records, {student.id: state}, _one_course_env(),
    )
    return {name: _rows(Path(path)) for name, path in paths.items()}


def _submission(quality: float = 0.5, **kwargs) -> InteractionRecord:
    return InteractionRecord(
        "student", _ASSIGNMENT_WEEK, _COURSE, "assignment_submit",
        quality_score=quality, **kwargs,
    )


class TestScoreScale:
    @pytest.mark.parametrize("seed", _SEEDS)
    @pytest.mark.parametrize("grade_floor", [0.45, 0.2])
    def test_mean_score_of_a_student_is_the_reported_gpa(self, tmp_path, seed, grade_floor):
        _run(tmp_path, seed, grading_config=GradingConfig(grade_floor=grade_floor))
        scores: dict[int, list[int]] = {}
        for row in _rows(tmp_path / "oulad" / "studentAssessment.csv"):
            scores.setdefault(int(row["id_student"]), []).append(int(row["score"]))
        gpa = {
            int(row["display_id"].removeprefix("S-")): float(row["final_gpa"])
            for row in _rows(tmp_path / "outcomes.csv") if row["final_gpa"]
        }

        assert len(scores) > 0
        assert set(scores) == set(gpa)
        for student, values in scores.items():
            assert sum(values) / len(values) / 25 == pytest.approx(
                gpa[student], abs=_MAX_GPA_ERROR,
            )

    @pytest.mark.parametrize("seed", _SEEDS)
    def test_extracted_gpa_target_is_the_reported_gpa(self, tmp_path, seed):
        """One course per student, so both means weight students equally."""
        report = _run(tmp_path, seed, environment=_one_course_env())

        targets = extract_targets(tmp_path / "oulad")

        assert targets.gpa_mean == pytest.approx(
            report["simulation_summary"]["mean_final_gpa"], abs=_MAX_GPA_ERROR,
        )

    @pytest.mark.parametrize(("quality", "expected"), [(0.0, "45"), (0.4, "67"), (0.41, "68"), (1.0, "100")])
    def test_default_floor_applies_without_a_grading_config(self, tmp_path, quality, expected):
        rows = _export_records(tmp_path, [_submission(quality)])["studentAssessment"]
        assert [row["score"] for row in rows] == [expected]

    def test_zero_floor_exports_the_raw_score(self, tmp_path):
        rows = _export_records(
            tmp_path, [_submission(0.0)], grading_config=GradingConfig(grade_floor=0.0),
        )["studentAssessment"]
        assert [row["score"] for row in rows] == ["0"]


class TestLateSubmission:
    @pytest.mark.parametrize("seed", _SEEDS)
    def test_late_flag_is_recovered_from_the_oulad_tables(self, tmp_path, seed):
        _run(tmp_path, seed)
        due = {
            row["id_assessment"]: row["date"]
            for row in _rows(tmp_path / "oulad" / "assessments.csv")
        }
        late = [
            int(row["date_submitted"]) > int(due[row["id_assessment"]])
            for row in _rows(tmp_path / "oulad" / "studentAssessment.csv")
            if due[row["id_assessment"]] != ""
        ]
        # Same record order in both files. Finals have no date in the catalog.
        flagged = [
            row["is_late"] == "True"
            for row in _rows(tmp_path / "interactions.csv")
            if row["interaction_type"] in _GRADED and row["exam_type"] != "final"
        ]

        assert late == flagged
        assert 0 < sum(late) < len(late)

    @pytest.mark.parametrize(("offset_hours", "late", "expected"), [
        (None, False, 14), (None, True, 15), (0.0, True, 15),
        (30.0, False, 15), (30.0, True, 15), (72.0, True, 17),
    ])
    def test_given_submission_time_is_kept(self, tmp_path, offset_hours, late, expected):
        record = _submission(timestamp_offset_hours=offset_hours, metadata={"is_late": late})
        rows = _export_records(tmp_path, [record])["studentAssessment"]
        assert [int(row["date_submitted"]) for row in rows] == [expected]


class TestTimesNotSimulated:
    @pytest.mark.parametrize("seed", _SEEDS)
    def test_blank_instead_of_zero(self, tmp_path, seed):
        _run(tmp_path, seed)
        rows = _rows(tmp_path / "interactions.csv")

        assert {row["interaction_type"] for row in rows} == {
            "lms_login", "forum_read", "forum_post", "live_session", *_GRADED,
        }
        for row in rows:
            kind = row["interaction_type"]
            assert (row["timestamp_offset_hours"] != "") == (kind == "lms_login")
            assert (row["duration_minutes"] == "") == (kind in _GRADED)

    def test_given_zero_is_a_value(self, tmp_path):
        record = InteractionRecord(
            "student", 1, _COURSE, "forum_read",
            timestamp_offset_hours=0.0, duration_minutes=0.0,
        )
        row, = _rows(Path(DataExporter(str(tmp_path)).export_interactions([record])))
        assert (row["timestamp_offset_hours"], row["duration_minutes"]) == ("0.0", "0.0")

    def test_click_without_a_time_is_dated_on_the_first_day_of_its_week(self, tmp_path):
        record = InteractionRecord("student", 4, _COURSE, "forum_read")
        row, = _export_records(tmp_path, [record])["studentVle"]
        assert (row["date"], row["sum_click"]) == ("21", "1")
