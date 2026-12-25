"""The project's own callers build the pipeline from a PipelineConfig."""

from __future__ import annotations

import os
import subprocess
import sys
import warnings
from pathlib import Path

import pytest

from synthed.agents.persona import PersonaConfig
from synthed.analysis._sim_runner import run_simulation_with_overrides
from synthed.analysis.sensitivity import SensitivityAnalyzer
from synthed.pipeline import SynthEdPipeline

_SCRIPT = Path(__file__).resolve().parents[1] / "run_pipeline.py"
_LEGACY_FORM = "Passing individual keyword arguments to SynthEdPipeline"


def _legacy_form_warnings(caught: list[warnings.WarningMessage]) -> list[str]:
    return [str(w.message) for w in caught if _LEGACY_FORM in str(w.message)]


@pytest.mark.parametrize("options", [(), ("--oulad",), ("--target-dropout", "0.40", "0.60")])
def test_command_line_run_does_not_warn_about_its_own_call(tmp_path, options):
    env = {k: v for k, v in os.environ.items() if k != "PYTHONSAFEPATH"}
    # Show every deprecation warning, wherever it is raised.
    env["PYTHONWARNINGS"] = "always::DeprecationWarning"

    result = subprocess.run(
        [sys.executable, str(_SCRIPT), "--n", "30", "--seed", "42",
         "--output", str(tmp_path / "out"), *options],
        cwd=tmp_path, env=env, capture_output=True, text=True, timeout=120,
    )

    assert result.returncode == 0, result.stdout + result.stderr
    assert _LEGACY_FORM not in result.stderr


@pytest.mark.parametrize("calibration_mode", [True, False])
def test_analysis_runner_does_not_warn_about_its_own_call(calibration_mode):
    overrides = {"inst.support_services_quality": 0.6, "grading.late_penalty": 0.1}
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        metrics = run_simulation_with_overrides(
            overrides, 30, 42, PersonaConfig(), calibration_mode=calibration_mode,
        )

    assert 0.0 <= metrics["dropout_rate"] <= 1.0
    assert _legacy_form_warnings(caught) == []


def test_one_at_a_time_sweep_does_not_warn_about_its_own_call():
    analyzer = SensitivityAnalyzer(n_students=30, seed=42)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        dropout = analyzer._run_single(analyzer.base_config)

    assert 0.0 <= dropout <= 1.0
    assert _legacy_form_warnings(caught) == []


def test_keyword_form_still_works_and_warns(tmp_path):
    with pytest.warns(DeprecationWarning, match=_LEGACY_FORM):
        pipeline = SynthEdPipeline(output_dir=str(tmp_path), seed=7)

    assert pipeline.config.seed == 7
    assert pipeline.config.output_dir == str(tmp_path)
