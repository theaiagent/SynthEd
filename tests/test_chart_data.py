"""What the report and dashboard charts are drawn from, and the statuses they count."""

from __future__ import annotations

import json
import math
from dataclasses import replace

import numpy as np
import pytest

from synthed.agents.backstory_templates import _REGIONAL_CONTEXTS, _TEMPLATES, build_enrichment_prompt
from synthed.agents.factory import StudentFactory
from synthed.agents.persona import PersonaConfig, StudentPersona
from synthed.pipeline import SynthEdPipeline
from synthed.pipeline_config import PipelineConfig
from synthed.validation import ReferenceStatistics, SyntheticDataValidator
from synthed.validation.report_contract import LEVEL_NAMES

SEEDS = (42, 7, 123)


def _backstory_prompt(persona: StudentPersona) -> str:
    """The user message the backstory enrichment sends for a persona."""
    messages = build_enrichment_prompt(persona, _TEMPLATES[0], None, _REGIONAL_CONTEXTS[0])
    return messages[-1]["content"]


def _run(seed: int, n_semesters: int = 1, n_students: int = 200):
    """Run the default pipeline in memory and keep the report and the final states."""
    pipeline = SynthEdPipeline(config=PipelineConfig(
        # These fixtures check the legacy weekly chart. The enrollment timeline
        # is tested against every row of the exported history in test_enrollment_dashboard.
        output_dir=None, seed=seed, n_semesters=n_semesters, model_enrollment=False,
    ))
    captured = {}
    original = pipeline.engine.summary_statistics

    def capture(states):
        captured["states"] = states
        return original(states)

    pipeline.engine.summary_statistics = capture
    report = pipeline.run(n_students=n_students)
    return json.loads(json.dumps(report, allow_nan=False)), captured["states"]


@pytest.fixture(scope="module", params=SEEDS)
def one_semester(request):
    return _run(request.param)


@pytest.fixture(scope="module", params=SEEDS)
def two_semesters(request):
    return _run(request.param, n_semesters=2)


# ── Employment and family status (floor value counts) ──


def _validated_employment(students) -> dict:
    rows = SyntheticDataValidator(ReferenceStatistics(employment_rate=1.0))._validate_demographics(
        [p.to_dict() for p in students]
    )
    return next(vars(r) for r in rows if r.test_name == "employment_rate")


@pytest.mark.parametrize("seed", SEEDS)
def test_fully_employed_cohort_validates_as_fully_employed(seed):
    """Every student of a cohort generated with employment_rate=1.0 counts as employed."""
    students = StudentFactory(PersonaConfig(employment_rate=1.0), seed=seed).generate_population(n=1000)
    assert min(p.employment_intensity for p in students) == 0.05  # the floor value occurs
    row = _validated_employment(students)
    assert row["synthetic_value"] == 1.0
    assert row["passed"] is True


@pytest.mark.parametrize("intensity,employed", [(0.0, False), (0.05, True), (0.050001, True), (0.5, True)])
def test_employment_status_boundaries_agree_everywhere(intensity, employed):
    """Validator, summary and prompts read one status at 0, at the floor and above it."""
    persona = replace(StudentPersona(), employment_intensity=intensity)
    row = _validated_employment([persona] * 20)
    assert row["synthetic_value"] == (1.0 if employed else 0.0)
    summary = StudentFactory(seed=1).population_summary([persona] * 4)
    assert summary["employed_count"] == (4 if employed else 0)
    assert ("unemployed" not in persona.to_prompt_description()) is employed
    assert ("unemployed" not in _backstory_prompt(persona)) is employed


@pytest.mark.parametrize("level,has_family", [(0.0, False), (0.05, True), (0.3, True)])
def test_family_status_counts_the_floor_value(level, has_family):
    persona = replace(StudentPersona(), family_responsibility_level=level)
    assert ("no dependents" not in _backstory_prompt(persona)) is has_family


