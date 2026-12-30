"""Tests for Sobol sensitivity analysis."""

from __future__ import annotations

import logging
from dataclasses import replace
from functools import partial

import numpy as np
import pytest

from synthed.analysis.sobol_sensitivity import (
    SOBOL_PARAMETER_SPACE,
    InvalidSobolMetricError,
    SobolAnalyzer,
    SobolParameter,
    SobolResult,
    _validate_metric_values,
)
from synthed.analysis import sobol_sensitivity
from synthed.analysis._sim_runner import run_simulation_with_overrides
from synthed.simulation.engine_config import EngineConfig
from tests._parallel_fakes import (
    VALID_METRICS,
    ScriptedPool,
    always_failing_worker,
    die_on_first_sighting_worker,
    echo_first_param_worker,
    hang_first_then_succeed_worker,
)


# ─────────────────────────────────────────────
# Parameter space definition tests
# ─────────────────────────────────────────────

class TestParameterSpace:
    def test_parameter_count(self):
        """Space has a meaningful number of parameters."""
        assert len(SOBOL_PARAMETER_SPACE) >= 30

    def test_unique_names(self):
        names = [p.name for p in SOBOL_PARAMETER_SPACE]
        assert len(names) == len(set(names)), "Duplicate parameter names found"

    def test_bounds_valid(self):
        """Every parameter has lower < upper."""
        for p in SOBOL_PARAMETER_SPACE:
            assert p.lower < p.upper, f"{p.name}: lower ({p.lower}) >= upper ({p.upper})"

    def test_prefix_convention(self):
        """All parameters use a known prefix."""
        known_prefixes = {
            "config", "engine", "tinto", "bean", "kember",
            "baulke", "sdt", "rovai", "garrison", "gonzalez",
            "moore", "epstein", "inst", "grading",
        }
        for p in SOBOL_PARAMETER_SPACE:
            prefix = p.name.split(".")[0]
            assert prefix in known_prefixes, f"Unknown prefix '{prefix}' in {p.name}"

    def test_config_params_are_valid_persona_fields(self):
        """config.* parameters correspond to actual PersonaConfig fields."""
        from synthed.agents.persona import PersonaConfig
        from dataclasses import fields

        config_fields = {f.name for f in fields(PersonaConfig)}
        for p in SOBOL_PARAMETER_SPACE:
            if p.name.startswith("config."):
                attr = p.name.split(".", 1)[1]
                assert attr in config_fields, f"{attr} not in PersonaConfig"

    def test_descriptions_not_empty(self):
        for p in SOBOL_PARAMETER_SPACE:
            assert len(p.description) > 0, f"{p.name} has empty description"

    def test_invalid_bounds_raises(self):
        """SobolParameter rejects lower >= upper."""
        with pytest.raises(ValueError, match="must be < upper"):
            SobolParameter("bad", 0.5, 0.5, "equal bounds")
        with pytest.raises(ValueError, match="must be < upper"):
            SobolParameter("bad", 0.8, 0.3, "reversed bounds")


# ─────────────────────────────────────────────
# SALib problem builder tests
# ─────────────────────────────────────────────

class TestParameterValidation:
    def test_invalid_config_field_raises(self):
        bad = (SobolParameter("config.nonexistent_field", 0.1, 0.9, "test"),)
        with pytest.raises(ValueError, match="Unknown PersonaConfig field"):
            SobolAnalyzer(n_students=10, parameters=bad)

    def test_invalid_engine_attr_raises(self):
        bad = (SobolParameter("engine._NONEXISTENT_WEIGHT", 0.1, 0.9, "test"),)
        with pytest.raises(ValueError, match="Unknown EngineConfig field"):
            SobolAnalyzer(n_students=10, parameters=bad)

    def test_invalid_theory_attr_raises(self):
        bad = (SobolParameter("bean._NONEXISTENT_PENALTY", 0.1, 0.9, "test"),)
        with pytest.raises(ValueError, match="Unknown attribute"):
            SobolAnalyzer(n_students=10, parameters=bad)

    def test_invalid_prefix_raises(self):
        bad = (SobolParameter("unknown_module.some_attr", 0.1, 0.9, "test"),)
        with pytest.raises(ValueError, match="Unknown parameter prefix"):
            SobolAnalyzer(n_students=10, parameters=bad)

    def test_invalid_inst_field_raises(self):
        bad = (SobolParameter("inst.nonexistent_field", 0.1, 0.9, "test"),)
        with pytest.raises(ValueError, match="Unknown InstitutionalConfig field"):
            SobolAnalyzer(n_students=10, parameters=bad)

    def test_invalid_grading_field_raises(self):
        bad = (SobolParameter("grading.nonexistent_field", 0.1, 0.9, "test"),)
        with pytest.raises(ValueError, match="Unknown GradingConfig field"):
            SobolAnalyzer(n_students=10, parameters=bad)

    def test_default_space_passes_validation(self):
        """Full SOBOL_PARAMETER_SPACE validates without error."""
        analyzer = SobolAnalyzer(n_students=10, seed=42)
        assert len(analyzer.parameters) == len(SOBOL_PARAMETER_SPACE)


