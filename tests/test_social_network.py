"""Tests for SocialNetwork."""

import pytest

from synthed.simulation.social_network import SocialNetwork
from synthed.simulation.state import SimulationState


class TestSocialNetwork:
    def test_add_link_creates_connection(self):
        net = SocialNetwork()
        net.add_link("a", "b", strength=0.5)
        assert "b" in net.get_neighbors("a")

    def test_add_link_strengthens_existing(self):
        net = SocialNetwork()
        net.add_link("a", "b", strength=0.3)
        net.add_link("a", "b", strength=0.2)
        link = net.get_link("a", "b")
        assert link is not None
        assert abs(link.strength - 0.5) < 1e-9

    def test_get_degree_counts_unique_neighbors(self):
        net = SocialNetwork()
        net.add_link("a", "b")
        net.add_link("a", "c")
        net.add_link("a", "d")
        assert net.get_degree("a") == 3

    def test_peer_influence_pulls_toward_mean(self):
        net = SocialNetwork()
        net.add_link("a", "b", strength=0.5)
        net.add_link("a", "c", strength=0.5)
        states = {
            "a": SimulationState(student_id="a", current_engagement=0.3),
            "b": SimulationState(student_id="b", current_engagement=0.8),
            "c": SimulationState(student_id="c", current_engagement=0.8),
        }
        influence = net.peer_influence("a", states)
        # peer mean is 0.8, own is 0.3, pull should be positive
        assert influence > 0

    def test_decay_links_removes_weak(self):
        net = SocialNetwork()
        net.add_link("a", "b", strength=0.03)
        removed = net.decay_links(decay_rate=0.02, min_strength=0.02)
        assert removed == 1
        assert net.get_degree("a") == 0

    @pytest.mark.parametrize(("link_type", "strength", "decays_to_minimum"), [
        ("live_session", 0.03, 1),
        ("forum", 0.05, 2),
        ("live_session", 0.09, 4),
        ("forum", 0.99, 49),
    ])
    def test_decay_keeps_links_at_the_minimum(self, link_type, strength, decays_to_minimum):
        net = SocialNetwork()
        net.add_link("a", "b", strength=strength, link_type=link_type)
        for _ in range(decays_to_minimum):
            assert net.decay_links() == 0
        link = net.get_link("a", "b")
        assert link.strength == 0.01
        assert link.link_types == {link_type}
        assert net.decay_links() == 1
        assert net.get_link("a", "b") is None

    def test_decay_distinguishes_a_custom_minimum_from_nearby_values(self):
        net = SocialNetwork()
        net.add_link("a", "below", strength=0.299999999999)
        net.add_link("a", "at", strength=0.3)
        net.add_link("a", "above", strength=0.300000000001)
        assert net.decay_links(decay_rate=0.2, min_strength=0.1) == 1
        assert net.get_link("a", "below") is None
        assert net.get_link("a", "at").strength == 0.1
        assert net.get_link("a", "above").strength > 0.1

    def test_decay_respects_tiny_custom_thresholds(self):
        net = SocialNetwork()
        net.add_link("a", "gone", strength=1e-20)
        net.add_link("a", "zero", strength=2e-20)
        net.add_link("a", "weak", strength=2.5e-20)
        net.add_link("a", "at", strength=3e-20)
        assert net.decay_links(decay_rate=2e-20, min_strength=1e-20) == 3
        assert net.get_neighbors("a") == ["at"]
        assert net.get_link("a", "at").strength == 1e-20

    def test_decay_distinguishes_a_tiny_minimum_from_a_positive_shortfall(self):
        net = SocialNetwork()
        net.add_link("a", "below", strength=0.020000000000003)
        net.add_link("a", "at", strength=0.02000000000001)
        assert net.decay_links(decay_rate=0.02, min_strength=1e-14) == 1
        assert net.get_link("a", "below") is None
        assert net.get_link("a", "at").strength == 1e-14

    def test_decay_recognises_a_tie_after_strengthening(self):
        net = SocialNetwork()
        net.add_link("a", "b", strength=0.09)
        net.add_link("a", "b", strength=0.2)
        assert net.decay_links(decay_rate=0.2, min_strength=0.09) == 0
        assert net.get_link("a", "b").strength == 0.09

    @pytest.mark.parametrize(("strength", "rate", "minimum"), [
        (0.020000000001, 0.02, 1e-12),
        (0.80000001, 0.8, 1e-8),
    ])
    def test_decay_recognises_a_small_remainder_at_the_minimum(self, strength, rate, minimum):
        net = SocialNetwork()
        net.add_link("a", "b", strength=strength)
        assert net.decay_links(decay_rate=rate, min_strength=minimum) == 0
        assert net.get_link("a", "b").strength == minimum

    def test_decay_does_not_lift_nonpositive_remainders_to_a_tiny_minimum(self):
        net = SocialNetwork()
        net.add_link("a", "zero", strength=0.02)
        net.add_link("a", "negative", strength=0.019999999999999997)
        assert net.decay_links(decay_rate=0.02, min_strength=1e-18) == 2

    def test_small_decay_still_removes_a_link_crossing_below_the_minimum(self):
        net = SocialNetwork()
        net.add_link("a", "b", strength=0.0100000000006)
        assert net.decay_links(decay_rate=1e-12, min_strength=0.01) == 1

    @pytest.mark.parametrize("rate", [1e-12, 1e-20])
    def test_slow_decay_still_removes_a_link_at_the_minimum(self, rate):
        net = SocialNetwork()
        net.add_link("a", "b", strength=0.01)
        assert net.decay_links(decay_rate=0.0) == 0
        assert net.decay_links(decay_rate=rate) == 1

    def test_small_decay_does_not_erase_a_full_step(self):
        net = SocialNetwork()
        net.add_link("a", "b", strength=0.010000000002)
        assert net.decay_links(decay_rate=1e-12) == 0
        assert net.get_link("a", "b").strength > 0.01
        assert net.decay_links(decay_rate=1e-12) == 0
        assert net.get_link("a", "b").strength == 0.01

    def test_zero_minimum_keeps_a_link_that_decays_to_zero(self):
        net = SocialNetwork()
        net.add_link("a", "b", strength=0.3)
        for _ in range(3):
            assert net.decay_links(decay_rate=0.1, min_strength=0.0) == 0
        assert net.get_link("a", "b").strength == 0.0
        assert net.decay_links(decay_rate=0.1, min_strength=0.0) == 1

    def test_nonboundary_strength_uses_ordinary_subtraction(self):
        net = SocialNetwork()
        net.add_link("a", "b", strength=0.05)
        net.decay_links()
        assert net.get_link("a", "b").strength == 0.05 - 0.02

    def test_network_statistics_keys(self):
        net = SocialNetwork()
        net.add_link("a", "b", strength=0.5)
        stats = net.network_statistics({})
        expected_keys = ["total_nodes", "unique_edges", "mean_degree", "max_degree"]
        for key in expected_keys:
            assert key in stats

    def test_add_link_respects_max_degree(self):
        net = SocialNetwork()
        for i in range(30):
            net.add_link("s1", f"target_{i}", 0.1, "forum")
        assert net.get_degree("s1") == SocialNetwork._MAX_DEGREE

    def test_strengthening_allowed_at_cap(self):
        net = SocialNetwork()
        for i in range(25):
            net.add_link("s1", f"t_{i}", 0.1, "forum")
        net.add_link("s1", "t_0", 0.1, "forum")  # strengthen existing
        link = net.get_link("s1", "t_0")
        assert link is not None
        assert abs(link.strength - 0.2) < 1e-9  # was 0.1, now 0.2

    def test_peer_influence_neighbors_not_in_states(self):
        """peer_influence returns 0.0 when neighbors have no state data (line 129)."""
        net = SocialNetwork()
        net.add_link("a", "b", strength=0.5)
        # States dict does not contain neighbor "b"
        states = {"a": SimulationState(student_id="a", current_engagement=0.5)}
        influence = net.peer_influence("a", states)
        assert influence == 0.0

    def test_peer_influence_own_state_missing(self):
        """peer_influence returns 0.0 when own state is not in states dict (line 134)."""
        net = SocialNetwork()
        net.add_link("a", "b", strength=0.5)
        # States has the neighbor but not the student itself
        states = {"b": SimulationState(student_id="b", current_engagement=0.8)}
        influence = net.peer_influence("a", states)
        assert influence == 0.0

    def test_network_statistics_with_dropout_clustering(self):
        """network_statistics counts dropout neighbor overlap (lines 181-182)."""
        net = SocialNetwork()
        net.add_link("a", "b", strength=0.5)
        net.add_link("b", "c", strength=0.5)
        # Both a and b are dropped out, connected to each other
        states = {
            "a": SimulationState(student_id="a", has_dropped_out=True),
            "b": SimulationState(student_id="b", has_dropped_out=True),
            "c": SimulationState(student_id="c", has_dropped_out=False),
        }
        stats = net.network_statistics(states)
        # Dropout clustering should be computed
        assert "dropout_neighbor_overlap" in stats
        assert stats["dropout_neighbor_overlap"] >= 1


