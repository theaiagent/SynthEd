"""Checks of parameter values, custom ranges and sample matrices before a simulation starts."""

from __future__ import annotations

from dataclasses import replace

import numpy as np
import pytest

from synthed.agents.persona import PersonaConfig
from synthed.analysis import _sim_runner, nsga2_calibrator, sobol_sensitivity
from synthed.analysis._sim_runner import MODULE_ALIASES, run_simulation_with_overrides
from synthed.analysis.auto_bounds import auto_bounds
from synthed.analysis.nsga2_calibrator import NSGAIICalibrationError, NSGAIICalibrator
from synthed.analysis.parameter_constraints import THEORY_CLASSES, validate_parameter_domain
from synthed.analysis.pareto_utils import ParetoSolution
from synthed.analysis.sobol_sensitivity import (
    SOBOL_PARAMETER_SPACE, SobolAnalyzer, SobolParameter, SobolRanking,
)
from synthed.analysis.trait_calibrator import TraitCalibrator
from synthed.simulation.engine import SimulationEngine
from synthed.simulation.engine_config import EngineConfig
from synthed.simulation.environment import ODLEnvironment

NAN, INF = float("nan"), float("inf")
_SEEDS = (42, 7, 123)

# One float constant of every theory module that a parameter name can reach.
_ONE_CONSTANT_PER_MODULE = (
    "tinto._ACADEMIC_EROSION", "bean._SHOCK_BASE_PROB", "kember._QUALITY_FACTOR",
    "baulke._NONFIT_ENG_THRESHOLD", "sdt._COMPETENCE_EROSION", "rovai._FLOOR_SCALE",
    "garrison._SOCIAL_DECAY", "gonzalez._RECOVERY_BASE", "moore._STRUCTURE_WEIGHT",
    "epstein._ENGAGEMENT_CLIP_HI",
)

# (lower member, upper member, lower default, upper default)
_CLIP_PAIRS = (
    ("tinto._ACADEMIC_CLIP_LO", "tinto._ACADEMIC_CLIP_HI", 0.01, 0.95),
    ("tinto._SOCIAL_CLIP_LO", "tinto._SOCIAL_CLIP_HI", 0.01, 0.80),
    ("kember._CLIP_LO", "kember._CLIP_HI", 0.05, 0.95),
    ("sdt._NEED_CLIP_LO", "sdt._NEED_CLIP_HI", 0.01, 0.99),
    ("garrison._PRESENCE_CLIP_LO", "garrison._PRESENCE_CLIP_HI", 0.01, 0.95),
    ("epstein._ENGAGEMENT_CLIP_LO", "epstein._ENGAGEMENT_CLIP_HI", 0.01, 0.99),
    ("epstein._ENGAGEMENT_CLIP_LO", "epstein._SOCIAL_CLIP_HI", 0.01, 0.80),
)
_SHOCK_PAIRS = (
    ("bean._SHOCK_MIN_DURATION", "bean._SHOCK_MAX_DURATION", 1, 3),
    ("bean._SHOCK_MIN_MAGNITUDE", "bean._SHOCK_MAX_MAGNITUDE", 0.3, 1.0),
)


def _run(overrides: dict, n_students: int = 10, seed: int = 42) -> dict:
    return run_simulation_with_overrides(overrides, n_students, seed, PersonaConfig())


@pytest.fixture
def no_simulation(monkeypatch):
    """Fail the test as soon as a pipeline is built."""
    def refuse(*args, **kwargs):
        raise AssertionError("a simulation was started")

    monkeypatch.setattr(_sim_runner, "SynthEdPipeline", refuse)


@pytest.mark.parametrize("name", ["engine.model_enrollment", "config.model_enrollment"])
def test_calibration_cannot_silently_skip_enrollment(name, no_simulation):
    with pytest.raises(ValueError, match="model_enrollment"):
        run_simulation_with_overrides({name: True}, 10, 42, PersonaConfig(), calibration_mode=True)


