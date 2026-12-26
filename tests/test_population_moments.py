"""Population means and dispersions after clipping and storage at hundredths."""

import math

import numpy as np
import pytest
from scipy.integrate import quad_vec
from scipy.stats import beta, norm

from synthed.agents import population_moments as moments

from synthed.agents.factory import StudentFactory
from synthed.agents.persona import PersonaConfig


@pytest.mark.parametrize("seed", [42, 7, 123])
@pytest.mark.parametrize("mean,sd", [(0.25, 0.08), (0.50, 0.125), (0.70, 0.20)])
def test_population_parameters_describe_stored_scores(seed, mean, sd):
    config = PersonaConfig(self_regulation_mean=mean, self_regulation_std=sd)
    students = StudentFactory(config, seed=seed).generate_population(2000)
    observed = np.array([student.self_regulation for student in students])
    # Sampling check only. Five standard errors for the mean and a
    # delta-method SD error allowing for non-Gaussian fourth moments.
    assert abs(observed.mean() - mean) <= 5 * sd / math.sqrt(len(students))
    sd_se = np.std((observed - mean)**2) / (2 * sd * math.sqrt(len(students)))
    assert abs(observed.std() - sd) <= 5 * sd_se


@pytest.mark.parametrize("seed", [42, 7, 123])
def test_stress_target_still_holds_in_an_all_low_ses_population(seed):
    config = PersonaConfig(financial_stress_mean=0.4, has_family_rate=1.0,
                           socioeconomic_distribution={"low": 1.0})
    students = StudentFactory(config, seed=seed).generate_population(2000)
    scores = np.array([student.financial_stress for student in students])
    assert abs(scores.mean() - 0.4) <= 5 * scores.std() / math.sqrt(len(students))


@pytest.mark.parametrize("sd", [0.45, math.nextafter(0.45, 0.0), 0.46])
def test_unattainable_sd_is_rejected_before_sampling(sd):
    with pytest.raises(ValueError, match="self_regulation"):
        StudentFactory(PersonaConfig(self_regulation_mean=0.50, self_regulation_std=sd))


def _integrated_self_scores(location, scale):
    """Independent adaptive integration of all 91 output probabilities."""
    scores = np.arange(5, 96) / 100
    edges = np.r_[-np.inf, (scores[1:] + scores[:-1]) / 2, np.inf]
    loading = 0.60 * scale / 0.15

    def probabilities(c):
        adjusted_location = location + loading * (c - 0.50)
        return np.diff(norm.cdf(edges, loc=adjusted_location, scale=0.80 * scale))

    mass, _ = quad_vec(lambda c: norm.pdf(c, 0.50, 0.15) * probabilities(c),
                       0.05, 0.95, epsabs=1e-13, epsrel=1e-13)
    mass += norm.cdf(-3) * (probabilities(0.05) + probabilities(0.95))
    mean = scores @ mass
    return mean, math.sqrt((scores - mean)**2 @ mass)


@pytest.mark.parametrize("mean,sd", [
    (0.06, 0.08), (0.94, 0.08), (0.50, 0.40), (0.40, 0.0001),
    (0.35, 0.125), (0.20, 0.30), (0.70, 0.20), (0.485, 0.0051),
])
def test_solver_hits_both_moments_after_clipping_and_rounding(mean, sd):
    location, scale = moments.self_parameters(mean, sd)
    observed = _integrated_self_scores(location, scale)
    np.testing.assert_allclose(observed, (mean, sd), atol=moments.MOMENT_ATOL, rtol=0)


@pytest.mark.parametrize("mean", [0.06, 0.20, 0.50, 0.94])
def test_positive_sd_limit_is_open_and_ill_conditioned_targets_fail(mean):
    limit = math.sqrt((mean - 0.05) * (0.95 - mean))
    for sd in (limit, math.nextafter(limit, 0.0), limit - moments.MIN_SD_CLEARANCE / 2):
        with pytest.raises(ValueError, match="self_regulation_std"):
            moments.self_parameters(mean, sd)


