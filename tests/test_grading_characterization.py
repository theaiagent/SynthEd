"""Grades and outcomes pinned across the grading configurations and run shapes."""

from __future__ import annotations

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
_OUTCOME_INITIALS = {"Distinction": "D", "Pass": "P", "Fail": "F", "Withdrawn": "W", None: "-"}
_GRADE_TOLERANCE = 1e-12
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

# (scenario, seed, each student's outcome initial, each student's raw semester
# grade), both in the order the run returns its states. Recorded values, not
# derived ones: a difference means that grading changed for that student.
# No final falls inside the seven-week run, so nobody has a grade there.
_EXPECTED = [
    ("default", 42, "PWWWFFFDPDFWFFWWPFPP", (
        0.4784467986066725, None, None, None,
        0.30817775758881993, None, None, 0.5431694203984387,
        0.5087706181756715, 0.5574202470907054, None, None,
        0.2576085257801638, None, None, None,
        0.4903725722738578, None, 0.3594504747430073, 0.4082692371578888,
    )),
    ("default", 7, "FFWWWPPPWWDWWWWFWWWF", (
        None, None, None, None,
        None, 0.5061847247753045, 0.3723179012526718, 0.4591773430349654,
        None, None, 0.5414177003845979, None,
        None, None, None, 0.3357096879515902,
        None, None, None, None,
    )),
    ("default", 123, "FWPDWPWFWPWFFPWFFWFF", (
        None, None, 0.48782557785955405, 0.5796047022143773,
        None, 0.43224133774522966, None, None,
        None, 0.45813586881119406, None, None,
        0.31847054595276614, 0.4437947841887849, None, None,
        0.3362285182074259, None, None, None,
    )),
    ("benchmark", 42, "PWFWWPPDPDPWFFWWPPWP", (
        0.4673171404719391, None, None, None,
        None, 0.4452389965245555, 0.43020184785878385, 0.5365414083645272,
        0.4616835262330298, 0.5353678101680222, 0.39271512296756655, None,
        None, 0.3397216953350193, None, None,
        0.4821206079220346, 0.5069281093141438, None, 0.44495532093994544,
    )),
    ("benchmark", 7, "FPWWWPWPWWDWWWWFWWWP", (
        0.3302822153138984, 0.4431410118797145, None, None,
        None, 0.48846045237586466, None, 0.4536153061405722,
        None, None, 0.5818985450750419, None,
        None, None, None, None,
        None, None, None, 0.41324495715871645,
    )),
    ("benchmark", 123, "PPWPWPWPWFWWWPWFPPPF", (
        0.42240827054691366, 0.40867179291581957, None, 0.499702179050663,
        None, 0.4269535351326215, None, 0.47143241706180705,
        None, None, None, None,
        None, 0.45832499231343965, None, None,
        0.4353393212819594, 0.457278286262494, 0.42197642146797887, 0.31512233200398665,
    )),
    ("relative", 42, "PWWWFFFPPDFWFFWWPFPP", (
        0.4784467986066725, None, None, None,
        0.30817775758881993, None, None, 0.5431694203984387,
        0.5087706181756715, 0.5574202470907054, None, None,
        0.2576085257801638, None, None, None,
        0.4903725722738578, None, 0.3594504747430073, 0.4082692371578888,
    )),
    ("relative", 7, "FFWWWPFPWWDWWWWFWWWF", (
        None, None, None, None,
        None, 0.5061847247753045, 0.3723179012526718, 0.4591773430349654,
        None, None, 0.5414177003845979, None,
        None, None, None, 0.3357096879515902,
        None, None, None, None,
    )),
    ("relative", 123, "FWPDWPWFWPWFFPWFFWFF", (
        None, None, 0.48782557785955405, 0.5796047022143773,
        None, 0.43224133774522966, None, None,
        None, 0.45813586881119406, None, None,
        0.31847054595276614, 0.4437947841887849, None, None,
        0.3362285182074259, None, None, None,
    )),
    ("dual_hurdle", 42, "FWWWFFFDPDFWFFWWFFFF", (
        0.4784467986066725, None, None, None,
        0.30817775758881993, None, None, 0.5431694203984387,
        0.5087706181756715, 0.5574202470907054, None, None,
        0.2576085257801638, None, None, None,
        0.4903725722738578, None, 0.3594504747430073, 0.4082692371578888,
    )),
    ("dual_hurdle", 7, "FFWWWPFFWWDWWWWFWWWF", (
        None, None, None, None,
        None, 0.5061847247753045, 0.3723179012526718, 0.4591773430349654,
        None, None, 0.5414177003845979, None,
        None, None, None, 0.3357096879515902,
        None, None, None, None,
    )),
    ("dual_hurdle", 123, "FWFDWFWFWFWFFFWFFWFF", (
        None, None, 0.48782557785955405, 0.5796047022143773,
        None, 0.43224133774522966, None, None,
        None, 0.45813586881119406, None, None,
        0.31847054595276614, 0.4437947841887849, None, None,
        0.3362285182074259, None, None, None,
    )),
    ("exam_eligibility", 42, "PWWWFFFDPDFWFFWWPFPP", (
        0.4784467986066725, None, None, None,
        None, None, None, 0.5431694203984387,
        0.5087706181756715, 0.5574202470907054, None, None,
        None, None, None, None,
        0.4903725722738578, None, 0.3594504747430073, 0.4082692371578888,
    )),
    ("exam_eligibility", 7, "FFWWWPFPWWDWWWWFWWWF", (
        None, None, None, None,
        None, 0.5061847247753045, None, 0.4591773430349654,
        None, None, 0.5414177003845979, None,
        None, None, None, None,
        None, None, None, None,
    )),
    ("exam_eligibility", 123, "FWPDWPWFWPWFFPWFFWFF", (
        None, None, 0.48782557785955405, 0.5796047022143773,
        None, 0.43224133774522966, None, None,
        None, 0.45813586881119406, None, None,
        0.31847054595276614, 0.4437947841887849, None, None,
        None, None, None, None,
    )),
    ("exam_only", 42, "DWWWPFFDDDFWPFWWDFPP", (
        0.5233959914532318, None, None, None,
        0.37706970543602114, None, None, 0.6009432227841864,
        0.5558737982196087, 0.5994788920856231, None, None,
        0.4057655044030736, None, None, None,
        0.5184474607598819, None, 0.3884892451318921, 0.4187983273532383,
    )),
    ("exam_only", 7, "FFWWWDPPWWDWWWWPWWWF", (
        None, None, None, None,
        None, 0.5830821889361927, 0.46373906974618095, 0.48521323937253613,
        None, None, 0.5785227318003365, None,
        None, None, None, 0.38642319939270797,
        None, None, None, None,
    )),
    ("exam_only", 123, "FWDDWPWFWPWFFPWFPWFF", (
        None, None, 0.5428522380930736, 0.6372031001037585,
        None, 0.4488222790269154, None, None,
        None, 0.5074234963230726, None, None,
        0.3192957634889866, 0.4789060510073946, None, None,
        0.4928015506667782, None, None, None,
    )),
    ("continuous", 42, "PWWWFFPPPPFWFFWWPPFP", (
        0.41102300933683356, None, None, None,
        0.20483983581801812, 0.30834860970246586, 0.37523704241030736, 0.4565087168198171,
        0.43811584810976556, 0.49433227959832865, 0.31806479895086015, None,
        0.03537305784579915, 0.25860195778752926, None, None,
        0.4482602395448216, 0.43899505828926566, 0.3158923191596802, 0.39247560186486463,
    )),
    ("continuous", 7, "FPWWWPFPWWPWWWWFWWWF", (
        0.28379842103109, 0.38607686099980504, None, None,
        None, 0.3908385285339722, 0.2351861485124081, 0.4201234985286093,
        None, None, 0.48576015326098976, None,
        None, None, None, 0.2596394207899134,
        None, None, None, 0.29714069123973663,
    )),
    ("continuous", 123, "PWPPWPWPWPWFFPWFFWPF", (
        0.3669101734519899, None, 0.4052855875092747, 0.4932071053803057,
        None, 0.40736992582270104, None, 0.3790032858820609,
        None, 0.38420442754337625, None, 0.25314317416510485,
        0.3172327196484355, 0.3911278839608703, None, 0.2604982387544546,
        0.10136896951839734, None, 0.3515107256188629, 0.3159454194858629,
    )),
    ("redistribute", 42, "PWWWFFFDPDFWFFWWPFPP", (
        0.4784467986066725, None, None, None,
        0.3432931580147659, None, None, 0.5431694203984387,
        0.5087706181756715, 0.5574202470907054, None, None,
        0.2906233797695763, None, None, None,
        0.4903725722738578, None, 0.3594504747430073, 0.4082692371578888,
    )),
    ("redistribute", 7, "FFWWWDPPWWDWWWWPWWWF", (
        None, None, None, None,
        None, 0.5452685776287017, 0.466392360657635, 0.4591773430349654,
        None, None, 0.5414177003845979, None,
        None, None, None, 0.38021930294414674,
        None, None, None, None,
    )),
    ("redistribute", 123, "FWPDWPWFWPWFFPWFPWFF", (
        None, None, 0.48782557785955405, 0.5796047022143773,
        None, 0.43224133774522966, None, None,
        None, 0.45813586881119406, None, None,
        0.31847054595276614, 0.4437947841887849, None, None,
        0.49841886943686164, None, None, None,
    )),
    ("seven_weeks", 42, "FFFFFFFFFFFFFFFWFFFF", (
        None, None, None, None,
        None, None, None, None,
        None, None, None, None,
        None, None, None, None,
        None, None, None, None,
    )),
    ("seven_weeks", 7, "FFWFFFFFWFFFFFFFFFWF", (
        None, None, None, None,
        None, None, None, None,
        None, None, None, None,
        None, None, None, None,
        None, None, None, None,
    )),
    ("seven_weeks", 123, "FFFFWFFFWFFFFFFFFFFF", (
        None, None, None, None,
        None, None, None, None,
        None, None, None, None,
        None, None, None, None,
        None, None, None, None,
    )),
    ("two_semesters", 42, "WWWWWFFPFFWWFWWWPPWW", (
        None, None, None, None,
        None, None, None, 0.4491292417290219,
        None, None, None, None,
        None, None, None, None,
        0.49568904416584236, 0.4540855627278, None, None,
    )),
    ("two_semesters", 7, "WFWWWFWPWWPWWWWWWWWW", (
        None, None, None, None,
        None, None, None, 0.40140213123161506,
        None, None, 0.44994916222224485, None,
        None, None, None, None,
        None, None, None, None,
    )),
    ("two_semesters", 123, "PWWDWFWPWPWPWWWFFWPW", (
        0.381558536912129, None, None, 0.5102183618112459,
        None, None, None, 0.3985028479137565,
        None, 0.42660684352100964, None, 0.39351988408255,
        None, None, None, None,
        None, None, 0.4051932710816659, None,
    )),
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


@pytest.mark.parametrize("name,seed,outcomes,grades", _EXPECTED)
def test_outcomes_and_grades_are_unchanged(name, seed, outcomes, grades):
    states = _final_states(_SCENARIOS[name], seed)

    actual = [state.semester_grade for state in states]
    assert "".join(_OUTCOME_INITIALS[state.outcome] for state in states) == outcomes
    assert [grade is None for grade in actual] == [grade is None for grade in grades]
    assert [grade for grade in actual if grade is not None] == pytest.approx(
        [grade for grade in grades if grade is not None], abs=_GRADE_TOLERANCE,
    )
