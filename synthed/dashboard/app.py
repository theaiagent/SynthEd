"""SynthEd Dashboard — Shiny for Python application."""

from __future__ import annotations

import asyncio
from copy import deepcopy
import json
import logging

from shiny import App, reactive, render, ui

from ..pipeline_config import PipelineConfig
from ..utils.validation import sums_to_one
from ..report import chart_data
from ..validation.report_contract import (
    LEVEL_NAMES,
    level_pass_shares,
    summarize_results,
    validation_summary,
)

from .jobs import JobBusyError, JobRunner
from .theme import CUSTOM_CSS
from .config_bridge import (
    DashboardImport,
    DashboardRunError,
    BINDINGS,
    normalize_distribution,
    DISTRIBUTIONS,
    HURDLES,
    SCALAR_BINDINGS,
    config_to_dict,
    prepare_controls,
    prepare_dashboard_import,
    readonly_values,
    widget_matches,
    dict_to_config,
    validate_dashboard_target,
    validate_output_dir,
    DISTRIBUTION_FIELDS,
    PRESETS,
    MAX_IMPORT_SIZE_BYTES,
    MAX_N_STUDENTS,
)
from .components.calibrate_panel import (
    calibrate_panel_ui,
    empty_state,
    scorecard_table,
)
from .components.distribution_editor import distribution_editor
from .components.param_panel import config_accordion
from .components.results_panel import results_layout
from .components.warnings import validate_config, preflight_checklist_ui
from . import charts

logger = logging.getLogger(__name__)
_runner = JobRunner()
_BUSY = "Simulation busy. Wait for the current run to finish and try again."


async def _run_job(config: PipelineConfig, n_students: int, run_id: int) -> tuple[int, dict]:
    """Await a process job using only the inputs captured by the click handler."""
    job = asyncio.wrap_future(_runner.submit(config, n_students))
    try:
        # Cancellation of the observer must not cancel even a pending pool job.
        return run_id, await asyncio.shield(job)
    except asyncio.CancelledError:
        job.add_done_callback(_log_detached_failure)
        raise


def _log_detached_failure(job: asyncio.Future) -> None:
    """Retrieve a late error when no task is left to receive it."""
    if not job.cancelled() and (error := job.exception()) is not None:
        logger.error("Detached simulation failed", exc_info=error)


def _simulation_failed() -> None:
    """Keep exception details in the server log and show a safe error message."""
    logger.exception("Simulation failed")
    ui.notification_show("Simulation failed. Check server logs for details.", type="error", duration=10)


# ── UI Layout ──


_DEFAULT_PERSONA = PipelineConfig().persona_config