def test_backstory_relevance_counts_family_at_the_floor():
    """A text about the family of a student at the floor level is relevant."""
    student = replace(
        StudentPersona(), family_responsibility_level=0.05, motivation_type="other",
    ).to_dict()
    student["backstory"] = "She cares for her family every evening."
    rows = SyntheticDataValidator()._validate_backstories([student])
    relevance = next(r for r in rows if r.test_name == "backstory_attribute_relevance")
    assert relevance.synthetic_value == 1.0


# ── Population summary ──


def test_summary_counts_employed_students_not_mean_intensity():
    """Two cohorts with the same mean intensity have different headcounts."""
    factory = StudentFactory(seed=1)
    half_time = [replace(StudentPersona(), employment_intensity=0.5) for _ in range(4)]
    half_cohort = [replace(StudentPersona(), employment_intensity=v) for v in (1.0, 1.0, 0.0, 0.0)]
    first, second = factory.population_summary(half_time), factory.population_summary(half_cohort)
    assert first["employment_intensity_mean"] == second["employment_intensity_mean"] == 0.5
    assert (first["employed_count"], first["employment_rate"]) == (4, 1.0)
    assert (second["employed_count"], second["employment_rate"]) == (2, 0.5)
    assert first["employment_status_threshold"] == 0.05


@pytest.mark.parametrize("seed", SEEDS)
def test_summary_age_histogram_holds_every_age(seed):
    from synthed.utils.histogram import histogram_midpoints

    factory = StudentFactory(seed=seed)
    students = factory.generate_population(n=300)
    ages = histogram_midpoints(factory.population_summary(students)["age_histogram"])
    assert sorted(ages) == sorted(float(p.age) for p in students)


# ── Histogram helpers ──


def test_histogram_counts_every_value_once():
    from synthed.utils.histogram import histogram_midpoints, value_histogram

    values = [0.0, 0.1, 0.3, 0.3, 0.999, 1.0]
    histogram = value_histogram(values, 0.1, upper=1.0)
    assert histogram == {"bin_width": 0.1, "start": 0.0, "counts": [1, 1, 0, 2, 0, 0, 0, 0, 0, 2]}
    midpoints = histogram_midpoints(histogram)
    assert len(midpoints) == len(values)
    assert all(abs(m - v) <= 0.05 + 1e-9 for m, v in zip(midpoints, sorted(values)))


def test_histogram_counts_values_beyond_the_scale_where_they_lie():
    """A value outside the scale is neither dropped nor moved onto it."""
    from synthed.utils.histogram import histogram_midpoints, value_histogram

    histogram = value_histogram([-0.15, 0.95, 1.0, 1.25], 0.1, upper=1.0)
    assert histogram_midpoints(histogram) == [-0.15, 0.95, 0.95, 1.25]


def test_histogram_accepts_numpy_numbers_and_refuses_a_huge_total():
    from synthed.utils.histogram import MAX_HISTOGRAM_TOTAL, histogram_midpoints

    histogram = {"bin_width": np.float64(0.5), "start": np.float32(1.0), "counts": [np.int64(2)]}
    assert histogram_midpoints(histogram) == [1.25, 1.25]
    with pytest.raises(ValueError, match="more than"):
        histogram_midpoints({"bin_width": 0.01, "start": 0.0, "counts": [MAX_HISTOGRAM_TOTAL + 1]})


def test_histogram_of_nothing_is_empty():
    from synthed.utils.histogram import histogram_midpoints, value_histogram

    histogram = value_histogram([], 0.01, upper=4.0)
    assert histogram["counts"] == []
    assert histogram_midpoints(histogram) == []


@pytest.mark.parametrize("values,width,upper", [
    ([0.5], 0.0, 1.0), ([0.5], math.inf, 1.0), ([math.nan], 0.1, 1.0), ([math.inf], 0.1, 1.0),
])
def test_histogram_rejects_what_it_cannot_count(values, width, upper):
    from synthed.utils.histogram import value_histogram

    with pytest.raises(ValueError):
        value_histogram(values, width, upper=upper)


