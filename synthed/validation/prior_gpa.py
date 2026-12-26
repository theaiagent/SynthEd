"""One-sample KS distance for the discrete pre-enrolment GPA model."""
from functools import lru_cache

import numpy as np
from scipy.special import ndtr

# StudentFactory clips to [0, 4] and stores two decimal places.
_CENT = 100
_MAX = 4 * _CENT
# Same simulation budget as scipy.stats.monte_carlo_test. Only the null
# distribution of the statistic is simulated. The reference CDF is exact.
RESAMPLES = 9_999


def as_grade(value: float) -> float:
    """Preserve exact cents before combining mixed precisions in one array."""
    if isinstance(value, (np.float16, np.float32)):
        rounded = round(float(value), 2)
        if type(value)(rounded) == value:
            return rounded
    return value


def _distance(counts: np.ndarray, cdf: np.ndarray, n: int) -> np.ndarray:
    """Both CDFs jump only on the same grid, including the two endpoints."""
    return np.abs(counts.cumsum(axis=-1) / n - cdf).max(axis=-1)


@lru_cache
def _null(n: int, mean: float, sd: float, seed: int | tuple[int, ...]) -> tuple[np.ndarray, np.ndarray]:
    """Cache only reference distributions, never observations or decisions."""
    # At k cents the CDF includes everything below the next half-cent.
    # First and last bins absorb the clipped tails. Continuous draws have
    # no mass on rounding boundaries. A constant uses the factory's round.
    if sd == 0:
        cdf = (np.arange(_MAX + 1) / _CENT >= round(mean, 2)).astype(float)
        return cdf, np.empty(0)
    cutoffs = (np.arange(_MAX) + 0.5) / _CENT
    with np.errstate(over="ignore"):
        cdf = np.append(ndtr((cutoffs - mean) / sd), 1.0)
    probabilities = np.diff(cdf, prepend=0.0)
    rng = np.random.default_rng(seed)
    distances = np.empty(RESAMPLES)
    # Bound temporary arrays independently of cohort size and resample count.
    for block in np.array_split(distances, 10):
        counts = rng.multinomial(n, probabilities, size=len(block))
        block[:] = _distance(counts, cdf, n)
    distances.sort()
    return cdf, distances


def prior_gpa_ks(values: np.ndarray, mean: float, sd: float, seed: int) -> tuple[float, float] | None:
    """Return D and a conservative Monte Carlo p-value, or None outside support."""
    if np.any((values < 0) | (values > 4)):
        return None
    cents = np.rint(values * _CENT).astype(int)
    if np.any(cents / _CENT != values):
        return None
    n = len(values)
    # NumPy also accepts sequences of integers. Freeze them for the cache.
    key = tuple(seed) if isinstance(seed, (list, np.ndarray)) else seed
    cdf, null = _null(n, mean, sd, key)
    observed = float(_distance(np.bincount(cents, minlength=len(cdf)), cdf, n))
    if sd == 0:
        return observed, float(observed == 0.0)
    # Include all ties and the observation itself in the upper tail.
    extreme = RESAMPLES - int(null.searchsorted(observed, side="left"))
    return observed, (1 + extreme) / (RESAMPLES + 1)