class TestParameterSelection:
    """``None`` selects the default space; an explicit selection is never replaced."""

    @pytest.mark.parametrize("empty", [(), []])
    def test_explicit_empty_selection_is_rejected(self, empty):
        """An empty selection must not turn into a run over the whole default space."""
        with pytest.raises(ValueError, match="^parameters must not be empty; use None for defaults$"):
            SobolAnalyzer(n_students=10, parameters=empty)

    def test_empty_selection_fails_before_any_engine_or_sampling_work(self, monkeypatch):
        """The selection error surfaces before an engine, a sample or a simulation exists."""
        def unexpected(*args, **kwargs):
            """Stand in for work that must not start."""
            raise AssertionError("work started for an empty selection")

        monkeypatch.setattr("synthed.simulation.engine.SimulationEngine", unexpected)
        monkeypatch.setattr(sobol_sensitivity.sobol_sample, "sample", unexpected)
        monkeypatch.setattr(sobol_sensitivity, "run_simulation_with_overrides", unexpected)
        with pytest.raises(ValueError, match="parameters must not be empty"):
            SobolAnalyzer(n_students=10, parameters=()).run(n_samples=1)

    @pytest.mark.parametrize(("parameters", "named"), [
        (
            (
                SobolParameter("engine._LOW_QUALITY_THRESHOLD", 0.2, 0.6, "test"),
                SobolParameter("engine._HIGH_QUALITY_THRESHOLD", 0.5, 0.9, "test"),
            ),
            ("engine._LOW_QUALITY_THRESHOLD", "0.2", "0.6", "engine._HIGH_QUALITY_THRESHOLD", "0.5", "0.9"),
        ),
        (
            (SobolParameter("engine._INST_QUALITY_SCALE_LOW", 0.5, 1.4, "test"),),
            ("engine._INST_QUALITY_SCALE_LOW", "0.5", "1.4", "engine._INST_QUALITY_SCALE_HIGH", "1.3"),
        ),
        (
            (SobolParameter("engine._INST_QUALITY_SCALE_HIGH", 0.5, 1.5, "test"),),
            (
                "engine._INST_QUALITY_SCALE_LOW",
                f"fixed at {EngineConfig()._INST_QUALITY_SCALE_LOW}",
                "engine._INST_QUALITY_SCALE_HIGH", "0.5", "1.5",
            ),
        ),
    ])
    def test_conflicting_ranges_are_rejected_before_any_work(self, monkeypatch, parameters, named):
        """Given ranges are reported, not narrowed; an unsampled partner keeps its default."""
        def unexpected(*args, **kwargs):
            """Stand in for work that must not start."""
            raise AssertionError("work started for conflicting ranges")

        monkeypatch.setattr(sobol_sensitivity.sobol_sample, "sample", unexpected)
        monkeypatch.setattr(sobol_sensitivity, "run_simulation_with_overrides", unexpected)
        with pytest.raises(ValueError) as error:
            SobolAnalyzer(n_students=10, parameters=parameters).run(n_samples=1)
        assert all(text in str(error.value) for text in named)

    @pytest.mark.parametrize(("parameters", "repeated"), [
        (
            (
                SobolParameter("config.employment_rate", 0.4, 0.9, "test"),
                SobolParameter("config.employment_rate", 0.5, 0.8, "test"),
            ),
            "config.employment_rate",
        ),
        # Only the second range is compatible with the upper threshold.
        (
            (
                SobolParameter("engine._LOW_QUALITY_THRESHOLD", 0.71, 0.95, "test"),
                SobolParameter("engine._LOW_QUALITY_THRESHOLD", 0.1, 0.2, "test"),
            ),
            "engine._LOW_QUALITY_THRESHOLD",
        ),
    ])
    def test_repeated_names_are_rejected_before_any_work(self, monkeypatch, parameters, repeated):
        """Samples are applied by name, so a second range would silently replace the first."""
        def unexpected(*args, **kwargs):
            """Stand in for work that must not start."""
            raise AssertionError("work started for repeated parameter names")

        monkeypatch.setattr(sobol_sensitivity.sobol_sample, "sample", unexpected)
        monkeypatch.setattr(sobol_sensitivity, "run_simulation_with_overrides", unexpected)
        with pytest.raises(ValueError, match=f"parameter names must be unique.*{repeated}"):
            SobolAnalyzer(n_students=10, parameters=parameters).run(n_samples=1)

    @pytest.mark.parametrize(("lower", "upper"), [
        (0.1, float("inf")), (float("-inf"), 0.9), (float("nan"), 0.9), (0.1, float("nan")),
    ])
    def test_non_finite_bounds_are_rejected(self, lower, upper):
        parameters = (SobolParameter("config.employment_rate", lower, upper, "test"),)
        with pytest.raises(ValueError, match="config.employment_rate.*finite"):
            SobolAnalyzer(n_students=10, parameters=parameters)

    def test_none_selects_the_default_space(self):
        assert SobolAnalyzer(n_students=10, parameters=None).parameters == SOBOL_PARAMETER_SPACE

    def test_single_parameter_is_kept_as_given(self):
        single = (SobolParameter("config.employment_rate", 0.4, 0.9, "test"),)
        assert SobolAnalyzer(n_students=10, parameters=single).parameters == single


class TestProblemBuilder:
    def test_build_problem_structure(self):
        analyzer = SobolAnalyzer(n_students=10, seed=42)
        problem = analyzer._problem
        assert "num_vars" in problem
        assert "names" in problem
        assert "bounds" in problem
        assert problem["num_vars"] == len(SOBOL_PARAMETER_SPACE)
        assert len(problem["names"]) == problem["num_vars"]
        assert len(problem["bounds"]) == problem["num_vars"]

    def test_custom_parameter_subset(self):
        """Analyzer accepts a custom parameter subset."""
        subset = (
            SobolParameter("config.employment_rate", 0.4, 0.9, "test"),
            SobolParameter("config.dropout_base_rate", 0.5, 0.9, "test"),
        )
        analyzer = SobolAnalyzer(n_students=10, parameters=subset)
        assert analyzer._problem["num_vars"] == 2

    def test_bounds_match_parameters(self):
        analyzer = SobolAnalyzer(n_students=10)
        for i, p in enumerate(SOBOL_PARAMETER_SPACE):
            assert analyzer._problem["bounds"][i] == [p.lower, p.upper]


# ─────────────────────────────────────────────
# Sample generation tests
# ─────────────────────────────────────────────

class TestSampleGeneration:
    def test_sample_shape(self):
        """Sobol sampler generates n*(D+2) rows (no second-order)."""
        subset = (
            SobolParameter("config.employment_rate", 0.4, 0.9, "test"),
            SobolParameter("config.dropout_base_rate", 0.5, 0.9, "test"),
        )
        analyzer = SobolAnalyzer(n_students=10, parameters=subset)
        samples = analyzer.generate_samples(n_samples=8)
        d = 2
        expected_rows = 8 * (d + 2)  # 8 * 4 = 32
        assert samples.shape == (expected_rows, d)

    def test_samples_within_bounds(self):
        subset = (
            SobolParameter("config.employment_rate", 0.4, 0.9, "test"),
            SobolParameter("config.dropout_base_rate", 0.5, 0.9, "test"),
        )
        analyzer = SobolAnalyzer(n_students=10, parameters=subset)
        samples = analyzer.generate_samples(n_samples=8)
        assert np.all(samples[:, 0] >= 0.4)
        assert np.all(samples[:, 0] <= 0.9)
        assert np.all(samples[:, 1] >= 0.5)
        assert np.all(samples[:, 1] <= 0.9)


# ─────────────────────────────────────────────
# Override application tests
# ─────────────────────────────────────────────

class TestOverrides:
    def test_config_override_builds_valid_config(self):
        from synthed.analysis._sim_runner import _build_config
        from synthed.agents.persona import PersonaConfig
        config = _build_config(PersonaConfig(), {"employment_rate": 0.55})
        assert config.employment_rate == 0.55
        assert config.dropout_base_rate == 0.46

    def test_engine_override_applies(self, tmp_path):
        """Engine-level constants can be overridden via EngineConfig replace."""
        from synthed.pipeline import SynthEdPipeline
        from synthed.analysis._sim_runner import _apply_engine_overrides
        from synthed.simulation.engine_config import EngineConfig
        pipeline = SynthEdPipeline(output_dir=str(tmp_path), seed=42)
        original = pipeline.engine.cfg._TINTO_ACADEMIC_WEIGHT
        _apply_engine_overrides(
            pipeline,
            {"_TINTO_ACADEMIC_WEIGHT": 0.999},
            {},
        )
        assert pipeline.engine.cfg._TINTO_ACADEMIC_WEIGHT == 0.999
        assert EngineConfig()._TINTO_ACADEMIC_WEIGHT == original

    def test_theory_override_applies(self, tmp_path):
        """Theory module constants can be overridden."""
        from synthed.pipeline import SynthEdPipeline
        from synthed.analysis._sim_runner import _apply_engine_overrides
        pipeline = SynthEdPipeline(output_dir=str(tmp_path), seed=42)
        _apply_engine_overrides(
            pipeline,
            {},
            {"bean": {"_EMPLOYMENT_PRESSURE_FACTOR": 0.999}},
        )
        assert pipeline.engine.bean_metzner._EMPLOYMENT_PRESSURE_FACTOR == 0.999


