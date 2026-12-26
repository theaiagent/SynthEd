"""Invert moments of recorded persona scores, including clipping and rounding.

The public parameters describe distributions, never a particular sample. No
population size, seed or random generator enters these calculations.
"""

import math
import sys
from functools import lru_cache

import numpy as np
from scipy.optimize import brentq, root
from scipy.special import betainc, ndtr, roots_legendre

# One hundred-millionth of one stored increment, in score units. A residual
# is checked independently of the numerical root finder's stopping criteria.
MOMENT_ATOL = 1e-10
# Leave a square-root-of-machine-epsilon gap to singular dispersion limits.
MIN_SD_CLEARANCE = math.sqrt(sys.float_info.epsilon)

# The original loading (0.5) times 0.15 divided by the original pre-clip
# scale (0.125). This is a model choice, not an empirical correlation.
SELF_R = 0.60
CONSCIENTIOUSNESS_STD = 0.15
_RESIDUAL_FACTOR = math.sqrt(1.0 - SELF_R**2)

# Shortest decimal targets within MOMENT_ATOL of the original distributions.
# Keep the exact original draw parameters at these anchors for seeded replay.
DEFAULT_SELF_MEAN = 0.460014563
DEFAULT_SELF_STD = 0.1248617503
DEFAULT_STRESS_MEAN = 0.5979364874
BENCHMARK_SELF_MEAN = 0.4500205331
BENCHMARK_SELF_STD = 0.1248446835
BENCHMARK_STRESS_MEAN = 0.5988802788
LOW_DROPOUT_SELF_MEAN = 0.59990955
LOW_DROPOUT_SELF_STD = 0.124641711
LOW_DROPOUT_STRESS_MEAN = 0.313832869
HIGH_RISK_STRESS_MEAN = 0.8114199084
SELF_MEAN_RANGE = (0.35033088, LOW_DROPOUT_SELF_MEAN)
STRESS_MEAN_RANGE = (0.2702826074, HIGH_RISK_STRESS_MEAN)

_SELF_ANCHORS = {
    (DEFAULT_SELF_MEAN, DEFAULT_SELF_STD): (0.46, 0.125),
    (BENCHMARK_SELF_MEAN, BENCHMARK_SELF_STD): (0.45, 0.125),
    (LOW_DROPOUT_SELF_MEAN, LOW_DROPOUT_SELF_STD): (0.60, 0.125),
}
_STRESS_ANCHORS = {
    (DEFAULT_STRESS_MEAN, 0.52): 0.55,
    (LOW_DROPOUT_STRESS_MEAN, 0.52): 0.25,
    (HIGH_RISK_STRESS_MEAN, 0.52): 0.80,
    (BENCHMARK_STRESS_MEAN, 0.55): 0.55,
}
_DEFAULT_SES = (0.30, 0.50, 0.20)

# Stored self-regulation takes 91 possible values. Clip before rounding.
_SELF_GRID = np.arange(5, 96) / 100
_SELF_CUTS = (np.arange(5, 95) + 0.5) / 100


def _conscientiousness_quadrature() -> tuple[np.ndarray, np.ndarray]:
    # Conscientiousness is a standard normal clipped at ±3 in standardized
    # units. Integrate its density over that interval by 24-point Gauss–
    # Legendre quadrature and retain the two boundary atoms separately.
    # An independent adaptive integration check covers this order in tests.
    nodes, weights = roots_legendre(24)
    nodes *= 3.0
    weights *= 3 * np.exp(-nodes**2 / 2) / math.sqrt(2 * math.pi)
    atom = ndtr(-3.0)
    return np.r_[-3, nodes, 3], np.r_[atom, weights, atom]


_C_NODES, _C_WEIGHTS = _conscientiousness_quadrature()


def _self_scores(distance: np.ndarray) -> tuple[float, float]:
    """Moments given signed distances from all rounding cuts in scale units."""
    # Use symmetry to integrate the smaller tail at every cut. Summing
    # increments of Y and (Y - center)^2 avoids cancellation at small SD.
    tail = ndtr((SELF_R * _C_NODES - np.abs(distance[:, None])) / _RESIDUAL_FACTOR) @ _C_WEIGHTS
    split = np.count_nonzero(distance >= 0)
    center = _SELF_GRID[split]
    delta = 0.01 * (tail[split:].sum() - tail[:split].sum())
    second = 0.02 * (np.abs(_SELF_CUTS - center) @ tail)
    return float(center + delta), math.sqrt(max(0.0, second - delta**2))


def self_moments(location: float, scale: float) -> tuple[float, float]:
    """Return the population mean and SD of recorded self-regulation."""
    if scale == 0:
        return round(min(0.95, max(0.05, location)), 2), 0.0
    return _self_scores((location - _SELF_CUTS) / scale)


