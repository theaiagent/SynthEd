"""Engine integration tests for GradingConfig."""
from __future__ import annotations

from unittest.mock import Mock

import numpy as np
import pytest

from synthed.agents.persona import StudentPersona
from synthed.simulation.course_grading import assign_course_outcomes
from synthed.simulation.engine import SimulationEngine
from synthed.simulation.state import CourseAssessmentRecord, SimulationState
from synthed.simulation.environment import Course, ODLEnvironment
from synthed.simulation.grading import GradingConfig
from synthed.simulation.institutional import InstitutionalConfig


class TestSimulationStateGrading:
    def test_grading_fields_start_empty(self):
        state = SimulationState(student_id="S001")
        assert state.final_scores_by_course == {}
        assert state.final_courses_expected is None
        assert state.course_records == {}
        assert state.course_outcomes == {}


class TestEngineGradingConfig:
    def test_engine_accepts_grading_config(self):
        cfg = GradingConfig(grade_floor=0.5)
        engine = SimulationEngine(ODLEnvironment(), grading_config=cfg)
        assert engine.grading_config is cfg

    def test_engine_default_grading_config(self):
        engine = SimulationEngine(ODLEnvironment())
        assert engine.grading_config == GradingConfig()

    def test_summary_reports_no_grading_scale(self):
        """The scale was a label that no simulated grade followed (#186)."""
        from synthed.agents.factory import StudentFactory

        engine = SimulationEngine(ODLEnvironment(), seed=42)
        students = StudentFactory(seed=42).generate_population(n=10)
        _, states, _ = engine.run(students)
        assert "grading_scale" not in engine.summary_statistics(states)

    def test_inst_config_affects_quality(self):
        from synthed.agents.factory import StudentFactory
        from synthed.agents.persona import PersonaConfig

        high = InstitutionalConfig(instructional_design_quality=0.90)
        low = InstitutionalConfig(instructional_design_quality=0.10)
        factory = StudentFactory(PersonaConfig(), seed=42)
        students = factory.generate_population(n=200)

        engine_h = SimulationEngine(ODLEnvironment(), seed=42, institutional_config=high)
        engine_l = SimulationEngine(ODLEnvironment(), seed=42, institutional_config=low)
        _, states_h, _ = engine_h.run(students)
        _, states_l, _ = engine_l.run(students)

        gpas_h = [s.cumulative_gpa for s in states_h.values() if s.gpa_count > 0]
        gpas_l = [s.cumulative_gpa for s in states_l.values() if s.gpa_count > 0]
        assert np.mean(gpas_h) > np.mean(gpas_l)


class TestEngineOutcomes:
    def test_every_enrollment_of_a_completed_run_has_an_outcome(self):
        from synthed.agents.factory import StudentFactory
        from synthed.agents.persona import PersonaConfig
        factory = StudentFactory(PersonaConfig(), seed=42)
        students = factory.generate_population(n=50)
        engine = SimulationEngine(ODLEnvironment(), seed=42)
        _, states, _ = engine.run(students)
        for state in states.values():
            assert state.course_outcomes.keys() == set(state.courses_enrolled)
            for course_id, result in state.course_outcomes.items():
                if state.has_dropped_out:
                    assert result.outcome == "Withdrawn"
                else:
                    assert result.outcome in ("Distinction", "Pass", "Fail")
                    assert (result.grade is None) == (course_id not in state.final_scores_by_course)

    @pytest.mark.parametrize("late_penalty", [0.10, 0.25])
    def test_late_submission_penalized(self, late_penalty):
        """A late submission scores exactly ``late_penalty`` below the same draws on time."""
        on_time = _submitted_assignment_score(late_penalty, late=False)
        late = _submitted_assignment_score(late_penalty, late=True)
        late_without_penalty = _submitted_assignment_score(0.0, late=True)

        # Away from 0 and 1, so neither the quality clip nor the penalty floor applies.
        assert late_penalty < on_time < 1.0
        assert late_without_penalty == on_time
        assert on_time - late == pytest.approx(late_penalty, abs=1e-12)


def _submitted_assignment_score(late_penalty: float, *, late: bool) -> float:
    """Unrounded score of one assignment submitted with fixed random draws."""
    env = ODLEnvironment()
    course = env.courses[0]
    engine = SimulationEngine(env, grading_config=GradingConfig(late_penalty=late_penalty))
    student = StudentPersona(time_management=0.5)
    state = SimulationState(student.id)
    state.course_records[course.id] = CourseAssessmentRecord()
    rng = Mock()
    # First draw: submitted. Second draw: late when above time_management.
    rng.random.side_effect = [0.0, 1.0 if late else 0.0]
    rng.normal.return_value = 0.5
    engine.rng = rng

    [record] = engine._sim_assignment(student, state, course, 0.8, course.assignment_weeks[0])

    assert record.metadata["is_late"] is late
    [score] = state.course_records[course.id].assignment_scores
    assert record.quality_score == round(score, 2)
    return score


def _make_students(n: int, seed: int = 42):
    from synthed.agents.factory import StudentFactory
    from synthed.agents.persona import PersonaConfig

    factory = StudentFactory(PersonaConfig(), seed=seed)
    return factory.generate_population(n=n)


