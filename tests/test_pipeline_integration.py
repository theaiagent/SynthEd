"""Integration tests for the SynthEdPipeline."""

import logging
import warnings
from collections import Counter
from dataclasses import replace

import pytest

from synthed.pipeline import SynthEdPipeline
from synthed.pipeline_config import PipelineConfig
from synthed.simulation.environment import ODLEnvironment
from synthed.validation import ReferenceStatistics


@pytest.mark.parametrize("seed", [42, 7, 123])
def test_pipeline_reports_unsupported_gender_without_losing_students(tmp_path, seed):
    """A real custom cohort completes export and finite validation across seeds."""
    import csv
    import json
    from synthed.agents.persona import PersonaConfig

    pipeline = SynthEdPipeline(config=PipelineConfig(
        output_dir=str(tmp_path), seed=seed,
        persona_config=PersonaConfig(gender_distribution={"male": 0.4, "female": 0.4, "other": 0.2}),
    ))
    report = pipeline.run(n_students=30)
    assert report["simulation_summary"]["total_students"] == 30
    with (tmp_path / "students.csv").open(encoding="utf-8", newline="") as stream:
        students = list(csv.DictReader(stream))
    counts = Counter(s["gender"] for s in students)
    assert len(students) == 30 and counts["other"] > 0
    rows = [r for r in report["validation"]["results"] if r["test"] == "gender_distribution"]
    assert len(rows) == 1
    row = rows[0]
    assert row["status"] == "failed" and row["p_value"] == 0.0
    assert "reason=unexpected_category" in row["details"] and "n=30" in row["details"]
    for label, count in counts.items():
        assert f"'category': '{label}', 'observed': {count}" in row["details"]
    json.dumps(report, allow_nan=False)
    saved = json.loads((tmp_path / "pipeline_report.json").read_text(encoding="utf-8"))
    assert saved["validation"] == report["validation"]


@pytest.mark.parametrize("seed", [42, 7, 123])
def test_pipeline_validation_reuse_preserves_the_complete_report(tmp_path, monkeypatch, seed):
    """Each real cohort keeps the same report after unrelated GPA reference draws."""
    pipeline = SynthEdPipeline(config=PipelineConfig(seed=seed, output_dir=str(tmp_path)))
    validate = pipeline.validator.validate_all
    captured = {}

    def observe(*args, **kwargs):
        """Retain the actual pipeline inputs and explicit horizon for revalidation."""
        captured.update(args=args, kwargs=kwargs)
        return validate(*args, **kwargs)

    monkeypatch.setattr(pipeline.validator, "validate_all", observe)
    first = pipeline.run(n_students=30)["validation"]
    for _ in range(5):
        pipeline.validator._validate_academic([{"prior_gpa": 2.0}] * 7, [])
        assert validate(*captured["args"], **captured["kwargs"]) == first


@pytest.mark.parametrize("seed", [42, 7, 123])
def test_pipeline_reports_exact_boundary_checks_for_actual_proportions(tmp_path, seed):
    """Each actual seeded cohort is assessed against the zero-probability null."""
    report = SynthEdPipeline(config=PipelineConfig(
        seed=seed, output_dir=str(tmp_path), reference_stats=ReferenceStatistics(
            employment_rate=0.0, dropout_rate=0.0, dropout_range=None),
    )).run(n_students=30)
    rows = {r["test"]: r for r in report["validation"]["results"]}
    for name in ("employment_rate", "dropout_rate"):
        row = rows[name]
        assert row["metric"] == "Exact binomial boundary"
        assert row["statistic"] is None
        assert row["p_value"] == float(row["synthetic"] == 0.0)
        assert row["status"] == ("passed" if row["synthetic"] == 0.0 else "failed")
    assert rows["dropout_rate"]["synthetic"] == round(report["simulation_summary"]["dropout_rate"], 4)


