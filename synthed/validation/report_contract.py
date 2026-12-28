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


def display_reference(row: Mapping[str, Any]) -> float | str | None:
    """Show the expected sign when a correlation has no numeric benchmark."""
    reference = row.get("reference")
    if reference is not None:
        return reference
    direction = row.get("expected_direction")
    if isinstance(direction, str):
        return {"negative": "r < 0", "positive": "r > 0"}.get(direction)
    return None


def show_result_details(row: Mapping[str, Any]) -> bool:
    """Keep missing-data reasons and scope restrictions visible."""
    return (row.get("status") == "not_assessed" or "enrollment_scope" in row
            or row.get("test") in ("age_distribution", "gpa_distribution"))


def describe_enrollment_checks(report: dict, outcomes: Sequence[dict], semesters: int, *,
                               range_requested: bool = False) -> None:
    """Explain the changed groups without changing any reference or pass decision."""
    absent = [o for o in outcomes if o["has_dropped_out"]]
    timed = sum(o["dropout_week"] is not None for o in absent)
    note = (
        f"Dropout counts everyone outside enrollment at the end of semester {semesters} "
        f"({len(absent)} of {len(outcomes)})."
    )
    if range_requested:
        note += " The dropout check uses the requested target range. This is not independent validation."
    else:
        note += " The unchanged reference was not validated for this definition."
        if semesters > 1:
            note += " The default single-term reference does not match this multi-term horizon."
    report["enrollment_note"] = note
    binary = "Uses current non-enrollment for each student with a complete pair."
    scope = {
        "dropout_rate": note,
        "tinto_conscientiousness_dropout": binary,
        "bean_metzner_financial_stress_dropout": binary,
        "gpa_dropout_correlation": binary + " Only students with a GPA enter this check.",
        "engagement_trajectory_divergence": (
            "Groups use current enrollment and the last observed engagement in each nonempty history."
        ),
        "dropout_negative_trend_rate": (
            "Uses assessable histories of current non-enrollees. Missed terms add no observations."
        ),
        "dropout_early_attrition": (
            f"Timing covers {timed} of {len(absent)} current non-enrollees with an observed withdrawal "
            "week. Nonrenewal and removal do not create withdrawal weeks."
        ),
        "baulke_phase_distribution": (
            "Phase 5 uses the last attended term. A pending decision can coexist with enrollment. "
            "The displayed dropout reference is not a benchmark for phase 5."
        ),
    }
    for row in report["results"]:
        if row["test"] in scope:
            explanation = scope[row["test"]]
            if row["test"] == "dropout_early_attrition" and row["synthetic"] is not None:
                row["details"] = (
                    f"{row['synthetic']:.0%} of observed withdrawal weeks fall in the first half of the run."
                )
            row["enrollment_scope"] = explanation
            row["details"] += " " + explanation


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


# Level of every check the validator produces, by name. The validator records
# the level in each row; this table serves rows written before it did.
CHECK_LEVELS: dict[str, int] = {
    "age_distribution": 1,
    "gender_distribution": 1,
    "employment_rate": 1,
    "gpa_distribution": 1,
    "dropout_rate": 1,
    "tinto_conscientiousness_dropout": 2,
    "bandura_self_efficacy_engagement": 2,
    "rovai_self_regulation_engagement": 2,
    "bean_metzner_financial_stress_dropout": 2,
    "tinto_goal_commitment_engagement": 2,
    "moore_autonomy_engagement": 2,
    "garrison_coi_engagement": 2,
    "epstein_network_degree_engagement": 2,
    "kember_cost_benefit_engagement": 2,
    "sdt_intrinsic_vs_amotivation": 2,
    "gpa_dropout_correlation": 2,
    "baulke_phase_distribution": 2,
    "engagement_gpa_correlation": 2,
    "course_pass_rate": 2,
    "course_distinction_rate": 2,
    "engagement_trajectory_divergence": 3,
    "dropout_negative_trend_rate": 3,
    "dropout_early_attrition": 3,
    "k_anonymity": 4,
    "backstory_non_empty_rate": 5,
    "backstory_attribute_relevance": 5,
}


def check_level(row: Mapping[str, Any]) -> int | None:
    """Level of a result row: the recorded one, else the one of its check name.

    None for a check that has no recorded level and is not in ``CHECK_LEVELS``.
    """
    level = _row_level(row)
    return CHECK_LEVELS.get(row.get("test")) if level is None else level


def level_pass_shares(rows: Sequence[Mapping[str, Any]]) -> dict[int | None, float]:
    """Share of the assessed checks that passed, for each validation level.

    This is what the validation radar of the report and of the dashboard
    shows. Levels are in order and a level without an assessed check is left
    out. Checks whose level is unknown come last under the key ``None``.
    """
    by_level: dict[int | None, list[bool]] = {}
    for row in rows:
        status = result_status(row)
        if status != "not_assessed":
            by_level.setdefault(check_level(row), []).append(status == "passed")
    order = [level for level in (*LEVEL_NAMES, None) if level in by_level]
    return {level: sum(by_level[level]) / len(by_level[level]) for level in order}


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
