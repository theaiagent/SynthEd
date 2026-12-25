"""Shared coverage semantics for modern and historical validation reports.

A report states how many checks passed, failed and could not be assessed, in
total and per validation level. It gives no letter grade: the checks are of
different kinds (a null hypothesis that was not rejected, a relationship of
the expected sign that is significant, a fixed heuristic), and an unweighted
share of them has no sourced cut-off.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

import numpy as np


def result_status(row: Mapping[str, Any]) -> str:
    """Read a result status without treating unassessed rows as failures."""
    passed = row.get("passed", False)
    if isinstance(passed, np.bool_):
        passed = bool(passed)
    if not isinstance(passed, bool):
        raise TypeError("Validation passed flag must be bool")
    status = row.get("status")
    if status is None:
        return "passed" if passed else "failed"
    if status not in {"passed", "failed", "not_assessed"}:
        raise ValueError(f"Unknown validation status: {status!r}")
    if passed != (status == "passed"):
        raise ValueError("Validation status and passed flag disagree")
    return status


# Validation levels in the order the validator runs them.
LEVEL_NAMES: dict[int, str] = {
    1: "Marginal distributions",
    2: "Correlation structure",
    3: "Temporal coherence",
    4: "Privacy",
    5: "Backstory",
}


def _count_statuses(statuses: Sequence[str]) -> dict[str, int]:
    passed, failed = statuses.count("passed"), statuses.count("failed")
    return {"total_tests": len(statuses), "assessed_tests": passed + failed,
            "passed": passed, "failed": failed,
            "not_assessed": statuses.count("not_assessed")}


def _row_level(row: Mapping[str, Any]) -> int | None:
    """Read a row's validation level; rows of older reports have none."""
    level = row.get("level")
    if level is None:
        return None
    if isinstance(level, bool) or not isinstance(level, int) or level not in LEVEL_NAMES:
        raise ValueError(f"Unknown validation level: {level!r}")
    return level


def summarize_results(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Count passed, failed and unassessed rows, in total and per level.

    ``by_level`` has one entry per level that has rows, in level order. Rows
    without a level (reports written before levels were recorded) are in the
    totals only, so ``by_level`` is empty for such a report. ``pass_rate`` is
    passed over assessed, and ``None`` when no row was assessed.
    """
    statuses = [result_status(row) for row in rows]
    counts = _count_statuses(statuses)
    assessed = counts["assessed_tests"]
    levels = [_row_level(row) for row in rows]
    by_level = [
        {"level": level, "name": LEVEL_NAMES[level],
         **_count_statuses([s for s, row_level in zip(statuses, levels) if row_level == level])}
        for level in LEVEL_NAMES if level in levels
    ]
    return {**counts,
            "pass_rate": counts["passed"] / assessed if assessed else None,
            "by_level": by_level,
            "assessment_complete": counts["not_assessed"] == 0}


def validation_summary(validation: Mapping[str, Any]) -> dict[str, Any]:
    """Normalize coverage while preserving summary-only historical reports."""
    rows = validation.get("results")
    if isinstance(rows, (list, tuple)):
        return summarize_results(rows)
    summary = dict(validation.get("summary") or {})
    if not summary:
        return summarize_results([])
    summary.setdefault("assessed_tests", summary.get("total_tests", 0))
    summary.setdefault("not_assessed", 0)
    summary.setdefault("assessment_complete", summary["not_assessed"] == 0)
    summary.setdefault("by_level", [])
    # A letter grade of an older report is not carried on: see the module docstring.
    summary.pop("overall_quality", None)
    return summary