def legacy_self_moments(location: float, std: float) -> tuple[float, float]:
    """Convert an old normal input to the center of an automatic search.

    The legacy loading stays at 0.5 even when the noise SD changes, so
    the population solver's fixed-correlation formula only applies at 0.20.
    """
    location, std = float(location), float(std)
    if std == 0.20:
        return self_moments(0.25 + 0.5 * location, 0.125)

    from scipy.integrate import quad_vec

    thresholds = 2 * _SELF_CUTS - location

    def above(c: float) -> np.ndarray:
        if std == 0:
            # At the clipping atoms the legacy draw can land on a rounding tie.
            return (round((c + location) / 2, 2) > _SELF_CUTS).astype(float)
        return ndtr((c - thresholds) / std)

    def integrand(z: float) -> np.ndarray:
        return above(0.5 + CONSCIENTIOUSNESS_STD * z) * math.exp(-0.5 * z**2) / math.sqrt(2 * math.pi)

    # Split at each rounding step, including the zero-noise case.
    points = (thresholds - 0.5) / CONSCIENTIOUSNESS_STD
    tails, error = quad_vec(integrand, -3, 3, points=points, epsabs=MOMENT_ATOL, epsrel=MOMENT_ATOL)
    if error > MOMENT_ATOL:
        raise ValueError("Could not resolve legacy self_regulation inputs for automatic bounds")
    tails += ndtr(-3) * (above(0.05) + above(0.95))
    mass = -np.diff(np.r_[1.0, tails, 0.0])
    mean = float(_SELF_GRID @ mass)
    return mean, math.sqrt((_SELF_GRID - mean)**2 @ mass)


def validate_self_target(mean: float, std: float) -> None:
    """Reject impossible or numerically indistinguishable dispersion limits."""
    mean, std = float(mean), float(std)
    if not 0.05 <= mean <= 0.95:
        raise ValueError(f"self_regulation_mean must be in [0.05, 0.95], got {mean}")
    if not math.isfinite(std) or std < 0:
        raise ValueError(f"self_regulation_std must be finite and nonnegative, got {std}")
    if std == 0:
        if mean != round(mean, 2):
            raise ValueError("Zero self_regulation_std requires self_regulation_mean on the 0.01 grid")
        return
    if mean == 0.05 or mean == 0.95:
        raise ValueError("At either self_regulation_mean endpoint only self_regulation_std=0 is possible")
    # At fixed mean, maximum variance places all mass on the endpoints.
    # The minimum uses only the adjacent hundredths. A finite positive
    # scale with normal residuals has positive probability at every value.
    i = int(np.searchsorted(_SELF_GRID, mean))
    lower = math.sqrt((mean - _SELF_GRID[i - 1]) * (_SELF_GRID[i] - mean))
    upper = math.sqrt((mean - 0.05) * (0.95 - mean))
    if std - lower <= MIN_SD_CLEARANCE or upper - std <= MIN_SD_CLEARANCE:
        raise ValueError(
            f"self_regulation_std={std} is unreachable or too close to a limit for "
            f"self_regulation_mean={mean}. Positive SD must be strictly between "
            f"{lower} and {upper}, more than {MIN_SD_CLEARANCE} from either limit."
        )


@lru_cache
def self_parameters(mean: float, std: float) -> tuple[float, float]:
    """Invert the two moments without changing the latent correlation."""
    # NumPy scalar promotion must not lower the precision of residuals.
    mean, std = float(mean), float(std)
    validate_self_target(mean, std)
    if std == 0:
        return mean, 0.0
    anchor = _SELF_ANCHORS.get((mean, std))
    if anchor is not None:
        return anchor

    # Work in reciprocal scale so the upper SD limit has coordinate 0.
    # At fixed scale the mean increases with location. With the mean held
    # fixed, increasing scale spreads mass away from the center.
    cuts = mean - _SELF_CUTS

    def errors(x: np.ndarray) -> tuple[float, float]:
        actual_mean, actual_std = _self_scores(cuts * x[0] + x[1])
        return actual_mean - mean, actual_std - std

    # A joint solve from the unclipped solution is fast in the usual
    # screening range. Independently verify it in original coordinates.
    joint = root(errors, (1.0 / std, 0.0), tol=1e-12)
    inverse, shift = map(float, joint.x)
    if joint.success and inverse > 0:
        location, scale = mean + shift / inverse, 1.0 / inverse
        if _matches(location, scale, mean, std):
            return location, scale

    # Near the tails or a grid point, use nested one-dimensional brackets.
    def fit_location(inverse: float) -> tuple[float, float]:
        distance = cuts * inverse

        def residual(shift: float) -> float:
            return _self_scores(distance + shift)[0] - mean

        # Put all cuts at least twelve nominal SDs into one tail at either end.
        shift = brentq(residual, -12 - distance[0], 12 - distance[-1], xtol=1e-14)
        return shift, _self_scores(distance + shift)[1]

    def residual(inverse: float) -> float:
        return fit_location(inverse)[1] - std

    # Beyond this reciprocal scale, adjacent cuts are separated by over
    # 24 nominal SDs and the distribution has reached its grid limit.
    high = 24 / 0.01
    message = f"Could not resolve self_regulation_mean={mean}, self_regulation_std={std}"
    try:
        inverse = brentq(residual, 0, high, xtol=1e-14)
        shift, _ = fit_location(inverse)
    except (ValueError, RuntimeError) as exc:
        raise ValueError(message) from exc
    if inverse <= 0:
        raise ValueError(message)
    location, scale = mean + shift / inverse, 1.0 / inverse
    if not _matches(location, scale, mean, std):
        raise ValueError(message)
    return location, scale


