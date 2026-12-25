"""Regression tests for assessment coverage in rendered reports and exports."""

import ast
import inspect
import json
from types import SimpleNamespace

import pytest

from synthed.benchmarks.generator import BenchmarkGenerator
from synthed.pipeline import SynthEdPipeline
from synthed.pipeline_config import PipelineConfig
from synthed.validation.report_contract import summarize_results


def test_privacy_limitations_reach_report_json_and_scorecard():
    """Custom records and text retain the measured grouping with an accessible, limited claim."""
    pytest.importorskip("shiny")
    from synthed.dashboard.components.calibrate_panel import _scorecard_row
    from synthed.validation import SyntheticDataValidator

    students = [{"student_id": str(i), "age": 30, "gender": "female",
                 "socioeconomic_level": "middle", "backstory": '<script>alert("input")</script>'}
                for i in range(2)]
    report = SyntheticDataValidator().validate_all(students, [])
    row = next(r for r in report["results"] if r["test"] == "k_anonymity")
    assert (row["synthetic"], row["reference"], row["passed"], row["status"]) == (2.0, 1.0, True, "passed")
    html = str(_scorecard_row(row))
    assert "title=" in html and "aria-label=" in html
    for text in ("Quasi-identifiers: age, gender, socioeconomic_level.",
                 "does not verify input provenance", "formal anonymity", "separate privacy assessment."):
        assert text in row["details"] and text in html
    assert "privacy risk is inherently zero" not in html
    assert "<script>" not in html


def _mixed_validation():
    """Provide legacy rows plus one explicitly unassessed modern row."""
    return {"summary": {"passed": 99, "total_tests": 99}, "results": [
        {"test": "age_distribution", "passed": True},
        {"test": "age_distribution", "passed": False},
        {"test": "privacy_uniqueness", "passed": False, "status": "not_assessed",
         "synthetic": None, "reference": None, "p_value": None,
         "details": "reason=<empty cohort>"},
    ]}


@pytest.mark.parametrize("lang,label", [("en", "Not assessed"), ("tr", "Değerlendirilemedi")])
def test_html_reports_assessed_denominator_and_visible_escaped_reason(monkeypatch, lang, label):
    """N/A is separate from failure and its reason remains escaped HTML."""
    pytest.importorskip("jinja2")
    from synthed.report import generator
    from synthed.report.generator import ReportGenerator

    monkeypatch.setattr(generator, "_fig_to_b64", lambda fig: "image")
    html = ReportGenerator({"validation": _mixed_validation()}, lang=lang).render_html()
    assert "1 / 2" in html
    assert label in html
    assert "reason=&lt;empty cohort&gt;" in html
    assert "result-not-assessed" in html


def test_report_radar_excludes_unassessed_categories(monkeypatch):
    """The radar uses assessed rows only, including the category denominator."""
    pytest.importorskip("plotly")
    from synthed.dashboard import charts
    from synthed.report import generator

    captured = []
    original = charts.validation_radar

    def capture(scores):
        """Record radar inputs while retaining the actual figure rendering."""
        captured.append(scores)
        return original(scores)

    monkeypatch.setattr(charts, "validation_radar", capture)
    monkeypatch.setattr(generator, "_fig_to_b64", lambda fig: "image")
    generator.ReportGenerator({})._render_charts({}, {}, _mixed_validation())
    assert captured == [{"Marginal distributions": 0.5}]


def test_scorecard_distinguishes_not_assessed_from_failure():
    """Coverage and reason must be visible without a failure cross on N/A."""
    pytest.importorskip("shiny")
    from synthed.dashboard.components.calibrate_panel import _scorecard_row, scorecard_table

    rows = _mixed_validation()["results"]
    row_html = str(_scorecard_row(rows[-1]))
    assert "N/A" in row_html
    assert "✗" not in row_html
    assert "reason=&lt;empty cohort&gt;" in row_html
    html = str(scorecard_table(rows))
    assert "1/2 tests passed" in html
    assert "1 not assessed" in html
    assert "3 total" in html


@pytest.mark.parametrize("name,expected", [
    ("validation_passed", "1/2"),
    ("validation_passed_sub", "assessed checks passed; 1 not assessed; 3 total"),
])
def test_dashboard_callbacks_use_shared_counts_and_coverage(name, expected):
    """Execute the real nested callback body without a reactive session."""
    pytest.importorskip("shiny")
    from synthed.dashboard import app

    tree = ast.parse(inspect.getsource(app))
    callback = next(node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef) and node.name == name)
    callback.decorator_list = []
    namespace = dict(vars(app))
    namespace["sim_results"] = SimpleNamespace(get=lambda: {"validation": _mixed_validation()})
    exec(compile(ast.Module(body=[callback], type_ignores=[]), app.__file__, "exec"), namespace)
    assert namespace[name]() == expected


def test_benchmark_report_discloses_assessment_coverage():
    """Benchmark text must not score unassessed rows or trust stale totals."""
    text = BenchmarkGenerator._format_report([{"validation": _mixed_validation()}], 1)
    assert "1/2" in text
    assert "1 not assessed" in text
    assert "3 total" in text


@pytest.mark.parametrize("rows,expected", [
    ([{"passed": True}] * 17 + [{"passed": False}] * 3, "17/20"),
    ([{"passed": True}] * 20, "20/20"),
    ([{"passed": False, "status": "not_assessed"}], "—"),
    ([], "—"),
])
def test_dashboard_card_shows_counts_and_no_letter(rows, expected):
    """The card states passed of assessed, and a dash when nothing was assessed."""
    pytest.importorskip("shiny")
    from synthed.dashboard import app

    tree = ast.parse(inspect.getsource(app))
    callback = next(node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef) and node.name == "validation_passed")
    callback.decorator_list = []
    namespace = dict(vars(app))
    namespace["sim_results"] = SimpleNamespace(get=lambda: {"validation": {"results": rows}})
    exec(compile(ast.Module(body=[callback], type_ignores=[]), app.__file__, "exec"), namespace)
    assert namespace["validation_passed"]() == expected


