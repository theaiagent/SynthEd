"""Self-regulation buffer and engagement floor, a SynthEd construct motivated by Rovai (2003)."""
from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ...agents.persona import StudentPersona
    from .protocol import TheoryContext


class RovaiPersistence:
    """
    Self-regulation buffer and persona-based engagement floor.

    A SynthEd construct motivated by Rovai's (2003) persistence model, not a
    component of it: that model lists neither self-regulation nor disability.
    The weights below are modeling assumptions without a cited source.
    """

    _ENGAGEMENT_ORDER: int = 400  # engagement composition order

    # ── tuneable constants ──
    _REGULATION_FACTOR: float = 0.03       # self-regulation sensitivity for engagement buffer
    _FLOOR_REGULATION_WEIGHT: float = 0.15 # self-regulation weight in engagement floor
    _FLOOR_GOAL_WEIGHT: float = 0.12       # goal commitment weight in engagement floor
    _FLOOR_EFFICACY_WEIGHT: float = 0.10   # self-efficacy weight in engagement floor
    _FLOOR_AUTONOMY_WEIGHT: float = 0.08   # learner autonomy weight in engagement floor
    _FLOOR_SCALE: float = 0.50             # scale factor; max floor ~0.22 for high-resilience
    _DISABILITY_SUPPORT_THRESHOLD: float = 0.50  # support level above which disability penalty vanishes
    _DISABILITY_FLOOR_PENALTY: float = 0.40       # max floor reduction factor at zero support

    def regulation_buffer(self, student: StudentPersona) -> float:
        """
        High self-regulation students resist engagement decay.
        Returns a positive or negative adjustment to engagement.
        """
        return (student.self_regulation - 0.5) * self._REGULATION_FACTOR

    def engagement_floor(self, student: StudentPersona) -> float:
        """
        Persona-based engagement floor.

        Students with strong self-regulation, goal commitment, and self-efficacy
        have a personal floor for the individual weekly engagement update.
        This models resilience: some students persist despite adversity.
        The peer step that follows does not apply the floor and can move the recorded
        value slightly below it: in default pipeline runs (N=200, 500 and 1,000, seeds
        42, 7 and 123) for 0.4% to 1.0% of the student-weeks, by at most 0.027.
        """
        personal_floor = (
            student.self_regulation * self._FLOOR_REGULATION_WEIGHT
            + student.goal_commitment * self._FLOOR_GOAL_WEIGHT
            + student.self_efficacy * self._FLOOR_EFFICACY_WEIGHT
            + student.learner_autonomy * self._FLOOR_AUTONOMY_WEIGHT  # Moore: autonomous learners persist
        ) * self._FLOOR_SCALE  # Scale: max ~0.22 for high-resilience students

        # SynthEd assumption: inaccessible environments erode the persistence floor
        if student.disability_severity > 0 and student.institutional_support_access < self._DISABILITY_SUPPORT_THRESHOLD:
            accessibility_gap = self._DISABILITY_SUPPORT_THRESHOLD - student.institutional_support_access
            personal_floor *= (1.0 - accessibility_gap * self._DISABILITY_FLOOR_PENALTY * student.disability_severity)

        return personal_floor

    def contribute_engagement_delta(self, ctx: TheoryContext) -> float:
        """Self-regulation buffer on engagement (SynthEd construct)."""
        return self.regulation_buffer(ctx.student)
