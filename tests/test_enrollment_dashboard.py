"""Enrollment settings, status counts and point-in-time plots in the UI."""

import json
import re
from collections import Counter
from unittest.mock import patch

import pytest

pytest.importorskip("shiny")
pytest.importorskip("plotly")

from synthed.dashboard import app
from synthed.dashboard.components.warnings import validate_config
from synthed.dashboard.config_bridge import (
    config_to_dict, dashboard_config_from_dict, dict_to_config,
)
from synthed.pipeline_config import PipelineConfig
from synthed.report import chart_data
from synthed.report.generator import ReportGenerator
from tests.test_dashboard import _dashboard_callback


def _report():
    # Twelve returns and one new departure between terms 2 and 3.
    rows = [
        dict(semester=1, enrolled=80, not_registered=0, withdrawn=20, removed=0,
             returned=0, dropouts=20, dropout_rate=.20, ever_left=20, ever_left_rate=.20),
        dict(semester=2, enrolled=60, not_registered=30, withdrawn=10, removed=0,
             returned=0, dropouts=40, dropout_rate=.40, ever_left=40, ever_left_rate=.40),
        dict(semester=3, enrolled=71, not_registered=18, withdrawn=10, removed=1,
             returned=12, dropouts=29, dropout_rate=.29, ever_left=41, ever_left_rate=.41),
    ]
    return {
        "config": {"model_enrollment": True, "n_semesters": 3, "semester_weeks": 14},
        "semester_summary": rows,
        "simulation_summary": {
            **rows[-1], "dropout_count": 29, "total_students": 100,
            "mean_dropout_week": 4, "std_dropout_week": 2,
        },
        "validation": {"enrollment_note": "Reference unchanged for enrollment."},
    }


@pytest.mark.parametrize("key,value", [("n_semesters", 9), ("seed", 0.1), ("seed", True)])
def test_dashboard_rejects_invalid_imports_before_applying_controls(key, value):
    data = PipelineConfig(model_enrollment=True).to_dict()
    data[key] = value
    with pytest.raises(ValueError, match=key):
        dashboard_config_from_dict(data)
    assert any(issue["level"] == "error" and key in issue["message"]
               for issue in validate_config({key: value, "model_enrollment": True}))


def test_pipeline_controls_and_flat_values_keep_enrollment_settings():
    vals = config_to_dict(PipelineConfig())
    vals.update(model_enrollment=True, return_threshold=.4123456, removal_after=6)
    exported = dict_to_config(vals).to_dict()
    for payload in (exported, {**vals, "__bridge_fallback": True}):
        loaded = dashboard_config_from_dict(json.loads(json.dumps(payload)))
        flat = config_to_dict(loaded)
        for key in ("model_enrollment", "return_threshold", "removal_after"):
            assert flat.get(key) == vals[key]
            assert f'id="{key}"' in str(app.app_ui)


def test_old_flat_target_is_preserved_only_for_offline_migration(tmp_path, monkeypatch):
    payload = {"__bridge_fallback": True, "persona_parameter_semantics": "population",
               "target_dropout_range": [.2, .4]}
    path = tmp_path / "target.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    notices = []
    monkeypatch.setattr(app.ui, "notification_show", lambda text, **kwargs: notices.append(text))
    _dashboard_callback("_import_config", None, import_config=[{"datapath": str(path)}])
    assert "__bridge_fallback" in notices[0]
    migrated = dashboard_config_from_dict(payload)
    assert migrated.model_enrollment is False
    assert migrated.target_dropout_range == (.2, .4)


@pytest.mark.parametrize("enabled", [True, False])
def test_import_updates_widgets_and_resets_old_files(tmp_path, monkeypatch, enabled):
    changed = {}
    for kind in ("checkbox", "numeric", "slider", "text"):
        monkeypatch.setattr(app.ui, f"update_{kind}", lambda key, value: changed.update({key: value}))
    monkeypatch.setattr(app.ui, "update_select", lambda key, selected: changed.update({key: selected}))
    monkeypatch.setattr(app.ui, "notification_show", lambda *args, **kwargs: None)
    payload = PipelineConfig(n_semesters=4, seed=7).to_dict()
    payload.pop("model_enrollment")
    payload.pop("enrollment_config")
    if enabled:
        payload.update(model_enrollment=True, enrollment_config={"return_threshold": .41, "removal_after": 2})
    path = tmp_path / "settings.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    _dashboard_callback("_import_config", None, import_config=[{"datapath": str(path)}])
    assert changed["model_enrollment"] is enabled
    assert changed["return_threshold"] == (.41 if enabled else .40)
    assert changed["removal_after"] == (2 if enabled else 4)
    assert (changed["n_semesters"], changed["seed"]) == (4, 7)


@pytest.mark.parametrize("key,value", [
    ("return_threshold", None), ("return_threshold", 1.1),
    ("removal_after", None), ("removal_after", 0), ("removal_after", 1.5),
])
def test_bad_enrollment_inputs_are_actionable_preflight_errors(key, value):
    issues = validate_config({"model_enrollment": True, key: value})
    assert any(issue["level"] == "error" and key in issue["message"] for issue in issues)


def test_flat_settings_cannot_silently_discard_nested_enrollment_rules():
    with pytest.raises(ValueError, match="nested enrollment_config"):
        dashboard_config_from_dict({
            "__bridge_fallback": True, "persona_parameter_semantics": "population",
            "model_enrollment": True, "enrollment_config": {"removal_after": 2},
        })