def _matches(location: float, scale: float, mean: float, std: float) -> bool:
    actual_mean, actual_std = self_moments(location, scale)
    return abs(actual_mean - mean) <= MOMENT_ATOL and abs(actual_std - std) <= MOMENT_ATOL


# Family levels are zero without responsibilities. Otherwise Beta(2,4) is
# clipped at 0.05, then rounded to hundredths before its 0.10 multiplier.
_FAMILY_PMF = np.diff(np.r_[0, betainc(2, 4, (np.arange(5, 100) + 0.5) / 100), 1])
_STRESS_CUTS = (np.arange(100) + 0.5) / 100


def _ses_weights(ses: dict[str, float]) -> tuple[float, ...]:
    # Input probabilities were validated by PersonaConfig. Normalize the
    # accepted rounding error in the sum, as the categorical sampler does.
    total = math.fsum(ses.values())
    return tuple(float(ses.get(key, 0.0)) / total for key in ("low", "middle", "high"))


@lru_cache(maxsize=16)
def _stress_cuts(family_rate: float, ses: tuple[float, ...]) -> tuple[np.ndarray, np.ndarray]:
    family_offsets = np.r_[0, np.arange(5, 101) / 1000]
    weights = np.r_[1 - family_rate, family_rate * _FAMILY_PMF]
    offsets = np.array([0.25, 0.0, -0.20])[:, None] + family_offsets
    masses = np.array(ses)[:, None] * weights
    # Each crossed half-cent cut adds 0.01 to the recorded score. All cuts
    # and offsets are exact multiples of 0.001, so combine identical terms.
    adjusted = _STRESS_CUTS - offsets.reshape(-1, 1)
    indices = np.rint((adjusted - adjusted.min()) * 1000).astype(int)
    probabilities = np.broadcast_to(masses.reshape(-1, 1), adjusted.shape)
    combined = np.bincount(indices.ravel(), weights=probabilities.ravel())
    return adjusted.min() + np.arange(len(combined)) / 1000, combined * 0.01


def stress_mean(location: float, family_rate: float, ses_dict: dict[str, float]) -> float:
    """Population mean of recorded stress at a given baseline location."""
    cuts, weights = _stress_cuts(float(family_rate), _ses_weights(ses_dict))
    return float(ndtr((location - cuts) / 0.18) @ weights)


def stress_parameter(mean: float, family_rate: float, ses_dict: dict[str, float]) -> float:
    """Find the middle-SES location without family duties for a target mean."""
    return _stress_parameter(float(mean), float(family_rate), _ses_weights(ses_dict))


@lru_cache
def _stress_parameter(mean: float, family_rate: float, ses: tuple[float, ...]) -> float:
    if not 0 < mean < 1:
        raise ValueError(f"financial_stress_mean must be strictly between 0 and 1, got {mean}")
    if ses == _DEFAULT_SES:
        anchor = _STRESS_ANCHORS.get((mean, family_rate))
        if anchor is not None:
            return anchor
    cuts, weights = _stress_cuts(family_rate, ses)

    def residual(location: float) -> float:
        # Use the complement for large targets to avoid subtracting near ones.
        if mean > 0.5:
            return float((1 - mean) - ndtr((cuts - location) / 0.18) @ weights)
        return float(ndtr((location - cuts) / 0.18) @ weights - mean)

    # Forty normal SDs span the nonzero tails representable in double precision.
    location = brentq(residual, cuts[0] - 40 * 0.18, cuts[-1] + 40 * 0.18, xtol=1e-14)
    if abs(residual(location)) > MOMENT_ATOL:
        raise ValueError(f"Could not resolve financial_stress_mean={mean}")
    return location
