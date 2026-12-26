"""Age-eligible education histories, marginal shares and conditional study gaps."""

import math

import numpy as np
import pytest
from scipy.special import betaincc

from synthed.agents.education import InfeasibleEducationError, education_plan
from synthed.agents.factory import StudentFactory
from synthed.agents.persona import PersonaConfig


_MINIMUM_AGE = {"high_school": 17, "associate": 19, "bachelor": 21}


@pytest.mark.parametrize("seed", [42, 7, 123])
def test_generated_students_have_age_eligible_education_and_gap(seed):
    students = StudentFactory(seed=seed).generate_population(1000)
    impossible = [
        s.display_id for s in students
        if not 0 <= s.years_since_last_education <= s.age - _MINIMUM_AGE[s.prior_education_level]
    ]
    assert len(impossible) == 0, impossible[:5]


def test_fixed_age_can_force_an_immediate_transition_to_further_study():
    config = PersonaConfig(age_range=(21, 21), prior_education_distribution={"bachelor": 1.0})
    students = StudentFactory(config=config, seed=42).generate_population(20)
    assert {(s.age, s.prior_education_level, s.years_since_last_education) for s in students} == {
        (21, "bachelor", 0),
    }


@pytest.mark.parametrize("age_range, shares", [
    ((18, 21), {"high_school": 0.8, "bachelor": 0.2}),
    ((18, 19), {"associate": 1.0}),
    ((18, 20), {"high_school": 0.8, "associate": 0.2}),
    ((19, 23), {"associate": 0.8, "bachelor": 0.2}),
    ((18, 18), {"high_school": 0.9, "associate": 0.1}),
    ((18, 55), {"high_school": 0.0, "associate": 0.5, "bachelor": 0.5}),
])
def test_impossible_age_range_or_shares_rejected_before_sampling(age_range, shares):
    factory = StudentFactory(seed=42)
    before = factory.rng.bit_generator.state
    factory.config.age_range = age_range
    factory.config.prior_education_distribution = shares
    with pytest.raises(ValueError, match="age_range.*prior_education_distribution|prior_education_distribution.*age_range"):
        factory.generate_population(1)
    assert factory.rng.bit_generator.state == before


def test_default_education_shares_at_age_18_and_documented_remedies():
    for upper in range(18, 26):
        factory = StudentFactory(PersonaConfig(age_range=(18, upper)))
        with pytest.raises(InfeasibleEducationError) as error:
            factory.generate_population(1)
        assert "Adjust prior_education_distribution" in str(error.value)
        assert "excess bachelor share to high_school" in str(error.value)
        assert "sum to 1" in str(error.value)

    for config in (
        PersonaConfig(age_range=(18, 26)),
        PersonaConfig(age_range=(19, 25)),
        PersonaConfig(
            age_range=(18, 25),
            prior_education_distribution={"high_school": 0.55, "associate": 0.30, "bachelor": 0.15},
        ),
    ):
        assert len(StudentFactory(config).generate_population(1)) == 1


def test_an_impossible_nonzero_share_is_detected_even_when_its_complement_rounds_to_one():
    with pytest.raises(ValueError, match="prior_education_distribution"):
        education_plan((18, 19), {"high_school": 1.0, "associate": 1e-20})


@pytest.mark.parametrize("age_range, level", [((18, 23), "associate"), ((19, 29), "bachelor")])
def test_one_float_above_the_decimal_capacity_is_infeasible(age_range, level):
    with pytest.raises(ValueError, match="infeasible"):
        education_plan(age_range, {"high_school": 0.34464, level: math.nextafter(0.65536, 1)})


def _ipf_table(age_range, shares):
    """Balance a full age-by-degree table without collapsing ages into bands."""
    lo, hi = age_range
    ages = np.arange(lo, hi)
    # Compute the age masses independently using the regularized incomplete beta.
    x = np.linspace(0, 1, len(ages) + 1)
    age_shares = -np.diff(betaincc(2, 5, x))
    level_shares = np.array([shares.get(level, 0.0) for level in _MINIMUM_AGE])
    table = np.outer(age_shares, level_shares)
    table[ages[:, None] < list(_MINIMUM_AGE.values())] = 0
    for _ in range(10_000):
        table *= (age_shares / table.sum(axis=1))[:, None]
        active = level_shares > 0
        table[:, active] *= level_shares[active] / table[:, active].sum(axis=0)
        if np.max(abs(table.sum(axis=1) / age_shares - 1)) < 1e-13:
            break
    else:
        pytest.fail("IPF did not converge")
    return ages, table / age_shares[:, None]