# ─────────────────────────────────────────────
# Ranking tests
# ─────────────────────────────────────────────

class TestRanking:
    def test_rank_sorts_by_st_descending(self):
        result = SobolResult(
            metric="dropout_rate",
            parameter_names=("a", "b", "c"),
            s1=(0.1, 0.5, 0.3),
            s1_conf=(0.01, 0.01, 0.01),
            st=(0.15, 0.6, 0.35),
            st_conf=(0.01, 0.01, 0.01),
            n_simulations=100,
        )
        analyzer = SobolAnalyzer(n_students=10)
        rankings = analyzer.rank(result)
        assert rankings[0].parameter == "b"
        assert rankings[0].rank == 1
        assert rankings[1].parameter == "c"
        assert rankings[2].parameter == "a"

    def test_rank_top_n(self):
        result = SobolResult(
            metric="dropout_rate",
            parameter_names=("a", "b", "c"),
            s1=(0.1, 0.5, 0.3),
            s1_conf=(0.01, 0.01, 0.01),
            st=(0.15, 0.6, 0.35),
            st_conf=(0.01, 0.01, 0.01),
            n_simulations=100,
        )
        analyzer = SobolAnalyzer(n_students=10)
        rankings = analyzer.rank(result, top_n=2)
        assert len(rankings) == 2
        assert rankings[0].parameter == "b"

    def test_rank_interaction_computed(self):
        result = SobolResult(
            metric="dropout_rate",
            parameter_names=("a",),
            s1=(0.2,),
            s1_conf=(0.01,),
            st=(0.5,),
            st_conf=(0.01,),
            n_simulations=100,
        )
        analyzer = SobolAnalyzer(n_students=10)
        rankings = analyzer.rank(result)
        assert rankings[0].interaction == round(0.5 - 0.2, 4)

    def test_negative_indices_keep_their_sign(self):
        """A negative estimate remains visible at full precision."""
        result = SobolResult(
            metric="dropout_rate",
            parameter_names=("a",),
            s1=(-0.05,),
            s1_conf=(0.1,),
            st=(-0.02,),
            st_conf=(0.1,),
            n_simulations=100,
        )
        analyzer = SobolAnalyzer(n_students=10)
        rankings = analyzer.rank(result)
        assert rankings[0].s1 == -0.05
        assert rankings[0].st == -0.02
        assert rankings[0].interaction == result.st[0] - result.s1[0]


# ─────────────────────────────────────────────
# Metric validity tests
# ─────────────────────────────────────────────

METRIC_NAMES = ("dropout_rate", "mean_engagement", "mean_gpa")
N_METRIC_ROWS = 12  # 4 base samples * (1 parameter + 2)
BAD_ROW = 5

# Two-parameter design: each base sample gives the rows A, AB_1, AB_2, B.
TWO_PARAMETERS = (
    SobolParameter("config.employment_rate", 0.1, 0.9, "test"),
    SobolParameter("config.dropout_base_rate", 0.5, 0.9, "test"),
)
N_BASE_SAMPLES = 16
ROWS_PER_SAMPLE = 4
A_ROW, FIRST_AB_ROW, SECOND_AB_ROW, B_ROW = range(ROWS_PER_SAMPLE)
N_DESIGN_ROWS = N_BASE_SAMPLES * ROWS_PER_SAMPLE


def _varying_outputs(n_rows: int = N_METRIC_ROWS) -> list[dict]:
    """Finite outputs in which every analysed metric varies between rows."""
    return [
        {"dropout_rate": i / 20, "mean_engagement": 0.3 + i / 100, "mean_gpa": 1 + i / 10}
        for i in range(n_rows)
    ]


def _analyzer_returning(
    monkeypatch, outputs: list[dict], parameters=TWO_PARAMETERS[:1],
) -> SobolAnalyzer:
    """Analyzer, with one parameter by default, whose simulations yield ``outputs``."""
    analyzer = SobolAnalyzer(n_students=10, parameters=parameters, seed=42)
    monkeypatch.setattr(analyzer, "_run_simulations", lambda samples: outputs)
    return analyzer


