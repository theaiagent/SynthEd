"""Reference rows for the proposed multi-semester export (#145).

Exercise each presentation independently through the existing single-term
API. These rows are the input to the union checks in the design, once the
new API exists. The pipeline must still reject a combined export.
"""

from __future__ import annotations

import csv
from copy import deepcopy
from pathlib import Path

import pytest

from synthed.agents.persona import StudentPersona
from synthed.data_output.oulad_exporter import OuladExporter
from synthed.pipeline import SynthEdPipeline
from synthed.pipeline_config import PipelineConfig
from synthed.simulation.environment import Course, ODLEnvironment
from synthed.simulation.grading import GradingConfig
from synthed.simulation.state import CourseOutcome, InteractionRecord, SimulationState


def _read(path):
    with open(path, encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def _presentation(students, name, enrollments):
    environment = ODLEnvironment(
        semester_name=name, total_weeks=2,
        courses=[
            Course(key, key, midterm_week=0, final_week=2, assignment_weeks=[], num_assignments=0)
            for key in ("A", "B")
        ],
    )
    states, records = {}, []
    for number, course, result, quality in enrollments:
        student = students[number]
        withdrawn = result == "Withdrawn"
        states[student.id] = SimulationState(
            student.id, courses_enrolled=(course,), has_dropped_out=withdrawn,
            dropout_week=1 if withdrawn else None,
            course_outcomes={course: CourseOutcome(outcome=result, grade=quality)},
        )
        records.append(InteractionRecord(
            student.id, 1 if withdrawn else 2, course, "lms_login", timestamp_offset_hours=167,
        ))
        if not withdrawn:
            records.append(InteractionRecord(student.id, 2, course, "exam", quality_score=quality))
    return [students[number] for number, *_ in enrollments], records, states, environment


def test_two_independent_presentations_preserve_each_course_and_score(tmp_path):
    students = {i: StudentPersona(display_id=f"S-{i:04d}", enrolled_courses=1) for i in (1, 2, 3)}
    first = _presentation(students, "Fall 2026", [
        (1, "A", "Fail", 0.20), (2, "A", "Withdrawn", None), (3, "A", "Pass", 0.70),
    ])
    second = _presentation(students, "Spring 2027", [
        (1, "A", "Pass", 0.80), (3, "B", "Pass", 0.75),
    ])
    outcomes, scores, visits, exits = {}, {}, {}, {}
    for code, inputs in (("2026J", first), ("2027B", second)):
        original = deepcopy(inputs)
        grading = GradingConfig(grade_floor=0)
        paths = OuladExporter(str(tmp_path / code), grading_config=grading).export_all(*inputs)
        repeat = OuladExporter(str(tmp_path / code / "repeat"), grading_config=grading).export_all(*inputs)
        assert inputs == original
        assert all(Path(repeat[k]).read_bytes() == Path(v).read_bytes() for k, v in paths.items())
        rows = {name: _read(path) for name, path in paths.items()}
        entrants = 3 if code == "2026J" else 2
        assert {name: len(entries) for name, entries in rows.items()} == {
            "courses": 2, "assessments": 2, "vle": 10, "studentInfo": entrants,
            "studentRegistration": entrants, "studentAssessment": 2, "studentVle": entrants,
        }
        for table, entries in rows.items():
            if table != "studentAssessment":
                assert {r["code_presentation"] for r in entries} == {code}
        assert [(r["code_module"], r["module_presentation_length"]) for r in rows["courses"]] == [
            ("A", "14"), ("B", "14"),
        ]
        exams = {r["id_assessment"]: r["code_module"] for r in rows["assessments"]}
        assert exams == {"1": "A", "2": "B"}
        sites = {r["id_site"]: (r["code_module"], r["activity_type"]) for r in rows["vle"]}
        assert len(sites) == 10
        for row in rows["studentInfo"]:
            outcomes[code, row["id_student"], row["code_module"]] = row["final_result"]
        for row in rows["studentRegistration"]:
            exits[code, row["id_student"], row["code_module"]] = row["date_unregistration"]
        for row in rows["studentAssessment"]:
            course = exams[row["id_assessment"]]
            scores[code, row["id_student"], course] = int(row["score"])
            assert row["date_submitted"] == "7"
        for row in rows["studentVle"]:
            assert sites[row["id_site"]] == (row["code_module"], "homepage")
            visits[code, row["id_student"], row["code_module"]] = int(row["date"])
            assert row["sum_click"] == "1"

    assert outcomes == {
        ("2026J", "1", "A"): "Fail", ("2026J", "2", "A"): "Withdrawn",
        ("2026J", "3", "A"): "Pass", ("2027B", "1", "A"): "Pass", ("2027B", "3", "B"): "Pass",
    }
    assert scores == {
        ("2026J", "1", "A"): 20, ("2026J", "3", "A"): 70,
        ("2027B", "1", "A"): 80, ("2027B", "3", "B"): 75,
    }
    assert visits == {key: 6 if key[1] == "2" else 13 for key in outcomes}
    assert exits == {key: "7" if key[1] == "2" else "" for key in outcomes}


def test_combined_export_stays_blocked_before_writing(tmp_path):
    (tmp_path / "keep").write_bytes(b"prior export")
    config = PipelineConfig(
        output_dir=str(tmp_path), export_oulad=True, model_enrollment=True, n_semesters=2,
    )
    with pytest.raises(ValueError, match="n_semesters=1"):
        SynthEdPipeline(config).run(n_students=3)
    assert list(tmp_path.iterdir()) == [tmp_path / "keep"]
    assert (tmp_path / "keep").read_bytes() == b"prior export"
