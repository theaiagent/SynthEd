"""
Domain checks for calibration parameters that are set by name.

Sobol and Optuna draw every parameter independently, but some constants must
stay in a fixed order or inside a fixed range. Ranges that allow an invalid
combination would stop a study in the middle, or change its results without an
error, so they are settled before sampling: generated ranges are narrowed,
supplied ranges are rejected. This covers engine and theory constants and the
grade floor and population moments. Single values get
the same checks for the theory constants, which no configuration class validates.
"""

from __future__ import annotations

import logging
import math
from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import replace
from numbers import Real
from typing import TYPE_CHECKING

from ..agents import population_moments as moments
from ..simulation.engine_config import EngineConfig, engine_field_range
from ..simulation.grading import GradingConfig
from ..simulation.theories import (
    BaulkeDropoutPhase, BeanMetznerPressure, EpsteinAxtellPeerInfluence, GarrisonCoI,
    GonzalezExhaustion, KemberCostBenefit, MooreTransactionalDistance, RovaiPersistence,
    SDTMotivationDynamics, TintoIntegration,
)
from ..utils.validation import is_finite_number

if TYPE_CHECKING:
    from .sobol_sensitivity import SobolParameter

logger = logging.getLogger(__name__)

_ENGINE_PREFIX = "engine."
_GRADING_PREFIX = "grading."
# Theory module alias in a parameter name → class that holds the constant
THEORY_CLASSES: dict[str, type] = {
    "tinto": TintoIntegration,
    "bean": BeanMetznerPressure,
    "kember": KemberCostBenefit,
    "baulke": BaulkeDropoutPhase,
    "sdt": SDTMotivationDynamics,
    "rovai": RovaiPersistence,
    "garrison": GarrisonCoI,
    "gonzalez": GonzalezExhaustion,
    "moore": MooreTransactionalDistance,
    "epstein": EpsteinAxtellPeerInfluence,
}
# Error messages list at most this many repeated names, plus the total count.
_MAX_REPORTED_NAMES = 10

# (lower member, upper member) of every ordering that EngineConfig enforces.
ORDERED_ENGINE_PAIRS: tuple[tuple[str, str], ...] = (
    ("engine._ENGAGEMENT_CLIP_LO", "engine._ENGAGEMENT_CLIP_HI"),
    ("engine._LOW_QUALITY_THRESHOLD", "engine._HIGH_QUALITY_THRESHOLD"),
    ("engine._INST_QUALITY_SCALE_LOW", "engine._INST_QUALITY_SCALE_HIGH"),
)

# The grade floor against the two marks. The runner sorts the marks of a sample, so
# either of them can become the pass threshold, which GradingConfig keeps above the floor.
_GRADING_PAIRS: tuple[tuple[str, str], ...] = (
    ("grading.grade_floor", "grading.pass_threshold"),
    ("grading.grade_floor", "grading.distinction_threshold"),
)

# (lower, upper) limits that a theory module passes to one clip call. With reversed or
# equal limits the call would return the same value for every student.
_CLIP_PAIRS: tuple[tuple[str, str], ...] = (
    ("tinto._ACADEMIC_CLIP_LO", "tinto._ACADEMIC_CLIP_HI"),
    ("tinto._SOCIAL_CLIP_LO", "tinto._SOCIAL_CLIP_HI"),
    ("kember._CLIP_LO", "kember._CLIP_HI"),
    ("sdt._NEED_CLIP_LO", "sdt._NEED_CLIP_HI"),
    ("garrison._PRESENCE_CLIP_LO", "garrison._PRESENCE_CLIP_HI"),
    ("epstein._ENGAGEMENT_CLIP_LO", "epstein._ENGAGEMENT_CLIP_HI"),
    ("epstein._ENGAGEMENT_CLIP_LO", "epstein._SOCIAL_CLIP_HI"),
)