class TestMetricValidity:
    """Sobol indices exist only for finite outputs that vary between rows."""

    @pytest.mark.parametrize("seed", [0, 42])
    def test_bootstrap_repeats_with_the_same_seed_and_matrix(self, monkeypatch, seed):
        outputs = _varying_outputs()
        analyzer = _analyzer_returning(monkeypatch, outputs)
        analyzer.seed = seed
        samples = np.ones((N_METRIC_ROWS, 1))
        results = analyzer.run(sample_matrix=samples)
        assert results == analyzer.run(sample_matrix=samples)
        for result in results:
            expected = sobol_sensitivity.sobol_analyze.analyze(
                analyzer._problem, np.array([row[result.metric] for row in outputs]),
                calc_second_order=False, seed=np.random.default_rng(seed),
            )
            assert result.s1_conf == tuple(expected["S1_conf"])
            assert result.st_conf == tuple(expected["ST_conf"])

    def test_constant_resampled_base_rows_stop_the_run(self, monkeypatch):
        # Only the first base pair varies. Some resamples omit it, leaving
        # identical A and B values even though the AB rows still vary.
        outputs = _varying_outputs()
        for i, row in enumerate(outputs):
            if i % 3 != 1:
                row["dropout_rate"] = 1.0 if i == 0 else 0.0
        analyzer = _analyzer_returning(monkeypatch, outputs)
        with pytest.raises(InvalidSobolMetricError, match="dropout_rate.*zero_variance.*bootstrap"):
            analyzer.run(sample_matrix=np.ones((N_METRIC_ROWS, 1)))

    @pytest.mark.parametrize("metric", ["dropout_rate", "mean_engagement", "mean_gpa"])
    @pytest.mark.parametrize("bad", [float("nan"), float("inf"), float("-inf")])
    def test_non_finite_output_stops_the_run(self, monkeypatch, metric, bad):
        """One non-finite row must not become a ranking with zero importance."""
        outputs = _varying_outputs()
        outputs[BAD_ROW][metric] = bad
        analyzer = _analyzer_returning(monkeypatch, outputs)
        with pytest.raises(ValueError, match=rf"{metric}.*non_finite.*\[{BAD_ROW}\]"):
            analyzer.run(sample_matrix=np.ones((N_METRIC_ROWS, 1)))

    @pytest.mark.parametrize("metric", ["dropout_rate", "mean_engagement", "mean_gpa"])
    @pytest.mark.parametrize("constant", [0.0, 0.4])
    def test_constant_output_stops_the_run(self, monkeypatch, metric, constant):
        """Sensitivity to a constant output is undefined, not zero."""
        outputs = [{**row, metric: constant} for row in _varying_outputs()]
        analyzer = _analyzer_returning(monkeypatch, outputs)
        with pytest.raises(ValueError, match=rf"{metric}.*zero_variance"):
            analyzer.run(sample_matrix=np.ones((N_METRIC_ROWS, 1)))

    @pytest.mark.parametrize("metric", ["dropout_rate", "mean_engagement", "mean_gpa"])
    def test_output_constant_over_the_base_rows_stops_the_run(self, monkeypatch, metric):
        """SALib divides by the variance of the A and B rows, so AB variation is not enough."""
        outputs = [{**row, metric: 0.2} for row in _varying_outputs(N_DESIGN_ROWS)]
        for row in (FIRST_AB_ROW, ROWS_PER_SAMPLE + SECOND_AB_ROW):
            outputs[row][metric] = 0.4
        analyzer = _analyzer_returning(monkeypatch, outputs, TWO_PARAMETERS)
        with pytest.raises(InvalidSobolMetricError, match=rf"{metric}.*zero_variance.*base") as error:
            analyzer.run(sample_matrix=np.ones((N_DESIGN_ROWS, len(TWO_PARAMETERS))))
        assert f"{2 * N_BASE_SAMPLES} base rows" in str(error.value)
        assert "0.2" in str(error.value)

    @pytest.mark.parametrize("varying_row", [A_ROW, B_ROW])
    def test_variation_in_one_base_block_is_enough(self, monkeypatch, varying_row):
        """Constant AB rows, and one constant base block, leave the indices defined."""
        outputs = _varying_outputs(N_DESIGN_ROWS)
        for i, row in enumerate(outputs):
            if i % ROWS_PER_SAMPLE != varying_row:
                row["dropout_rate"] = 0.2
        analyzer = _analyzer_returning(monkeypatch, outputs, TWO_PARAMETERS)
        results = analyzer.run(sample_matrix=np.ones((N_DESIGN_ROWS, len(TWO_PARAMETERS))))
        assert [r.metric for r in results] == list(METRIC_NAMES)

    def test_output_count_must_match_the_sample_matrix(self, monkeypatch):
        """Missing rows are an error even when SALib would accept the shorter design."""
        analyzer = _analyzer_returning(monkeypatch, _varying_outputs()[:9])
        with pytest.raises(ValueError, match="dropout_rate.*wrong_length"):
            analyzer.run(sample_matrix=np.ones((N_METRIC_ROWS, 1)))

    def test_missing_metric_is_reported_with_its_rows(self, monkeypatch):
        outputs = _varying_outputs()
        del outputs[BAD_ROW]["mean_gpa"]
        analyzer = _analyzer_returning(monkeypatch, outputs)
        with pytest.raises(ValueError, match=rf"mean_gpa.*missing.*\[{BAD_ROW}\]"):
            analyzer.run(sample_matrix=np.ones((N_METRIC_ROWS, 1)))

    def test_every_metric_is_checked_before_the_first_analysis(self, monkeypatch):
        """A bad last metric stops the run before any index is computed."""
        outputs = _varying_outputs()
        outputs[BAD_ROW]["mean_gpa"] = float("nan")
        analyzer = _analyzer_returning(monkeypatch, outputs)

        def unexpected(*args, **kwargs):
            """Stand in for the SALib analysis, which must not start."""
            raise AssertionError("analysis started before every metric was checked")

        monkeypatch.setattr(sobol_sensitivity.sobol_analyze, "analyze", unexpected)
        with pytest.raises(ValueError, match="mean_gpa"):
            analyzer.run(sample_matrix=np.ones((N_METRIC_ROWS, 1)))

    @pytest.mark.parametrize("index_name", ["S1", "S1_conf", "ST", "ST_conf"])
    def test_non_finite_computed_index_stops_the_run(self, monkeypatch, index_name):
        """Finite outputs do not excuse a non-finite index computed from them."""
        analyzer = _analyzer_returning(monkeypatch, _varying_outputs())
        indices = {name: np.array([0.5]) for name in ("S1", "S1_conf", "ST", "ST_conf")}
        indices[index_name] = np.array([np.nan])
        monkeypatch.setattr(
            sobol_sensitivity.sobol_analyze, "analyze", lambda *args, **kwargs: indices,
        )
        with pytest.raises(ValueError, match="dropout_rate.*non_finite.*output"):
            analyzer.run(sample_matrix=np.ones((N_METRIC_ROWS, 1)))

    def test_finite_varying_outputs_keep_their_indices(self, monkeypatch):
        """Valid outputs reach SALib unchanged, in row order, for every metric."""
        outputs = _varying_outputs()
        analyzer = _analyzer_returning(monkeypatch, outputs)
        analysed = []
        real_analyze = sobol_sensitivity.sobol_analyze.analyze

        def recording_analyze(problem, values, **kwargs):
            """Record the analysed vector and delegate to SALib."""
            analysed.append(values.tolist())
            return real_analyze(problem, values, **kwargs)

        monkeypatch.setattr(sobol_sensitivity.sobol_analyze, "analyze", recording_analyze)
        results = analyzer.run(sample_matrix=np.ones((N_METRIC_ROWS, 1)))
        assert analysed == [[row[metric] for row in outputs] for metric in METRIC_NAMES]
        assert [r.metric for r in results] == list(METRIC_NAMES)
        for metric, result in zip(METRIC_NAMES, results):
            expected = real_analyze(
                analyzer._problem, np.array([row[metric] for row in outputs]),
                calc_second_order=False,
            )
            assert result.s1 == tuple(expected["S1"])
            assert result.st == tuple(expected["ST"])


class TestValidateMetricValues:
    def test_error_is_a_value_error(self):
        assert issubclass(InvalidSobolMetricError, ValueError)

    def test_accepts_finite_varying_values(self):
        _validate_metric_values("mean_gpa", np.array([1.0, np.nextafter(1.0, 2.0)]), 2, n_parameters=1)

    def test_long_index_lists_are_shortened_with_the_total(self):
        values = np.full(25, np.nan)
        with pytest.raises(InvalidSobolMetricError) as error:
            _validate_metric_values("mean_gpa", values, 25, n_parameters=1)
        assert "[0, 1, 2, 3, 4, 5, 6, 7, 8, 9] (25 in total)" in str(error.value)
        assert "input stage" in str(error.value)

    @pytest.mark.parametrize(("values", "n_expected", "reason"), [
        (np.full((2, 2), np.nan), 4, "wrong_dimension"),
        (np.full(3, np.nan), 4, "wrong_length"),
        (np.array([1.0, 1.0, np.nan, 1.0]), 4, "non_finite"),
        (np.ones(4), 4, "zero_variance"),
    ])
    def test_first_failing_check_names_the_reason(self, values, n_expected, reason):
        """Shape is checked before content, and finiteness before variance."""
        with pytest.raises(InvalidSobolMetricError, match=f"mean_gpa.*{reason}"):
            _validate_metric_values("mean_gpa", values, n_expected, n_parameters=1)


