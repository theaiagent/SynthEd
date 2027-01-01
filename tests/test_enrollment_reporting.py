"""Reconcile enrollment reports against the files a consumer actually reads."""

import csv
import json
from collections import Counter

import pytest

from synthed.pipeline import SynthEdPipeline
from synthed.pipeline_config import PipelineConfig
from synthed.simulation.enrollment import EnrollmentConfig
from synthed.validation.report_contract import show_result_details


def _rows(path):
    with path.open(encoding="utf-8", newline="") as file:
        return list(csv.DictReader(file))


def _pipeline(tmp_path, monkeypatch, terms, **options):
    pipeline = SynthEdPipeline(PipelineConfig(
        seed=42, output_dir=str(tmp_path), model_enrollment=True,
        n_semesters=terms, **options,
    ))
    monkeypatch.setattr(pipeline.engine.unavoidable_withdrawal, "check_withdrawal", lambda *args: False)
    return pipeline


def _mixed_cohort(tmp_path, monkeypatch):
    pipeline = _pipeline(tmp_path, monkeypatch, 4, enrollment_config=EnrollmentConfig(removal_after=2))

    def decide(ctx):
        # One permanent withdrawal, one return, one removal and one late gap.
        index = int(ctx.student.display_id.split("-")[1])
        week = pipeline.engine._weeks_elapsed
        if index == 1 and week == 1:
            ctx.state.dropout_phase = 5
        elif (index in (2, 3) and week == 14) or (index == 4 and week == 42):
            ctx.state.dropout_phase = 4
            ctx.state.perceived_cost_benefit = 0.50 if index == 2 else 0.0

    monkeypatch.setattr(pipeline.engine.baulke, "on_post_peer_step", decide)
    # Phase 4 leads to nonrenewal here. The draw itself is tested in test_break_rules.py.
    monkeypatch.setattr(pipeline.engine, "_misses_registration", lambda student: True)
    return pipeline.run(n_students=5)


def test_calendar_integer_type_remains_valid_for_export(tmp_path):
    import numpy as np

    from synthed.simulation.environment import ODLEnvironment

    pipeline = SynthEdPipeline(PipelineConfig(
        output_dir=str(tmp_path), n_semesters=2, model_enrollment=True,
        environment=ODLEnvironment(total_weeks=np.int64(14)),
    ))
    pipeline.run(n_students=5)
    assert "week_28" in _rows(tmp_path / "weekly_engagement.csv")[0]


def test_policy_round_trip_keeps_numeric_scalars_in_json(tmp_path, monkeypatch):
    import numpy as np

    policy = EnrollmentConfig(return_threshold=np.float32(0.44), removal_after=np.int64(3))
    pipeline = _pipeline(tmp_path, monkeypatch, 1, enrollment_config=policy)
    wire = json.loads(json.dumps(pipeline.config.to_dict()))
    assert PipelineConfig.from_dict(wire).enrollment_config == policy
    pipeline.run(n_students=5)
    report = json.loads((tmp_path / "pipeline_report.json").read_text(encoding="utf-8"))
    assert report["config"]["enrollment_config"] == wire["enrollment_config"]


