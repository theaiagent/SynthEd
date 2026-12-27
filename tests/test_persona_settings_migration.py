"""Persona settings migration and precise population inputs across interfaces."""

from dataclasses import replace
import json
from pathlib import Path
import re
from unittest.mock import patch
import warnings

import pytest

import run_pipeline
from synthed.agents.education import InfeasibleEducationError
from synthed.agents.factory import StudentFactory
from synthed.dashboard.components.warnings import validate_config
from synthed.dashboard.config_bridge import PRESETS, config_to_dict, dict_to_config
from synthed.pipeline_config import PipelineConfig


def _cli_load(tmp_path, payload):
    file = tmp_path / "settings.json"
    file.write_text(json.dumps(payload))
    with patch("sys.argv", ["run_pipeline.py", "--config", str(file)]), patch.object(
        run_pipeline, "SynthEdPipeline"
    ) as make:
        make.return_value.run.return_value = {"semester_summary": []}
        run_pipeline.main()
    return make.call_args.kwargs["config"]


def _settings_load(entry, tmp_path, payload):
    from synthed.dashboard.config_bridge import dashboard_config_from_dict

    if entry == "cli":
        return _cli_load(tmp_path, payload)
    if entry == "pipeline":
        return PipelineConfig.from_dict(payload)
    if entry == "dashboard_flat":
        payload = {
            "__bridge_fallback": True,
            **{f"persona_{key}": val for key, val in payload["persona_config"].items()},
        }
    return dashboard_config_from_dict(payload)


_ENTRIES = ("cli", "pipeline", "dashboard", "dashboard_flat")


@pytest.mark.parametrize("entry", _ENTRIES)
def test_unmarked_partial_json_warns_once_and_preserves_legacy_defaults(entry, tmp_path):
    payload = {"persona_config": {"self_regulation_mean": 0.70, "has_family_rate": 0.8}}
    original = json.dumps(payload)
    with pytest.warns(UserWarning, match="parameter_semantics.*legacy") as caught:
        config = _settings_load(entry, tmp_path, payload)
    assert len(caught) == 1
    assert json.dumps(payload) == original
    persona = config.persona_config
    assert persona.self_regulation_mean == 0.70
    assert persona.self_regulation_std == 0.20
    assert persona.financial_stress_mean == 0.55
    assert persona.has_family_rate == 0.8
    saved = json.loads(json.dumps(config.to_dict()))
    assert saved["persona_config"]["parameter_semantics"] == "legacy"
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        assert _settings_load(entry, tmp_path, saved).persona_config == persona


@pytest.mark.parametrize("entry", _ENTRIES)
def test_explicit_modes_set_their_own_defaults_and_reject_unknown_values(entry, tmp_path):
    def load(mode):
        return _settings_load(entry, tmp_path, {"persona_config": {"parameter_semantics": mode}}).persona_config

    with warnings.catch_warnings():
        warnings.simplefilter("error")
        assert load("population") == PipelineConfig().persona_config
        legacy = load("legacy")
        assert legacy.parameter_semantics == "legacy"
        assert legacy.self_regulation_mean == 0.42
        assert legacy.self_regulation_std == 0.20
        assert legacy.financial_stress_mean == 0.55
        with pytest.raises(ValueError, match="parameter_semantics"):
            load("typo")


def test_new_configs_and_dashboard_inputs_persist_population_semantics(tmp_path):
    config = PipelineConfig()
    assert config.to_dict()["persona_config"]["parameter_semantics"] == "population"
    flat = config_to_dict(config)
    assert flat["persona_parameter_semantics"] == "population"
    assert dict_to_config(flat).persona_config == config.persona_config
    path = Path(__file__).resolve().parents[1] / "configs" / "default.json"
    with warnings.catch_warnings():
        warnings.simplefilter("error", UserWarning)
        assert _cli_load(tmp_path, json.loads(path.read_text())).persona_config == config.persona_config


@pytest.mark.parametrize(("preset", "location", "stress"), [
    ("low_dropout", 0.70, 0.25), ("high_risk", 0.42, 0.80),
])
@pytest.mark.parametrize("seed", [42, 7, 123])
def test_dashboard_presets_preserve_student_attributes(preset, location, stress, seed):
    current = dict_to_config(config_to_dict(PipelineConfig()) | PRESETS[preset]).persona_config
    legacy = replace(current, parameter_semantics="legacy", self_regulation_mean=location,
                     self_regulation_std=0.20, financial_stress_mean=stress)
    before = StudentFactory(legacy, seed=seed).generate_population(100)
    after = StudentFactory(current, seed=seed).generate_population(100)
    for a, b in zip(before, after, strict=True):
        assert replace(a, id=b.id) == b


def test_dashboard_inputs_keep_full_population_precision():
    ui = pytest.importorskip("shiny").ui
    from synthed.dashboard.components.param_panel import persona_config_panel

    html = str(ui.accordion(persona_config_panel()))
    persona = PipelineConfig().persona_config
    for field in ("self_regulation_mean", "self_regulation_std", "financial_stress_mean"):
        tag = re.search(fr'<input id="persona_{field}"[^>]*>', html).group()
        assert 'type="number"' in tag and 'step="any"' in tag
        assert f'value="{getattr(persona, field)}"' in tag


@pytest.mark.parametrize(("key", "invalid"), [
    ("self_regulation_std", 0.45), ("financial_stress_mean", 1.0),
    ("financial_stress_mean", None), ("self_regulation_mean", ""),
])
def test_dashboard_preflight_identifies_unreachable_population_targets(key, invalid):
    flat = config_to_dict(PipelineConfig())
    flat[f"persona_{key}"] = invalid
    [issue] = validate_config(flat)
    assert issue["level"] == "error" and key in issue["message"]


@pytest.mark.parametrize("entry", ["dashboard", "dashboard_flat"])
@pytest.mark.parametrize("mode", ["legacy", "population"])
def test_dashboard_import_checks_joint_education_feasibility(tmp_path, entry, mode):
    persona = {"parameter_semantics": mode, "age_range": [18, 21]}
    with pytest.raises(InfeasibleEducationError, match="prior_education_distribution.*age_range"):
        _settings_load(entry, tmp_path, {"persona_config": persona})
    persona["prior_education_distribution"] = {"high_school": 1.0}
    assert _settings_load(entry, tmp_path, {"persona_config": persona}).persona_config.age_range == (18, 21)


@pytest.mark.parametrize("mode", ["legacy", "population"])
def test_dashboard_preflight_rejects_an_impossible_education_mix(mode):
    flat = config_to_dict(PipelineConfig())
    flat["persona_parameter_semantics"] = mode
    flat["persona_prior_education_distribution"] = {"bachelor": 1.0}
    [issue] = validate_config(flat)
    assert issue["level"] == "error" and "age_range" in issue["message"]
    flat["persona_age_range"] = (21, 55)
    assert validate_config(flat) == []