@pytest.mark.parametrize("histogram", [
    {}, {"bin_width": 0.1, "start": 0.0}, {"bin_width": 0, "start": 0.0, "counts": [1]},
    {"bin_width": 0.1, "start": 0.0, "counts": [-1]}, {"bin_width": 0.1, "start": 0.0, "counts": [1.5]},
    {"bin_width": 0.1, "start": math.nan, "counts": [1]}, {"bin_width": 0.1, "start": 0.0, "counts": "12"},
    {"bin_width": 0.1, "start": 0.0, "counts": [True]}, None,
])
def test_malformed_histogram_is_an_error(histogram):
    from synthed.utils.histogram import histogram_midpoints

    with pytest.raises(ValueError):
        histogram_midpoints(histogram)


# ── Simulation summary and report configuration ──


def test_summary_records_the_spread_and_counts_of_the_run(one_semester):
    """The summary's GPA and engagement figures and histograms match the states."""
    from synthed.utils.histogram import histogram_midpoints

    report, states = one_semester
    sim = report["simulation_summary"]
    gpas = [s.cumulative_gpa for s in states.values() if s.gpa_count > 0]
    engagements = [s.weekly_engagement_history[-1] for s in states.values()
                   if not s.has_dropped_out and s.weekly_engagement_history]
    assert sim["students_with_gpa"] == len(gpas) < sim["total_students"]
    assert sim["std_final_gpa"] == pytest.approx(float(np.std(gpas)))
    assert sim["median_final_engagement"] == pytest.approx(float(np.median(engagements)))
    binned_gpas = histogram_midpoints(sim["final_gpa_histogram"])
    binned_engagements = histogram_midpoints(sim["final_engagement_histogram"])
    assert len(binned_gpas) == len(gpas)
    assert len(binned_engagements) == len(engagements)
    assert max(abs(a - b) for a, b in zip(sorted(binned_gpas), sorted(gpas))) <= 0.005 + 1e-9
    assert max(abs(a - b) for a, b in zip(sorted(binned_engagements), sorted(engagements))) <= 0.0025 + 1e-9


def test_summary_lists_the_dropouts_of_every_week(two_semesters):
    report, states = two_semesters
    weekly = report["simulation_summary"]["dropouts_by_week"]
    expected = [0] * len(weekly)
    for state in states.values():
        if state.dropout_week:
            expected[state.dropout_week - 1] += 1
    assert weekly == expected
    assert sum(weekly) == report["simulation_summary"]["dropout_count"]
    assert sum(weekly[14:]) > 0  # some students leave in the second semester


@pytest.mark.parametrize("n_semesters", [1, 2])
def test_report_configuration_records_the_number_of_semesters(n_semesters, one_semester, two_semesters):
    report, _ = one_semester if n_semesters == 1 else two_semesters
    assert report["config"]["n_semesters"] == n_semesters
    assert report["config"]["semester_weeks"] == 14


# ── Chart values ──


def test_dropout_chart_values_cover_the_whole_run(two_semesters):
    """No dropout lies outside the weeks drawn, and none is moved to another week."""
    from synthed.report import chart_data

    report, _ = two_semesters
    data = chart_data.weekly_dropouts(report)
    recorded = report["simulation_summary"]["dropouts_by_week"]
    assert not data.approximate
    assert len(data.values) == chart_data.run_weeks(report) == 28
    assert data.values[:len(recorded)] == recorded
    assert sum(data.values) == report["simulation_summary"]["dropout_count"]


def test_gpa_chart_values_have_the_spread_of_the_run(one_semester):
    from synthed.report import chart_data

    report, states = one_semester
    gpas = [s.cumulative_gpa for s in states.values() if s.gpa_count > 0]
    data = chart_data.final_gpas(report)
    assert not data.approximate
    assert len(data.values) == len(gpas)
    assert float(np.std(data.values)) == pytest.approx(float(np.std(gpas)), abs=0.005)
    assert float(np.mean(data.values)) == pytest.approx(float(np.mean(gpas)), abs=0.005)
    assert min(gpas) - 0.01 <= min(data.values) and max(data.values) <= max(gpas) + 0.01