@pytest.mark.parametrize("seed", [42, 7, 123])
def test_calibration_uses_the_selected_enrollment_model(seed):
    from synthed.pipeline import SynthEdPipeline
    from synthed.pipeline_config import PipelineConfig

    for enabled in (True, False):
        overrides = {} if enabled else {"model_enrollment": False}
        observed = run_simulation_with_overrides(overrides, 50, seed, PersonaConfig(), calibration_mode=True)
        config = PipelineConfig(output_dir=None, seed=seed, model_enrollment=enabled)
        expected = SynthEdPipeline(config=config).run(n_students=50)
        assert observed["dropout_rate"] == expected["simulation_summary"]["dropout_rate"]


class TestTheoryValues:
    def test_every_module_is_covered(self):
        assert {name.split(".")[0] for name in _ONE_CONSTANT_PER_MODULE} == set(MODULE_ALIASES)

    @pytest.mark.parametrize("name", _ONE_CONSTANT_PER_MODULE)
    @pytest.mark.parametrize("value", [NAN, INF, -INF, "abc", None, True, np.True_, 1 + 0j])
    def test_value_that_is_not_a_finite_number_is_rejected(self, name, value, no_simulation):
        with pytest.raises(ValueError, match=name):
            _run({name: value})

    @pytest.mark.parametrize("name", ["garrison.update_presences", "tinto.on_individual_step"])
    def test_name_that_is_not_a_constant_is_rejected(self, name, no_simulation):
        with pytest.raises(ValueError, match=name):
            _run({name: 1.0})
        with pytest.raises(ValueError, match=name):
            validate_parameter_domain((SobolParameter(name, 0.0, 1.0, "test"),))

    @pytest.mark.parametrize("value", [1, 0.02, np.int64(1), np.float32(0.5)])
    def test_python_and_numpy_numbers_are_accepted(self, value):
        assert "dropout_rate" in _run({"garrison._SOCIAL_DECAY": value})

    @pytest.mark.parametrize("name", [
        "nobody._CONSTANT", "garrison._NO_SUCH_CONSTANT", "garrison.__class__",
    ])
    def test_names_that_were_skipped_are_still_skipped(self, name, caplog):
        assert _run({name: NAN}) == _run({})
        assert name.split(".")[0] in caplog.text

    def test_solution_and_front_are_checked(self, no_simulation):
        solution = ParetoSolution(
            params={"rovai._FLOOR_SCALE": NAN}, dropout_error=0.0, gpa_error=0.0,
            achieved_dropout=0.3, achieved_gpa=2.5, achieved_engagement=0.5,
        )
        with pytest.raises(ValueError, match="rovai._FLOOR_SCALE"):
            NSGAIICalibrator(n_students=10).validate_solution(solution, "default", n_students=10)


class TestEngineValues:
    @pytest.mark.parametrize("value", [NAN, INF, -0.05, "a"])
    def test_message_names_the_weight_and_the_value_that_were_set(self, value):
        with pytest.raises(ValueError, match="_ASSIGN_READING_WEIGHT") as raised:
            _run({"engine._ASSIGN_READING_WEIGHT": value})
        assert str(raised.value).endswith(f"got {value!r}")


