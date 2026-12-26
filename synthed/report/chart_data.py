"""Values the report and the dashboard draw their charts from.

A pipeline report carries exact counts of the simulated values: dropouts per
week, and histograms of age, final engagement and cumulative GPA. Charts are
drawn from those. A report written before these counts were recorded holds
only a mean and a standard deviation; a chart of it is a normal curve shaped
from those two numbers and is marked ``approximate``. Where a report holds
neither, nothing is drawn and ``reason`` says why.

This module needs neither plotly nor a browser.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

import numpy as np
from scipy import stats

from ..utils.histogram import histogram_midpoints

NO_DATA = "no_data"            # the run has no such observation
NOT_RECORDED = "not_recorded"  # the report does not hold what the chart needs

ENROLLMENT_COLUMNS = (
    "Semester", "Enrolled", "Not registered", "Withdrawn", "Removed",
    "Returned", "Current dropout", "Ever left",
)
ENROLLMENT_NOTE = (
    "Current dropout counts everyone outside enrollment at semester close. "
    "Both percentages use the starting cohort. Returns are events and can overlap a withdrawal. "
    "Dropout timing covers only current non-enrollees with an observed withdrawal week."
)

# Lowest standard deviations a normal approximation is drawn with: a drawing
# floor for reports that record a near-zero spread, not model parameters.
_MIN_APPROX_ENGAGEMENT_STD = 0.01
_MIN_APPROX_AGE_STD = 1.0
_MIN_APPROX_DROPOUT_WEEK_STD = 2.0
# Share of the normal curve that must lie inside the weeks of the run before a
# dropout timeline is approximated from it; a drawing rule, not a model parameter.
_MIN_APPROX_MASS_INSIDE = 0.5
# Longest run and largest sample a chart is prepared for: operational limits
# against a damaged or hostile report, far above any run.
MAX_RUN_WEEKS = 10_000
MAX_APPROX_SAMPLE = 10_000_000
# Range the approximated values are clipped to (ages in years, engagement).
_APPROX_AGE_RANGE = (18, 65)
_APPROX_ENGAGEMENT_RANGE = (0.01, 0.99)


@dataclass(frozen=True)
class ChartValues:
    """What one chart is drawn from.

    ``values`` is empty when nothing can be drawn; ``reason`` is then
    ``NO_DATA`` or ``NOT_RECORDED``. ``approximate`` is true when the values
    are shaped from a mean and a standard deviation instead of counted.
    ``mean`` and ``median`` are the report's own statistics where it has them.
    """

    values: list[float] = field(default_factory=list)
    approximate: bool = False
    reason: str = ""
    mean: float | None = None
    median: float | None = None


def _number(value: Any) -> float | None:
    """Return a finite number as it is, and None for anything else."""
    if isinstance(value, bool) or not isinstance(value, (int, float, np.integer, np.floating)):
        return None
    return float(value) if math.isfinite(value) else None


def _count(value: Any) -> int | None:
    """Return a non-negative whole number, and None for anything else."""
    if isinstance(value, bool) or not isinstance(value, (int, np.integer)) or value < 0:
        return None
    return int(value)


def semester_count(report: Mapping[str, Any]) -> int | None:
    """Number of semesters of the run, or None when the report does not say.

    A report records it in its configuration. One written before that lists
    its semesters in ``semester_summary`` when it has more than one; without
    either the number is unknown and is not assumed.
    """
    configured = _count((report.get("config") or {}).get("n_semesters"))
    if configured:
        return configured
    per_semester = report.get("semester_summary")
    if isinstance(per_semester, (list, tuple)) and per_semester:
        return len(per_semester)
    return None


def run_weeks(report: Mapping[str, Any]) -> int | None:
    """Weeks of the whole run: the length of one semester times their number.

    A report that does not say how many semesters it has is read as one
    semester, which is how its own charts were drawn. None without a
    semester length.
    """
    weeks = _count((report.get("config") or {}).get("semester_weeks"))
    if not weeks:
        return None
    return weeks * (semester_count(report) or 1)


def enrollment_terms(report: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Get the recorded semester-end statuses. Legacy summaries count exits instead."""
    if not (report.get("config") or {}).get("model_enrollment"):
        return []
    rows = report.get("semester_summary")
    if not rows or len(rows) != semester_count(report):
        raise ValueError("model_enrollment requires a semester_summary row for each semester")
    return rows


def enrollment_cells(row: Mapping[str, Any]) -> tuple[str, ...]:
    """Format the same counts and cohort percentages for HTML and the dashboard."""
    return (
        *(str(row[key]) for key in ("semester", "enrolled", "not_registered", "withdrawn", "removed", "returned")),
        f"{row['dropouts']} ({row['dropout_rate']:.1%})",
        f"{row['ever_left']} ({row['ever_left_rate']:.1%})",
    )


