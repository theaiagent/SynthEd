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
    # 1-semester cumulative dropout (mean across seeds)
    CalibrationPoint(1, 0.010, 0.0216, 500, 5),
    CalibrationPoint(1, 0.025, 0.0300, 500, 5),
    CalibrationPoint(1, 0.050, 0.0528, 500, 5),
    CalibrationPoint(1, 0.075, 0.0760, 500, 5),
    CalibrationPoint(1, 0.100, 0.0916, 500, 5),
    CalibrationPoint(1, 0.200, 0.1580, 500, 5),
    CalibrationPoint(1, 0.300, 0.2140, 500, 5),
    CalibrationPoint(1, 0.400, 0.2600, 500, 5),
    CalibrationPoint(1, 0.460, 0.2820, 500, 5),
    CalibrationPoint(1, 0.500, 0.2964, 500, 5),
    CalibrationPoint(1, 0.600, 0.3184, 500, 5),
    CalibrationPoint(1, 0.700, 0.3400, 500, 5),
    CalibrationPoint(1, 0.800, 0.3564, 500, 5),
    CalibrationPoint(1, 0.900, 0.3608, 500, 5),
    CalibrationPoint(1, 0.950, 0.3616, 500, 5),
    # 2-semester cumulative dropout (mean across seeds)
    CalibrationPoint(2, 0.010, 0.0736, 500, 5),
    CalibrationPoint(2, 0.025, 0.0972, 500, 5),
    CalibrationPoint(2, 0.050, 0.1660, 500, 5),
    CalibrationPoint(2, 0.075, 0.2224, 500, 5),
    CalibrationPoint(2, 0.100, 0.2720, 500, 5),
    CalibrationPoint(2, 0.200, 0.4036, 500, 5),
    CalibrationPoint(2, 0.300, 0.4724, 500, 5),
    CalibrationPoint(2, 0.400, 0.5172, 500, 5),
    CalibrationPoint(2, 0.460, 0.5412, 500, 5),
    CalibrationPoint(2, 0.500, 0.5496, 500, 5),
    CalibrationPoint(2, 0.600, 0.5708, 500, 5),
    CalibrationPoint(2, 0.700, 0.5844, 500, 5),
    CalibrationPoint(2, 0.800, 0.6004, 500, 5),
    CalibrationPoint(2, 0.900, 0.6072, 500, 5),
    CalibrationPoint(2, 0.950, 0.6096, 500, 5),
    # 3-semester cumulative dropout (mean across seeds)
    CalibrationPoint(3, 0.010, 0.1376, 500, 5),
    CalibrationPoint(3, 0.025, 0.1732, 500, 5),
    CalibrationPoint(3, 0.050, 0.2800, 500, 5),
    CalibrationPoint(3, 0.075, 0.3584, 500, 5),
    CalibrationPoint(3, 0.100, 0.4284, 500, 5),
    CalibrationPoint(3, 0.200, 0.5708, 500, 5),
    CalibrationPoint(3, 0.300, 0.6288, 500, 5),
    CalibrationPoint(3, 0.400, 0.6620, 500, 5),
    CalibrationPoint(3, 0.460, 0.6764, 500, 5),
    CalibrationPoint(3, 0.500, 0.6848, 500, 5),
    CalibrationPoint(3, 0.600, 0.6996, 500, 5),
    CalibrationPoint(3, 0.700, 0.7108, 500, 5),
    CalibrationPoint(3, 0.800, 0.7192, 500, 5),
    CalibrationPoint(3, 0.900, 0.7248, 500, 5),
    CalibrationPoint(3, 0.950, 0.7248, 500, 5),
    # 4-semester cumulative dropout (mean across seeds)
    CalibrationPoint(4, 0.010, 0.2116, 500, 5),
    CalibrationPoint(4, 0.025, 0.2624, 500, 5),
    CalibrationPoint(4, 0.050, 0.4040, 500, 5),
    CalibrationPoint(4, 0.075, 0.4876, 500, 5),
    CalibrationPoint(4, 0.100, 0.5552, 500, 5),
    CalibrationPoint(4, 0.200, 0.6796, 500, 5),
    CalibrationPoint(4, 0.300, 0.7244, 500, 5),
    CalibrationPoint(4, 0.400, 0.7444, 500, 5),
    CalibrationPoint(4, 0.460, 0.7540, 500, 5),
    CalibrationPoint(4, 0.500, 0.7600, 500, 5),
    CalibrationPoint(4, 0.600, 0.7728, 500, 5),
    CalibrationPoint(4, 0.700, 0.7796, 500, 5),
    CalibrationPoint(4, 0.800, 0.7832, 500, 5),
    CalibrationPoint(4, 0.900, 0.7852, 500, 5),
    CalibrationPoint(4, 0.950, 0.7892, 500, 5),
)