@pytest.mark.parametrize("age_range, shares", [
    ((18, 55), {"high_school": 0.50, "associate": 0.30, "bachelor": 0.20}),
    ((18, 25), {"high_school": 0.60, "associate": 0.25, "bachelor": 0.15}),
    ((19, 35), {"bachelor": 0.30, "associate": 0.70}),
    ((18, 60), {"bachelor": 0.0, "associate": 0.65, "high_school": 0.35}),
])
def test_closed_form_matches_independent_ipf(age_range, shares):
    ages, expected = _ipf_table(age_range, shares)
    plan = education_plan(age_range, shares)
    for age, row in zip(ages, expected, strict=True):
        actual = dict(zip(plan.levels, plan.probabilities(age), strict=True))
        np.testing.assert_allclose([actual.get(level, 0) for level in _MINIMUM_AGE], row, atol=1e-12, rtol=0)


@pytest.mark.parametrize("age_range, shares, age, expected", [
    ((18, 18), {"high_school": 1.0}, 18, "high_school"),
    ((19, 19), {"associate": 1.0}, 19, "associate"),
    ((21, 21), {"bachelor": 1.0}, 21, "bachelor"),
    # At a half-width cut the Beta(2,5) survival probability is exactly 7/64.
    ((18, 20), {"high_school": 57/64, "associate": 7/64}, 19, "associate"),
    ((19, 23), {"associate": 57/64, "bachelor": 7/64}, 21, "bachelor"),
    # At a one-fifth cut the available share is exactly 2 * (4/5)**5.
    ((18, 23), {"high_school": 0.34464, "associate": 0.65536}, 19, "associate"),
    ((19, 29), {"high_school": 0.34464, "bachelor": 0.65536}, 21, "bachelor"),
])
def test_singleton_or_saturated_support(age_range, shares, age, expected):
    plan = education_plan(age_range, shares)
    assert plan.probabilities(age)[plan.levels.index(expected)] == 1.0
    degree, years = plan.sample(age, np.random.default_rng(42))
    assert degree == expected
    assert 0 <= years <= age - _MINIMUM_AGE[degree]


@pytest.mark.parametrize("seed", [42, 7, 123])
def test_fitting_and_conditional_sampling_preserve_draw_count(seed):
    plan = education_plan((18, 55), {"high_school": 0.5, "associate": 0.3, "bachelor": 0.2})
    rng, baseline = np.random.default_rng(seed), np.random.default_rng(seed)
    for age in (18, 19, 20, 21, 40):
        plan.sample(age, rng)
        baseline.choice(["high_school", "associate", "bachelor"], p=[0.5, 0.3, 0.2])
        baseline.exponential(4)
        assert rng.bit_generator.state == baseline.bit_generator.state


@pytest.mark.parametrize("age", [21, 22, 28])
def test_every_gap_bin_has_the_conditional_mass(age):
    # A floored exponential gives geometric weights, proportional to exp(-k / 4).
    # Probe just inside both ends of every bin, including the last.
    plan = education_plan((age, age), {"bachelor": 1.0})
    weights = np.exp(-np.arange(age - 21 + 1) / 4)
    edges = np.r_[0, np.cumsum(weights)] / weights.sum()

    class Draw:
        def __init__(self, quantile):
            self.quantile = quantile

        def choice(self, levels, p):
            return levels[0]

        def exponential(self, scale):
            assert scale == 4
            return -scale * math.log1p(-self.quantile)

    for k, (lower, upper) in enumerate(zip(edges[:-1], edges[1:], strict=True)):
        for quantile in (lower + 1e-9, upper - 1e-9):
            assert plan.sample(age, Draw(quantile)) == ("bachelor", k)
