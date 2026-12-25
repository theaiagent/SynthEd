"""Tests for SynthEd report generation module."""

from __future__ import annotations

import pytest

pytest.importorskip("jinja2", reason="Report tests require jinja2")
pytest.importorskip("plotly", reason="Report tests require plotly")

import base64
import os
import stat
import sys
from unittest.mock import patch

import plotly.graph_objects as go

import synthed.report
from synthed.report import ReportRenderingError
from synthed.report.charts import age_distribution_chart, employment_chart, figure_to_png, gender_distribution_chart
from synthed.report.generator import ReportGenerator, _atomic_write
from synthed.validation.report_contract import validation_summary

_RENDER_TARGET = "synthed.report.generator.figure_to_png"
_MOCK_PNG = b"\x89PNG\r\n\x1a\n" + b"mock-chart"
_MOCK_PNG_SRC = 'src="data:image/png;base64,' + base64.b64encode(_MOCK_PNG).decode("ascii") + '"'
_EMPTY_PNG_SRC = 'src="data:image/png;base64,"'


@pytest.fixture(scope="session")
def chromium_available():
    """Check that Playwright Chromium binary is installed.

    Without a browser the tests that need one are skipped, unless
    ``SYNTHED_REQUIRE_CHROMIUM=1`` says that it must be there (as in CI): then they fail.
    """
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            browser = p.chromium.launch()
            browser.close()
    except Exception as exc:
        if os.environ.get("SYNTHED_REQUIRE_CHROMIUM") == "1":
            pytest.fail(f"SYNTHED_REQUIRE_CHROMIUM=1 but Chromium did not start: {exc}")
        pytest.skip("Chromium browser not available (run: playwright install chromium)")


@pytest.fixture
def stub_renderer():
    """Replace the browser-backed chart renderer with fixed PNG bytes."""
    with patch(_RENDER_TARGET, return_value=_MOCK_PNG) as renderer:
        yield renderer


