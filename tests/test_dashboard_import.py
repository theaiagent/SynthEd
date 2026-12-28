"""Atomic dashboard imports, typed controls and preserved hidden settings."""

import asyncio
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from html.parser import HTMLParser
import json
from pathlib import Path

import pytest

pytest.importorskip("shiny")
from synthed.dashboard import app
from synthed.pipeline_config import PipelineConfig
from synthed.dashboard.config_bridge import (
    BINDINGS, MAX_IMPORT_SIZE_BYTES, PRESETS, config_to_dict, dict_to_config,
    prepare_dashboard_import, widget_matches, widget_values,
)
from synthed.simulation.environment import ODLEnvironment
from synthed.simulation.semester import SemesterCarryOverConfig
from tests.test_dashboard import _dashboard_callback, _dashboard_context, _deliver_simulation


@pytest.mark.parametrize("output_dir", ["file.txt", "file.txt/nested"])
def test_import_rejects_an_existing_file_in_the_output_path(tmp_path, monkeypatch, output_dir):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "file.txt").write_text("keep", encoding="utf-8")
    with pytest.raises(ValueError, match="output_dir"):
        prepare_dashboard_import(PipelineConfig(output_dir=output_dir).to_dict())
    assert (tmp_path / "file.txt").read_text(encoding="utf-8") == "keep"


def test_import_applies_visible_controls_beyond_seed_and_semesters(tmp_path, monkeypatch):
    changes = {}
    for kind in ("numeric", "checkbox", "slider", "text", "select"):
        monkeypatch.setattr(app.ui, f"update_{kind}", lambda key, *, _kind=kind, **kw:
                            changes.update({key: (_kind, kw.get("value", kw.get("selected")))}))
    notices = []
    monkeypatch.setattr(app.ui, "notification_show", lambda text, **kw: notices.append(text))
    payload = PipelineConfig(seed=99, n_semesters=2, output_dir="./experiment").to_dict()
    payload["persona_config"].update(generate_names=True, employment_rate=0.55)
    payload["grading_config"].update(grading_method="relative")
    path = tmp_path / "saved.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    _dashboard_callback("_import_config", None, import_config=[{"datapath": str(path)}])
    assert changes.get("persona_employment_rate") == ("slider", 0.55)
    assert changes["persona_generate_names"] == ("checkbox", True)
    assert changes["grading_grading_method"] == ("select", "relative")
    assert changes["output_dir"] == ("text", "./experiment")
    assert changes["seed"] == ("numeric", 99)
    assert not notices, "An import cannot succeed before its controls acknowledge the values"


@pytest.mark.parametrize("path", [r"\\host\share\out", "//host/share/out", r"\\?\C:\out",
                                  r"\\.\device", r"\??\C:\out", r"/\host/share/out"])
def test_remote_paths_are_rejected_before_resolution(monkeypatch, path):
    def unexpected_resolution(self, *args, **kwargs):
        raise AssertionError("Remote or device path reached filesystem resolution")

    with monkeypatch.context() as patch:
        patch.setattr(Path, "resolve", unexpected_resolution)
        with pytest.raises(ValueError, match="output_dir"):
            app.validate_output_dir(path)


def test_absolute_output_path_inside_working_directory():
    local = Path.cwd().resolve() / "experiment"
    assert app.validate_output_dir(str(local)) == str(local)


def test_unresolvable_output_path_rejects_the_whole_import(tmp_path, monkeypatch):
    def resolution_failure(self, *args, **kwargs):
        raise RuntimeError("Symlink loop")

    payload = PipelineConfig().to_dict()
    monkeypatch.setattr(Path, "resolve", resolution_failure)
    _assert_rejected(tmp_path, monkeypatch, json.dumps(payload).encode(), "output_dir")


