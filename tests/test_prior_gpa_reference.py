"""Regression tests for pre-enrolment GPA validation and transcript targets."""
from dataclasses import replace

import numpy as np
import pytest
from scipy import stats

from synthed.validation import ReferenceStatistics, SyntheticDataValidator


def _row(reference, values, seed=42):
    students = [{"prior_gpa": g, "gender": "female", "age": 30, "student_id": str(i)}
                for i, g in enumerate(values)]
    report = SyntheticDataValidator(reference, seed=seed).validate_all(students, [])
    return next(row for row in report["results"] if row["test"] == "gpa_distribution")


def test_prior_grade_does_not_use_final_transcript_target():
    ref = ReferenceStatistics()
    values = [0.0, 2.75, 3.0, 4.0]
    with pytest.warns(UserWarning, match="gpa_distribution"):
        changed = replace(ref, gpa_mean=1.5, gpa_std=0.1)
    assert _row(ref, values) == _row(changed, values)


@pytest.mark.parametrize("replace_reference", [False, True])
def test_invalid_prior_reference_preserves_previous_export(tmp_path, replace_reference):
    from synthed.pipeline import SynthEdPipeline
    from synthed.pipeline_config import PipelineConfig

    pipeline = SynthEdPipeline(config=PipelineConfig(output_dir=str(tmp_path)))
    pipeline.run(n_students=12)
    previous = {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}
    assert tmp_path / "pipeline_report.json" in previous
    assert any(p.suffix == ".csv" for p in previous)
    if replace_reference:
        pipeline.validator.reference = ReferenceStatistics()
    pipeline.validator.reference.prior_gpa_std = -1
    with pytest.raises(ValueError, match="prior_gpa_std"):
        pipeline.run(n_students=15)
    assert {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()} == previous


@pytest.mark.parametrize("seed", [42, 7, 123])
def test_prior_distance_uses_exact_rounded_upper_tail(seed):
    # An all-four cohort has its largest gap immediately before the mass at 4.
    row = _row(ReferenceStatistics(), np.full(100, 4.0), seed)
    expected = stats.norm.cdf(3.995, loc=2.3, scale=0.8)
    assert row["statistic"] == round(expected, 4)


def test_changing_prior_reference_leaves_calibration_objective_unchanged(monkeypatch):
    from synthed.analysis.nsga2_calibrator import NSGAIICalibrator, ParetoSolution
    from synthed.benchmarks.profiles import PROFILES

    original = PROFILES["default"]
    reference = original.reference_stats
    other = replace(reference, prior_gpa_mean=3.5, prior_gpa_std=0.0)
    assert _row(reference, [3.5] * 100)["status"] == "failed"
    assert _row(other, [3.5] * 100)["status"] == "passed"
    solution = ParetoSolution(params={}, dropout_error=0.0, gpa_error=0.0,
                              achieved_dropout=reference.dropout_rate, achieved_gpa=reference.gpa_mean,
                              achieved_engagement=0.5)
    monkeypatch.setattr("synthed.analysis.nsga2_calibrator.run_simulation_with_overrides",
                        lambda **kwargs: {"dropout_rate": reference.dropout_rate,
                                          "mean_gpa": reference.gpa_mean, "mean_engagement": 0.5})
    for profile in (original, replace(original, reference_stats=other)):
        result = NSGAIICalibrator().reevaluate_pareto_front((solution,), profile, seeds=(42,))
        assert result.knee_point.gpa_error == 0.0


@pytest.mark.parametrize("field,value", [
    ("prior_gpa_std", -1), ("prior_gpa_std", np.inf), ("prior_gpa_mean", np.nan),
    ("prior_gpa_mean", True), ("prior_gpa_mean", 4.1), ("prior_gpa_mean", -0.01),
    ("prior_gpa_std", 10**400),
])
def test_invalid_prior_reference_rejected_even_after_construction(field, value):
    with pytest.raises(ValueError, match=field):
        ReferenceStatistics(**{field: value})
    reference = ReferenceStatistics()
    setattr(reference, field, value)
    with pytest.raises(ValueError, match=field):
        _row(reference, [2.0])


@pytest.mark.parametrize("value", [-0.01, 4.01, 2.345])
def test_observations_outside_factory_support_are_reported(value):
    row = _row(ReferenceStatistics(), [value])
    assert row["status"] == "failed"
    assert "two-decimal grid" in row["details"]


def test_zero_spread_has_exact_probabilities_even_at_small_alpha():
    ref = ReferenceStatistics(prior_gpa_mean=2.345, prior_gpa_std=0.0)
    validator = SyntheticDataValidator(ref, significance_level=1e-5)
    for value, p in [(round(2.345, 2), 1.0), (2.30, 0.0)]:
        row = validator._validate_academic([{"prior_gpa": value}] * 100, [])[0]
        assert row.p_value == p and row.passed == bool(p)
        assert "deterministic" in row.details


def test_inadequate_simulation_resolution_cannot_produce_a_pass():
    validator = SyntheticDataValidator(significance_level=1e-5)
    row = validator._validate_academic([{"prior_gpa": 0.0}] * 200, [])[0]
    assert row.status == "not_assessed" and "resolution" in row.details


def test_single_precision_cent_values_keep_the_same_decision():
    ref = ReferenceStatistics()
    values = np.array([0.01, 1.23, 2.34, 4.0])
    assert _row(ref, values.astype(np.float32)) == _row(ref, values)
    assert _row(ref, [np.float32(0.01), 1.23, 2.34, 4.0]) == _row(ref, values)
    assert _row(ref, [np.float32(2.345), 1.23])["status"] == "failed"


def test_seed_sequences_accepted_by_the_validator_remain_usable():
    values = [2.75, 2.25, 3.0]
    ref = ReferenceStatistics()
    row = _row(ref, values, seed=[42, 7])
    assert row["p_value"] == _row(ref, values, seed=np.array([42, 7]))["p_value"]


@pytest.mark.parametrize("n", [200, 300, 1000])
def test_matching_prior_gpa_rejection_rate_tracks_effective_alpha(n):
    """Use the three designs and independent data streams in #225."""
    validator = SyntheticDataValidator()
    rejected = 0
    trials = 0
    for seed in (42, 7, 123):
        rng = np.random.default_rng(seed)
        for sample in rng.normal(2.3, 0.8, size=(2000, n)).clip(0, 4).round(2):
            row = validator._validate_academic([{"prior_gpa": g} for g in sample], [])[0]
            assert row.status in {"passed", "failed"}
            rejected += not row.passed
            trials += 1
    # Exact binomial count check with familywise alpha across three sizes.
    assert stats.binomtest(rejected, trials, validator._effective_alpha(n)).pvalue > validator.alpha / 3
