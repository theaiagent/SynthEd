"""Default enrollment targeting, measurement completeness and provenance."""

import json

import pytest

from scripts.measure_dropout_horizons import measure, validate_targets
from scripts import measure_dropout_horizons
from scripts.build_calibration_points import calibration_points
from synthed.pipeline import SynthEdPipeline
from synthed.pipeline_config import PipelineConfig
from synthed.simulation.engine import SimulationEngine
from synthed.simulation.environment import ODLEnvironment


def test_new_runs_model_enrollment_and_old_files_keep_their_meaning(tmp_path):
    config = PipelineConfig(n_semesters=4, output_dir=str(tmp_path))
    report = SynthEdPipeline(config=config).run(n_students=30)
    assert (tmp_path / "enrollment_history.csv").is_file()
    assert SimulationEngine(ODLEnvironment()).model_enrollment
    assert report["config"]["model_enrollment"] is True
    saved = config.to_dict()
    assert PipelineConfig.from_dict(saved) == config
    del saved["model_enrollment"]
    assert not PipelineConfig.from_dict(saved).model_enrollment


def test_interim_targets_count_current_absences_and_returns(monkeypatch):
    config = PipelineConfig(model_enrollment=True, output_dir=None,
                            n_semesters=3, target_dropout_range=(0.30, 0.45))
    pipeline = SynthEdPipeline(config=config)
    monkeypatch.setattr(pipeline.engine.unavoidable_withdrawal, "check_withdrawal", lambda *args: False)

    def decide(ctx):
        if pipeline.engine._weeks_elapsed == 14:
            ctx.state.dropout_phase = 4
            ctx.state.perceived_cost_benefit = 0.5

    monkeypatch.setattr(pipeline.engine.baulke, "on_post_peer_step", decide)
    monkeypatch.setattr(pipeline.engine, "_misses_registration", lambda student: True)
    report = pipeline.run(n_students=5)
    interim = report["interim_reports"]
    assert [row["dropout_rate"] for row in interim] == [0, 1, 0]
    assert [row["ever_left_rate"] for row in interim] == [0, 1, 1]
    assert [row["final_range_position"] for row in interim] == ["below", "above", "below"]
    assert report["dropout_targeting"]["actual_dropout_rate"] == 0
    note = report["validation"]["enrollment_note"]
    assert "requested target" in note and "single-term" not in note
    row = next(r for r in report["validation"]["results"] if r["test"] == "dropout_rate")
    assert row["enrollment_scope"] == note


def test_measurement_keeps_validation_and_all_prefixes(tmp_path):
    output = tmp_path / "training.json"
    measure(10, [0, 1], [0.4], output)
    data = json.loads(output.read_text(encoding="utf-8"))
    assert data["complete"] and data["completed_runs"] == data["expected_runs"] == 2
    assert data["source_sha256"] and data["dependencies"] and data["model_sha256"]
    for run in data["runs"]:
        assert run["n_students"] == 10
        assert len(run["semesters"]) == 4
        assert run["validation"]["summary"]["total_tests"] == len(run["validation"]["results"])
        assert run["validation"]["enrollment_note"]
        for row in run["semesters"]:
            assert row["dropouts"] == 10 - row["enrolled"]
            assert row["dropout_rate"] == row["dropouts"] / 10
            assert row["ever_left"] >= row["dropouts"]
            assert row["at_risk"] == row["entrants"]
            assert set(row["outcomes"]) == {"Distinction", "Pass", "Fail", "Withdrawn"}
            for key in ("gpa", "mastery", "engagement"):
                assert {"mean", "std", "n"} <= row[key].keys()
        corr = next(row for row in run["validation"]["results"] if row["test"] == "gpa_dropout_correlation")
        assert corr["n"] <= 10 and corr["status"] == "not_assessed"
        assert corr["synthetic"] is None and corr["details"]


