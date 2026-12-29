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
    CalibrationPoint(1, 0.01, 0.0284, 500, 5),
    CalibrationPoint(1, 0.025, 0.0372, 500, 5),
    CalibrationPoint(1, 0.05, 0.0728, 500, 5),
    CalibrationPoint(1, 0.075, 0.1096, 500, 5),
    CalibrationPoint(1, 0.1, 0.1392, 500, 5),
    CalibrationPoint(1, 0.2, 0.2348, 500, 5),
    CalibrationPoint(1, 0.3, 0.3112, 500, 5),
    CalibrationPoint(1, 0.4, 0.3712, 500, 5),
    CalibrationPoint(1, 0.46, 0.3964, 500, 5),
    CalibrationPoint(1, 0.5, 0.4096, 500, 5),
    CalibrationPoint(1, 0.6, 0.4448, 500, 5),
    CalibrationPoint(1, 0.7, 0.4716, 500, 5),
    CalibrationPoint(1, 0.8, 0.4948, 500, 5),
    CalibrationPoint(1, 0.9, 0.5096, 500, 5),
    CalibrationPoint(1, 0.95, 0.5104, 500, 5),
    CalibrationPoint(2, 0.01, 0.0832, 500, 5),
    CalibrationPoint(2, 0.025, 0.1116, 500, 5),
    CalibrationPoint(2, 0.05, 0.2064, 500, 5),
    CalibrationPoint(2, 0.075, 0.2804, 500, 5),
    CalibrationPoint(2, 0.1, 0.336, 500, 5),
    CalibrationPoint(2, 0.2, 0.4952, 500, 5),
    CalibrationPoint(2, 0.3, 0.5764, 500, 5),
    CalibrationPoint(2, 0.4, 0.6304, 500, 5),
    CalibrationPoint(2, 0.46, 0.6484, 500, 5),
    CalibrationPoint(2, 0.5, 0.6584, 500, 5),
    CalibrationPoint(2, 0.6, 0.6828, 500, 5),
    CalibrationPoint(2, 0.7, 0.7024, 500, 5),
    CalibrationPoint(2, 0.8, 0.7228, 500, 5),
    CalibrationPoint(2, 0.9, 0.7308, 500, 5),
    CalibrationPoint(2, 0.95, 0.734, 500, 5),
    CalibrationPoint(3, 0.01, 0.1712, 500, 5),
    CalibrationPoint(3, 0.025, 0.2176, 500, 5),
    CalibrationPoint(3, 0.05, 0.3536, 500, 5),
    CalibrationPoint(3, 0.075, 0.4468, 500, 5),
    CalibrationPoint(3, 0.1, 0.5196, 500, 5),
    CalibrationPoint(3, 0.2, 0.6704, 500, 5),
    CalibrationPoint(3, 0.3, 0.732, 500, 5),
    CalibrationPoint(3, 0.4, 0.7668, 500, 5),
    CalibrationPoint(3, 0.46, 0.7796, 500, 5),
    CalibrationPoint(3, 0.5, 0.7876, 500, 5),
    CalibrationPoint(3, 0.6, 0.7972, 500, 5),
    CalibrationPoint(3, 0.7, 0.8084, 500, 5),
    CalibrationPoint(3, 0.8, 0.82, 500, 5),
    CalibrationPoint(3, 0.9, 0.8256, 500, 5),
    CalibrationPoint(3, 0.95, 0.8268, 500, 5),
    CalibrationPoint(4, 0.01, 0.2492, 500, 5),
    CalibrationPoint(4, 0.025, 0.3108, 500, 5),
    CalibrationPoint(4, 0.05, 0.4784, 500, 5),
    CalibrationPoint(4, 0.075, 0.5708, 500, 5),
    CalibrationPoint(4, 0.1, 0.64, 500, 5),
    CalibrationPoint(4, 0.2, 0.768, 500, 5),
    CalibrationPoint(4, 0.3, 0.81, 500, 5),
    CalibrationPoint(4, 0.4, 0.8332, 500, 5),
    CalibrationPoint(4, 0.46, 0.84, 500, 5),
    CalibrationPoint(4, 0.5, 0.8432, 500, 5),
    CalibrationPoint(4, 0.6, 0.8504, 500, 5),
    CalibrationPoint(4, 0.7, 0.8556, 500, 5),
    CalibrationPoint(4, 0.8, 0.8656, 500, 5),
    CalibrationPoint(4, 0.9, 0.8672, 500, 5),
    CalibrationPoint(4, 0.95, 0.8668, 500, 5),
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
    CalibrationPoint(2, 0.01, 0.686, 500, 5),
    CalibrationPoint(2, 0.025, 0.686, 500, 5),
    CalibrationPoint(2, 0.05, 0.6892, 500, 5),
    CalibrationPoint(2, 0.075, 0.6928, 500, 5),
    CalibrationPoint(2, 0.1, 0.6964, 500, 5),
    CalibrationPoint(2, 0.2, 0.7088, 500, 5),
    CalibrationPoint(2, 0.3, 0.716, 500, 5),
    CalibrationPoint(2, 0.4, 0.7248, 500, 5),
    CalibrationPoint(2, 0.46, 0.73, 500, 5),
    CalibrationPoint(2, 0.5, 0.732, 500, 5),
    CalibrationPoint(2, 0.6, 0.7384, 500, 5),
    CalibrationPoint(2, 0.7, 0.7436, 500, 5),
    CalibrationPoint(2, 0.8, 0.7504, 500, 5),
    CalibrationPoint(2, 0.9, 0.7528, 500, 5),
    CalibrationPoint(2, 0.95, 0.756, 500, 5),
    CalibrationPoint(3, 0.01, 0.7536, 500, 5),
    CalibrationPoint(3, 0.025, 0.7544, 500, 5),
    CalibrationPoint(3, 0.05, 0.7572, 500, 5),
    CalibrationPoint(3, 0.075, 0.7612, 500, 5),
    CalibrationPoint(3, 0.1, 0.7644, 500, 5),
    CalibrationPoint(3, 0.2, 0.774, 500, 5),
    CalibrationPoint(3, 0.3, 0.7856, 500, 5),
    CalibrationPoint(3, 0.4, 0.7912, 500, 5),
    CalibrationPoint(3, 0.46, 0.796, 500, 5),
    CalibrationPoint(3, 0.5, 0.7988, 500, 5),
    CalibrationPoint(3, 0.6, 0.8064, 500, 5),
    CalibrationPoint(3, 0.7, 0.8104, 500, 5),
    CalibrationPoint(3, 0.8, 0.814, 500, 5),
    CalibrationPoint(3, 0.9, 0.8184, 500, 5),
    CalibrationPoint(3, 0.95, 0.8192, 500, 5),
    CalibrationPoint(4, 0.01, 0.7808, 500, 5),
    CalibrationPoint(4, 0.025, 0.78, 500, 5),
    CalibrationPoint(4, 0.05, 0.7852, 500, 5),
    CalibrationPoint(4, 0.075, 0.7904, 500, 5),
    CalibrationPoint(4, 0.1, 0.796, 500, 5),
    CalibrationPoint(4, 0.2, 0.8068, 500, 5),
    CalibrationPoint(4, 0.3, 0.8136, 500, 5),
    CalibrationPoint(4, 0.4, 0.824, 500, 5),
    CalibrationPoint(4, 0.46, 0.8292, 500, 5),
    CalibrationPoint(4, 0.5, 0.8312, 500, 5),
    CalibrationPoint(4, 0.6, 0.8364, 500, 5),
    CalibrationPoint(4, 0.7, 0.8428, 500, 5),
    CalibrationPoint(4, 0.8, 0.8508, 500, 5),
    CalibrationPoint(4, 0.9, 0.8556, 500, 5),
    CalibrationPoint(4, 0.95, 0.856, 500, 5),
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