app_ui = ui.page_navbar(
    ui.head_content(
        ui.busy_indicators.use(spinners=True, pulse=True),
        ui.tags.style(CUSTOM_CSS),
        ui.tags.link(
            rel="stylesheet",
            href="https://cdn.jsdelivr.net/npm/bootstrap-icons@1.11.3/font/bootstrap-icons.min.css",
        ),
        ui.tags.script(src="https://cdn.plot.ly/plotly-2.35.0.min.js"),
        ui.tags.script(
            """
            $(function() {
                var darkChart = {
                    font: '#94A3B8', grid: 'rgba(30,33,48,0.5)',
                    hoverBg: '#1A1D27', hoverFont: '#F1F5F9', hoverBorder: '#1E2130',
                    surface: '#1A1D27', border: '#1E2130'
                };
                var lightChart = {
                    font: '#475569', grid: 'rgba(226,232,240,0.5)',
                    hoverBg: '#FFFFFF', hoverFont: '#0F172A', hoverBorder: '#E2E8F0',
                    surface: '#FFFFFF', border: '#E2E8F0'
                };
                function restyleCharts(c) {
                    document.querySelectorAll('.js-plotly-plot').forEach(function(el) {
                        Plotly.relayout(el, {
                            'font.color': c.font,
                            'xaxis.gridcolor': c.grid, 'xaxis.zerolinecolor': c.grid,
                            'yaxis.gridcolor': c.grid, 'yaxis.zerolinecolor': c.grid,
                            'hoverlabel.bgcolor': c.hoverBg,
                            'hoverlabel.font.color': c.hoverFont,
                            'hoverlabel.bordercolor': c.hoverBorder,
                            'polar.bgcolor': c.surface,
                            'polar.radialaxis.gridcolor': c.border,
                            'polar.radialaxis.linecolor': c.border,
                            'polar.angularaxis.gridcolor': c.border,
                            'polar.angularaxis.linecolor': c.border
                        });
                        var data = el.data || [];
                        for (var i = 0; i < data.length; i++) {
                            if (data[i].type === 'histogram') {
                                Plotly.restyle(el, {'marker.line.color': c.surface}, [i]);
                            }
                        }
                    });
                }
                function applyTheme(isLight) {
                    document.body.classList.toggle('light-mode', isLight);
                    var btn = document.getElementById('toggle_theme');
                    if (btn) {
                        btn.setAttribute('aria-pressed', isLight ? 'true' : 'false');
                        btn.setAttribute('aria-label',
                            isLight ? 'Switch to dark mode' : 'Switch to light mode');
                    }
                    var icon = document.getElementById('theme_icon');
                    if (icon) icon.className = isLight ? 'bi bi-moon-fill' : 'bi bi-sun-fill';
                    restyleCharts(isLight ? lightChart : darkChart);
                }
                // Restore saved preference or follow system
                var saved = localStorage.getItem('synthed-theme');
                if (saved === 'light') {
                    applyTheme(true);
                } else if (!saved && window.matchMedia('(prefers-color-scheme: light)').matches) {
                    applyTheme(true);
                }
                $(document).on('click', '#toggle_theme', function() {
                    var isLight = !document.body.classList.contains('light-mode');
                    localStorage.setItem('synthed-theme', isLight ? 'light' : 'dark');
                    applyTheme(isLight);
                });
            });
            """
        ),
        # P1-10 — set root lang and force `lang="en"` + `inputmode="decimal"`
        # on every numeric input. Shiny renders dynamic editors after page
        # load (distribution_editors etc.), so a MutationObserver re-applies
        # the attributes to nodes added later.
        ui.tags.script(
            """
            function applyNumericLocale(root) {
                function setNumericLocale(el) {
                    el.setAttribute('lang', 'en');
                    el.setAttribute('inputmode', 'decimal');
                }
                var scope = root || document;
                // Process the root node itself (MutationObserver may pass an
                // <input> directly when one is added without a wrapper).
                if (scope.matches && scope.matches('input[type="number"]')) {
                    setNumericLocale(scope);
                }
                scope.querySelectorAll('input[type="number"]').forEach(setNumericLocale);
            }
            document.addEventListener('DOMContentLoaded', function() {
                document.documentElement.lang = 'en';
                applyNumericLocale(document);
                new MutationObserver(function(mutations) {
                    mutations.forEach(function(m) {
                        m.addedNodes.forEach(function(n) {
                            if (n.nodeType === 1) applyNumericLocale(n);
                        });
                    });
                }).observe(document.body, {childList: true, subtree: true});
            });
            """
        ),
    ),
    ui.nav_panel("Research",
        ui.layout_sidebar(
            ui.sidebar(
                config_accordion(),
                # Distribution editors for PersonaConfig
                ui.hr(style="border-color:var(--border,#1E2130);"),
                ui.h6("Distributions", class_="section-heading"),
                *[distribution_editor(f"persona_{key}", label, getattr(_DEFAULT_PERSONA, key))
                  for key, label in DISTRIBUTION_FIELDS.items()],
                width="420px",
                bg="#12141C",
            ),
            # Main content area
            ui.div(
                # Top bar — sticky; stacks vertically below 992px so the
                # run button, preflight, and status don't overlap when the
                # sidebar is still side-by-side and main area is narrow.
                ui.div(
                    ui.layout_columns(
                        ui.div(
                            ui.input_action_button(
                                "run_simulation",
                                ui.span(
                                    ui.tags.i(class_="bi bi-play-fill me-1"),
                                    "Run Simulation",
                                ),
                                class_="btn btn-primary",
                            ),
                            ui.output_ui("sim_status_indicator"),
                            class_="d-flex gap-2 align-items-center",
                        ),
                        ui.output_ui("preflight_status"),
                        ui.div(
                            ui.output_text("status_text", inline=True),
                            class_="text-end text-secondary",
                        ),
                        col_widths={"sm": 12, "lg": 4},
                        gap="0.5rem",
                    ),
                    class_="run-bar-sticky p-3 mb-3",
                    style=(
                        "background:var(--surface,#1A1D27);"
                        "border-radius:10px;"
                        "border:1px solid var(--border,#1E2130);"
                        # Cap sticky height when stacked on narrow viewports, but scroll
                        # rather than clip so long preflight warnings remain accessible.
                        "max-height:240px;overflow-y:auto;"
                    ),
                ),
                # Results area (shown after simulation)
                ui.output_ui("results_area"),
            ),
        ),
    ),
    ui.nav_panel("Calibrate", calibrate_panel_ui()),
    ui.nav_spacer(),
    ui.nav_control(
        ui.input_action_button(
            "toggle_theme",
            ui.tags.i(class_="bi bi-sun-fill", id="theme_icon"),
            class_="btn btn-link text-secondary",
            style="font-size:18px;text-decoration:none;",
            title="Toggle theme",
            **{"aria-label": "Switch to light mode", "aria-pressed": "false"},
        ),
    ),
    title=ui.span(
        ui.tags.span("S", class_="badge bg-primary me-2",
                      style="font-size:14px;border-radius:6px;"),
        "SynthEd Dashboard",
    ),
    # navbar_options (shiny ≥1.3) replaces deprecated bg=/inverse= args.
    # Dropping inverse=True is load-bearing: it removes data-bs-theme="dark"
    # from the <nav> element, which was defeating our body.light-mode
    # navbar background override via Bootstrap's scoped stylesheet.
    # The .navbar-adaptive class is targeted by theme.py for both modes.
    navbar_options=ui.navbar_options(class_="navbar-adaptive"),
)


