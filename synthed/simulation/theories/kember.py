"""Kember (1989): Cost-benefit recalculation after major events."""
from __future__ import annotations

from typing import TYPE_CHECKING

import numpy as np

from ..institutional import InstitutionalConfig, scale_by

if TYPE_CHECKING:
    from ...agents.persona import StudentPersona
    from ..state import InteractionRecord, SimulationState
    from .protocol import TheoryContext

# Graded feedback is recognised by event type alone: a score of 0 is the
# strongest negative signal, not the absence of one.
_GRADED_INTERACTION_TYPES: frozenset[str] = frozenset({"assignment_submit", "exam"})

# Fixed multipliers for the tuneable opportunity cost factor.
_OC_INITIAL_MULTIPLIER = 0.5
_OC_PROGRESS_MULTIPLIER = 0.5
_OC_FAMILY_MULTIPLIER = 0.3


class KemberCostBenefit:
    """Students perform ongoing cost-benefit analysis (Kember, 1989)."""

    _ENGAGEMENT_ORDER: int = 900  # engagement composition order

    # ── tuneable constants ──
    _QUALITY_FACTOR: float = 0.04            # cost-benefit sensitivity to academic quality
    _MISSED_PENALTY: float = 0.03            # one charge per eligible week with a new miss
    _TD_PENALTY_FACTOR: float = 0.02         # Moore TD influence on perceived value
    _TEACHING_PRESENCE_FACTOR: float = 0.03  # Garrison teaching presence boost
    _COI_COMPOSITE_FACTOR: float = 0.02      # CoI composite influence on value
    _GPA_CB_FACTOR: float = 0.01             # cost-benefit sensitivity to perceived mastery
    _OC_FACTOR: float = 0.015              # opportunity cost pressure per recalculation (graded item, exam week or missed streak >= 2)
    _CLIP_LO: float = 0.05                   # cost-benefit lower bound
    _CLIP_HI: float = 0.95                   # cost-benefit upper bound

    def recalculate(
        self,
        student: StudentPersona,
        state: SimulationState,
        context: dict,
        records: list[InteractionRecord],
        avg_td: float,
        week: int | None = None,
        total_weeks: int | None = None,
        inst: InstitutionalConfig | None = None,
    ) -> None:
        """
        Recalculate cost-benefit perception after academic events.

        Triggered when graded items are submitted, during exam weeks,
        or while a missed assignment streak persists. The missed-event charge
        additionally requires a new miss in the current week, read from the
        engine's semester-local event memory. Explicit ``week`` takes precedence
        over ``context['week']``; without either, no new miss can be established.
        Past cost-benefit changes and the other recalculation inputs still apply.
        Perceived mastery anchors the return on educational investment.
        """
        # Poor performance reduces perceived cost-benefit
        recent_quality = [r.quality_score for r in records
                          if r.interaction_type in _GRADED_INTERACTION_TYPES]
        if recent_quality:
            avg_q = np.mean(recent_quality)
            effective_qf = scale_by(
                self._QUALITY_FACTOR,
                inst.instructional_design_quality if inst else 0.5,
            )  # [inst: instructional_design_quality]
            state.perceived_cost_benefit += (avg_q - 0.5) * effective_qf
        elif state.missed_assignments_streak >= 2:
            event_week = week if week is not None else context.get("week")
            if event_week is not None and any(
                event.get("event_type") == "missed_assignment"
                and event.get("week") == event_week
                for event in state.memory
            ):
                state.perceived_cost_benefit -= self._MISSED_PENALTY

        # Moore -> Kember: high transactional distance reduces perceived value
        state.perceived_cost_benefit -= (avg_td - 0.5) * self._TD_PENALTY_FACTOR

        # Garrison -> Kember: teaching presence modulates perceived value
        state.perceived_cost_benefit += (state.coi_state.teaching_presence - 0.5) * self._TEACHING_PRESENCE_FACTOR

        # CoI composite: engaged learning community = higher perceived value
        coi_composite = (
            state.coi_state.social_presence
            + state.coi_state.cognitive_presence
            + state.coi_state.teaching_presence
        ) / 3
        state.perceived_cost_benefit += (coi_composite - 0.4) * self._COI_COMPOSITE_FACTOR

        # Perceived mastery -> Kember: student's actual understanding modulates perceived value
        if state.perceived_mastery_count > 0:
            mastery = state.perceived_mastery
            state.perceived_cost_benefit += (mastery - 0.5) * self._GPA_CB_FACTOR

        # Kember (1989): opportunity cost — employment intensity × financial stress
        # Naturally zeroes out when either is low (no binary gate needed)
        if student is not None and week is not None and total_weeks is not None:
            oc_pressure = student.employment_intensity * student.financial_stress * self._OC_FACTOR
            semester_progress = week / total_weeks
            oc_pressure *= _OC_INITIAL_MULTIPLIER + _OC_PROGRESS_MULTIPLIER * semester_progress
            state.perceived_cost_benefit -= oc_pressure
            state.perceived_cost_benefit -= (
                student.family_responsibility_level * self._OC_FACTOR * _OC_FAMILY_MULTIPLIER
            )

        state.perceived_cost_benefit = float(np.clip(state.perceived_cost_benefit, self._CLIP_LO, self._CLIP_HI))

    def contribute_engagement_delta(self, ctx: TheoryContext) -> float:
        """Cost-benefit feedback on engagement (Kember, 1989)."""
        has_graded_item = any(
            r.interaction_type in _GRADED_INTERACTION_TYPES for r in ctx.records
        )
        if ctx.context.get("is_exam_week") or ctx.state.missed_assignments_streak >= 2 or has_graded_item:
            self.recalculate(ctx.student, ctx.state, ctx.context, ctx.records, ctx.avg_td,
                             week=ctx.week, total_weeks=ctx.total_weeks, inst=ctx.inst)
            return (ctx.state.perceived_cost_benefit - 0.5) * ctx.cfg._CB_FEEDBACK_FACTOR
        return 0.0
