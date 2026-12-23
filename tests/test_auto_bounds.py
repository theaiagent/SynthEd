"""Tests for auto_bounds parameter generation."""

from __future__ import annotations

import logging
import math
from itertools import product

import numpy as np
import pytest

from synthed.agents.persona import PersonaConfig
from synthed.analysis.auto_bounds import auto_bounds, _NON_TUNEABLE
from synthed.analysis.oulad_targets import OuladTargets
from synthed.analysis.parameter_constraints import (
    ORDERED_ENGINE_PAIRS,
    clip_to_ordered_pairs,
    validate_parameter_domain,
)
from synthed.analysis.sobol_sensitivity import (
    SOBOL_PARAMETER_SPACE,
    SobolAnalyzer,
    SobolParameter,
)
from synthed.analysis.trait_calibrator import TraitCalibrator
from synthed.simulation.engine_config import EngineConfig


class TestAutoGeneration:
    def test_returns_non_empty(self):
        params = auto_bounds()
        assert len(params) > 0

    def test_all_bounds_valid(self):
        for p in auto_bounds():
            assert p.lower < p.upper, f"{p.name}: {p.lower} >= {p.upper}"

    def test_unique_names(self):
        params = auto_bounds()
        names = [p.name for p in params]
        assert len(names) == len(set(names)), f"Duplicates: {[n for n in names if names.count(n) > 1]}"

    def test_known_prefixes(self):
        known = {"config", "engine", "tinto", "bean", "kember",
                 "baulke", "sdt", "rovai", "garrison", "gonzalez",
                 "moore", "epstein"}
        for p in auto_bounds():
            prefix = p.name.split(".")[0]
            assert prefix in known, f"Unknown prefix '{prefix}' in {p.name}"

    def test_no_non_float_config_fields(self):
        """Bool, str, dict, tuple fields are excluded."""
        for p in auto_bounds():
            if p.name.startswith("config."):
                attr = p.name.split(".")[1]
                val = getattr(PersonaConfig(), attr)
                assert isinstance(val, float), f"{p.name} is {type(val)}"

    def test_descriptions_not_empty(self):
        for p in auto_bounds():
            assert len(p.description) > 0


class TestMarginAndClipping:
    def test_employment_rate_clipped_to_1(self):
        """Even with large margin, employment_rate upper <= 1.0."""
        params = auto_bounds(margin=0.9)
        emp = next(p for p in params if p.name == "config.employment_rate")
        assert emp.upper <= 1.0

    def test_prior_gpa_clipped_to_4(self):
        params = auto_bounds(margin=0.9)
        gpa = next(p for p in params if p.name == "config.prior_gpa_mean")
        assert gpa.upper <= 4.0

    def test_withdrawal_rate_clipped(self):
        params = auto_bounds(margin=0.9)
        wr = next(p for p in params if p.name == "config.unavoidable_withdrawal_rate")
        assert wr.upper <= 0.05

    def test_wider_margin_produces_wider_bounds(self):
        narrow = auto_bounds(margin=0.2)
        wide = auto_bounds(margin=0.8)
        narrow_emp = next(p for p in narrow if p.name == "config.employment_rate")
        wide_emp = next(p for p in wide if p.name == "config.employment_rate")
        assert (wide_emp.upper - wide_emp.lower) >= (narrow_emp.upper - narrow_emp.lower)


ORDERED_PAIRS_IN_AUTO_BOUNDS = (
    ("engine._LOW_QUALITY_THRESHOLD", "engine._HIGH_QUALITY_THRESHOLD"),
    ("engine._INST_QUALITY_SCALE_LOW", "engine._INST_QUALITY_SCALE_HIGH"),
)


def _assert_engine_accepts_all_corners(low: SobolParameter, high: SobolParameter) -> None:
    """Build an EngineConfig for the four extreme combinations of two ranges."""
    for low_value, high_value in product((low.lower, low.upper), (high.lower, high.upper)):
        EngineConfig(**{
            low.name.removeprefix("engine."): low_value,
            high.name.removeprefix("engine."): high_value,
        })


