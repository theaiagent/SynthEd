"""
Domain checks for independently sampled calibration parameters.

Sobol and Optuna draw every parameter independently, but ``EngineConfig``
requires some constants to stay in a fixed order. Ranges that overlap would
make the engine reject a sample in the middle of a study, so they are settled
before sampling: generated ranges are narrowed, supplied ranges are rejected.
"""

from __future__ import annotations

import logging
import math
from collections import Counter
from collections.abc import Iterable
from dataclasses import replace
from typing import TYPE_CHECKING

from ..simulation.engine_config import EngineConfig

if TYPE_CHECKING:
    from .sobol_sensitivity import SobolParameter

logger = logging.getLogger(__name__)

_ENGINE_PREFIX = "engine."
# Error messages list at most this many repeated names, plus the total count.
_MAX_REPORTED_NAMES = 10

# (lower member, upper member) of every ordering that EngineConfig enforces.
ORDERED_ENGINE_PAIRS: tuple[tuple[str, str], ...] = (
    ("engine._ENGAGEMENT_CLIP_LO", "engine._ENGAGEMENT_CLIP_HI"),
    ("engine._LOW_QUALITY_THRESHOLD", "engine._HIGH_QUALITY_THRESHOLD"),
    ("engine._INST_QUALITY_SCALE_LOW", "engine._INST_QUALITY_SCALE_HIGH"),
)


def _engine_default(name: str) -> float:
    """Read the default of an ``engine.``-prefixed parameter from EngineConfig."""
    return getattr(EngineConfig(), name.removeprefix(_ENGINE_PREFIX))


def _describe_range(name: str, sampled: dict[str, SobolParameter]) -> str:
    """Name a pair member with its sampled range or its fixed default."""
    if name in sampled:
        return f"{name} [{sampled[name].lower}, {sampled[name].upper}]"
    return f"{name} (not sampled, fixed at {_engine_default(name)})"


def _reject_repeated_names(parameters: Iterable[SobolParameter]) -> None:
    """Raise ``ValueError`` when a name occurs more than once.

    Samples are applied by name, so one of the ranges would be silently ignored.
    """
    counts = Counter(p.name for p in parameters)
    repeated = [name for name, count in counts.items() if count > 1]
    if repeated:
        raise ValueError(
            f"parameter names must be unique; repeated: {repeated[:_MAX_REPORTED_NAMES]} "
            f"({len(repeated)} in total)"
        )


def validate_parameter_domain(parameters: Iterable[SobolParameter]) -> None:
    """Raise ``ValueError`` for repeated names, invalid bounds or conflicting pairs.

    Names must be unique, bounds must be finite and increasing, and for every ordered engine pair the
    largest lower-member value must be below the smallest upper-member value. A
    member that is not sampled stays at its EngineConfig default. Supplied
    ranges are never adjusted: narrowing them would change the question asked.
    """
    selected = tuple(parameters)
    _reject_repeated_names(selected)
    for p in selected:
        if not (math.isfinite(p.lower) and math.isfinite(p.upper) and p.lower < p.upper):
            raise ValueError(
                f"{p.name}: bounds must be finite with lower < upper, got [{p.lower}, {p.upper}]"
            )
    sampled = {p.name: p for p in selected}
    for low_name, high_name in ORDERED_ENGINE_PAIRS:
        low_max = sampled[low_name].upper if low_name in sampled else _engine_default(low_name)
        high_min = sampled[high_name].lower if high_name in sampled else _engine_default(high_name)
        if low_max >= high_min:
            raise ValueError(
                f"{_describe_range(low_name, sampled)} must stay below "
                f"{_describe_range(high_name, sampled)}; choose ranges that do not meet"
            )


def clip_to_ordered_pairs(parameters: Iterable[SobolParameter]) -> tuple[SobolParameter, ...]:
    """Narrow generated ranges so that every ordered engine pair stays in order.

    When both members are sampled they are separated at the midpoint of their
    defaults, which keeps the two coordinates independent. When only one is
    sampled it is limited by the default of the other. The results are not
    rounded, because rounding could make the ranges meet again.
    """
    selected = tuple(parameters)
    by_name = {p.name: p for p in selected}
    for low_name, high_name in ORDERED_ENGINE_PAIRS:
        low_limit, high_limit = _pair_limits(low_name, high_name, by_name)
        if low_name in by_name:
            by_name[low_name] = _narrow(by_name[low_name], upper_limit=low_limit)
        if high_name in by_name:
            by_name[high_name] = _narrow(by_name[high_name], lower_limit=high_limit)
    return tuple(by_name[p.name] for p in selected)


def _pair_limits(
    low_name: str, high_name: str, sampled: dict[str, SobolParameter],
) -> tuple[float, float]:
    """Return the largest lower-member and the smallest upper-member value."""
    low_default, high_default = _engine_default(low_name), _engine_default(high_name)
    if low_name in sampled and high_name in sampled:
        midpoint = (low_default + high_default) / 2
        return midpoint, math.nextafter(midpoint, math.inf)
    return math.nextafter(high_default, -math.inf), math.nextafter(low_default, math.inf)


def _narrow(
    parameter: SobolParameter,
    lower_limit: float = -math.inf,
    upper_limit: float = math.inf,
) -> SobolParameter:
    """Intersect a range with the limits, reporting any change."""
    lower, upper = max(parameter.lower, lower_limit), min(parameter.upper, upper_limit)
    if (lower, upper) == (parameter.lower, parameter.upper):
        return parameter
    if lower >= upper:
        raise ValueError(
            f"{parameter.name}: range [{parameter.lower}, {parameter.upper}] has no value "
            f"that keeps the engine constants in order"
        )
    logger.warning(
        "%s: range narrowed from [%s, %s] to [%s, %s] to keep the engine constants in order",
        parameter.name, parameter.lower, parameter.upper, lower, upper,
    )
    return replace(parameter, lower=lower, upper=upper)
