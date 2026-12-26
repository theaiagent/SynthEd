"""Whole-year age validation through the public report, pipeline and its consumers."""

import warnings
from unittest.mock import patch

import numpy as np
import pytest
from scipy import stats

from synthed.agents.persona import PersonaConfig
from synthed.benchmarks.profiles import PROFILES
from synthed.pipeline import SynthEdPipeline
from synthed.pipeline_config import PipelineConfig
from synthed.validation import ReferenceStatistics, SyntheticDataValidator


def _age_row(ages, validator=None):
    students = [{"age": age, "gender": "female", "student_id": str(i)} for i, age in enumerate(ages)]
    report = (validator or SyntheticDataValidator()).validate_all(students, [])
    return next(row for row in report["results"] if row["test"] == "age_distribution")


@pytest.mark.parametrize("age_range", [(18, 55), (40, 60)])
def test_generator_matches_configured_age_distribution(age_range):
    seeds = (42, 7, 123)
    rejected = 0
    n = 200
    for seed in seeds:
        config = PipelineConfig(persona_config=PersonaConfig(age_range=age_range), seed=seed)
        pipeline = SynthEdPipeline(config=config)
        students = pipeline.factory.generate_population(n)
        row = _age_row([s.age for s in students], pipeline.validator)
        assert row["status"] in ("passed", "failed") and row["p_value"] is not None
        assert "internal consistency" in row["details"]
        assert "real population" in row["details"]
        rejected += row["status"] == "failed"
    alpha = pipeline.validator._effective_alpha(n)
    assert stats.binomtest(rejected, len(seeds), alpha).pvalue > pipeline.validator.alpha


def test_pipeline_rechecks_current_age_range_before_each_run():
    pipeline = SynthEdPipeline(config=PipelineConfig(output_dir=None))
    pipeline.config.persona_config.age_range = (60, 60)
    report = pipeline.run(n_students=12)
    row = next(r for r in report["validation"]["results"] if r["test"] == "age_distribution")
    assert row["status"] == "passed" and row["synthetic"] == 60
    pipeline.config.persona_config.age_range = (17, 20)
    with pytest.raises(ValueError, match="age_range"):
        pipeline.run(n_students=12)


def test_population_and_age_check_share_the_range_after_confirmation():
    config = PipelineConfig(output_dir=None, use_llm=True, cost_threshold=0.0)

    def decline_enrichment(message):
        config.persona_config.age_range = (60, 60)
        return False

    with patch("synthed.pipeline.LLMClient") as client:
        client.return_value.estimate_cost.return_value = 1.0
        client.return_value.cost_report.return_value = {}
        pipeline = SynthEdPipeline(config=config, confirm_callback=decline_enrichment)
        report = pipeline.run(n_students=12, enrich_personas=True)
    row = next(r for r in report["validation"]["results"] if r["test"] == "age_distribution")
    assert row["synthetic"] == 60
    assert row["status"] == "passed"


@pytest.mark.parametrize("age_range", [(30, 29), (17, 20), (20, float("inf"))])
def test_direct_validator_rejects_invalid_ranges(age_range):
    with pytest.raises(ValueError, match="age_range"):
        SyntheticDataValidator(age_range=age_range)


@pytest.mark.parametrize("consumer", ["html", "dashboard"])
def test_internal_age_check_explained_in_rendered_reports(monkeypatch, consumer):
    with pytest.warns(UserWarning, match="age_mean.*age_std"):
        reference = ReferenceStatistics(age_mean=32, age_std=7)
    row = _age_row([20, 30] * 100, SyntheticDataValidator(reference))
    if consumer == "html":
        pytest.importorskip("jinja2")
        from synthed.report import generator

        monkeypatch.setattr(generator, "_fig_to_b64", lambda fig: "image")
        html = generator.ReportGenerator({"validation": {"results": [row]}}).render_html()
    else:
        pytest.importorskip("shiny")
        from synthed.dashboard.components.calibrate_panel import _scorecard_row

        html = str(_scorecard_row(row)).split(">", 1)[1]  # Visible text, outside row attributes.
    assert "internal consistency" in html
    assert "age_mean=32" in html and "age_std=7" in html
    assert "not used" in html