@pytest.mark.parametrize("seed", [42, 7, 123])
def test_real_pipeline_preserves_outcomes_and_backstories(tmp_path, monkeypatch, seed):
    """Each seeded engine's true labels and immutable persona text reach validation."""
    pipeline = SynthEdPipeline(config=PipelineConfig(
        seed=seed, output_dir=str(tmp_path),
        reference_stats=ReferenceStatistics(pass_rate=0.4, distinction_rate=0.1)))
    generate = pipeline.factory.generate_population

    def population(*args, **kwargs):
        """Supply fictional text without calling an external enrichment provider."""
        return [replace(s, backstory="I work and care for family with passion for my career.")
                for s in generate(*args, **kwargs)]

    monkeypatch.setattr(pipeline.factory, "generate_population", population)
    prepare = pipeline._prepare_validation_data
    counts = Counter()

    def observe(students, states, network, **kwargs):
        """Compare the validation input with the actual factory and engine outputs."""
        data = prepare(students, states, network, **kwargs)
        assert [r["backstory"] for r in data[0]] == [s.backstory for s in students]
        expected = {s.id: [r.outcome for r in states[s.id].course_outcomes.values()]
                    for s in students}
        assert {r["student_id"]: r["course_outcomes"] for r in data[1]} == expected
        counts.update(label for labels in expected.values() for label in labels)
        return data

    monkeypatch.setattr(pipeline, "_prepare_validation_data", observe)
    report = pipeline.run(n_students=30)
    rows = {r["test"]: r for r in report["validation"]["results"]}
    enrollments = counts.total()
    assert enrollments == report["simulation_summary"]["course_outcomes"]["total"]["enrollments"]
    assert enrollments > 30
    assert rows["course_pass_rate"]["synthetic"] == round(counts["Pass"] / enrollments, 4)
    assert rows["course_distinction_rate"]["synthetic"] == round(
        counts["Distinction"] / enrollments, 4)
    assert rows["backstory_non_empty_rate"]["synthetic"] == 1.0
    assert rows["backstory_attribute_relevance"]["status"] != "not_assessed"


@pytest.mark.parametrize("seed", [42, 7, 123])
def test_course_rate_check_covers_every_semester(tmp_path, seed):
    """The check and the reported rate use the enrollments of both semesters."""
    report = SynthEdPipeline(config=PipelineConfig(
        seed=seed, output_dir=str(tmp_path), n_semesters=2,
        reference_stats=ReferenceStatistics(pass_rate=0.4))).run(n_students=30)
    rows = {r["test"]: r for r in report["validation"]["results"]}
    summary = report["simulation_summary"]["course_outcomes"]
    assert rows["course_pass_rate"]["synthetic"] == round(summary["total"]["pass_rate"], 4)
    assert summary["total"]["enrollments"] > summary["by_semester"][0]["enrollments"]


@pytest.mark.parametrize("seed", [42, 7, 123])
def test_run_that_ends_before_the_finals_does_not_assess_course_rates(
    tmp_path, seed, first_week_withdrawal,
):
    """The few withdrawals must not stand in for the courses that were not finished."""
    report = SynthEdPipeline(config=PipelineConfig(
        seed=seed, output_dir=str(tmp_path), environment=ODLEnvironment(total_weeks=7),
        reference_stats=ReferenceStatistics(pass_rate=0.4, distinction_rate=0.1),
    )).run(n_students=60)
    assert report["simulation_summary"]["dropout_count"] > 0
    rows = {r["test"]: r for r in report["validation"]["results"]}
    for name in ("course_pass_rate", "course_distinction_rate"):
        assert rows[name]["status"] == "not_assessed"


@pytest.mark.parametrize("seed", [42, 7, 123])
def test_two_semester_json_reload_matches_direct_config(tmp_path, seed):
    """Saved calendars and custom recovery must reproduce simulation and validation."""
    import json
    from dataclasses import replace
    from synthed.simulation.semester import SemesterCarryOverConfig

    original = PipelineConfig(n_semesters=2, seed=seed, output_dir=str(tmp_path / "direct"),
                              carry_over_config=SemesterCarryOverConfig(engagement_recovery=0.12))
    restored = PipelineConfig.from_dict(json.loads(json.dumps(original.to_dict())))
    restored = replace(restored, output_dir=str(tmp_path / "restored"))
    direct_report = SynthEdPipeline(config=original).run(n_students=100)
    restored_report = SynthEdPipeline(config=restored).run(n_students=100)
    for field in ("simulation_summary", "semester_summary", "validation"):
        assert restored_report[field] == direct_report[field]


