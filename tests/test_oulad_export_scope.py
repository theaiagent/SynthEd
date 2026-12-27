"""OULAD export scope: one term only, and no output when a request is rejected."""

from __future__ import annotations

import csv
from pathlib import Path

import pytest

from synthed.agents.factory import StudentFactory
from synthed.data_output.oulad_exporter import OuladExporter
from synthed.data_output.oulad_mappings import (
    ASSESSMENTS_COLUMNS, COURSES_COLUMNS, STUDENT_ASSESSMENT_COLUMNS,
    STUDENT_INFO_COLUMNS, STUDENT_REGISTRATION_COLUMNS, STUDENT_VLE_COLUMNS,
    VLE_COLUMNS,
)
from synthed.pipeline import SynthEdPipeline
from synthed.pipeline_config import PipelineConfig
from synthed.simulation.engine import SimulationEngine
from synthed.simulation.environment import ODLEnvironment
from synthed.simulation.semester import MultiSemesterRunner
from synthed.simulation.state import CourseOutcome, InteractionRecord, SimulationState

_TABLE_COLUMNS = {
    "courses": COURSES_COLUMNS,
    "assessments": ASSESSMENTS_COLUMNS,
    "vle": VLE_COLUMNS,
    "studentInfo": STUDENT_INFO_COLUMNS,
    "studentRegistration": STUDENT_REGISTRATION_COLUMNS,
    "studentAssessment": STUDENT_ASSESSMENT_COLUMNS,
    "studentVle": STUDENT_VLE_COLUMNS,
}
_SENTINEL_NAME = "keep.txt"
_SENTINEL_TEXT = "written before the rejected export"


def _record(week, metadata=None, student_id="student-a"):
    return InteractionRecord(
        student_id, week, "CS101", "assignment_submit",
        quality_score=0.8, metadata=metadata or {},
    )


def _tree(root: Path) -> dict[str, bytes | None]:
    """Every path under ``root`` with its content (``None`` for a directory)."""
    return {
        str(p.relative_to(root)): (p.read_bytes() if p.is_file() else None)
        for p in sorted(root.rglob("*"))
    }


