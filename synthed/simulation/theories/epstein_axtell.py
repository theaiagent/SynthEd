"""Peer influence and contagion, SynthEd constructs motivated by Epstein & Axtell (1996)."""
from __future__ import annotations

from itertools import combinations
from typing import TYPE_CHECKING

import numpy as np

if TYPE_CHECKING:
    from ...agents.persona import StudentPersona
    from ..engine_config import EngineConfig
    from ..state import InteractionRecord, SimulationState
    from ..social_network import SocialNetwork
    from .protocol import TheoryContext


class EpsteinAxtellPeerInfluence:
    """Peer network, engagement contagion and dropout contagion.

    SynthEd constructs in the spirit of agent-based social simulation (Epstein &
    Axtell, 1996), not rules taken from the book. The constants are modeling
    assumptions without a cited source.
    """

    _PHASE_ORDER: int = 40

    # ── tuneable constants ──
    _FORUM_LINK_WEIGHT: float = 0.05         # tie strength from co-posting in a forum
    _LIVE_LINK_WEIGHT: float = 0.03          # tie strength from co-attending live session
    _SOCIAL_DEGREE_FACTOR: float = 0.003     # social integration boost per network degree
    _SOCIAL_DEGREE_CAP: float = 0.02         # max social integration boost from peers
    _ENGAGEMENT_CLIP_LO: float = 0.01        # engagement lower bound
    _ENGAGEMENT_CLIP_HI: float = 0.99        # engagement upper bound
    _SOCIAL_CLIP_HI: float = 0.80            # social integration upper bound
    _SAMPLING_THRESHOLD: int = 40            # group size above which we sample peers
    _DEGREE_CAP_PER_ACTIVITY: int = 20       # max peers sampled per activity type

    def _link_group(
        self,
        members: list[str],
        network: SocialNetwork,
        weight: float,
        link_type: str,
        rng: np.random.Generator | None,
    ) -> None:
        """Link members of a co-activity group, sampling for large groups."""
        # Preserve encounter order: UUID labels and hash randomization must not
        # change which students receive the seeded random peer selections.
        unique = list(dict.fromkeys(members))
        n = len(unique)
        if rng is None:
            for first, second in combinations(unique, 2):
                network.add_mutual_link(first, second, weight, link_type)
            return

        if n < self._SAMPLING_THRESHOLD:
            proposals = list(combinations(unique, 2))
        else:
            proposals = []
            k = min(self._DEGREE_CAP_PER_ACTIVITY, n - 1)
            for m in unique:
                others = [o for o in unique if o != m]
                sampled = rng.choice(others, size=k, replace=False)
                proposals.extend((m, peer) for peer in sampled)

        # In encounter order the first 26 students can fill each other's lists
        # before anyone else gets a turn. Only draw a priority when places can run out.
        group = set(unique)
        if any(n - 1 + len(set(network.get_neighbors(sid)) - group) > network._MAX_DEGREE
               for sid in unique):
            rng.shuffle(proposals)
        for first, second in proposals:
            network.add_mutual_link(first, second, weight, link_type)

    def update_network(
        self,
        week: int,
        week_records: dict[str, list[InteractionRecord]],
        network: SocialNetwork,
        rng: np.random.Generator | None = None,
    ) -> None:
        """
        Form/strengthen links based on co-activity.
        Students who post in the same forum in the same week form weak ties.
        """
        # Group forum posters by course
        course_posters: dict[str, list[str]] = {}
        for sid, records in week_records.items():
            for r in records:
                if r.interaction_type == "forum_post":
                    course_posters.setdefault(r.course_id, []).append(sid)

        for _course_id, posters in course_posters.items():
            self._link_group(posters, network, self._FORUM_LINK_WEIGHT, "forum", rng)

        # Live session co-attendance also forms ties
        course_live: dict[str, list[str]] = {}
        for sid, records in week_records.items():
            for r in records:
                if r.interaction_type == "live_session":
                    course_live.setdefault(r.course_id, []).append(sid)

        for _course_id, attendees in course_live.items():
            self._link_group(attendees, network, self._LIVE_LINK_WEIGHT, "live_session", rng)

    def apply_peer_influence(
        self,
        student: StudentPersona,
        state: SimulationState,
        states: dict[str, SimulationState],
        network: SocialNetwork,
        *,
        cfg: EngineConfig | None = None,
    ) -> None:
        """
        Peer contagion effects.

        Three influence channels:
        1. Engagement contagion: peers pull engagement toward local mean
        2. Dropout contagion: peers in dropout phases increase risk
        3. Social integration reinforcement via peer connection
        """
        # The calibration runner sets explicit overrides on the instance.
        # Keep that validated pair together, including for a one-sided override.
        if cfg is None or "_ENGAGEMENT_CLIP_LO" in vars(self) or "_ENGAGEMENT_CLIP_HI" in vars(self):
            lo, hi = self._ENGAGEMENT_CLIP_LO, self._ENGAGEMENT_CLIP_HI
        else:
            lo, hi = cfg._ENGAGEMENT_CLIP_LO, cfg._ENGAGEMENT_CLIP_HI

        # Engagement contagion
        eng_influence = network.peer_influence(student.id, states, "current_engagement")
        state.current_engagement = float(np.clip(state.current_engagement + eng_influence, lo, hi))

        # Dropout contagion
        contagion_penalty = network.dropout_contagion(student.id, states)
        if contagion_penalty > 0:
            state.current_engagement = float(np.clip(state.current_engagement - contagion_penalty, lo, hi))

        # Peer connection reinforces social integration (Tinto via ABSS)
        degree = network.get_degree(student.id)
        if degree > 0:
            state.social_integration = float(np.clip(
                state.social_integration + min(degree * self._SOCIAL_DEGREE_FACTOR, self._SOCIAL_DEGREE_CAP),
                self._ENGAGEMENT_CLIP_LO, self._SOCIAL_CLIP_HI
            ))

    def on_network_step(self, ctx: TheoryContext) -> None:
        """Protocol dispatch: Phase 2 collective network update."""
        self.update_network(ctx.week, ctx.week_records_by_student, ctx.network, rng=ctx.rng)

    def on_post_peer_step(self, ctx: TheoryContext) -> None:
        """Protocol dispatch: Phase 2 per-student peer influence."""
        self.apply_peer_influence(ctx.student, ctx.state, ctx.all_states, ctx.network, cfg=ctx.cfg)
