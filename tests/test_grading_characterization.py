"""Grades and outcomes pinned across the grading configurations and run shapes."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field

import pytest

from synthed.agents.factory import StudentFactory
from synthed.agents.persona import PersonaConfig
from synthed.benchmarks.profiles import PROFILES
from synthed.simulation.engine import SimulationEngine
from synthed.simulation.environment import ODLEnvironment
from synthed.simulation.grading import GradingConfig
from synthed.simulation.institutional import InstitutionalConfig
from synthed.simulation.semester import MultiSemesterRunner
from synthed.simulation.state import SimulationState

# The smallest cohort tried in which every seed yields all four labels in the
# default scenario and no other scenario repeats the default results.
_N_STUDENTS = 20
_SHORT_RUN_WEEKS = 7
_LABELS = ("Distinction", "Pass", "Fail", "Withdrawn", None)
_SUM_TOLERANCE = 1e-12
_BENCHMARK = PROFILES["default"]


@dataclass(frozen=True)
class _Scenario:
    """One run setup; the defaults are those of a default pipeline run."""

    grading: GradingConfig = field(default_factory=GradingConfig)
    persona: PersonaConfig = field(default_factory=PersonaConfig)
    institution: InstitutionalConfig = field(default_factory=InstitutionalConfig)
    environment: ODLEnvironment = field(default_factory=ODLEnvironment)
    weeks: int | None = None
    n_semesters: int = 1


_SCENARIOS = {
    "default": _Scenario(),
    "benchmark": _Scenario(
        grading=_BENCHMARK.grading_config, persona=_BENCHMARK.persona_config,
        institution=_BENCHMARK.institutional_config, environment=_BENCHMARK.environment,
    ),
    "relative": _Scenario(grading=GradingConfig(grading_method="relative")),
    "dual_hurdle": _Scenario(grading=GradingConfig(
        dual_hurdle=True, component_pass_thresholds={"midterm": 0.55, "final": 0.75},
    )),
    "exam_eligibility": _Scenario(grading=GradingConfig(exam_eligibility_threshold=0.60)),
    "exam_only": _Scenario(grading=GradingConfig(assessment_mode="exam_only")),
    "continuous": _Scenario(grading=GradingConfig(assessment_mode="continuous")),
    "redistribute": _Scenario(grading=GradingConfig(missing_policy="redistribute")),
    "seven_weeks": _Scenario(weeks=_SHORT_RUN_WEEKS),
    "two_semesters": _Scenario(n_semesters=2),
}

# (scenario, seed, label counts in _LABELS order, graded students, sum of grades).
# Recorded values, not derived ones: a difference means that grading changed.
# No final falls inside the seven-week run, so nobody has a grade there.
_EXPECTED = [
    ("default", 42, (2, 5, 7, 6, 0), 9, 3.9116856518152257),
    ("default", 7, (1, 3, 4, 12, 0), 5, 2.21480735739913),
    ("default", 123, (1, 4, 8, 7, 0), 7, 3.0563013349793318),
    ("benchmark", 42, (2, 8, 3, 7, 0), 11, 5.042791586099567),
    ("benchmark", 7, (1, 4, 2, 13, 0), 6, 2.710642487943808),
    ("benchmark", 123, (0, 9, 3, 8, 0), 10, 4.317209548037684),
    ("relative", 42, (0, 0, 14, 6, 0), 9, 3.9116856518152257),
    ("relative", 7, (0, 0, 8, 12, 0), 5, 2.21480735739913),
    ("relative", 123, (0, 1, 12, 7, 0), 7, 3.0563013349793318),
    ("dual_hurdle", 42, (2, 1, 11, 6, 0), 9, 3.9116856518152257),
    ("dual_hurdle", 7, (1, 1, 6, 12, 0), 5, 2.21480735739913),
    ("dual_hurdle", 123, (1, 0, 12, 7, 0), 7, 3.0563013349793318),
    ("exam_eligibility", 42, (2, 5, 7, 6, 0), 7, 3.345899368446242),
    ("exam_eligibility", 7, (1, 2, 5, 12, 0), 3, 1.5067797681948678),
    ("exam_eligibility", 123, (1, 4, 8, 7, 0), 6, 2.720072816771906),
    ("exam_only", 42, (5, 4, 5, 6, 0), 9, 4.388262147626757),
    ("exam_only", 7, (2, 3, 3, 12, 0), 5, 2.4969804292479543),
    ("exam_only", 123, (2, 4, 7, 7, 0), 7, 3.4273044787099796),
    ("continuous", 42, (0, 8, 6, 6, 0), 14, 4.8960683752383565),
    ("continuous", 7, (0, 4, 4, 12, 0), 8, 2.7585637228965245),
    ("continuous", 123, (0, 8, 5, 7, 0), 13, 4.426807636741697),
    ("redistribute", 42, (2, 5, 7, 6, 0), 9, 3.9798159062305842),
    ("redistribute", 7, (2, 3, 3, 12, 0), 5, 2.3924752846500468),
    ("redistribute", 123, (1, 5, 7, 7, 0), 7, 3.218491686208768),
    ("seven_weeks", 42, (0, 0, 19, 1, 0), 0, 0),
    ("seven_weeks", 7, (0, 0, 17, 3, 0), 0, 0),
    ("seven_weeks", 123, (0, 0, 18, 2, 0), 0, 0),
    ("two_semesters", 42, (0, 3, 5, 12, 0), 3, 1.3989038486226644),
    ("two_semesters", 7, (0, 2, 2, 16, 0), 2, 0.8513512934538598),
    ("two_semesters", 123, (1, 5, 3, 11, 0), 6, 2.515599745322357),
]


def _final_states(scenario: _Scenario, seed: int) -> list[SimulationState]:
    students = StudentFactory(config=scenario.persona, seed=seed).generate_population(
        n=_N_STUDENTS,
    )
    engine = SimulationEngine(
        scenario.environment, seed=seed,
        unavoidable_withdrawal_rate=scenario.persona.unavoidable_withdrawal_rate,
        institutional_config=scenario.institution, grading_config=scenario.grading,
    )
    if scenario.n_semesters > 1:
        result = MultiSemesterRunner(engine, scenario.n_semesters).run(students)
        return list(result.final_states.values())
    _, states, _ = engine.run(students, weeks=scenario.weeks)
    return list(states.values())


@pytest.mark.parametrize("name,seed,label_counts,n_graded,grade_sum", _EXPECTED)
def test_outcomes_and_grades_are_unchanged(name, seed, label_counts, n_graded, grade_sum):
    states = _final_states(_SCENARIOS[name], seed)

    outcomes = Counter(state.outcome for state in states)
    grades = [s.semester_grade for s in states if s.semester_grade is not None]
    assert outcomes == Counter(dict(zip(_LABELS, label_counts, strict=True)))
    assert len(grades) == n_graded
    assert sum(grades) == pytest.approx(grade_sum, abs=_SUM_TOLERANCE)