# (minimum, maximum) of a random draw, where equal limits are valid. The duration is
# drawn as an integer after its limits are truncated.
_SHOCK_DURATION_PAIR = ("bean._SHOCK_MIN_DURATION", "bean._SHOCK_MAX_DURATION")
_SHOCK_MAGNITUDE_PAIR = ("bean._SHOCK_MIN_MAGNITUDE", "bean._SHOCK_MAX_MAGNITUDE")
_DRAW_PAIRS = (_SHOCK_DURATION_PAIR, _SHOCK_MAGNITUDE_PAIR)

_THEORY_PAIRS = _CLIP_PAIRS + _DRAW_PAIRS

# An optional design assumption for the direct engagement gates. The final
# decision counts multiple triggers and has no mandatory engagement gate.
_PHASE_PAIRS = (
    ("baulke._NONFIT_ENG_THRESHOLD", "baulke._NONFIT_ENG_SOFT"),
    ("baulke._PHASE_1_TO_2_ENG", "baulke._NONFIT_ENG_THRESHOLD"),
    ("baulke._PHASE_2_TO_3_ENG", "baulke._PHASE_1_TO_2_ENG"),
    ("baulke._PHASE_3_TO_4_ENG", "baulke._PHASE_2_TO_3_ENG"),
)


def _theory_pairs(strict_phase_order: bool) -> tuple[tuple[str, str], ...]:
    if not isinstance(strict_phase_order, bool):
        raise TypeError("strict_phase_order must be a boolean")
    return _THEORY_PAIRS + _PHASE_PAIRS if strict_phase_order else _THEORY_PAIRS


def _theory_constant(name: str) -> float | None:
    """Return the default of a theory constant, or None for a name the runner skips.

    Skipped names are those of another prefix, those that start with two underscores
    and those the module does not have. Any other name that is not a numeric constant,
    such as a method, raises ``ValueError``: setting it would break the module.
    """
    alias, _, attr = name.partition(".")
    theory = THEORY_CLASSES.get(alias)
    if theory is None or attr.startswith("__") or not hasattr(theory, attr):
        return None
    default = getattr(theory, attr)
    if not isinstance(default, Real) or isinstance(default, bool):
        raise ValueError(f"{name} is not a numeric constant and cannot be set")
    return default


def _default_value(name: str) -> float:
    """Read the default of an engine, grading or theory constant."""
    if name.startswith(_ENGINE_PREFIX):
        return getattr(EngineConfig(), name.removeprefix(_ENGINE_PREFIX))
    if name.startswith(_GRADING_PREFIX):
        return getattr(GradingConfig(), name.removeprefix(_GRADING_PREFIX))
    return _theory_constant(name)


def _is_out_of_order(pair: tuple[str, str], low: float, high: float) -> bool:
    """Whether the two values are a combination that the pair does not allow."""
    if pair == _SHOCK_DURATION_PAIR:
        return int(low) > int(high)
    if pair in _DRAW_PAIRS:
        return low > high
    return low >= high


def _order_rule(pair: tuple[str, str]) -> str:
    return "must not exceed" if pair in _DRAW_PAIRS else "must stay below"


def validate_theory_values(
    overrides: Mapping[str, object], *, strict_phase_order: bool = False,
) -> None:
    """Raise ``ValueError`` for theory constants that a simulation cannot use.

    Every value must be a finite real number (``bool`` is not one), and paired limits
    must be in order; a member that is not set counts at its default. Names of other
    prefixes and names that the runner skips are ignored.
    """
    values = {name: v for name, v in overrides.items() if _theory_constant(name) is not None}
    for name, value in values.items():
        if not is_finite_number(value):
            raise ValueError(f"{name} must be a finite number, got {value!r}")
    for pair in _theory_pairs(strict_phase_order):
        if not any(name in values for name in pair):
            continue
        low, high = (values.get(name, _default_value(name)) for name in pair)
        if _is_out_of_order(pair, low, high):
            raise ValueError(f"{pair[0]} ({low}) {_order_rule(pair)} {pair[1]} ({high})")