def test_legacy_measurement_counts_permanent_exits_once(tmp_path, monkeypatch):
    """Legacy training counts cumulative exits, including students absent from later terms."""
    output = tmp_path / "legacy.json"
    monkeypatch.setattr("sys.argv", [
        "measure_dropout_horizons.py", "--legacy", "--output", str(output),
        "--n-students", "30", "--seeds", "42", "--base-rates", "0.46",
    ])
    measure_dropout_horizons.main()
    data = json.loads(output.read_text(encoding="utf-8"))
    assert data["config"]["model_enrollment"] is False
    terms = data["runs"][0]["semesters"]
    assert terms[0]["dropped"] > 0
    cumulative = 0
    for term, point in zip(terms, calibration_points(data), strict=True):
        assert term["at_risk"] == 30 - cumulative
        cumulative += term["dropped"]
        assert term["dropouts"] == cumulative
        assert term["dropout_rate"] == point.observed_dropout_rate == cumulative / 30
    with pytest.raises(ValueError, match="model_enrollment"):
        validate_targets(30, [142], (0.30, 0.45), output, tmp_path / "wrong.json")
    terms[1]["dropouts"] = terms[1]["dropped"]
    with pytest.raises(ValueError, match="cumulative"):
        calibration_points(data)


def test_legacy_single_term_uses_the_measured_withdrawals():
    """A one-term legacy report has no semester summary."""
    config = PipelineConfig(model_enrollment=False, seed=142, output_dir=None,
                            target_dropout_range=(0.30, 0.45))
    run = measure_dropout_horizons._run((config, 30, {"seed": 142}))
    term, = run["semesters"]
    assert term["semester"] == 1
    assert term["dropouts"] == term["dropped"]
    assert term["dropouts"] / 30 == run["dropout_targeting"]["actual_dropout_rate"]


def test_enrollment_measurement_still_requires_all_four_states(tmp_path):
    output = tmp_path / "enrollment.json"
    measure(10, [42], [0.4], output)
    data = json.loads(output.read_text(encoding="utf-8"))
    del data["runs"][0]["semesters"][0]["removed"]
    with pytest.raises(ValueError, match="enrollment counts"):
        calibration_points(data)


def test_equal_weight_points_reject_incomplete_or_duplicate_seeds(tmp_path):
    output = tmp_path / "training.json"
    measure(10, [0, 1], [0.4], output)
    data = json.loads(output.read_text(encoding="utf-8"))
    assert data.get("complete")
    for run, count in zip(data["runs"], [2, 4], strict=True):
        for row in run["semesters"]:
            row.update(dropouts=count, dropout_rate=count / 10, enrolled=10-count,
                       withdrawn=count, not_registered=0, removed=0)
    points = calibration_points(data)
    assert [p.observed_dropout_rate for p in points] == pytest.approx([0.3] * 4)
    first = data["runs"][0]
    for bad in ({"runs": [first]}, {"runs": [first, first]}, {"source_sha256": {}},
                {"source_sha256": {"foo": "a" * 64}},
                {"source_sha256": {**data["source_sha256"], "run_pipeline.py": "0" * 64}},
                {"dependencies": {**data["dependencies"], "numpy": "alternate"}},
                {"dependency_sha256": "a" * 64}, {"model_sha256": "b" * 64},
                {"complete": False}, {"completed_runs": 1}, {"model_sha256": ""}):
        with pytest.raises(ValueError):
            calibration_points({**data, **bad})


def test_holdout_cannot_reuse_training_seeds_or_an_incomplete_curve(tmp_path):
    curve, holdout = tmp_path / "curve.json", tmp_path / "holdout.json"
    measure(5, [42], [0.4], curve)
    with pytest.raises(ValueError, match="42"):
        validate_targets(5, [42], (0.30, 0.45), curve, holdout)
    data = json.loads(curve.read_text(encoding="utf-8"))
    curve.write_text(json.dumps({**data, "complete": False}), encoding="utf-8")
    with pytest.raises(ValueError):
        validate_targets(5, [142], (0.30, 0.45), curve, holdout)
    assert not holdout.exists()


def test_failure_checkpoints_only_complete_runs(tmp_path, monkeypatch):
    original = SynthEdPipeline.__init__

    def fail_second(self, config, *args, **kwargs):
        if config.seed == 7:
            raise RuntimeError("interrupted run")
        original(self, config, *args, **kwargs)

    monkeypatch.setattr(SynthEdPipeline, "__init__", fail_second)
    output = tmp_path / "checkpoint.json"
    with pytest.raises(RuntimeError, match="interrupted run"):
        measure(5, [42, 7], [0.40], output)
    data = json.loads(output.read_text(encoding="utf-8"))
    assert data["complete"] is False
    assert data["completed_runs"] == 1 and data["expected_runs"] == 2
    assert data["error"]["seed"] == 7
    assert [run["seed"] for run in data["runs"]] == [42]
