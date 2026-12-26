"""Prior education conditional on whole-year age, with fixed population shares."""

from __future__ import annotations

import math
from dataclasses import dataclass
from fractions import Fraction

import numpy as np

from ..utils.validation import validate_probability_distribution


# Modeling assumptions for a conventional program path. These are neither
# universal graduation ages nor fitted waiting times for distance learners.
_MIN_COMPLETION_AGE = {"high_school": 17, "associate": 19, "bachelor": 21}
_GAP_SCALE_YEARS = 4.0


class InfeasibleEducationError(ValueError):
    """The requested education shares cannot fit the configured age distribution."""


@dataclass(frozen=True)
class EducationPlan:
    """Degree probabilities for the three sets of eligible qualifications."""

    levels: tuple[str, ...]
    school_only: tuple[float, ...]
    through_associate: tuple[float, ...]
    all_levels: tuple[float, ...]

    def probabilities(self, age: int) -> tuple[float, ...]:
        if age < _MIN_COMPLETION_AGE["associate"]:
            return self.school_only
        if age < _MIN_COMPLETION_AGE["bachelor"]:
            return self.through_associate
        return self.all_levels

    def sample(self, age: int, rng: np.random.Generator) -> tuple[str, int]:
        level = rng.choice(self.levels, p=self.probabilities(age))
        max_gap = age - _MIN_COMPLETION_AGE[level]
        # Map the original exponential draw through its CDF to a uniform
        # quantile, then invert the conditional CDF. Whole years 0..K require
        # conditioning on a continuous gap below K+1. Keep both draws even
        # for deterministic rows so other attributes retain their streams.
        scale = _GAP_SCALE_YEARS
        draw = rng.exponential(scale)
        survival = math.exp(-draw / scale)
        conditional_survival = survival + (1 - survival) * math.exp(-(max_gap + 1) / scale)
        years = int(-scale * math.log(conditional_survival))
        # In exact arithmetic the inverse is strictly below K+1. Rounding
        # at a quantile indistinguishable from one can reach that endpoint.
        return level, min(years, max_gap)


def education_plan(
    age_range: tuple[int, int], distribution: dict[str, float],
) -> EducationPlan:
    """Find the minimum-relative-entropy joint law with the requested marginals.

    School is forced below associate age. All bachelor's degrees must fit
    in the oldest group. Once those cells are fixed, the remaining two age
    groups can each take either school or associate, so the closest table to
    independence assigns them the same residual school-to-associate ratio.
    """
    validate_probability_distribution(distribution, "prior_education_distribution", _MIN_COMPLETION_AGE)
    # Compare the supplied decimals as exact ratios. At a saturated boundary
    # either tail can round the wrong way in binary floating point.
    lo, hi = (Fraction(str(bound)) for bound in age_range)

    def eligible(level: str) -> Fraction:
        # For integer t, floor(age) >= t iff age >= t. Integrating the
        # Beta(2, 5) density from x to 1 gives (1-x)^5 (1+5x).
        t = _MIN_COMPLETION_AGE[level]
        if t <= lo:
            return Fraction(1)
        if t >= hi:
            return Fraction(0)
        x = (t - lo) / (hi - lo)
        return (1 - x)**5 * (1 + 5*x)

    school_only = 1 - eligible("associate")
    bachelor_eligible = eligible("bachelor")
    weights = [Fraction(str(distribution.get(level, 0))) for level in _MIN_COMPLETION_AGE]
    total = sum(weights)
    school, associate, bachelor = (weight / total for weight in weights)
    remaining_school = school - school_only
    if remaining_school < 0 or bachelor > bachelor_eligible:
        raise InfeasibleEducationError(
            f"prior_education_distribution {distribution} is infeasible for age_range {age_range}. "
            f"High school must cover at least {float(school_only):.12g} of the population "
            f"and the bachelor share cannot exceed {float(bachelor_eligible):.12g}. "
            "Adjust prior_education_distribution by moving any excess bachelor share to high_school. "
            "If high_school is still below its minimum, transfer more from associate or bachelor. "
            "Make sure the shares sum to 1. "
            "Alternatively, raise the upper bound of age_range."
        )

    residual = remaining_school + associate
    # If the residual is empty, all students are in the two forced cells.
    school_share = remaining_school / residual if residual else Fraction(1)
    bachelor_share = bachelor / bachelor_eligible if bachelor_eligible else Fraction(0)

    def row(school_fraction: Fraction, bachelor_fraction: Fraction = Fraction(0)) -> tuple[float, ...]:
        remaining = 1 - bachelor_fraction
        shares = {
            "high_school": remaining * school_fraction,
            "associate": remaining * (1 - school_fraction),
            "bachelor": bachelor_fraction,
        }
        return tuple(float(shares[k]) for k in distribution)

    return EducationPlan(
        tuple(distribution), row(Fraction(1)), row(school_share), row(school_share, bachelor_share),
    )