@pytest.mark.parametrize("mean,sd", [
    (0.045, 0), (0.951, 0), (0.50, -0.1), (0.05, 0.01), (0.95, 0.01),
    (0.505, 0), (0.505, 0.005), (0.505, 0.004), (0.50, math.inf),
])
def test_invalid_or_impossible_grid_moments(mean, sd):
    with pytest.raises(ValueError, match="self_regulation"):
        moments.self_parameters(mean, sd)


@pytest.mark.parametrize("mean", [0.05, 0.47, 0.95])
def test_zero_variance_on_the_grid_is_deterministic(mean):
    assert moments.self_parameters(mean, 0.0) == (mean, 0.0)
    assert moments.self_moments(mean, 0.0) == (mean, 0.0)


def _assert_shortest(target, measured):
    assert abs(measured - target) <= moments.MOMENT_ATOL
    digits = len(str(target).split(".")[1])
    assert abs(measured - round(measured, digits - 1)) > moments.MOMENT_ATOL


def test_default_loadings_and_seeded_profile_targets():
    for mean, sd, original in [
        (moments.DEFAULT_SELF_MEAN, moments.DEFAULT_SELF_STD, 0.46),
        (moments.BENCHMARK_SELF_MEAN, moments.BENCHMARK_SELF_STD, 0.45),
        (moments.LOW_DROPOUT_SELF_MEAN, moments.LOW_DROPOUT_SELF_STD, 0.60),
    ]:
        location, scale = moments.self_parameters(mean, sd)
        assert (location, scale) == (original, 0.125)
        assert moments.SELF_R * scale / moments.CONSCIENTIOUSNESS_STD == 0.50
        assert scale * math.sqrt(1 - moments.SELF_R**2) == 0.10
        expected_mean, expected_std = _integrated_self_scores(location, scale)
        _assert_shortest(mean, expected_mean)
        _assert_shortest(sd, expected_std)


def _integrated_stress(location, family_rate, ses):
    """Independent sum of output probabilities over SES and family levels."""
    grid = np.arange(101) / 100
    edges = np.r_[-np.inf, (grid[1:] + grid[:-1]) / 2, np.inf]
    levels = grid[5:]
    family_probs = np.diff(beta.cdf(np.r_[0, edges[6:-1], 1], 2, 4))
    total = 0.0
    for name, weight in ses.items():
        base = location + {"low": 0.25, "middle": 0, "high": -0.20}[name]
        all_centers = base + 0.10 * np.r_[0, levels]
        mass = np.diff(norm.cdf(edges, loc=all_centers[:, None], scale=0.18), axis=1)
        total += weight * (np.r_[1 - family_rate, family_rate * family_probs] @ mass @ grid)
    return total


def test_stress_profiles_use_their_own_family_rate():
    ses = {"low": 0.30, "middle": 0.50, "high": 0.20}
    for target, family_rate, original in [
        (moments.DEFAULT_STRESS_MEAN, 0.52, 0.55),
        (moments.BENCHMARK_STRESS_MEAN, 0.55, 0.55),
        (moments.LOW_DROPOUT_STRESS_MEAN, 0.52, 0.25),
        (moments.HIGH_RISK_STRESS_MEAN, 0.52, 0.80),
    ]:
        assert moments.stress_parameter(target, family_rate, ses) == original
        _assert_shortest(target, _integrated_stress(original, family_rate, ses))


@pytest.mark.parametrize("target,rate,ses", [
    (0.01, 1.0, {"low": 1.0}), (0.99, 0.0, {"high": 1.0}),
    (moments.DEFAULT_STRESS_MEAN, 0.52, {"middle": 1.0}),
    (0.35, 0.70, {"high": 0.6, "middle": 0.4}),
])
def test_stress_target_after_all_offsets_and_storage(target, rate, ses):
    location = moments.stress_parameter(target, rate, ses)
    expected = _integrated_stress(location, rate, ses)
    assert abs(target - expected) <= moments.MOMENT_ATOL
    assert abs(target - moments.stress_mean(location, rate, ses)) <= moments.MOMENT_ATOL


@pytest.mark.parametrize("target", [0.0, 1.0, math.nan])
def test_unachievable_stress_means_rejected(target):
    with pytest.raises(ValueError, match="financial_stress_mean"):
        moments.stress_parameter(target, 0.52, {"middle": 1.0})
