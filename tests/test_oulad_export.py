"""Tests for OULAD-compatible export."""

import csv
from dataclasses import replace
from pathlib import Path

import pytest

from synthed.agents.factory import StudentFactory
from synthed.pipeline import SynthEdPipeline
from synthed.pipeline_config import PipelineConfig
from synthed.simulation.engine import SimulationEngine
from synthed.simulation.environment import ODLEnvironment
from synthed.data_output.oulad_exporter import OuladExporter
from synthed.data_output.oulad_mappings import (
    semester_to_presentation, age_to_band, gender_to_oulad,
    education_to_oulad, map_final_result, map_activity_type,
    click_heuristic, student_id_to_int,
    COURSES_COLUMNS, ASSESSMENTS_COLUMNS,
    STUDENT_INFO_COLUMNS, STUDENT_VLE_COLUMNS,
)


# ─────────────────────────────────────────────
# Mapping function tests
# ─────────────────────────────────────────────

class TestSemesterToPresentation:
    def test_fall_to_j(self):
        assert semester_to_presentation("Fall 2026") == "2026J"

    def test_spring_to_b(self):
        assert semester_to_presentation("Spring 2026") == "2026B"

    def test_summer_to_b(self):
        assert semester_to_presentation("Summer 2026") == "2026B"


class TestAgeToBand:
    def test_young(self):
        assert age_to_band(20) == "0-35"

    def test_middle(self):
        assert age_to_band(40) == "35-55"

    def test_older(self):
        assert age_to_band(60) == "55<="

    def test_boundary_35(self):
        assert age_to_band(34) == "0-35"
        assert age_to_band(35) == "35-55"


class TestGenderMapping:
    def test_male(self):
        assert gender_to_oulad("male") == "M"

    def test_female(self):
        assert gender_to_oulad("female") == "F"


class TestEducationMapping:
    def test_all_levels(self):
        """The labels carry the model's order of the levels, not an equivalence.

        The persona factory orders high_school < associate < bachelor, so the
        exported labels must rise in the same order and stay distinct.
        """
        assert education_to_oulad("high_school") == "Lower Than A Level"
        assert education_to_oulad("associate") == "A Level or Equivalent"
        assert education_to_oulad("bachelor") == "HE Qualification"


class TestFinalResult:
    @pytest.mark.parametrize("outcome", ["Withdrawn", "Pass", "Fail", "Distinction"])
    def test_assigned_outcome_is_returned_unchanged(self, outcome):
        assert map_final_result(outcome) == outcome

    @pytest.mark.parametrize("outcome", [
        None, "", "pass", "PASS", " Pass", "Unknown", 1, True, ["Pass"],
    ])
    def test_anything_else_is_rejected(self, outcome):
        with pytest.raises(ValueError, match="Invalid OULAD outcome") as raised:
            map_final_result(outcome)
        assert repr(outcome) in str(raised.value)


class TestActivityTypeMapping:
    def test_graded_returns_none(self):
        assert map_activity_type("assignment_submit") is None
        assert map_activity_type("exam") is None

    def test_login(self):
        assert map_activity_type("lms_login") == "homepage"

    def test_forum(self):
        assert map_activity_type("forum_read") == "forumng"
        assert map_activity_type("forum_post") == "forumng"


class TestClickHeuristic:
    def test_login_is_one(self):
        assert click_heuristic("lms_login", 0, {}) == 1

    def test_forum_post_scales(self):
        assert click_heuristic("forum_post", 0, {"post_length": 100}) == 5

    def test_minimum_one(self):
        assert click_heuristic("forum_read", 0, {}) >= 1


class TestStudentIdToInt:
    def test_standard_format(self):
        assert student_id_to_int("S-0001") == 1
        assert student_id_to_int("S-0042") == 42

    def test_invalid_returns_zero(self):
        assert student_id_to_int("") == 0


# ─────────────────────────────────────────────
# Integration tests
# ─────────────────────────────────────────────

