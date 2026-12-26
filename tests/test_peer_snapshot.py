"""Synchronous peer exposure after individual behavior and network formation."""

import pytest

from synthed.agents.factory import StudentFactory
from synthed.simulation.engine import SimulationEngine
from synthed.simulation.environment import ODLEnvironment


@pytest.mark.parametrize("seed", [42, 7, 123])
def test_reversing_labelled_cohort_preserves_peer_links_and_outcomes(seed):
    students = StudentFactory(seed=seed).generate_population(100)

    def simulate(cohort):
        engine = SimulationEngine(ODLEnvironment(), seed=seed, unavoidable_withdrawal_rate=0.003)
        _, states, network = engine.run(cohort)
        links = {
            (sid, peer): network.get_link(sid, peer)
            for sid in states for peer in network.get_neighbors(sid)
        }
        assert links
        return states, links

    states, links = simulate(students)
    reversed_states, reversed_links = simulate(students[::-1])
    assert not [sid for sid in states if states[sid] != reversed_states[sid]]
    assert links == reversed_links


def test_one_snapshot_after_network_step_and_live_own_state(monkeypatch):
    students = StudentFactory(seed=42).generate_population(2)
    first, second = (s.id for s in students)
    engine = SimulationEngine(ODLEnvironment(), seed=42)
    snapshots = []
    seen = []

    def network_step(ctx):
        # Distinguish this instant from the start of the week and individual phase.
        ctx.all_states[first].current_engagement = 0.3
        ctx.all_states[first].dropout_phase = 0
        ctx.all_states[second].current_engagement = 0.7
        ctx.network.add_mutual_link(first, second, 0.5, "forum")

    def after_peer(ctx):
        snapshots.append(ctx.all_states)
        seen.append((ctx.all_states[first].current_engagement, ctx.all_states[first].dropout_phase))
        if ctx.student.id == first:
            assert ctx.state.current_engagement > 0.3
            ctx.state.dropout_phase = 4

    monkeypatch.setattr(engine.epstein_axtell, "on_network_step", network_step)
    monkeypatch.setattr(engine.baulke, "on_post_peer_step", after_peer)
    _, states, _ = engine.run(students, weeks=1)
    assert seen == [(0.3, 0), (0.3, 0)]
    assert snapshots[0] is snapshots[1]
    assert states[first].dropout_phase == 4
    assert states[second].current_engagement < 0.7
