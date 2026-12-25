"""Sign rows need a significant relationship, and the summary carries no letter."""

from __future__ import annotations

import numpy as np
import pytest
from scipy import stats

from synthed.pipeline import SynthEdPipeline
from synthed.pipeline_config import PipelineConfig
from synthed.validation.validator import _STANDARD_TESTS, SyntheticDataValidator

_SEEDS = (42, 7, 123)
_SIGN_ROWS = frozenset(test[2] for test in _STANDARD_TESTS) | {
    "sdt_intrinsic_vs_amotivation", "gpa_dropout_correlation", "engagement_gpa_correlation",
}


def _pairs(slope: float, n: int = 60, seed: int = 0) -> tuple[list[float], list[float]]:
    rng = np.random.default_rng(seed)
    xs = rng.normal(size=n)
    return xs.tolist(), (slope * xs + rng.normal(size=n)).tolist()


def _row(xs, ys, direction="positive", continuous=True, alpha=0.05):
    validator = SyntheticDataValidator(significance_level=alpha)
    return validator._paired_correlation(xs, ys, "row", direction, 0.2, "Row", continuous)


class TestCorrelationRows:
    def test_expected_sign_without_significance_fails(self):
        xs, ys = _pairs(0.05, seed=4)
        row = _row(xs, ys)
        assert row.statistic > 0
        assert row.p_value >= 0.05
        assert (row.status, row.passed) == ("failed", False)

    def test_expected_sign_with_significance_passes(self):
        xs, ys = _pairs(1.0)
        row = _row(xs, ys)
        assert row.statistic > 0 and row.p_value < 0.05
        assert (row.status, row.passed) == ("passed", True)

    def test_strong_relationship_of_the_wrong_sign_fails(self):
        xs, ys = _pairs(-1.0)
        row = _row(xs, ys)
        assert row.statistic < 0
        assert row.p_value > 0.95
        assert row.status == "failed"

    def test_negative_direction_is_the_mirror_image(self):
        xs, ys = _pairs(-1.0)
        assert _row(xs, ys, direction="negative").status == "passed"
        xs, ys = _pairs(1.0)
        assert _row(xs, ys, direction="negative").status == "failed"

    @pytest.mark.parametrize("direction, alternative", [
        ("positive", "greater"), ("negative", "less"),
    ])
    def test_p_value_is_the_one_sided_test_in_the_expected_direction(self, direction, alternative):
        xs, ys = _pairs(0.2, seed=5)
        row = _row(xs, ys, direction=direction)
        expected = stats.pearsonr(xs, ys, alternative=alternative)
        assert row.statistic == pytest.approx(float(expected.statistic), abs=0, rel=1e-15)
        assert row.p_value == pytest.approx(float(expected.pvalue), abs=0, rel=1e-15)
        assert f"one-sided p={row.p_value:.4f} (alpha=0.05)" in row.details

    def test_validator_significance_level_is_the_cut_off(self):
        xs, ys = _pairs(0.05, seed=4)
        p_value = _row(xs, ys).p_value
        assert 0.05 <= p_value < 0.45
        assert _row(xs, ys, alpha=0.05).status == "failed"
        assert _row(xs, ys, alpha=0.45).status == "passed"

    def test_p_equal_to_alpha_does_not_pass(self):
        xs, ys = _pairs(0.05, seed=4)
        p_value = _row(xs, ys).p_value
        assert _row(xs, ys, alpha=p_value).status == "failed"
        assert _row(xs, ys, alpha=float(np.nextafter(p_value, 1.0))).status == "passed"

    def test_point_biserial_row_keeps_its_statistic(self):
        rng = np.random.default_rng(1)
        trait = rng.normal(size=80)
        dropped = (trait + rng.normal(size=80) > 0).astype(float)
        row = _row(trait.tolist(), dropped.tolist(), continuous=False)
        reference = stats.pointbiserialr(dropped, trait)
        assert row.metric == "Point-biserial r"
        assert row.statistic == pytest.approx(float(reference.statistic), abs=0, rel=1e-12)
        assert row.p_value == pytest.approx(float(reference.pvalue) / 2, rel=1e-9)

    def test_no_relationship_passes_about_alpha_of_the_time(self):
        """With independent pairs the old sign rule passed about half; the test passes about 5%."""
        rng = np.random.default_rng(2026)
        signs = significant = 0
        for _ in range(400):
            xs, ys = rng.normal(size=50).tolist(), rng.normal(size=50).tolist()
            row = _row(xs, ys)
            signs += row.statistic > 0
            significant += row.passed
        # Exact two-sided 99.9% binomial ranges for 400 draws at p=0.5 and p=0.05.
        assert 167 <= signs <= 233
        assert 7 <= significant <= 36


class TestGroupRow:
    @staticmethod
    def _sdt_row(intrinsic, amotivation, alpha=0.05):
        students, outcomes = [], []
        for kind, values in (("intrinsic", intrinsic), ("amotivation", amotivation)):
            for value in values:
                sid = f"s{len(students)}"
                students.append({"student_id": sid, "motivation_type": kind})
                outcomes.append({"student_id": sid, "final_engagement": float(value)})
        rows = SyntheticDataValidator(significance_level=alpha)._validate_correlations(
            students, outcomes,
        )
        return next(row for row in rows if row.test_name == "sdt_intrinsic_vs_amotivation")

    def test_higher_mean_without_significance_fails(self):
        rng = np.random.default_rng(4)
        row = self._sdt_row(rng.normal(0.52, 0.2, 12), rng.normal(0.50, 0.2, 12))
        assert row.synthetic_value > row.reference_value
        assert row.p_value >= 0.05
        assert row.status == "failed"

    def test_higher_mean_with_significance_passes(self):
        rng = np.random.default_rng(4)
        intrinsic, amotivation = rng.normal(0.7, 0.1, 30), rng.normal(0.4, 0.1, 30)
        row = self._sdt_row(intrinsic, amotivation)
        expected = stats.ttest_ind(intrinsic, amotivation, alternative="greater")
        assert row.status == "passed"
        assert row.p_value == pytest.approx(float(expected.pvalue), rel=1e-12)
        assert "one-sided p=" in row.details

    def test_lower_mean_fails(self):
        rng = np.random.default_rng(4)
        row = self._sdt_row(rng.normal(0.4, 0.1, 30), rng.normal(0.7, 0.1, 30))
        assert row.status == "failed" and row.p_value > 0.95