def _custom_config():
    defaults = PipelineConfig()
    return PipelineConfig(
        seed=99, n_semesters=2, output_dir="./experimental",
        environment=ODLEnvironment(total_weeks=15),
        reference_stats=replace(defaults.reference_stats, dropout_range=(.31, .51)),
        carry_over_config=SemesterCarryOverConfig(engagement_recovery=.11),
        persona_config=replace(defaults.persona_config, age_range=(19, 42),
                               gender_distribution={"female": .65, "male": .35}),
        grading_config=replace(defaults.grading_config, component_pass_thresholds={"midterm": .42, "final": .511}),
    )


def test_ui_overlay_preserves_unexposed_environment():
    original = _custom_config()
    restored = dict_to_config({"seed": 0, "persona_employment_rate": .81}, base_config=original)
    assert restored == replace(original, seed=0, persona_config=replace(original.persona_config, employment_rate=.81))
    assert dict_to_config(config_to_dict(original), base_config=original) == original


def test_metadata_matches_real_control_ids_kinds_ranges_and_steps():
    class Controls(HTMLParser):
        def handle_starttag(self, tag, attrs):
            attrs = dict(attrs)
            key = attrs.get("id")
            if tag not in {"input", "select"} or key in {None, "import_config", "import_generation", "n_students"}:
                return
            if key not in BINDINGS:
                pytest.fail(f"No binding for mounted control {key}")
            if tag == "select":
                kind = "select"
            elif attrs.get("class") == "js-range-slider":
                kind = "slider"
            else:
                kind = {"number": "numeric", "text": "text", "checkbox": "checkbox"}[attrs["type"]]
            assert BINDINGS[key].kind == kind
            prefix = "data-" if kind == "slider" else ""
            for option, value in BINDINGS[key].options().items():
                if option == "choices":
                    continue
                attr = attrs[prefix + option]
                assert attr == "any" if value == "any" else float(attr) == value
            assert key not in found
            found.add(key)

    found = set()
    Controls().feed(str(app.app_ui))
    request = prepare_dashboard_import(_custom_config().to_dict())
    assert set(BINDINGS) == found == {item.input_id for item in request.updates}
    assert set(request.readonly_fields) >= {
        "environment", "reference_stats", "carry_over_config", "persona_config.age_range",
        "grading_config.midterm_components", "target_dropout_range", "llm_model",
    }
    updates = {item.input_id: item for item in request.updates}
    assert updates["persona_gender_distribution_female_num"].value == .65
    assert updates["persona_gender_distribution_female"].value == .65
    assert updates["hurdle_midterm_enabled"].value is True
    assert updates["hurdle_final_threshold"].value == .511


@pytest.mark.parametrize("path,value,field", [
    ("n_students", 400, "n_students"),
    ("__bridge_fallback", True, "__bridge_fallback"),
    ("unknown", 0, "unknown"),
    ("use_llm", True, "use_llm"),
    ("output_dir", "../outside", "output_dir"),
    ("output_dir", None, "output_dir"),
    ("output_dir", "", "output_dir"),
    ("export_oulad", True, "OULAD"),
    ("export_oulad", 0, "boolean"),
    ("persona_config.gender_distribution", {"female": 1.0}, "male"),
    ("persona_config.gender_distribution", {"female": .555, "male": .445}, "step"),
    ("persona_config.prior_gpa_std", 2.1, "prior_gpa_std"),
    ("persona_config.employment_rate", .405, "employment_rate"),
    ("engine_config._LOGIN_DURATION_STD", 1.0001, "LOGIN_DURATION_STD"),
    ("grading_config.component_pass_thresholds", {"exam": .6}, "exam"),
    ("seed", 2**53, "integer"),
])
def test_invalid_import_preserves_every_control_and_previous_config(path, value, field, tmp_path, monkeypatch):
    payload = _custom_config().to_dict()
    parent, _, leaf = path.rpartition(".")
    (payload[parent] if parent else payload)[leaf] = value
    _assert_rejected(tmp_path, monkeypatch, json.dumps(payload).encode(), field)