def test_dashboard_shows_current_counts_even_when_the_rate_falls():
    report = _report()
    assert _dashboard_callback("dropout_rate_sub", report)[0] == "29 / 100"
    layout = str(_dashboard_callback("results_area", report)[0])
    assert "Reference unchanged for enrollment." in layout
    assert "Cumulative Dropout" not in layout
    _check_table(layout)
    scorecard = str(_dashboard_callback("calibrate_area", report)[0])
    assert "Reference unchanged for enrollment." in scorecard
    chart = str(_dashboard_callback("chart_dropout", report)[0])
    assert "Ever left" in chart and "Cumulative Dropout" not in chart


def _check_table(html):
    for header in ("Enrolled", "Not registered", "Withdrawn", "Removed", "Returned",
                   "Current dropout", "Ever left"):
        assert header in html
    cells = re.findall(r"<td>([^<]+)</td>", html)
    assert cells[:24] == [
        "1", "80", "0", "20", "0", "0", "20 (20.0%)", "20 (20.0%)",
        "2", "60", "30", "10", "0", "0", "40 (40.0%)", "40 (40.0%)",
        "3", "71", "18", "10", "1", "12", "29 (29.0%)", "41 (41.0%)",
    ]


def test_html_uses_recorded_semester_rates_without_inventing_a_week():
    pytest.importorskip("jinja2")
    report = _report()
    assert not chart_data.weekly_dropouts(report).values
    with patch("synthed.report.generator.figure_to_png", return_value=b"image") as render:
        html = ReportGenerator(report).render_html()
    assert "Reference unchanged for enrollment." in html
    _check_table(html)
    fig = render.call_args_list[3].args[0]
    assert list(fig.data[0].x) == [1, 2, 3]
    assert list(fig.data[0].y) == [.20, .40, .29]
    assert list(fig.data[1].y) == [.20, .40, .41]
    assert "Cumulative Dropout" not in html


@pytest.mark.parametrize("lang,caption,headings,note", [
    ("en", "Enrollment at semester close", list(chart_data.ENROLLMENT_COLUMNS),
     chart_data.ENROLLMENT_NOTE),
    ("tr", "Dönem sonunda kayıt durumu",
     ["Dönem", "Kayıtlı", "Kayıt yenilemeyen", "Ayrılan", "Kaydı silinen", "Geri dönen",
      "Güncel bırakma", "En az bir kez ayrılan"],
     "Güncel bırakma, dönem sonunda kayıtlı olmayan herkesi sayar."),
])
def test_html_enrollment_table_uses_the_report_language(lang, caption, headings, note):
    pytest.importorskip("jinja2")
    with patch("synthed.report.generator.figure_to_png", return_value=b"image"):
        html = ReportGenerator(_report(), lang=lang).render_html()
    assert f"<caption>{caption}</caption>" in html
    assert re.findall(r'<th scope="col">([^<]+)</th>', html) == headings
    assert note in html


def test_enabled_report_without_status_rows_cannot_revert_to_a_cumulative_plot():
    report = _report()
    del report["semester_summary"]
    with pytest.raises(ValueError, match="semester_summary"):
        _dashboard_callback("chart_dropout", report)


def test_single_semester_plot_labels_only_the_observed_semester():
    from synthed.dashboard.charts import enrollment_timeline

    # Automatic tick placement also labels semesters 0 and 2 for a single point.
    fig = enrollment_timeline([{"semester": 1, "dropout_rate": 1.0, "ever_left_rate": 1.0}])
    assert fig.layout.xaxis.tickvals == (1,)
    assert [tuple(trace.y) for trace in fig.data] == [(1.0,), (1.0,)]


def test_dashboard_and_html_reconcile_every_semester_with_the_saved_history(tmp_path, monkeypatch):
    pytest.importorskip("jinja2")
    from tests.test_enrollment_reporting import _mixed_cohort, _rows

    report = _mixed_cohort(tmp_path, monkeypatch)
    saved = json.loads((tmp_path / "pipeline_report.json").read_text(encoding="utf-8"))
    dashboard = str(_dashboard_callback("results_area", report)[0])
    with patch("synthed.report.generator.figure_to_png", return_value=b"image"):
        html = ReportGenerator(saved).render_html()
    history = _rows(tmp_path / "enrollment_history.csv")
    cells = []
    for semester in range(1, 5):
        term = [row for row in history if int(row["semester"]) == semester]
        counts = Counter(row["enrollment_status"] for row in term)
        assert sum(counts.values()) == 5
        returned = sum(int(row["returned"]) for row in term)
        ever = sum(int(row["ever_left"]) for row in term)
        current = 5 - counts["enrolled"]
        cells.extend([
            str(semester), str(counts["enrolled"]), str(counts["not_registered"]),
            str(counts["withdrawn"]), str(counts["removed"]), str(returned),
            f"{current} ({current / 5:.1%})", f"{ever} ({ever / 5:.1%})",
        ])
    for rendered in (dashboard, html):
        assert re.findall(r"<td>([^<]+)</td>", rendered)[:len(cells)] == cells
        assert "current non-enrollees with an observed withdrawal week" in rendered
        assert "single-term" in rendered
        assert "Cumulative Dropout" not in rendered
