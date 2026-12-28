"""Parameter accordion panels for the configuration sidebar."""

from __future__ import annotations

from collections.abc import Callable

from shiny import ui

from ...pipeline_config import PipelineConfig
from ..config_bridge import BINDINGS, HURDLES, get_description, widget_values


_DEFAULTS = widget_values(PipelineConfig())


def _control(input_id: str, label, **kwargs) -> ui.Tag:
    """Build each control from the metadata used to validate imported values."""
    binding = BINDINGS[input_id]
    options = binding.options()
    if binding.kind == "select":
        return ui.input_select(input_id, label, selected=_DEFAULTS[input_id], **options)
    constructors: dict[str, Callable[..., ui.Tag]] = {
        "slider": ui.input_slider, "checkbox": ui.input_checkbox,
        "numeric": ui.input_numeric, "text": ui.input_text,
    }
    constructor = constructors[binding.kind]
    value = kwargs.pop("value", None)
    return constructor(input_id, label, value=_DEFAULTS[input_id] if value is None else value, **options, **kwargs)


def _snake_to_title(name: str) -> str:
    """Convert snake_case to Title Case: 'employment_rate' -> 'Employment Rate'."""
    return name.replace("_", " ").title()


def _hint_text(field_name: str) -> ui.Tag | str:
    """Return persistent hint text below input, or empty string."""
    desc = get_description(field_name)
    if not desc:
        return ""
    return ui.div(desc, class_="param-hint")


def _tooltip_icon(field_name: str) -> ui.Tag | str:
    """Create an info tooltip icon for a parameter.

    The visible glyph is a single `?`; without an `aria-label` screen readers
    announce only "question mark" (or nothing useful before the tooltip mounts
    on hover/focus). Lifting the description into `aria-label` + `role="img"`
    gives the icon a proper accessible name regardless of tooltip state.
    """
    desc = get_description(field_name)
    if not desc:
        return ""
    return ui.tooltip(
        ui.span(
            "?",
            class_="badge rounded-pill bg-secondary",
            style="font-size:10px;cursor:help;",
            **{"aria-label": f"Help: {desc}", "role": "img"},
        ),
        desc,
        placement="right",
    )


def _slider_input(input_id: str, label: str | None = None, value: float | None = None) -> ui.Tag:
    """Show a labeled control and its hint."""
    label = _snake_to_title(label or input_id.split("_", 1)[1])
    return ui.div(
        _control(input_id, ui.span(label, " ", _tooltip_icon(input_id)), value=value),
        _hint_text(input_id),
    )


def pipeline_controls() -> ui.Tag:
    """Pipeline Controls panel — always visible at top."""
    return ui.accordion_panel(
        "Pipeline Controls",
        ui.row(
            ui.column(4, ui.input_numeric("n_students", ui.span("Students ", _tooltip_icon("n_students")),
                                          value=200, min=10, max=10000, step=10)),
            ui.column(4, _control("seed", ui.span("Seed ", _tooltip_icon("seed")))),
            ui.column(4, _control("n_semesters", ui.span("Semesters ", _tooltip_icon("n_semesters")))),
        ),
        _control("model_enrollment", ui.span("Model enrollment ", _tooltip_icon("model_enrollment"))),
        ui.row(
            ui.column(6, _control("return_threshold", ui.span("Return threshold ", _tooltip_icon("return_threshold")))),
            ui.column(6, _control("removal_after", ui.span("Misses to removal ", _tooltip_icon("removal_after")))),
        ),
        ui.div("These assumptions apply only when enrollment modeling is on.", class_="param-hint"),
        ui.row(
            ui.column(6, _control("export_oulad", "Export OULAD Format")),
            ui.column(6, _control("output_dir", "Output Directory")),
        ),
        ui.hr(style="border-color:var(--border,#1E2130);margin:8px 0;"),
        ui.row(
            ui.column(6, ui.download_button("export_config", "Export Config",
                                            class_="btn btn-outline-secondary btn-sm w-100")),
            ui.column(6, ui.input_file("import_config", "Import",
                                       accept=[".json"], button_label="Import",
                                       width="100%")),
        ),
        ui.div(ui.input_numeric("import_generation", None, value=0), style="display:none"),
        ui.output_ui("imported_settings"),
        value="pipeline",
        icon=ui.tags.i(class_="bi bi-gear"),
    )


def persona_config_panel() -> ui.Tag:
    """PersonaConfig parameter panel."""
    return ui.accordion_panel(
        "Persona",
        # Demographics
        ui.h6("Demographics", class_="text-secondary mt-2"),
        _slider_input("persona_employment_rate"),
        _slider_input("persona_has_family_rate"),
        _slider_input("persona_financial_stress_mean"),
        _slider_input("persona_disability_rate"),

        # Academic
        ui.h6("Academic", class_="text-secondary mt-3"),
        ui.row(
            ui.column(6, _control("persona_prior_gpa_mean", ui.span("Prior GPA Mean ", _tooltip_icon("prior_gpa_mean")))),
            ui.column(6, _control("persona_prior_gpa_std", "Prior GPA Std")),
        ),
        _slider_input("persona_digital_literacy_mean"),
        _slider_input("persona_self_regulation_mean"),
        _slider_input("persona_self_regulation_std"),

        # Risk
        ui.h6("Risk", class_="text-secondary mt-3"),
        _slider_input("persona_dropout_base_rate"),
        _slider_input("persona_unavoidable_withdrawal_rate"),

        _control("persona_generate_names", "Generate Names"),

        value="persona",
        icon=ui.tags.i(class_="bi bi-people"),
    )


