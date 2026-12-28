"""Guard the denominators and passive observations in the decision record."""

from pathlib import Path

import pytest


def test_guide_identifies_the_shared_absolute_thresholds():
    guide = (Path(__file__).resolve().parents[1] / "docs/GUIDE.md").read_text(encoding="utf-8")
    assert "ENGAGEMENT_EVIDENCE.md" in guide
    assert "All three modes share the same absolute thresholds" in guide


@pytest.mark.parametrize("enabled", [False, True])
def test_observing_the_run_preserves_the_public_result(enabled):
    from scripts.measure_engagement_evidence import measure
    from synthed.pipeline import SynthEdPipeline
    from synthed.pipeline_config import PipelineConfig

    report = SynthEdPipeline(config=PipelineConfig(
        output_dir=None, seed=42, model_enrollment=enabled,
    )).run(n_students=20)
    row = measure(20, 42, enabled)
    summary = report["simulation_summary"]
    assert row["dropout"] == summary["dropout_rate"]
    assert row["engagement"] == summary["mean_final_engagement"]
    assert row["graded_students"] + row["missing_gpa"] == 20
    assert row["first_slots"] <= row["slots"]
    assert row["late"] <= row["submitted"] <= row["slots"]
    assert row["no_deadline_penalty"] <= row["penalty"]
    assert row["weekly_floor"] <= row["weeks"]
    assert row["sat"] <= row["courses"]
    for mode in ("mixed", "exam_only", "continuous"):
        counts = row[mode]
        assert counts["fail"] + counts["pass"] + counts["distinction"] == row["courses"]
        assert counts["sat_fail"] + counts["sat_pass"] + counts["sat_distinction"] == row["sat"]