def _describe_range(name: str, sampled: dict[str, SobolParameter]) -> str:
    """Name a pair member with its sampled range or its fixed default."""
    if name in sampled:
        return f"{name} [{sampled[name].lower}, {sampled[name].upper}]"
    return f"{name} (not sampled, fixed at {_default_value(name)})"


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


def validate_parameter_domain(
    parameters: Iterable[SobolParameter], *, strict_phase_order: bool = False,
) -> None:
    """Raise ``ValueError`` for repeated names, invalid bounds or conflicting pairs.

    Names must be unique and bounds finite and increasing. An engine range must stay
    inside the range that ``EngineConfig`` accepts, and a theory name must be a numeric
    constant. For every ordered pair the largest lower-member value must fit the
    smallest upper-member value; a member that is not sampled stays at its default.
    With strict_phase_order the raw Baulke engagement gates must descend from
    soft non-fit through hard non-fit to phase 3→4 before institutional scaling.
    Supplied ranges are never adjusted: narrowing them would change the question asked.
    """
    selected = tuple(parameters)
    _reject_repeated_names(selected)
    for p in selected:
        if not (math.isfinite(p.lower) and math.isfinite(p.upper) and p.lower < p.upper):
            raise ValueError(
                f"{p.name}: bounds must be finite with lower < upper, got [{p.lower}, {p.upper}]"
            )
        _theory_constant(p.name)
        _validate_engine_range(p)
    sampled = {p.name: p for p in selected}
    _validate_population_domain(sampled)
    for pair in (*ORDERED_ENGINE_PAIRS, *_GRADING_PAIRS, *_theory_pairs(strict_phase_order)):
        low_name, high_name = pair
        if low_name not in sampled and high_name not in sampled:
            continue
        low_max = sampled[low_name].upper if low_name in sampled else _default_value(low_name)
        high_min = sampled[high_name].lower if high_name in sampled else _default_value(high_name)
        if _is_out_of_order(pair, low_max, high_min):
            raise ValueError(
                f"{_describe_range(low_name, sampled)} {_order_rule(pair)} "
                f"{_describe_range(high_name, sampled)}; choose ranges that do not meet"
            )


def _validate_population_domain(sampled: dict[str, SobolParameter]) -> None:
    if "config.parameter_semantics" in sampled:
        raise ValueError("config.parameter_semantics is a mode and cannot be sampled numerically")
    stress = sampled.get("config.financial_stress_mean")
    if stress and not 0 < stress.lower < stress.upper < 1:
        raise ValueError("config.financial_stress_mean bounds must be strictly between 0 and 1")

    mean = sampled.get("config.self_regulation_mean")
    sd = sampled.get("config.self_regulation_std")
    if mean is None and sd is None:
        return
    means = [mean.lower, mean.upper] if mean else [moments.DEFAULT_SELF_MEAN]
    spreads = [sd.lower, sd.upper] if sd else [moments.DEFAULT_SELF_STD]
    # The upper SD limit is concave. The lattice lower limit peaks at
    # each half cent, so one interior midpoint covers all full cells.
    if mean:
        if not 0.05 <= mean.lower < mean.upper <= 0.95:
            raise ValueError("config.self_regulation_mean bounds must be in [0.05, 0.95]")
        midpoint = (math.ceil(mean.lower * 100 - 0.5) + 0.5) / 100
        if midpoint < mean.upper:
            means.append(midpoint)
    for m in means:
        for s in spreads:
            moments.validate_self_target(m, s)


