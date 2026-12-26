"""
SocialNetwork: Emergent peer network for agent-based social simulation.

Motivated by the bottom-up approach of Epstein & Axtell (1996); the rules and
constants below are SynthEd's own:
- Bottom-up network formation through shared activity (forum co-posting)
- Local averaging rule for peer influence on engagement
- Dropout contagion through network neighborhoods
- Emergent social stratification as a collective property
"""

from __future__ import annotations

from dataclasses import dataclass
from math import ulp
from typing import Any

from .enrollment import require_legacy_states

_PEER_PULL_FACTOR = 0.1
_DROPOUT_CONTAGION_PENALTY = 0.02


@dataclass(frozen=True)
class PeerLink:
    """A single edge in the peer network: strength + link type."""
    strength: float = 0.1   # 0-1; aggregated influence weight
    link_types: frozenset[str] = frozenset({"forum"})  # forum, live_session


class SocialNetwork:
    """
    Emergent social structure from agent interactions.

    Students form connections through shared forum activity and live sessions.
    Connections carry peer influence on engagement and the engagement penalty
    from neighbors in advanced dropout phases. The number of connections also
    raises social integration and CoI social presence.

    Edges are stored as source → {target → PeerLink}, where each PeerLink
    tracks aggregated strength and the set of link types that formed the bond.
    """

    _MAX_DEGREE: int = 25  # hard cap on unique neighbors per node
    # Numerical allowance used to size the effect in #229, at unit strength.
    _DECAY_REL_TOL: float = 1e-12

    def __init__(self) -> None:
        self._link_count: int = 0
        self._adjacency: dict[str, dict[str, PeerLink]] = {}

    def snapshot(self) -> SocialNetwork:
        """Return an independent copy; frozen PeerLink objects are shared."""
        copied = SocialNetwork()
        copied._link_count = self._link_count
        copied._adjacency = {
            source: dict(neighbors) for source, neighbors in self._adjacency.items()
        }
        return copied

    def add_link(
        self, source_id: str, target_id: str,
        strength: float = 0.1, link_type: str = "forum",
    ) -> None:
        """Add or strengthen a directed link, tracking link type."""
        self._link_count += 1
        if self._can_link(source_id, target_id):
            self._store_link(source_id, target_id, strength, link_type)

    def add_mutual_link(
        self, first_id: str, second_id: str, strength: float, link_type: str,
    ) -> None:
        """Count both attempts but update neither direction if either would exceed the cap."""
        if first_id == second_id:
            raise ValueError("A mutual link requires two distinct students")
        self._link_count += 2
        if self._can_link(first_id, second_id) and self._can_link(second_id, first_id):
            self._store_link(first_id, second_id, strength, link_type)
            self._store_link(second_id, first_id, strength, link_type)

    def _can_link(self, source_id: str, target_id: str) -> bool:
        neighbors = self._adjacency.get(source_id, {})
        return len(neighbors) < self._MAX_DEGREE or target_id in neighbors

    def _store_link(
        self, source_id: str, target_id: str, strength: float, link_type: str,
    ) -> None:
        neighbors = self._adjacency.setdefault(source_id, {})
        existing = neighbors.get(target_id)
        if existing is not None:
            # Strengthening existing links is always allowed
            neighbors[target_id] = PeerLink(
                strength=min(existing.strength + strength, 1.0),
                link_types=existing.link_types | {link_type},
            )
        else:
            neighbors[target_id] = PeerLink(
                strength=strength,
                link_types=frozenset({link_type}),
            )

    def decay_links(self, decay_rate: float = 0.02, min_strength: float = 0.01) -> int:
        """
        Decay all link strengths by decay_rate. Keep links at min_strength.
        Returns count of removed links.
        """
        # Scale accumulated roundoff to the target. For a zero target the
        # final subtraction is between two values close to the decay amount.
        tolerance = self._DECAY_REL_TOL * (min_strength or decay_rate)
        removed = 0
        for source_id in list(self._adjacency.keys()):
            neighbors = self._adjacency[source_id]
            to_remove = []
            for target_id, link in neighbors.items():
                new_strength = link.strength - decay_rate
                if link.strength > min_strength and decay_rate > 0 and (new_strength > 0 or min_strength == 0):
                    # Cancellation can cost one representable step of the input
                    # even when the minimum is tiny. Keep decay steps distinct.
                    roundoff = min(max(tolerance, ulp(link.strength)), decay_rate / 2)
                    if abs(new_strength - min_strength) <= roundoff:
                        new_strength = min_strength
                if new_strength < min_strength or (link.strength == min_strength and decay_rate > 0):
                    to_remove.append(target_id)
                    removed += 1
                else:
                    neighbors[target_id] = PeerLink(
                        strength=new_strength,
                        link_types=link.link_types,
                    )
            for tid in to_remove:
                del neighbors[tid]
            if not neighbors:
                del self._adjacency[source_id]
        return removed

    def get_neighbors(self, student_id: str) -> list[str]:
        """Return IDs of all peers connected to this student."""
        return list(self._adjacency.get(student_id, {}).keys())

    def get_link(self, source_id: str, target_id: str) -> PeerLink | None:
        """Return the PeerLink between two students, or None."""
        return self._adjacency.get(source_id, {}).get(target_id)

    def get_degree(self, student_id: str) -> int:
        """Return the number of unique peers connected to this student."""
        return len(self._adjacency.get(student_id, {}))

    def peer_influence(
        self, student_id: str, states: dict[str, Any],
        attribute: str = "current_engagement",
    ) -> float:
        """
        Calculate peer influence on a given attribute.

        Local averaging rule weighted by link strength (SynthEd construct).
        Returns influence delta (can be positive or negative).
        """
        neighbors = self._adjacency.get(student_id, {})
        if not neighbors:
            return 0.0

        weighted_sum = 0.0
        weight_total = 0.0
        for nid, link in neighbors.items():
            state = states.get(nid)
            if state is not None:
                val = getattr(state, attribute, None)
                if val is not None:
                    weighted_sum += val * link.strength
                    weight_total += link.strength

        if weight_total == 0:
            return 0.0

        peer_mean = weighted_sum / weight_total
        own_state = states.get(student_id)
        if own_state is None:
            return 0.0
        own_val = getattr(own_state, attribute, 0.5)
        return (peer_mean - own_val) * _PEER_PULL_FACTOR

    def dropout_contagion(
        self, student_id: str, states: dict[str, Any],
    ) -> float:
        """
        Dropout contagion through neighbors (SynthEd construct).

        Returns additional engagement penalty based on proportion of
        neighbors in advanced dropout phases (4 or 5).
        """
        neighbors = self._adjacency.get(student_id, {})
        if not neighbors:
            return 0.0

        dropout_neighbors = sum(
            1 for nid in neighbors
            if nid in states and getattr(states[nid], "dropout_phase", 0) >= 4
        )
        if dropout_neighbors == 0:
            return 0.0

        proportion = dropout_neighbors / len(neighbors)
        return proportion * _DROPOUT_CONTAGION_PENALTY

    def network_statistics(self, states: dict[str, Any]) -> dict[str, Any]:
        """
        Summarise the network over every student in ``states``.

        The population is every student in ``states`` plus any student that
        appears in a link. A student's degree is the size of its own link
        list, the value exported as ``network_degree``; ``mean_degree``,
        ``max_degree`` and ``isolates`` (degree 0) use it over the whole
        population, so a student listed only by others is still an isolate.
        ``unique_edges``, ``link_type_distribution`` and
        ``dropout_neighbor_overlap`` count a connected pair once, whether
        the link is stored in one direction or in both.
        ``total_link_events`` counts attempts since the network was created,
        one per direction, including attempts that strengthened a link
        and attempts refused by the degree cap. An empty network
        returns the same keys.
        """
        require_legacy_states(states)
        population = set(states)
        pair_types: dict[frozenset[str], set[str]] = {}
        for source_id, targets in self._adjacency.items():
            population.add(source_id)
            for target_id, link in targets.items():
                population.add(target_id)
                pair = frozenset((source_id, target_id))
                pair_types.setdefault(pair, set()).update(link.link_types)

        degrees = [self.get_degree(sid) for sid in population]
        dropout_ids = {
            sid for sid in population
            if getattr(states.get(sid), "has_dropped_out", False)
        }
        link_type_counts: dict[str, int] = {}
        for link_types in pair_types.values():
            for link_type in link_types:
                link_type_counts[link_type] = link_type_counts.get(link_type, 0) + 1

        return {
            "total_nodes": len(population),
            "total_link_events": self._link_count,
            "unique_edges": len(pair_types),
            "mean_degree": sum(degrees) / len(degrees) if degrees else 0.0,
            "max_degree": max(degrees, default=0),
            "isolates": sum(1 for d in degrees if d == 0),
            "link_type_distribution": dict(sorted(link_type_counts.items())),
            "dropout_neighbor_overlap": sum(1 for pair in pair_types if pair <= dropout_ids),
        }