# Current non-enrollment at semester close. See docs/measurements/dropout-horizons.json.
CALIBRATION_DATA: tuple[CalibrationPoint, ...] = (
    CalibrationPoint(1, 0.01, 0.0244, 500, 5),
    CalibrationPoint(1, 0.025, 0.0316, 500, 5),
    CalibrationPoint(1, 0.05, 0.0616, 500, 5),
    CalibrationPoint(1, 0.075, 0.0936, 500, 5),
    CalibrationPoint(1, 0.1, 0.1196, 500, 5),
    CalibrationPoint(1, 0.2, 0.2056, 500, 5),
    CalibrationPoint(1, 0.3, 0.2752, 500, 5),
    CalibrationPoint(1, 0.4, 0.3312, 500, 5),
    CalibrationPoint(1, 0.46, 0.3552, 500, 5),
    CalibrationPoint(1, 0.5, 0.3676, 500, 5),
    CalibrationPoint(1, 0.6, 0.4, 500, 5),
    CalibrationPoint(1, 0.7, 0.4252, 500, 5),
    CalibrationPoint(1, 0.8, 0.4496, 500, 5),
    CalibrationPoint(1, 0.9, 0.4616, 500, 5),
    CalibrationPoint(1, 0.95, 0.4628, 500, 5),
    CalibrationPoint(2, 0.01, 0.6892, 500, 5),
    CalibrationPoint(2, 0.025, 0.6896, 500, 5),
    CalibrationPoint(2, 0.05, 0.6936, 500, 5),
    CalibrationPoint(2, 0.075, 0.6976, 500, 5),
    CalibrationPoint(2, 0.1, 0.7032, 500, 5),
    CalibrationPoint(2, 0.2, 0.7196, 500, 5),
    CalibrationPoint(2, 0.3, 0.7332, 500, 5),
    CalibrationPoint(2, 0.4, 0.7488, 500, 5),
    CalibrationPoint(2, 0.46, 0.7556, 500, 5),
    CalibrationPoint(2, 0.5, 0.758, 500, 5),
    CalibrationPoint(2, 0.6, 0.7684, 500, 5),
    CalibrationPoint(2, 0.7, 0.7776, 500, 5),
    CalibrationPoint(2, 0.8, 0.784, 500, 5),
    CalibrationPoint(2, 0.9, 0.7888, 500, 5),
    CalibrationPoint(2, 0.95, 0.7944, 500, 5),
    CalibrationPoint(3, 0.01, 0.8032, 500, 5),
    CalibrationPoint(3, 0.025, 0.8052, 500, 5),
    CalibrationPoint(3, 0.05, 0.8104, 500, 5),
    CalibrationPoint(3, 0.075, 0.8156, 500, 5),
    CalibrationPoint(3, 0.1, 0.8204, 500, 5),
    CalibrationPoint(3, 0.2, 0.8348, 500, 5),
    CalibrationPoint(3, 0.3, 0.8484, 500, 5),
    CalibrationPoint(3, 0.4, 0.8556, 500, 5),
    CalibrationPoint(3, 0.46, 0.8596, 500, 5),
    CalibrationPoint(3, 0.5, 0.8596, 500, 5),
    CalibrationPoint(3, 0.6, 0.8652, 500, 5),
    CalibrationPoint(3, 0.7, 0.8712, 500, 5),
    CalibrationPoint(3, 0.8, 0.8776, 500, 5),
    CalibrationPoint(3, 0.9, 0.8792, 500, 5),
    CalibrationPoint(3, 0.95, 0.8796, 500, 5),
    CalibrationPoint(4, 0.01, 0.826, 500, 5),
    CalibrationPoint(4, 0.025, 0.8264, 500, 5),
    CalibrationPoint(4, 0.05, 0.8316, 500, 5),
    CalibrationPoint(4, 0.075, 0.8372, 500, 5),
    CalibrationPoint(4, 0.1, 0.8432, 500, 5),
    CalibrationPoint(4, 0.2, 0.8588, 500, 5),
    CalibrationPoint(4, 0.3, 0.8688, 500, 5),
    CalibrationPoint(4, 0.4, 0.8788, 500, 5),
    CalibrationPoint(4, 0.46, 0.8816, 500, 5),
    CalibrationPoint(4, 0.5, 0.8864, 500, 5),
    CalibrationPoint(4, 0.6, 0.8908, 500, 5),
    CalibrationPoint(4, 0.7, 0.898, 500, 5),
    CalibrationPoint(4, 0.8, 0.9, 500, 5),
    CalibrationPoint(4, 0.9, 0.9028, 500, 5),
    CalibrationPoint(4, 0.95, 0.9036, 500, 5),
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