class TestPipelineIntegration:
    def test_full_pipeline_run(self, tmp_path):
        pipeline = SynthEdPipeline(output_dir=str(tmp_path), seed=42)
        report = pipeline.run(n_students=20)
        assert "pipeline" in report
        assert "simulation_summary" in report
        assert "validation" in report
        assert report["simulation_summary"]["total_students"] == 20

    def test_pipeline_creates_output_files(self, tmp_path):
        pipeline = SynthEdPipeline(output_dir=str(tmp_path), seed=42)
        pipeline.run(n_students=20)
        expected_files = ["students.csv", "interactions.csv",
                          "outcomes.csv", "weekly_engagement.csv"]
        for fname in expected_files:
            assert (tmp_path / fname).exists(), f"{fname} not created"

    def test_pipeline_validation_has_results(self, tmp_path):
        pipeline = SynthEdPipeline(output_dir=str(tmp_path), seed=42)
        report = pipeline.run(n_students=20)
        validation = report["validation"]
        assert validation["summary"]["total_tests"] > 0

    @pytest.mark.parametrize("seed", [42, 7, 123])
    def test_pipeline_validation_includes_engagement_gpa_correlation(self, tmp_path, seed):
        """Regression (audit v1, Finding 1): outcome data must expose
        ``mean_engagement`` so the ``engagement_gpa_correlation`` validation
        test actually runs instead of being silently skipped (the pipeline
        previously emitted only ``final_engagement``). Checked across multiple
        seeds so a seed-specific fluke cannot mask a regression."""
        pipeline = SynthEdPipeline(output_dir=str(tmp_path), seed=seed)
        report = pipeline.run(n_students=50)
        test_names = {r["test"] for r in report["validation"]["results"]}
        assert "engagement_gpa_correlation" in test_names

    def test_pipeline_rejects_zero_students(self, tmp_path):
        pipeline = SynthEdPipeline(output_dir=str(tmp_path), seed=42)
        with pytest.raises(ValueError):
            pipeline.run(n_students=0)


