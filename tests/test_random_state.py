"""Random-state ownership: the host's ``random`` module and repeated runs."""

from __future__ import annotations

import random
from dataclasses import replace

import pytest

from synthed.analysis.auto_bounds import auto_bounds
from synthed.analysis.sobol_sensitivity import SobolAnalyzer
from synthed.pipeline import SynthEdPipeline
from synthed.pipeline_config import PipelineConfig
from synthed.simulation.engine import SimulationEngine
from synthed.simulation.environment import ODLEnvironment

SEEDS = (42, 7, 123)


def _host_state_after(action) -> tuple[object, object]:
    """Return the host's random state before and after ``action``."""
    random.seed(999)
    before = random.getstate()
    action()
    return before, random.getstate()


class TestHostRandomModule:
    """Nothing in the package may reseed the standard-library generator."""

    @pytest.mark.parametrize("seed", SEEDS)
    def test_building_an_engine_keeps_the_host_stream(self, seed):
        before, after = _host_state_after(
            lambda: SimulationEngine(ODLEnvironment(), seed=seed),
        )
        assert after == before

    def test_auto_bounds_keeps_the_host_stream(self):
        before, after = _host_state_after(auto_bounds)
        assert after == before

    def test_building_a_sobol_analyzer_keeps_the_host_stream(self):
        before, after = _host_state_after(lambda: SobolAnalyzer(n_students=10))
        assert after == before

    @pytest.mark.parametrize("seed", SEEDS)
    def test_a_pipeline_run_keeps_the_host_stream(self, seed):
        pipeline = SynthEdPipeline(
            config=PipelineConfig(seed=seed, output_dir=None), _calibration_mode=True,
        )
        before, after = _host_state_after(lambda: pipeline.run(n_students=20))
        assert after == before


def _fingerprint(report: dict) -> dict:
    """Everything a run reports except its wall-clock timing."""
    return {key: value for key, value in report.items() if key != "timing"}


class TestSecondRunOnOnePipeline:
    """``SynthEdPipeline.run()`` depends on its configuration and arguments only."""

    @pytest.mark.parametrize("seed", SEEDS)
    @pytest.mark.parametrize("n_semesters", (1, 2))
    def test_second_run_equals_the_first(self, seed, n_semesters):
        config = PipelineConfig(seed=seed, output_dir=None, n_semesters=n_semesters)
        pipeline = SynthEdPipeline(config=config, _calibration_mode=True)
        first = _fingerprint(pipeline.run(n_students=60))
        second = _fingerprint(pipeline.run(n_students=60))
        assert second == first

    @pytest.mark.parametrize("seed", SEEDS)
    def test_second_run_equals_a_new_pipeline(self, seed):
        config = PipelineConfig(seed=seed, output_dir=None)
        reused = SynthEdPipeline(config=config, _calibration_mode=True)
        reused.run(n_students=40)
        again = _fingerprint(reused.run(n_students=60))
        fresh = _fingerprint(
            SynthEdPipeline(config=config, _calibration_mode=True).run(n_students=60),
        )
        assert again == fresh

    @pytest.mark.parametrize("seed", SEEDS)
    def test_named_cohort_is_regenerated(self, seed, monkeypatch):
        base = PipelineConfig(seed=seed, output_dir=None)
        config = replace(
            base, persona_config=replace(base.persona_config, generate_names=True),
        )
        pipeline = SynthEdPipeline(config=config, _calibration_mode=True)
        cohorts: list[list[tuple]] = []
        run_engine = pipeline.engine.run

        def capture(students, *args, **kwargs):
            cohorts.append([
                (s.display_id, s.name, s.age, s.gender, s.prior_gpa, s.self_efficacy)
                for s in students
            ])
            return run_engine(students, *args, **kwargs)

        monkeypatch.setattr(pipeline.engine, "run", capture)
        pipeline.run(n_students=30)
        pipeline.run(n_students=30)
        assert cohorts[1] == cohorts[0]
        assert len({name for _, name, *_ in cohorts[0]}) > 1


class TestEngineStreamContinues:
    """The engine keeps its stream between runs; multi-semester runs rely on it."""

    @pytest.mark.parametrize("seed", SEEDS)
    def test_second_engine_run_continues_the_stream(self, seed):
        config = PipelineConfig(seed=seed, output_dir=None)
        pipeline = SynthEdPipeline(config=config, _calibration_mode=True)
        students = pipeline.factory.generate_population(n=60)
        pipeline.engine.run(students)
        state_after_first = pipeline.engine.rng.bit_generator.state
        pipeline.engine.run(students)
        assert pipeline.engine.rng.bit_generator.state != state_after_first

    @pytest.mark.parametrize("seed", SEEDS)
    def test_reset_restores_the_first_engine_run(self, seed):
        config = PipelineConfig(seed=seed, output_dir=None)
        pipeline = SynthEdPipeline(config=config, _calibration_mode=True)
        students = pipeline.factory.generate_population(n=60)
        _, first, _ = pipeline.engine.run(students)
        pipeline.engine.reset_random_state()
        _, second, _ = pipeline.engine.run(students)
        assert [
            (s.has_dropped_out, s.dropout_week, s.cumulative_gpa, s.weekly_engagement_history)
            for s in second.values()
        ] == [
            (s.has_dropped_out, s.dropout_week, s.cumulative_gpa, s.weekly_engagement_history)
            for s in first.values()
        ]