class TestRelativeGrading:
    def test_relative_grading_produces_outcomes(self):
        """50 students with relative grading: all outcomes valid."""
        students = _make_students(50)
        cfg = GradingConfig(grading_method="relative")
        engine = SimulationEngine(ODLEnvironment(), seed=42, grading_config=cfg)
        _, states, _ = engine.run(students)
        valid = {"Distinction", "Pass", "Fail", "Withdrawn"}
        for state in states.values():
            assert {r.outcome for r in state.course_outcomes.values()} <= valid

    def test_relative_changes_outcome_distribution(self):
        """Same seed, absolute vs relative produce different outcome counts.

        n=50 with fixed seed=42 is sufficient for stable divergence between
        absolute and relative grading. If thresholds change, increase n or
        add tolerance.
        """
        students_abs = _make_students(50, seed=42)
        students_rel = _make_students(50, seed=42)

        engine_abs = SimulationEngine(ODLEnvironment(), seed=42)
        _, states_abs, _ = engine_abs.run(students_abs)

        cfg_rel = GradingConfig(grading_method="relative")
        engine_rel = SimulationEngine(ODLEnvironment(), seed=42, grading_config=cfg_rel)
        _, states_rel, _ = engine_rel.run(students_rel)

        def count_outcomes(states):
            counts = {"Distinction": 0, "Pass": 0, "Fail": 0, "Withdrawn": 0}
            for s in states.values():
                for result in s.course_outcomes.values():
                    counts[result.outcome] += 1
            return counts

        abs_counts = count_outcomes(states_abs)
        rel_counts = count_outcomes(states_rel)
        # Withdrawn count should be same (dropout is pre-grading, same seed)
        assert abs_counts["Withdrawn"] == rel_counts["Withdrawn"]
        # At least one non-Withdrawn category differs
        non_w = ["Distinction", "Pass", "Fail"]
        assert any(abs_counts[k] != rel_counts[k] for k in non_w), (
            f"Expected different distributions: abs={abs_counts}, rel={rel_counts}"
        )

    def test_relative_preserves_ranking(self):
        """Within a course, a higher raw grade never has a worse outcome."""
        students = _make_students(50)
        cfg = GradingConfig(grading_method="relative")
        _, states, _ = SimulationEngine(
            ODLEnvironment(), seed=42, grading_config=cfg,
        ).run(students)

        rank = {"Fail": 0, "Pass": 1, "Distinction": 2}
        by_course: dict[str, list[tuple[float, int]]] = {}
        for state in states.values():
            for course_id, result in state.course_outcomes.items():
                if result.grade is not None:
                    by_course.setdefault(course_id, []).append((result.grade, rank[result.outcome]))
        assert by_course
        for graded in by_course.values():
            ranks = [outcome for _, outcome in sorted(graded)]
            assert ranks == sorted(ranks)

    def test_relative_all_withdrawn(self):
        """All dropped out -> all Withdrawn, no crash."""
        cfg = GradingConfig(grading_method="relative")

        states = {}
        for i in range(5):
            sid = f"S{i:03d}"
            state = SimulationState(student_id=sid)
            state.has_dropped_out = True
            state.dropout_week = 2
            state.course_records = {"A": CourseAssessmentRecord()}
            states[sid] = state

        assign_course_outcomes(states, cfg)
        for state in states.values():
            assert state.course_outcomes["A"].outcome == "Withdrawn"

    def test_relative_determinism(self):
        """Two identical runs produce identical outcomes (compared by position)."""
        students = _make_students(50, seed=42)

        cfg1 = GradingConfig(grading_method="relative")
        engine_1 = SimulationEngine(ODLEnvironment(), seed=42, grading_config=cfg1)
        _, states_1, _ = engine_1.run(students)

        cfg2 = GradingConfig(grading_method="relative")
        engine_2 = SimulationEngine(ODLEnvironment(), seed=42, grading_config=cfg2)
        _, states_2, _ = engine_2.run(students)

        sids_1 = list(states_1.keys())
        sids_2 = list(states_2.keys())
        assert sids_1 == sids_2
        for sid in sids_1:
            assert states_1[sid].course_outcomes == states_2[sid].course_outcomes


class TestFinalOnlyRuns:
    @pytest.mark.parametrize("method", ["absolute", "relative"])
    @pytest.mark.parametrize("seed", [42, 7, 123])
    def test_missing_policy_does_not_affect_final_only_outcomes(self, seed, method):
        """The course has no midterm work, so only the finals may decide."""
        course = Course(id="FINAL", name="Final only", has_forum=False,
                        assignment_weeks=[], midterm_week=0, final_week=1)
        students = _make_students(30, seed=seed)

        def graded(policy):
            cfg = GradingConfig(
                assessment_mode="exam_only", midterm_weight=0.0, final_weight=1.0,
                missing_policy=policy, grading_method=method,
            )
            engine = SimulationEngine(
                ODLEnvironment(courses=[course]), seed=seed, grading_config=cfg,
            )
            _, states, _ = engine.run(students, weeks=1)
            return {
                sid: (r.grade, r.outcome) for sid, s in states.items()
                for r in s.course_outcomes.values()
            }

        redistributed = graded("redistribute")
        assert redistributed == graded("zero")
        assert any(grade is not None for grade, _ in redistributed.values())