def _two_parameter_result(**changes) -> SobolResult:
    """A valid two-parameter result with selected fields replaced."""
    valid = SobolResult(
        metric="dropout_rate", parameter_names=("a", "b"),
        s1=(0.1, 0.5), s1_conf=(0.01, 0.01), st=(0.2, 0.6), st_conf=(0.01, 0.01),
        n_simulations=16,
    )
    return replace(valid, **changes)


class TestRankInputValidity:
    @pytest.mark.parametrize("field", ["s1", "s1_conf", "st", "st_conf"])
    @pytest.mark.parametrize("bad", [float("nan"), float("inf"), float("-inf")])
    def test_non_finite_index_is_not_ranked(self, field, bad):
        """Clipping negative noise must not turn an undefined index into zero."""
        analyzer = SobolAnalyzer(n_students=10)
        with pytest.raises(ValueError, match=rf"dropout_rate.*{field}\b.*non_finite.*\[1\]"):
            analyzer.rank(_two_parameter_result(**{field: (0.1, bad)}))

    @pytest.mark.parametrize("field", ["s1", "s1_conf", "st", "st_conf"])
    @pytest.mark.parametrize("values", [(0.1,), (0.1, 0.2, 0.3)])
    def test_index_count_must_match_the_names(self, field, values):
        analyzer = SobolAnalyzer(n_students=10)
        with pytest.raises(ValueError, match=rf"dropout_rate.*{field}\b.*wrong_length"):
            analyzer.rank(_two_parameter_result(**{field: values}))

    @pytest.mark.parametrize("names", [("a", "a"), ("a", "")])
    def test_ambiguous_names_are_not_ranked(self, names):
        """A ranking is used to select parameters by name."""
        analyzer = SobolAnalyzer(n_students=10)
        with pytest.raises(ValueError, match=r"dropout_rate.*invalid_names.*\[1\]"):
            analyzer.rank(_two_parameter_result(parameter_names=names))


def test_calibration_script_stops_before_optimization(monkeypatch, tmp_path):
    """The command-line run fails, and starts no optimizer, on an invalid metric."""
    import run_calibration

    def unexpected(*args, **kwargs):
        """Stand in for the optimization stage, which must not start."""
        raise AssertionError("optimization started after an invalid Sobol metric")

    def outputs_with_nan(self, samples):
        """Varying outputs with one non-finite dropout rate."""
        rows = [
            {"dropout_rate": i / len(samples), "mean_engagement": i / len(samples), "mean_gpa": float(i)}
            for i in range(len(samples))
        ]
        rows[BAD_ROW]["dropout_rate"] = float("nan")
        return rows

    monkeypatch.setattr(SobolAnalyzer, "_run_simulations", outputs_with_nan)
    monkeypatch.setattr(run_calibration, "NSGAIICalibrator", unexpected)
    monkeypatch.setattr(run_calibration, "OUTPUT_DIR", tmp_path / "calibration")
    monkeypatch.setattr("sys.argv", ["run_calibration.py", "--quick"])
    with pytest.raises(ValueError, match="dropout_rate.*non_finite"):
        run_calibration.main()
    assert list((tmp_path / "calibration").iterdir()) == []


# ─────────────────────────────────────────────
# Integration test (small-scale)
# ─────────────────────────────────────────────

class TestSobolIntegration:
    @pytest.mark.slow
    def test_full_run_with_minimal_params(self):
        """
        End-to-end Sobol with 2 parameters, N=16, n_students=30.
        With 15 students, seed 42 yields constant dropout across this design.

        This is a smoke test — Sobol indices with so few samples are
        not statistically meaningful, but the pipeline must complete
        without errors and return valid structure.
        """
        subset = (
            SobolParameter("config.dropout_base_rate", 0.50, 0.90, "Dropout scaling"),
            SobolParameter("config.employment_rate", 0.40, 0.90, "Employment rate"),
        )
        analyzer = SobolAnalyzer(n_students=30, seed=42, parameters=subset)
        results = analyzer.run(n_samples=16)
        # Exercise real worker serialization and compare all three metrics and indices.
        parallel = SobolAnalyzer(n_students=30, seed=42, parameters=subset, n_workers=2)
        assert parallel._n_workers == 2
        assert parallel.run(n_samples=16) == results

        # Should produce 3 results (dropout_rate, mean_engagement, mean_gpa)
        assert len(results) == 3
        assert results[0].metric == "dropout_rate"
        assert results[1].metric == "mean_engagement"
        assert results[2].metric == "mean_gpa"

        # Each result has correct shape
        for r in results:
            assert len(r.s1) == 2
            assert len(r.st) == 2
            assert r.n_simulations == 16 * (2 + 2)  # 64

        # Rankings work
        rankings = analyzer.rank(results[0])
        assert len(rankings) == 2
        assert rankings[0].rank == 1
        assert rankings[1].rank == 2

    @pytest.mark.slow
    def test_parallel_and_sequential_reject_the_same_constant_dropout(self):
        """The 0.02 individual risk floor keeps dropout constant across all 48 design rows."""
        subset = (
            SobolParameter("config.dropout_base_rate", 0.010, 0.012, "Dropout scaling"),
        )
        messages = []
        for workers in (1, 2):
            analyzer = SobolAnalyzer(
                n_students=10, seed=42, parameters=subset, n_workers=workers,
            )
            assert analyzer._n_workers == workers
            with pytest.raises(
                InvalidSobolMetricError,
                match=r"dropout_rate.*zero_variance at the input stage.*all 48 values equal",
            ) as exc:
                analyzer.run(n_samples=16)
            messages.append(str(exc.value))
        assert messages[0] == messages[1]

    @pytest.mark.slow
    def test_engine_and_theory_overrides_in_run(self):
        """
        Verify that engine/theory overrides actually change simulation output.

        Run two simulations with the same seed but extreme parameter values:
        one with very low dropout risk multiplier, one with very high.
        """
        from synthed.agents.persona import PersonaConfig
        default_config = PersonaConfig()

        result_low = run_simulation_with_overrides(
            {"baulke._DECISION_RISK_MULTIPLIER": 0.05},
            n_students=20, seed=42, default_config=default_config,
        )
        result_high = run_simulation_with_overrides(
            {"baulke._DECISION_RISK_MULTIPLIER": 0.90},
            n_students=20, seed=42, default_config=default_config,
        )

        # Higher risk multiplier should produce more dropouts
        assert result_high["dropout_rate"] >= result_low["dropout_rate"]


# ─────────────────────────────────────────────
# n_workers parameter tests
# ─────────────────────────────────────────────