def test_engagement_chart_values_keep_the_skew_of_the_run(one_semester):
    from scipy import stats

    from synthed.report import chart_data

    report, states = one_semester
    engagements = [s.weekly_engagement_history[-1] for s in states.values()
                   if not s.has_dropped_out and s.weekly_engagement_history]
    data = chart_data.final_engagements(report)
    assert not data.approximate
    assert stats.skew(data.values) == pytest.approx(stats.skew(engagements), abs=0.05)
    assert data.mean == report["simulation_summary"]["mean_final_engagement"]
    assert data.median == report["simulation_summary"]["median_final_engagement"]


def _summary_only_report(**sim) -> dict:
    """A report of the kind written before counts were recorded."""
    return {
        "config": {"n_students": 100, "seed": 1, "semester_weeks": 14},
        "population_summary": {"total_students": 100, "age_mean": 30.5, "age_std": 8.2,
                               "employment_intensity_mean": 0.4},
        "simulation_summary": {
            "total_students": 100, "dropout_count": 28, "mean_dropout_week": 8.5,
            "std_dropout_week": 3.2, "mean_final_engagement": 0.3, "std_final_engagement": 0.1,
            "mean_final_gpa": 2.8, "retained_students": 72, **sim,
        },
    }


def test_report_without_counts_gives_marked_approximations():
    from synthed.report import chart_data

    report = _summary_only_report()
    dropouts = chart_data.weekly_dropouts(report)
    assert dropouts.approximate and len(dropouts.values) == 14 and sum(dropouts.values) == 28
    engagements = chart_data.final_engagements(report)
    assert engagements.approximate and len(engagements.values) == 72
    ages = chart_data.ages(report["population_summary"])
    assert ages.approximate and len(ages.values) == 100


def test_report_without_gpa_values_draws_no_gpa_chart():
    """No spread is assumed for a report that records only the mean GPA."""
    from synthed.report import chart_data

    data = chart_data.final_gpas(_summary_only_report())
    assert (data.values, data.reason) == ([], chart_data.NOT_RECORDED)


def test_dropout_mean_beyond_the_weeks_is_not_drawn():
    """A mean week outside the report's weeks is not squeezed into them."""
    from synthed.report import chart_data

    assert chart_data.approximate_weekly_dropouts(100, 40.0, 3.0, 14) == [0] * 14
    report = _summary_only_report(dropout_count=100, mean_dropout_week=40.0, std_dropout_week=3.0)
    data = chart_data.weekly_dropouts(report)
    assert (data.values, data.reason) == ([], chart_data.NOT_RECORDED)


def test_run_without_observations_has_no_chart_values():
    from synthed.report import chart_data

    report = _summary_only_report(
        total_students=0, dropout_count=0, dropouts_by_week=[], retained_students=0,
        final_engagement_histogram={"bin_width": 0.005, "start": 0.0, "counts": []},
        final_gpa_histogram={"bin_width": 0.01, "start": 0.0, "counts": []},
    )
    for data in (chart_data.weekly_dropouts(report), chart_data.final_engagements(report),
                 chart_data.final_gpas(report)):
        assert (data.values, data.reason) == ([], chart_data.NO_DATA)


def test_run_without_dropouts_is_drawn_as_zero_in_every_week():
    """No dropout in a run with students is an observation, not missing data."""
    pytest.importorskip("plotly")
    from synthed.dashboard.charts import dropout_timeline
    from synthed.report import chart_data

    report = _summary_only_report(dropout_count=0, dropouts_by_week=[])
    report["config"]["n_semesters"] = 2
    data = chart_data.weekly_dropouts(report)
    assert (data.values, data.reason, data.approximate) == ([0] * 28, "", False)
    line = dropout_timeline(data.values, 100).data[0]
    assert (list(line.x), list(line.y)) == (list(range(1, 29)), [0] * 28)


def test_employed_count_is_a_python_integer():
    """The count stays a JSON number for personas with numpy-typed intensities."""
    summary = StudentFactory(seed=1).population_summary(
        [StudentPersona(employment_intensity=np.float64(x)) for x in (0.0, 0.05, 0.6)]
    )
    assert type(summary["employed_count"]) is int
    assert json.loads(json.dumps(summary["employed_count"])) == 2