class TestOrderedPairs:
    """Independently sampled values must always form a valid EngineConfig."""

    @pytest.mark.parametrize("margin", [0.1, 0.5, 0.9])
    def test_every_corner_is_accepted_by_the_engine(self, margin):
        params = {p.name: p for p in auto_bounds(margin=margin)}
        for low_name, high_name in ORDERED_PAIRS_IN_AUTO_BOUNDS:
            assert params[low_name].upper < params[high_name].lower
            _assert_engine_accepts_all_corners(params[low_name], params[high_name])

    def test_ranges_meet_at_the_midpoint_of_the_defaults(self):
        """Neither member may cross the midpoint, and no other bound moves."""
        params = {p.name: p for p in auto_bounds(margin=0.5)}
        defaults = EngineConfig()
        for low_name, high_name in ORDERED_PAIRS_IN_AUTO_BOUNDS:
            low_default = getattr(defaults, low_name.removeprefix("engine."))
            high_default = getattr(defaults, high_name.removeprefix("engine."))
            midpoint = (low_default + high_default) / 2
            low, high = params[low_name], params[high_name]
            assert low.upper == pytest.approx(min(low_default * 1.5, midpoint))
            assert high.lower == pytest.approx(max(high_default * 0.5, midpoint))
            assert low.lower == pytest.approx(low_default * 0.5)
            assert high.upper == pytest.approx(high_default * 1.5)

    @pytest.mark.parametrize(("excluded", "kept", "keeps_upper_member"), [
        ("engine._INST_QUALITY_SCALE_LOW", "engine._INST_QUALITY_SCALE_HIGH", True),
        ("engine._INST_QUALITY_SCALE_HIGH", "engine._INST_QUALITY_SCALE_LOW", False),
    ])
    def test_kept_member_respects_the_default_of_an_excluded_partner(
        self, excluded, kept, keeps_upper_member,
    ):
        """The limit is the partner's default itself, not the midpoint of the pair."""
        margin = 0.9
        params = {p.name: p for p in auto_bounds(margin=margin, exclude=frozenset({excluded}))}
        assert excluded not in params
        for value in (params[kept].lower, params[kept].upper):
            EngineConfig(**{kept.removeprefix("engine."): value})

        defaults = EngineConfig()
        fixed_default = getattr(defaults, excluded.removeprefix("engine."))
        kept_default = getattr(defaults, kept.removeprefix("engine."))
        if keeps_upper_member:
            assert kept_default * (1 - margin) < fixed_default, "margin must force a cut"
            assert params[kept].lower == math.nextafter(fixed_default, math.inf)
        else:
            assert kept_default * (1 + margin) > fixed_default, "margin must force a cut"
            assert params[kept].upper == math.nextafter(fixed_default, -math.inf)

    def test_narrowing_is_logged_with_old_and_new_range(self, caplog):
        with caplog.at_level(logging.WARNING):
            params = {p.name: p for p in auto_bounds()}
        messages = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
        narrowed = params["engine._INST_QUALITY_SCALE_LOW"]
        assert any(
            "engine._INST_QUALITY_SCALE_LOW" in m and "1.05" in m and str(narrowed.upper) in m
            for m in messages
        )

    def test_same_input_gives_the_same_bounds(self):
        assert auto_bounds() == auto_bounds()

    def test_narrow_margin_is_left_alone(self, caplog):
        """Ranges that cannot conflict are neither changed nor reported."""
        with caplog.at_level(logging.WARNING):
            params = {p.name: p for p in auto_bounds(margin=0.1)}
        assert params["engine._LOW_QUALITY_THRESHOLD"].upper == pytest.approx(0.33)
        assert params["engine._HIGH_QUALITY_THRESHOLD"].lower == pytest.approx(0.63)
        assert not any("THRESHOLD" in r.getMessage() for r in caplog.records)


class TestParameterConstraints:
    @pytest.mark.parametrize(("low_name", "high_name"), ORDERED_ENGINE_PAIRS)
    def test_clipped_overlap_gives_valid_corners(self, low_name, high_name):
        """Covers every pair, including the clip limits auto_bounds leaves out."""
        low, high = clip_to_ordered_pairs((
            SobolParameter(low_name, 0.001, 2.0, "test"),
            SobolParameter(high_name, 0.001, 2.0, "test"),
        ))
        assert low.lower == 0.001
        assert high.upper == 2.0
        assert high.lower == np.nextafter(low.upper, np.inf)
        _assert_engine_accepts_all_corners(low, high)
        validate_parameter_domain((low, high))

    def test_pairs_cover_every_order_the_engine_enforces(self):
        """Swapping the defaults of each listed pair is what EngineConfig rejects."""
        defaults = EngineConfig()
        for pair in ORDERED_ENGINE_PAIRS:
            low_attr, high_attr = (name.removeprefix("engine.") for name in pair)
            with pytest.raises(ValueError, match=f"{low_attr}.*must be <"):
                EngineConfig(**{
                    low_attr: getattr(defaults, high_attr), high_attr: getattr(defaults, low_attr),
                })

    def test_order_and_unrelated_parameters_are_kept(self):
        parameters = (
            SobolParameter("engine._HIGH_QUALITY_THRESHOLD", 0.35, 1.05, "test"),
            SobolParameter("config.employment_rate", 0.1, 0.9, "test"),
            SobolParameter("engine._LOW_QUALITY_THRESHOLD", 0.15, 0.45, "test"),
        )
        clipped = clip_to_ordered_pairs(parameters)
        assert [p.name for p in clipped] == [p.name for p in parameters]
        assert clipped[1:] == parameters[1:]

    def test_range_without_an_admissible_value_is_rejected(self):
        """A range entirely on the wrong side of its fixed partner cannot be narrowed."""
        parameters = (SobolParameter("engine._LOW_QUALITY_THRESHOLD", 0.8, 0.9, "test"),)
        with pytest.raises(ValueError, match="engine._LOW_QUALITY_THRESHOLD.*0.8.*0.9"):
            clip_to_ordered_pairs(parameters)

    def test_repeated_names_are_listed_once_and_shortened(self):
        """Many repeats give a readable message with the total."""
        names = [f"config.parameter_{i}" for i in range(12)]
        parameters = [SobolParameter(name, 0.1, 0.9, "test") for name in names * 3]
        with pytest.raises(ValueError, match="parameter names must be unique") as error:
            validate_parameter_domain(parameters)
        message = str(error.value)
        assert str(names[:10]) in message
        assert names[10] not in message
        assert "12 in total" in message

    @pytest.mark.parametrize("build_space", [lambda: SOBOL_PARAMETER_SPACE, auto_bounds])
    def test_generated_spaces_pass(self, build_space):
        """The spaces that the package itself provides are valid selections."""
        validate_parameter_domain(build_space())

    def test_ranges_that_touch_are_rejected(self):
        """The engine requires a strict order, so a shared end point is a conflict."""
        with pytest.raises(ValueError, match="must stay below"):
            validate_parameter_domain((
                SobolParameter("engine._LOW_QUALITY_THRESHOLD", 0.2, 0.5, "test"),
                SobolParameter("engine._HIGH_QUALITY_THRESHOLD", 0.5, 0.9, "test"),
            ))

    def test_default_space_is_unchanged_and_valid(self):
        validate_parameter_domain(SOBOL_PARAMETER_SPACE)
        assert clip_to_ordered_pairs(SOBOL_PARAMETER_SPACE) == SOBOL_PARAMETER_SPACE


