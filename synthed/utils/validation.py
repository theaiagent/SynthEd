"""Shared input validation utilities for SynthEd."""

from __future__ import annotations

import math
import sys
from collections.abc import Collection
from numbers import Real

# numpy's Generator.choice() refuses probabilities whose sum is further from 1 than the
# square root of the float64 epsilon (about 1.5e-8), so a wider sum cannot be sampled.
_PROBABILITY_SUM_TOLERANCE = math.sqrt(sys.float_info.epsilon)


def is_finite_number(value: object) -> bool:
    """Whether value is a finite real number. Python and numpy numbers count, bool does not."""
    if not isinstance(value, Real) or isinstance(value, bool):
        return False
    try:
        return math.isfinite(value)
    except OverflowError:  # an integer beyond the float range
        return False


def validate_unit_interval(value: object, name: str) -> None:
    """Raise ValueError if value is not a finite real number in [0, 1]."""
    if not is_finite_number(value) or not 0.0 <= value <= 1.0:
        raise ValueError(f"{name} must be a number between 0 and 1, got {value!r}")


def validate_range(value: float, lo: float, hi: float, name: str) -> None:
    """Raise ValueError if value is outside [lo, hi]."""
    if not lo <= value <= hi:
        raise ValueError(f"{name} must be between {lo} and {hi}, got {value}")


def validate_positive_int(value: int, name: str) -> None:
    """Raise ValueError if value is not a positive integer."""
    if not isinstance(value, int) or value <= 0:
        raise ValueError(f"{name} must be a positive integer, got {value}")


def sums_to_one(values: Collection[float]) -> bool:
    """Whether probabilities add up to 1 as closely as the population sampler requires."""
    return abs(math.fsum(values) - 1.0) <= _PROBABILITY_SUM_TOLERANCE


def validate_probability_distribution(
    dist: dict[str, float], name: str, categories: Collection[str] | None = None,
) -> None:
    """Raise ValueError unless the population sampler can draw from the distribution.

    Every probability must be in [0, 1] and their sum must be 1 up to rounding. With
    ``categories``, any other label is rejected.
    """
    if categories is not None:
        unknown = [label for label in dist if label not in categories]
        if unknown:
            raise ValueError(f"{name} has unknown categories {unknown}; use {sorted(categories)}")
    for label, probability in dist.items():
        validate_unit_interval(probability, f"{name}[{label!r}]")
    if not sums_to_one(dist.values()):
        raise ValueError(f"{name} must sum to 1.0, got {math.fsum(dist.values())!r}")
