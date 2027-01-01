"""
MultiSemesterRunner: Orchestrates multi-semester simulations with carry-over.

At each term start, the engine derives engagement from the student's
current persona by default, including on return after a gap. A numeric
engagement_recovery carries the previous value forward with a capped gain.
Between semesters, exhaustion partially recovers and peer links weaken.
With model_enrollment (the default), each registration
also accounts for pending decisions, return after a gap and removal.

The break rules are SynthEd's own modeling assumptions. Each acts on a construct
associated with an anchor, but the cited works do not state these rules:
- Tinto (1975): Social integration keeps a share of its distance from the student's
  first-term value
- Gonzalez et al. (2025): Exhaustion partially recovers during inter-semester gaps
- Kember (1989): Cost-benefit perception receives small positive adjustment
- Bäulke et al.: Dropout phase regresses by one step during the break
- Garrison et al. (2000): each presence keeps a share of its distance from the value
  a new student starts with, so a returning student is not placed below a new one
  without a reason in the student's own history
- base_dropout_risk keeps its first-term value: the erosion of integration already
  acts through the carried state and is not counted a second time in the final step
- Epstein & Axtell (1996): Peer links weaken over the break by a fixed amount;
  with default settings this removed every link in measured runs (see network_link_decay)
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, replace
from numbers import Integral
from typing import Any

import numpy as np

from ..agents.persona import StudentPersona
from ..utils.validation import is_finite_number
from .engine import SimulationEngine
from .enrollment import (
    EnrollmentConfig, EnrollmentFinalRoster, EnrollmentRecord, EnrollmentRoster, EnrollmentState, enrollment_snapshot,
)
from .state import CommunityOfInquiryState, InteractionRecord, SimulationState
from .social_network import SocialNetwork
from .theories import ExhaustionState

logger = logging.getLogger(__name__)


# ─────────────────────────────────────────────
# Configuration
# ─────────────────────────────────────────────

@dataclass(frozen=True)
class SemesterCarryOverConfig:
    """
    Configuration for inter-semester carry-over adjustments.

    All values are applied once between consecutive semesters to model
    the break period's effect on student state. Fractions, caps and absolute
    adjustments on unit scales must be finite and in [0, 1]. Phase regression
    counts whole steps from zero upwards and stops at phase zero.
    """

    # Modeling assumption without a numerical source: start from the carried
    # persona unless a numeric gain explicitly requests the old carry-over rule.
    engagement_recovery: float | None = None

    # Limit the gain from recovery without cutting engagement already above the cap.
    engagement_recovery_cap: float = 0.80

    # Share of social integration's distance from the student's first-term value that is
    # kept over the break (0 = restart at that value, 1 = carried unchanged). Assumption.
    # Earlier versions multiplied the value itself, which moved it toward zero
    social_integration_decay: float = 0.70

    # Amount subtracted from each peer-link strength (not a percentage). Links left
    # below 0.01 are removed; at the break, measured default runs (N=200, seeds 42, 7
    # and 123) had strengths of at most 0.08
    network_link_decay: float = 0.30

    # Dropout phase regresses by this many steps over the break (assumption)
    dropout_phase_regression: int = 1

    # Exhaustion recovery factor (0-1, fraction of exhaustion removed; assumption)
    exhaustion_recovery: float = 0.60

    # Small positive cost-benefit adjustment over the break (assumption)
    cost_benefit_recovery: float = 0.03

    # Prior GPA blending: weight given to earned GPA vs. original prior_gpa
    # (0 = keep original, 1 = fully replace with earned GPA)
    prior_gpa_blend_alpha: float = 0.6

    # Bean & Metzner: coping skill retention across semester break
    coping_retention: float = 0.70

    # Community of Inquiry: share of each presence's distance from the value of a new
    # student that is kept over the break (0 = restart at that value, 1 = carried
    # unchanged). Assumptions. Earlier versions multiplied the presences themselves
    # by these numbers, which moved them toward zero
    coi_social_retention: float = 0.60
    coi_cognitive_retention: float = 0.70
    coi_teaching_retention: float = 0.80

    def __post_init__(self) -> None:
        for name in (
            "engagement_recovery", "engagement_recovery_cap", "social_integration_decay",
            "network_link_decay", "exhaustion_recovery", "cost_benefit_recovery",
            "prior_gpa_blend_alpha", "coping_retention",
            "coi_social_retention", "coi_cognitive_retention", "coi_teaching_retention",
        ):
            value = getattr(self, name)
            if name == "engagement_recovery" and value is None:
                continue
            if isinstance(value, np.timedelta64) or not is_finite_number(value) or not 0.0 <= value <= 1.0:
                raise ValueError(f"{name} must be a finite number between 0 and 1")
        if self.engagement_recovery is None and self.engagement_recovery_cap != type(self).engagement_recovery_cap:
            raise ValueError("A custom engagement_recovery_cap requires a numeric engagement_recovery")
        steps = self.dropout_phase_regression
        if not isinstance(steps, Integral) or isinstance(steps, (bool, np.timedelta64)) or steps < 0:
            raise ValueError("dropout_phase_regression must be a nonnegative integer")


# ─────────────────────────────────────────────
# Result containers
# ─────────────────────────────────────────────

@dataclass
class SemesterResult:
    """Result from a single semester's simulation run."""
    semester_index: int
    records: list[InteractionRecord]
    states: dict[str, SimulationState]
    network: SocialNetwork
    # Covers the original cohort. Only actual entrants have academic states.
    enrollment: dict[str, EnrollmentRecord] | None = None