def weekly_dropouts(report: Mapping[str, Any]) -> ChartValues:
    """Dropouts of every week of the run, week 1 first.

    The counts cover the whole run, so the list is as long as the run even
    when the last dropout is earlier, and no dropout lies outside it.
    """
    if enrollment_terms(report):
        # Missed registrations have no week and a return can lower the rate.
        return ChartValues(reason=NOT_RECORDED)
    sim = report.get("simulation_summary") or {}
    horizon = run_weeks(report)
    recorded = sim.get("dropouts_by_week")
    if recorded is not None:
        if not isinstance(recorded, (list, tuple)) or any(_count(c) is None for c in recorded):
            raise ValueError("dropouts_by_week must be a list of non-negative integers")
        weekly = [int(c) for c in recorded]
        dropouts = _count(sim.get("dropout_count"))
        if dropouts is not None and dropouts != sum(weekly):
            # Some dropouts have no week, so the weekly counts are not the run's.
            return ChartValues(reason=NOT_RECORDED)
        if max(len(weekly), horizon or 0) > MAX_RUN_WEEKS:
            raise ValueError(f"a run of more than {MAX_RUN_WEEKS} weeks cannot be charted")
        weekly += [0] * ((horizon or 0) - len(weekly))
        # With students in the run, no dropout is an observation: zero in every week.
        observed = sum(weekly) or _count(sim.get("total_students"))
        return ChartValues(values=weekly) if weekly and observed else ChartValues(reason=NO_DATA)

    dropouts = _count(sim.get("dropout_count"))
    if dropouts == 0:
        return ChartValues(reason=NO_DATA)
    mean, std = _number(sim.get("mean_dropout_week")), _number(sim.get("std_dropout_week"))
    if not dropouts or mean is None or std is None or not horizon:
        return ChartValues(reason=NOT_RECORDED)
    if horizon > MAX_RUN_WEEKS:
        raise ValueError(f"a run of more than {MAX_RUN_WEEKS} weeks cannot be charted")
    weekly = approximate_weekly_dropouts(dropouts, mean, std, horizon)
    if not sum(weekly):
        # The recorded mean week lies outside the weeks this report describes.
        return ChartValues(reason=NOT_RECORDED)
    return ChartValues(values=weekly, approximate=True)


def approximate_weekly_dropouts(
    dropout_count: int,
    mean_week: float,
    std_week: float,
    total_weeks: int,
) -> list[int]:
    """Spread a dropout count over the weeks along a normal curve.

    Used for a report that holds only the mean and standard deviation of the
    dropout week. The part of the curve inside weeks 1 to ``total_weeks`` is
    scaled to the full count, so the result is a rough shape, not the weekly
    counts of the run. All zeros when less than half of the curve lies inside
    the weeks, because the mean then describes a longer run than the weeks do.
    """
    spread = max(std_week, _MIN_APPROX_DROPOUT_WEEK_STD)
    edges = np.arange(total_weeks + 1) + 0.5
    mass = np.diff(stats.norm.cdf(edges, loc=mean_week, scale=spread))
    inside = float(mass.sum())
    if inside < _MIN_APPROX_MASS_INSIDE:
        return [0] * total_weeks
    exact = mass / inside * dropout_count
    weekly = np.floor(exact).astype(int)
    # Largest remainders first, so the weeks add up to the dropout count.
    remainder_order = np.argsort(-(exact - weekly), kind="stable")
    weekly[remainder_order[: dropout_count - int(weekly.sum())]] += 1
    return [int(w) for w in weekly]


def final_engagements(report: Mapping[str, Any]) -> ChartValues:
    """Final-week engagement of the retained students."""
    sim = report.get("simulation_summary") or {}
    mean = _number(sim.get("mean_final_engagement"))
    histogram = sim.get("final_engagement_histogram")
    if histogram is not None:
        values = histogram_midpoints(histogram)
        if not values:
            return ChartValues(reason=NO_DATA)
        return ChartValues(values=values, mean=mean,
                           median=_number(sim.get("median_final_engagement")))

    std, retained = _number(sim.get("std_final_engagement")), _count(sim.get("retained_students"))
    if retained == 0:
        return ChartValues(reason=NO_DATA)
    if mean is None or std is None or not retained:
        return ChartValues(reason=NOT_RECORDED)
    if retained > MAX_APPROX_SAMPLE:
        raise ValueError(f"more than {MAX_APPROX_SAMPLE} students cannot be charted")
    rng = np.random.default_rng(0)
    values = np.clip(
        rng.normal(mean, max(std, _MIN_APPROX_ENGAGEMENT_STD), retained),
        *_APPROX_ENGAGEMENT_RANGE,
    ).tolist()
    return ChartValues(values=values, approximate=True, mean=mean)


def final_gpas(report: Mapping[str, Any]) -> ChartValues:
    """Cumulative GPA of the students that have a graded item.

    A report without the histogram has no recorded spread of the GPA, so
    nothing is drawn for it.
    """
    sim = report.get("simulation_summary") or {}
    histogram = sim.get("final_gpa_histogram")
    if histogram is None:
        return ChartValues(reason=NOT_RECORDED)
    values = histogram_midpoints(histogram)
    if not values:
        return ChartValues(reason=NO_DATA)
    return ChartValues(values=values)


def ages(population_summary: Mapping[str, Any]) -> ChartValues:
    """Ages of the generated students, in years."""
    mean = _number(population_summary.get("age_mean"))
    histogram = population_summary.get("age_histogram")
    if histogram is not None:
        values = histogram_midpoints(histogram)
        if not values:
            return ChartValues(reason=NO_DATA)
        return ChartValues(values=values, mean=mean)

    std, n = _number(population_summary.get("age_std")), _count(population_summary.get("total_students"))
    if n == 0:
        return ChartValues(reason=NO_DATA)
    if mean is None or std is None or not n:
        return ChartValues(reason=NOT_RECORDED)
    if n > MAX_APPROX_SAMPLE:
        raise ValueError(f"more than {MAX_APPROX_SAMPLE} students cannot be charted")
    rng = np.random.default_rng(0)
    values = np.clip(rng.normal(mean, max(std, _MIN_APPROX_AGE_STD), n), *_APPROX_AGE_RANGE).tolist()
    return ChartValues(values=values, approximate=True, mean=mean)