class TestPairedLimits:
    @pytest.mark.parametrize("low,high,low_default,high_default", _CLIP_PAIRS)
    def test_reversed_or_equal_clip_limits_are_rejected(
        self, low, high, low_default, high_default, no_simulation,
    ):
        for overrides in (
            {low: high_default}, {high: low_default}, {low: high_default + 0.001},
            {low: 0.5, high: 0.4},
        ):
            with pytest.raises(ValueError) as raised:
                _run(overrides)
            assert low in str(raised.value) and high in str(raised.value)

    @pytest.mark.parametrize("low,high,low_default,high_default", _SHOCK_PAIRS)
    def test_shock_minimum_above_its_maximum_is_rejected(
        self, low, high, low_default, high_default, no_simulation,
    ):
        for overrides in ({low: high_default + 1}, {high: low_default - 1}):
            with pytest.raises(ValueError) as raised:
                _run(overrides)
            assert low in str(raised.value) and high in str(raised.value)

    @pytest.mark.parametrize("overrides", [
        {"garrison._PRESENCE_CLIP_LO": 0.94},
        {"kember._CLIP_LO": 0.96, "kember._CLIP_HI": 0.97},
        {"bean._SHOCK_MIN_DURATION": 3}, {"bean._SHOCK_MIN_DURATION": 3.5},
        {"bean._SHOCK_MIN_MAGNITUDE": 1.0},
    ])
    def test_ordered_and_equal_shock_limits_are_accepted(self, overrides):
        assert "dropout_rate" in _run(overrides)

    @pytest.mark.parametrize("ranges", [
        (("garrison._PRESENCE_CLIP_LO", 0.96, 0.99),),
        (("garrison._PRESENCE_CLIP_LO", 0.5, 0.95),),
        (("epstein._ENGAGEMENT_CLIP_LO", 0.01, 0.85),),
        (("tinto._SOCIAL_CLIP_LO", 0.1, 0.4), ("tinto._SOCIAL_CLIP_HI", 0.4, 0.9)),
        (("bean._SHOCK_MIN_MAGNITUDE", 0.2, 0.5), ("bean._SHOCK_MAX_MAGNITUDE", 0.4, 1.5)),
        (("bean._SHOCK_MIN_DURATION", 1.0, 4.0),),
        (("engine._EXAM_TAKE_HIGH_ENG_PROB", 0.5, 1.4),),
        (("engine._LOGIN_DURATION_STD", -1.0, 5.0),),
        (("engine._GPA_SCALE", 3.0, 5.0),),
        (("engine._MISSED_STREAK_CAP", 2.0, 5.0),),
        (("grading.grade_floor", 0.30, 0.55), ("grading.pass_threshold", 0.50, 0.72)),
        (("grading.grade_floor", 0.30, 0.64),),
        (("grading.pass_threshold", 0.45, 0.70),),
        (("grading.grade_floor", 0.30, 0.55), ("grading.pass_threshold", 0.60, 0.72),
         ("grading.distinction_threshold", 0.50, 0.85)),
    ])
    def test_custom_range_that_allows_a_rejected_combination_is_rejected(self, ranges):
        parameters = tuple(SobolParameter(*r, "test") for r in ranges)
        for build in (
            validate_parameter_domain, SobolAnalyzer, lambda p: TraitCalibrator(None, parameters=p),
        ):
            with pytest.raises(ValueError) as raised:
                build(parameters)
            assert all(p.name in str(raised.value) for p in parameters[:1])

    @pytest.mark.parametrize("ranges", [
        (("bean._SHOCK_MIN_DURATION", 1.0, 3.9),),
        (("bean._SHOCK_MIN_MAGNITUDE", 0.2, 0.5), ("bean._SHOCK_MAX_MAGNITUDE", 0.5, 1.5)),
        (("engine._LIVE_EMPLOYED_PENALTY", 0.0, 1.0),),
        (("engine._MISSED_IMPACT", -0.5, -0.1),),
    ])
    def test_custom_range_without_a_rejected_combination_is_accepted(self, ranges):
        validate_parameter_domain(tuple(SobolParameter(*r, "test") for r in ranges))

    def test_unknown_engine_field_is_not_reported_as_a_range_error(self, caplog):
        parameters = (SobolParameter("engine._REMOVED_CONSTANT", -0.2, -0.1, "test"),)
        TraitCalibrator(None, parameters=parameters)
        with pytest.raises(ValueError, match="Unknown EngineConfig field"):
            SobolAnalyzer(parameters)
        _run({"engine._REMOVED_CONSTANT": -0.1})
        assert "_REMOVED_CONSTANT" in caplog.text


