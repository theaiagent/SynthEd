"""Shared engagement decline over the weeks of a simulation run."""
from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .theories.protocol import TheoryContext


class SharedEngagementDecline:
    """Modeling assumption without an empirical source, separate from integration."""

    _ENGAGEMENT_ORDER: int = 150  # After Tinto integration, before Bean and Metzner pressure.

    def contribute_engagement_delta(self, ctx: TheoryContext) -> float:
        """Count all prior calendar weeks, including terms spent away."""
        elapsed = ctx.week_offset + ctx.week - 1
        attenuation = 1.0 / (1.0 + ctx.cfg._DECAY_DAMPING_FACTOR * elapsed ** 0.5)
        return -ctx.cfg._TINTO_DECAY_BASE * attenuation
