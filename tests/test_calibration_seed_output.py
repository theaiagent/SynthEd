"""Calibration output distinguishes Sobol design and simulation seeds from optimizer seeds."""
from dataclasses import asdict
import json

import numpy as np
import pytest

import run_calibration
from synthed.analysis.sobol_sensitivity import SobolAnalyzer


@pytest.mark.parametrize("seed,sample_seed,quick", [(0, None, True), (7, 0, True), (123, 42, False)])
def test_cli_reports_the_design_and_rankings_it_used(monkeypatch, tmp_path, seed, sample_seed, quick):
    designs = []
    ranks = []
    effective = seed if sample_seed is None else sample_seed

    def simulate(analyzer, samples):
        assert analyzer.seed == seed
        designs.append(samples)
        return [dict(dropout_rate=float(x), mean_engagement=float(y), mean_gpa=float(z))
                for x, y, z in samples[:, :3]]

    def calibrate(cal, name, rankings, *args, **kwargs):
        ranks.append([asdict(row) for row in rankings])
        return {"profile": name, "knee_point": {}}

    monkeypatch.setattr(SobolAnalyzer, "_run_simulations", simulate)
    monkeypatch.setattr(run_calibration, "calibrate_profile", calibrate)
    monkeypatch.setattr(run_calibration, "_knee_solution", lambda knee: None)
    monkeypatch.setattr(run_calibration, "compare_knee_points", lambda a, b: 0.0)
    monkeypatch.setattr(run_calibration, "OUTPUT_DIR", tmp_path)
    argv = ["run_calibration.py", "--seed", str(seed)]
    if quick:
        argv.append("--quick")
    if sample_seed is not None:
        argv += ["--sample-seed", str(sample_seed)]
    monkeypatch.setattr("sys.argv", argv)
    run_calibration.main()

    rows = json.loads((tmp_path / "nsga2_all_profiles.json").read_text())
    assert [row["seed"] for row in rows] == ([seed] if quick else list(run_calibration.CALIBRATION_SEEDS))
    for row, ranking in zip(rows, ranks, strict=True):
        individual = json.loads((tmp_path / f"nsga2_default_seed{row['seed']}.json").read_text())
        assert row["sobol"] == individual["sobol"]
        assert row["sobol"] == {"seed": seed, "sample_seed": effective, "dropout_ranking": ranking}
    assert len(designs) == 1
    expected = SobolAnalyzer(seed=effective).generate_samples(128 if quick else 512)
    np.testing.assert_array_equal(designs[0], expected)