def _make_report_data() -> dict:
    """Minimal pipeline.run() return dict for testing."""
    return {
        "pipeline": "SynthEd v0.1.0-test",
        "config": {
            "n_students": 100,
            "seed": 42,
            "llm_enabled": False,
            "semester_weeks": 14,
            "courses": 4,
        },
        "timing": {
            "generation_sec": 0.5,
            "simulation_sec": 1.2,
            "export_sec": 0.3,
            "validation_sec": 0.8,
        },
        "population_summary": {
            "total_students": 100,
            "age_mean": 30.5,
            "age_std": 8.2,
            "gender_distribution": {"male": 0.55, "female": 0.45},
            "employment_intensity_mean": 0.69,
            "family_responsibility_mean": 0.35,
            "financial_stress_mean": 0.55,
            "gpa_mean": 3.03,
            "gpa_std": 0.75,
            "digital_literacy_mean": 0.50,
            "self_regulation_mean": 0.42,
            "learner_autonomy_mean": 0.50,
            "self_efficacy_mean": 0.55,
            "base_dropout_risk_mean": 0.25,
            "base_engagement_mean": 0.60,
            "motivation_distribution": {"intrinsic": 0.25, "extrinsic": 0.45, "amotivation": 0.30},
        },
        "simulation_summary": {
            "total_students": 100,
            "dropout_count": 28,
            "dropout_rate": 0.28,
            "mean_dropout_week": 8.5,
            "std_dropout_week": 3.2,
            "mean_final_engagement": 0.612,
            "std_final_engagement": 0.15,
            "mean_final_gpa": 2.45,
            "retained_students": 72,
        },
        "validation": {
            "summary": {
                "total_tests": 21,
                "passed": 17,
                "failed": 4,
                "pass_rate": 0.81,
                "overall_quality": "B",
            },
            "results": [
                {"test": "age_distribution", "metric": "KS-test", "synthetic": 30.2, "reference": 30.0, "p_value": 0.85, "passed": True},
                {"test": "gender_distribution", "metric": "chi-squared", "synthetic": 0.55, "reference": 0.55, "p_value": 0.92, "passed": True},
                {"test": "employment_distribution", "metric": "binomial", "synthetic": 0.68, "reference": 0.69, "p_value": 0.78, "passed": True},
                {"test": "dropout_rate_range", "metric": "range-check", "synthetic": 0.28, "reference": 0.31, "p_value": None, "passed": True},
                {"test": "gpa_mean", "metric": "t-test", "synthetic": 2.45, "reference": 3.03, "p_value": 0.12, "passed": True},
                {"test": "correlation_engagement_gpa", "metric": "Pearson-r", "synthetic": 0.45, "reference": 0.50, "p_value": 0.03, "passed": True},
                {"test": "correlation_self_reg_dropout", "metric": "Point-biserial", "synthetic": -0.30, "reference": -0.35, "p_value": 0.05, "passed": True},
                {"test": "engagement_trend", "metric": "slope-sign", "synthetic": -0.02, "reference": None, "p_value": None, "passed": True},
                {"test": "timing_dropout_peak", "metric": "range-check", "synthetic": 8.5, "reference": 7.0, "p_value": None, "passed": True},
                {"test": "attrition_curve", "metric": "shape", "synthetic": 0.85, "reference": 0.80, "p_value": 0.15, "passed": True},
                {"test": "temporal_engagement_decay", "metric": "monotone", "synthetic": -0.01, "reference": None, "p_value": None, "passed": True},
                {"test": "privacy_uniqueness", "metric": "k-anonymity", "synthetic": 5.0, "reference": 5.0, "p_value": None, "passed": True},
                {"test": "privacy_reidentification", "metric": "risk-score", "synthetic": 0.02, "reference": 0.05, "p_value": None, "passed": True},
                {"test": "motivation_distribution", "metric": "chi-squared", "synthetic": 0.25, "reference": 0.25, "p_value": 0.88, "passed": True},
                {"test": "self_regulation_mean", "metric": "t-test", "synthetic": 0.42, "reference": 0.42, "p_value": 0.95, "passed": True},
                {"test": "financial_stress_mean", "metric": "t-test", "synthetic": 0.55, "reference": 0.55, "p_value": 0.90, "passed": True},
                {"test": "goal_commitment_correlation", "metric": "Pearson-r", "synthetic": 0.35, "reference": 0.40, "p_value": 0.08, "passed": True},
                {"test": "coi_composite_correlation", "metric": "Pearson-r", "synthetic": 0.28, "reference": 0.30, "p_value": 0.12, "passed": False},
                {"test": "network_degree_correlation", "metric": "Pearson-r", "synthetic": 0.15, "reference": 0.20, "p_value": 0.04, "passed": False},
                {"test": "exhaustion_correlation", "metric": "Pearson-r", "synthetic": -0.22, "reference": -0.25, "p_value": 0.06, "passed": False},
                {"test": "sdt_needs_correlation", "metric": "Pearson-r", "synthetic": 0.32, "reference": 0.35, "p_value": 0.09, "passed": False},
            ],
        },
    }


class TestFigureToPng:
    """figure_to_png returns valid PNG bytes."""

    def test_returns_png_bytes(self, chromium_available):
        fig = go.Figure()
        fig.add_trace(go.Bar(x=["A", "B"], y=[1, 2]))
        result = figure_to_png(fig)
        assert isinstance(result, bytes)
        assert result[:8] == b"\x89PNG\r\n\x1a\n"


class TestDemographicsCharts:
    """Demographics chart functions return go.Figure."""

    def test_age_distribution_returns_figure(self):
        pop = {"age_mean": 30, "age_std": 8, "total_students": 100}
        fig = age_distribution_chart(pop)
        assert isinstance(fig, go.Figure)

    def test_gender_distribution_returns_figure(self):
        pop = {
            "gender_distribution": {"male": 0.55, "female": 0.45},
            "total_students": 100,
        }
        fig = gender_distribution_chart(pop)
        assert isinstance(fig, go.Figure)

    def test_employment_chart_returns_figure(self):
        pop = {"employment_intensity_mean": 0.69, "total_students": 100}
        fig = employment_chart(pop)
        assert isinstance(fig, go.Figure)