@pytest.mark.parametrize("raw,reason", [
    (b"{} trailing", "Extra data"),
    (b"{", "Expecting"),
    (b"[]", "JSON object"),
    (b"\xff", "decode"),
    (b"{}" + b" " * (MAX_IMPORT_SIZE_BYTES - 2), "512 KiB"),
], ids=["trailing", "invalid", "array", "encoding", "oversized"])
def test_malformed_or_oversized_file_is_rejected(raw, reason, tmp_path, monkeypatch):
    _assert_rejected(tmp_path, monkeypatch, raw, reason)


def _assert_rejected(tmp_path, monkeypatch, raw, field):
    path = tmp_path / "invalid.json"
    path.write_bytes(raw)
    notices = []
    monkeypatch.setattr(app.ui, "notification_show", lambda text, **kw: notices.append(text))
    callbacks, _ = _dashboard_context(None, {"import_config": [{"datapath": str(path)}]}, "_import_config")
    before = _custom_config()
    callbacks["base_config"].set(before)
    callbacks["_start_import"] = lambda *args: pytest.fail("Invalid request changed controls")
    callbacks["_import_config"]()
    assert len(notices) == 1 and field in notices[0]
    assert callbacks["base_config"].get() is before
    assert callbacks["pending_import"].get() is None


def _transaction(monkeypatch):
    notices = []
    queued = {}
    inputs = widget_values(PipelineConfig()) | {"n_students": 20, "import_generation": 0}
    for kind in ("numeric", "checkbox", "slider", "text", "select"):
        monkeypatch.setattr(app.ui, f"update_{kind}", lambda key, **kw:
                            queued.update({key: kw.get("value", kw.get("selected"))}))
    monkeypatch.setattr(app.ui, "notification_show", lambda text, **kw: notices.append(text))
    callbacks, _ = _dashboard_context(
        {"old": 1}, inputs, "_import_config", "_confirm_import", "_reset_config", "export_config",
        "_run_simulation", "_preset_default", "_preset_high_risk", "imported_settings",
    )
    return callbacks, inputs, queued, notices


def _run_import(callbacks, monkeypatch, **runner_options):
    """Exercise the real session task with a local executor for import assertions."""
    async def run():
        callbacks["_run_simulation"]()
        await _deliver_simulation(callbacks)

    with ThreadPoolExecutor(max_workers=1) as executor:
        runner = app.JobRunner(executor=executor, **runner_options)
        monkeypatch.setattr(app, "_runner", runner)
        callbacks["_runner"] = runner
        asyncio.run(run())


@pytest.mark.parametrize("bound", ["LO", "HI"])
def test_blank_clip_bound_blocks_run_with_validation_error(monkeypatch, bound):
    callbacks, inputs, _, notices = _transaction(monkeypatch)
    inputs[f"engine__ENGAGEMENT_CLIP_{bound}"] = None
    issues = app.validate_config(callbacks["_collect_current_values"]())
    assert any(issue["level"] == "error" and f"CLIP_{bound}" in issue["message"] for issue in issues)
    callbacks["_run_simulation"]()
    assert "validation error" in notices[-1]
    assert callbacks["sim_results"].get() == {"old": 1}


def test_reset_can_cancel_pending_import_even_if_default_output_is_a_file(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "output").write_text("keep", encoding="utf-8")
    callbacks, inputs, queued, notices = _transaction(monkeypatch)
    callbacks["_start_import"](prepare_dashboard_import(_custom_config().to_dict()))
    callbacks["_reset_config"]()
    inputs.update(queued)
    callbacks["_confirm_import"]()
    assert callbacks["pending_import"].get() is None
    assert callbacks["base_config"].get() == PipelineConfig()
    assert list(callbacks["export_config"]()) == []
    assert "output_dir" in notices[-1]
    assert (tmp_path / "output").read_text(encoding="utf-8") == "keep"


