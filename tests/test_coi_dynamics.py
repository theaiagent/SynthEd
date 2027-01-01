"""Community of Inquiry dynamics within a term and across the semester break."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from synthed.agents.persona import StudentPersona
from synthed.simulation.engine import SimulationEngine
from synthed.simulation.engine_config import EngineConfig
from synthed.simulation.environment import ODLEnvironment
from synthed.simulation.institutional import InstitutionalConfig
from synthed.simulation.semester import (
    MultiSemesterRunner,
    SemesterCarryOverConfig,
    _build_state_overrides,
    _create_carry_over_persona,
)
from synthed.simulation.social_network import SocialNetwork
from synthed.simulation.state import CommunityOfInquiryState, InteractionRecord, SimulationState
from synthed.simulation.theories.garrison_coi import GarrisonCoI


def _record(kind: str, quality: float = 0.5, **metadata) -> InteractionRecord:
    return InteractionRecord(
        student_id="s", week=3, course_id="C1", interaction_type=kind,
        quality_score=quality, metadata=metadata,
    )


def _cognitive_after(records: list[InteractionRecord]) -> tuple[float, float]:
    student = StudentPersona()
    state = SimulationState(student.id)
    before = state.coi_state.cognitive_presence
    GarrisonCoI().update_presences(student, state, 3, records, [])
    return before, state.coi_state.cognitive_presence


class TestEngagementTermIsNeutralForANewStudent:
    def test_new_student_gets_no_engagement_change_from_coi(self):
        """At the starting presences the CoI term neither raises nor lowers engagement."""
        ctx = SimpleNamespace(state=SimulationState("s"), cfg=EngineConfig())

        assert GarrisonCoI().contribute_engagement_delta(ctx) == pytest.approx(0.0, abs=1e-12)

    def test_default_offset_is_the_weighted_starting_presences(self):
        cfg, start = EngineConfig(), CommunityOfInquiryState()

        assert cfg._COI_BASELINE_OFFSET == pytest.approx(
            cfg._COI_SOCIAL_WEIGHT * start.social_presence
            + cfg._COI_COGNITIVE_WEIGHT * start.cognitive_presence
            + cfg._COI_TEACHING_WEIGHT * start.teaching_presence)

    @pytest.mark.parametrize("baseline", [0.2, 0.8])
    def test_another_teaching_baseline_keeps_a_constant_term(self, baseline):
        """The offset uses the default start, so the institutional baseline keeps its effect."""
        cfg = EngineConfig()
        state = SimulationState("s", coi_state=CommunityOfInquiryState(teaching_presence=baseline))
        ctx = SimpleNamespace(state=state, cfg=cfg)

        assert GarrisonCoI().contribute_engagement_delta(ctx) == pytest.approx(
            cfg._COI_TEACHING_WEIGHT * (baseline - 0.5))

    def test_presences_above_the_start_raise_engagement(self):
        state = SimulationState("s", coi_state=CommunityOfInquiryState(0.5, 0.6, 0.7))
        ctx = SimpleNamespace(state=state, cfg=EngineConfig())

        assert GarrisonCoI().contribute_engagement_delta(ctx) > 0


class TestCognitivePresenceDecaysOnlyWithoutAcademicActivity:
    @pytest.mark.parametrize("kind", ["assignment_submit", "exam", "forum_post"])
    def test_week_with_academic_activity_of_average_quality_keeps_the_level(self, kind):
        before, after = _cognitive_after([_record(kind, quality=0.5, post_length=10)])

        assert after == pytest.approx(before)

    @pytest.mark.parametrize("records", [
        [], [_record("lms_login")], [_record("live_session")], [_record("forum_read")],
    ])
    def test_week_without_academic_activity_decays(self, records):
        before, after = _cognitive_after(records)

        assert after == pytest.approx(before - GarrisonCoI._COGNITIVE_DECAY)

    def test_quality_still_moves_the_level_in_an_active_week(self):
        before, high = _cognitive_after([_record("exam", quality=1.0)])
        _, low = _cognitive_after([_record("exam", quality=0.0)])

        assert high == pytest.approx(before + 0.5 * GarrisonCoI._COGNITIVE_QUALITY_FACTOR)
        assert low == pytest.approx(before - 0.5 * GarrisonCoI._COGNITIVE_QUALITY_FACTOR)


class TestPresencesMoveTowardTheNewStudentValuesAtTheBreak:
    def test_student_at_the_starting_values_stays_there(self):
        state = SimulationState("s")  # 0.3, 0.4, 0.5

        coi = _build_state_overrides(state, SemesterCarryOverConfig())["coi_state"]

        assert (coi.social_presence, coi.cognitive_presence, coi.teaching_presence) == pytest.approx(
            (0.3, 0.4, 0.5))

    def test_deviation_from_the_start_is_kept_in_part(self):
        state = SimulationState("s", coi_state=CommunityOfInquiryState(0.1, 0.1, 0.9))

        coi = _build_state_overrides(state, SemesterCarryOverConfig())["coi_state"]

        assert coi.social_presence == pytest.approx(0.3 + 0.6 * (0.1 - 0.3))
        assert coi.cognitive_presence == pytest.approx(0.4 + 0.7 * (0.1 - 0.4))
        assert coi.teaching_presence == pytest.approx(0.5 + 0.8 * (0.9 - 0.5))

    def test_retention_shares_are_configuration_fields(self):
        state = SimulationState("s", coi_state=CommunityOfInquiryState(0.1, 0.1, 0.9))
        config = SemesterCarryOverConfig(
            coi_social_retention=0.0, coi_cognitive_retention=1.0, coi_teaching_retention=0.5)

        coi = _build_state_overrides(state, config)["coi_state"]

        assert (coi.social_presence, coi.cognitive_presence, coi.teaching_presence) == pytest.approx(
            (0.3, 0.1, 0.7))

    @pytest.mark.parametrize("field", [
        "coi_social_retention", "coi_cognitive_retention", "coi_teaching_retention"])
    @pytest.mark.parametrize("value", [-0.1, 1.1, float("nan"), True, "0.5"])
    def test_retention_outside_the_unit_interval_is_rejected(self, field, value):
        with pytest.raises(ValueError, match=field):
            SemesterCarryOverConfig(**{field: value})

    @pytest.mark.parametrize("baseline", [0.0, 1.0])
    def test_zero_retention_restarts_at_an_extreme_institutional_baseline(self, baseline):
        """Both ends are valid baselines, and a new student starts exactly there."""
        state = SimulationState("s", coi_state=CommunityOfInquiryState(0.3, 0.4, 0.6))

        coi = _build_state_overrides(
            state, SemesterCarryOverConfig(coi_teaching_retention=0.0),
            CommunityOfInquiryState(teaching_presence=baseline))["coi_state"]

        assert coi.teaching_presence == baseline

    def test_full_retention_keeps_a_social_presence_above_the_weekly_bound(self):
        """The weekly network boost can leave social presence above 0.95 (up to 0.99)."""
        state = SimulationState("s", coi_state=CommunityOfInquiryState(0.98, 0.4, 0.5))

        coi = _build_state_overrides(
            state, SemesterCarryOverConfig(coi_social_retention=1.0))["coi_state"]

        assert coi.social_presence == pytest.approx(0.98)

    def test_teaching_presence_returns_toward_the_institutional_starting_value(self):
        """The reference is what a new student of this institution starts with."""
        engine = SimulationEngine(
            environment=ODLEnvironment(total_weeks=6), seed=1,
            institutional_config=InstitutionalConfig(teaching_presence_baseline=0.8))
        student = StudentPersona()
        state = SimulationState(student.id, coi_state=CommunityOfInquiryState(0.3, 0.4, 0.8))

        runner = MultiSemesterRunner(engine, n_semesters=2)
        _, overrides, _ = runner._apply_carry_over(
            [student], {student.id: state}, SocialNetwork(), runner.carry_over,
            coi_start=runner._new_student_coi())

        assert overrides[student.id]["coi_state"].teaching_presence == pytest.approx(0.8)

    def test_runner_uses_the_institutional_starting_value(self, monkeypatch):
        engine = SimulationEngine(
            environment=ODLEnvironment(total_weeks=2), seed=1,
            institutional_config=InstitutionalConfig(teaching_presence_baseline=0.8))
        seen = []
        original = MultiSemesterRunner._apply_carry_over

        def capture(students, states, network, config, coi_start=None, **kwargs):
            seen.append(coi_start)
            return original(students, states, network, config, coi_start=coi_start, **kwargs)

        monkeypatch.setattr(MultiSemesterRunner, "_apply_carry_over", staticmethod(capture))
        MultiSemesterRunner(engine, n_semesters=2).run([StudentPersona()])

        assert seen == [CommunityOfInquiryState(teaching_presence=0.8)]


class TestDropoutRiskIsHeldAcrossTheBreak:
    def _eroded(self, student: StudentPersona) -> SimulationState:
        return SimulationState(
            student.id, academic_integration=0.05, social_integration=0.05,
            perceived_cost_benefit=0.05)

    def test_risk_keeps_its_first_term_value(self):
        student = StudentPersona()

        carried = _create_carry_over_persona(student, self._eroded(student), SemesterCarryOverConfig())

        assert carried.academic_integration == pytest.approx(0.05)
        assert carried.base_dropout_risk == student.base_dropout_risk

    def test_risk_is_still_held_after_a_second_break(self):
        student = StudentPersona()
        config = SemesterCarryOverConfig()

        once = _create_carry_over_persona(student, self._eroded(student), config)
        twice = _create_carry_over_persona(once, self._eroded(once), config)

        assert twice.base_dropout_risk == student.base_dropout_risk

    def test_original_persona_is_not_changed(self):
        student = StudentPersona()
        before = student.to_dict()

        _create_carry_over_persona(student, self._eroded(student), SemesterCarryOverConfig())

        assert student.to_dict() == before

    def test_held_risk_survives_a_dictionary_round_trip(self):
        student = StudentPersona()
        carried = _create_carry_over_persona(student, self._eroded(student), SemesterCarryOverConfig())

        assert StudentPersona.from_dict(carried.to_dict()).base_dropout_risk == student.base_dropout_risk


class TestHeldRiskAndRetentionInARun:
    def test_second_semester_runs_with_the_first_semester_risk(self, monkeypatch):
        engine = SimulationEngine(environment=ODLEnvironment(total_weeks=2), seed=1)
        students = [StudentPersona() for _ in range(5)]
        entry_risk = {s.id: s.base_dropout_risk for s in students}
        cohorts = []
        original = SimulationEngine.run

        def capture(self, cohort, *args, **kwargs):
            cohorts.append(list(cohort))
            return original(self, cohort, *args, **kwargs)

        monkeypatch.setattr(SimulationEngine, "run", capture)
        MultiSemesterRunner(engine, n_semesters=2).run(students)

        assert len(cohorts) == 2 and cohorts[1]
        assert all(s._held_dropout_risk == entry_risk[s.id] for s in cohorts[1])
        assert all(s.base_dropout_risk == entry_risk[s.id] for s in cohorts[1])

    @pytest.mark.parametrize("value", [0.0, 5.0, -1.0, float("nan"), True, "0.5"])
    def test_held_risk_outside_the_risk_range_is_rejected(self, value):
        with pytest.raises(ValueError, match="_held_dropout_risk"):
            StudentPersona(_held_dropout_risk=value)

    def test_retention_shares_survive_a_pipeline_config_round_trip(self):
        from synthed.pipeline_config import PipelineConfig

        config = PipelineConfig(output_dir=None, n_semesters=2, carry_over_config=SemesterCarryOverConfig(
            coi_social_retention=0.1, coi_cognitive_retention=0.2, coi_teaching_retention=0.3))

        assert PipelineConfig.from_dict(config.to_dict()).carry_over_config == config.carry_over_config

    def test_very_large_retention_is_rejected_with_a_value_error(self):
        with pytest.raises(ValueError, match="coi_social_retention"):
            SemesterCarryOverConfig(coi_social_retention=10 ** 400)


@pytest.mark.parametrize("seed", [42, 7, 123])
def test_returning_students_do_not_start_below_new_students_in_all_presences(seed):
    """The break keeps the side of the start a presence is on.

    A returning student is below all three starting values after the break exactly when
    that was so at the end of the term (0.029, 0.029 and 0.008 of the returning students
    at these seeds). Before, the break alone put 0.86, 0.94 and 0.87 of them there.
    """
    from synthed.agents.factory import StudentFactory

    engine = SimulationEngine(environment=ODLEnvironment(), seed=seed)
    students = StudentFactory(seed=seed).generate_population(n=200)
    _, states, network = engine.run(students)
    _, overrides, _ = MultiSemesterRunner._apply_carry_over(
        students, states, network, SemesterCarryOverConfig())

    start = CommunityOfInquiryState()
    below_all = [
        o["coi_state"].social_presence < start.social_presence
        and o["coi_state"].cognitive_presence < start.cognitive_presence
        and o["coi_state"].teaching_presence < start.teaching_presence
        for o in overrides.values()
    ]
    before_break = [
        states[sid].coi_state.social_presence < start.social_presence
        and states[sid].coi_state.cognitive_presence < start.cognitive_presence
        and states[sid].coi_state.teaching_presence < start.teaching_presence
        for sid in overrides
    ]
    assert below_all and below_all == before_break
