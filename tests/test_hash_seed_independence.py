"""Key order of the population summary and set members in messages do not depend on the hash seed."""

from __future__ import annotations

import json
import logging
import os
import subprocess
import sys
from dataclasses import replace

import pytest

from synthed.agents.factory import StudentFactory
from synthed.agents.persona import StudentPersona
from synthed.analysis.oulad_targets import _select_enrollments
from synthed.pipeline import SynthEdPipeline
from synthed.simulation import engine as engine_module
from synthed.simulation.engine import SimulationEngine
from synthed.simulation.environment import ODLEnvironment
from synthed.simulation.grading import GradingConfig

_HASH_SEEDS = range(6)
_SEEDS = (42, 7, 123)

# Runs in a fresh interpreter: the order of a set of strings is fixed at start-up.
_PROBE = """
import json, logging, sys
from synthed.agents.factory import StudentFactory
from synthed.analysis.oulad_targets import _select_enrollments
from synthed.pipeline import SynthEdPipeline
from synthed.simulation import engine as engine_module
from synthed.simulation.engine import SimulationEngine
from synthed.simulation.environment import ODLEnvironment
from synthed.simulation.grading import GradingConfig

def message(call):
    try:
        call()
    except (TypeError, ValueError, RuntimeError) as exc:
        return str(exc)
    raise AssertionError("no error raised")

class Collect(logging.Handler):
    def __init__(self):
        super().__init__()
        self.lines = []
    def emit(self, record):
        self.lines.append(record.getMessage())

out = {"gender": {}, "motivation": {}}
for seed in (42, 7, 123):
    factory = StudentFactory(seed=seed)
    summary = factory.population_summary(factory.generate_population(n=200))
    out["gender"][seed] = list(summary["gender_distribution"])
    out["motivation"][seed] = list(summary["motivation_distribution"])
out["components"] = message(lambda: GradingConfig(
    midterm_components={"exam": 0.4, "quiz": 0.3, "lab": 0.2, "essay": 0.1}))
out["keywords"] = message(lambda: SynthEdPipeline(alpha=1, beta=2, gamma=3))
engine_module.discover_theories = lambda: []
out["theories"] = message(lambda: SimulationEngine(ODLEnvironment()))
collect = Collect()
targets = logging.getLogger("synthed.analysis.oulad_targets")
targets.addHandler(collect)
targets.setLevel(logging.INFO)
rows = [{"code_module": m, "code_presentation": p} for m in ("AAA", "BBB", "CCC") for p in ("2013J", "2014B", "2014J")]
_select_enrollments(rows, {"AAA", "BBB", "CCC"}, {"2013J", "2014B", "2014J"})
out["selection"] = collect.lines
json.dump(out, sys.stdout)
"""


@pytest.fixture(scope="module")
def probes() -> dict[int, dict]:
    """What a fresh interpreter writes under each hash seed."""
    results = {}
    for hash_seed in _HASH_SEEDS:
        env = {k: v for k, v in os.environ.items() if k != "PYTHONSAFEPATH"}
        env["PYTHONHASHSEED"] = str(hash_seed)
        done = subprocess.run(
            [sys.executable, "-c", _PROBE], env=env, capture_output=True, text=True, timeout=120,
        )
        assert done.returncode == 0, done.stderr
        results[hash_seed] = json.loads(done.stdout)
    return results


@pytest.mark.parametrize("distribution", ["gender", "motivation"])
def test_population_summary_lists_labels_in_sorted_order_under_every_hash_seed(probes, distribution):
    for hash_seed in _HASH_SEEDS:
        for seed in _SEEDS:
            labels = probes[hash_seed][distribution][str(seed)]
            assert len(labels) > 1
            assert labels == sorted(labels), f"hash seed {hash_seed}, seed {seed}"


