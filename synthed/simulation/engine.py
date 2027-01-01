"""
SimulationEngine: Theory-grounded week-by-week simulation of ODL student behavior.

Engagement and dropout mechanics map to established theoretical frameworks:

- Tinto (1975): Academic/social integration drive institutional commitment;
  social disconnection increases dropout risk (after Durkheim)
- Bean & Metzner (1985): Environmental pressures (work, family, finances)
  outweigh social integration for non-traditional/ODE students
- Kember (1989): Students perform ongoing cost-benefit analysis
- Rovai (2003): Student skills in online persistence; the self-regulation buffer and the
  engagement floor are SynthEd constructs motivated by it
- Bäulke et al.: Phase-oriented view of dropout
  (non-fit perception → thoughts of quitting → deliberation → info search → decision)
- Moore (1993): Transactional distance = f(structure, dialogue, autonomy)
- Garrison et al. (2000): Community of Inquiry — social, cognitive, teaching presence
- Deci & Ryan (1985): Self-Determination Theory — needs and motivation type
- Epstein & Axtell (1996): Agent-based social simulation; the peer influence and contagion
  rules are SynthEd constructs motivated by it
- Gonzalez et al. (2025): Academic exhaustion lowers engagement and affects dropout phases
"""

from __future__ import annotations

import logging
from copy import copy
from numbers import Integral
from typing import Any

import numpy as np

from ..agents.persona import StudentPersona
from .course_grading import assign_course_outcomes
from .engine_config import EngineConfig
from .engagement_decline import SharedEngagementDecline
from .enrollment import EnrollmentRecord, EnrollmentState, SingleTermRoster
from .environment import ODLEnvironment, reject_repeated_ids
from .grading import GradingConfig
from .institutional import InstitutionalConfig, scale_by
from .positive_events import PositiveEventHandler
from .social_network import SocialNetwork
from .statistics import summary_statistics as _summary_statistics
from .unavoidable_withdrawal import UnavoidableWithdrawal
from ..utils import random_streams
from ..utils.llm import LLMClient
from .theories import (
    BeanMetznerPressure,
    KemberCostBenefit,
    MooreTransactionalDistance,
    RovaiPersistence,
    SDTNeedSatisfaction,
    GonzalezExhaustion,
    discover_theories,
)
from .theories.protocol import TheoryContext
from .state import (
    CommunityOfInquiryState,
    CourseAssessmentRecord,
    InteractionRecord,
    SimulationState,
)

logger = logging.getLogger(__name__)

# State fields recorded during a run; callers cannot supply them.
_ENGINE_OWNED_FIELDS = (
    "courses_enrolled", "final_courses_expected", "final_scores_by_course",
    "env_shock_active_week", "env_shock_last_processed_week", "course_records",
    "course_outcomes", "enrollment", "missed_streak_by_course",
)

# Student-level fields removed in favour of the course records and outcomes.
# As an override they would only add an attribute that nothing reads.
_REMOVED_STATE_FIELDS = (
    "outcome", "semester_grade", "final_score", "midterm_exam_scores",
    "assignment_scores", "forum_scores", "n_total_assignments", "n_total_forums",
)

# Validity limits of interaction records, not model parameters: a duration
# cannot be negative and a post length is at least 1. The CoI deep-post rule
# also reads the post length; a limited value stays below its default threshold.
_MIN_DURATION_MINUTES = 0.0
_MIN_POST_LENGTH = 1


def _bounded_minutes(draw: float) -> float:
    """
    Round a drawn duration to 0.1 minute; a value below the limit becomes the limit.

    Minus infinity is below the limit. NaN and plus infinity are returned
    unchanged, so such a draw stays visible.
    """
    minutes = round(float(draw), 1)
    return _MIN_DURATION_MINUTES if minutes <= _MIN_DURATION_MINUTES else minutes