_SUMMARY_KEYS = {
    "total_nodes", "total_link_events", "unique_edges", "mean_degree",
    "max_degree", "isolates", "link_type_distribution", "dropout_neighbor_overlap",
}


def _cohort(*student_ids, withdrawn=()):
    return {
        sid: SimulationState(student_id=sid, has_dropped_out=sid in withdrawn)
        for sid in student_ids
    }


def _tie(net, first, second, link_type="forum", strength=0.1):
    """Add a link in both directions, as the co-activity rule does."""
    net.add_link(first, second, strength, link_type)
    net.add_link(second, first, strength, link_type)


class TestNetworkStatistics:
    def test_students_without_links_are_counted_as_isolates(self):
        net = SocialNetwork()
        _tie(net, "a", "b")

        stats = net.network_statistics(_cohort("a", "b", "c", "d"))

        assert stats["total_nodes"] == 4
        assert stats["isolates"] == 2
        assert stats["mean_degree"] == 0.5
        assert stats["max_degree"] == 1

    def test_empty_network_counts_every_student_with_the_same_keys(self):
        linked = SocialNetwork()
        _tie(linked, "a", "b")
        cohort = _cohort("a", "b", "c")

        stats = SocialNetwork().network_statistics(cohort)

        assert set(stats) == set(linked.network_statistics(cohort)) == _SUMMARY_KEYS
        assert stats == {
            "total_nodes": 3, "total_link_events": 0, "unique_edges": 0,
            "mean_degree": 0.0, "max_degree": 0, "isolates": 3,
            "link_type_distribution": {}, "dropout_neighbor_overlap": 0,
        }

    def test_no_students_and_no_links_give_zeros_with_the_same_keys(self):
        stats = SocialNetwork().network_statistics({})

        assert stats == {
            "total_nodes": 0, "total_link_events": 0, "unique_edges": 0,
            "mean_degree": 0.0, "max_degree": 0, "isolates": 0,
            "link_type_distribution": {}, "dropout_neighbor_overlap": 0,
        }
        assert isinstance(stats["mean_degree"], float)

    def test_students_whose_links_decayed_become_isolates(self):
        net = SocialNetwork()
        _tie(net, "a", "b", strength=0.03)
        assert net.decay_links(decay_rate=0.02, min_strength=0.02) == 2

        stats = net.network_statistics(_cohort("a", "b"))

        assert stats == {
            "total_nodes": 2, "total_link_events": 2, "unique_edges": 0,
            "mean_degree": 0.0, "max_degree": 0, "isolates": 2,
            "link_type_distribution": {}, "dropout_neighbor_overlap": 0,
        }

    def test_a_tie_stored_in_both_directions_is_one_edge(self):
        net = SocialNetwork()
        _tie(net, "b", "c", link_type="live_session")
        _tie(net, "a", "b")
        _tie(net, "a", "b", link_type="live_session")

        stats = net.network_statistics(_cohort("a", "b", "c"))

        assert stats["unique_edges"] == 2
        assert stats["link_type_distribution"] == {"forum": 1, "live_session": 2}
        assert list(stats["link_type_distribution"]) == ["forum", "live_session"]
        assert stats["total_link_events"] == 6
        assert stats["mean_degree"] == pytest.approx(4 / 3)
        assert stats["max_degree"] == 2

    def test_a_link_stored_in_one_direction_is_one_edge(self):
        net = SocialNetwork()
        net.add_link("a", "b")

        stats = net.network_statistics(_cohort("a", "b"))

        assert stats["unique_edges"] == 1
        assert stats["total_nodes"] == 2
        # Degree is the size of a student's own link list, as in outcomes.csv.
        assert net.get_degree("b") == 0
        assert stats["isolates"] == 1
        assert stats["mean_degree"] == 0.5

    def test_degree_counts_only_a_student_own_link_list(self):
        net = SocialNetwork()
        net.add_link("a", "c")
        net.add_link("b", "c")

        stats = net.network_statistics(_cohort("a", "b", "c"))

        # "c" is in two pairs but holds no link: degree 0, as in outcomes.csv.
        assert (stats["total_nodes"], stats["isolates"], stats["max_degree"]) == (3, 1, 1)
        assert stats["unique_edges"] == 2

    def test_link_types_of_both_directions_are_merged(self):
        net = SocialNetwork()
        net.add_link("a", "b", link_type="forum")
        net.add_link("b", "a", link_type="live_session")

        stats = net.network_statistics(_cohort("a", "b"))

        assert stats["unique_edges"] == 1
        assert stats["link_type_distribution"] == {"forum": 1, "live_session": 1}

    def test_calls_refused_by_the_degree_cap_stay_in_link_events(self):
        """Unchanged behaviour: the event count is a count of calls."""
        net = SocialNetwork()
        for i in range(SocialNetwork._MAX_DEGREE + 1):
            net.add_link("a", f"peer_{i}")

        stats = net.network_statistics({})

        assert stats["total_link_events"] == SocialNetwork._MAX_DEGREE + 1
        assert stats["max_degree"] == stats["unique_edges"] == SocialNetwork._MAX_DEGREE

    def test_a_one_way_link_makes_both_ids_nodes_without_states(self):
        net = SocialNetwork()
        net.add_link("a", "b")

        stats = net.network_statistics({})

        assert stats["total_nodes"] == 2
        assert stats["isolates"] == 1
        assert stats["dropout_neighbor_overlap"] == 0

    def test_linked_ids_without_a_state_are_still_nodes(self):
        net = SocialNetwork()
        _tie(net, "a", "b")

        stats = net.network_statistics(_cohort("c"))

        assert stats["total_nodes"] == 3
        assert stats["isolates"] == 1
        assert stats["unique_edges"] == 1

    def test_dropout_overlap_counts_each_withdrawn_pair_once(self):
        net = SocialNetwork()
        _tie(net, "a", "b")
        _tie(net, "b", "c")
        cohort = _cohort("a", "b", "c", "d", withdrawn=("a", "b", "d"))

        assert net.network_statistics(cohort)["dropout_neighbor_overlap"] == 1

    def test_dropout_overlap_includes_a_withdrawn_student_without_own_links(self):
        net = SocialNetwork()
        net.add_link("a", "b")
        cohort = _cohort("a", "b", withdrawn=("a", "b"))

        assert net.network_statistics(cohort)["dropout_neighbor_overlap"] == 1

    def test_statistics_do_not_change_the_network(self):
        net = SocialNetwork()
        _tie(net, "a", "b")
        before = net.snapshot()

        net.network_statistics(_cohort("a", "b", "c"))

        assert net._adjacency == before._adjacency
        assert net._link_count == before._link_count