# ── Utilities ──


# What a chart area says when there is nothing to draw.
_NO_CHART_TEXT = {
    "dropout": {chart_data.NO_DATA: "No dropouts recorded",
                chart_data.NOT_RECORDED: "Dropout weeks are not recorded in this report"},
    "engagement": {chart_data.NO_DATA: "No engagement data",
                   chart_data.NOT_RECORDED: "Engagement values are not recorded in this report"},
    "gpa": {chart_data.NO_DATA: "No GPA data",
            chart_data.NOT_RECORDED: "GPA values are not recorded in this report"},
}
_APPROXIMATION_NOTE = (
    "Approximation: a normal curve shaped from the mean and standard deviation "
    "in the report, not the simulated values."
)


def _chart_html(fig, data: chart_data.ChartValues) -> ui.Tag:
    """Embed a chart, with a note under it when its values are approximated."""
    chart = ui.HTML(fig.to_html(full_html=False, include_plotlyjs=False))
    if not data.approximate:
        return ui.div(chart)
    return ui.div(chart, ui.tags.small(_APPROXIMATION_NOTE, class_="text-secondary"))


def _radar_scores(results: list[dict]) -> dict[str, float]:
    """Share of assessed checks passed per validation level, by level name."""
    return {
        "Other" if level is None else LEVEL_NAMES[level]: share
        for level, share in level_pass_shares(results).items()
    }


def _summary_mean(report: dict, key: str) -> float | None:
    """Return a mean of the simulation summary, or None when it is undefined.

    A run without a retained student has no mean engagement and a run without
    a graded item has no mean GPA; neither is 0.
    """
    return report.get("simulation_summary", {}).get(key)


def _format_mean(value: float | None, digits: int) -> str:
    """Format a summary mean, with a dash for an undefined one."""
    return "—" if value is None else f"{value:.{digits}f}"