class TestGeneratedRanges:
    @pytest.mark.parametrize("seed", _SEEDS)
    def test_default_design_never_puts_the_pass_mark_on_the_floor(self, seed):
        names = [p.name for p in SOBOL_PARAMETER_SPACE]
        lower = np.array([p.lower for p in SOBOL_PARAMETER_SPACE])
        upper = np.array([p.upper for p in SOBOL_PARAMETER_SPACE])
        points = lower + (upper - lower) * np.random.default_rng(seed).random((5000, len(names)))
        rows = dict(zip(names, points.T))
        lowest_mark = np.minimum(rows["grading.pass_threshold"], rows["grading.distinction_threshold"])
        assert np.all(lowest_mark > rows["grading.grade_floor"])

    def test_only_the_lower_pass_mark_differs_from_the_earlier_space(self):
        ranges = {p.name: (p.lower, p.upper) for p in SOBOL_PARAMETER_SPACE}
        assert ranges["grading.grade_floor"] == (0.30, 0.55)
        assert 0.55 < ranges["grading.pass_threshold"][0] < 0.56
        assert ranges["grading.pass_threshold"][1] == 0.72
        assert ranges["grading.distinction_threshold"] == (0.65, 0.85)

    @pytest.mark.parametrize("margin", [0.3, 0.5, 0.53, 0.54, 0.55, 0.9, 2.0])
    def test_generated_ranges_build_a_valid_configuration(self, margin):
        parameters = auto_bounds(margin=margin)
        validate_parameter_domain(parameters)
        for p in parameters:
            prefix, _, name = p.name.partition(".")
            if prefix == "engine" and name in (
                "_EXAM_TAKE_HIGH_ENG_PROB", "_LIVE_EMPLOYED_PENALTY", "_NETWORK_DECAY_RATE",
            ):
                for value in (p.lower, p.upper):
                    assert getattr(replace(EngineConfig(), **{name: value}), name) == value

    def test_probability_range_is_cut_at_one_and_reported(self, caplog):
        [chance] = [p for p in auto_bounds() if p.name == "engine._EXAM_TAKE_HIGH_ENG_PROB"]
        assert (chance.lower, chance.upper) == (0.475, 1.0)
        assert "engine._EXAM_TAKE_HIGH_ENG_PROB" in caplog.text

    def test_shock_ranges_are_narrowed_only_where_they_overlap(self, caplog):
        def shocks(margin):
            return {p.name.removeprefix("bean._SHOCK_"): (p.lower, p.upper)
                    for p in auto_bounds(margin=margin) if p.name.endswith("_MAGNITUDE")}

        assert shocks(0.5) == {"MIN_MAGNITUDE": (0.15, 0.45), "MAX_MAGNITUDE": (0.5, 1.5)}
        assert "_SHOCK_" not in caplog.text
        narrowed = shocks(0.55)
        assert "bean._SHOCK_MIN_MAGNITUDE" in caplog.text
        assert narrowed["MIN_MAGNITUDE"][1] <= narrowed["MAX_MAGNITUDE"][0]
        assert (narrowed["MIN_MAGNITUDE"][0], narrowed["MAX_MAGNITUDE"][1]) == (0.135, 1.55)


_TWO = (
    SobolParameter("config.employment_rate", 0.1, 0.9, "test"),
    SobolParameter("rovai._FLOOR_SCALE", 0.3, 0.7, "test"),
)


@pytest.fixture
def calls(monkeypatch):
    """Count simulations without running them."""
    started = []

    def simulate(overrides, *args, **kwargs):
        started.append(overrides)
        value = float(sum(overrides.values()))
        return {"dropout_rate": value, "mean_engagement": value, "mean_gpa": value}

    monkeypatch.setattr(sobol_sensitivity, "run_simulation_with_overrides", simulate)
    return started


