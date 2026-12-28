"""Validation warnings and pre-flight checklist."""

from __future__ import annotations

from typing import Any

from ...agents.education import education_plan
from ...agents.persona import PersonaConfig
from ...utils.validation import sums_to_one
from ..config_bridge import POPULATION_INPUTS, check_warning, enrollment_from_values, validate_dashboard_run

_OULAD_SUPPORTED_SEMESTERS = 1


def _oulad_scope_issues(values: dict[str, Any]) -> list[dict[str, str]]:
    """Error for OULAD export combined with more than one semester.

    The pipeline rejects this pair at run time; reporting it in the pre-flight
    check stops the run before any output directory is created.
    """
    n_semesters = values.get("n_semesters", _OULAD_SUPPORTED_SEMESTERS)
    if not values.get("export_oulad", False) or n_semesters == _OULAD_SUPPORTED_SEMESTERS:
        return []
    return [{
        "field": "OULAD export",
        "message": (
            f"OULAD export supports a single semester only (Semesters is {n_semesters}); "
            "set Semesters to 1 or turn off Export OULAD Format"
        ),
        "level": "error",
    }]


def validate_config(values: dict[str, Any]) -> list[dict[str, str]]:
    """Run all validation checks and return list of warning/error dicts.

    Returns:
        List of {"field": str, "message": str, "level": "warning"|"error"}.
    """
    issues: list[dict[str, str]] = []

    # Field-level warnings
    for field_name, value in values.items():
        msg = check_warning(field_name, value)
        if msg:
            clean_name = field_name.split("_", 1)[-1] if "_" in field_name else field_name
            issues.append({"field": clean_name, "message": msg, "level": "warning"})

    if values.get("persona_parameter_semantics") == "population":
        targets = {key.removeprefix("persona_"): values[key] for key in POPULATION_INPUTS if key in values}
        try:
            PersonaConfig(**targets)
        except ValueError as exc:
            issues.append({"field": "Population targets", "message": str(exc), "level": "error"})

    # Cross-field: distinction > pass
    pass_val = values.get("grading_pass_threshold", 0.64)
    dist_val = values.get("grading_distinction_threshold", 0.73)
    if pass_val >= dist_val:
        issues.append({
            "field": "pass/distinction",
            "message": f"pass_threshold ({pass_val}) must be < distinction_threshold ({dist_val})",
            "level": "error",
        })

    # Cross-field: pass > grade floor
    floor_val = values.get("grading_grade_floor", 0.45)
    if pass_val <= floor_val:
        issues.append({
            "field": "pass/grade floor",
            "message": f"pass_threshold ({pass_val}) must be > grade_floor ({floor_val})",
            "level": "error",
        })

    # Cross-field: midterm + final = 1.0
    mw = values.get("grading_midterm_weight", 0.4)
    fw = values.get("grading_final_weight", 0.6)
    if abs(mw + fw - 1.0) > 0.01:
        issues.append({
            "field": "midterm/final weights",
            "message": f"midterm_weight + final_weight = {mw + fw:.2f} (must be 1.0)",
            "level": "error",
        })

    # Cross-field: CLIP_LO < CLIP_HI
    clip_lo = values.get("engine__ENGAGEMENT_CLIP_LO", 0.01)
    clip_hi = values.get("engine__ENGAGEMENT_CLIP_HI", 0.99)
    if clip_lo is None or clip_hi is None:
        issues.append({
            "field": "CLIP_LO/CLIP_HI",
            "message": "CLIP_LO and CLIP_HI both require a number",
            "level": "error",
        })
    elif clip_lo >= clip_hi:
        issues.append({
            "field": "CLIP_LO/CLIP_HI",
            "message": f"CLIP_LO ({clip_lo}) must be < CLIP_HI ({clip_hi})",
            "level": "error",
        })

    issues.extend(_oulad_scope_issues(values))
    try:
        validate_dashboard_run(values.get("n_semesters", 1), values.get("seed", 0))
    except ValueError as exc:
        issues.append({"field": "Pipeline controls", "message": str(exc), "level": "error"})
    try:
        enrollment_from_values(values)
    except ValueError as exc:
        issues.append({"field": "Enrollment", "message": str(exc), "level": "error"})

    # Distribution sums must equal 1.0
    from ..config_bridge import DISTRIBUTION_FIELDS
    for field_name, label in DISTRIBUTION_FIELDS.items():
        dist = values.get(f"persona_{field_name}")
        if isinstance(dist, dict) and dist:
            if not sums_to_one(dist.values()):
                issues.append({
                    "field": label,
                    "message": f"{label} distribution sums to {sum(dist.values()):.6g} (must be 1.0)",
                    "level": "error",
                })

    education_label = DISTRIBUTION_FIELDS["prior_education_distribution"]
    if not any(issue["field"] == education_label for issue in issues):
        education = {
            key: values[f"persona_{key}"] for key in ("age_range", "prior_education_distribution")
            if f"persona_{key}" in values
        }
        try:
            persona = PersonaConfig(**education)
            education_plan(persona.age_range, persona.prior_education_distribution)
        except ValueError as exc:
            issues.append({"field": education_label, "message": str(exc), "level": "error"})

    return issues


def preflight_checklist_ui(issues: list[dict[str, str]]):
    """Render the pre-flight checklist as inline UI."""
    from shiny import ui

    if not issues:
        return ui.div(
            ui.span("\u2714 ", style="color:var(--success,#2DD4A0);"),
            "All checks passed",
            style="font-size:12px;color:var(--text-secondary,#8B90A0);",
        )

    items = []
    for issue in issues:
        color = "var(--error,#E84545)" if issue["level"] == "error" else "var(--warning,#F5A623)"
        icon = "\u2716" if issue["level"] == "error" else "\u26A0"
        items.append(
            ui.div(
                ui.span(f"{icon} ", style=f"color:{color};"),
                ui.span(issue["field"], style="font-weight:600;"),
                f": {issue['message']}",
                style=f"font-size:12px;color:{color};padding:3px 0;",
            )
        )

    return ui.div(
        ui.div("Pre-flight Check", style="font-weight:600;font-size:12px;margin-bottom:6px;"),
        *items,
    )


def warning_badge_count(issues: list[dict[str, str]]) -> int:
    """Count warnings for Run button badge."""
    return len(issues)