def test_acknowledged_map_values_keep_import_precision_until_edited(monkeypatch):
    callbacks, inputs, queued, notices = _transaction(monkeypatch)
    payload = _custom_config().to_dict()
    shares = {"female": .6500000002, "male": .3499999998}
    payload["persona_config"]["gender_distribution"] = shares
    payload["grading_config"]["component_pass_thresholds"] = {"final": .7000000002}
    callbacks["_start_import"](prepare_dashboard_import(payload))
    inputs.update(queued, persona_gender_distribution_female=.65, persona_gender_distribution_male=.35,
                  hurdle_final_threshold=.7)
    callbacks["_confirm_import"]()
    assert notices == ["Settings applied."]
    saved = json.loads(next(callbacks["export_config"]()))
    assert saved["persona_config"]["gender_distribution"] == shares
    assert saved["grading_config"]["component_pass_thresholds"] == {"final": .7000000002}
    inputs.update(persona_gender_distribution_female=.6, persona_gender_distribution_male=.4,
                  hurdle_final_threshold=.7000000007, hurdle_midterm_enabled=True)
    edited = json.loads(next(callbacks["export_config"]()))
    assert edited["persona_config"]["gender_distribution"] == {"female": .6, "male": .4}
    assert edited["grading_config"]["component_pass_thresholds"] == {"final": .7000000007, "midterm": 0.0}


@pytest.mark.parametrize("saved", [True, False, None])
def test_imported_target_reaches_the_selected_curve_after_edits(tmp_path, monkeypatch, saved):
    from synthed.calibration import CalibrationMap, LEGACY_CALIBRATION_DATA

    monkeypatch.chdir(tmp_path)
    callbacks, inputs, queued, notices = _transaction(monkeypatch)
    assert inputs["model_enrollment"] is True
    target = (.2, .4)
    payload = PipelineConfig(target_dropout_range=target).to_dict()
    if saved is None:
        payload.pop("model_enrollment")
        payload.pop("enrollment_config")
    else:
        payload["model_enrollment"] = saved
    path = tmp_path / "target.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    inputs["import_config"] = [{"datapath": str(path)}]
    callbacks["_import_config"]()
    assert not notices
    inputs.update(queued)
    callbacks["_confirm_import"]()
    assert inputs["model_enrollment"] is (saved is True)
    assert "target_dropout_range" in str(callbacks["imported_settings"]())
    assert "overrides the dropout base rate" in str(callbacks["imported_settings"]())
    inputs.update(seed=7)
    exported = PipelineConfig.from_dict(json.loads(next(callbacks["export_config"]())))
    assert exported.target_dropout_range == target
    assert exported.model_enrollment is (saved is True)
    _run_import(callbacks, monkeypatch)
    result = callbacks["sim_results"].get()
    assert result["config"]["seed"] == 7
    assert result["config"].get("model_enrollment", False) is (saved is True)
    curve = CalibrationMap() if saved else CalibrationMap(LEGACY_CALIBRATION_DATA)
    applied = result["dropout_targeting"]
    assert applied["target_range"] == target
    assert applied["estimated_base_rate"] == curve.estimate_from_range(target, 1).estimated_dropout_base_rate
    callbacks["_reset_config"]()
    inputs.update(queued)
    callbacks["_confirm_import"]()
    assert inputs["model_enrollment"] is True
    assert callbacks["base_config"].get().target_dropout_range is None


