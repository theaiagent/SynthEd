"""Expected counts for the generator's whole-year age distribution."""

from __future__ import annotations

import math

import numpy as np
from scipy.special import betainc

# Pearson chi-square approximation: the expected-cell rule in scipy.stats.chisquare Notes.
_MIN_EXPECTED = 5


def age_bins(age_range: tuple[int, int], n: int) -> tuple[list[int], np.ndarray]:
    """Pool from youngest to oldest, merging a sparse final tail into its predecessor.

    At integer boundary k, P(int(lo + (hi-lo) * Beta(2, 5)) < k) is
    the beta CDF at (k-lo)/(hi-lo). Find the first boundary with enough
    expected mass by bisection, avoiding an array as wide as a user-defined
    range. The observations never participate in choosing the boundaries.
    """
    lo, hi = age_range
    cuts = []
    cumulative = [0.0]
    start = math.floor(lo)
    while n - cumulative[-1] >= 2 * _MIN_EXPECTED:
        left, right = start + 1, math.ceil(hi)
        while left < right:
            mid = (left + right) // 2
            if n * betainc(2, 5, (mid - lo) / (hi - lo)) - cumulative[-1] < _MIN_EXPECTED:
                left = mid + 1
            else:
                right = mid
        if left >= hi:
            break
        count = n * betainc(2, 5, (left - lo) / (hi - lo))
        if n - count < _MIN_EXPECTED:
            break
        cuts.append(left)
        cumulative.append(count)
        start = left
    return cuts, np.diff([*cumulative, n])