@pytest.mark.parametrize("name,expected", [
    ("validation_passed", "3/4"),
    ("validation_passed_sub", "assessed checks passed; 0 not assessed; 4 total"),
])
def test_dashboard_preserves_summary_only_historical_reports(name, expected):
    """Absence of historical rows must not turn the counts of an old report into a dash."""
    pytest.importorskip("shiny")
    from synthed.dashboard import app

    report = {"validation": {"summary": {"total_tests": 4, "passed": 3, "failed": 1,
                                         "pass_rate": 0.75, "overall_quality": "B (Good)"}}}
    callback = next(node for node in ast.walk(ast.parse(inspect.getsource(app)))
                    if isinstance(node, ast.FunctionDef) and node.name == name)
    callback.decorator_list = []
    namespace = dict(vars(app))
    namespace["sim_results"] = SimpleNamespace(get=lambda: report)
    exec(compile(ast.Module(body=[callback], type_ignores=[]), app.__file__, "exec"), namespace)
    assert namespace[name]() == expected


@pytest.mark.parametrize("seed", [42, 7, 123])
def test_pipeline_rejects_non_finite_report_before_writing(tmp_path, monkeypatch, seed):
    """A malformed validator cannot publish nonstandard JSON as a report."""
    pipeline = SynthEdPipeline(config=PipelineConfig(output_dir=str(tmp_path), seed=seed))
    bad_report = {"summary": {"passed": 1, "total_tests": 1},
                  "results": [{"passed": True, "synthetic": float("nan")}]}
    monkeypatch.setattr(pipeline.validator, "validate_all", lambda *args, **kwargs: bad_report)
    with pytest.raises(ValueError, match="Out of range float"):
        pipeline.run(n_students=12)
    assert not (tmp_path / "pipeline_report.json").exists()


def _levelled_validation():
    return {"results": [
        {"test": "age_distribution", "level": 1, "passed": True},
        {"test": "gpa_distribution", "level": 1, "passed": False},
        {"test": "gpa_dropout_correlation", "level": 2, "passed": True},
        {"test": "backstory_coverage", "level": 5, "passed": False, "status": "not_assessed",
         "synthetic": None, "reference": None, "p_value": None, "details": "no backstories"},
    ]}


@pytest.mark.parametrize("lang,level_name,kpi", [
    ("en", "2. Correlation structure", "Validation Checks Passed"),
    ("tr", "2. Korelasyon yapısı", "Geçen Doğrulama Kontrolleri"),
])
def test_html_report_shows_counts_per_level_and_no_letter(monkeypatch, lang, level_name, kpi):
    pytest.importorskip("jinja2")
    from synthed.report import generator
    from synthed.report.generator import ReportGenerator

    monkeypatch.setattr(generator, "_fig_to_b64", lambda fig: "image")
    html = ReportGenerator({"validation": _levelled_validation()}, lang=lang).render_html()
    assert kpi in html
    assert '<div class="kpi-value">2 / 3</div>' in html
    assert level_name in html
    assert "validation-grade-badge" not in html
    for letter in ("A (Excellent)", "B (Good)", "C (Acceptable)", "D (Poor)", "F (Unacceptable)"):
        assert letter not in html


def test_html_report_of_an_older_summary_has_no_level_table_and_no_letter(monkeypatch):
    pytest.importorskip("jinja2")
    from synthed.report import generator
    from synthed.report.generator import ReportGenerator

    monkeypatch.setattr(generator, "_fig_to_b64", lambda fig: "image")
    old = {"summary": {"total_tests": 4, "passed": 3, "failed": 1, "pass_rate": 0.75,
                       "overall_quality": "B (Good)"}}
    html = ReportGenerator({"validation": old}).render_html()
    assert '<div class="kpi-value">3 / 4</div>' in html
    assert "B (Good)" not in html
    assert "Validation level" not in html


def test_benchmark_report_lists_counts_per_level_and_no_letter():
    text = BenchmarkGenerator._format_report([{"validation": _levelled_validation()}], 1)
    assert "- **Validation:** 2/3 passed; 1 not assessed; 4 total" in text
    assert "  - Level 1 (Marginal distributions): 1/2 passed; 0 not assessed; 2 total" in text
    assert "  - Level 5 (Backstory): 0/0 passed; 1 not assessed; 1 total" in text
    assert "N/A (" not in text


def test_report_file_of_a_run_without_assessed_checks_has_no_share(tmp_path, monkeypatch, seed=42):
    """The saved report carries null for the share, as strict JSON."""
    rows = [{"test": "a", "passed": False, "status": "not_assessed", "details": "empty sample"}]
    pipeline = SynthEdPipeline(config=PipelineConfig(output_dir=str(tmp_path), seed=seed))
    monkeypatch.setattr(
        pipeline.validator, "validate_all",
        lambda *args, **kwargs: {"summary": summarize_results(rows), "results": rows},
    )
    report = pipeline.run(n_students=20)
    saved = json.loads((tmp_path / "pipeline_report.json").read_text())
    assert report["validation"]["summary"]["pass_rate"] is None
    assert saved["validation"]["summary"]["pass_rate"] is None
    assert saved["validation"]["summary"]["not_assessed"] == 1
