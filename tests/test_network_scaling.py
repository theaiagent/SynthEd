"""Tests for network scaling: sampling, degree caps, backward compatibility."""

import numpy as np
import pytest

from synthed.simulation.social_network import SocialNetwork
from synthed.simulation.theories.epstein_axtell import EpsteinAxtellPeerInfluence


class TestLinkGroup:
    @pytest.mark.parametrize(("size", "seed"), [(39, 42), (100, 42), (100, 7), (100, 123)])
    def test_degree_cap_preserves_mutual_ties(self, size, seed):
        """Both all-pairs and sampled groups reach the cap and stay reciprocal."""
        ea = EpsteinAxtellPeerInfluence()
        net = SocialNetwork()
        members = [f"s{i}" for i in range(size)]
        ea._link_group(members, net, 0.05, "forum", np.random.default_rng(seed))

        assert max(net.get_degree(sid) for sid in members) == net._MAX_DEGREE
        for sid in members:
            for peer in net.get_neighbors(sid):
                assert net.get_link(sid, peer) == net.get_link(peer, sid)

    def test_full_group_strengthens_existing_ties_but_refuses_new_pairs(self):
        ea = EpsteinAxtellPeerInfluence()
        net = SocialNetwork()
        group = [f"s{i}" for i in range(net._MAX_DEGREE + 1)]
        ea._link_group(group, net, 0.05, "forum", rng=None)
        first, second = group[:2]
        ea._link_group(["new", first, second], net, 0.03, "live_session", rng=None)

        assert net.get_degree("new") == 0
        tie = net.get_link(first, second)
        assert tie == net.get_link(second, first)
        assert tie.strength == pytest.approx(0.08)
        assert tie.link_types == {"forum", "live_session"}
        # Every pair attempt counts both directions, including refused ties.
        assert net.network_statistics({})["total_link_events"] == len(group) * (len(group) - 1) + 6

    @pytest.mark.parametrize("seed", [42, 7, 123])
    def test_capped_group_does_not_fill_a_clique_before_the_last_student(self, seed):
        net = SocialNetwork()
        members = [f"s{i}" for i in range(net._MAX_DEGREE + 2)]
        EpsteinAxtellPeerInfluence()._link_group(
            members, net, 0.05, "forum", np.random.default_rng(seed),
        )
        assert all(net.get_degree(sid) > 0 for sid in members)

    def test_mutual_link_requires_distinct_students(self):
        net = SocialNetwork()
        with pytest.raises(ValueError, match="distinct"):
            net.add_mutual_link("a", "a", 0.05, "forum")
        assert net.get_degree("a") == 0
        assert net.network_statistics({})["total_link_events"] == 0

    def test_refused_pair_does_not_strengthen_a_preexisting_directed_link(self):
        net = SocialNetwork()
        net.add_link("a", "b", 0.05, "forum")
        for i in range(net._MAX_DEGREE):
            net.add_link("b", f"s{i}")
        original = net.get_link("a", "b")

        EpsteinAxtellPeerInfluence()._link_group(["a", "b"], net, 0.03, "live_session", rng=None)

        assert net.get_link("a", "b") == original
        assert net.get_link("b", "a") is None

    @pytest.mark.parametrize("seed", [42, 7, 123])
    def test_sampled_network_is_invariant_to_identifier_labels(self, seed):
        """Changing UUID labels must not change seeded peer choices."""
        ea = EpsteinAxtellPeerInfluence()
        size = ea._SAMPLING_THRESHOLD + 10
        graphs = []
        for prefix in ("original", "renamed"):
            members = [f"{prefix}-{i}" for i in range(size)]
            indices = {sid: i for i, sid in enumerate(members)}
            net = SocialNetwork()
            ea._link_group(members + members[:3], net, 0.05, "forum", np.random.default_rng(seed))
            graphs.append([
                sorted((indices[other], net.get_link(sid, other).strength)
                       for other in net.get_neighbors(sid))
                for sid in members
            ])
        assert graphs[0] == graphs[1]

    def test_small_group_all_pairs(self):
        """10 members, _link_group with rng=None -> all pairs."""
        ea = EpsteinAxtellPeerInfluence()
        net = SocialNetwork()
        members = [f"s{i}" for i in range(10)]
        ea._link_group(members, net, 0.05, "forum", rng=None)
        # all-pairs: each member linked to 9 others
        for m in members:
            assert net.get_degree(m) == 9

    def test_large_group_bounded_degree(self):
        """Incoming invitations can raise degree beyond the per-member sample size."""
        ea = EpsteinAxtellPeerInfluence()
        net = SocialNetwork()
        rng = np.random.default_rng(42)
        members = [f"s{i}" for i in range(100)]
        ea._link_group(members, net, 0.05, "forum", rng=rng)
        for m in members:
            assert net.get_degree(m) <= SocialNetwork._MAX_DEGREE


class TestUpdateNetworkCompat:
    def test_update_network_backward_compat(self):
        """Call update_network without rng -> works (all-pairs)."""
        ea = EpsteinAxtellPeerInfluence()
        net = SocialNetwork()
        from synthed.simulation.state import InteractionRecord
        records = {
            "s1": [InteractionRecord(student_id="s1", week=1, course_id="c1", interaction_type="forum_post")],
            "s2": [InteractionRecord(student_id="s2", week=1, course_id="c1", interaction_type="forum_post")],
            "s3": [InteractionRecord(student_id="s3", week=1, course_id="c1", interaction_type="forum_post")],
        }
        # No rng argument -- backward compatible
        ea.update_network(week=1, week_records=records, network=net)
        assert net.get_degree("s1") == 2
        assert net.get_degree("s2") == 2


class TestLargeScaleMeanDegree:
    def test_large_scale_mean_degree_bounded(self):
        """Simulate 200 forum posters, check mean degree < 25."""
        ea = EpsteinAxtellPeerInfluence()
        net = SocialNetwork()
        rng = np.random.default_rng(99)
        from synthed.simulation.state import InteractionRecord
        records = {}
        for i in range(200):
            sid = f"student_{i}"
            records[sid] = [
                InteractionRecord(student_id=sid, week=1, course_id="c1", interaction_type="forum_post"),
            ]
        ea.update_network(week=1, week_records=records, network=net, rng=rng)
        degrees = [net.get_degree(f"student_{i}") for i in range(200)]
        mean_deg = float(np.mean(degrees))
        assert mean_deg <= SocialNetwork._MAX_DEGREE
        assert max(degrees) <= SocialNetwork._MAX_DEGREE
