"""Calibration output distinguishes Sobol design and simulation seeds from optimizer seeds."""
from dataclasses import asdict
import json

import numpy as np
import pytest

import run_calibration
from synthed.analysis.sobol_sensitivity import SobolAnalyzer, SobolRanking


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
        sobol = row["sobol"]
        assert (sobol["seed"], sobol["seeds"], sobol["sample_seed"]) == (seed, [seed], effective)
        assert sobol["contains_seed_noise"] and sobol["estimator"] == "single_seed"
        assert "conditional" in sobol["interval_scope"]
        assert len(sobol["dropout_ranking"]) == len(ranking)
        for saved, expected in zip(sobol["dropout_ranking"], ranking, strict=True):
            assert SobolRanking(**saved).st == expected["st"]
            assert saved["st_by_seed"] == [expected["st"]]
            assert saved["parameter"] == expected["parameter"]
    assert len(designs) == 1
    expected = SobolAnalyzer(seed=effective).generate_samples(128 if quick else 512)
    np.testing.assert_array_equal(designs[0], expected)

@pytest.mark.parametrize("args,seeds", [
    ([], [42, 7, 123]), (["--seeds", "0", "7"], [0, 7]), (["--seeds", "7"], [7]),
])
def test_screen_reports_the_actual_selection(monkeypatch, tmp_path, args, seeds):
    from synthed.analysis.nsga2_calibrator import select_nsga2_parameters

    calls = []
    selected = []

    def simulate(self, samples):
        calls.append(self.seed)
        # Only the first input matters. All eligible parameters have ST = 0.
        return [dict(dropout_rate=x, mean_engagement=x, mean_gpa=x) for x in samples[:, 0]]

    def calibrate(cal, name, rankings, pop_size, n_trials, top_n, **kwargs):
        params = select_nsga2_parameters(rankings, top_n, force_include=run_calibration.GPA_FORCE_INCLUDE)
        selected.append({p.name for p in params})
        return {"profile": name, "knee_point": {}}

    monkeypatch.setattr(SobolAnalyzer, "_run_simulations", simulate)
    monkeypatch.setattr(run_calibration, "calibrate_profile", calibrate)
    monkeypatch.setattr(run_calibration, "_knee_solution", lambda knee: None)
    monkeypatch.setattr(run_calibration, "compare_knee_points", lambda a, b: 0.0)
    monkeypatch.setattr(run_calibration, "OUTPUT_DIR", tmp_path)
    monkeypatch.setattr("sys.argv", ["run_calibration.py", *args])
    run_calibration.main()
    assert calls == seeds
    data = json.loads((tmp_path / "nsga2_all_profiles.json").read_text())
    assert selected[0] == selected[1] and len(selected[0]) == 20
    assert {"grading.grade_floor", "engine._ASSIGN_GPA_WEIGHT", "engine._EXAM_GPA_WEIGHT"} <= selected[0]
    for entry in data:
        sobol = entry["sobol"]
        assert sobol["seeds"] == seeds
        assert sobol["seed"] == sobol["sample_seed"] == seeds[0]
        assert sobol["contains_seed_noise"] == (len(seeds) == 1)
        assert sobol["estimator"] == ("single_seed" if len(seeds) == 1 else "cross_seed")
        marked = [row for row in sobol["dropout_ranking"] if row["selected"]]
        assert {row["parameter"] for row in marked} == selected[0]
        assert all(row["interval_includes_zero"] for row in marked)
        assert all(len(row["st_by_seed"]) == len(seeds) for row in marked)


def test_failed_summary_does_not_poison_combined_screen(monkeypatch, tmp_path):
    monkeypatch.setattr(run_calibration, "OUTPUT_DIR", tmp_path)
    monkeypatch.setattr("sys.argv", ["run_calibration.py", "--quick"])
    monkeypatch.setattr(run_calibration, "run_sobol", lambda **kwargs: [])
    monkeypatch.setattr(run_calibration, "calibrate_profile", lambda *a, **kw: {
        "knee_point": {}, "hv_history": [float("nan")],
    })
    run_calibration.main()
    rows = json.loads((tmp_path / "nsga2_all_profiles.json").read_text())
    assert len(rows) == 1
    assert "error" in rows[0] and "knee_point" not in rows[0]
    assert rows[0]["sobol"]["seeds"] == [42, 7, 123]
    assert not (tmp_path / "nsga2_default_seed42.json").exists()


def test_quick_optimizer_seed_is_checked_before_screening(monkeypatch, tmp_path):
    monkeypatch.setattr(run_calibration, "OUTPUT_DIR", tmp_path)
    monkeypatch.setattr("sys.argv", ["run_calibration.py", "--quick", "--seeds", str(2**32), "7"])
    monkeypatch.setattr(run_calibration, "run_sobol", lambda **kw: pytest.fail("screen started"))
    with pytest.raises(SystemExit, match="2"):
        run_calibration.main()
