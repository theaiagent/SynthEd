"""Sample design, simulation and bootstrap seeds in the Sobol analysis."""

from dataclasses import asdict
import hashlib
import json
import subprocess
import sys

import numpy as np
import pytest

from synthed.analysis import sobol_sensitivity
from synthed.analysis.sobol_sensitivity import SobolAnalyzer, SobolParameter


_SEEDS = (42, 7, 123, 0)
_PARAMETERS = (
    SobolParameter("config.dropout_base_rate", 0.50, 0.90, "Dropout scaling"),
    SobolParameter("config.employment_rate", 0.40, 0.90, "Employment rate"),
)


def _probe():
    """Exercise the public design and a small end-to-end analysis in a fresh interpreter."""
    records = {}
    for seed in _SEEDS:
        matrix = SobolAnalyzer(seed=seed).generate_samples(8)
        # Same two-parameter design and size as the integration smoke test.
        analyzer = SobolAnalyzer(parameters=_PARAMETERS, n_students=15, seed=seed)
        results = analyzer.run(n_samples=16)
        records[seed] = {
            "matrix": hashlib.sha256(matrix.tobytes()).hexdigest(),
            "results": [asdict(result) for result in results],
            "rankings": [[asdict(row) for row in analyzer.rank(result)] for result in results],
        }
    json.dump(records, sys.stdout, allow_nan=False)


def _independent_run():
    process = subprocess.run(
        [sys.executable, "-c", "from tests.test_sobol_seeds import _probe; _probe()"],
        capture_output=True, text=True, timeout=120,
    )
    assert process.returncode == 0, process.stderr
    return json.loads(process.stdout)


@pytest.mark.slow
def test_same_seed_reproduces_design_and_rankings_across_processes():
    first, second = _independent_run(), _independent_run()
    for seed in _SEEDS:
        a, b = first[str(seed)], second[str(seed)]
        assert a["matrix"] == b["matrix"], seed
        assert a["rankings"] == b["rankings"], seed
        assert a["results"] == b["results"], seed
        for result in a["results"]:
            assert result["sample_seed"] == result["seed"] == seed


@pytest.mark.parametrize("seed", _SEEDS)
def test_scramble_does_not_reuse_the_simulator_and_bootstrap_stream(seed):
    analyzer = SobolAnalyzer(_PARAMETERS, seed=seed)
    # Passing the raw integer to the sampler starts it on the same random
    # draws as the bootstrap. Check against that known coupled design.
    coupled = sobol_sensitivity.sobol_sample.sample(
        analyzer._problem, 8, calc_second_order=False, seed=seed,
    )
    samples = analyzer.generate_samples(8)
    assert not np.array_equal(samples, coupled)
    np.testing.assert_array_equal(samples, analyzer.generate_samples(8))


@pytest.mark.parametrize("value", [np.random.default_rng(0), -1, False, 1.5, "42", np.timedelta64(1, "ns")])
def test_design_seed_requires_a_replayable_nonnegative_integer(value):
    with pytest.raises(ValueError, match="sample_seed"):
        SobolAnalyzer(sample_seed=value)


@pytest.mark.parametrize("value", [None, np.random.default_rng(0), -1, True, 1.5, "42", np.timedelta64(1, "ns")])
def test_simulation_seed_requires_a_replayable_nonnegative_integer(value):
    with pytest.raises(ValueError, match="seed"):
        SobolAnalyzer(seed=value)


@pytest.mark.parametrize("seed, sample_seed", [(0, 42), (42, 0), (np.int64(7), np.int64(123))])
def test_sample_seed_overrides_design_only(monkeypatch, seed, sample_seed):
    default = SobolAnalyzer(_PARAMETERS, 15, seed, 1)
    changed = SobolAnalyzer(_PARAMETERS, 15, seed, 1, sample_seed=sample_seed)
    same_design = SobolAnalyzer(_PARAMETERS, seed=sample_seed)
    samples = changed.generate_samples(8)
    np.testing.assert_array_equal(samples, same_design.generate_samples(8))
    assert not np.array_equal(samples, default.generate_samples(8))

    # Fix metric values by row to isolate the bootstrap from the design.
    seeds = []

    def simulate(overrides, n_students, simulation_seed, config, *, calibration_mode):
        seeds.append(simulation_seed)
        value = len(seeds) / len(samples)
        return {"dropout_rate": value, "mean_engagement": value, "mean_gpa": value}

    monkeypatch.setattr(sobol_sensitivity, "run_simulation_with_overrides", simulate)
    baseline = default.run(n_samples=8)
    seeds.clear()
    results = changed.run(n_samples=8)
    assert seeds == [seed] * len(samples)
    for result, expected in zip(results, baseline, strict=True):
        json.dumps(asdict(result), allow_nan=False)
        assert result.seed == seed and result.sample_seed == sample_seed
        assert result.s1_conf == expected.s1_conf
        assert result.st_conf == expected.st_conf
    seeds.clear()
    for result in changed.run(sample_matrix=samples):
        assert result.seed == seed
        assert result.sample_seed is None