class TestPipelineCalibration:
    """Tests for _apply_calibration and target_dropout_range (lines 71, 95-113)."""

    @pytest.mark.parametrize("n_semesters", [1, 2, 4])
    def test_legacy_targeting_averages_inside_range_on_heldout_seeds(self, n_semesters):
        """Retain the legacy curve regression on the original independent seeds."""
        rates = []
        for seed in (47, 48, 49):
            report = SynthEdPipeline(config=PipelineConfig(
                output_dir=None, seed=seed, n_semesters=n_semesters, model_enrollment=False,
                target_dropout_range=(0.30, 0.45),
            ), _calibration_mode=True).run(n_students=500)
            rates.append(report["simulation_summary"]["dropout_rate"])
            assert report["validation"]["summary"]["total_tests"] > 0
        assert 0.30 <= sum(rates) / len(rates) <= 0.45

    @pytest.mark.parametrize("n_semesters", [1, 2, 4])
    def test_default_targeting_reports_clamping_and_actual_coverage(self, n_semesters):
        rates = []
        for seed in (47, 48, 49):
            report = SynthEdPipeline(config=PipelineConfig(
                output_dir=None, seed=seed, n_semesters=n_semesters,
                target_dropout_range=(0.30, 0.45),
            ), _calibration_mode=True).run(n_students=500)
            rate = report["simulation_summary"]["dropout_rate"]
            targeting = report["dropout_targeting"]
            assert targeting["clamped"] is True
            assert targeting["confidence"] == "low"
            assert targeting["estimated_base_rate"] == (0.95 if n_semesters == 1 else 0.01)
            assert targeting["actual_dropout_rate"] == rate
            assert targeting["target_achieved"] == (0.30 <= rate <= 0.45)
            assert report["validation"]["summary"]["total_tests"] > 0
            rates.append(rate)
        mean = sum(rates) / len(rates)
        if n_semesters == 1:
            assert 0.30 <= mean <= 0.45
        else:
            assert mean > 0.45

    def test_custom_environment_marks_default_curve_as_transfer_estimate(self, tmp_path):
        """A different horizon in weeks must not be presented as a matched curve."""

        pipeline = SynthEdPipeline(config=PipelineConfig(
            output_dir=str(tmp_path), environment=ODLEnvironment(total_weeks=6),
            target_dropout_range=(0.30, 0.45),
        ))
        report = pipeline.run(n_students=20)
        assert report["dropout_targeting"]["reference_configuration_match"] is False
        assert report["dropout_targeting"]["confidence"] == "low"

    def test_different_cohort_size_is_reported_as_transfer_estimate(self, tmp_path):
        """Cohort size changes peer interactions as well as sampling variance."""
        report = SynthEdPipeline(config=PipelineConfig(
            output_dir=str(tmp_path), target_dropout_range=(0.30, 0.45),
        )).run(n_students=20)
        targeting = report["dropout_targeting"]
        assert targeting["reference_population_size"] == 500
        assert targeting["population_size_match"] is False
        assert targeting["confidence"] == "low"

    def test_validation_uses_whole_run_engagement_without_mutating_state(self):
        """Lifetime GPA is compared with the full observed engagement history."""
        from synthed.agents.persona import StudentPersona
        from synthed.simulation.social_network import SocialNetwork
        from synthed.simulation.state import SimulationState

        student = StudentPersona()
        state = SimulationState(student_id=student.id, weekly_engagement_history=[0.2, 0.1])
        histories = {student.id: [0.8, 0.7, 0.2, 0.1]}
        _, outcomes, weekly = SynthEdPipeline._prepare_validation_data(
            [student], {student.id: state}, SocialNetwork(), engagement_histories=histories,
        )
        assert outcomes[0]["mean_engagement"] == pytest.approx(0.45)
        assert weekly == histories
        assert state.weekly_engagement_history == [0.2, 0.1]

    def test_target_dropout_range_triggers_calibration(self, tmp_path):
        """Pipeline with target_dropout_range applies calibration (line 71)."""
        pipeline = SynthEdPipeline(
            output_dir=str(tmp_path),
            seed=42,
            target_dropout_range=(0.35, 0.55),
        )
        # Calibration should have updated persona_config
        assert pipeline._calibration_estimate is not None
        assert pipeline._calibration_estimate.confidence in ("high", "low")
        assert pipeline.persona_config.dropout_base_rate != 0.46  # changed from default

    def test_calibration_updates_reference_stats(self, tmp_path):
        """_apply_calibration updates reference_stats with target range (lines 95-113)."""
        pipeline = SynthEdPipeline(
            output_dir=str(tmp_path),
            seed=42,
            target_dropout_range=(0.35, 0.55),
        )
        # Midpoint of (0.35, 0.55) = 0.45
        assert abs(pipeline.reference.dropout_rate - 0.45) < 1e-10
        assert pipeline.reference.dropout_range == (0.35, 0.55)

    def test_calibration_report_includes_dropout_targeting(self, tmp_path):
        """Pipeline report includes dropout_targeting when calibrated (lines 185-186)."""
        pipeline = SynthEdPipeline(
            output_dir=str(tmp_path),
            seed=42,
            target_dropout_range=(0.35, 0.55),
        )
        report = pipeline.run(n_students=20)
        assert "dropout_targeting" in report
        dt = report["dropout_targeting"]
        assert dt["target_range"] == (0.35, 0.55)
        assert "estimated_base_rate" in dt
        assert "confidence" in dt

    @pytest.mark.parametrize("seed", [42, 7, 123])
    def test_targeting_report_records_actual_achievement(self, tmp_path, seed):
        """The report checks the observed outcome rather than promising a target."""
        pipeline = SynthEdPipeline(config=PipelineConfig(
            output_dir=str(tmp_path), seed=seed, n_semesters=4, model_enrollment=False,
            target_dropout_range=(0.01, 0.02),
        ))
        report = pipeline.run(n_students=30)
        dt = report["dropout_targeting"]
        actual = report["simulation_summary"]["dropout_rate"]
        assert dt["actual_dropout_rate"] == actual
        assert dt["target_achieved"] == (0.01 <= actual <= 0.02)
        assert dt["clamped"] is True
        assert len(dt["observed_dropout_range"]) == 2


class TestPipelineFromProfile:
    """Tests for SynthEdPipeline.from_profile classmethod (lines 133-142)."""

    def test_from_profile_valid(self, tmp_path):
        """from_profile with a valid profile creates a properly configured pipeline."""
        pipeline = SynthEdPipeline.from_profile(
            "default",
            output_dir=str(tmp_path),
        )
        assert pipeline._calibration_estimate is not None
        assert pipeline.target_dropout_range == (0.20, 0.45)
        # Run to ensure it works end-to-end
        report = pipeline.run(n_students=20)
        assert "simulation_summary" in report

    def test_from_profile_invalid(self):
        """from_profile with unknown profile name raises ValueError."""
        with pytest.raises(ValueError, match="Unknown profile"):
            SynthEdPipeline.from_profile("nonexistent_profile")