def test_unmeasured_target_horizon_blocks_import_and_later_edits(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    config = PipelineConfig(target_dropout_range=(.2, .4))
    payload = replace(config, n_semesters=5).to_dict()
    _assert_rejected(tmp_path, monkeypatch, json.dumps(payload).encode(), "target_dropout_range")
    callbacks, inputs, queued, notices = _transaction(monkeypatch)
    callbacks["_start_import"](prepare_dashboard_import(config.to_dict()))
    inputs.update(queued)
    callbacks["_confirm_import"]()
    inputs.update(n_semesters=5)
    callbacks["_run_simulation"]()
    assert "target_dropout_range" in notices[-1]
    assert callbacks["sim_results"].get() == {"old": 1}
    assert list(callbacks["export_config"]()) == []
    assert "target_dropout_range" in notices[-1]
    assert not (tmp_path / "output").exists()


def test_partial_browser_acknowledgement_blocks_actions_and_reset_supersedes_it(monkeypatch):
    callbacks, inputs, queued, notices = _transaction(monkeypatch)
    config = _custom_config()
    callbacks["_start_import"](prepare_dashboard_import(config.to_dict()))
    inputs.update(queued, seed=42)
    callbacks["_confirm_import"]()
    assert not notices
    assert callbacks["pending_import"].get() is not None
    assert list(callbacks["export_config"]()) == []
    callbacks["_run_simulation"]()
    callbacks["_preset_high_risk"]()
    assert callbacks["base_config"].get() == config
    assert callbacks["sim_results"].get() == {"old": 1}
    assert len(notices) == 3 and all("pending" in msg for msg in notices)
    callbacks["_reset_config"]()
    inputs.update(queued, import_generation=1)
    callbacks["_confirm_import"]()
    assert callbacks["pending_import"].get() is not None
    inputs.update(queued)
    callbacks["_confirm_import"]()
    assert callbacks["pending_import"].get() is None
    assert callbacks["base_config"].get() == PipelineConfig()
    assert callbacks["sim_results"].get() == {"old": 1}


def test_seed_zero_edit_export_run_and_preset_use_the_same_base(monkeypatch):
    callbacks, inputs, queued, notices = _transaction(monkeypatch)
    config = _custom_config()
    callbacks["_start_import"](prepare_dashboard_import(config.to_dict()))
    inputs.update(queued, return_threshold=.4000000002)
    callbacks["_confirm_import"]()
    assert notices == ["Settings applied."]
    assert "engagement_recovery" in str(callbacks["imported_settings"]())
    assert callbacks["sim_results"].get() == {"old": 1}
    exported = PipelineConfig.from_dict(json.loads(next(callbacks["export_config"]())))
    assert exported == config and not config.grading_config.dual_hurdle
    inputs.update(seed=0, hurdle_final_enabled=False, grading_dual_hurdle=True,
                  return_threshold=.4000000008)
    updated = PipelineConfig.from_dict(json.loads(next(callbacks["export_config"]())))
    assert updated.seed == 0
    assert updated.enrollment_config.return_threshold == .4000000008
    assert updated.grading_config.component_pass_thresholds == {"midterm": .42}
    assert list(updated.persona_config.gender_distribution) == ["female", "male"]
    calls = []

    def capture(config, n_students):
        calls.append(config)
        return {"students": n_students}

    _run_import(callbacks, monkeypatch, worker=capture)
    assert calls[0].enrollment_config.return_threshold == .4000000008
    assert calls == [replace(updated, output_dir=str(app.validate_output_dir(updated.output_dir)))]
    assert callbacks["sim_results"].get() == {"students": 20}
    callbacks["_preset_high_risk"]()
    assert callbacks["base_config"].get() == dict_to_config(PRESETS["high_risk"], base_config=PipelineConfig())


def test_echo_tolerance_only_accepts_ui_representation_error():
    assert widget_matches(.2, .2 + 1e-10)
    assert not widget_matches(.2, .2 + 1e-7)
    assert not widget_matches(0, False)
    assert not widget_matches(1.0, True)


def test_user_edits_rebalance_both_controls_only_outside_an_import(monkeypatch):
    callbacks, inputs, queued, notices = _transaction(monkeypatch)
    field = "persona_gender_distribution"
    inputs[f"{field}_female_num"] = .65
    callbacks["pending_import"].set(prepare_dashboard_import(PipelineConfig().to_dict()))
    callbacks["_sync_distribution"](field, "female", numeric=True)
    assert not queued
    callbacks["pending_import"].set(None)
    callbacks["_sync_distribution"](field, "female", numeric=True)
    assert queued[f"{field}_female"] == .65
    assert queued[f"{field}_male"] == queued[f"{field}_male_num"] == .35
    inputs.update(queued)
    inputs[f"{field}_female_num"] = .555
    callbacks["_sync_distribution"](field, "female", numeric=True)
    assert "step" in notices[-1]
    assert queued[f"{field}_female_num"] == .65