class TestSampleMatrix:
    @pytest.mark.parametrize("matrix,given", [
        (np.full((64, 1), 0.5), r"\(64, 1\)"), (np.full((64, 3), 0.5), r"\(64, 3\)"),
        (np.full((65, 2), 0.5), r"\(65, 2\)"), (np.empty((0, 2)), r"\(0, 2\)"),
        (np.full(64, 0.5), r"\(64,\)"),
    ])
    def test_wrong_shape_is_rejected_before_a_simulation(self, matrix, given, calls):
        with pytest.raises(ValueError, match=given):
            SobolAnalyzer(parameters=_TWO).run(sample_matrix=matrix)
        assert calls == []

    @pytest.mark.parametrize("n_samples", [0, -8, 8.0, None, True])
    def test_sample_count_must_be_a_positive_integer(self, n_samples, calls):
        with pytest.raises(ValueError, match="n_samples"):
            SobolAnalyzer(parameters=_TWO).run(n_samples=n_samples)
        assert calls == []

    @pytest.mark.parametrize("column,name", [(0, "config.employment_rate"), (1, "rovai._FLOOR_SCALE")])
    @pytest.mark.parametrize("value", [NAN, INF])
    @pytest.mark.parametrize("n_workers", [1, 2])
    def test_non_finite_cell_is_rejected_before_a_simulation(
        self, value, n_workers, column, name, calls, monkeypatch,
    ):
        monkeypatch.setattr(
            "concurrent.futures.ProcessPoolExecutor",
            lambda *a, **k: pytest.fail("a worker pool was started"),
        )
        analyzer = SobolAnalyzer(parameters=_TWO, n_workers=n_workers)
        matrix = np.array(analyzer.generate_samples(2))
        matrix[5, column] = value

        with pytest.raises(ValueError, match=f"row 5.*{name}"):
            analyzer.run(sample_matrix=matrix)
        assert calls == []

    def test_reversed_pair_in_one_row_is_rejected_before_a_simulation(self, calls):
        parameters = (*_TWO[:1], SobolParameter("garrison._PRESENCE_CLIP_LO", 0.001, 0.05, "test"))
        analyzer = SobolAnalyzer(parameters=parameters)
        matrix = np.array(analyzer.generate_samples(2))
        matrix[3, 1] = 0.99

        with pytest.raises(ValueError, match="row 3.*garrison._PRESENCE_CLIP_LO"):
            analyzer.run(sample_matrix=matrix)
        assert calls == []

    def test_matching_matrix_is_simulated_as_supplied(self, calls):
        analyzer = SobolAnalyzer(parameters=_TWO)
        matrix = analyzer.generate_samples(8)
        assert [r.n_simulations for r in analyzer.run(sample_matrix=matrix)] == [3 * len(matrix)] * 3
        assert [list(overrides.values()) for overrides in calls] == matrix.tolist() * 3


def test_nsga2_refuses_an_empty_selection(monkeypatch):
    calls = []
    monkeypatch.setattr(
        nsga2_calibrator, "run_simulation_with_overrides", lambda **k: calls.append(k),
    )
    unknown = [SobolRanking(parameter="tinto._NOT_IN_THE_SPACE", s1=0.1, st=0.2, interaction=0.1, rank=1)]

    with pytest.raises(NSGAIICalibrationError, match="no parameter"):
        NSGAIICalibrator(n_students=10).run("default", pop_size=2, n_trials=4, sobol_rankings=unknown)
    assert calls == []


def test_defaults_of_the_pairs_match_the_modules():
    engine = SimulationEngine(ODLEnvironment(), seed=0)
    for low, high, low_default, high_default in (*_CLIP_PAIRS, *_SHOCK_PAIRS):
        for name, default in ((low, low_default), (high, high_default)):
            alias, _, attr = name.partition(".")
            assert getattr(getattr(engine, MODULE_ALIASES[alias]), attr) == default


def test_alias_reaches_the_same_module_in_the_check_and_in_the_engine():
    engine = SimulationEngine(ODLEnvironment(), seed=0)
    assert {alias: type(getattr(engine, attr)) for alias, attr in MODULE_ALIASES.items()} == THEORY_CLASSES
