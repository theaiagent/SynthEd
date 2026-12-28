"""The report's network summary describes the same students as outcomes.csv."""

from __future__ import annotations

import csv
import json

import pytest

from synthed.pipeline import SynthEdPipeline
from synthed.pipeline_config import PipelineConfig

_N_STUDENTS = 200


@pytest.mark.parametrize("model_enrollment", [False, True])
@pytest.mark.parametrize("seed", [42, 7, 123])
def test_coactivity_connects_more_peers_in_the_larger_cohort(seed, model_enrollment):
    """Characterize the two measured sizes without assuming monotonicity at every N."""
    def mean_degree(size):
        pipeline = SynthEdPipeline(config=PipelineConfig(
            seed=seed, output_dir=None, model_enrollment=model_enrollment,
        ))
        return pipeline.run(n_students=size)["network_summary"]["mean_degree"]

    assert mean_degree(500) > mean_degree(50)


@pytest.mark.parametrize("n_semesters", [1, 2])
@pytest.mark.parametrize("seed", [42, 7, 123])
def test_network_summary_matches_exported_degrees(tmp_path, seed, n_semesters):
    report = SynthEdPipeline(config=PipelineConfig(
        output_dir=str(tmp_path), seed=seed, n_semesters=n_semesters,
    )).run(n_students=_N_STUDENTS)
    with (tmp_path / "outcomes.csv").open(encoding="utf-8", newline="") as stream:
        degrees = [int(row["network_degree"]) for row in csv.DictReader(stream)]
    summary = report["network_summary"]

    # The cohort holds both kinds of student, so neither count is trivially right.
    assert len(degrees) == _N_STUDENTS
    assert 0 < degrees.count(0) < _N_STUDENTS
    assert summary["total_nodes"] == _N_STUDENTS
    assert summary["isolates"] == degrees.count(0)
    assert summary["mean_degree"] == sum(degrees) / _N_STUDENTS
    assert summary["max_degree"] == max(degrees)
    # A pair is one edge; a per-direction count would equal the sum of the degrees.
    assert summary["unique_edges"] < sum(degrees) <= 2 * summary["unique_edges"]
    assert sum(summary["link_type_distribution"].values()) >= summary["unique_edges"]
    assert list(summary["link_type_distribution"]) == sorted(summary["link_type_distribution"])
    saved = json.loads((tmp_path / "pipeline_report.json").read_text(encoding="utf-8"))
    assert saved["network_summary"] == summary