def _read_rows(path: str) -> tuple[tuple[str, ...], list[dict[str, str]]]:
    with open(path, encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        rows = list(reader)
        return tuple(reader.fieldnames or ()), rows


class TestPipelineScope:
    def _pipeline(self, output: Path, **overrides) -> SynthEdPipeline:
        settings = {"output_dir": str(output), "n_semesters": 2, "export_oulad": True}
        settings.update(overrides)
        return SynthEdPipeline(config=PipelineConfig(**settings))

    def test_rejects_before_any_stage(self, tmp_path, monkeypatch):
        output = tmp_path / "absent"
        pipeline = self._pipeline(output)

        def unexpected_generation(*args, **kwargs):
            pytest.fail("population generation must not start")

        monkeypatch.setattr(pipeline.factory, "generate_population", unexpected_generation)
        with pytest.raises(ValueError, match="n_semesters=1 only"):
            pipeline.run(n_students=1)
        assert not output.exists()

    def test_rejection_names_the_tracking_work(self, tmp_path):
        pipeline = self._pipeline(tmp_path / "absent")
        with pytest.raises(ValueError, match="TRACK-04"):
            pipeline.run(n_students=1)

    def test_calibration_mode_does_not_skip_the_check(self, tmp_path, monkeypatch):
        output = tmp_path / "absent"
        pipeline = SynthEdPipeline(
            config=PipelineConfig(
                output_dir=str(output), n_semesters=2, export_oulad=True,
            ),
            _calibration_mode=True,
        )
        monkeypatch.setattr(
            pipeline.factory, "generate_population",
            lambda *a, **k: pytest.fail("population generation must not start"),
        )
        with pytest.raises(ValueError, match="n_semesters=1 only"):
            pipeline.run(n_students=1)
        assert not output.exists()

    def test_existing_output_is_left_untouched(self, tmp_path):
        output = tmp_path / "existing"
        output.mkdir()
        (output / _SENTINEL_NAME).write_text(_SENTINEL_TEXT, encoding="utf-8")
        before = _tree(output)

        with pytest.raises(ValueError, match="n_semesters=1 only"):
            self._pipeline(output).run(n_students=1)

        assert _tree(output) == before

    def test_multi_semester_without_oulad_still_runs(self, tmp_path):
        output = tmp_path / "standard"
        report = self._pipeline(output, export_oulad=False).run(n_students=20)

        assert report["exported_files"]
        assert "oulad" not in report["exported_files"]
        assert not (output / "oulad").exists()

    def test_single_semester_with_oulad_still_exports(self, tmp_path):
        output = tmp_path / "single"
        report = self._pipeline(output, n_semesters=1).run(n_students=20)

        assert set(report["exported_files"]["oulad"]) == set(_TABLE_COLUMNS)


class TestExporterScope:
    @pytest.mark.parametrize("week,metadata,field", [
        (3, {"semester": 2}, "semester"),
        (1, {"semester": "2"}, "semester"),
        (1, {"semester": "1"}, "semester"),
        (1, {"semester": True}, "semester"),
        (1, {"semester": None}, "semester"),
        (1, {"semester": 1.0}, "semester"),
        (17, {}, "week"),
        (15, {}, "week"),
        (0, {}, "week"),
        (True, {}, "week"),
        (3.0, {}, "week"),
    ])
    def test_rejects_record_before_mkdir(self, tmp_path, week, metadata, field):
        output = tmp_path / "absent"
        with pytest.raises(ValueError, match="OULAD single-term") as raised:
            OuladExporter(str(output)).export_all(
                [], [_record(week, metadata)], {}, ODLEnvironment(),
            )

        message = str(raised.value)
        assert "student-a" in message
        assert field in message
        assert repr(metadata["semester"] if field == "semester" else week) in message
        assert not output.exists()

    @pytest.mark.parametrize("dropout_week", [20, 15, 0, True, 3.0, "3"])
    def test_rejects_state_dropout_week_before_mkdir(self, tmp_path, dropout_week):
        output = tmp_path / "absent"
        state = SimulationState(student_id="student-b")
        state.has_dropped_out = True
        state.dropout_week = dropout_week

        with pytest.raises(ValueError, match="OULAD single-term") as raised:
            OuladExporter(str(output)).export_all(
                [], [], {"student-b": state}, ODLEnvironment(),
            )

        message = str(raised.value)
        assert "student-b" in message
        assert "dropout_week" in message
        assert repr(dropout_week) in message
        assert not output.exists()

    def test_one_late_record_rejects_the_whole_export(self, tmp_path):
        output = tmp_path / "absent"
        records = [_record(1), _record(14), _record(17, student_id="student-late")]

        with pytest.raises(ValueError, match="student-late"):
            OuladExporter(str(output)).export_all([], records, {}, ODLEnvironment())
        assert not output.exists()

    def test_existing_output_is_left_untouched(self, tmp_path):
        (tmp_path / "oulad").mkdir()
        (tmp_path / "oulad" / _SENTINEL_NAME).write_text(_SENTINEL_TEXT, encoding="utf-8")
        before = _tree(tmp_path)

        with pytest.raises(ValueError, match="OULAD single-term"):
            OuladExporter(str(tmp_path)).export_all(
                [], [_record(17)], {}, ODLEnvironment(),
            )

        assert _tree(tmp_path) == before

    def test_rejection_does_not_change_its_inputs(self, tmp_path):
        records = [_record(1, {"semester": 1}), _record(17, {"note": "late"})]
        snapshot = [(r.week, dict(r.metadata)) for r in records]

        with pytest.raises(ValueError, match="OULAD single-term"):
            OuladExporter(str(tmp_path / "absent")).export_all(
                [], records, {}, ODLEnvironment(),
            )

        assert [(r.week, r.metadata) for r in records] == snapshot

    def test_empty_input_writes_seven_headed_tables(self, tmp_path):
        paths = OuladExporter(str(tmp_path)).export_all([], [], {}, ODLEnvironment())

        assert set(paths) == set(_TABLE_COLUMNS)
        for name, columns in _TABLE_COLUMNS.items():
            header, _ = _read_rows(paths[name])
            assert header == columns

    @pytest.mark.parametrize("metadata", [{}, {"semester": 1}])
    def test_boundary_weeks_of_one_term_are_kept(self, tmp_path, metadata):
        env = ODLEnvironment()
        factory = StudentFactory(seed=42)
        student = factory.generate_population(n=1)[0]
        course_id = env.courses[0].id
        records = [
            InteractionRecord(student.id, week, course_id, "forum_read",
                              metadata=dict(metadata))
            for week in (1, env.total_weeks)
        ]
        state = SimulationState(
            student_id=student.id, courses_enrolled=(course_id,),
            course_outcomes={course_id: CourseOutcome(outcome="Withdrawn")},
        )
        state.has_dropped_out = True
        state.dropout_week = env.total_weeks

        paths = OuladExporter(str(tmp_path)).export_all(
            [student], records, {student.id: state}, env,
        )

        _, vle_rows = _read_rows(paths["studentVle"])
        assert len(vle_rows) == len(records)

    @pytest.mark.parametrize("seed", [42, 7, 123])
    def test_real_single_term_run_keeps_every_table(self, tmp_path, seed):
        env = ODLEnvironment()
        students = StudentFactory(seed=seed).generate_population(n=15)
        records, states, _ = SimulationEngine(environment=env, seed=seed).run(students)

        paths = OuladExporter(str(tmp_path), seed=seed).export_all(
            students, records, states, env,
        )

        assert set(paths) == set(_TABLE_COLUMNS)
        for name, columns in _TABLE_COLUMNS.items():
            header, _ = _read_rows(paths[name])
            assert header == columns
        _, info_rows = _read_rows(paths["studentInfo"])
        _, registration_rows = _read_rows(paths["studentRegistration"])
        assert len(info_rows) == len(registration_rows)
        assert len({row["id_student"] for row in info_rows}) == len(students)

    @pytest.mark.parametrize("seed", [42, 7, 123])
    @pytest.mark.parametrize("model_enrollment", [False, True])
    def test_real_two_semester_output_is_rejected(self, tmp_path, seed, model_enrollment):
        output = tmp_path / "absent"
        env = ODLEnvironment()
        students = StudentFactory(seed=seed).generate_population(n=15)
        engine = SimulationEngine(environment=env, seed=seed, model_enrollment=model_enrollment)
        result = MultiSemesterRunner(engine, n_semesters=2).run(students)
        assert any(r.week > env.total_weeks for r in result.all_records)

        message = "OULAD requires a single semester" if model_enrollment else "OULAD single-term"
        with pytest.raises(ValueError, match=message):
            OuladExporter(str(output), seed=seed).export_all(
                students, result.all_records, result.final_states, env,
            )
        assert not output.exists()
