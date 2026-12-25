"""A retained student without a simulated week has no final engagement, not 0."""

from __future__ import annotations

import pytest

from synthed.pipeline import SynthEdPipeline
from synthed.pipeline_config import PipelineConfig
from synthed.simulation.state import SimulationState
from synthed.simulation.statistics import summary_statistics

_SEEDS = (42, 7, 123)


def _state(student_id: str, history: list[float], dropped: bool = False) -> SimulationState:
    return SimulationState(
        student_id=student_id, has_dropped_out=dropped,
        dropout_week=1 if dropped else None, weekly_engagement_history=history,
    )


def _summary(*states: SimulationState) -> dict:
    return summary_statistics({s.student_id: s for s in states})


class TestEmptyHistory:
    def test_empty_history_is_left_out_of_the_mean(self):
        summary = _summary(_state("a", []), _state("b", [0.5]))
        assert summary["mean_final_engagement"] == 0.5
        assert summary["std_final_engagement"] == 0.0
        assert summary["retained_students"] == 2
        assert summary["retained_without_engagement"] == 1

    def test_only_empty_histories_have_no_mean(self):
        summary = _summary(_state("a", []), _state("b", []))
        assert summary["mean_final_engagement"] is None
        assert summary["std_final_engagement"] is None
        assert summary["retained_without_engagement"] == 2

    def test_observed_zero_engagement_is_counted(self):
        summary = _summary(_state("a", [0.4, 0.0]), _state("b", [0.5]))
        assert summary["mean_final_engagement"] == 0.25
        assert summary["retained_without_engagement"] == 0

    def test_withdrawn_student_is_not_counted_as_left_out(self):
        summary = _summary(_state("a", [], dropped=True), _state("b", [0.5]))
        assert summary["mean_final_engagement"] == 0.5
        assert summary["retained_without_engagement"] == 0


class TestPipelineRuns:
    @pytest.mark.parametrize("n_semesters", [1, 2])
    @pytest.mark.parametrize("seed", _SEEDS)
    def test_every_retained_student_has_an_engagement_value(self, tmp_path, seed, n_semesters):
        report = SynthEdPipeline(config=PipelineConfig(
            seed=seed, output_dir=str(tmp_path), n_semesters=n_semesters,
        )).run(n_students=60)
        summary = report["simulation_summary"]
        assert summary["retained_without_engagement"] == 0
        assert summary["mean_final_engagement"] is not None
