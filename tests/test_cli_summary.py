"""The command-line summary reports the number of exported files as files."""

from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
from unittest.mock import Mock

import pytest

_SCRIPT = Path(__file__).resolve().parents[1] / "run_pipeline.py"


@pytest.mark.parametrize(("options", "expected"), [((), 6), (("--oulad",), 13)])
def test_summary_counts_the_exported_csv_files(tmp_path, options, expected):
    output = tmp_path / "out"
    # These two settings of the calling shell would change what the script runs.
    env = {k: v for k, v in os.environ.items() if k not in ("PYTHONWARNINGS", "PYTHONSAFEPATH")}

    result = subprocess.run(
        [sys.executable, str(_SCRIPT), "--n", "30", "--seed", "42",
         "--output", str(output), *options],
        cwd=tmp_path, env=env, capture_output=True, text=True, timeout=120,
    )

    assert result.returncode == 0, result.stdout + result.stderr
    assert len(list(output.rglob("*.csv"))) == expected
    assert f"  Exported CSV files: {expected}" in result.stdout.splitlines()
    assert "files exported" not in result.stdout


def test_summary_states_validation_counts_per_level_and_no_letter(tmp_path):
    result = _run_cli(tmp_path, "--n", "30", "--seed", "42")
    assert result.returncode == 0, result.stdout + result.stderr
    lines = result.stdout.splitlines()
    total = next(line for line in lines if line.startswith("  Validation: "))
    assert total.endswith(" not assessed; 24 total")
    levels = [line for line in lines if line.startswith("    Level ")]
    assert [line.split(":")[0] for line in levels] == [
        "    Level 1 (Marginal distributions)", "    Level 2 (Correlation structure)",
        "    Level 3 (Temporal coherence)", "    Level 4 (Privacy)", "    Level 5 (Backstory)",
    ]
    assert levels[-1].endswith(": 0/0 passed; 2 not assessed; 2 total")
    assert not any("Quality" in line or "(Excellent)" in line or "(Good)" in line for line in lines)


def _run_cli(tmp_path, *options):
    env = {k: v for k, v in os.environ.items() if k not in ("PYTHONWARNINGS", "PYTHONSAFEPATH")}
    return subprocess.run(
        [sys.executable, str(_SCRIPT), "--output", str(tmp_path / "out"), *options],
        cwd=tmp_path, env=env, capture_output=True, text=True, timeout=120,
    )


def _config_file(tmp_path, **simulation):
    path = tmp_path / "profile.json"
    path.write_text(json.dumps({"simulation": simulation}), encoding="utf-8")
    return str(path)


def _banner(result) -> str:
    assert result.returncode == 0, result.stdout + result.stderr
    return next(line for line in result.stdout.splitlines() if line.startswith("  Students:"))


class TestCommandLineOverridesConfigFile:
    @pytest.mark.parametrize("seed", [42, 7, 123])
    def test_given_seed_and_size_win_over_the_file(self, tmp_path, seed):
        config = _config_file(tmp_path, n_students=40, seed=99)
        result = _run_cli(tmp_path, "--config", config, "--seed", str(seed), "--n", "30")
        assert _banner(result).startswith(f"  Students: 30 | Seed: {seed} | LLM: OFF")
        assert len((tmp_path / "out" / "students.csv").read_text().splitlines()) == 31

    def test_file_values_are_used_when_no_option_is_given(self, tmp_path):
        config = _config_file(tmp_path, n_students=25, seed=7)
        result = _run_cli(tmp_path, "--config", config)
        assert _banner(result).startswith("  Students: 25 | Seed: 7 | LLM: OFF")

    def test_one_given_option_leaves_the_other_file_value(self, tmp_path):
        config = _config_file(tmp_path, n_students=25, seed=7)
        result = _run_cli(tmp_path, "--config", config, "--n", "30")
        assert _banner(result).startswith("  Students: 30 | Seed: 7 ")

    def test_no_llm_wins_over_the_file(self, tmp_path):
        config = _config_file(tmp_path, n_students=20, seed=42, use_llm=True)
        result = _run_cli(tmp_path, "--config", config, "--no-llm")
        assert " | LLM: OFF | " in _banner(result)

    def test_defaults_apply_without_a_file(self, tmp_path):
        script = _load_script()
        assert script._resolve_setting(None, {}, "n_students", script._DEFAULT_N_STUDENTS) == 200
        assert script._resolve_setting(None, {}, "seed", script._DEFAULT_SEED) == 42
        assert script._resolve_setting(None, {}, "llm_model", script._DEFAULT_LLM_MODEL) == "gpt-4o-mini"

    @pytest.mark.parametrize(("given", "in_file", "expected"), [
        ("cli-model", {"llm_model": "file-model"}, "cli-model"),
        (None, {"llm_model": "file-model"}, "file-model"),
        (False, {"use_llm": True}, False),
        (True, {"use_llm": False}, True),
        (0, {"seed": 5}, 0),
    ])
    def test_a_given_value_wins_even_when_it_is_falsy(self, given, in_file, expected):
        key = next(iter(in_file))
        assert _load_script()._resolve_setting(given, in_file, key, "default") == expected


    @pytest.mark.parametrize("value", [None, [], "fast"])
    def test_simulation_section_that_is_not_an_object_is_a_usage_error(self, tmp_path, value):
        path = tmp_path / "profile.json"
        path.write_text(json.dumps({"simulation": value}), encoding="utf-8")
        result = _run_cli(tmp_path, "--config", str(path))
        assert result.returncode == 2
        assert "'simulation' must be an object" in result.stderr
        assert "Traceback" not in result.stderr


