"""Exact binned counts of a sample, for charts drawn from a report."""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping
from numbers import Integral, Real
from typing import Any

import numpy as np


def value_histogram(
    values: Iterable[float],
    bin_width: float,
    lower: float = 0.0,
    upper: float | None = None,
) -> dict[str, Any]:
    """Count values in equal bins, so a chart can show them without the values.

    Bin ``i`` covers ``[lower + i * bin_width, lower + (i + 1) * bin_width)``.
    ``upper`` is the top of the scale: a value exactly there is counted in the
    bin below it instead of opening a bin of its own. ``counts`` starts at the
    first occupied bin, whose left edge is ``start``, and ends at the last
    occupied one; it is empty when there are no values. The counts add up to
    the number of values, so nothing is dropped or estimated, and a value
    outside ``lower`` to ``upper`` is counted in the bin where it lies.

    Raises
    ------
    ValueError
        If the bin width is not positive and finite, or a value is not finite.
    """
    if not math.isfinite(bin_width) or bin_width <= 0:
        raise ValueError(f"bin_width must be positive and finite, got {bin_width!r}")
    data = np.asarray(list(values), dtype=float)
    if data.size == 0:
        return {"bin_width": bin_width, "start": lower, "counts": []}
    if not np.all(np.isfinite(data)):
        raise ValueError("histogram values must be finite")
    # The small shift keeps a value on a bin edge, such as 0.3 with width 0.1,
    # in the bin that starts there in spite of binary rounding.
    indices = np.floor((data - lower) / bin_width + 1e-9).astype(int)
    if upper is not None:
        top = math.floor((upper - lower) / bin_width + 1e-9)
        indices[(indices == top) & (data <= upper)] = max(top - 1, 0)
    first = int(indices.min())
    counts = np.bincount(indices - first)
    return {
        "bin_width": bin_width,
        "start": round(lower + first * bin_width, 10),
        "counts": [int(c) for c in counts],
    }


# Most values one histogram may stand for when it is expanded for a chart: an
# operational limit against a damaged or hostile report, far above any run.
MAX_HISTOGRAM_TOTAL = 10_000_000


def histogram_midpoints(histogram: Mapping[str, Any]) -> list[float]:
    """Give each counted value of a :func:`value_histogram` its bin midpoint.

    The result has one entry per counted value, so its length is the sample
    size and every value is within half a bin width of the original.

    Raises
    ------
    ValueError
        If the histogram is not of the form :func:`value_histogram` returns,
        or counts more than ``MAX_HISTOGRAM_TOTAL`` values.
    """
    try:
        width, start, counts = histogram["bin_width"], histogram["start"], histogram["counts"]
    except (KeyError, TypeError) as exc:
        raise ValueError("histogram needs bin_width, start and counts") from exc
    if any(isinstance(v, bool) or not isinstance(v, Real) or not math.isfinite(v) for v in (width, start)):
        raise ValueError("histogram bin_width and start must be finite numbers")
    if width <= 0:
        raise ValueError("histogram bin_width must be positive")
    if not isinstance(counts, (list, tuple)) or any(
        isinstance(c, bool) or not isinstance(c, Integral) or c < 0 for c in counts
    ):
        raise ValueError("histogram counts must be non-negative integers")
    if sum(counts) > MAX_HISTOGRAM_TOTAL:
        raise ValueError(f"histogram counts more than {MAX_HISTOGRAM_TOTAL} values")
    return [
        round(float(start) + (i + 0.5) * float(width), 10)
        for i, count in enumerate(counts) for _ in range(int(count))
    ]