def clip_to_population_ranges(parameters: Iterable[SobolParameter]) -> tuple[SobolParameter, ...]:
    """Keep every independent combination in the generated rectangle feasible."""
    params = {p.name: p for p in parameters}
    stress = params.get("config.financial_stress_mean")
    if stress:
        params[stress.name] = _narrow(
            stress, moments.MOMENT_ATOL, 1 - moments.MOMENT_ATOL, "allow a finite stress location",
        )
    mean = params.get("config.self_regulation_mean")
    sd = params.get("config.self_regulation_std")
    if mean:
        # Invert s² < (m - .05)(.95 - m), leaving a margin for roundoff.
        max_sd = sd.upper if sd else moments.DEFAULT_SELF_STD
        width = math.sqrt(0.45**2 - (max_sd + 2 * moments.MIN_SD_CLEARANCE)**2)
        params[mean.name] = _narrow(
            mean, 0.5 - width, 0.5 + width, "allow every sampled self-regulation SD",
        )
    _validate_population_domain(params)
    return tuple(params.values())


def _validate_engine_range(parameter: SobolParameter) -> None:
    """Raise ``ValueError`` when EngineConfig would reject some value of the range."""
    if not parameter.name.startswith(_ENGINE_PREFIX):
        return
    field_name = parameter.name.removeprefix(_ENGINE_PREFIX)
    if field_name not in EngineConfig.__dataclass_fields__:
        return  # the runner reports and skips unknown names
    if field_name == "_MISSED_STREAK_CAP":
        raise ValueError(f"{parameter.name} takes integers only and cannot be sampled")
    lowest, highest = engine_field_range(field_name)
    if parameter.lower < lowest or parameter.upper > highest:
        raise ValueError(
            f"{parameter.name}: range [{parameter.lower}, {parameter.upper}] leaves the "
            f"valid range [{lowest}, {highest}]"
        )


def clip_to_engine_ranges(parameters: Iterable[SobolParameter]) -> tuple[SobolParameter, ...]:
    """Cut generated engine ranges at the values that ``EngineConfig`` accepts."""
    clipped = []
    for p in parameters:
        if p.name.startswith(_ENGINE_PREFIX):
            lowest, highest = engine_field_range(p.name.removeprefix(_ENGINE_PREFIX))
            p = _narrow(p, lowest, highest, purpose="keep every value valid")
        clipped.append(p)
    return tuple(clipped)


# Screening policy for constants that compare with a normalized signal or
# represent a fraction. EngineConfig already limits the attendance probability,
# retained attendance fraction and network decay. Other generated coefficients
# keep their sign and margin. In particular the shock severity threshold uses
# the magnitude draw's units, which can exceed one.
_UNIT_SCALE_CONSTANTS = frozenset({
    "engine._EXAM_TAKE_ENG_THRESHOLD", "engine._LOW_QUALITY_THRESHOLD",
    "engine._HIGH_QUALITY_THRESHOLD",
    "bean._FINANCIAL_STRESS_THRESHOLD", "bean._COPING_MAX", "bean._SHOCK_BASE_PROB",
    "baulke._NONFIT_ENG_THRESHOLD", "baulke._NONFIT_ENG_SOFT",
    "baulke._NONFIT_COG_THRESHOLD", "baulke._NONFIT_TD_THRESHOLD",
    "baulke._EXHAUSTION_THRESHOLD", "baulke._NONFIT_MASTERY_THRESHOLD",
    "baulke._RECOVERY_1_TO_0", "baulke._PHASE_1_TO_2_ENG", "baulke._PHASE_1_SOCIAL_THRESHOLD",
    "baulke._RECOVERY_2_TO_1", "baulke._PHASE_2_TO_3_ENG",
    "baulke._RECOVERY_3_TO_2", "baulke._PHASE_3_TO_4_ENG", "baulke._PHASE_3_TO_4_CB",
    "baulke._RECOVERY_4_TO_3_ENG", "baulke._RECOVERY_4_TO_3_CB",
    "baulke._TRIGGER_ENG_THRESHOLD", "baulke._TRIGGER_CB_THRESHOLD",
    "baulke._TRIGGER_MASTERY_THRESHOLD", "baulke._WITHDRAWAL_WEEK_FRACTION",
    "sdt._INTRINSIC_THRESHOLD", "sdt._EXTRINSIC_THRESHOLD",
    "rovai._DISABILITY_SUPPORT_THRESHOLD", "rovai._DISABILITY_FLOOR_PENALTY",
})