@dataclass(frozen=True)
class SemesterInterimReport:
    """Progress report generated after each semester when a target range is set.

    ``final_range_position`` compares current dropout with the requested
    end-of-run range. It can move in either direction with returns.
    ``cumulative_dropout_rate`` retains its original ever-left meaning.
    """
    semester: int
    cumulative_dropout_rate: float
    target_range: tuple[float, float] | None
    final_range_position: str  # "below", "within" or "above"
    dropout_rate: float | None = None


@dataclass
class MultiSemesterResult:
    """Aggregated result from all semesters."""
    semester_results: list[SemesterResult]
    all_records: list[InteractionRecord]
    final_states: dict[str, SimulationState]
    final_network: SocialNetwork
    interim_reports: list[SemesterInterimReport]

    @property
    def engagement_histories(self) -> dict[str, list[float]]:
        """Concatenate observed terms for validation without changing theory state."""
        histories: dict[str, list[float]] = {}
        for semester in self.semester_results:
            for sid, state in semester.states.items():
                histories.setdefault(sid, []).extend(state.weekly_engagement_history)
        return histories


# ─────────────────────────────────────────────
# Runner
# ─────────────────────────────────────────────

class MultiSemesterRunner:
    """
    Orchestrates sequential semester simulations with inter-semester carry-over.

    For each semester:
    1. Run SimulationEngine.run() with the active student population
    2. Collect records and tag them with semester metadata
    3. Apply carry-over to continuing students
    4. With model_enrollment, resolve absences, returns and removal
    5. Pass adjusted state into the next semester

    The single-semester case (n_semesters=1) is never routed here;
    pipeline.py calls engine.run() directly for that case.

    ``weeks_per_semester`` stops each semester after that many weeks of the
    environment's calendar; it does not define a shorter term. The
    unavoidable-withdrawal probability, the withdrawal-deadline week and the course
    calendar still follow ``environment.total_weeks``. To simulate a shorter term, set
    ``ODLEnvironment(total_weeks=...)`` with courses that fit it.
    """

    def __init__(
        self,
        engine: SimulationEngine,
        n_semesters: int,
        weeks_per_semester: int | None = None,
        carry_over: SemesterCarryOverConfig | None = None,
        target_dropout_range: tuple[float, float] | None = None,
        *,
        enrollment_config: EnrollmentConfig | None = None,
    ):
        if n_semesters < 2:
            raise ValueError(
                f"MultiSemesterRunner requires n_semesters >= 2, got {n_semesters}"
            )
        if enrollment_config is not None and not isinstance(enrollment_config, EnrollmentConfig):
            raise TypeError("enrollment_config must be an EnrollmentConfig or None")
        self.engine = engine
        self.n_semesters = n_semesters
        self.weeks_per_semester = weeks_per_semester or engine.env.total_weeks
        self.carry_over = carry_over or SemesterCarryOverConfig()
        self.target_dropout_range = target_dropout_range
        self.enrollment_config = EnrollmentConfig() if enrollment_config is None else enrollment_config

    def run(
        self, students: list[StudentPersona],
    ) -> MultiSemesterResult:
        """
        Execute multi-semester simulation.

        Returns:
            MultiSemesterResult with per-semester and aggregated data.
        """
        if self.engine.model_enrollment:
            if self.weeks_per_semester != self.engine.env.total_weeks:
                raise ValueError("model_enrollment requires complete semesters between registrations")
        semester_results: list[SemesterResult] = []
        all_records: list[InteractionRecord] = []
        interim_reports: list[SemesterInterimReport] = []
        total_students = len(students)

        active_students = list(students)
        social_start = {s.id: s.social_integration for s in students}
        registration = _Registration(active_students, self.enrollment_config) if self.engine.model_enrollment else None
        state_overrides: dict[str, dict[str, Any]] | None = None
        network: SocialNetwork | None = None

        for sem_idx in range(self.n_semesters):
            semester_num = sem_idx + 1
            week_offset = sem_idx * self.weeks_per_semester

            logger.info(
                "  Semester %d/%d: %d active students, week offset %d",
                semester_num, self.n_semesters, len(active_students), week_offset,
            )

            # Run this semester
            records, states, sem_network = self.engine.run(
                active_students,
                weeks=self.weeks_per_semester,
                initial_state_overrides=state_overrides,
                initial_network=network,
                week_offset=week_offset,
            )

            # Offset week numbers and tag with semester metadata
            for record in records:
                record.week += week_offset
                record.metadata["semester"] = semester_num

            enrollment = None
            if registration is not None:
                previous = semester_results[-1] if semester_results else None
                enrollment = enrollment_snapshot(states, previous, config=self.enrollment_config)

            # Finalize only this term's states. Reading a snapshot never rewrites history.
            for state in states.values():
                if state.dropout_week is not None:
                    state.dropout_week += week_offset
                if enrollment is not None:
                    assert isinstance(state, EnrollmentState)
                    state.enrollment = enrollment[state.student_id]

            semester_results.append(SemesterResult(
                semester_index=sem_idx,
                records=list(records),
                states=EnrollmentRoster(states) if self.engine.model_enrollment else dict(states),
                network=sem_network.snapshot(),
                enrollment=enrollment,
            ))
            all_records.extend(records)

            # Compute interim report when a target range is configured
            if self.target_dropout_range is not None:
                interim = _build_interim_report(
                    semester_num, semester_results, total_students,
                    self.target_dropout_range,
                )
                interim_reports.append(interim)
                assert interim.dropout_rate is not None  # Populated for both registration policies.
                logger.info(
                    "  Semester %d interim: current dropout %.1f%% — %s the range "
                    "for the end of the run",
                    semester_num,
                    interim.dropout_rate * 100,
                    interim.final_range_position,
                )

            # After the last semester, no carry-over needed
            if sem_idx == self.n_semesters - 1:
                break

            # Apply carry-over for next semester
            coi_start = self._new_student_coi()
            if registration is not None and enrollment is not None:
                active_students = registration.continuing(active_students, states, enrollment)
            active_students, state_overrides, network = self._apply_carry_over(
                active_students, states, sem_network, self.carry_over, coi_start=coi_start,
                social_start=social_start,
            )
            if registration is not None and enrollment is not None:
                registration.resolve_absences(
                    enrollment, active_students, state_overrides, self.carry_over, coi_start, social_start,
                )

            logger.info(
                "  Carry-over: %d students continuing to semester %d",
                len(active_students), semester_num + 1,
            )

        # Build final aggregated states: include ALL students across semesters.
        # Each entry is the last attended term. Registration history is separate.
        final_states: dict[str, SimulationState] = EnrollmentFinalRoster() if self.engine.model_enrollment else {}
        for sem_result in semester_results:
            for sid, state in sem_result.states.items():
                final_states[sid] = state
        final_network = sem_network

        return MultiSemesterResult(
            semester_results=semester_results,
            all_records=all_records,
            final_states=final_states,
            final_network=final_network,
            interim_reports=interim_reports,
        )

    def _new_student_coi(self) -> CommunityOfInquiryState:
        """Presences a new student of this institution starts with (see ``engine.run``)."""
        return CommunityOfInquiryState(
            teaching_presence=self.engine.inst.teaching_presence_baseline)

    @staticmethod
    def _apply_carry_over(
        students: list[StudentPersona],
        states: dict[str, SimulationState],
        network: SocialNetwork,
        config: SemesterCarryOverConfig,
        coi_start: CommunityOfInquiryState | None = None,
        social_start: dict[str, float] | None = None,
    ) -> tuple[list[StudentPersona], dict[str, dict[str, Any]], SocialNetwork]:
        """
        Apply inter-semester carry-over adjustments.

        Args:
            coi_start: Presences of a new student, toward which the carried presences
                move. ``None`` uses the defaults of ``CommunityOfInquiryState``.
            social_start: First-term social integration by student id. ``None`` uses
                the given students, which is right only at the first break.

        Returns:
            Tuple of (new student list, state overrides dict, carried-over network).
        """
        surviving_students: list[StudentPersona] = []
        overrides: dict[str, dict[str, Any]] = {}

        for student in students:
            state = states.get(student.id)
            if state is None:
                continue

            # Filter out permanently dropped students (Bäulke phase 5)
            # or students who withdrew due to unavoidable life events
            if state.dropout_phase >= 5 or state.withdrawal_reason is not None:
                continue

            # Create carry-over persona (immutable: use dataclasses.replace)
            new_persona = _create_carry_over_persona(student, state, config, (social_start or {}).get(student.id))
            surviving_students.append(new_persona)

            # Build state overrides for the next semester's initialization
            overrides[student.id] = _build_state_overrides(state, config, coi_start)

        # Decay network links for the inter-semester gap
        # (absolute subtraction, larger than the weekly one: models the break period)
        carried_network = network  # reuse the same network object
        carried_network.decay_links(decay_rate=config.network_link_decay)

        return surviving_students, overrides, carried_network


