"""
CalibrationMap: Maps target dropout ranges to simulation parameters.

Uses piecewise linear interpolation from simulation-measured data points
to estimate the dropout_base_rate needed to achieve a target dropout rate.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, replace

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class CalibrationPoint:
    """A mean dropout rate measured from repeated simulator runs."""
    n_semesters: int
    dropout_base_rate: float
    observed_dropout_rate: float
    n_students: int
    seed_count: int  # number of seeds averaged


@dataclass(frozen=True)
class CalibrationEstimate:
    """Mapping result; confidence describes coverage, not statistical certainty."""
    estimated_dropout_base_rate: float
    validation_dropout_rate: float  # midpoint of target range
    validation_tolerance: float     # half-width of target range
    confidence: str                 # coverage of the estimate by the measurements
    n_semesters: int
    source_data_points: int
    observed_dropout_range: tuple[float, float] | None = None
    clamped: bool = False
    mapping_status: str = "interpolated"
    candidate_base_rates: tuple[float, ...] = ()
    reference_population_size: int | None = None


# Permanent exits only. See docs/measurements/legacy/dropout-horizons.json.
LEGACY_CALIBRATION_DATA: tuple[CalibrationPoint, ...] = (
    CalibrationPoint(1, 0.01, 0.0212, 500, 5),
    CalibrationPoint(1, 0.025, 0.0268, 500, 5),
    CalibrationPoint(1, 0.05, 0.0544, 500, 5),
    CalibrationPoint(1, 0.075, 0.0804, 500, 5),
    CalibrationPoint(1, 0.1, 0.1052, 500, 5),
    CalibrationPoint(1, 0.2, 0.1812, 500, 5),
    CalibrationPoint(1, 0.3, 0.2488, 500, 5),
    CalibrationPoint(1, 0.4, 0.3008, 500, 5),
    CalibrationPoint(1, 0.46, 0.3228, 500, 5),
    CalibrationPoint(1, 0.5, 0.3376, 500, 5),
    CalibrationPoint(1, 0.6, 0.3668, 500, 5),
    CalibrationPoint(1, 0.7, 0.392, 500, 5),
    CalibrationPoint(1, 0.8, 0.4172, 500, 5),
    CalibrationPoint(1, 0.9, 0.43, 500, 5),
    CalibrationPoint(1, 0.95, 0.4308, 500, 5),
    CalibrationPoint(2, 0.01, 0.0548, 500, 5),
    CalibrationPoint(2, 0.025, 0.0708, 500, 5),
    CalibrationPoint(2, 0.05, 0.1412, 500, 5),
    CalibrationPoint(2, 0.075, 0.198, 500, 5),
    CalibrationPoint(2, 0.1, 0.2348, 500, 5),
    CalibrationPoint(2, 0.2, 0.3604, 500, 5),
    CalibrationPoint(2, 0.3, 0.4368, 500, 5),
    CalibrationPoint(2, 0.4, 0.478, 500, 5),
    CalibrationPoint(2, 0.46, 0.4952, 500, 5),
    CalibrationPoint(2, 0.5, 0.508, 500, 5),
    CalibrationPoint(2, 0.6, 0.532, 500, 5),
    CalibrationPoint(2, 0.7, 0.5544, 500, 5),
    CalibrationPoint(2, 0.8, 0.5684, 500, 5),
    CalibrationPoint(2, 0.9, 0.5856, 500, 5),
    CalibrationPoint(2, 0.95, 0.588, 500, 5),
    CalibrationPoint(3, 0.01, 0.1092, 500, 5),
    CalibrationPoint(3, 0.025, 0.1364, 500, 5),
    CalibrationPoint(3, 0.05, 0.2276, 500, 5),
    CalibrationPoint(3, 0.075, 0.3036, 500, 5),
    CalibrationPoint(3, 0.1, 0.3548, 500, 5),
    CalibrationPoint(3, 0.2, 0.4816, 500, 5),
    CalibrationPoint(3, 0.3, 0.5496, 500, 5),
    CalibrationPoint(3, 0.4, 0.578, 500, 5),
    CalibrationPoint(3, 0.46, 0.5852, 500, 5),
    CalibrationPoint(3, 0.5, 0.5948, 500, 5),
    CalibrationPoint(3, 0.6, 0.6144, 500, 5),
    CalibrationPoint(3, 0.7, 0.6256, 500, 5),
    CalibrationPoint(3, 0.8, 0.63, 500, 5),
    CalibrationPoint(3, 0.9, 0.6428, 500, 5),
    CalibrationPoint(3, 0.95, 0.6448, 500, 5),
    CalibrationPoint(4, 0.01, 0.1608, 500, 5),
    CalibrationPoint(4, 0.025, 0.1968, 500, 5),
    CalibrationPoint(4, 0.05, 0.3072, 500, 5),
    CalibrationPoint(4, 0.075, 0.3848, 500, 5),
    CalibrationPoint(4, 0.1, 0.4396, 500, 5),
    CalibrationPoint(4, 0.2, 0.55, 500, 5),
    CalibrationPoint(4, 0.3, 0.6052, 500, 5),
    CalibrationPoint(4, 0.4, 0.6232, 500, 5),
    CalibrationPoint(4, 0.46, 0.6324, 500, 5),
    CalibrationPoint(4, 0.5, 0.638, 500, 5),
    CalibrationPoint(4, 0.6, 0.6564, 500, 5),
    CalibrationPoint(4, 0.7, 0.6652, 500, 5),
    CalibrationPoint(4, 0.8, 0.6624, 500, 5),
    CalibrationPoint(4, 0.9, 0.6776, 500, 5),
    CalibrationPoint(4, 0.95, 0.676, 500, 5),
)


# Current non-enrollment at semester close. See docs/measurements/dropout-horizons.json.
CALIBRATION_DATA: tuple[CalibrationPoint, ...] = (
    CalibrationPoint(1, 0.01, 0.0168, 500, 5),
    CalibrationPoint(1, 0.025, 0.022, 500, 5),
    CalibrationPoint(1, 0.05, 0.0436, 500, 5),
    CalibrationPoint(1, 0.075, 0.0652, 500, 5),
    CalibrationPoint(1, 0.1, 0.0856, 500, 5),
    CalibrationPoint(1, 0.2, 0.1492, 500, 5),
    CalibrationPoint(1, 0.3, 0.2068, 500, 5),
    CalibrationPoint(1, 0.4, 0.2528, 500, 5),
    CalibrationPoint(1, 0.46, 0.2728, 500, 5),
    CalibrationPoint(1, 0.5, 0.2848, 500, 5),
    CalibrationPoint(1, 0.6, 0.3108, 500, 5),
    CalibrationPoint(1, 0.7, 0.3344, 500, 5),
    CalibrationPoint(1, 0.8, 0.3604, 500, 5),
    CalibrationPoint(1, 0.9, 0.3708, 500, 5),
    CalibrationPoint(1, 0.95, 0.3712, 500, 5),
    CalibrationPoint(2, 0.01, 0.0568, 500, 5),
    CalibrationPoint(2, 0.025, 0.078, 500, 5),
    CalibrationPoint(2, 0.05, 0.1524, 500, 5),
    CalibrationPoint(2, 0.075, 0.214, 500, 5),
    CalibrationPoint(2, 0.1, 0.2636, 500, 5),
    CalibrationPoint(2, 0.2, 0.3984, 500, 5),
    CalibrationPoint(2, 0.3, 0.4728, 500, 5),
    CalibrationPoint(2, 0.4, 0.518, 500, 5),
    CalibrationPoint(2, 0.46, 0.5384, 500, 5),
    CalibrationPoint(2, 0.5, 0.5496, 500, 5),
    CalibrationPoint(2, 0.6, 0.5812, 500, 5),
    CalibrationPoint(2, 0.7, 0.6068, 500, 5),
    CalibrationPoint(2, 0.8, 0.6228, 500, 5),
    CalibrationPoint(2, 0.9, 0.6356, 500, 5),
    CalibrationPoint(2, 0.95, 0.6356, 500, 5),
    CalibrationPoint(3, 0.01, 0.1072, 500, 5),
    CalibrationPoint(3, 0.025, 0.1428, 500, 5),
    CalibrationPoint(3, 0.05, 0.2508, 500, 5),
    CalibrationPoint(3, 0.075, 0.3356, 500, 5),
    CalibrationPoint(3, 0.1, 0.3932, 500, 5),
    CalibrationPoint(3, 0.2, 0.52, 500, 5),
    CalibrationPoint(3, 0.3, 0.5732, 500, 5),
    CalibrationPoint(3, 0.4, 0.5916, 500, 5),
    CalibrationPoint(3, 0.46, 0.606, 500, 5),
    CalibrationPoint(3, 0.5, 0.6156, 500, 5),
    CalibrationPoint(3, 0.6, 0.632, 500, 5),
    CalibrationPoint(3, 0.7, 0.6484, 500, 5),
    CalibrationPoint(3, 0.8, 0.6508, 500, 5),
    CalibrationPoint(3, 0.9, 0.656, 500, 5),
    CalibrationPoint(3, 0.95, 0.6576, 500, 5),
    CalibrationPoint(4, 0.01, 0.1676, 500, 5),
    CalibrationPoint(4, 0.025, 0.2116, 500, 5),
    CalibrationPoint(4, 0.05, 0.3348, 500, 5),
    CalibrationPoint(4, 0.075, 0.4248, 500, 5),
    CalibrationPoint(4, 0.1, 0.4768, 500, 5),
    CalibrationPoint(4, 0.2, 0.5672, 500, 5),
    CalibrationPoint(4, 0.3, 0.6024, 500, 5),
    CalibrationPoint(4, 0.4, 0.614, 500, 5),
    CalibrationPoint(4, 0.46, 0.6264, 500, 5),
    CalibrationPoint(4, 0.5, 0.6252, 500, 5),
    CalibrationPoint(4, 0.6, 0.6388, 500, 5),
    CalibrationPoint(4, 0.7, 0.6456, 500, 5),
    CalibrationPoint(4, 0.8, 0.6468, 500, 5),
    CalibrationPoint(4, 0.9, 0.652, 500, 5),
    CalibrationPoint(4, 0.95, 0.6524, 500, 5),
)


# Bounds for dropout_base_rate
_MIN_BASE_RATE = 0.01  # PersonaConfig's validated lower bound
_MAX_BASE_RATE = 1.0  # PersonaConfig's validated upper bound

# Grid points bracketing the region where all individual risks can be on
# the 0.02 floor. The actual end of the plateau depends on the cohort.
_RISK_FLOOR_SEGMENT = (0.010, 0.025)


class CalibrationMap:
    """Maps target dropout rates to simulation parameters.

    Uses piecewise linear interpolation between known calibration points.
    Interpolates only between adjacent base-rate measurements. Multiple matching
    segments or plateaus use the lowest candidate and report the ambiguity.
    Clamps to the closest observed mean outside the measured range.
    """

    def __init__(
        self, data: tuple[CalibrationPoint, ...] = CALIBRATION_DATA,
    ):
        self._data = data

    def estimate(
        self,
        target_dropout: float,
        n_semesters: int = 1,
    ) -> CalibrationEstimate:
        """Estimate dropout_base_rate for a target dropout rate.

        Args:
            target_dropout: Desired dropout rate (0.0–1.0), typically
                the midpoint of the researcher's target range.
            n_semesters: Number of semesters to simulate.

        Returns:
            CalibrationEstimate with estimated parameters and confidence.
        """
        if not 0.0 <= target_dropout <= 1.0:
            raise ValueError("target_dropout must be a finite value in [0, 1]")
        points = sorted(
            (p for p in self._data if p.n_semesters == n_semesters),
            key=lambda p: p.dropout_base_rate,
        )

        if len(points) < 2:
            raise ValueError(
                f"Insufficient calibration data for {n_semesters} semester(s): "
                "at least two matching points are required. Supply a measured "
                "CalibrationMap for this horizon, or run without target_dropout_range."
            )

        # 'high' describes interpolation coverage, not statistical confidence.
        min_observed = min(p.observed_dropout_rate for p in points)
        max_observed = max(p.observed_dropout_rate for p in points)
        clamped = target_dropout < min_observed or target_dropout > max_observed
        candidates = {p.dropout_base_rate for p in points
                      if p.observed_dropout_rate == target_dropout}
        exact_match = bool(candidates)
        for left, right in zip(points, points[1:]):
            lo, hi = sorted((left.observed_dropout_rate, right.observed_dropout_rate))
            if lo < target_dropout < hi:
                fraction = ((target_dropout - left.observed_dropout_rate)
                            / (right.observed_dropout_rate - left.observed_dropout_rate))
                candidates.add(left.dropout_base_rate + fraction * (
                    right.dropout_base_rate - left.dropout_base_rate
                ))

        if clamped:
            estimated_rate = min(points, key=lambda p: (
                abs(p.observed_dropout_rate - target_dropout), p.dropout_base_rate,
            )).dropout_base_rate
            mapping_status = "clamped"
        else:
            estimated_rate = min(candidates)
            if len(candidates) > 1:
                mapping_status = "multiple_matches"
            elif exact_match:
                mapping_status = "measured"
            elif _RISK_FLOOR_SEGMENT[0] < estimated_rate < _RISK_FLOOR_SEGMENT[1]:
                mapping_status = "risk_floor_interpolation"
            else:
                mapping_status = "interpolated"
        confidence = "high" if mapping_status in ("measured", "interpolated") else "low"

        if clamped:
            logger.warning(
                "Target dropout %.2f is outside calibrated range [%.2f, %.2f] "
                "for %d semester(s). Estimate may be unreliable.",
                target_dropout, min_observed, max_observed, n_semesters,
            )

        estimated_rate = max(_MIN_BASE_RATE, min(_MAX_BASE_RATE, estimated_rate))

        return CalibrationEstimate(
            estimated_dropout_base_rate=estimated_rate,
            validation_dropout_rate=target_dropout,
            validation_tolerance=0.0,  # use estimate_from_range() for range-based calls
            confidence=confidence,
            n_semesters=n_semesters,
            source_data_points=len(points),
            observed_dropout_range=(float(min_observed), float(max_observed)),
            clamped=clamped,
            mapping_status=mapping_status,
            candidate_base_rates=tuple(sorted(candidates)),
            reference_population_size=(points[0].n_students
                                       if len({p.n_students for p in points}) == 1 else None),
        )

    def estimate_from_range(
        self,
        target_range: tuple[float, float],
        n_semesters: int = 1,
    ) -> CalibrationEstimate:
        """Estimate parameters from a target dropout range.

        Uses the midpoint for base_rate estimation and half-width for
        validation tolerance.

        Args:
            target_range: (lower, upper) dropout rate bounds.
            n_semesters: Number of semesters to simulate.

        Returns:
            CalibrationEstimate with tolerance derived from range width.
        """
        lower, upper = target_range
        if not (0.0 < lower < upper < 1.0):
            raise ValueError(
                f"Target range ({lower}, {upper}) must satisfy 0 < lower < upper < 1"
            )

        midpoint = (lower + upper) / 2
        tolerance = (upper - lower) / 2

        result = self.estimate(midpoint, n_semesters)

        return replace(
            result,
            validation_tolerance=tolerance,
        )
