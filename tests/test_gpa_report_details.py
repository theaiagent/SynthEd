"""The scope of the GPA check is visible in both report tables."""

from html import unescape

import pytest

from synthed.pipeline import SynthEdPipeline
from synthed.pipeline_config import PipelineConfig


@pytest.mark.parametrize("consumer", ["html", "dashboard"])
def test_assessed_gpa_scope_is_visible_in_result_cell(monkeypatch, consumer):
    report = SynthEdPipeline(config=PipelineConfig(seed=42, output_dir=None)).run(n_students=200)
    row = next(row for row in report["validation"]["results"] if row["test"] == "gpa_distribution")
    assert row["status"] != "not_assessed" and row["details"]
    if consumer == "html":
        pytest.importorskip("jinja2")
        from synthed.report import generator

        monkeypatch.setattr(generator, "_fig_to_b64", lambda fig: "image")
        html = generator.ReportGenerator({"validation": {"results": [row]}}).render_html()
    else:
        pytest.importorskip("shiny")
        from synthed.dashboard.components.calibrate_panel import _scorecard_row

        html = str(_scorecard_row(row))
    cells = html.split("<td>gpa_distribution</td>", 1)[1].split("</tr>", 1)[0]
    assert row["details"] in unescape(cells)