def clip_to_unit_scales(parameters: Iterable[SobolParameter]) -> tuple[SobolParameter, ...]:
    """Restrict generated ranges on a unit scale before any context-specific scaling."""
    return tuple(
        _narrow(p, 0.0, 1.0, purpose="stay on the unit scale") if p.name in _UNIT_SCALE_CONSTANTS else p
        for p in parameters
    )


def clip_to_ordered_pairs(parameters: Iterable[SobolParameter]) -> tuple[SobolParameter, ...]:
    """Narrow generated ranges so that ordered engine pairs and shock magnitudes stay in order.

    When both members are sampled they are separated at the midpoint of their
    defaults, which keeps the two coordinates independent. When only one is
    sampled it is limited by the default of the other. The results are not
    rounded, because rounding could make the ranges meet again.

    The shock magnitudes are cut only where their ranges overlap, in the middle of the
    overlap, because equal values are valid for them.
    """
    selected = tuple(parameters)
    by_name = {p.name: p for p in selected}
    for low_name, high_name in ORDERED_ENGINE_PAIRS:
        low_limit, high_limit = _pair_limits(low_name, high_name, by_name)
        if low_name in by_name:
            by_name[low_name] = _narrow(by_name[low_name], upper_limit=low_limit)
        if high_name in by_name:
            by_name[high_name] = _narrow(by_name[high_name], lower_limit=high_limit)
    _separate_shock_magnitudes(by_name)
    return tuple(by_name[p.name] for p in selected)


def _separate_shock_magnitudes(by_name: dict[str, SobolParameter]) -> None:
    """Cut overlapping shock magnitude ranges in place."""
    low_name, high_name = _SHOCK_MAGNITUDE_PAIR
    low, high = by_name.get(low_name), by_name.get(high_name)
    if low is not None and high is not None:
        if low.upper <= high.lower:
            return
        low_limit = high_limit = (low.upper + high.lower) / 2
    else:
        low_limit, high_limit = _default_value(high_name), _default_value(low_name)
    if low is not None:
        by_name[low_name] = _narrow(low, upper_limit=low_limit)
    if high is not None:
        by_name[high_name] = _narrow(high, lower_limit=high_limit)


def _pair_limits(
    low_name: str, high_name: str, sampled: dict[str, SobolParameter],
) -> tuple[float, float]:
    """Return the largest lower-member and the smallest upper-member value."""
    low_default, high_default = _default_value(low_name), _default_value(high_name)
    if low_name in sampled and high_name in sampled:
        midpoint = (low_default + high_default) / 2
        return midpoint, math.nextafter(midpoint, math.inf)
    return math.nextafter(high_default, -math.inf), math.nextafter(low_default, math.inf)


def _narrow(
    parameter: SobolParameter,
    lower_limit: float = -math.inf,
    upper_limit: float = math.inf,
    purpose: str = "keep the constants in order",
) -> SobolParameter:
    """Intersect a range with the limits, reporting any change."""
    lower, upper = max(parameter.lower, lower_limit), min(parameter.upper, upper_limit)
    if (lower, upper) == (parameter.lower, parameter.upper):
        return parameter
    if lower >= upper:
        raise ValueError(
            f"{parameter.name}: range [{parameter.lower}, {parameter.upper}] has no value "
            f"that would {purpose}"
        )
    logger.warning(
        "%s: range narrowed from [%s, %s] to [%s, %s] to %s",
        parameter.name, parameter.lower, parameter.upper, lower, upper, purpose,
    )
    return replace(parameter, lower=lower, upper=upper)