class TestNWorkers:
    def test_sobol_accepts_n_workers_param(self):
        from synthed.analysis.sobol_sensitivity import SobolAnalyzer, SOBOL_PARAMETER_SPACE
        analyzer = SobolAnalyzer(parameters=SOBOL_PARAMETER_SPACE[:3], n_students=10, seed=42, n_workers=2)
        assert analyzer._n_workers == 2

    def test_sobol_default_n_workers_is_one(self):
        from synthed.analysis.sobol_sensitivity import SobolAnalyzer, SOBOL_PARAMETER_SPACE
        analyzer = SobolAnalyzer(parameters=SOBOL_PARAMETER_SPACE[:3], n_students=10, seed=42)
        assert analyzer._n_workers == 1

    def test_sobol_n_workers_clamped_to_one(self):
        """n_workers <= 0 is clamped to 1 by max(1, n_workers)."""
        from synthed.analysis.sobol_sensitivity import SobolAnalyzer, SOBOL_PARAMETER_SPACE
        analyzer = SobolAnalyzer(parameters=SOBOL_PARAMETER_SPACE[:3], n_students=10, seed=42, n_workers=0)
        assert analyzer._n_workers == 1


class TestWeightNormalization:
    def test_assign_weights_normalized(self):
        """Overriding partial assignment weights normalizes the full group."""
        from synthed.analysis._sim_runner import (
            _normalize_weight_group, _ASSIGN_QUALITY_WEIGHTS,
        )
        from synthed.simulation.engine_config import EngineConfig

        cfg = EngineConfig()
        overrides = {"_ASSIGN_GPA_WEIGHT": 0.40, "_ASSIGN_ENG_WEIGHT": 0.40}
        _normalize_weight_group(overrides, cfg, _ASSIGN_QUALITY_WEIGHTS)

        total = sum(overrides.get(k, getattr(cfg, k)) for k in _ASSIGN_QUALITY_WEIGHTS)
        assert abs(total - 1.0) < 1e-9

    def test_no_normalization_without_weight_overrides(self):
        """No normalization when no weight params are overridden."""
        from synthed.analysis._sim_runner import (
            _normalize_weight_group, _ASSIGN_QUALITY_WEIGHTS,
        )
        from synthed.simulation.engine_config import EngineConfig

        cfg = EngineConfig()
        overrides = {"_TINTO_ACADEMIC_WEIGHT": 0.05}
        _normalize_weight_group(overrides, cfg, _ASSIGN_QUALITY_WEIGHTS)
        assert "_ASSIGN_GPA_WEIGHT" not in overrides

    def test_relative_proportions_preserved(self):
        """Normalization preserves relative weight ratios."""
        from synthed.analysis._sim_runner import (
            _normalize_weight_group, _ASSIGN_QUALITY_WEIGHTS,
        )
        from synthed.simulation.engine_config import EngineConfig

        cfg = EngineConfig()
        overrides = {"_ASSIGN_GPA_WEIGHT": 0.40, "_ASSIGN_ENG_WEIGHT": 0.20}
        _normalize_weight_group(overrides, cfg, _ASSIGN_QUALITY_WEIGHTS)
        assert overrides["_ASSIGN_GPA_WEIGHT"] / overrides["_ASSIGN_ENG_WEIGHT"] == pytest.approx(2.0)

    def test_exam_weights_normalized(self):
        """Overriding partial exam weights normalizes the full group."""
        from synthed.analysis._sim_runner import (
            _normalize_weight_group, _EXAM_QUALITY_WEIGHTS,
        )
        from synthed.simulation.engine_config import EngineConfig

        cfg = EngineConfig()
        overrides = {"_EXAM_GPA_WEIGHT": 0.35, "_EXAM_ENG_WEIGHT": 0.35}
        _normalize_weight_group(overrides, cfg, _EXAM_QUALITY_WEIGHTS)

        total = sum(overrides.get(k, getattr(cfg, k)) for k in _EXAM_QUALITY_WEIGHTS)
        assert total == pytest.approx(1.0)

    def test_submit_weights_unchanged_when_under_cap(self):
        """Submit weights stay unchanged when total <= 1.0 (cap_only mode)."""
        from synthed.analysis._sim_runner import (
            _normalize_weight_group, _ASSIGN_SUBMIT_WEIGHTS,
        )
        from synthed.simulation.engine_config import EngineConfig

        cfg = EngineConfig()
        overrides = {"_ASSIGN_SUBMIT_BASE": 0.15}  # total = 0.15 + 0.30 + 0.20 + 0.20 = 0.85
        _normalize_weight_group(overrides, cfg, _ASSIGN_SUBMIT_WEIGHTS, cap_only=True)
        assert overrides["_ASSIGN_SUBMIT_BASE"] == pytest.approx(0.15)
        assert "_ASSIGN_SUBMIT_REG_WEIGHT" not in overrides  # untouched

    def test_submit_weights_scaled_down_when_over_cap(self):
        """Submit weights are scaled down when total > 1.0 (cap_only mode)."""
        from synthed.analysis._sim_runner import (
            _normalize_weight_group, _ASSIGN_SUBMIT_WEIGHTS,
        )
        from synthed.simulation.engine_config import EngineConfig

        cfg = EngineConfig()
        overrides = {"_ASSIGN_SUBMIT_BASE": 0.50}  # total = 0.50 + 0.30 + 0.20 + 0.20 = 1.20
        _normalize_weight_group(overrides, cfg, _ASSIGN_SUBMIT_WEIGHTS, cap_only=True)

        total = sum(overrides.get(k, getattr(cfg, k)) for k in _ASSIGN_SUBMIT_WEIGHTS)
        assert total == pytest.approx(1.0)


class TestSimRunnerCalibrationMode:
    """Tests for calibration_mode=True skipping temp directory creation."""

    def test_calibration_mode_does_not_create_tmpdir(self):
        """tempfile.mkdtemp must NOT be called when calibration_mode=True."""
        from unittest.mock import patch
        from synthed.agents.persona import PersonaConfig
        from synthed.analysis._sim_runner import run_simulation_with_overrides

        default_config = PersonaConfig()
        with patch("synthed.analysis._sim_runner.tempfile.mkdtemp") as mock_mkdtemp:
            run_simulation_with_overrides(
                {},
                n_students=20,
                seed=42,
                default_config=default_config,
                calibration_mode=True,
            )
        mock_mkdtemp.assert_not_called()

    def test_calibration_mode_returns_expected_keys(self):
        """calibration_mode=True run returns same dict structure as normal run."""
        from synthed.agents.persona import PersonaConfig
        from synthed.analysis._sim_runner import run_simulation_with_overrides

        default_config = PersonaConfig()
        result = run_simulation_with_overrides(
            {},
            n_students=20,
            seed=42,
            default_config=default_config,
            calibration_mode=True,
        )
        expected_keys = {
            "dropout_rate", "mean_engagement", "mean_gpa",
            "std_engagement", "course_pass_rate", "course_distinction_rate", "course_fail_rate",
        }
        assert expected_keys == set(result.keys())


# ─────────────────────────────────────────────
# Failure handling (audit v1, Finding 5)
# ─────────────────────────────────────────────