class TestReportGenerator:
    """ReportGenerator produces the expected HTML without a browser."""

    def test_render_html_returns_string(self, stub_renderer):
        html = ReportGenerator(report_data=_make_report_data()).render_html()
        assert isinstance(html, str)
        assert "<html" in html
        assert "SynthEd" in html

    def test_render_html_embeds_every_chart(self, stub_renderer):
        html = ReportGenerator(report_data=_make_report_data()).render_html()
        assert stub_renderer.call_count == 7  # six fixed charts and the radar
        assert html.count(_MOCK_PNG_SRC) == 7
        assert _EMPTY_PNG_SRC not in html

    def test_render_html_without_validation_omits_radar(self, stub_renderer):
        data = _make_report_data()
        del data["validation"]
        html = ReportGenerator(report_data=data).render_html()
        assert html.count(_MOCK_PNG_SRC) == 6
        assert _EMPTY_PNG_SRC not in html

    def test_render_html_contains_sections(self, stub_renderer):
        html = ReportGenerator(report_data=_make_report_data()).render_html()
        assert "Executive Summary" in html
        assert "Population Demographics" in html
        assert "Simulation Results" in html
        assert "Validation Report" in html
        assert "Configuration" in html

    def test_render_html_turkish(self, stub_renderer):
        html = ReportGenerator(report_data=_make_report_data(), lang="tr").render_html()
        assert "Yönetici Özeti" in html
        assert "Popülasyon Demografisi" in html
        assert "Simülasyon Sonuçları" in html
        assert "Doğrulama Raporu" in html
        assert "Yapılandırma" in html
        assert "Yaş" in html or "Cinsiyet" in html  # chart labels
        assert "Demografik" in html  # config group

    def test_render_html_contains_dynamic_values(self, stub_renderer):
        data = _make_report_data()
        html = ReportGenerator(report_data=data).render_html()
        assert "28.0%" in html  # dropout rate
        assert "100" in html    # n_students
        summary = validation_summary(data["validation"])
        kpi = f"{summary['passed']} / {summary['assessed_tests']}"
        assert summary["assessed_tests"] > 0
        assert f'<div class="kpi-value">{kpi}</div>' in html  # validation KPI

    def test_save_html_writes_rendered_document(self, tmp_path, stub_renderer):
        gen = ReportGenerator(report_data=_make_report_data())
        target = tmp_path / "report.html"
        gen.save_html(str(target))
        content = target.read_text(encoding="utf-8")
        assert content.startswith("<!DOCTYPE")
        assert content.count(_MOCK_PNG_SRC) == 7
        assert "Executive Summary" in content
        assert [p.name for p in tmp_path.iterdir()] == ["report.html"]

    def test_save_html_replaces_existing_file(self, tmp_path, stub_renderer):
        target = tmp_path / "report.html"
        target.write_text("previous", encoding="utf-8")
        ReportGenerator(report_data=_make_report_data()).save_html(str(target))
        assert target.read_text(encoding="utf-8").startswith("<!DOCTYPE")
        assert [p.name for p in tmp_path.iterdir()] == ["report.html"]

    def test_save_pdf_writes_rendered_bytes(self, tmp_path, stub_renderer):
        target = tmp_path / "report.pdf"
        with patch("synthed.report.generator._html_to_pdf", return_value=b"%PDF-mock") as to_pdf:
            ReportGenerator(report_data=_make_report_data()).save_pdf(str(target))
        assert _MOCK_PNG_SRC in to_pdf.call_args.args[0]
        assert target.read_bytes() == b"%PDF-mock"
        assert [p.name for p in tmp_path.iterdir()] == ["report.pdf"]


class TestRealBrowserRendering:
    """End-to-end rendering; skipped unless a Chromium browser can be launched."""

    def test_render_html_embeds_real_png(self, chromium_available):
        html = ReportGenerator(report_data=_make_report_data()).render_html()
        marker = 'src="data:image/png;base64,'
        assert html.count(marker) == 7
        assert _EMPTY_PNG_SRC not in html
        start = html.index(marker) + len(marker)
        encoded = html[start:html.index('"', start)]
        assert base64.b64decode(encoded)[:8] == b"\x89PNG\r\n\x1a\n"

    def test_render_pdf_returns_bytes(self, chromium_available):
        pdf = ReportGenerator(report_data=_make_report_data()).render_pdf()
        assert isinstance(pdf, bytes)
        assert pdf[:5] == b"%PDF-"

    def test_save_pdf(self, tmp_path, chromium_available):
        target = tmp_path / "report.pdf"
        ReportGenerator(report_data=_make_report_data()).save_pdf(str(target))
        assert target.read_bytes()[:5] == b"%PDF-"


