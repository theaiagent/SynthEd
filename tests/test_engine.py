"""Tests for the SimulationEngine."""

import pytest

from synthed.agents.factory import StudentFactory
from synthed.simulation.engine import SimulationEngine
from synthed.simulation.environment import ODLEnvironment
from synthed.simulation.social_network import SocialNetwork


class TestSimulationEngine:
    @pytest.mark.parametrize("withdrawal_rate", [0.0, 1.0])
    @pytest.mark.parametrize("persona_label", ["intrinsic", "amotivation"])
    def test_week_one_motivation_follows_needs_even_on_immediate_exit(
        self, tmp_path, withdrawal_rate, persona_label,
    ):
        import csv
        from synthed.agents.persona import StudentPersona
        from synthed.data_output.exporter import DataExporter

        students = [
            StudentPersona(id=sid, motivation_type=persona_label, learner_autonomy=level,
                           self_efficacy=level, social_integration=level)
            for sid, level in (("high", 0.9), ("low", 0.1))
        ]
        engine = SimulationEngine(ODLEnvironment(), unavoidable_withdrawal_rate=withdrawal_rate)
        _, states, _ = engine.run(students, weeks=1)
        for state in states.values():
            assert bool(state.withdrawal_reason) == bool(withdrawal_rate)
        path = DataExporter(str(tmp_path)).export_outcomes(students, states)
        with open(path, newline="", encoding="utf-8") as stream:
            labels = {row["student_id"]: row["final_motivation_type"] for row in csv.DictReader(stream)}
        assert labels == {"high": "intrinsic", "low": "amotivation"}
        assert all(student.motivation_type == persona_label for student in students)

    @pytest.mark.parametrize(("withdrawal_rate", "expected"), [(1.0, "amotivation"), (0.0, "extrinsic")])
    def test_starting_label_override_lasts_until_the_first_sdt_update(self, withdrawal_rate, expected):
        from synthed.agents.persona import StudentPersona
        from synthed.simulation.theories import SDTNeedSatisfaction

        students = [StudentPersona(id=sid) for sid in ("needs", "explicit")]
        engine = SimulationEngine(ODLEnvironment(), unavoidable_withdrawal_rate=withdrawal_rate)
        _, states, _ = engine.run(students, weeks=1, initial_state_overrides={
            "needs": {"sdt_needs": SDTNeedSatisfaction(0.9, 0.9, 0.9)},
            "explicit": {"current_motivation_type": "amotivation"},
        })
        assert states["needs"].current_motivation_type == "intrinsic"
        assert states["explicit"].current_motivation_type == expected

    @pytest.mark.parametrize("seed", [42, 7, 123])
    def test_unenrolled_assignment_schedule_preserves_run(self, seed):
        """An unrelated course's assignment dates cannot change enrolled learners."""
        from copy import deepcopy
        from dataclasses import replace
        from synthed.simulation.environment import Course

        students = [replace(s, enrolled_courses=1)
                    for s in StudentFactory(seed=seed).generate_population(n=50)]
        before = deepcopy(students)
        enrolled = Course(id="ENROLLED", name="Enrolled")
        other = Course(id="OTHER", name="Other", assignment_weeks=[])
        first = SimulationEngine(ODLEnvironment(courses=[enrolled, other]), seed=seed)
        second = SimulationEngine(ODLEnvironment(courses=[enrolled, replace(
            other, assignment_weeks=list(range(1, 15)))]), seed=seed)

        records1, states1, network1 = first.run(students)
        records2, states2, network2 = second.run(students)

        assert states1 == states2
        assert records1 == records2
        assert network1._adjacency == network2._adjacency
        assert first.rng.bit_generator.state == second.rng.bit_generator.state
        assert students == before

    def _run_sim(self, n=10, seed=42, weeks=None):
        env = ODLEnvironment()
        factory = StudentFactory(seed=seed)
        students = factory.generate_population(n=n)
        engine = SimulationEngine(environment=env, seed=seed)
        records, states, network = engine.run(students, weeks=weeks)
        return students, records, states, network, env

    def test_run_returns_three_tuple(self):
        students, records, states, network, _ = self._run_sim(n=5)
        assert isinstance(records, list)
        assert isinstance(states, dict)
        assert isinstance(network, SocialNetwork)

    def test_all_students_have_state(self):
        students, _, states, _, _ = self._run_sim(n=10)
        for s in students:
            assert s.id in states

    def test_engagement_history_length(self):
        students, _, states, _, env = self._run_sim(n=10)
        for s in students:
            state = states[s.id]
            if not state.has_dropped_out:
                assert len(state.weekly_engagement_history) == env.total_weeks

    def test_engagement_bounded(self):
        _, _, states, _, _ = self._run_sim(n=20)
        for state in states.values():
            for eng in state.weekly_engagement_history:
                assert 0.01 <= eng <= 0.99, f"Engagement {eng} out of bounds"

    @staticmethod
    def _with_withdrawn_peer(engine, starting):
        from synthed.agents.persona import StudentPersona

        students = [StudentPersona(id=sid) for sid in ("learner", "peer")]
        network = SocialNetwork()
        network.add_link("learner", "peer")
        # A withdrawn peer retains its previous engagement, even outside the new bounds.
        _, states, _ = engine.run(students, weeks=1, initial_network=network, initial_state_overrides={
            "learner": {"current_engagement": starting},
            "peer": {"current_engagement": starting, "has_dropped_out": True, "dropout_phase": 5},
        })
        return students[0], states["learner"], network.dropout_contagion("learner", states)

    @pytest.mark.parametrize("lo, hi, starting", [(0.2, 0.6, 0.01), (0.2, 0.6, 0.99), (0.0, 1.0, 1.0)])
    def test_peer_step_respects_engine_engagement_bounds(self, lo, hi, starting):
        from synthed.simulation.engine_config import EngineConfig

        config = EngineConfig(_ENGAGEMENT_CLIP_LO=lo, _ENGAGEMENT_CLIP_HI=hi)
        engine = SimulationEngine(ODLEnvironment(), engine_config=config)
        _, state, penalty = self._with_withdrawn_peer(engine, starting)
        # The peer pull is clipped before subtracting the contagion penalty.
        expected = lo if starting < lo else hi - penalty
        assert state.weekly_engagement_history == [expected]
        assert state.current_engagement == expected

    def test_explicit_peer_clip_is_still_used(self):
        engine = SimulationEngine(ODLEnvironment())
        engine.epstein_axtell._ENGAGEMENT_CLIP_HI = 0.5
        _, state, penalty = self._with_withdrawn_peer(engine, 1.0)
        assert state.current_engagement == 0.5 - penalty

    def test_configured_ceiling_takes_precedence_over_a_higher_personal_floor(self):
        from synthed.simulation.engine_config import EngineConfig

        config = EngineConfig(_ENGAGEMENT_CLIP_HI=0.05)
        engine = SimulationEngine(ODLEnvironment(), engine_config=config)
        student, state, _ = self._with_withdrawn_peer(engine, 0.01)
        assert engine.rovai.engagement_floor(student) > config._ENGAGEMENT_CLIP_HI
        assert state.weekly_engagement_history == [config._ENGAGEMENT_CLIP_HI]

    def test_personal_floor_holds_after_peer_contagion(self, monkeypatch):
        engine = SimulationEngine(ODLEnvironment())
        engine.rovai._FLOOR_SCALE = 0.7
        seen = []
        advance = engine.baulke.on_post_peer_step

        def record_engagement(ctx):
            seen.append(ctx.state.current_engagement)
            advance(ctx)

        monkeypatch.setattr(engine.baulke, "on_post_peer_step", record_engagement)
        student, state, _ = self._with_withdrawn_peer(engine, 0.01)
        assert seen == state.weekly_engagement_history == [engine.rovai.engagement_floor(student)]

    def test_social_presence_uses_garrison_bounds_after_degree_boost(self):
        from synthed.agents.persona import StudentPersona
        from synthed.simulation.engine_config import EngineConfig
        from synthed.simulation.state import CommunityOfInquiryState

        config = EngineConfig(_ENGAGEMENT_CLIP_LO=0.5, _ENGAGEMENT_CLIP_HI=0.6)
        engine = SimulationEngine(ODLEnvironment(), engine_config=config)
        engine.garrison._PRESENCE_CLIP_HI = 0.9
        network = SocialNetwork()
        network.add_link("learner", "peer")
        students = [StudentPersona(id=sid) for sid in ("learner", "peer")]
        _, states, _ = engine.run(students, weeks=1, initial_network=network, initial_state_overrides={
            "learner": {"coi_state": CommunityOfInquiryState(social_presence=0.95)},
        })
        assert states["learner"].coi_state.social_presence == 0.9
        assert states["learner"].social_integration < config._ENGAGEMENT_CLIP_LO

    def test_dropout_phase_max_5(self):
        _, _, states, _, _ = self._run_sim(n=20)
        for state in states.values():
            assert state.dropout_phase <= 5

    @pytest.mark.parametrize("seed", [42, 7, 123])
    def test_deterministic_with_seed(self, seed):
        """Fresh UUIDs preserve full trajectories even when peer groups are sampled."""
        _, _, states1, _, _ = self._run_sim(n=300, seed=seed)
        _, _, states2, _, _ = self._run_sim(n=300, seed=seed)
        for first, second in zip(states1.values(), states2.values()):
            assert first.weekly_engagement_history == second.weekly_engagement_history
            assert first.dropout_week == second.dropout_week
            assert first.cumulative_gpa == second.cumulative_gpa

    def test_empty_student_list(self):
        env = ODLEnvironment()
        engine = SimulationEngine(environment=env, seed=42)
        records, states, network = engine.run([])
        assert records == []
        assert states == {}

    def test_high_risk_cohort_drops_more(self):
        from synthed.agents.persona import StudentPersona, BigFiveTraits

        env = ODLEnvironment()

        high_risk = []
        for i in range(20):
            high_risk.append(StudentPersona(
                name=f"HighRisk{i}",
                personality=BigFiveTraits(conscientiousness=0.15, neuroticism=0.85),
                employment_intensity=0.83, family_responsibility_level=0.8,
                financial_stress=0.9,
                self_regulation=0.15, motivation_type="amotivation",
                goal_commitment=0.15, self_efficacy=0.15,
                perceived_cost_benefit=0.15, learner_autonomy=0.15,
            ))

        low_risk = []
        for i in range(20):
            low_risk.append(StudentPersona(
                name=f"LowRisk{i}",
                personality=BigFiveTraits(conscientiousness=0.9, neuroticism=0.1),
                employment_intensity=0.0, family_responsibility_level=0.0,
                financial_stress=0.1,
                self_regulation=0.9, motivation_type="intrinsic",
                goal_commitment=0.9, self_efficacy=0.9,
                perceived_cost_benefit=0.9, learner_autonomy=0.85,
            ))

        engine_hr = SimulationEngine(environment=env, seed=42)
        _, states_hr, _ = engine_hr.run(high_risk)

        engine_lr = SimulationEngine(environment=env, seed=42)
        _, states_lr, _ = engine_lr.run(low_risk)

        hr_dropouts = sum(1 for s in states_hr.values() if s.has_dropped_out)
        lr_dropouts = sum(1 for s in states_lr.values() if s.has_dropped_out)
        assert hr_dropouts >= lr_dropouts

    def test_summary_statistics_with_unavoidable_withdrawals(self):
        """summary_statistics handles withdrawal_reason in phase_dist (lines 574, 585)."""
        from synthed.simulation.state import SimulationState

        states = {
            "s1": SimulationState(
                student_id="s1",
                has_dropped_out=True,
                dropout_week=3,
                withdrawal_reason="serious_illness",
                weekly_engagement_history=[0.5, 0.4, 0.3],
            ),
            "s2": SimulationState(
                student_id="s2",
                has_dropped_out=True,
                dropout_week=5,
                withdrawal_reason="family_emergency",
                weekly_engagement_history=[0.6, 0.5, 0.4, 0.3, 0.2],
            ),
            "s3": SimulationState(
                student_id="s3",
                has_dropped_out=False,
                weekly_engagement_history=[0.7, 0.7, 0.7],
            ),
        }

        env = ODLEnvironment()
        engine = SimulationEngine(environment=env, seed=42)
        summary = engine.summary_statistics(states)

        assert summary["dropout_count"] == 2
        assert summary["unavoidable_withdrawal_count"] == 2
        assert "serious_illness" in summary["unavoidable_withdrawal_reasons"]
        assert "family_emergency" in summary["unavoidable_withdrawal_reasons"]
        phase_dist = summary["dropout_phase_distribution"]
        assert "unavoidable_withdrawal" in phase_dist

    def test_summary_includes_std_final_engagement(self):
        """summary_statistics returns std_final_engagement for retained students."""
        from synthed.simulation.state import SimulationState

        states = {
            "s1": SimulationState(
                student_id="s1", has_dropped_out=False,
                weekly_engagement_history=[0.8, 0.7, 0.6],
            ),
            "s2": SimulationState(
                student_id="s2", has_dropped_out=False,
                weekly_engagement_history=[0.4, 0.3, 0.2],
            ),
            "s3": SimulationState(
                student_id="s3", has_dropped_out=True, dropout_week=2,
                weekly_engagement_history=[0.5, 0.3],
            ),
        }

        env = ODLEnvironment()
        engine = SimulationEngine(environment=env, seed=42)
        summary = engine.summary_statistics(states)

        assert "std_final_engagement" in summary
        # Only retained students (s1=0.6, s2=0.2) contribute
        assert summary["std_final_engagement"] is not None
        assert summary["std_final_engagement"] > 0  # two different values → nonzero std
        assert summary["mean_final_engagement"] is not None

    def test_std_final_engagement_none_when_all_dropout(self):
        """std_final_engagement is None when all students dropped out."""
        from synthed.simulation.state import SimulationState

        states = {
            "s1": SimulationState(
                student_id="s1", has_dropped_out=True, dropout_week=3,
                weekly_engagement_history=[0.5],
            ),
        }
        env = ODLEnvironment()
        engine = SimulationEngine(environment=env, seed=42)
        summary = engine.summary_statistics(states)
        assert summary["std_final_engagement"] is None

    def test_course_not_found_skipped(self):
        """Simulation skips courses not found by ID (line 358)."""
        from synthed.agents.persona import StudentPersona

        env = ODLEnvironment()
        engine = SimulationEngine(environment=env, seed=42)

        # Create a student with an enrolled_courses count higher than available
        student = StudentPersona(
            name="Test",
            enrolled_courses=4,
        )

        # Manually run with a state that has an invalid course ID
        from synthed.simulation.state import SimulationState
        states = {
            student.id: SimulationState(
                student_id=student.id,
                current_engagement=0.5,
                courses_active=["NONEXISTENT_COURSE_ID"],
            ),
        }
        engine.network = SocialNetwork()

        # _simulate_student_week should handle missing course gracefully
        context = env.get_week_context(1)
        records = engine._simulate_student_week(student, states[student.id], 1, context)
        # No crash, no records for the nonexistent course
        assert isinstance(records, list)