class TestResultWithRetry:
    """A failed Sobol sample is retried, then the run fails fast.

    Placeholder zeros must never enter the sensitivity indices (Saltelli's
    rigid sample matrix forbids dropping rows), so a persistently failing
    sample must raise rather than be silently zero-filled.
    """

    def test_returns_first_successful_result(self):
        """The first success after transient failures is returned (earlier tries retried)."""
        calls = []

        def attempt():
            """Simulated worker: fail the first two calls, then succeed."""
            calls.append(1)
            if len(calls) < 3:
                raise RuntimeError("transient")
            return {"dropout_rate": 0.4}

        result = SobolAnalyzer._result_with_retry(
            attempt, max_attempts=3, label="Sobol simulation 1/4",
        )
        assert result == {"dropout_rate": 0.4}
        assert len(calls) == 3

    def test_raises_after_exhausting_attempts(self):
        """Exhausting every attempt raises RuntimeError rather than a silent placeholder."""
        calls = []

        def attempt():
            """Simulated worker: always fail."""
            calls.append(1)
            raise ValueError("worker exploded")

        with pytest.raises(RuntimeError, match="failed after 3 attempts"):
            SobolAnalyzer._result_with_retry(
                attempt, max_attempts=3, label="Sobol simulation 2/4",
            )
        assert len(calls) == 3

    def test_chains_original_exception(self):
        """The raised RuntimeError chains the last underlying worker exception."""
        def attempt():
            """Simulated worker: always fail with a known root cause."""
            raise ValueError("root cause")

        with pytest.raises(RuntimeError) as exc_info:
            SobolAnalyzer._result_with_retry(
                attempt, max_attempts=2, label="Sobol simulation 3/4",
            )
        assert isinstance(exc_info.value.__cause__, ValueError)
        assert "root cause" in str(exc_info.value.__cause__)

    def test_immediate_success_calls_once(self):
        """A sample that succeeds on the first call is not retried."""
        calls = []

        def attempt():
            """Simulated worker: succeed immediately."""
            calls.append(1)
            return "ok"

        result = SobolAnalyzer._result_with_retry(
            attempt, max_attempts=3, label="Sobol simulation 4/4",
        )
        assert result == "ok"
        assert len(calls) == 1


# ─────────────────────────────────────────────
# Parallel retry wiring (audit v1 Finding 5 / automated review)
# ─────────────────────────────────────────────

class TestParallelRetryWiring:
    """End-to-end coverage of ``_run_simulations``' parallel failure handling.

    Uses real ``ProcessPoolExecutor`` workers (no mocks) so the picklability,
    IPC, broken-pool, and fresh-executor-retry paths are all exercised.
    """

    @pytest.mark.slow
    def test_parallel_recovers_after_worker_death(self, tmp_path, monkeypatch):
        """A worker that dies (breaks its pool) on first sighting still recovers.

        Each retry runs on a fresh executor, so a pool broken by an abrupt
        worker death does not doom the run: every sample is re-run in isolation
        and no slot is left ``None`` or zero-filled.
        """
        monkeypatch.setattr(
            "synthed.analysis.sobol_sensitivity.run_simulation_with_overrides",
            partial(die_on_first_sighting_worker, marker_dir=str(tmp_path)),
        )
        subset = (SobolParameter("config.dropout_base_rate", 0.50, 0.90, "Dropout scaling"),)
        analyzer = SobolAnalyzer(n_students=10, seed=42, parameters=subset, n_workers=2)
        samples = analyzer.generate_samples(4)  # 4 * (1 + 2) = 12 rows
        outputs = analyzer._run_simulations(samples)
        assert len(outputs) == len(samples)
        assert all(isinstance(o, dict) for o in outputs)
        assert all(o.get("mean_engagement") is not None for o in outputs)

    @pytest.mark.slow
    def test_parallel_fail_fast_on_persistent_failure(self, monkeypatch):
        """A sample that fails every attempt aborts the run instead of zero-filling.

        Placeholder rows must never reach the Saltelli analysis, so an
        unrecoverable sample raises ``RuntimeError`` rather than returning
        fabricated metrics.
        """
        monkeypatch.setattr(
            "synthed.analysis.sobol_sensitivity.run_simulation_with_overrides",
            always_failing_worker,
        )
        subset = (SobolParameter("config.dropout_base_rate", 0.50, 0.90, "Dropout scaling"),)
        analyzer = SobolAnalyzer(n_students=10, seed=42, parameters=subset, n_workers=2)
        samples = analyzer.generate_samples(4)
        with pytest.raises(RuntimeError, match="aborting Sobol analysis"):
            analyzer._run_simulations(samples)

    @pytest.mark.slow
    def test_parallel_preserves_sample_order(self, monkeypatch):
        """``outputs[i]`` corresponds to ``samples[i]`` — the future→index map keeps order."""
        monkeypatch.setattr(
            "synthed.analysis.sobol_sensitivity.run_simulation_with_overrides",
            echo_first_param_worker,
        )
        subset = (SobolParameter("config.dropout_base_rate", 0.50, 0.90, "Dropout scaling"),)
        analyzer = SobolAnalyzer(n_students=10, seed=42, parameters=subset, n_workers=2)
        samples = analyzer.generate_samples(4)
        outputs = analyzer._run_simulations(samples)
        for i, o in enumerate(outputs):
            assert o["dropout_rate"] == pytest.approx(float(samples[i][0]))

    @pytest.mark.slow
    def test_parallel_timeout_routes_unfinished_to_retry(self, tmp_path, monkeypatch, caplog):
        """A parallel pass that exceeds its time budget (FuturesTimeout) routes the
        unfinished samples to isolated retry, which recovers them — no None/placeholder
        row reaches the analysis.
        """
        # Shrink the worker timeout so the parallel pass times out in ~seconds
        # (as_completed budget = _WORKER_TIMEOUT_S * n_total) while the first
        # sighting of each sample hangs past it.
        production_timeout = sobol_sensitivity._WORKER_TIMEOUT_S
        monkeypatch.setattr("synthed.analysis.sobol_sensitivity._WORKER_TIMEOUT_S", 1)
        # The same constant bounds each isolated retry, and one second does not
        # reliably cover starting a fresh worker process on a loaded machine.
        # Restore the production value before delegating to the real retry.
        real_isolated_run = SobolAnalyzer._run_sample_isolated

        isolated_overrides = []

        def isolated_run_with_production_timeout(worker, overrides):
            isolated_overrides.append(overrides)
            monkeypatch.setattr(
                "synthed.analysis.sobol_sensitivity._WORKER_TIMEOUT_S", production_timeout,
            )
            return real_isolated_run(worker, overrides)

        monkeypatch.setattr(
            SobolAnalyzer, "_run_sample_isolated",
            staticmethod(isolated_run_with_production_timeout),
        )
        monkeypatch.setattr(
            "synthed.analysis.sobol_sensitivity.run_simulation_with_overrides",
            partial(hang_first_then_succeed_worker, marker_dir=str(tmp_path)),
        )
        subset = (SobolParameter("config.dropout_base_rate", 0.50, 0.90, "Dropout scaling"),)
        analyzer = SobolAnalyzer(n_students=10, seed=42, parameters=subset, n_workers=2)
        samples = analyzer.generate_samples(1)  # 1 * (1 + 2) = 3 rows
        with caplog.at_level(logging.WARNING, logger="synthed.analysis.sobol_sensitivity"):
            outputs = analyzer._run_simulations(samples)
        assert outputs == [VALID_METRICS] * len(samples)
        # Every unfinished sample went through the isolated retry, in order.
        assert isolated_overrides == [
            {"config.dropout_base_rate": float(row[0])} for row in samples
        ]
        assert any("exceeded its time budget" in r.getMessage() for r in caplog.records)