class _Registration:
    """Registration decisions for one run. No academic state is created for a gap."""

    def __init__(self, students: list[StudentPersona], config: EnrollmentConfig):
        self.config = config
        self.order = {s.id: i for i, s in enumerate(students)}
        self.away: dict[str, tuple[StudentPersona, SimulationState]] = {}

    def continuing(
        self, students: list[StudentPersona], states: dict[str, SimulationState],
        enrollment: dict[str, EnrollmentRecord],
    ) -> list[StudentPersona]:
        """Separate new absences before the ordinary break for continuing students."""
        continuing = []
        for student in students:
            sid = student.id
            record = enrollment[sid]
            state = states[sid]
            if record.starts_absence(state):
                self.away[sid] = student, state
            elif record.status == "enrolled":
                continuing.append(student)
        return continuing

    def resolve_absences(
        self, enrollment: dict[str, EnrollmentRecord], entrants: list[StudentPersona],
        overrides: dict[str, dict[str, Any]], carry: SemesterCarryOverConfig,
        coi_start: CommunityOfInquiryState, social_start: dict[str, float],
    ) -> None:
        """Recover once per full term away. A return prevents the next miss."""
        waiting = {}
        for sid, (student, state) in self.away.items():
            record = enrollment[sid]
            if record.status == "removed":
                continue
            if record.status == "not_registered":
                student = _create_carry_over_persona(student, state, carry, social_start[sid])
                changes = _build_state_overrides(state, carry, coi_start)
                if student.perceived_cost_benefit > self.config.return_threshold:
                    changes["dropout_phase"] = 0
                    overrides[sid] = changes
                    entrants.append(student)
                    continue
                # Keep recovery separate from the last term's graded state.
                state = replace(
                    state, academic_integration=student.academic_integration,
                    social_integration=student.social_integration,
                    perceived_cost_benefit=student.perceived_cost_benefit, **changes,
                )
            waiting[sid] = student, state
        self.away = waiting
        entrants.sort(key=lambda s: self.order[s.id])


