"""Simulation seeds used for repeated analyses."""

from collections.abc import Iterable, Mapping, Set
from numbers import Integral

import numpy as np


def checked_seeds(values: Iterable[int], name: str) -> tuple[int, ...]:
    """Preserve the requested order and reject repeated or invalid replicates."""
    if not isinstance(values, Iterable) or isinstance(values, (str, bytes, bytearray, Mapping, Set)):
        raise ValueError(f"{name} must be a sequence of nonnegative integers")
    seeds: list[int] = []
    for value in values:
        if isinstance(value, (bool, np.timedelta64)) or not isinstance(value, Integral) or value < 0:
            raise ValueError(f"{name} must contain only nonnegative integers")
        seeds.append(int(value))
    if not seeds or len(set(seeds)) != len(seeds):
        raise ValueError(f"{name} must contain at least one seed and no duplicates")
    return tuple(seeds)