def _get_validation_results(report: dict) -> tuple[list[dict], int]:
    """Extract normalized validation results + count of non-dict entries dropped.

    Returns ``(results, dropped)``:
    - ``results`` is always ``list[dict]`` — ``None``/non-list ``results``
      coerces to ``[]``, and any non-dict row in the list is filtered out.
    - ``dropped`` is the count of non-dict entries that were silently
      filtered — the scorecard surfaces this as a warning banner so a
      malformed validator output isn't lost in the count.

    Single canonical normalizer — consumers should NOT re-filter.

    Edge case (intentional silent swallow): when ``report["validation"]`` is a
    dict but ``results`` is a non-list, non-None value (e.g. a stray scalar),
    ``raw_list`` becomes ``[]`` and ``dropped`` stays ``0``. The user sees the
    "No validation data" empty state with no malformed-container hint. This is
    by design — the same outcome applies for an explicit ``results: null``
    (no data), and container-level malformations should be caught at the
    validator layer, not surfaced via the scorecard.
    """
    val = report.get("validation", {})
    if isinstance(val, dict):
        raw = val.get("results")
        raw_list = raw if isinstance(raw, list) else []
    elif isinstance(val, list):
        raw_list = val
    else:
        raw_list = []

    filtered = [r for r in raw_list if isinstance(r, dict)]
    return filtered, len(raw_list) - len(filtered)


def _get_validation_summary(report: dict, results: list[dict]) -> dict:
    """Summarize normalized rows while retaining historical summary-only counts."""
    validation = report.get("validation", {})
    if isinstance(validation, dict):
        if isinstance(validation.get("results"), list):
            validation = dict(validation, results=results)
        return validation_summary(validation)
    return summarize_results(results)


# ── Server Logic ──