class TestPipelineMultiSemesterInterim:
    """Tests for multi-semester interim reports (line 224)."""

    @pytest.mark.parametrize("seed", [42, 7, 123])
    def test_semester_rates_use_survivor_denominators(self, tmp_path, seed):
        """Conditional rates describe entrants; cumulative rates use the cohort."""
        report = SynthEdPipeline(config=PipelineConfig(
            output_dir=str(tmp_path), seed=seed, n_semesters=4, model_enrollment=False,
        )).run(n_students=30)
        cumulative = 0
        for row in report["semester_summary"]:
            assert row["students_at_start"] == 30 - cumulative
            cumulative += row["dropouts"]
            expected = (row["dropouts"] / row["students_at_start"]
                        if row["students_at_start"] else None)
            assert row["conditional_dropout_rate"] == expected
            assert row["cumulative_dropout_rate"] == cumulative / 30
        assert cumulative / 30 == report["simulation_summary"]["dropout_rate"]

    def test_multi_semester_with_target_range_has_interim_reports(self, tmp_path):
        """Multi-semester pipeline with target_dropout_range includes interim_reports."""
        pipeline = SynthEdPipeline(
            output_dir=str(tmp_path),
            seed=42,
            n_semesters=2,
            target_dropout_range=(0.35, 0.85),
        )
        report = pipeline.run(n_students=20)
        assert "interim_reports" in report
        assert len(report["interim_reports"]) == 2
        for ir in report["interim_reports"]:
            assert "semester" in ir
            assert "dropout_rate" in ir and "ever_left_rate" in ir
            assert "target_range" in ir
            assert ir["final_range_position"] in ("below", "within", "above")
            assert "status" not in ir

    @pytest.mark.parametrize("seed", [42, 7, 123])
    @pytest.mark.parametrize("model_enrollment", [False, True])
    def test_interim_position_uses_the_final_target_at_each_observation(
        self, tmp_path, seed, model_enrollment,
    ):
        """The interim value is a position against the final range, not a forecast."""
        report = SynthEdPipeline(config=PipelineConfig(
            seed=seed, output_dir=str(tmp_path), n_semesters=2, model_enrollment=model_enrollment,
            target_dropout_range=(0.30, 0.45),
        )).run(n_students=200)
        interim = report["interim_reports"]
        key = "dropout_rate" if model_enrollment else "cumulative_dropout_rate"
        position = "above" if model_enrollment else "within"
        assert [ir["final_range_position"] for ir in interim] == ["below", position]
        assert interim[0][key] < 0.30
        if model_enrollment:
            assert interim[1][key] > 0.45
        else:
            assert 0.30 <= interim[1][key] <= 0.45
        assert interim[1][key] == report["simulation_summary"]["dropout_rate"]

    def test_multi_semester_without_target_range_no_interim(self, tmp_path):
        """Multi-semester pipeline without target_dropout_range has no interim_reports."""
        pipeline = SynthEdPipeline(
            output_dir=str(tmp_path),
            seed=42,
            n_semesters=2,
        )
        report = pipeline.run(n_students=20)
        # No target_dropout_range => no interim reports
        assert "interim_reports" not in report


class TestSmallNWarning:
    """Tests for small n_students warning (P8)."""

    def test_small_n_emits_warning(self, tmp_path, caplog):
        """Running with n_students < 100 must emit a warning via the pipeline logger."""
        pipeline = SynthEdPipeline(output_dir=str(tmp_path), seed=42)
        with caplog.at_level(logging.WARNING, logger="synthed.pipeline"):
            pipeline.run(n_students=30)
        warning_messages = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
        assert any("n_students=30" in msg and "small" in msg for msg in warning_messages)

    def test_no_warning_for_large_n(self, tmp_path, caplog):
        """Running with n_students >= 100 must NOT emit a small-n warning."""
        pipeline = SynthEdPipeline(output_dir=str(tmp_path), seed=42)
        with caplog.at_level(logging.WARNING, logger="synthed.pipeline"):
            pipeline.run(n_students=100)
        small_n_warnings = [
            r for r in caplog.records
            if "small" in r.getMessage() and "n_students" in r.getMessage()
        ]
        assert len(small_n_warnings) == 0