# ─────────────────────────────────────────────
# Pure helper functions (no mutation)
# ─────────────────────────────────────────────

def _create_carry_over_persona(
    original: StudentPersona,
    state: SimulationState,
    config: SemesterCarryOverConfig,
    social_start: float | None = None,
) -> StudentPersona:
    """
    Create a new StudentPersona for the next semester using dataclasses.replace().

    Carries forward evolved integration values while keeping
    immutable traits (personality, demographics) unchanged. ``base_dropout_risk``
    keeps the value of ``original``, and so the value of the first term.
    """
    # Social integration moves back toward the student's first-term value (assumption)
    if social_start is None:
        social_start = original.social_integration
    new_social_integration = float(np.clip(
        social_start + config.social_integration_decay * (state.social_integration - social_start),
        0.01, 0.95,
    ))

    # Academic integration carries forward directly
    new_academic_integration = float(np.clip(
        state.academic_integration, 0.01, 0.95,
    ))

    # Cost-benefit gets small positive adjustment (assumption)
    new_cost_benefit = float(np.clip(
        state.perceived_cost_benefit + config.cost_benefit_recovery,
        0.01, 0.95,
    ))

    # Prior GPA blending: earned performance anchors future quality formulas
    if state.gpa_count > 0:
        new_prior_gpa = float(np.clip(
            config.prior_gpa_blend_alpha * state.cumulative_gpa
            + (1.0 - config.prior_gpa_blend_alpha) * original.prior_gpa,
            0.0, 4.0,
        ))
    else:
        new_prior_gpa = original.prior_gpa

    return replace(
        original,
        academic_integration=new_academic_integration,
        social_integration=new_social_integration,
        perceived_cost_benefit=new_cost_benefit,
        prior_gpa=round(new_prior_gpa, 2),
        # replace() recomputes the derived attributes from the carried integration
        # values; the dropout risk keeps the value the student enrolled with
        _held_dropout_risk=original.base_dropout_risk,
    )