class TestFiltering:
    def test_include_config_false(self):
        params = auto_bounds(include_config=False)
        assert not any(p.name.startswith("config.") for p in params)
        assert len(params) > 0  # still has engine/theory

    def test_include_engine_false(self):
        params = auto_bounds(include_engine=False)
        assert not any(p.name.startswith("engine.") for p in params)

    def test_include_theories_false(self):
        theory_prefixes = {"tinto", "bean", "kember", "baulke", "sdt",
                          "rovai", "garrison", "gonzalez", "moore", "epstein"}
        params = auto_bounds(include_theories=False)
        for p in params:
            prefix = p.name.split(".")[0]
            assert prefix not in theory_prefixes

    def test_exclude_specific(self):
        params = auto_bounds(exclude=frozenset({"config.dropout_base_rate"}))
        names = {p.name for p in params}
        assert "config.dropout_base_rate" not in names

    def test_non_tuneable_excluded(self):
        params = auto_bounds()
        for p in params:
            attr = p.name.split(".")[1]
            assert attr not in _NON_TUNEABLE, f"{p.name} should be excluded"


class TestCustomConfig:
    def test_custom_config_changes_bounds(self):
        """auto_bounds uses provided config's defaults as center."""
        default_params = auto_bounds()
        custom_params = auto_bounds(config=PersonaConfig(employment_rate=0.95))

        default_emp = next(p for p in default_params if p.name == "config.employment_rate")
        custom_emp = next(p for p in custom_params if p.name == "config.employment_rate")

        # Custom has higher center → different bounds
        assert custom_emp.lower > default_emp.lower
        # But upper is clipped to 1.0 for both (0.95 * 1.5 > 1.0)
        assert custom_emp.upper <= 1.0


class TestCompatibility:
    def test_works_with_sobol_analyzer(self):
        """auto_bounds output passes SobolAnalyzer init-time validation."""
        params = auto_bounds()
        analyzer = SobolAnalyzer(n_students=10, seed=42, parameters=params)
        assert len(analyzer.parameters) == len(params)

    def test_sobol_parameter_type(self):
        for p in auto_bounds():
            assert isinstance(p, SobolParameter)


class TestEdgeCases:
    def test_margin_zero_returns_empty(self):
        """margin=0 produces lower==upper for all params, so all are skipped."""
        params = auto_bounds(margin=0.0)
        assert len(params) == 0

    def test_margin_zero_selection_is_rejected_by_sobol_analyzer(self):
        """The empty result is reported, not replaced by the default space."""
        with pytest.raises(ValueError, match="parameters must not be empty"):
            SobolAnalyzer(n_students=10, parameters=auto_bounds(margin=0.0))

    def test_margin_zero_selection_is_rejected_by_trait_calibrator(self):
        """The empty result is reported, not replaced by the default space."""
        targets = OuladTargets(
            overall_dropout_rate=0.31, module_dropout_rates={},
            score_mean=75.8, score_std=18.8, score_median=80.0,
            gpa_mean=3.03, gpa_std=0.75,
            engagement_mean=19.7, engagement_std=11.8, engagement_median=17.0, engagement_cv=0.5990,
            disability_rate=0.097, gender_male_rate=0.55, n_students=32593,
        )
        with pytest.raises(ValueError, match="parameters must not be empty"):
            TraitCalibrator(targets, n_students=10, parameters=auto_bounds(margin=0.0))

    def test_single_source_only(self):
        """Only config, no engine/theories."""
        params = auto_bounds(include_engine=False, include_theories=False)
        assert len(params) > 0
        assert all(p.name.startswith("config.") for p in params)