class TestSemesterSettings:
    @pytest.mark.parametrize("nested", [True, False])
    def test_enrollment_profile_reaches_the_pipeline_and_summary(self, tmp_path, nested):
        settings = {"return_threshold": 0.0, "removal_after": 2}
        profile = {
            "persona_config": {"parameter_semantics": "population"},
            "simulation": {"n_semesters": 4, "n_students": 30, "seed": 42},
        }
        (profile["simulation"] if nested else profile)["model_enrollment"] = True
        (profile if nested else profile["simulation"])["enrollment_config"] = settings
        path = tmp_path / "profile.json"
        path.write_text(json.dumps(profile), encoding="utf-8")

        result = _run_cli(tmp_path, "--config", str(path))
        assert result.returncode == 0, result.stdout + result.stderr
        report = json.loads((tmp_path / "out" / "pipeline_report.json").read_text(encoding="utf-8"))
        assert report["config"]["model_enrollment"] is True
        assert report["config"]["enrollment_config"] == settings
        assert len(report["semester_summary"]) == 4
        for row in report["semester_summary"]:
            assert (
                f"Semester {row['semester']}: enrolled={row['enrolled']}, "
                f"not_registered={row['not_registered']}, withdrawn={row['withdrawn']}, "
                f"removed={row['removed']}, returned={row['returned']}, "
                f"current dropout={row['dropouts']} ({row['dropout_rate']:.1%}), "
                f"ever left={row['ever_left']} ({row['ever_left_rate']:.1%})"
            ) in result.stdout
        assert report["validation"]["enrollment_note"] in result.stdout

    def test_explicitly_disabled_enrollment_preserves_legacy_output(self, tmp_path):
        config = _config_file(tmp_path, model_enrollment=False, n_students=20)
        result = _run_cli(tmp_path, "--config", config, "--oulad")
        assert result.returncode == 0, result.stdout + result.stderr
        assert "  Exported CSV files: 12" in result.stdout.splitlines()
        assert not (tmp_path / "out" / "enrollment_history.csv").exists()

    def test_cli_targeting_uses_current_status(self, tmp_path):
        result = _run_cli(tmp_path, "--n", "30", "--target-dropout", "0.4", "0.6")
        assert result.returncode == 0, result.stderr
        report = json.loads((tmp_path / "out" / "pipeline_report.json").read_text(encoding="utf-8"))
        assert report["dropout_targeting"]["actual_dropout_rate"] == report["semester_summary"][0]["dropout_rate"]

    @pytest.mark.parametrize(("profile", "options", "reason"), [
        ({"model_enrollment": True, "target_dropout_range": [0.4, 0.6]}, (), "targeting"),
        ({"model_enrollment": False, "simulation": {"model_enrollment": True}}, (), "only once"),
        ({"model_enrollment": "false"}, (), "boolean"),
        ({"simulation": {"model_enrollment": None}}, ("--benchmark",), "boolean"),
    ])
    def test_incompatible_enrollment_setting_stops_before_output(
        self, tmp_path, monkeypatch, capsys, profile, options, reason,
    ):
        path = tmp_path / "profile.json"
        path.write_text(json.dumps(profile), encoding="utf-8")
        output = tmp_path / "out"
        script = _load_script()
        monkeypatch.setattr(sys, "argv", [
            str(_SCRIPT), "--config", str(path), "--output", str(output), "--n", "20", *options,
        ])
        monkeypatch.setattr(script, "configure_logging", lambda **kwargs: None)
        if "--benchmark" in options:
            monkeypatch.setattr("synthed.benchmarks.generator.BenchmarkGenerator",
                                lambda **kwargs: pytest.fail("Benchmark started"))

        with pytest.raises(SystemExit) as error:
            script.main()
        assert error.value.code == 2
        captured = capsys.readouterr()
        assert "model_enrollment" in captured.err and reason in captured.err
        assert not captured.out
        assert not output.exists()

    @pytest.mark.parametrize("contents", [None, "{", "[]", ""])
    def test_benchmark_cannot_skip_an_unreadable_or_invalid_profile(self, tmp_path, contents):
        path = tmp_path / "profile.json"
        if contents:
            path.write_text(contents, encoding="utf-8")
        result = _run_cli(tmp_path, "--benchmark", "--config", "" if contents == "" else str(path))
        assert result.returncode == 2
        assert "--config" in result.stderr and "Traceback" not in result.stderr
        assert not result.stdout
        assert not (tmp_path / "out").exists()

    def test_misplaced_semester_settings_warn_and_are_ignored(self, tmp_path, monkeypatch, capsys):
        path = tmp_path / "profile.json"
        path.write_text(json.dumps({
            "persona_config": {"parameter_semantics": "population"},
            "n_semesters": 4,
            "simulation": {"carry_over_config": {"engagement_recovery": 0.0}},
        }), encoding="utf-8")
        script = _load_script()
        monkeypatch.setattr(sys, "argv", [str(_SCRIPT), "--config", str(path)])
        monkeypatch.setattr(script, "configure_logging", lambda **kwargs: None)
        pipeline = Mock()
        pipeline.return_value.run.return_value = {}
        monkeypatch.setattr(script, "SynthEdPipeline", pipeline)

        script.main()

        config = pipeline.call_args.kwargs["config"]
        assert config.n_semesters == 1
        assert config.carry_over_config is None
        err = capsys.readouterr().err
        assert "Ignoring top-level n_semesters. Use simulation.n_semesters" in err
        assert "Ignoring simulation.carry_over_config. Use top-level carry_over_config" in err

    def test_profile_preserves_null_engagement_recovery(self, tmp_path, monkeypatch):
        path = tmp_path / "profile.json"
        path.write_text(json.dumps({
            "persona_config": {"parameter_semantics": "population"},
            "simulation": {"n_semesters": 2},
            "carry_over_config": {"engagement_recovery": None, "cost_benefit_recovery": 0.0},
        }), encoding="utf-8")
        script = _load_script()
        monkeypatch.setattr(sys, "argv", [str(_SCRIPT), "--config", str(path)])
        monkeypatch.setattr(script, "configure_logging", lambda **kwargs: None)
        pipeline = Mock()
        pipeline.return_value.run.return_value = {}
        monkeypatch.setattr(script, "SynthEdPipeline", pipeline)
        script.main()
        carry = pipeline.call_args.kwargs["config"].carry_over_config
        assert carry.engagement_recovery is None
        assert carry.cost_benefit_recovery == 0.0

    def test_profile_applies_settings_to_the_second_semester(self, tmp_path):
        from synthed.pipeline import SynthEdPipeline
        from synthed.pipeline_config import PipelineConfig
        from synthed.simulation.semester import SemesterCarryOverConfig

        settings = {
            "cost_benefit_recovery": 0.0, "engagement_recovery": 0.0,
            "engagement_recovery_cap": 0.6, "dropout_phase_regression": 0,
        }
        path = tmp_path / "profile.json"
        path.write_text(json.dumps({
            "persona_config": {"parameter_semantics": "population"},
            "simulation": {"n_students": 30, "seed": 7, "n_semesters": 2},
            "carry_over_config": settings,
        }), encoding="utf-8")
        result = _run_cli(tmp_path, "--config", str(path))
        assert result.returncode == 0, result.stdout + result.stderr
        assert "n_semesters" not in result.stderr
        assert "carry_over_config" not in result.stderr
        report = json.loads((tmp_path / "out" / "pipeline_report.json").read_text())
        assert report["config"]["n_semesters"] == 2
        expected = SynthEdPipeline(config=PipelineConfig(
            seed=7, n_semesters=2, output_dir=None, model_enrollment=False,
            carry_over_config=SemesterCarryOverConfig(**settings),
        )).run(n_students=30)
        assert report["semester_summary"] == expected["semester_summary"]
        assert report["simulation_summary"] == expected["simulation_summary"]

    @pytest.mark.parametrize(("profile", "key"), [
        ({"simulation": {"n_semesters": 0}}, "n_semesters"),
        ({"simulation": {"n_semesters": True}}, "n_semesters"),
        ({"simulation": {"n_semesters": 1.5}}, "n_semesters"),
        ({"carry_over_config": []}, "carry_over_config"),
        ({"carry_over_config": {"unknown": 0}}, "unknown"),
        ({"carry_over_config": {"dropout_phase_regression": -1}}, "dropout_phase_regression"),
        ({"enrollment_config": None}, "enrollment_config"),
        ({"enrollment_config": {"return_threshold": 1.1}}, "return_threshold"),
        ({"simulation": {"enrollment_config": {"removal_after": False}}}, "removal_after"),
        ({"enrollment_config": {}, "simulation": {"enrollment_config": {}}}, "enrollment_config"),
        ({"model_enrollment": True, "return_threshold": 0.25}, "enrollment_config.return_threshold"),
        ({"simulation": {"model_enrollment": True, "removal_after": 8}}, "enrollment_config.removal_after"),
    ])
    def test_invalid_semester_settings_are_usage_errors(self, tmp_path, monkeypatch, capsys, profile, key):
        path = tmp_path / "profile.json"
        path.write_text(json.dumps({"persona_config": {"parameter_semantics": "population"}, **profile}), encoding="utf-8")
        monkeypatch.setattr(sys, "argv", [str(_SCRIPT), "--config", str(path), "--output", str(tmp_path / "out")])
        script = _load_script()
        monkeypatch.setattr(script, "configure_logging", lambda **kwargs: None)
        with pytest.raises(SystemExit) as exc:
            script.main()
        assert exc.value.code == 2
        assert key in capsys.readouterr().err
        assert not (tmp_path / "out").exists()

    def test_multiple_semesters_reject_oulad_before_export(self, tmp_path):
        config = _config_file(tmp_path, n_semesters=2)
        result = _run_cli(tmp_path, "--config", config, "--oulad")
        assert result.returncode == 2
        assert "--oulad requires simulation.n_semesters=1" in result.stderr
        assert not (tmp_path / "out").exists()


class TestSemesterWeeksKey:
    def test_default_profile_does_not_carry_the_unused_key(self):
        default = json.loads((_SCRIPT.parent / "configs" / "default.json").read_text())
        assert "semester_weeks" not in default["simulation"]

    def test_key_in_a_file_is_reported_as_having_no_effect(self, tmp_path):
        config = _config_file(tmp_path, n_students=20, seed=42, semester_weeks=20)
        result = _run_cli(tmp_path, "--config", config)
        assert result.returncode == 0, result.stdout + result.stderr
        assert "simulation.semester_weeks is not read and has no effect" in result.stderr
        report = json.loads((tmp_path / "out" / "pipeline_report.json").read_text())
        assert report["config"]["semester_weeks"] == 14

    def test_default_profile_runs_without_the_warning(self, tmp_path):
        result = _run_cli(
            tmp_path, "--config", str(_SCRIPT.parent / "configs" / "default.json"), "--n", "20",
        )
        assert result.returncode == 0, result.stdout + result.stderr
        assert "semester_weeks" not in result.stderr


def _load_script():
    spec = importlib.util.spec_from_file_location("run_pipeline_script", _SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module