@pytest.mark.parametrize("kwargs", [{"age_mean": 32.0}, {"age_std": 7.0}, {"age_mean": 32, "age_std": 7}])
def test_supplied_age_references_warn_and_remain_descriptive(kwargs):
    ages = [20, 30] * 100
    with pytest.warns(UserWarning, match="age_mean.*age_std.*not used"):
        reference = ReferenceStatistics(**kwargs)
    row = _age_row(ages, SyntheticDataValidator(reference))
    default = _age_row(ages)
    for key in ("statistic", "p_value", "status"):
        assert row[key] == default[key]
    assert f"age_mean={reference.age_mean}" in row["details"]
    assert f"age_std={reference.age_std}" in row["details"]
    assert "observed mean=25" in row["details"]
    assert "observed SD=5" in row["details"]
    assert "not used" in row["details"]


def test_builtin_age_references_are_quiet():
    with warnings.catch_warnings():
        warnings.simplefilter("error", UserWarning)
        for reference in (ReferenceStatistics(), PROFILES["default"].reference_stats):
            row = _age_row([20, 30] * 100, SyntheticDataValidator(reference))
            assert "not used" in row["details"]


def test_edited_age_reference_warns_and_is_visible():
    ref = ReferenceStatistics()
    with pytest.warns(UserWarning, match="age_mean.*age_std"):
        ref.age_mean = 32
    row = _age_row([20, 30] * 100, SyntheticDataValidator(ref))
    assert "age_mean=32" in row["details"]


@pytest.mark.parametrize("field,value", [
    ("age_mean", np.inf), ("age_std", -1), ("age_std", None), ("age_std", np.nan),
])
def test_invalid_descriptive_values_rejected(field, value):
    with pytest.raises(ValueError, match=field):
        ReferenceStatistics(**{field: value})


@pytest.mark.parametrize("ages", [[18] * 130 + [19] * 70, [18] * 130 + [20] * 70])
def test_pooling_uses_expected_counts_only(ages):
    pipeline = SynthEdPipeline(config=PipelineConfig(persona_config=PersonaConfig(age_range=(18, 21))))
    row = _age_row(ages, pipeline.validator)
    # Integrating 30 x (1-x)^4 gives survival (1-x)^5 (1+5x).
    # At x=2/3 age 20 expects 200 * 13 / 729 < 5, regardless of its observed count.
    expected = 200 * np.array([473, 256]) / 729
    stat, p = stats.chisquare([130, 70], expected)
    assert row["statistic"] == round(stat, 4)
    assert row["p_value"] == round(p, 4)
    assert row["status"] == "passed"


@pytest.mark.parametrize("age_range, ages", [
    ((18, 55), np.random.default_rng(42).integers(18, 55, size=1000)),
    ((30, 45), [30] * 199 + [45]),
    ((30, 45), [30] * 199 + [29]),
    ((30, 45), [30] * 199 + [30.5]),
    ((30, 30), [31]),
])
def test_invalid_support_or_distribution_fails(age_range, ages):
    pipeline = SynthEdPipeline(config=PipelineConfig(persona_config=PersonaConfig(age_range=age_range)))
    row = _age_row(ages, pipeline.validator)
    assert row["status"] == "failed"
    if age_range != (18, 55):
        assert "support" in row["details"]
        assert row["statistic"] is None and row["p_value"] is None


def test_fixed_age_is_a_deterministic_support_check():
    pipeline = SynthEdPipeline(config=PipelineConfig(persona_config=PersonaConfig(age_range=(30, 30))))
    row = _age_row([30] * 20, pipeline.validator)
    assert row["status"] == "passed"
    assert row["statistic"] is None and row["p_value"] is None


@pytest.mark.parametrize("ages", [[], [30] * 9, [30, float("nan")]])
def test_insufficient_age_evidence_is_not_a_failure(ages):
    row = _age_row(ages)
    assert row["status"] == "not_assessed" and row["details"]
    assert row["statistic"] is None and row["p_value"] is None


@pytest.mark.parametrize("n", [200, 1000, 5000])
def test_whole_year_age_rejection_rate_tracks_existing_nominal_alpha(n):
    """Test the rejection count with a two-sided exact binomial test across three sample sizes."""
    validator = SyntheticDataValidator()
    rng = np.random.default_rng(42)
    trials = 1000
    alpha = validator._effective_alpha(n)
    rejected = 0
    for _ in range(trials):
        ages = (18 + 37 * rng.beta(2, 5, size=n)).astype(int)
        row = validator._validate_age_distribution(ages)
        assert row.status in ("passed", "failed")
        assert row.passed == (row.p_value > alpha)
        rejected += row.status == "failed"
    # Bonferroni over the three pre-specified cohort sizes.
    assert stats.binomtest(rejected, trials, alpha).pvalue > validator.alpha / 3