@pytest.mark.parametrize("message", ["components", "keywords", "theories", "selection"])
def test_message_text_is_the_same_under_every_hash_seed(probes, message):
    texts = {json.dumps(probes[hash_seed][message]) for hash_seed in _HASH_SEEDS}
    assert len(texts) == 1, sorted(texts)


@pytest.mark.parametrize("seed", _SEEDS)
def test_population_summary_values_are_shares_of_the_population(seed):
    factory = StudentFactory(seed=seed)
    students = factory.generate_population(n=200)
    summary = factory.population_summary(students)

    for key, attribute in (("gender_distribution", "gender"), ("motivation_distribution", "motivation_type")):
        observed = [getattr(student, attribute) for student in students]
        assert summary[key] == {label: observed.count(label) / 200 for label in sorted(set(observed))}
        assert list(summary[key]) == sorted(set(observed))


def test_invalid_midterm_component_keys_are_listed_in_sorted_order():
    with pytest.raises(ValueError) as error:
        GradingConfig(midterm_components={"exam": 0.4, "quiz": 0.3, "lab": 0.2, "essay": 0.1})

    assert str(error.value) == (
        "Invalid midterm_components keys: ['essay', 'lab', 'quiz']. "
        "Valid: ['assignment', 'exam', 'forum']"
    )


def test_unknown_keyword_arguments_are_listed_in_sorted_order():
    with pytest.raises(TypeError) as error:
        SynthEdPipeline(gamma=3, alpha=1, beta=2)

    assert str(error.value).startswith("Unknown keyword arguments: ['alpha', 'beta', 'gamma']. ")


def test_missing_required_theories_are_listed_in_sorted_order(monkeypatch):
    monkeypatch.setattr(engine_module, "discover_theories", lambda: [])

    with pytest.raises(RuntimeError) as error:
        SimulationEngine(ODLEnvironment())

    assert str(error.value) == (
        "discover_theories() missed required theories: ['BaulkeDropoutPhase', "
        "'EpsteinAxtellPeerInfluence', 'GarrisonCoI', 'SDTMotivationDynamics', 'TintoIntegration']"
    )


def test_enrollment_filter_log_lists_the_selection_in_sorted_order(caplog):
    rows = [
        {"code_module": module, "code_presentation": presentation}
        for module in ("AAA", "BBB", "CCC") for presentation in ("2013J", "2014B", "2014J")
    ]

    with caplog.at_level(logging.INFO, logger="synthed.analysis.oulad_targets"):
        _select_enrollments(rows, {"CCC", "AAA"}, frozenset({"2014J", "2013J"}))
        _select_enrollments(rows, None, {"2014B"})

    assert caplog.messages == [
        "Filtered to modules ['AAA', 'CCC'], presentations ['2013J', '2014J']: 4 enrollments",
        "Filtered to modules None, presentations ['2014B']: 3 enrollments",
    ]


def test_population_summary_accepts_labels_that_do_not_compare():
    """Labels are ordered by their text form, so ``None`` next to a string does not stop the run."""
    students = [
        replace(StudentPersona(), gender=gender, motivation_type=motivation)
        for gender, motivation in ((None, "intrinsic"), ("x", 3), ("x", "intrinsic"), (None, 3))
    ]

    summary = StudentFactory(seed=42).population_summary(students)

    assert summary["gender_distribution"] == {None: 0.5, "x": 0.5}
    assert list(summary["gender_distribution"]) == ["x", None]
    assert summary["motivation_distribution"] == {"intrinsic": 0.5, 3: 0.5}
    assert list(summary["motivation_distribution"]) == ["intrinsic", 3]


def test_enrollment_filter_log_accepts_members_that_do_not_compare(caplog):
    rows = [{"code_module": "AAA", "code_presentation": "2013J"}]

    with caplog.at_level(logging.INFO, logger="synthed.analysis.oulad_targets"):
        assert _select_enrollments(rows, {"AAA", None}, None) == rows

    assert caplog.messages == ["Filtered to modules ['AAA', None], presentations None: 1 enrollments"]