def institutional_config_panel() -> ui.Tag:
    """InstitutionalConfig — 5 quality sliders."""
    return ui.accordion_panel(
        "Institutional",
        *[_slider_input(key) for key in BINDINGS if key.startswith("inst_")],
        value="institutional",
        icon=ui.tags.i(class_="bi bi-building"),
    )


def grading_config_panel() -> ui.Tag:
    """GradingConfig — modes, weights, thresholds."""
    return ui.accordion_panel(
        "Grading",
        # Modes
        _control("grading_assessment_mode", "Assessment Mode"),
        _control("grading_grading_method", "Grading Method"),
        # Weights
        ui.h6("Weights", class_="text-secondary mt-3"),
        _slider_input("grading_midterm_weight"),
        _slider_input("grading_final_weight"),
        # Thresholds
        ui.h6("Thresholds", class_="text-secondary mt-3"),
        _slider_input("grading_grade_floor"),
        _slider_input("grading_pass_threshold"),
        _slider_input("grading_distinction_threshold"),
        # Dual hurdle
        _control("grading_dual_hurdle", "Dual Hurdle"),
        # Conditional visibility keeps the bindings mounted during an import.
        ui.panel_conditional(
            "input.grading_dual_hurdle",
            *[ui.div(
                _control(f"hurdle_{key}_enabled", f"Require {key}"),
                ui.panel_conditional(
                    f"input.hurdle_{key}_enabled",
                    _control(f"hurdle_{key}_threshold", f"{key.title()} threshold"),
                ),
            ) for key in HURDLES],
        ),
        # Other
        _slider_input("grading_late_penalty"),
        _control("grading_missing_policy", "Missing Policy"),
        value="grading",
        icon=ui.tags.i(class_="bi bi-mortarboard"),
    )


def _engine_group(group_name: str, field_names: list[str]) -> ui.Tag:
    """Render a sub-group of EngineConfig fields."""
    inputs = []
    for field_id in field_names:
        clean_name = field_id.removeprefix("engine_")
        inputs.append(
            ui.row(
                ui.column(7, ui.tags.label(clean_name, class_="text-secondary",
                                           style="font-size:11px;font-family:'JetBrains Mono',monospace;")),
                ui.column(5, _control(field_id, None, width="100%")),
                class_="mb-1",
            )
        )
    return ui.div(
        ui.h6(group_name, class_="text-secondary mt-2", style="font-size:12px;"),
        *inputs,
    )


def engine_config_offcanvas() -> ui.Tag:
    """EngineConfig in an offcanvas panel triggered by a button."""
    from dataclasses import fields as dc_fields
    from ...simulation.engine_config import EngineConfig

    ec = EngineConfig()
    groups: dict[str, list[str]] = {}
    for f in dc_fields(ec):
        name = f.name
        fid = f"engine_{name}"
        if "LOGIN" in name:
            g = "Login"
        elif "FORUM" in name:
            g = "Forum"
        elif "ASSIGN" in name and "MISSED" not in name:
            g = "Assignment Quality"
        elif "EXAM" in name:
            g = "Exam Quality"
        elif "ENGAGE" in name or "DECAY" in name or "CLIP" in name:
            g = "Engagement"
        elif "LIVE" in name:
            g = "Live Sessions"
        elif any(k in name for k in ("TINTO", "SDT", "CB", "MISSED", "STREAK")):
            g = "Theory Weights"
        elif "QUALITY" in name or "INST" in name:
            g = "Quality Thresholds"
        else:
            g = "Other"
        groups.setdefault(g, []).append(fid)

    sub_groups = [_engine_group(g, fs) for g, fs in groups.items()]

    return ui.TagList(
        ui.tags.button(
            ui.tags.i(class_="bi bi-sliders me-1"),
            "Engine Constants",
            type="button",
            class_="btn btn-outline-secondary btn-sm w-100 mt-2",
            **{"data-bs-toggle": "offcanvas", "data-bs-target": "#engine_offcanvas"},
        ),
        ui.tags.div(
            ui.tags.div(
                ui.tags.div(
                    ui.tags.h5(
                        "EngineConfig (Advanced)",
                        class_="offcanvas-title",
                    ),
                    ui.tags.button(
                        type="button",
                        class_="btn-close btn-close-white",
                        **{"data-bs-dismiss": "offcanvas"},
                    ),
                    class_="offcanvas-header",
                ),
                ui.tags.div(
                    ui.div(
                        ui.tags.i(class_="bi bi-shield-lock me-2"),
                        "70 frozen engine constants. Edit with caution.",
                        class_="text-secondary mb-3",
                        style="font-size:12px;",
                    ),
                    *sub_groups,
                    class_="offcanvas-body",
                ),
                class_="offcanvas offcanvas-end",
                tabindex="-1",
                id="engine_offcanvas",
                style="width:450px;background:var(--bg,#0F1117);color:var(--text-primary,#E8EAF0);",
                **{"data-bs-backdrop": "true"},
            ),
        ),
    )


def preset_buttons() -> ui.Tag:
    """Preset configuration buttons with active state via output_ui."""
    return ui.div(
        ui.h6("Presets", class_="section-heading mb-2"),
        ui.output_ui("preset_buttons_ui"),
        ui.input_action_button("reset_config", "Reset to defaults", class_="btn btn-outline-secondary mt-2"),
        ui.p("Presets replace imported settings with defaults and preset values. Reset also cancels a pending import.",
             class_="param-hint"),
        class_="mb-3",
    )


def config_accordion() -> ui.Tag:
    """Full configuration accordion with all panels."""
    return ui.div(
        preset_buttons(),
        ui.accordion(
            pipeline_controls(),
            persona_config_panel(),
            institutional_config_panel(),
            grading_config_panel(),
            id="config_accordion",
            open="pipeline",
            multiple=False,
        ),
        engine_config_offcanvas(),
    )
