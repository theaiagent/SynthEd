"""Course definitions the engine refuses to run: exam order and repeated ids."""

from __future__ import annotations

import pytest

from synthed.agents.persona import StudentPersona
from synthed.pipeline import SynthEdPipeline
from synthed.pipeline_config import PipelineConfig
from synthed.simulation.engine import SimulationEngine
from synthed.simulation.environment import Course, ODLEnvironment
from synthed.simulation.semester import MultiSemesterRunner

_TERM_WEEKS = 4


def _course(course_id: str, **settings) -> Course:
    defaults = {"midterm_week": 2, "final_week": _TERM_WEEKS, "assignment_weeks": []}
    return Course(id=course_id, name=course_id, **{**defaults, **settings})


def _engine(*courses: Course) -> SimulationEngine:
    return SimulationEngine(
        ODLEnvironment(total_weeks=_TERM_WEEKS, courses=list(courses)), seed=42,
    )


def _run(engine: SimulationEngine, enrolled: int = 1, **options):
    return engine.run([StudentPersona(id="s", enrolled_courses=enrolled)], **options)


class TestExamOrder:
    @pytest.mark.parametrize("midterm_week,final_week", [
        (4, 4), (3, 2), (1, 1), (9, 8),
    ])
    def test_midterm_that_does_not_precede_the_final_is_rejected(self, midterm_week, final_week):
        with pytest.raises(ValueError, match="midterm must come before the final") as raised:
            _engine(_course("BAD", midterm_week=midterm_week, final_week=final_week))

        message = str(raised.value)
        assert "'BAD'" in message
        assert f"midterm_week={midterm_week}" in message
        assert f"final_week={final_week}" in message

    def test_course_nobody_takes_is_checked_again_at_the_run(self):
        engine = _engine(_course("GOOD"), _course("BAD"))
        engine.env.courses[1].midterm_week = _TERM_WEEKS
        before = engine.rng.bit_generator.state

        with pytest.raises(ValueError, match="'BAD'"):
            _run(engine, enrolled=1)

        assert engine.rng.bit_generator.state == before

    @pytest.mark.parametrize("midterm_week,final_week", [
        (1, 2), (0, 4), (0, 1), (2, 0), (0, 0), (2, 9),
    ])
    def test_ordered_exams_and_absent_exams_are_accepted(self, midterm_week, final_week):
        _, states, _ = _run(_engine(
            _course("A", midterm_week=midterm_week, final_week=final_week),
        ))

        assert states["s"].courses_enrolled == ("A",)

    def test_reloaded_configuration_is_checked(self, tmp_path):
        environment = ODLEnvironment(total_weeks=_TERM_WEEKS, courses=[_course("BAD")])
        saved = PipelineConfig(environment=environment, output_dir=str(tmp_path / "out")).to_dict()
        saved["environment"]["courses"][0]["midterm_week"] = _TERM_WEEKS

        with pytest.raises(ValueError, match="midterm must come before the final"):
            SynthEdPipeline(config=PipelineConfig.from_dict(saved)).run(n_students=5)

        assert not (tmp_path / "out").exists()


class TestRepeatedCourseIds:
    def test_repeated_id_in_the_environment_is_rejected(self):
        with pytest.raises(ValueError, match="repeats course id 'A'"):
            _run(_engine(_course("A"), _course("B"), _course("A")))

    def test_repeated_id_without_a_final_is_rejected(self):
        with pytest.raises(ValueError, match="repeats course id 'A'"):
            _run(_engine(_course("A", final_week=0), _course("A", final_week=0)))

    def test_repeated_id_in_a_starting_course_list_is_rejected(self):
        engine = _engine(_course("A"), _course("B"))
        before = engine.rng.bit_generator.state

        with pytest.raises(ValueError, match="student 's' repeats course id 'A'"):
            _run(engine, initial_state_overrides={"s": {"courses_active": ["A", "B", "A"]}})

        assert engine.rng.bit_generator.state == before

    def test_multi_semester_run_is_checked(self):
        engine = _engine(_course("A"), _course("B"))
        engine.env.courses[1].id = "A"
        runner = MultiSemesterRunner(engine, n_semesters=2)

        with pytest.raises(ValueError, match="repeats course id 'A'"):
            runner.run([StudentPersona(id="s")])