class TestRenderFailure:
    """A chart that cannot be rendered stops the report instead of degrading it."""

    def test_report_does_not_write_on_render_failure(self, tmp_path):
        target = tmp_path / "report.html"
        target.write_text("previous", encoding="utf-8")
        with patch(_RENDER_TARGET, side_effect=ImportError("playwright missing")):
            with pytest.raises(RuntimeError, match="render|Render"):
                ReportGenerator({
                    "population_summary": {"total_students": 4},
                    "simulation_summary": {"total_students": 4},
                }).save_html(str(target))
        assert target.read_text(encoding="utf-8") == "previous"
        assert [p.name for p in tmp_path.iterdir()] == ["report.html"]

    def test_render_html_never_returns_empty_image_source(self):
        html = ""
        with patch(_RENDER_TARGET, side_effect=ImportError("playwright missing")):
            with pytest.raises(ReportRenderingError):
                html = ReportGenerator(_make_report_data()).render_html()
        assert html == ""

    def test_missing_dependency_is_the_cause(self):
        cause = ModuleNotFoundError("No module named 'playwright'", name="playwright")
        with patch(_RENDER_TARGET, side_effect=cause):
            with pytest.raises(ReportRenderingError) as excinfo:
                ReportGenerator(_make_report_data()).render_html()
        assert excinfo.value.__cause__ is cause
        message = str(excinfo.value)
        assert "No module named 'playwright'" in message
        assert 'pip install "synthedu[report]"' in message
        assert "python -m playwright install chromium" in message

    def test_missing_browser_binary_is_the_cause(self):
        cause = Exception(
            "BrowserType.launch: Executable doesn't exist at /browsers/chromium/chrome\n"
            "Looks like Playwright was just installed or updated."
        )
        with patch(_RENDER_TARGET, side_effect=cause):
            with pytest.raises(ReportRenderingError) as excinfo:
                ReportGenerator(_make_report_data()).render_html()
        assert excinfo.value.__cause__ is cause
        message = str(excinfo.value)
        assert "Executable doesn't exist" in message
        assert "Looks like Playwright" not in message  # only the first line is quoted
        assert "python -m playwright install chromium" in message

    def test_general_renderer_failure_is_the_cause(self):
        cause = TimeoutError("waiting for selector .js-plotly-plot")
        with patch(_RENDER_TARGET, side_effect=cause):
            with pytest.raises(ReportRenderingError) as excinfo:
                ReportGenerator(_make_report_data()).render_html()
        assert excinfo.value.__cause__ is cause
        assert "TimeoutError: waiting for selector" in str(excinfo.value)

    def test_empty_renderer_output_is_rejected(self):
        with patch(_RENDER_TARGET, return_value=b""):
            with pytest.raises(ReportRenderingError, match="no image data"):
                ReportGenerator(_make_report_data()).render_html()

    def test_stops_at_first_chart_failure(self, caplog):
        with patch(_RENDER_TARGET, side_effect=OSError("renderer down")) as renderer:
            with caplog.at_level("DEBUG", logger="synthed.report"):
                with pytest.raises(ReportRenderingError):
                    ReportGenerator(_make_report_data()).render_html()
        assert renderer.call_count == 1
        assert caplog.records == []

    def test_context_error_is_not_reported_as_render_failure(self, stub_renderer):
        cause = ValueError("bad report data")
        with patch("synthed.report.generator.age_distribution_chart", side_effect=cause):
            with pytest.raises(ValueError) as excinfo:
                ReportGenerator(_make_report_data()).render_html()
        assert excinfo.value is cause

    def test_template_error_is_not_reported_as_render_failure(self, stub_renderer):
        import jinja2

        cause = jinja2.TemplateError("broken template")
        with patch("jinja2.Template.render", side_effect=cause):
            with pytest.raises(jinja2.TemplateError) as excinfo:
                ReportGenerator(_make_report_data()).render_html()
        assert excinfo.value is cause

    def test_missing_jinja2_is_a_render_failure(self, stub_renderer):
        with patch.dict(sys.modules, {"jinja2": None}):
            with pytest.raises(ReportRenderingError, match="synthedu\\[report\\]") as excinfo:
                ReportGenerator(_make_report_data()).render_html()
        assert isinstance(excinfo.value.__cause__, ImportError)

    def test_save_html_failure_creates_no_file(self, tmp_path):
        target = tmp_path / "report.html"
        with patch(_RENDER_TARGET, side_effect=OSError("renderer down")):
            with pytest.raises(ReportRenderingError):
                ReportGenerator(_make_report_data()).save_html(str(target))
        assert list(tmp_path.iterdir()) == []

    def test_save_pdf_failure_keeps_existing_file(self, tmp_path, stub_renderer):
        target = tmp_path / "report.pdf"
        target.write_bytes(b"previous")
        cause = OSError("browser crashed")
        with patch("synthed.report.generator._html_to_pdf", side_effect=cause):
            with pytest.raises(ReportRenderingError, match="PDF") as excinfo:
                ReportGenerator(_make_report_data()).save_pdf(str(target))
        assert excinfo.value.__cause__ is cause
        assert target.read_bytes() == b"previous"
        assert [p.name for p in tmp_path.iterdir()] == ["report.pdf"]

    def test_save_pdf_chart_failure_keeps_existing_file(self, tmp_path):
        target = tmp_path / "report.pdf"
        target.write_bytes(b"previous")
        with patch(_RENDER_TARGET, side_effect=ImportError("playwright missing")):
            with pytest.raises(ReportRenderingError):
                ReportGenerator(_make_report_data()).save_pdf(str(target))
        assert target.read_bytes() == b"previous"

    def test_failed_write_keeps_existing_file_and_cleans_up(self, tmp_path):
        target = tmp_path / "report.html"
        target.write_text("previous", encoding="utf-8")
        with patch("synthed.report.generator.os.replace", side_effect=OSError("disk full")):
            with pytest.raises(OSError, match="disk full"):
                _atomic_write(target, "new")
        assert target.read_text(encoding="utf-8") == "previous"
        assert [p.name for p in tmp_path.iterdir()] == ["report.html"]

    @pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="needs FIFOs")
    def test_target_that_is_not_a_regular_file_is_not_replaced(self, tmp_path):
        target = tmp_path / "pipe"
        os.mkfifo(target)
        with pytest.raises(ValueError, match="not a regular file"):
            _atomic_write(target, "new")
        assert stat.S_ISFIFO(target.stat().st_mode)
        assert [p.name for p in tmp_path.iterdir()] == ["pipe"]

    def test_directory_target_is_rejected(self, tmp_path):
        with pytest.raises(ValueError, match="not a regular file"):
            _atomic_write(tmp_path, "new")

    @pytest.mark.skipif(os.name != "posix", reason="POSIX permission bits")
    def test_replacement_is_never_more_permissive_than_the_target(self, tmp_path):
        target = tmp_path / "report.html"
        target.write_text("previous", encoding="utf-8")
        target.chmod(0o600)
        seen = []
        replace = os.replace

        def observe(source, destination):
            seen.append(stat.S_IMODE(os.stat(source).st_mode))
            replace(source, destination)

        with patch("synthed.report.generator.os.replace", side_effect=observe):
            _atomic_write(target, "new")
        # The replacement already has the target's bits when it is published.
        assert seen == [0o600]
        assert target.read_text(encoding="utf-8") == "new"

    @pytest.mark.skipif(os.name != "posix", reason="POSIX permission bits")
    def test_failed_permission_step_leaves_the_previous_report(self, tmp_path):
        target = tmp_path / "report.html"
        target.write_text("previous", encoding="utf-8")
        target.chmod(0o644)
        with patch("synthed.report.generator.os.fchmod", side_effect=OSError("refused")):
            with pytest.raises(OSError, match="refused"):
                _atomic_write(target, "new")
        assert target.read_text(encoding="utf-8") == "previous"
        assert stat.S_IMODE(target.stat().st_mode) == 0o644
        assert [p.name for p in tmp_path.iterdir()] == ["report.html"]

    def test_unencodable_text_creates_nothing(self, tmp_path):
        target = tmp_path / "report.html"
        with pytest.raises(UnicodeEncodeError):
            _atomic_write(target, "lone surrogate \ud800")
        assert list(tmp_path.iterdir()) == []

    @pytest.mark.skipif(os.name != "posix", reason="POSIX permission bits")
    def test_special_permission_bits_are_not_copied(self, tmp_path):
        target = tmp_path / "report.html"
        target.write_text("previous", encoding="utf-8")
        target.chmod(0o4750)
        _atomic_write(target, "new")
        assert stat.S_IMODE(target.stat().st_mode) == 0o750


class TestPackageExports:
    """The report package exposes its error type and install guidance."""

    def test_error_type_is_exported(self):
        assert issubclass(ReportRenderingError, RuntimeError)
        assert "ReportRenderingError" in synthed.report.__all__
        assert "ReportGenerator" in synthed.report.__all__

    def test_unknown_attribute_raises_attribute_error(self):
        with pytest.raises(AttributeError):
            synthed.report.does_not_exist
