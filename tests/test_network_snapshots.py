"""Independent end-of-semester network snapshots in multi-semester runs"""

from copy import deepcopy
from dataclasses import replace
from unittest.mock import patch

import pytest

from synthed.agents.factory import StudentFactory
from synthed.simulation.engine import SimulationEngine
from synthed.simulation.environment import ODLEnvironment
from synthed.simulation.semester import MultiSemesterRunner
from synthed.simulation.social_network import SocialNetwork


def _make_students(n=12):
    return [replace(s, id=f"s{i}") for i, s in enumerate(
        StudentFactory(seed=42).generate_population(n))]


def _make_engine():
    return SimulationEngine(ODLEnvironment(total_weeks=6), seed=42)


def _run_with_term_end_links(links_by_term, students=None):
    """Run one term per entry, adding that entry's links just before the term ends."""
    engine = _make_engine()
    original = engine.run
    pending = iter(links_by_term)

    def run_and_link(*args, **kwargs):
        result = original(*args, **kwargs)
        for link in next(pending):
            result[2].add_link(*link)
        return result

    with patch.object(engine, "run", side_effect=run_and_link):
        return MultiSemesterRunner(engine, n_semesters=len(links_by_term)).run(
            _make_students() if students is None else students)


def test_snapshot_copies_mutable_layers_and_counter():
    live = SocialNetwork()
    live.add_link("a", "b", strength=0.4)
    snap = live.snapshot()
    assert snap is not live
    assert snap._adjacency is not live._adjacency
    assert snap._adjacency["a"] is not live._adjacency["a"]
    assert snap.get_link("a", "b") is live.get_link("a", "b")
    live.add_link("a", "b", strength=0.2, link_type="cohort")
    live.decay_links(decay_rate=0.1)
    assert snap.get_link("a", "b").strength == pytest.approx(0.4)
    assert snap.get_link("a", "b").link_types == frozenset({"forum"})
    assert snap._link_count == 1
    assert live._link_count == 2
    snap.add_link("a", "c")
    assert live.get_link("a", "c") is None


def test_snapshot_keeps_insertion_order():
    live = SocialNetwork()
    for source, target in (("b", "z"), ("b", "a"), ("a", "b")):
        live.add_link(source, target)
    snap = live.snapshot()
    assert list(snap._adjacency) == ["b", "a"]
    assert snap.get_neighbors("b") == ["z", "a"]


def test_real_runner_preserves_each_observed_network():
    students = [replace(s, id=f"s{i}") for i, s in enumerate(
        StudentFactory(seed=42).generate_population(12))]
    engine = SimulationEngine(ODLEnvironment(total_weeks=6), seed=42)
    captured = []
    live_networks = []
    original = engine.run
    def observe(*args, **kwargs):
        result = original(*args, **kwargs)
        live_networks.append(result[2])
        captured.append((deepcopy(result[2]._adjacency), result[2]._link_count))
        return result
    with patch.object(engine, "run", side_effect=observe):
        result = MultiSemesterRunner(engine, n_semesters=2).run(students)
    for term, expected in zip(result.semester_results, captured, strict=True):
        assert (term.network._adjacency, term.network._link_count) == expected
        assert term.network is not result.final_network
    assert all(network is result.final_network for network in live_networks)
    result.final_network.add_link("external", "peer")
    assert all(t.network.get_link("external", "peer") is None
               for t in result.semester_results)


def test_empty_population_gets_separate_empty_snapshots():
    result = _run_with_term_end_links([[], []], students=[])
    first, second = (t.network for t in result.semester_results)
    assert first is not second
    for network in (first, second, result.final_network):
        assert (network._adjacency, network._link_count) == ({}, 0)


def test_edge_removed_by_break_decay_stays_in_earlier_snapshot():
    result = _run_with_term_end_links([[("x", "y", 0.2)], []])
    first, second = (t.network for t in result.semester_results)
    assert first.get_link("x", "y").strength == 0.2
    assert second.get_link("x", "y") is None
    assert result.final_network.get_link("x", "y") is None


def test_later_edges_and_link_types_do_not_reach_earlier_snapshot():
    first_only = _run_with_term_end_links([[("x", "y", 0.9)], []])
    result = _run_with_term_end_links(
        [[("x", "y", 0.9)], [("x", "y", 0.1, "cohort"), ("x", "z", 0.1)]])
    first, second = (t.network for t in result.semester_results)
    assert first.get_link("x", "y").link_types == frozenset({"forum"})
    assert first.get_link("x", "z") is None
    assert first._link_count == first_only.semester_results[0].network._link_count
    assert second.get_link("x", "y").link_types == frozenset({"forum", "cohort"})
    assert second.get_link("x", "z") is not None
    assert second._link_count == first_only.final_network._link_count + 2


def test_changing_last_snapshot_leaves_final_and_earlier_networks_unchanged():
    result = _run_with_term_end_links([[("x", "y", 0.9)], []])
    first, last = (t.network for t in result.semester_results)
    others = (first, result.final_network)
    before = [(deepcopy(n._adjacency), n._link_count) for n in others]
    last.add_link("x", "z")
    last.decay_links(decay_rate=0.1)
    assert [(n._adjacency, n._link_count) for n in others] == before


def test_four_term_prefix_snapshots_match_separate_two_term_run():
    short = MultiSemesterRunner(_make_engine(), n_semesters=2).run(_make_students(30))
    long = MultiSemesterRunner(_make_engine(), n_semesters=4).run(_make_students(30))
    for earlier, later in zip(short.semester_results, long.semester_results[:2], strict=True):
        assert earlier.network._adjacency
        assert later.network._adjacency == earlier.network._adjacency
        assert later.network._link_count == earlier.network._link_count