def _capture(n_students: int, seed: int, output_dir) -> dict:
    """Run the default pipeline and keep what it hands to the validator."""
    pipeline = SynthEdPipeline(config=PipelineConfig(seed=seed, output_dir=str(output_dir)))
    box: dict = {}
    validate_all = pipeline.validator.validate_all

    def capture(students, outcomes, weekly=None, *, total_weeks=None):
        box.update(students=students, outcomes=outcomes, weekly=weekly, total_weeks=total_weeks)
        box["report"] = validate_all(students, outcomes, weekly, total_weeks=total_weeks)
        return box["report"]

    pipeline.validator.validate_all = capture
    pipeline.run(n_students=n_students)
    return box


def _unlinked_personas(run: dict, rng: np.random.Generator) -> dict:
    """Control A: every outcome is paired with the persona of a random other student."""
    students = run["students"]
    ids = [student["student_id"] for student in students]
    order = rng.permutation(len(students))
    shuffled = [dict(students[j], student_id=ids[i]) for i, j in enumerate(order)]
    return SyntheticDataValidator().validate_all(
        shuffled, run["outcomes"], run["weekly"], total_weeks=run["total_weeks"],
    )


def _noise_outcomes(run: dict, rng: np.random.Generator) -> dict:
    """Control B: real personas, outcomes drawn without reference to them."""
    outcomes, weekly = [], {}
    weeks = run["total_weeks"]
    for student in run["students"]:
        sid = student["student_id"]
        dropped = bool(rng.random() < 0.35)
        dropout_week = int(rng.integers(1, weeks + 1)) if dropped else None
        trajectory = rng.random(dropout_week if dropped else weeks).tolist()
        weekly[sid] = trajectory
        outcomes.append({
            "student_id": sid, "has_dropped_out": dropped,
            "course_outcomes": ["Withdrawn" if dropped else "Pass"],
            "dropout_week": dropout_week, "withdrawal_reason": "",
            "final_dropout_phase": 5 if dropped else int(rng.integers(0, 5)),
            "final_engagement": trajectory[-1], "mean_engagement": float(np.mean(trajectory)),
            "final_gpa": float(np.clip(rng.normal(2.86, 0.17), 0, 4)),
        })
    return SyntheticDataValidator().validate_all(
        run["students"], outcomes, weekly, total_weeks=weeks,
    )


def _passed(report: dict) -> int:
    return report["summary"]["passed"]


def _sign_rows_passed(report: dict) -> int:
    return sum(row["test"] in _SIGN_ROWS and row["status"] == "passed" for row in report["results"])


class TestDefaultModelAgainstControls:
    """The issue's acceptance: data without the modelled relationships score clearly lower."""

    @pytest.mark.parametrize("n_students, replicates", [(200, 20), (1000, 5)])
    @pytest.mark.parametrize("seed", _SEEDS)
    def test_every_control_replicate_passes_fewer_rows(
        self, tmp_path, seed, n_students, replicates,
    ):
        run = _capture(n_students, seed, tmp_path)
        default = run["report"]
        rng = np.random.default_rng(1000 + seed)
        for control in (_unlinked_personas, _noise_outcomes):
            reports = [control(run, rng) for _ in range(replicates)]
            assert all(r["summary"]["assessed_tests"] == 22 for r in reports)
            assert max(map(_passed, reports)) < _passed(default)
            assert max(map(_sign_rows_passed, reports)) < _sign_rows_passed(default)

    @pytest.mark.parametrize("seed", _SEEDS)
    def test_twelve_rows_carry_the_one_sided_test(self, tmp_path, seed):
        report = _capture(200, seed, tmp_path)["report"]
        one_sided = {row["test"] for row in report["results"] if "one-sided p=" in row["details"]}
        assert one_sided == _SIGN_ROWS and len(one_sided) == 12


class TestReportCarriesCountsOnly:
    @pytest.mark.parametrize("seed", _SEEDS)
    def test_pipeline_report_has_level_counts_and_no_letter(self, tmp_path, seed):
        report = SynthEdPipeline(config=PipelineConfig(
            seed=seed, output_dir=str(tmp_path),
        )).run(n_students=200)
        summary = report["validation"]["summary"]
        assert "overall_quality" not in summary
        assert [(level["level"], level["total_tests"]) for level in summary["by_level"]] == [
            (1, 5), (2, 13), (3, 3), (4, 1), (5, 2),
        ]
        assert summary["by_level"][-1]["not_assessed"] == 2
        for key in ("total_tests", "assessed_tests", "passed", "failed", "not_assessed"):
            assert sum(level[key] for level in summary["by_level"]) == summary[key]
        assert all(row["level"] in (1, 2, 3, 4, 5) for row in report["validation"]["results"])