def test_csv_reconstructs_report_and_current_dropout_validation(tmp_path, monkeypatch):
    run = _mixed_cohort(tmp_path, monkeypatch)
    saved = json.loads((tmp_path / "pipeline_report.json").read_text(encoding="utf-8"))
    assert saved["config"]["enrollment_config"] == {"return_threshold": 0.40, "removal_after": 2}
    history = _rows(tmp_path / "enrollment_history.csv")
    outcomes = _rows(tmp_path / "outcomes.csv")
    assert len(history) == len({(r["student_id"], r["semester"]) for r in history}) == 20
    assert len(outcomes) == 5
    assert saved["semester_summary"] == run["semester_summary"]
    assert [r["dropouts"] for r in run["semester_summary"]] == [1, 3, 2, 3]
    assert [r["ever_left"] for r in run["semester_summary"]] == [1, 3, 3, 4]
    for index, term in enumerate(run["semester_summary"], 1):
        rows = [r for r in history if int(r["semester"]) == index]
        assert {r["student_id"] for r in rows} == {r["student_id"] for r in outcomes}
        counts = Counter(r["enrollment_status"] for r in rows)
        assert sum(term[key] for key in ("enrolled", "not_registered", "withdrawn", "removed")) == 5
        for key in ("enrolled", "not_registered", "withdrawn", "removed"):
            assert term[key] == counts[key]
        for key in ("returned", "ever_left"):
            assert term[key] == sum(int(r[key]) for r in rows)
        assert term["dropouts"] == 5 - counts["enrolled"]
        assert term["dropout_rate"] == term["dropouts"] / 5
        assert term["ever_left_rate"] == term["ever_left"] / 5
    final = {r["student_id"]: r for r in history if r["semester"] == "4"}
    for row in outcomes:
        last = final[row["student_id"]]
        assert row["enrollment_status"] == last["enrollment_status"]
        assert int(row["has_dropped_out"]) == (last["enrollment_status"] != "enrolled")
        assert row["ever_left"] == last["ever_left"]
    summary = saved["simulation_summary"]
    assert summary["dropout_count"] == 3 and summary["retained_students"] == 2
    assert summary["dropouts_by_week"] == [1]
    assert all(summary[k] == v for k, v in saved["semester_summary"][-1].items())
    assert sum(summary["final_engagement_histogram"]["counts"]) == 2
    validation = saved["validation"]
    results = {row["test"]: row for row in validation["results"]}
    assert results["dropout_rate"]["synthetic"] == summary["dropout_rate"] == 0.6
    assert "single-term" in validation["enrollment_note"]
    assert "reference" in results["dropout_rate"]["details"]
    assert results["dropout_early_attrition"]["synthetic"] == 1.0
    assert "of observed withdrawal weeks" in results["dropout_early_attrition"]["details"]
    assert "1 of 3" in results["dropout_early_attrition"]["details"]
    assert "total_dropout=3" in results["dropout_negative_trend_rate"]["details"]
    for key in ("tinto_conscientiousness_dropout", "bean_metzner_financial_stress_dropout",
                "gpa_dropout_correlation", "engagement_trajectory_divergence", "dropout_rate",
                "dropout_early_attrition", "dropout_negative_trend_rate", "baulke_phase_distribution"):
        assert show_result_details(results[key])
        assert results[key]["enrollment_scope"]


@pytest.mark.parametrize("terms", [1, 4])
def test_all_leave_no_returns_or_fictitious_weeks(tmp_path, monkeypatch, terms):
    pipeline = _pipeline(tmp_path, monkeypatch, terms, enrollment_config=EnrollmentConfig(return_threshold=1))

    def last_week(ctx):
        if ctx.week == 14:
            ctx.state.dropout_phase = 5

    monkeypatch.setattr(pipeline.engine.baulke, "on_post_peer_step", last_week)
    report = pipeline.run(n_students=5)
    rows = report["semester_summary"]
    assert len(rows) == terms and rows[0]["enrolled"] == 5
    assert all(r["returned"] == 0 for r in rows)
    for row in rows[1:]:
        assert row["entrants"] == 0 and row["not_registered"] == 5
        assert row["dropout_rate"] == row["ever_left_rate"] == 1
    summary = report["simulation_summary"]
    assert summary["mean_dropout_week"] is None and not summary["dropouts_by_week"]
    assert summary["dropout_count"] == (0 if terms == 1 else 5)
    if terms > 1:
        assert summary["mean_final_engagement"] is None
    assert {r["semester"] for r in _rows(tmp_path / "course_outcomes.csv")} == {"1"}
    assert all(int(r["week"]) <= 14 for r in _rows(tmp_path / "interactions.csv"))
    checks = {r["test"]: r for r in report["validation"]["results"]}
    assert checks["dropout_early_attrition"]["status"] == "not_assessed"
    assert checks["dropout_rate"]["synthetic"] == summary["dropout_rate"]


def test_multi_term_oulad_refuses_before_writing(tmp_path, monkeypatch):
    pipeline = _pipeline(tmp_path, monkeypatch, 2, export_oulad=True)
    with pytest.raises(ValueError, match="OULAD"):
        pipeline.run(n_students=5)
    assert not list(tmp_path.iterdir())


def test_off_keeps_the_original_schema(tmp_path):
    report = SynthEdPipeline(PipelineConfig(output_dir=str(tmp_path), model_enrollment=False)).run(n_students=5)
    assert "model_enrollment" not in report["config"]
    assert "semester_summary" not in report
    assert "ever_left" not in report["simulation_summary"]
    assert "enrollment_note" not in report["validation"]
    assert not (tmp_path / "enrollment_history.csv").exists()
    assert {"enrollment_status", "ever_left"}.isdisjoint(_rows(tmp_path / "outcomes.csv")[0])