class TestOuladExportIntegration:
    """Full pipeline OULAD export tests."""

    @pytest.fixture
    def oulad_output(self, tmp_path):
        """Run a small pipeline and export OULAD tables."""
        env = ODLEnvironment()
        factory = StudentFactory(seed=42)
        students = factory.generate_population(n=15)
        engine = SimulationEngine(environment=env, seed=42)
        records, states, network = engine.run(students)

        exporter = OuladExporter(str(tmp_path), seed=42)
        paths = exporter.export_all(students, records, states, env)
        return tmp_path / "oulad", paths, students, states, env

    def test_produces_7_files(self, oulad_output):
        oulad_dir, paths, _, _, _ = oulad_output
        assert len(paths) == 7
        for name in ["courses", "assessments", "vle", "studentInfo",
                      "studentRegistration", "studentAssessment", "studentVle"]:
            assert name in paths
            assert Path(paths[name]).exists()

    def test_courses_header(self, oulad_output):
        oulad_dir, _, _, _, _ = oulad_output
        with open(oulad_dir / "courses.csv", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            assert tuple(reader.fieldnames) == COURSES_COLUMNS

    def test_assessments_header(self, oulad_output):
        oulad_dir, _, _, _, _ = oulad_output
        with open(oulad_dir / "assessments.csv", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            assert tuple(reader.fieldnames) == ASSESSMENTS_COLUMNS

    def test_student_info_header(self, oulad_output):
        oulad_dir, _, _, _, _ = oulad_output
        with open(oulad_dir / "studentInfo.csv", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            assert tuple(reader.fieldnames) == STUDENT_INFO_COLUMNS

    def test_student_vle_header(self, oulad_output):
        oulad_dir, _, _, _, _ = oulad_output
        with open(oulad_dir / "studentVle.csv", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            assert tuple(reader.fieldnames) == STUDENT_VLE_COLUMNS

    def test_student_info_row_count(self, oulad_output):
        """Both student tables have one row per recorded enrollment."""
        oulad_dir, _, students, states, _ = oulad_output
        expected = [
            (course_id, str(student_id_to_int(s.display_id)))
            for s in students for course_id in states[s.id].courses_enrolled
        ]
        assert len(expected) == sum(len(s.courses_enrolled) for s in states.values())
        assert len(expected) > 0
        for table in ("studentInfo.csv", "studentRegistration.csv"):
            with open(oulad_dir / table, encoding="utf-8") as f:
                rows = list(csv.DictReader(f))
            assert [(r["code_module"], r["id_student"]) for r in rows] == expected

    def test_final_result_vocabulary(self, oulad_output):
        oulad_dir, _, students, states, _ = oulad_output
        with open(oulad_dir / "studentInfo.csv", encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
        valid = {"Pass", "Fail", "Withdrawn", "Distinction"}
        outcomes = {
            (str(student_id_to_int(s.display_id)), course_id): result.outcome
            for s in students for course_id, result in states[s.id].course_outcomes.items()
        }
        assert len(outcomes) == len(rows)
        assert len(rows) > 0
        for row in rows:
            assert row["final_result"] in valid
            assert row["final_result"] == outcomes[row["id_student"], row["code_module"]]

    def test_score_range(self, oulad_output):
        oulad_dir, _, _, _, _ = oulad_output
        with open(oulad_dir / "studentAssessment.csv", encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
        for row in rows:
            score = int(row["score"])
            assert 0 <= score <= 100

    def test_disability_column_values(self, oulad_output):
        oulad_dir, _, _, _, _ = oulad_output
        with open(oulad_dir / "studentInfo.csv", encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
        for row in rows:
            assert row["disability"] in ("Y", "N")

    def test_gender_values(self, oulad_output):
        oulad_dir, _, _, _, _ = oulad_output
        with open(oulad_dir / "studentInfo.csv", encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
        for row in rows:
            assert row["gender"] in ("M", "F")

    def test_deterministic_output(self, tmp_path):
        """Same seed produces identical output."""
        env = ODLEnvironment()
        factory = StudentFactory(seed=42)
        students = factory.generate_population(n=10)
        engine = SimulationEngine(environment=env, seed=42)
        records, states, _ = engine.run(students)

        dir1 = tmp_path / "run1"
        dir2 = tmp_path / "run2"
        OuladExporter(str(dir1), seed=42).export_all(students, records, states, env)
        OuladExporter(str(dir2), seed=42).export_all(students, records, states, env)

        for fname in ["courses.csv", "assessments.csv", "studentAssessment.csv"]:
            content1 = (dir1 / "oulad" / fname).read_text()
            content2 = (dir2 / "oulad" / fname).read_text()
            assert content1 == content2, f"{fname} differs between runs"


class TestCourseWithoutMidterm:
    """``midterm_week=0`` means the course has no midterm."""

    @staticmethod
    def _catalog(tmp_path, environment):
        return OuladExporter(str(tmp_path))._build_assessment_catalog(environment, "2026J")

    @staticmethod
    def _environment(**first_course):
        environment = ODLEnvironment(semester_name="Fall 2026")
        environment.courses[0] = replace(environment.courses[0], **first_course)
        return environment

    def test_no_midterm_row_and_no_negative_date(self, tmp_path):
        environment = self._environment(midterm_week=0)
        course = environment.courses[0]
        rows = [row for row in self._catalog(tmp_path, environment) if row["code_module"] == course.id]
        assert [row["assessment_type"] for row in rows] == ["TMA"] * len(course.assignment_weeks) + ["Exam"]
        assert all(row["date"] == "" or row["date"] >= 0 for row in rows)

    def test_ids_stay_unique_and_consecutive(self, tmp_path):
        catalog = self._catalog(tmp_path, self._environment(midterm_week=0))
        assert [row["id_assessment"] for row in catalog] == list(range(1, len(catalog) + 1))

    def test_default_catalogue_is_unchanged(self, tmp_path):
        """The default courses keep their midterm row: day 42 opens week 7."""
        catalog = self._catalog(tmp_path, ODLEnvironment(semester_name="Fall 2026"))
        midterms = [
            (row["code_module"], row["id_assessment"], row["date"], row["weight"])
            for row in catalog if row["_type"] == "exam" and row["assessment_type"] == "TMA"
        ]
        assert midterms == [
            ("CS101", 5, 42, 0), ("MATH201", 12, 42, 0), ("EDU301", 17, 42, 0), ("PSY202", 23, 42, 0),
        ]
        assert len(catalog) == 24

    @pytest.mark.parametrize("seed", [42, 7, 123])
    def test_exported_file_has_no_row_before_the_start(self, tmp_path, seed):
        environment = self._environment(midterm_week=0)
        SynthEdPipeline(config=PipelineConfig(
            environment=environment, output_dir=str(tmp_path), export_oulad=True, seed=seed,
        )).run(n_students=40)
        with open(tmp_path / "oulad" / "assessments.csv", encoding="utf-8") as handle:
            rows = list(csv.DictReader(handle))
        assert not [row for row in rows if row["date"].startswith("-")]
        assert [int(row["id_assessment"]) for row in rows] == list(range(1, len(rows) + 1))
        first = [row for row in rows if row["code_module"] == environment.courses[0].id]
        assert len(first) == len(environment.courses[0].assignment_weeks) + 1


class TestSemesterNameThatCannotBeRead:
    @pytest.mark.parametrize("name", [
        "2026 Fall", "Fall", "", "Fall 26", "Autumn 2026", "Fall 2026 B", "Fall-2026", "Fall 20x6",
    ])
    def test_name_is_rejected_instead_of_mapped(self, name):
        with pytest.raises(ValueError, match="semester_name"):
            semester_to_presentation(name)

    @pytest.mark.parametrize("name", ["x" * 5000, None, 2026, b"Fall 2026"])
    def test_message_does_not_repeat_a_long_or_foreign_value(self, name):
        with pytest.raises(ValueError, match="semester_name") as error:
            semester_to_presentation(name)
        assert len(str(error.value)) < 250

    @pytest.mark.parametrize("name,code", [
        ("fall 2026", "2026J"), ("SPRING 2027", "2027B"), ("Summer  2026", "2026B"),
    ])
    def test_case_and_spacing_do_not_matter(self, name, code):
        assert semester_to_presentation(name) == code

    def test_configuration_with_oulad_export_is_rejected_at_once(self):
        with pytest.raises(ValueError, match="semester_name"):
            PipelineConfig(environment=ODLEnvironment(semester_name="2026 Fall"), export_oulad=True)
        assert PipelineConfig(environment=ODLEnvironment(semester_name="2026 Fall")).export_oulad is False

    def test_direct_export_writes_nothing(self, tmp_path):
        environment = ODLEnvironment(semester_name="2026 Fall")
        students = StudentFactory(seed=42).generate_population(n=10)
        records, states, _ = SimulationEngine(environment=environment, seed=42).run(students)
        exporter = OuladExporter(str(tmp_path))
        with pytest.raises(ValueError, match="semester_name"):
            exporter.validate(students, records, states, environment)
        with pytest.raises(ValueError, match="semester_name"):
            exporter.export_all(students, records, states, environment)
        assert list(tmp_path.iterdir()) == []
