"""Public correlation reports distinguish expected directions from magnitudes."""

import json
from html import unescape

import pytest

from synthed.pipeline import SynthEdPipeline
from synthed.pipeline_config import PipelineConfig
from synthed.validation import SyntheticDataValidator

_DIRECTIONS = {
    "tinto_conscientiousness_dropout": "negative",
    "bandura_self_efficacy_engagement": "positive",
    "rovai_self_regulation_engagement": "positive",
    "bean_metzner_financial_stress_dropout": "positive",
    "tinto_goal_commitment_engagement": "positive",
    "moore_autonomy_engagement": "positive",
    "garrison_coi_engagement": "positive",
    "epstein_network_degree_engagement": "positive",
    "kember_cost_benefit_engagement": "positive",
}


def test_display_keeps_missing_or_malformed_expectations_empty():
    from synthed.validation.report_contract import display_reference

    assert display_reference({"reference": None, "expected_direction": []}) is None
    assert display_reference({"reference": 0.0, "expected_direction": "negative"}) == 0.0


@pytest.fixture(scope="module")
def validation():
    report = SynthEdPipeline(config=PipelineConfig(seed=7, output_dir=None)).run(n_students=200)
    return json.loads(json.dumps(report["validation"], allow_nan=False))


def test_standard_correlations_report_sign_without_a_numeric_target(validation):
    rows = {row["test"]: row for row in validation["results"]}
    for name, direction in _DIRECTIONS.items():
        row = rows[name]
        assert row["reference"] is None
        assert row["expected_direction"] == direction
        assert f"expected {direction}" in row["details"]
        assert not any(label in row["details"] for label in ("Poropat", "Rovai", "Epstein"))
        assert row["synthetic"] == row["statistic"]
        assert "one-sided p=" in row["details"]


def test_unassessed_correlations_still_identify_the_expected_direction():
    students = [{"student_id": "s", "age": 30, "gender": "female", "socioeconomic_level": "middle"}]
    rows = SyntheticDataValidator().validate_all(students, [])["results"]
    row = next(row for row in rows if row["test"] == "tinto_conscientiousness_dropout")
    assert row["status"] == "not_assessed" and "insufficient_pairs" in row["details"]
    assert row["reference"] is None
    assert row["expected_direction"] == "negative"


def test_html_displays_direction_in_the_reference_column(validation, monkeypatch):
    pytest.importorskip("jinja2")
    from synthed.report import generator

    monkeypatch.setattr(generator, "_fig_to_b64", lambda fig: "image")
    html = unescape(generator.ReportGenerator({"validation": validation}).render_html())
    for name, direction in _DIRECTIONS.items():
        cells = html.split(f"<td>{name}</td>", 1)[1].split("</tr>", 1)[0].split("<td>")
        sign = "r < 0" if direction == "negative" else "r > 0"
        assert cells[3].split("</td>", 1)[0] == sign


def test_dashboard_displays_direction_in_the_reference_column(validation):
    pytest.importorskip("shiny")
    from synthed.dashboard.components.calibrate_panel import _scorecard_row

    rows = {row["test"]: row for row in validation["results"]}
    for name, direction in _DIRECTIONS.items():
        html = unescape(str(_scorecard_row(rows[name])))
        sign = "r < 0" if direction == "negative" else "r > 0"
        assert html.split("<td>")[4].split("</td>", 1)[0] == sign