def server(input, output, session):
    """Keep form state, task status and published results scoped to one session."""
    # Reactive values
    sim_results = reactive.value(None)
    active_preset = reactive.value("default")
    default_config = PipelineConfig()
    base_config = reactive.value(default_config)
    pending_import = reactive.value(None)
    widget_echo = reactive.value({})
    import_generation = reactive.value(0)

    def _import_pending() -> bool:
        """Keep a partially acknowledged form out of the pipeline and exports."""
        if pending_import.get() is None:
            return False
        ui.notification_show("Settings are pending. Wait for confirmation or reset to defaults.", type="warning")
        return True

    def _start_import(request: DashboardImport, preset: str | None = None) -> None:
        """Send a complete prepared transaction and its generation to the browser."""
        generation = import_generation.get() + 1
        import_generation.set(generation)
        pending_import.set(request)
        base_config.set(request.config)
        active_preset.set(preset)
        for update in request.updates:
            if update.kind == "select":
                ui.update_select(update.input_id, selected=update.value)
            else:
                getattr(ui, f"update_{update.kind}")(update.input_id, value=update.value)
        ui.update_numeric("import_generation", value=generation)

    @reactive.effect(priority=-1)
    def _confirm_import():
        """Finish only after every control has acknowledged this exact transaction."""
        request = pending_import.get()
        if request is None or input.import_generation() != import_generation.get():
            return
        if all(widget_matches(item.value, input[item.input_id]()) for item in request.updates):
            widget_echo.set({item.input_id: input[item.input_id]() for item in request.updates})
            pending_import.set(None)
            ui.notification_show("Settings applied.", type="message", duration=3)

    @render.ui
    def imported_settings():
        if pending_import.get() is not None:
            return ui.p("Waiting for all controls to match. Reset to defaults to cancel.", role="status")
        if active_preset.get() is not None:
            return ui.div()
        settings = readonly_values(base_config.get())
        details = ui.tags.details(
            ui.tags.summary("Imported settings (read-only)"),
            ui.p("These fields remain part of each run and export. Earlier results keep their original settings."),
            ui.tags.pre(json.dumps(settings, indent=2, ensure_ascii=False, allow_nan=False)),
        )
        target = base_config.get().target_dropout_range
        if target is None:
            return details
        return ui.div(
            ui.p(
                f"The imported dropout target {target[0]}–{target[1]} overrides the dropout base rate "
                "for this run. The selected enrollment mode determines the targeting curve. "
                "Reset or load a file without a target to set the base rate directly.",
                role="status",
            ),
            details,
        )

    # ── Preset buttons (reactive active state) ──
    @render.ui
    def preset_buttons_ui():
        current = active_preset.get()
        def _cls(name: str) -> str:
            base = "btn preset-btn me-1"
            return f"{base} btn-primary active" if name == current else f"{base} btn-outline-secondary"
        return ui.div(
            ui.input_action_button("preset_default", "Default", class_=_cls("default")),
            ui.input_action_button("preset_high_risk", "High Risk", class_=_cls("high_risk")),
            ui.input_action_button("preset_low_dropout", "Low Dropout", class_=_cls("low_dropout")),
            class_="d-flex",
        )

    # ── Status text ──
    @render.text
    def status_text():
        n = input.n_students() or 200
        seed = input.seed()
        if seed is None:
            seed = 42
        sem = input.n_semesters() or 1
        return f"N={n}, seed={seed}, {sem} sem"

    # ── Pre-flight validation ──
    @render.ui
    def preflight_status():
        vals = _collect_current_values()
        issues = validate_config(vals)
        return preflight_checklist_ui(issues)

    _dist_registry = DISTRIBUTIONS

    def _sync_distribution(field: str, key: str, *, numeric: bool) -> None:
        """Rebalance only user edits, never a programmatic import or its echoes."""
        if pending_import.get() is not None:
            return
        slider_id = f"{field}_{key}"
        number_id = f"{slider_id}_num"
        slider, number = input[slider_id](), input[number_id]()
        if widget_matches(slider, number):
            return
        value = number if numeric else slider
        try:
            BINDINGS[slider_id].validate(slider_id, value)
        except ValueError as exc:
            ui.update_numeric(number_id, value=slider)
            ui.notification_show(str(exc), type="error")
            return
        shares = {k: input[f"{field}_{k}"]() for k in DISTRIBUTIONS[field]}
        shares[key] = value
        adjusted = normalize_distribution(shares, key)
        # Balance rounding in whole slider steps, preserving the user's share.
        step = BINDINGS[slider_id].step
        if not isinstance(step, (int, float)) or step <= 0:
            raise ValueError(f"{slider_id} requires a positive numeric step")
        units = round(1 / step)
        steps = {k: round(v * units) for k, v in adjusted.items()}
        largest_other = max((k for k in steps if k != key), key=steps.__getitem__)
        steps[largest_other] += units - sum(steps.values())
        for category, count in steps.items():
            control = f"{field}_{category}"
            ui.update_slider(control, value=count / units)
            ui.update_numeric(f"{control}_num", value=count / units)

    def _make_sync(field: str, key: str):
        @reactive.effect
        @reactive.event(input[f"{field}_{key}"])
        def _sync_to_num():
            _sync_distribution(field, key, numeric=False)

        @reactive.effect
        @reactive.event(input[f"{field}_{key}_num"])
        def _sync_to_slider():
            _sync_distribution(field, key, numeric=True)

    for field, keys in _dist_registry.items():
        for key in keys:
            _make_sync(field, key)

    def _dist_sum_ui(input_id: str, keys: tuple[str, ...]):
        total = 0.0
        for key in keys:
            try:
                total += float(input[f"{input_id}_{key}"]())
            except Exception:
                pass
        ok = sums_to_one([total])
        color = "var(--success,#2DD4A0)" if ok else "var(--warning,#F5A623)"
        symbol = "\u2713" if ok else "\u2717"
        return ui.div(
            f"\u2211 = {total:.2f} {symbol}",
            class_="text-end",
            style=f"font-family:'JetBrains Mono',monospace;font-size:11px;color:{color};",
        )

    @render.ui
    def persona_gender_distribution_sum():
        return _dist_sum_ui("persona_gender_distribution", _dist_registry["persona_gender_distribution"])

    @render.ui
    def persona_motivation_levels_sum():
        return _dist_sum_ui("persona_motivation_levels", _dist_registry["persona_motivation_levels"])

    @render.ui
    def persona_socioeconomic_distribution_sum():
        return _dist_sum_ui("persona_socioeconomic_distribution", _dist_registry["persona_socioeconomic_distribution"])

    @render.ui
    def persona_prior_education_distribution_sum():
        return _dist_sum_ui("persona_prior_education_distribution", _dist_registry["persona_prior_education_distribution"])

    @render.ui
    def persona_device_distribution_sum():
        return _dist_sum_ui("persona_device_distribution", _dist_registry["persona_device_distribution"])

    @render.ui
    def persona_goal_orientation_distribution_sum():
        return _dist_sum_ui("persona_goal_orientation_distribution", _dist_registry["persona_goal_orientation_distribution"])

    @render.ui
    def persona_learning_style_distribution_sum():
        return _dist_sum_ui("persona_learning_style_distribution", _dist_registry["persona_learning_style_distribution"])

    # ── Simulation status indicator ──
    simulation = reactive.extended_task(_run_job)
    run_id = reactive.value(0)

    @session.on_ended
    def _disconnect():
        """Stop accepting results without cancelling the app's running job."""
        run_id.set(None)

    @render.ui
    def sim_status_indicator():
        """Show progress from submission until the task settles."""
        if simulation.status() == "running":
            return ui.div(
                ui.tags.span(
                    class_="spinner-border spinner-border-sm me-2",
                    role="status",
                ),
                "Running...",
                class_="text-secondary mt-2",
                style="font-size:13px;",
            )
        return ui.div()

    # ── Run simulation ──
    @reactive.effect
    @reactive.event(input.run_simulation)
    def _run_simulation():
        """Validate and capture the whole experiment before yielding to the UI."""
        if run_id.get() is None:
            return
        # ExtendedTask would otherwise queue another click from the same session.
        if simulation.status() == "running" or _runner.busy:
            ui.notification_show(_BUSY, type="warning")
            return
        if _import_pending():
            return
        vals = _collect_current_values()
        issues = validate_config(vals)
        errors = [i for i in issues if i["level"] == "error"]
        if errors:
            ui.notification_show(
                f"{len(errors)} validation error(s) — fix before running",
                type="error",
                duration=5,
            )
            return

        n_students = min(input.n_students() or 200, MAX_N_STUDENTS)
        try:
            output_dir = vals.get("output_dir") or ""
            vals["output_dir"] = validate_output_dir(output_dir) if output_dir else ""
            config = dict_to_config(vals, base_config=base_config.get())
            validate_dashboard_target(config)
            snapshot = deepcopy(config)
            run_id.set(run_id.get() + 1)
            simulation.invoke(snapshot, n_students, run_id.get())
        except DashboardRunError as exc:
            ui.notification_show(str(exc), type="error", duration=10)
        except Exception:
            _simulation_failed()

    @reactive.effect(priority=1)
    def _finish_simulation():
        """Publish a completed run only to its original live session."""
        if simulation.status() not in ("success", "error") or run_id.get() is None:
            return
        try:
            completed_id, report = simulation.result()
        except JobBusyError:
            # Another session can win the slot between preflight and submit.
            ui.notification_show(_BUSY, type="warning")
        except Exception:
            _simulation_failed()
        else:
            if completed_id == run_id.get():
                sim_results.set(report)
                ui.notification_show("Simulation complete!", type="message", duration=3)

    # ── Results area ──
    @render.ui
    def results_area():
        report = sim_results.get()
        if report is None:
            return ui.div(
                ui.div(
                    ui.tags.i(class_="bi bi-gear", style="font-size:48px;opacity:0.2;"),
                    ui.p("Configure parameters and click ", ui.strong("Run Simulation"),
                         class_="mt-2 text-secondary"),
                    ui.p("Results will appear here", class_="text-secondary", style="font-size:13px;"),
                    class_="text-center py-5",
                ),
                style="min-height:400px;display:flex;align-items:center;justify-content:center;",
            )
        terms = chart_data.enrollment_terms(report)
        note = report.get("validation", {}).get("enrollment_note") if terms else None
        return results_layout(terms, note)

    # ── Summary card renders ──
    @render.text
    def dropout_rate():
        report = sim_results.get()
        if not report:
            return "—"
        rate = report.get("simulation_summary", {}).get("dropout_rate", 0)
        return f"{rate:.1%}"

    @render.text
    def dropout_rate_sub():
        report = sim_results.get()
        if not report:
            return ""
        summary = report.get("simulation_summary", {})
        n = summary.get("total_students", 0)
        dropped = summary["dropouts"] if chart_data.enrollment_terms(report) else int(n * summary.get("dropout_rate", 0))
        return f"{dropped} / {n}"

    @render.text
    def mean_engagement():
        report = sim_results.get()
        if not report:
            return "—"
        return _format_mean(_summary_mean(report, "mean_final_engagement"), 3)

    @render.text
    def mean_engagement_sub():
        return "retained students, mean"

    @render.text
    def mean_gpa():
        report = sim_results.get()
        if not report:
            return "—"
        return _format_mean(_summary_mean(report, "mean_final_gpa"), 2)

    @render.text
    def mean_gpa_sub():
        return "cumulative; students with a grade"

    @render.text
    def validation_passed():
        report = sim_results.get()
        if not report:
            return "—"
        results, _ = _get_validation_results(report)
        summary = _get_validation_summary(report, results)
        if not summary["assessed_tests"]:
            return "—"
        return f"{summary['passed']}/{summary['assessed_tests']}"

    @render.text
    def validation_passed_sub():
        report = sim_results.get()
        if not report:
            return ""
        results, _ = _get_validation_results(report)
        summary = _get_validation_summary(report, results)
        return (f"assessed checks passed; {summary['not_assessed']} not assessed; "
                f"{summary['total_tests']} total")

    # ── Chart settings helper ──
    def _get_chart_settings() -> charts.ChartSettings:
        def _val(key, default):
            try:
                v = input[key]()
                return v if v is not None else default
            except Exception:
                return default

        return charts.ChartSettings(
            bins=int(_val("chart_bins", 30)),
            bar_opacity=float(_val("chart_bar_opacity", 0.8)),
            bar_edge=bool(_val("chart_bar_edge", True)),
            bar_edge_width=float(_val("chart_bar_edge_width", 1.0)),
            show_mean=bool(_val("chart_show_mean", True)),
            show_median=bool(_val("chart_show_median", True)),
            show_legend=bool(_val("chart_show_legend", False)),
            line_width=int(_val("chart_line_width", 3)),
            marker_size=int(_val("chart_marker_size", 7)),
            eng_x_label=str(_val("chart_eng_x_label", "Final Engagement")),
            eng_y_label=str(_val("chart_eng_y_label", "Count")),
            gpa_x_label=str(_val("chart_gpa_x_label", "Cumulative GPA")),
            gpa_y_label=str(_val("chart_gpa_y_label", "Count")),
            dropout_x_label=str(_val("chart_dropout_x_label", "Week")),
            dropout_y_label=str(_val("chart_dropout_y_label", "Cumulative Dropout %")),
        )

    # ── Chart renders ──
    @render.ui
    def chart_dropout():
        report = sim_results.get()
        if not report:
            return ui.div()
        if terms := chart_data.enrollment_terms(report):
            fig = charts.enrollment_timeline(terms, settings=_get_chart_settings())
            return ui.div(ui.HTML(fig.to_html(full_html=False, include_plotlyjs=False)))
        data = chart_data.weekly_dropouts(report)
        if not data.values:
            return ui.div(_NO_CHART_TEXT["dropout"][data.reason], class_="text-secondary")
        n = report.get("simulation_summary", {}).get("total_students", 0)
        fig = charts.dropout_timeline(data.values, n, settings=_get_chart_settings())
        return _chart_html(fig, data)

    @render.ui
    def chart_engagement():
        report = sim_results.get()
        if not report:
            return ui.div()
        data = chart_data.final_engagements(report)
        if not data.values:
            return ui.div(_NO_CHART_TEXT["engagement"][data.reason], class_="text-secondary")
        fig = charts.engagement_distribution(
            data.values, settings=_get_chart_settings(), mean=data.mean, median=data.median,
        )
        return _chart_html(fig, data)

    @render.ui
    def chart_gpa():
        report = sim_results.get()
        if not report:
            return ui.div()
        data = chart_data.final_gpas(report)
        if not data.values:
            return ui.div(_NO_CHART_TEXT["gpa"][data.reason], class_="text-secondary")
        # Cumulative GPA has no pass or distinction boundary, so none is drawn
        # and the grading inputs of the form play no part in this chart.
        fig = charts.gpa_distribution(data.values, settings=_get_chart_settings())
        return _chart_html(fig, data)

    @render.ui
    def chart_validation():
        report = sim_results.get()
        if not report:
            return ui.div()
        results, _ = _get_validation_results(report)
        if not results:
            return ui.div("No validation data", class_="text-secondary")
        scores = _radar_scores(results)
        summary = summarize_results(results)
        coverage = (f"{summary['not_assessed']} not assessed; {summary['total_tests']} total. "
                    "Unassessed checks are excluded from radar scores.")
        if not scores:
            return ui.div("No assessed validation categories. ", coverage, class_="text-secondary")
        fig = charts.validation_radar(scores)
        return ui.div(ui.HTML(fig.to_html(full_html=False, include_plotlyjs=False)),
                      ui.tags.small(coverage, class_="text-secondary"))

    # ── Config export ──
    @render.download(filename="synthed_config.json")
    def export_config():
        """Export only settings that the dashboard can actually reload."""
        if _import_pending():
            return
        try:
            config = dict_to_config(_collect_current_values(), base_config=base_config.get())
            payload = config.to_dict()
            prepare_dashboard_import(payload)
            encoded = json.dumps(payload, ensure_ascii=False, allow_nan=False)
            if len(encoded.encode("utf-8")) >= MAX_IMPORT_SIZE_BYTES:
                raise ValueError("The configuration exceeds the dashboard import size limit")
        except (TypeError, ValueError, OSError) as exc:
            ui.notification_show(f"Export failed. {exc}", type="error", duration=10)
            return
        yield encoded

    @reactive.effect
    @reactive.event(input.import_config)
    def _import_config():
        """Prepare the entire file before changing any session state."""
        file_info = input.import_config()
        if not file_info or _import_pending():
            return
        try:
            with open(file_info[0]["datapath"], "rb") as stream:
                raw = stream.read(MAX_IMPORT_SIZE_BYTES)
            if len(raw) >= MAX_IMPORT_SIZE_BYTES:
                raise ValueError("File must be smaller than 512 KiB")
            request = prepare_dashboard_import(json.loads(raw.decode("utf-8")))
        except (TypeError, ValueError, OverflowError, AttributeError, RecursionError) as exc:
            ui.notification_show(f"Import failed. {exc}", type="error", duration=10)
            return
        except OSError:
            logger.exception("Config import failed")
            ui.notification_show("Import failed. Cannot read the configuration file.", type="error")
            return
        _start_import(request)

    def _apply_preset(preset_name: str) -> None:
        """Build presets from defaults, never from an imported experiment."""
        config = dict_to_config(PRESETS[preset_name], base_config=default_config)
        # Reset must work even if the default output directory is unavailable.
        _start_import(prepare_controls(config), preset_name)

    @reactive.effect
    @reactive.event(input.reset_config)
    def _reset_config():
        # A new generation supersedes any outstanding browser acknowledgment.
        _apply_preset("default")

    @reactive.effect
    @reactive.event(input.preset_default)
    def _preset_default():
        if not _import_pending():
            _apply_preset("default")

    @reactive.effect
    @reactive.event(input.preset_high_risk)
    def _preset_high_risk():
        if not _import_pending():
            _apply_preset("high_risk")

    @reactive.effect
    @reactive.event(input.preset_low_dropout)
    def _preset_low_dropout():
        if not _import_pending():
            _apply_preset("low_dropout")

    def _collect_current_values() -> dict:
        """Overlay only mounted controls. Hidden settings keep their saved values."""
        vals = config_to_dict(base_config.get())
        echoed = widget_echo.get()

        def current(key, original):
            """Keep the saved precision until the acknowledged control changes."""
            value = input[key]()
            return original if key in echoed and value == echoed[key] else value

        for key in SCALAR_BINDINGS:
            vals[key] = current(key, vals[key])
        for field in DISTRIBUTIONS:
            # Preserve category order because the sampler uses it.
            vals[field] = {key: current(f"{field}_{key}", value) for key, value in vals[field].items()}
        thresholds = vals["grading_component_pass_thresholds"]
        vals["grading_component_pass_thresholds"] = {
            key: current(f"hurdle_{key}_threshold", thresholds.get(key, 0.0))
            for key in HURDLES if input[f"hurdle_{key}_enabled"]()
        }
        return vals

    # ── Calibrate tab renders ──

    @render.ui
    def calibrate_area():
        report = sim_results.get()
        if report is None:
            return empty_state(
                title="Run a simulation first",
                body=(
                    "Use the Research tab to run a simulation; "
                    "validation results will appear here."
                ),
                icon="bi-rocket-takeoff",
            )
        card = scorecard_table(*_get_validation_results(report))
        if chart_data.enrollment_terms(report):
            note = report.get("validation", {}).get("enrollment_note")
            return ui.div(ui.p(note) if note else None, card)
        return card


# ── App ──

app = App(app_ui, server)
app.on_shutdown(_runner.shutdown)