class SimulationEngine:
    """
    Week-by-week ODL simulation with theory-grounded mechanics.

    Engagement update incorporates:
    - Academic integration changes (Tinto) — driven by assignment/exam outcomes
    - Social integration changes (Tinto) — driven by forum activity
    - Environmental pressure (Bean & Metzner) — work/family stress
    - Self-regulation effects (SynthEd construct) — consistency of study behavior
    - Cost-benefit recalculation (Kember) — updated after significant events

    Dropout follows Bäulke et al.'s phase model:
    - Phase 0 (Baseline): Student enrolled, no dropout indicators
    - Phase 1 (Non-Fit Perception): Sensing incongruence with program
    - Phase 2 (Thoughts of Quitting): Unsystematic consideration of alternatives
    - Phase 3 (Deliberation): Consciously weighing pros/cons of staying vs leaving
    - Phase 4 (Information Search): Targeted search for alternative options
    - Phase 5 (Final Decision): Dropout occurs

    Each student has a stream per simulation week. A separate generator serves
    the social network. Further ``run()`` calls continue the absolute week count
    and network stream across terms. ``SynthEdPipeline.run()`` resets both
    before each new simulation. Python's global random state is untouched.
    """

    def __init__(
        self,
        environment: ODLEnvironment,
        llm_client: LLMClient | None = None,
        seed: int = 42,
        mode: str = "rule_based",
        unavoidable_withdrawal_rate: float = 0.0,
        institutional_config: InstitutionalConfig | None = None,
        grading_config: GradingConfig | None = None,
        engine_config: EngineConfig | None = None,
        *,
        model_enrollment: bool = True,
    ):
        if not isinstance(model_enrollment, bool):
            raise TypeError("model_enrollment must be a boolean")
        self.model_enrollment = model_enrollment
        self.env = environment
        self.cfg = engine_config or EngineConfig()
        self.inst = institutional_config or InstitutionalConfig()
        self.grading_config = grading_config or GradingConfig()
        self.llm = llm_client
        self._seed = seed
        self.reset_random_state()
        self.mode = mode

        # Protocol-discovered theories (Phase 1/2 dispatch)
        self.theories = [cls() for cls in discover_theories()]

        # Named theory attributes (backward compat for auto_bounds + _sim_runner)
        _by_type = {type(t).__name__: t for t in self.theories}
        _required = {"TintoIntegration", "GarrisonCoI", "SDTMotivationDynamics",
                      "BaulkeDropoutPhase", "EpsteinAxtellPeerInfluence"}
        _missing = sorted(_required - _by_type.keys())
        if _missing:
            raise RuntimeError(f"discover_theories() missed required theories: {_missing}")
        self.tinto = _by_type["TintoIntegration"]
        self.garrison = _by_type["GarrisonCoI"]
        self.sdt = _by_type["SDTMotivationDynamics"]
        self.baulke = _by_type["BaulkeDropoutPhase"]
        self.epstein_axtell = _by_type["EpsteinAxtellPeerInfluence"]

        # Engagement-composition theories (not auto-discovered; lack _PHASE_METHODS)
        self.bean_metzner = BeanMetznerPressure()
        self.kember = KemberCostBenefit()
        self.moore = MooreTransactionalDistance()
        self.rovai = RovaiPersistence()
        self.gonzalez = GonzalezExhaustion()
        self.positive_events = PositiveEventHandler()

        # Engagement contributions include simulation mechanisms outside the theories.
        # Inline theories are NOT auto-discovered (they lack _PHASE_METHODS).
        # TODO: Migrate to full discovery when constructor injection is solved.
        _eng = {type(t): t for t in self.theories if hasattr(t, "contribute_engagement_delta")}
        for t in (SharedEngagementDecline(), self.bean_metzner, self.positive_events, self.rovai,
                  self.moore, self.gonzalez, self.kember):
            if hasattr(t, "contribute_engagement_delta"):
                _eng[type(t)] = t
        for t in _eng.values():
            if not hasattr(t, "_ENGAGEMENT_ORDER"):
                raise RuntimeError(
                    f"{type(t).__name__} implements contribute_engagement_delta "
                    f"but is missing _ENGAGEMENT_ORDER")
        self._engagement_theories = sorted(_eng.values(), key=lambda t: t._ENGAGEMENT_ORDER)

        # Special lifecycle
        self.unavoidable_withdrawal = UnavoidableWithdrawal(
            per_semester_probability=unavoidable_withdrawal_rate,
            total_weeks=environment.total_weeks,
        )

    def reset_random_state(self) -> None:
        """Return the engine's generator to its seed.

        A run after it draws the same numbers as the first run of a new engine
        with that seed. Do not call it between the semesters of one run: a later
        semester would repeat the draws of the first.
        """
        self._weeks_elapsed = 0
        self.rng = random_streams.generator(self._seed, random_streams.ENGINE, 0, self._weeks_elapsed)
        self._student_keys: dict[str, tuple[int, ...]] = {}
        self._weekly_rngs: dict[str, np.random.Generator] = {}

    def _rng_for(self, student: StudentPersona | None) -> np.random.Generator:
        """The network and direct calls outside run() use the engine generator."""
        if student is None or not self._weekly_rngs:
            return self.rng
        return self._weekly_rngs[student.id]

    def _make_ctx(self, student, state, records, week, context, states, week_records_by_student, *, week_offset=0):
        """Build a TheoryContext for protocol dispatch.

        avg_td is pre-computed here from Moore.average() once per
        student-week.  All phases (including contribute_engagement_delta)
        use this single computation via ctx.avg_td.

        ``is_exam_week`` in the student's copy of the context covers only
        that student's active courses. The collective network step
        (student=None) keeps the institution-wide context.
        """
        active = [c for c in self.env.courses if c.id in state.courses_active] if state else []
        student_context = context
        if student is not None and state is not None:
            # Copied because every student of the week shares the source dict.
            student_context = dict(context)
            student_context["is_exam_week"] = any(
                week == course.midterm_week or week == course.final_week
                for course in active
            )
        avg_td = self.moore.average(student, state, self.env) if student else 0.0
        return TheoryContext(
            student=student, state=state, records=records,
            week=week, context=student_context, env=self.env,
            rng=self._rng_for(student), inst=self.inst, network=self.network,
            all_states=states, week_records_by_student=week_records_by_student,
            active_courses=active, cfg=self.cfg,
            total_weeks=self.env.total_weeks, avg_td=avg_td, week_offset=week_offset,
        )

    def run(
        self,
        students: list[StudentPersona],
        weeks: int | None = None,
        initial_state_overrides: dict[str, dict[str, Any]] | None = None,
        initial_network: SocialNetwork | None = None,
        *,
        week_offset: int = 0,
    ) -> tuple[list[InteractionRecord], dict[str, SimulationState], SocialNetwork]:
        """
        Run the simulation with two-phase weekly loop (Epstein & Axtell, 1996).

        Phase 1: Individual behavior — each student acts independently.
        Phase 2: Social network formation + peer influence — agents affect each other.

        Args:
            students: List of student personas to simulate.
            weeks: Number of weeks to simulate (defaults to environment total).
                Stops the run after that many weeks of the environment's calendar;
                it does not define a shorter term. The unavoidable-withdrawal
                probability, the withdrawal-deadline week and the course calendar
                still follow ``environment.total_weeks``.
            initial_state_overrides: Per-student state attribute overrides, keyed
                by student ID.  Applied after default state initialization to
                carry forward evolved values from a previous semester.
                ``courses_enrolled``, ``final_courses_expected``,
                ``final_scores_by_course``, ``env_shock_active_week``,
                ``env_shock_last_processed_week``, ``course_records``,
                ``course_outcomes`` and ``enrollment`` are engine-owned fields.
            initial_network: Pre-existing social network to continue from
                (e.g., carried over from a previous semester).
            week_offset: Weeks in earlier terms of this run, including absences.
                Only the shared decline uses this offset. Independent calls start
                at zero even when reusing the engine and its random streams.

        Returns:
            Tuple of (interaction records, final states, social network).
            With model_enrollment, each state also records the status at
            term close and any pending nonrenewal for the next registration.

        Raises:
            ValueError: Before the first week, if ``ODLEnvironment.validate()`` rejects
                the environment, if a student's starting course list repeats a course
                id or names a course that the environment does not have, or if an
                override names a field that the engine records itself or a
                field that was removed from the state.
        """
        if isinstance(week_offset, bool) or not isinstance(week_offset, Integral) or week_offset < 0:
            raise ValueError("week_offset must be a nonnegative integer")
        week_offset = int(week_offset)
        self.env.validate()
        weeks = weeks or self.env.total_weeks
        if self.model_enrollment and weeks > self.env.total_weeks:
            raise ValueError("model_enrollment cannot run beyond the calendar's total_weeks")
        state_type = EnrollmentState if self.model_enrollment else SimulationState
        all_records: list[InteractionRecord] = []
        states: dict[str, SimulationState] = SingleTermRoster() if self.model_enrollment else {}
        self.network = initial_network or SocialNetwork()

        for student in students:
            if student.id in states:
                raise ValueError(f"Duplicate student ID: {student.id!r}")
            course_ids = [c.id for c in self.env.courses[:student.enrolled_courses]]
            states[student.id] = state_type(
                student_id=student.id,
                current_engagement=student.base_engagement_probability,
                academic_integration=student.academic_integration,
                social_integration=student.social_integration,
                perceived_cost_benefit=student.perceived_cost_benefit,
                courses_active=course_ids,
                coi_state=CommunityOfInquiryState(
                    teaching_presence=self.inst.teaching_presence_baseline,
                ),
                sdt_needs=SDTNeedSatisfaction(
                    autonomy=student.learner_autonomy,
                    competence=student.self_efficacy,
                    relatedness=student.social_integration,
                ),
            )

        # Apply per-student state overrides (multi-semester carry-over)
        if initial_state_overrides:
            # Checked for every student before any override is applied: an
            # earlier term's record must not be carried into this one.
            for name in _ENGINE_OWNED_FIELDS:
                if any(name in o for o in initial_state_overrides.values()):
                    raise ValueError(f"{name} is engine-owned")
            for name in _REMOVED_STATE_FIELDS:
                if any(name in o for o in initial_state_overrides.values()):
                    raise ValueError(f"{name} is no longer a state field")
            for sid, overrides in initial_state_overrides.items():
                if sid in states:
                    for key, value in overrides.items():
                        setattr(states[sid], key, value)

        known_courses = {course.id for course in self.env.courses}
        for sid, state in states.items():
            # Withdrawal can precede the first weekly SDT update. Classify
            # the starting needs unless the caller supplied a starting label.
            starting_overrides = initial_state_overrides.get(sid) if initial_state_overrides else None
            if not starting_overrides or "current_motivation_type" not in starting_overrides:
                state.current_motivation_type = self.sdt.evaluate_motivation_shift(state)

            # Record the term-start selection once, after overrides so an explicit
            # starting course list counts. The active list is copied so a caller's
            # list is not shared with the state.
            owner = f"student {state.student_id!r}"
            reject_repeated_ids(state.courses_active, owner)
            unknown = [cid for cid in state.courses_active if cid not in known_courses]
            if unknown:
                raise ValueError(f"{owner} starts with courses that the environment does not have: {unknown}")
            state.courses_active = list(state.courses_active)
            state.courses_enrolled = tuple(state.courses_active)
            self._start_final_records(state, weeks)
            self._start_course_records(state, weeks)

        # MultiSemesterRunner passes the previous network and overrides for
        # survivors. Keep their original keys even if the cohort has shrunk.
        continuing = initial_network is not None and initial_state_overrides is not None
        if not continuing or not states.keys() <= self._student_keys.keys():
            self._student_keys = random_streams.student_keys(students)

        # Map collective draws to a stable order without changing the caller's
        # individual record order. Ambiguous labels already use entry positions.
        network_order = [s.id for s in sorted(students, key=lambda s: s.display_id or "")]

        for week in range(1, weeks + 1):
            self._weeks_elapsed += 1
            # Reserve position zero for collective draws. Positional student
            # keys start at one and labelled student keys contain four words.
            self.rng = random_streams.generator(self._seed, random_streams.ENGINE, 0, self._weeks_elapsed)
            self._weekly_rngs.clear()
            week_context = self.env.get_week_context(week)
            week_records_by_student: dict[str, list[InteractionRecord]] = {}

            # ── Phase 1: Individual behavior ──
            for student in students:
                state = states[student.id]
                if state.has_dropped_out:
                    continue

                rng = random_streams.generator(
                    self._seed, random_streams.ENGINE, *self._student_keys[student.id], self._weeks_elapsed,
                )
                self._weekly_rngs[student.id] = rng
                if self.unavoidable_withdrawal.check_withdrawal(student, state, week, rng):
                    continue

                week_records = self._simulate_student_week(student, state, week, week_context)
                all_records.extend(week_records)
                week_records_by_student[student.id] = week_records

                # Phase 1: week_records_by_student is partially built — pass empty
                # to prevent theories from reading incomplete data.
                ctx = self._make_ctx(student, state, week_records, week, week_context,
                                     states, {}, week_offset=week_offset)
                for theory in self.theories:
                    if hasattr(theory, "on_individual_step"):
                        theory.on_individual_step(ctx)
                self.gonzalez.update_exhaustion(student, state, week, week_context, week_records,
                                                inst=self.inst)
                self._update_engagement(ctx)

            # ── Phase 2: Social network + peer influence (Epstein & Axtell) ──
            self.network.decay_links(decay_rate=self.cfg._NETWORK_DECAY_RATE)
            week_records_by_student = {
                sid: week_records_by_student[sid] for sid in network_order if sid in week_records_by_student
            }
            # Network-level step (collective, student=None)
            net_ctx = self._make_ctx(None, None, None, week, week_context,
                                     states, week_records_by_student, week_offset=week_offset)
            for theory in self.theories:
                if hasattr(theory, "on_network_step"):
                    theory.on_network_step(net_ctx)
            # Freeze peer exposure once, immediately before the first peer
            # update. Both contagion channels read scalars (engagement and
            # dropout phase). Later hooks still see the student's live state.
            peer_states = {sid: copy(state) for sid, state in states.items()}
            # Per-student post-peer step
            for student in students:
                state = states[student.id]
                if state.has_dropped_out:
                    continue
                peer_ctx = self._make_ctx(student, state, week_records_by_student.get(student.id, []),
                                          week, week_context, peer_states, week_records_by_student,
                                          week_offset=week_offset)
                for theory in self.theories:
                    if hasattr(theory, "on_post_peer_step"):
                        previous_engagement = state.current_engagement
                        theory.on_post_peer_step(peer_ctx)
                        # Later hooks (including Bäulke) must see the same bounds as the history.
                        if state.current_engagement != previous_engagement:
                            state.current_engagement = self._bounded_engagement(student, state.current_engagement)
                # CoI social_presence boosted by network degree (inline engine logic)
                degree = self.network.get_degree(student.id)
                state.coi_state.social_presence += min(degree * self.cfg._COI_DEGREE_FACTOR, self.cfg._COI_DEGREE_CAP)
                state.coi_state.social_presence = float(np.clip(
                    state.coi_state.social_presence,
                    self.garrison._PRESENCE_CLIP_LO, self.garrison._PRESENCE_CLIP_HI,
                ))
                # Record engagement AFTER peer influence (data integrity)
                state.weekly_engagement_history.append(state.current_engagement)

                if state.dropout_phase >= 5:
                    state.has_dropped_out = True
                    state.dropout_week = week

        self._weekly_rngs.clear()
        # ── End-of-run: grade and outcome of every course enrollment ──
        if self.model_enrollment:
            completed = weeks == self.env.total_weeks
            for student in students:
                state = states[student.id]
                assert isinstance(state, EnrollmentState)
                state.close_term(
                    self.env.total_weeks, completed=completed,
                    misses_registration=completed and state.dropout_phase == 4 and self._misses_registration(student),
                )
        assign_course_outcomes(states, self.grading_config)

        return all_records, states, self.network

    def _misses_registration(self, student: StudentPersona) -> bool:
        """Decide whether a student who ends the term in phase 4 skips the next registration.

        Reading the individual dropout risk as a probability per term is a modeling
        assumption without a source. The draw has its own stream per student and
        term, so it does not shift any other draw.
        """
        rng = random_streams.generator(
            self._seed, random_streams.REGISTRATION, *self._student_keys[student.id], self._weeks_elapsed,
        )
        return bool(rng.random() < student.base_dropout_risk)

    def _start_final_records(self, state: SimulationState, weeks: int) -> None:
        """Record which finals the horizon expects.

        The per-course scores start empty because callers cannot supply them,
        so no final from an earlier term reaches this one.
        """
        state.final_courses_expected = tuple(
            course.id for course in self.env.courses
            if course.id in state.courses_enrolled and 1 <= course.final_week <= weeks
        )

    def _start_course_records(self, state: SimulationState, weeks: int) -> None:
        """Give every enrolled course an empty assessment record for this term.

        Built from scratch so that no score from an earlier term reaches this one.
        """
        state.course_records = {
            course.id: CourseAssessmentRecord(
                midterm_expected=1 <= course.midterm_week <= weeks,
                has_forum=course.has_forum,
            )
            for course in self.env.courses if course.id in state.courses_enrolled
        }

    @staticmethod
    def _course_record(state: SimulationState, course_id: str) -> CourseAssessmentRecord | None:
        """Return the course's record, or None for a course without one.

        Records are not created here: a missing one means that the course was
        not selected at term start, and a late record would hide that.
        """
        return state.course_records.get(course_id)

    def _record_graded_item(self, state: SimulationState, quality: float) -> None:
        """Update cumulative GPA with a graded item (assignment or exam).

        Applies a structural grade floor before scaling to GPA. In real courses
        students earn baseline marks from assignment templates, partial credit,
        and easy initial portions — this floor captures that effect.

        Note: In exam_only mode, cumulative_gpa includes all graded items
        (midterm exams + assignments) while a course grade uses only its final.
        """
        floor = self.grading_config.grade_floor
        graded = floor + (1.0 - floor) * quality
        state.gpa_points_sum += graded * self.cfg._GPA_SCALE
        state.gpa_count += 1
        state.cumulative_gpa = state.gpa_points_sum / state.gpa_count
        state.perceived_mastery_sum += quality
        state.perceived_mastery_count += 1

    def _simulate_student_week(
        self, student: StudentPersona, state: SimulationState,
        week: int, context: dict,
    ) -> list[InteractionRecord]:
        records = []
        engagement = state.current_engagement
        for course_id in state.courses_active:
            course = self.env.get_course_by_id(course_id)
            if not course:
                continue
            # Order preserved for RNG determinism
            records.extend(self._sim_lms_logins(student, state, course, engagement, week))
            records.extend(self._sim_forum_activity(student, state, course, engagement, week))
            records.extend(self._sim_assignment(student, state, course, engagement, week))
            records.extend(self._sim_live_session(student, state, course, engagement, week))
            records.extend(self._sim_exam(student, state, course, engagement, week))
        return records

    def _sim_lms_logins(
        self, student: StudentPersona, state: SimulationState,
        course: Any, engagement: float, week: int,
    ) -> list[InteractionRecord]:
        """LMS Logins (Rovai: accessibility)."""
        records: list[InteractionRecord] = []
        effective_login_floor = scale_by(self.cfg._LOGIN_LITERACY_FLOOR, self.inst.technology_quality)  # [inst: technology_quality]
        login_rate = engagement * self.cfg._LOGIN_ENG_MULTIPLIER * (effective_login_floor + self.cfg._LOGIN_LITERACY_SCALE * student.digital_literacy)
        rng = self._rng_for(student)
        n_logins = max(0, int(rng.poisson(login_rate)))
        for _ in range(n_logins):
            if rng.random() < student.employment_intensity:
                hour = float(rng.choice([*range(18, 24), *range(0, 2)]) + rng.uniform(0, 1))
            else:
                hour = float(rng.uniform(8, 22))
            day = rng.integers(0, 7)
            duration = float(max(self.cfg._LOGIN_DURATION_MIN, rng.normal(self.cfg._LOGIN_DURATION_MEAN_FACTOR * engagement, self.cfg._LOGIN_DURATION_STD)))
            records.append(InteractionRecord(
                student_id=student.id, week=week, course_id=course.id,
                interaction_type="lms_login",
                timestamp_offset_hours=day * 24 + hour,
                duration_minutes=round(duration, 1),
                metadata={"device": student.device_type},
            ))
        return records

    def _sim_forum_activity(
        self, student: StudentPersona, state: SimulationState,
        course: Any, engagement: float, week: int,
    ) -> list[InteractionRecord]:
        """Forum Activity (Tinto: social integration)."""
        records: list[InteractionRecord] = []
        if not course.has_forum:
            return records
        effective_forum_floor = scale_by(self.cfg._FORUM_READ_LITERACY_FLOOR, self.inst.technology_quality)  # [inst: technology_quality]
        read_prob = engagement * self.cfg._FORUM_READ_ENG_FACTOR * (effective_forum_floor + self.cfg._FORUM_READ_LITERACY_SCALE * student.digital_literacy)
        rng = self._rng_for(student)
        if rng.random() < read_prob:
            records.append(InteractionRecord(
                student_id=student.id, week=week, course_id=course.id,
                interaction_type="forum_read",
                duration_minutes=round(float(rng.exponential(self.cfg._FORUM_READ_EXP_MEAN)), 1),
            ))
        # Posting: extraversion + social integration drive this
        post_prob = (engagement * self.cfg._FORUM_POST_ENG_FACTOR
                     * (self.cfg._FORUM_POST_EXTRA_FLOOR + self.cfg._FORUM_POST_EXTRA_WEIGHT * student.personality.extraversion
                        + self.cfg._FORUM_POST_SOCIAL_WEIGHT * state.social_integration))
        if rng.random() < post_prob:
            # Forum post quality (social engagement proxy)
            forum_quality = float(np.clip(
                0.4 * engagement + 0.3 * student.social_integration + 0.3 * rng.normal(0.5, 0.15),
                0.0, 1.0
            ))
            if (course_record := self._course_record(state, course.id)) is not None:
                course_record.forum_scores.append(forum_quality)
            records.append(InteractionRecord(
                student_id=student.id, week=week, course_id=course.id,
                interaction_type="forum_post",
                duration_minutes=_bounded_minutes(rng.normal(self.cfg._FORUM_POST_DURATION_MEAN, self.cfg._FORUM_POST_DURATION_STD)),
                quality_score=round(forum_quality, 2),
                metadata={"post_length": max(_MIN_POST_LENGTH, int(rng.normal(self.cfg._FORUM_POST_LENGTH_MEAN, self.cfg._FORUM_POST_LENGTH_STD)))},
            ))
        return records

    def _assignment_quality(self, student: StudentPersona, engagement: float) -> float:
        """Raw [0-1] quality of a submitted assignment, before any late penalty."""
        return float(np.clip(
            scale_by(self.cfg._ASSIGN_GPA_WEIGHT, self.inst.instructional_design_quality,
                     self.cfg._INST_QUALITY_SCALE_LOW, self.cfg._INST_QUALITY_SCALE_HIGH)
            * (student.prior_gpa / self.cfg._GPA_SCALE)
            + scale_by(self.cfg._ASSIGN_ENG_WEIGHT, self.inst.instructional_design_quality,
                       self.cfg._INST_QUALITY_SCALE_LOW, self.cfg._INST_QUALITY_SCALE_HIGH)
            * engagement
            + self.cfg._ASSIGN_EFFICACY_WEIGHT * student.self_efficacy
            + self.cfg._ASSIGN_READING_WEIGHT * student.academic_reading_writing
            + self.cfg._ASSIGN_NOISE_WEIGHT * self._rng_for(student).normal(0.5, self.cfg._ASSIGN_NOISE_STD),
            0.0, 1.0
        ))

    def _sim_assignment(
        self, student: StudentPersona, state: SimulationState,
        course: Any, engagement: float, week: int,
    ) -> list[InteractionRecord]:
        """Assignment Submission (self-regulation + time management)."""
        records: list[InteractionRecord] = []
        if week not in course.assignment_weeks:
            return records
        submit_prob = (engagement
                       * (self.cfg._ASSIGN_SUBMIT_BASE + self.cfg._ASSIGN_SUBMIT_REG_WEIGHT * student.self_regulation
                          + self.cfg._ASSIGN_SUBMIT_TIME_WEIGHT * student.time_management
                          + self.cfg._ASSIGN_SUBMIT_CONSC_WEIGHT * student.personality.conscientiousness))
        rng = self._rng_for(student)
        submitted = rng.random() < submit_prob
        course_record = self._course_record(state, course.id)
        if course_record is not None:
            course_record.assignments_due += 1
        if submitted:
            quality = self._assignment_quality(student, engagement)
            is_late = rng.random() > student.time_management
            if is_late:
                quality = max(0.0, quality - self.grading_config.late_penalty)
            records.append(InteractionRecord(
                student_id=student.id, week=week, course_id=course.id,
                interaction_type="assignment_submit",
                quality_score=round(quality, 2),
                metadata={"is_late": is_late, "assignment_week": week},
            ))
            self._record_graded_item(state, quality)
            if course_record is not None:
                course_record.assignment_scores.append(quality)
            state.missed_streak_by_course[course.id] = 0
            state.memory.append({"week": week, "event_type": "assignment",
                                 "details": f"Submitted {'late ' if is_late else ''}assignment for {course.id} ({quality:.0%})",
                                 "impact": quality - 0.5})
        else:
            streak = state.missed_streak_by_course.get(course.id, 0) + 1
            state.missed_streak_by_course[course.id] = streak
            state.memory.append({"week": week, "event_type": "missed_assignment",
                                 "details": f"Missed assignment for {course.id} (streak: {streak})",
                                 "impact": self.cfg._MISSED_IMPACT})
        # The first assignment replaces any scalar override with observed history.
        state.missed_assignments_streak = max(state.missed_streak_by_course.values())
        return records

    def _sim_live_session(
        self, student: StudentPersona, state: SimulationState,
        course: Any, engagement: float, week: int,
    ) -> list[InteractionRecord]:
        """Live Sessions."""
        records: list[InteractionRecord] = []
        if not course.has_live_sessions:
            return records
        attend_prob = engagement * self.cfg._LIVE_ENG_FACTOR * student.time_management
        attend_prob *= (1.0 - student.employment_intensity * (1.0 - self.cfg._LIVE_EMPLOYED_PENALTY))
        rng = self._rng_for(student)
        if rng.random() < attend_prob:
            records.append(InteractionRecord(
                student_id=student.id, week=week, course_id=course.id,
                interaction_type="live_session",
                duration_minutes=_bounded_minutes(rng.normal(self.cfg._LIVE_DURATION_MEAN, self.cfg._LIVE_DURATION_STD)),
            ))
        return records

    def _sim_exam(
        self, student: StudentPersona, state: SimulationState,
        course: Any, engagement: float, week: int,
    ) -> list[InteractionRecord]:
        """Exams."""
        records: list[InteractionRecord] = []
        if week != course.midterm_week and week != course.final_week:
            return records
        exam_type = "midterm" if week == course.midterm_week else "final"
        take_prob = self.cfg._EXAM_TAKE_HIGH_ENG_PROB if engagement > self.cfg._EXAM_TAKE_ENG_THRESHOLD else engagement * self.cfg._EXAM_TAKE_LOW_MULTIPLIER
        rng = self._rng_for(student)
        if rng.random() < take_prob:
            exam_quality = float(np.clip(
                scale_by(self.cfg._EXAM_GPA_WEIGHT, self.inst.instructional_design_quality,
                         self.cfg._INST_QUALITY_SCALE_LOW, self.cfg._INST_QUALITY_SCALE_HIGH)
                * (student.prior_gpa / self.cfg._GPA_SCALE)
                + scale_by(self.cfg._EXAM_ENG_WEIGHT, self.inst.instructional_design_quality,
                           self.cfg._INST_QUALITY_SCALE_LOW, self.cfg._INST_QUALITY_SCALE_HIGH)
                * engagement
                + self.cfg._EXAM_EFFICACY_WEIGHT * student.self_efficacy
                + self.cfg._EXAM_REG_WEIGHT * student.self_regulation
                + self.cfg._EXAM_READING_WEIGHT * student.academic_reading_writing
                + self.cfg._EXAM_NOISE_WEIGHT * rng.normal(0.5, self.cfg._EXAM_NOISE_STD),
                0.0, 1.0
            ))
            records.append(InteractionRecord(
                student_id=student.id, week=week, course_id=course.id,
                interaction_type="exam",
                quality_score=round(exam_quality, 2),
                metadata={"exam_type": exam_type},
            ))
            self._record_graded_item(state, exam_quality)
            if exam_type == "midterm":
                if (course_record := self._course_record(state, course.id)) is not None:
                    course_record.midterm_score = exam_quality
            elif exam_type == "final":
                state.final_scores_by_course[course.id] = exam_quality
            state.memory.append({"week": week, "event_type": "exam",
                                 "details": f"{exam_type.title()} for {course.id} ({exam_quality:.0%})",
                                 "impact": exam_quality - 0.5})
        return records

    # ── ENGAGEMENT UPDATE (Protocol-dispatched + inline mechanics) ──

    def _update_engagement(self, ctx: TheoryContext) -> None:
        """Update engagement via protocol-dispatched theory deltas.

        Theory contributions are dispatched in _ENGAGEMENT_ORDER.
        Inline engine mechanics (academic outcomes, missed streak,
        exam stress) are not theory-specific and remain here.
        """
        assert ctx.student is not None
        assert ctx.state is not None
        assert ctx.records is not None
        engagement = ctx.state.current_engagement

        # Theory-contributed engagement deltas (protocol-dispatched)
        for theory in self._engagement_theories:
            engagement += theory.contribute_engagement_delta(ctx)

        # ── Inline engine mechanics (not theory-specific) ──
        for r in ctx.records:
            if r.interaction_type in ("assignment_submit", "exam"):
                if r.quality_score > self.cfg._HIGH_QUALITY_THRESHOLD:
                    engagement += self.cfg._HIGH_QUALITY_BOOST
                elif r.quality_score < self.cfg._LOW_QUALITY_THRESHOLD:
                    engagement -= self.cfg._LOW_QUALITY_PENALTY

        # Modelling assumption: charge the longest streak once on a new miss.
        if ctx.state.missed_assignments_streak >= 2 and ctx.state.missed_assignment_in(ctx.week):
            engagement -= self.cfg._MISSED_STREAK_PENALTY * min(
                ctx.state.missed_assignments_streak - 1, self.cfg._MISSED_STREAK_CAP)

        # Exam week stress (Neuroticism moderator)
        if ctx.context.get("is_exam_week"):
            engagement -= ctx.student.personality.neuroticism * self.cfg._NEUROTICISM_EXAM_FACTOR

        ctx.state.current_engagement = self._bounded_engagement(ctx.student, engagement)

    def _bounded_engagement(self, student: StudentPersona, engagement: float) -> float:
        """Apply the personal floor, then the engine bounds, after each weekly phase."""
        engagement = max(engagement, self.rovai.engagement_floor(student))
        return float(np.clip(engagement, self.cfg._ENGAGEMENT_CLIP_LO, self.cfg._ENGAGEMENT_CLIP_HI))

    def summary_statistics(
        self, states: dict[str, SimulationState], *, enrollment: dict[str, EnrollmentRecord] | None = None,
    ) -> dict[str, Any]:
        """Use the final cohort snapshot alongside last attended academic states."""
        if self.model_enrollment and enrollment is None and not states and not isinstance(states, SingleTermRoster):
            raise ValueError("Summary statistics require an enrollment snapshot with model_enrollment")
        return _summary_statistics(states, enrollment=enrollment)