class TestPipelineConfigBridge:
    """Tests for the PipelineConfig deprecation bridge."""

    def test_new_style_config(self, tmp_path):
        """SynthEdPipeline(config=PipelineConfig()) works."""
        config = PipelineConfig(output_dir=str(tmp_path), seed=42)
        pipeline = SynthEdPipeline(config=config)
        assert pipeline.config.seed == 42

    def test_legacy_kwargs_emit_warning(self, tmp_path):
        """Legacy kwargs emit DeprecationWarning."""
        with warnings.catch_warnings(record=True) as w:
            warnings.simplefilter("always")
            SynthEdPipeline(output_dir=str(tmp_path), seed=42)
            dep_warns = [x for x in w if issubclass(x.category, DeprecationWarning)]
            assert len(dep_warns) >= 1
            assert "PipelineConfig" in str(dep_warns[0].message)

    def test_mixed_args_raises(self, tmp_path):
        """config= plus legacy kwargs raises TypeError."""
        config = PipelineConfig(output_dir=str(tmp_path))
        with pytest.raises(TypeError, match="Cannot pass both"):
            SynthEdPipeline(config=config, seed=42)

    def test_unknown_kwarg_raises(self):
        """Unknown legacy kwargs raise TypeError."""
        with pytest.raises(TypeError, match="Unknown keyword"):
            SynthEdPipeline(bad_param=1)

    def test_new_style_full_run(self, tmp_path):
        """Full pipeline run with PipelineConfig."""
        config = PipelineConfig(output_dir=str(tmp_path), seed=42)
        pipeline = SynthEdPipeline(config=config)
        report = pipeline.run(n_students=20)
        assert "simulation_summary" in report


class TestPropertyDelegation:
    """Verify @property delegates to self.config."""

    def test_persona_config_delegates(self, tmp_path):
        config = PipelineConfig(output_dir=str(tmp_path))
        pipeline = SynthEdPipeline(config=config)
        assert pipeline.persona_config is pipeline.config.persona_config

    def test_environment_delegates(self, tmp_path):
        config = PipelineConfig(output_dir=str(tmp_path))
        pipeline = SynthEdPipeline(config=config)
        assert pipeline.environment is pipeline.config.environment

    def test_reference_delegates(self, tmp_path):
        config = PipelineConfig(output_dir=str(tmp_path))
        pipeline = SynthEdPipeline(config=config)
        assert pipeline.reference is pipeline.config.reference_stats

    def test_seed_delegates(self, tmp_path):
        config = PipelineConfig(output_dir=str(tmp_path), seed=99)
        pipeline = SynthEdPipeline(config=config)
        assert pipeline.seed == 99

    def test_target_dropout_range_delegates(self, tmp_path):
        config = PipelineConfig(
            output_dir=str(tmp_path),
            target_dropout_range=(0.30, 0.50),
        )
        pipeline = SynthEdPipeline(config=config)
        assert pipeline.target_dropout_range == (0.30, 0.50)

    def test_engine_config_forwarded(self, tmp_path):
        """engine_config correctly forwarded to SimulationEngine."""
        from dataclasses import replace as dc_replace
        from synthed.simulation.engine_config import EngineConfig
        custom_cfg = dc_replace(EngineConfig(), _LOGIN_ENG_MULTIPLIER=9.9)
        config = PipelineConfig(
            output_dir=str(tmp_path),
            engine_config=custom_cfg,
        )
        pipeline = SynthEdPipeline(config=config)
        assert pipeline.engine.cfg._LOGIN_ENG_MULTIPLIER == 9.9
        assert pipeline.engine.cfg == custom_cfg

    def test_calibration_updates_config(self, tmp_path):
        """Post-calibration persona_config differs from default."""
        config = PipelineConfig(
            output_dir=str(tmp_path),
            target_dropout_range=(0.35, 0.55),
        )
        default_rate = PipelineConfig().persona_config.dropout_base_rate
        pipeline = SynthEdPipeline(config=config)
        assert pipeline.config.persona_config.dropout_base_rate != default_rate


class TestRunWithoutOutputDirectory:
    """``output_dir=None`` runs the whole pipeline and writes nothing."""

    @pytest.mark.parametrize("seed", [42, 7, 123])
    @pytest.mark.parametrize("n_semesters", [1, 2])
    def test_report_is_returned_and_no_file_is_written(self, tmp_path, monkeypatch, seed, n_semesters):
        monkeypatch.chdir(tmp_path)
        with_files = SynthEdPipeline(config=PipelineConfig(
            output_dir=str(tmp_path / "out"), seed=seed, n_semesters=n_semesters,
        )).run(n_students=30)
        before = sorted(path.relative_to(tmp_path) for path in tmp_path.rglob("*"))

        report = SynthEdPipeline(config=PipelineConfig(
            output_dir=None, seed=seed, n_semesters=n_semesters,
        )).run(n_students=30)

        assert sorted(path.relative_to(tmp_path) for path in tmp_path.rglob("*")) == before
        assert report["exported_files"] == {}
        assert "report_path" not in report
        for key in ("population_summary", "simulation_summary", "network_summary", "validation"):
            assert report[key] == with_files[key]