SCRIPTED_ROWS = np.array([[0.2], [0.4], [0.6]])


def _run_scripted(monkeypatch, pool: ScriptedPool, isolated=None) -> tuple[list[dict], list[float]]:
    """Run three rows on ``pool``; return the outputs and the isolated retries."""
    retried = []

    def isolated_run(worker, overrides):
        """Record the retried row and delegate to the test's behaviour."""
        (value,) = overrides.values()
        retried.append(value)
        return isolated(value) if isolated else {"value": value, "source": "isolated"}

    monkeypatch.setattr("concurrent.futures.ProcessPoolExecutor", pool)
    monkeypatch.setattr(SobolAnalyzer, "_run_sample_isolated", staticmethod(isolated_run))
    analyzer = SobolAnalyzer(
        parameters=(SobolParameter("config.employment_rate", 0.1, 0.9, "test"),), n_workers=2,
    )
    return analyzer._run_simulations(SCRIPTED_ROWS), retried


class TestSubmissionFailure:
    """A pool that breaks while rows are submitted loses no row and repeats none."""

    @pytest.mark.parametrize(("breaks_at", "sources", "retried"), [
        (0, ["isolated", "isolated", "isolated"], [0.2, 0.4, 0.6]),
        (1, ["pool", "isolated", "isolated"], [0.4, 0.6]),
        (2, ["pool", "pool", "isolated"], [0.6]),
    ])
    def test_unsubmitted_rows_are_recovered_in_order(self, monkeypatch, breaks_at, sources, retried):
        """Accepted rows keep their pool result; only the others run in isolation."""
        pool = ScriptedPool(breaks_at=breaks_at)
        outputs, isolated_rows = _run_scripted(monkeypatch, pool)
        assert [row["value"] for row in outputs] == [0.2, 0.4, 0.6]
        assert [row["source"] for row in outputs] == sources
        assert isolated_rows == retried
        assert pool.shutdown_calls == 1

    def test_accepted_row_that_fails_is_recovered_too(self, monkeypatch):
        outputs, isolated_rows = _run_scripted(monkeypatch, ScriptedPool(breaks_at=2, failing=(0,)))
        assert [row["source"] for row in outputs] == ["isolated", "pool", "isolated"]
        assert isolated_rows == [0.2, 0.6]

    def test_accepted_row_that_never_finishes_is_recovered_too(self, monkeypatch):
        """The collection budget still applies after a submission failure."""
        monkeypatch.setattr(sobol_sensitivity, "_WORKER_TIMEOUT_S", 0.01)
        outputs, isolated_rows = _run_scripted(
            monkeypatch, ScriptedPool(breaks_at=2, unfinished=(1,)),
        )
        assert [row["source"] for row in outputs] == ["pool", "isolated", "isolated"]
        assert isolated_rows == [0.4, 0.6]

    def test_failure_is_logged_with_the_row_and_the_remaining_count(self, monkeypatch, caplog):
        with caplog.at_level(logging.WARNING, logger="synthed.analysis.sobol_sensitivity"):
            _run_scripted(monkeypatch, ScriptedPool(breaks_at=1))
        assert any(
            "index 1" in r.getMessage() and "2 of 3" in r.getMessage() for r in caplog.records
        )

    def test_recovered_rows_are_reported_as_progress(self, monkeypatch, caplog):
        """Isolated retries run one by one, so a long phase must not look stalled."""
        with caplog.at_level(logging.INFO, logger="synthed.analysis.sobol_sensitivity"):
            _run_scripted(monkeypatch, ScriptedPool(breaks_at=1))
        messages = [r.getMessage() for r in caplog.records]
        retry_start = next(i for i, m in enumerate(messages) if m.startswith("Retrying 2 missing"))
        retry_progress = [m for m in messages[retry_start + 1:] if "Progress" in m]
        assert ["1/2" in m or "2/2" in m for m in retry_progress] == [True, True]

    def test_exhausted_retries_abort_before_analysis(self, monkeypatch):
        """Each missing row gets the bounded retry budget, then the run stops."""
        attempts = []

        def always_fails(value):
            """Fail every isolated attempt."""
            attempts.append(value)
            raise RuntimeError("still failing")

        def unexpected(*args, **kwargs):
            """Stand in for the SALib analysis, which must not start."""
            raise AssertionError("analysis started with missing rows")

        monkeypatch.setattr(sobol_sensitivity.sobol_analyze, "analyze", unexpected)
        monkeypatch.setattr("concurrent.futures.ProcessPoolExecutor", ScriptedPool(breaks_at=1))
        monkeypatch.setattr(
            SobolAnalyzer, "_run_sample_isolated",
            staticmethod(lambda worker, overrides: always_fails(*overrides.values())),
        )
        analyzer = SobolAnalyzer(
            parameters=(SobolParameter("config.employment_rate", 0.1, 0.9, "test"),), n_workers=2,
        )
        with pytest.raises(RuntimeError, match="simulation 2/3 failed after"):
            analyzer.run(sample_matrix=SCRIPTED_ROWS)
        assert attempts == [0.4] * sobol_sensitivity._MAX_SAMPLE_RETRY_ATTEMPTS

    @pytest.mark.parametrize("error_type", [TypeError, RuntimeError])
    def test_other_submission_errors_are_not_retried(self, monkeypatch, error_type):
        """Any other error surfaces at once, and the pool is still released.

        ``BrokenProcessPool`` is a ``RuntimeError``, so a plain one must not be
        mistaken for a broken pool.
        """
        isolated_rows = []
        pool = ScriptedPool(breaks_at=1, submit_error=error_type("bad call"))
        with pytest.raises(error_type, match="bad call"):
            _run_scripted(monkeypatch, pool, isolated=isolated_rows.append)
        assert isolated_rows == []
        assert pool.shutdown_calls == 1

    def test_out_of_order_completion_keeps_the_sample_order(self, monkeypatch):
        """Results are stored by row, whatever order the futures finish in."""
        monkeypatch.setattr(
            "concurrent.futures.as_completed", lambda futures, timeout: reversed(list(futures)),
        )
        outputs, isolated_rows = _run_scripted(monkeypatch, ScriptedPool())
        assert [row["value"] for row in outputs] == [0.2, 0.4, 0.6]
        assert isolated_rows == []

    def test_row_without_a_result_is_an_error(self, monkeypatch):
        """A retry that returns nothing must not leave a gap in the sample matrix."""
        with pytest.raises(RuntimeError, match=r"no result.*\[1, 2\]"):
            _run_scripted(monkeypatch, ScriptedPool(breaks_at=1), isolated=lambda value: None)
