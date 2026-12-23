"""Tests for Sobol sensitivity analysis."""

from __future__ import annotations

import logging

import numpy as np
import pytest

from synthed.analysis.sobol_sensitivity import (
    SOBOL_PARAMETER_SPACE,
    SobolAnalyzer,
    SobolParameter,
    SobolResult,
)
from synthed.analysis import sobol_sensitivity
from synthed.analysis._sim_runner import run_simulation_with_overrides
from tests._parallel_fakes import (
    VALID_METRICS,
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

    def test_negative_indices_clipped_to_zero(self):
        """Negative Sobol indices (numerical noise) are clipped to 0."""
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
        assert rankings[0].s1 == 0.0
        assert rankings[0].st == 0.0
        assert rankings[0].interaction == 0.0


# ─────────────────────────────────────────────
# Integration test (small-scale)
# ─────────────────────────────────────────────

class TestSobolIntegration:
    @pytest.mark.slow
    def test_full_run_with_minimal_params(self):
        """
        End-to-end Sobol with 2 parameters, N=8, n_students=15.

        This is a smoke test — Sobol indices with so few samples are
        not statistically meaningful, but the pipeline must complete
        without errors and return valid structure.
        """
        subset = (
            SobolParameter("config.dropout_base_rate", 0.50, 0.90, "Dropout scaling"),
            SobolParameter("config.employment_rate", 0.40, 0.90, "Employment rate"),
        )
        analyzer = SobolAnalyzer(n_students=15, seed=42, parameters=subset)
        results = analyzer.run(n_samples=8)

        # Should produce 3 results (dropout_rate, mean_engagement, mean_gpa)
        assert len(results) == 3
        assert results[0].metric == "dropout_rate"
        assert results[1].metric == "mean_engagement"
        assert results[2].metric == "mean_gpa"

        # Each result has correct shape
        for r in results:
            assert len(r.s1) == 2
            assert len(r.st) == 2
            assert r.n_simulations == 8 * (2 + 2)  # 32

        # Rankings work
        rankings = analyzer.rank(results[0])
        assert len(rankings) == 2
        assert rankings[0].rank == 1
        assert rankings[1].rank == 2

    @pytest.mark.slow
    def test_parallel_run_matches_sequential_structure(self):
        """
        Parallel branch (`n_workers=2`) must produce the same dict structure
        and result count as sequential. Uses real ProcessPoolExecutor — mocking
        would skip the picklability + IPC paths we rely on in production.
        """
        subset = (
            SobolParameter("config.dropout_base_rate", 0.50, 0.90, "Dropout scaling"),
        )
        analyzer = SobolAnalyzer(
            n_students=10, seed=42, parameters=subset, n_workers=2,
        )
        assert analyzer._n_workers == 2  # guard against silent fallback to sequential
        results = analyzer.run(n_samples=4)
        # 1 param → 1*(D+2) = 3 results per metric; 3 metrics
        assert len(results) == 3
        for r in results:
            assert len(r.s1) == 1
            assert len(r.st) == 1
            assert r.n_simulations == 4 * (1 + 2)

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
            "std_engagement", "pass_rate", "distinction_rate", "fail_rate",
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
# Parallel retry wiring (audit v1 Finding 5 / CodeRabbit)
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
        monkeypatch.setenv("SOBOL_FLAKY_DIR", str(tmp_path))
        monkeypatch.setattr(
            "synthed.analysis.sobol_sensitivity.run_simulation_with_overrides",
            die_on_first_sighting_worker,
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
        monkeypatch.setenv("SOBOL_FLAKY_DIR", str(tmp_path))
        monkeypatch.setattr(
            "synthed.analysis.sobol_sensitivity.run_simulation_with_overrides",
            hang_first_then_succeed_worker,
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