def _build_state_overrides(
    state: SimulationState,
    config: SemesterCarryOverConfig,
    coi_start: CommunityOfInquiryState | None = None,
) -> dict[str, Any]:
    """
    Build a dict of state attribute overrides for the next semester.

    These overrides are applied after SimulationEngine initializes states
    from persona attributes, allowing evolved values to carry forward.
    ``coi_start`` holds the presences of a new student; ``None`` uses the
    defaults of ``CommunityOfInquiryState``.
    """
    start = coi_start if coi_start is not None else CommunityOfInquiryState()
    # Subtract in Python integers so unsigned step counts cannot wrap below zero.
    new_dropout_phase = max(0, state.dropout_phase - int(config.dropout_phase_regression))

    # Exhaustion partially recovers (assumption)
    new_exhaustion_level = float(np.clip(
        state.exhaustion.exhaustion_level * (1.0 - config.exhaustion_recovery),
        0.0, 1.0,
    ))

    # CoI state resets partially (new semester, new course interactions): each
    # presence keeps a share of its distance from the value of a new student
    # The result lies between the two values, so the limits are those of a presence
    # and not the narrower ones of the weekly update.
    coi = state.coi_state
    new_social_presence = float(np.clip(
        start.social_presence
        + config.coi_social_retention * (coi.social_presence - start.social_presence),
        0.0, 1.0,
    ))
    new_cognitive_presence = float(np.clip(
        start.cognitive_presence
        + config.coi_cognitive_retention * (coi.cognitive_presence - start.cognitive_presence),
        0.0, 1.0,
    ))
    new_teaching_presence = float(np.clip(
        start.teaching_presence
        + config.coi_teaching_retention * (coi.teaching_presence - start.teaching_presence),
        0.0, 1.0,
    ))

    # Build new nested objects (immutable creation, no mutation)
    new_exhaustion = ExhaustionState(
        exhaustion_level=new_exhaustion_level,
        recovery_capacity=state.exhaustion.recovery_capacity,
    )
    new_coi = CommunityOfInquiryState(
        social_presence=new_social_presence,
        cognitive_presence=new_cognitive_presence,
        teaching_presence=new_teaching_presence,
    )

    overrides: dict[str, Any] = {
        "dropout_phase": new_dropout_phase,
        "has_dropped_out": False,
        "dropout_week": None,
        "withdrawal_reason": None,
        "missed_assignments_streak": 0,
        "weekly_engagement_history": [],
        "memory": [],
        "exhaustion": new_exhaustion,
        "coi_state": new_coi,
        # Both grade tracks retain the same graded-item history across semesters.
        "cumulative_gpa": state.cumulative_gpa,
        "gpa_points_sum": state.gpa_points_sum,
        "gpa_count": state.gpa_count,
        "perceived_mastery_sum": state.perceived_mastery_sum,
        "perceived_mastery_count": state.perceived_mastery_count,
        # Coping skill partially retained across break (Bean & Metzner)
        "coping_factor": float(np.clip(
            state.coping_factor * config.coping_retention,
            0.0, 0.5,
        )),
    }
    if config.engagement_recovery is not None:
        overrides["current_engagement"] = float(np.clip(
            state.current_engagement + config.engagement_recovery,
            0.01, max(config.engagement_recovery_cap, state.current_engagement),
        ))
    return overrides


def _build_interim_report(
    semester_num: int,
    semester_results: list[SemesterResult],
    total_students: int,
    target_range: tuple[float, float],
) -> SemesterInterimReport:
    """Compare the observed status at semester close with the final target."""
    snapshot = semester_results[-1].enrollment if semester_results else None
    if snapshot is not None:
        current = sum(row.status != "enrolled" for row in snapshot.values())
        ever = sum(row.ever_left for row in snapshot.values())
    else:
        current = ever = len({sid for term in semester_results for sid, state in term.states.items()
                              if state.has_dropped_out})
    rate = current / total_students if total_students else 0.0
    lo, hi = target_range

    if rate < lo:
        position = "below"
    elif rate > hi:
        position = "above"
    else:
        position = "within"

    return SemesterInterimReport(
        semester=semester_num,
        cumulative_dropout_rate=ever / total_students if snapshot and total_students else round(rate, 4),
        dropout_rate=rate,
        target_range=target_range,
        final_range_position=position,
    )
