"""Component streams and stable per-student simulation weeks."""

import json
import os
import subprocess
import sys
import warnings
from dataclasses import replace

import numpy as np
import pytest

from synthed.agents.factory import StudentFactory
from synthed.agents.persona import StudentPersona
from synthed.data_output.oulad_exporter import OuladExporter
from synthed.simulation.engine import SimulationEngine
from synthed.simulation.environment import ODLEnvironment
from synthed.simulation.semester import MultiSemesterRunner


_SEEDS = (42, 7, 123)


@pytest.mark.parametrize("seed", _SEEDS)
def test_component_streams_are_distinct_and_replayable(tmp_path, seed):
    def initial_states():
        factory = StudentFactory(seed=seed)
        engine = SimulationEngine(ODLEnvironment(), seed=seed)
        exporter = OuladExporter(str(tmp_path), seed=seed)
        streams = (factory.rng, engine.rng, exporter.rng, factory._name_rng, factory._backstory_rng)
        return [g.bit_generator.state for g in streams]

    states = initial_states()
    assert states == initial_states()
    assert all(state not in states[:i] for i, state in enumerate(states))
    assert states[0] == np.random.default_rng(seed).bit_generator.state


def _without_peers(seed, *, model_enrollment=True):
    engine = SimulationEngine(ODLEnvironment(), seed=seed, unavoidable_withdrawal_rate=0.003,
                              model_enrollment=model_enrollment)
    engine.theories.remove(engine.epstein_axtell)
    return engine


@pytest.mark.parametrize("seed", _SEEDS)
def test_no_peer_trajectories_ignore_order_and_newcomers(seed):
    students = StudentFactory(seed=seed).generate_population(31)
    before = students[1:]
    records, states, _ = _without_peers(seed).run(before)
    for cohort in (before[::-1], students, before + students[:1]):
        observed, new_states, _ = _without_peers(seed).run(cohort)
        for student in before:
            assert new_states[student.id] == states[student.id]
            assert [r for r in observed if r.student_id == student.id] == [
                r for r in records if r.student_id == student.id
            ]


@pytest.mark.parametrize("seed", _SEEDS)
def test_discarded_draw_cannot_move_another_student_or_later_week(seed):
    students = StudentFactory(seed=seed).generate_population(12)
    records, states, _ = _without_peers(seed).run(students)
    changed = _without_peers(seed)
    # A throwaway last draw after the decision changes no mechanism.
    class ExtraDraw:
        def on_post_peer_step(self, ctx):
            if ctx.student == students[0] and ctx.week == 1:
                ctx.rng.random()

    changed.theories.append(ExtraDraw())
    observed, later, _ = changed.run(students)
    assert later == states
    assert observed == records


class _RecordStreams:
    def __init__(self):
        self.weeks = []
        self.network = []

    def on_network_step(self, ctx):
        self.network.append(ctx.rng)
        self.weeks.append({})

    def on_post_peer_step(self, ctx):
        self.weeks[-1][ctx.student.id] = ctx.rng


@pytest.mark.parametrize("labels", [("", "", ""), ("X", "X", "Y"), ("A", " ", "B")])
def test_manual_fallback_warns_once_keeps_distinct_streams_across_terms(labels):
    cohort = [StudentPersona(display_id=label) for label in labels]
    engine = _without_peers(42, model_enrollment=False)  # One-week partial terms.
    observed = _RecordStreams()
    engine.theories.append(observed)
    with pytest.warns(UserWarning, match="same seed and student order.*unique display_id") as caught:
        MultiSemesterRunner(engine, n_semesters=4, weeks_per_semester=1).run(cohort)
    assert len(caught) == 1
    streams = [rng for week in observed.weeks for rng in week.values()]
    assert len(streams) == 4 * len(labels)
    # Compare starting seeds. Two shared streams may end at different positions.
    starts = [tuple(rng.bit_generator.seed_seq.generate_state(4)) for rng in streams + observed.network]
    assert len(set(starts)) == len(starts)


def test_positional_keys_survive_a_withdrawal_at_the_semester_break():
    students = [StudentPersona() for _ in range(3)]

    class FirstExit:
        def on_post_peer_step(self, ctx):
            if ctx.student == students[0]:
                ctx.state.dropout_phase = 5

    def trajectory(drop_first):
        engine = _without_peers(42, model_enrollment=False)  # One-week partial terms.
        if drop_first:
            engine.theories.append(FirstExit())
        with pytest.warns(UserWarning, match="display_id") as caught:
            result = MultiSemesterRunner(engine, n_semesters=4, weeks_per_semester=1).run(students)
        assert len(caught) == 1
        return result

    complete, reduced = trajectory(False), trajectory(True)
    assert students[0].id not in reduced.semester_results[1].states
    for student in students[1:]:
        assert complete.final_states[student.id] == reduced.final_states[student.id]
        assert [r for r in complete.all_records if r.student_id == student.id] == [
            r for r in reduced.all_records if r.student_id == student.id
        ]


def test_unlabeled_singleton_repeats_without_warning():
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        first = _without_peers(0).run([StudentPersona(id="initial")])[1]["initial"]
        second = _without_peers(0).run([StudentPersona(id="other")])[1]["other"]
    assert replace(first, student_id="other") == second


def test_automatic_cohorts_ignore_hash_randomization_and_fresh_uuids():
    probe = """
import json, sys, warnings
from dataclasses import asdict
from synthed.agents.factory import StudentFactory
from synthed.simulation.engine import SimulationEngine
from synthed.simulation.environment import ODLEnvironment

warnings.simplefilter("error")
rows = []
for seed in (42, 7, 123):
    cohort = StudentFactory(seed=seed).generate_population(15)
    records, states, _ = SimulationEngine(ODLEnvironment(), seed=seed).run(cohort)
    labels = {s.id: s.display_id for s in cohort}
    rows.append([
        [dict(asdict(state), student_id=labels[state.student_id]) for state in states.values()],
        [dict(asdict(record), student_id=labels[record.student_id]) for record in records],
    ])
json.dump(rows, sys.stdout, allow_nan=False)
"""
    results = []
    for hash_seed in (0, 123):
        process = subprocess.run(
            [sys.executable, "-c", probe], env={**os.environ, "PYTHONHASHSEED": str(hash_seed)},
            capture_output=True, text=True, timeout=120,
        )
        assert process.returncode == 0, process.stderr
        results.append(json.loads(process.stdout))
    assert results[0] == results[1]


def test_duplicate_internal_id_stops_before_a_draw():
    engine = _without_peers(42)
    before = engine.rng.bit_generator.state
    student = StudentPersona(display_id="A")
    with pytest.raises(ValueError, match="student ID"):
        engine.run([student, replace(student, display_id="B")])
    assert engine.rng.bit_generator.state == before