def test_dropouts_without_a_week_are_not_drawn_as_fewer_dropouts():
    from synthed.report import chart_data

    data = chart_data.weekly_dropouts(_summary_only_report(dropout_count=5, dropouts_by_week=[0, 1]))
    assert (data.values, data.reason) == ([], chart_data.NOT_RECORDED)


@pytest.mark.parametrize("report", [
    {"config": {"semester_weeks": 10**10}, "simulation_summary": {"dropout_count": 1, "dropouts_by_week": [1]}},
    {"config": {"semester_weeks": 10**10},
     "simulation_summary": {"dropout_count": 1, "mean_dropout_week": 5.0, "std_dropout_week": 2.0}},
])
def test_run_too_long_to_chart_is_an_error(report):
    from synthed.report import chart_data

    with pytest.raises(ValueError, match="weeks cannot be charted"):
        chart_data.weekly_dropouts(report)


def test_sample_too_large_to_approximate_is_an_error():
    from synthed.report import chart_data

    with pytest.raises(ValueError, match="students cannot be charted"):
        chart_data.final_engagements(_summary_only_report(retained_students=10**12))
    with pytest.raises(ValueError, match="students cannot be charted"):
        chart_data.ages({"total_students": 10**12, "age_mean": 30.0, "age_std": 8.0})


def test_malformed_weekly_dropouts_are_an_error():
    from synthed.report import chart_data

    with pytest.raises(ValueError):
        chart_data.weekly_dropouts(_summary_only_report(dropouts_by_week=[1, -2]))


def test_summary_of_a_state_beyond_the_scale_is_still_returned():
    """An engagement above 1 is counted where it lies and does not stop the summary."""
    from synthed.simulation.state import SimulationState
    from synthed.simulation.statistics import summary_statistics
    from synthed.utils.histogram import histogram_midpoints

    state = SimulationState(student_id="s1")
    state.weekly_engagement_history = [1.2]
    summary = summary_statistics({"s1": state})
    assert histogram_midpoints(summary["final_engagement_histogram"]) == [1.2025]


@pytest.mark.parametrize("report,expected", [
    ({"config": {"n_semesters": 4}}, 4),
    ({"config": {}, "semester_summary": [{}, {}]}, 2),
    ({"config": {"semester_weeks": 28}}, None),
    ({}, None),
])
def test_semester_count_is_read_and_never_derived_from_weeks(report, expected):
    from synthed.report import chart_data

    assert chart_data.semester_count(report) == expected


# ── Radar categories ──


def test_every_default_check_has_its_documented_level(one_semester):
    """The explicit table agrees with the level the validator records for each check."""
    from synthed.validation.report_contract import CHECK_LEVELS, check_level

    report, _ = one_semester
    rows = report["validation"]["results"]
    assert len(rows) == 24
    for row in rows:
        assert CHECK_LEVELS[row["test"]] == row["level"]
        legacy = {k: v for k, v in row.items() if k != "level"}
        assert check_level(legacy) == row["level"]
    assert set(CHECK_LEVELS.values()) == set(LEVEL_NAMES)


def test_radar_shares_follow_the_levels():
    from synthed.validation.report_contract import level_pass_shares

    rows = [
        {"test": "age_distribution", "passed": True},
        {"test": "gpa_distribution", "passed": False},
        {"test": "bandura_self_efficacy_engagement", "passed": True},
        {"test": "engagement_gpa_correlation", "passed": True},
        {"test": "dropout_early_attrition", "passed": False},
        {"test": "k_anonymity", "passed": True},
        {"test": "backstory_non_empty_rate", "passed": False, "status": "not_assessed"},
        {"test": "a_check_of_another_tool", "passed": True},
        {"test": "renamed_check", "level": 3, "passed": True},
    ]
    assert level_pass_shares(rows) == {1: 0.5, 2: 1.0, 3: 0.5, 4: 1.0, None: 1.0}
