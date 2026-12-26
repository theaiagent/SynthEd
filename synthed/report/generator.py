"""SynthEd HTML/PDF report generator."""

from __future__ import annotations

import base64
import logging
import os
import stat
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ..validation.report_contract import (
    display_reference, level_pass_shares, result_status, show_result_details, validation_summary,
)

from . import chart_data
from .charts import (
    age_distribution_chart,
    employment_chart,
    figure_to_png,
    gender_distribution_chart,
    message_chart,
)
from .errors import INSTALL_HINT, ReportRenderingError, describe_failure
from .translations import TRANSLATIONS

_TEMPLATE_DIR = Path(__file__).parent / "templates"
_EM_DASH = "\u2014"

# Charts the template embeds unconditionally; each must hold PNG data.
_REQUIRED_CHARTS = (
    "chart_age",
    "chart_gender",
    "chart_employment",
    "chart_dropout",
    "chart_engagement",
    "chart_gpa",
)

logger = logging.getLogger(__name__)


class ReportGenerator:
    """Generate HTML and PDF reports from SynthEd pipeline output.

    Parameters
    ----------
    report_data:
        The dict returned by ``SynthEdPipeline.run()``.
    lang:
        Language code for translations (``"en"`` or ``"tr"``).
    detailed:
        Reserved for future use (include per-student details).
    calibration_data:
        Optional calibration metadata to include in the report.
    """

    def __init__(
        self,
        report_data: dict,
        lang: str = "en",
        detailed: bool = False,
        calibration_data: dict | None = None,
    ) -> None:
        self._data = report_data
        self._lang = lang
        self._detailed = detailed
        self._calibration_data = calibration_data

    # ── Public API ──────────────────────────────────────────────────────

    def render_html(self) -> str:
        """Render the report as an HTML string.

        Rendering is strict: the first chart that cannot be converted to a
        PNG aborts the report, so the returned HTML never contains an empty
        image source.

        Raises
        ------
        ReportRenderingError
            If a renderer dependency or the browser is unavailable, or a
            chart cannot be rendered. The original error is the ``__cause__``.
            Errors in the report data or the template propagate unchanged.
        """
        try:
            from jinja2 import Environment, FileSystemLoader
        except ImportError as exc:
            raise ReportRenderingError(
                f"Report rendering failed: {describe_failure(exc)}. {INSTALL_HINT}"
            ) from exc

        env = Environment(
            loader=FileSystemLoader(str(_TEMPLATE_DIR)),
            autoescape=True,
        )
        template = env.get_template("report.html")
        context = self._build_context()
        return template.render(**context)

    def render_pdf(self) -> bytes:
        """Render the report as PDF bytes using Playwright Chromium.

        Raises
        ------
        ReportRenderingError
            If the HTML cannot be rendered (see :meth:`render_html`) or the
            browser cannot produce the PDF. The original error is the
            ``__cause__``.
        """
        html = self.render_html()
        try:
            pdf = _html_to_pdf(html)
        except Exception as exc:
            raise ReportRenderingError(
                f"Report PDF rendering failed: {describe_failure(exc)}. {INSTALL_HINT}"
            ) from exc
        if not pdf:
            raise ReportRenderingError("Report PDF rendering failed: the browser returned no data.")
        return pdf

    def save_html(self, path: str) -> None:
        """Render the report and save it as an HTML file.

        The whole document is rendered before anything is written, and the
        file is replaced atomically. If rendering or writing fails, an
        existing file at ``path`` is left untouched and no partial file is
        created.

        Raises
        ------
        ReportRenderingError
            If the report cannot be rendered (see :meth:`render_html`).
        """
        html = self.render_html()
        _atomic_write(path, html)

    def save_pdf(self, path: str) -> None:
        """Render the report and save it as a PDF file.

        The whole document is rendered before anything is written, and the
        file is replaced atomically. If rendering or writing fails, an
        existing file at ``path`` is left untouched and no partial file is
        created.

        Raises
        ------
        ReportRenderingError
            If the report cannot be rendered (see :meth:`render_pdf`).
        """
        pdf = self.render_pdf()
        _atomic_write(path, pdf)

    # ── Private helpers ─────────────────────────────────────────────────

    def _build_context(self) -> dict[str, Any]:
        """Build template context from report_data."""
        t = TRANSLATIONS.get(self._lang, TRANSLATIONS["en"])

        config = self._data.get("config", {})
        pop = self._data.get("population_summary", {})
        sim = self._data.get("simulation_summary", {})
        val = self._data.get("validation", {})
        timing = self._data.get("timing", {})

        # Timing
        total_sec = sum(timing.values()) if timing else 0

        # Validation
        val_summary = validation_summary(val)
        val_results = [
            dict(row, status=result_status(row), reference=display_reference(row),
                 show_details=show_result_details(row))
            for row in val.get("results", [])
        ]
        val_passed = val_summary.get("passed", 0)
        val_total = val_summary.get("total_tests", 0)

        # KPI formatting
        dropout_rate = sim.get("dropout_rate")
        mean_eng = sim.get("mean_final_engagement")
        mean_gpa = sim.get("mean_final_gpa")

        # Charts
        charts = self._render_charts(pop, sim, val)
        missing = [name for name in _REQUIRED_CHARTS if not charts.get(name)]
        if missing:
            raise ReportRenderingError(
                "Report rendering failed: no image data for " + ", ".join(missing) + "."
            )

        # Config groups
        config_groups = self._build_config_groups(t)

        return {
            "t": _DotDict(t),
            "lang": self._lang,
            "generated_on": datetime.now(tz=timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
            "version": self._data.get("pipeline", "SynthEd"),
            "n_students": config.get("n_students", _EM_DASH),
            "seed": config.get("seed", _EM_DASH),
            "n_semesters": chart_data.semester_count(self._data) or _EM_DASH,
            "duration_sec": round(total_sec, 1),
            # KPIs
            "dropout_rate": f"{dropout_rate:.1%}" if dropout_rate is not None else _EM_DASH,
            "mean_engagement": f"{mean_eng:.3f}" if mean_eng is not None else _EM_DASH,
            "mean_gpa": f"{mean_gpa:.2f}" if mean_gpa is not None else _EM_DASH,
            "validation_passed_value": (
                f"{val_passed} / {val_summary['assessed_tests']}"
                if val_summary["assessed_tests"] else _EM_DASH
            ),
            # Validation
            "validation_passed": val_passed,
            "validation_total": val_total,
            "validation_assessed": val_summary["assessed_tests"],
            "validation_not_assessed": val_summary["not_assessed"],
            "validation_levels": val_summary["by_level"],
            "validation_results": val_results,
            "enrollment_rows": [chart_data.enrollment_cells(row) for row in chart_data.enrollment_terms(self._data)],
            "enrollment_columns": chart_data.ENROLLMENT_COLUMNS,
            "enrollment_note": chart_data.ENROLLMENT_NOTE,
            "enrollment_reference": val.get("enrollment_note"),
            # Charts (base64)
            **charts,
            "chart_notes": self._chart_notes(pop, t),
            # Config
            "config_groups": config_groups,
        }

    def _render_charts(
        self,
        pop: dict,
        sim: dict,
        val: dict,
    ) -> dict[str, str]:
        """Render all charts as base64-encoded PNG strings.

        Charts are rendered in order and the first failure propagates as
        ``ReportRenderingError``; later charts are not attempted. The
        optional radar chart is an empty string when there is nothing to plot.
        A chart whose data the report does not hold is an image that says so.
        """
        from ..dashboard.charts import (
            dropout_timeline,
            enrollment_timeline,
            engagement_distribution,
            gpa_distribution,
            validation_radar,
        )

        t = TRANSLATIONS.get(self._lang, TRANSLATIONS["en"])
        result: dict[str, str] = {}

        # Demographics charts
        result["chart_age"] = _fig_to_b64(
            age_distribution_chart(pop, lang=self._lang),
        )
        result["chart_gender"] = _fig_to_b64(
            gender_distribution_chart(pop, lang=self._lang),
        )
        result["chart_employment"] = _fig_to_b64(
            employment_chart(pop, lang=self._lang),
        )

        # Simulation charts, drawn from the counts the report records
        if terms := chart_data.enrollment_terms(self._data):
            fig_dropout = enrollment_timeline(terms)
        else:
            dropouts = chart_data.weekly_dropouts(self._data)
            if dropouts.values:
                fig_dropout = dropout_timeline(dropouts.values, sim.get("total_students", 0))
            else:
                fig_dropout = message_chart(t[f"chart_{dropouts.reason}"])
        result["chart_dropout"] = _fig_to_b64(fig_dropout)

        engagements = chart_data.final_engagements(self._data)
        if engagements.values:
            fig_eng = engagement_distribution(
                engagements.values, mean=engagements.mean, median=engagements.median,
            )
        else:
            fig_eng = message_chart(t[f"chart_{engagements.reason}"])
        result["chart_engagement"] = _fig_to_b64(fig_eng)

        # Cumulative GPA has no pass or distinction boundary, so none is drawn.
        gpas = chart_data.final_gpas(self._data)
        if gpas.values:
            fig_gpa = gpa_distribution(gpas.values)
        else:
            fig_gpa = message_chart(t[f"chart_{gpas.reason}"])
        result["chart_gpa"] = _fig_to_b64(fig_gpa)

        # Validation radar: one axis per validation level
        val_results = [r for r in val.get("results", []) if isinstance(r, dict)]
        scores = {
            t["radar_other"] if level is None else t[f"level_{level}"]: share
            for level, share in level_pass_shares(val_results).items()
        }
        result["chart_radar"] = _fig_to_b64(validation_radar(scores)) if scores else ""

        return result

    def _chart_notes(self, pop: dict, t: dict[str, str]) -> dict[str, str]:
        """Text shown under a chart: what it counts, or that it is approximate."""
        notes = {
            "chart_age": chart_data.ages(pop),
            "chart_dropout": chart_data.weekly_dropouts(self._data),
            "chart_engagement": chart_data.final_engagements(self._data),
        }
        result = {name: t["chart_approximate"] for name, data in notes.items() if data.approximate}
        threshold = pop.get("employment_status_threshold")
        if pop.get("employed_count") is not None and isinstance(threshold, (int, float)):
            result["chart_employment"] = t["employment_note"].format(threshold=f"{threshold:g}")
        if chart_data.final_gpas(self._data).values:
            result["chart_gpa"] = t["gpa_note"]
        return result

    def _build_config_groups(self, t: dict[str, str]) -> dict[str, list[dict]]:
        """Build grouped configuration summary for template rendering."""
        pop = self._data.get("population_summary", {})

        demographics = [
            {"name": t["age_mean"], "value": _fmt(pop, "age_mean", ".1f")},
            {"name": t["age_std"], "value": _fmt(pop, "age_std", ".1f")},
            {"name": t["gender_dist"], "value": _format_dict(pop.get("gender_distribution", {}), t)},
            {"name": t["employment_intensity"], "value": _fmt(pop, "employment_intensity_mean", ".2f")},
            {"name": t["family_responsibility"], "value": _fmt(pop, "family_responsibility_mean", ".2f")},
        ]

        academic = [
            {"name": t["prior_gpa"], "value": _fmt(pop, "gpa_mean", ".2f")},
            {"name": t["digital_literacy"], "value": _fmt(pop, "digital_literacy_mean", ".2f")},
            {"name": t["self_regulation"], "value": _fmt(pop, "self_regulation_mean", ".2f")},
            {"name": t["motivation_dist"], "value": _format_dict(pop.get("motivation_distribution", {}), t)},
        ]

        risk_factors = [
            {"name": t["financial_stress"], "value": _fmt(pop, "financial_stress_mean", ".2f")},
            {"name": t["self_efficacy"], "value": _fmt(pop, "self_efficacy_mean", ".2f")},
            {"name": t["base_dropout_risk"], "value": _fmt(pop, "base_dropout_risk_mean", ".3f")},
            {"name": t["base_engagement"], "value": _fmt(pop, "base_engagement_mean", ".3f")},
        ]

        return {
            t["demographics"]: demographics,
            t["academic"]: academic,
            t["risk_factors"]: risk_factors,
        }


class _DotDict(dict):
    """Dict subclass allowing attribute-style access for Jinja2 templates."""

    def __getattr__(self, key: str) -> Any:
        try:
            return self[key]
        except KeyError:
            raise AttributeError(key) from None


def _fmt(pop: dict, key: str, spec: str) -> str:
    """Format a numeric population value, returning em-dash if missing."""
    val = pop.get(key)
    if isinstance(val, (int, float)):
        return format(val, spec)
    return _EM_DASH


def _fig_to_b64(fig: Any) -> str:
    """Convert a Plotly figure to a non-empty base64-encoded PNG string.

    Raises
    ------
    ReportRenderingError
        If the figure cannot be rendered, for example because Playwright or
        its Chromium browser is not installed. The original exception is
        kept as ``__cause__``.
    """
    try:
        png_bytes = figure_to_png(fig)
    except Exception as exc:
        raise ReportRenderingError(
            f"Report chart rendering failed: {describe_failure(exc)}. {INSTALL_HINT}"
        ) from exc
    if not png_bytes:
        raise ReportRenderingError("Report chart rendering failed: the renderer returned no image data.")
    return base64.b64encode(png_bytes).decode("ascii")


def _html_to_pdf(html: str) -> bytes:
    """Print an HTML document to A4 PDF bytes with Playwright Chromium."""
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            page = browser.new_page()
            page.set_default_timeout(60000)
            page.set_default_navigation_timeout(60000)
            page.set_content(html, wait_until="networkidle")
            return page.pdf(
                format="A4",
                margin={
                    "top": "20mm",
                    "bottom": "20mm",
                    "left": "15mm",
                    "right": "15mm",
                },
            )
        finally:
            browser.close()


def _atomic_write(path: str | os.PathLike[str], content: str | bytes) -> None:
    """Write ``content`` to ``path`` so the target is never left half-written.

    The content goes to a temporary file in the target's directory, which
    then replaces the target in a single step. Text is written as UTF-8. A
    symbolic link is followed, and the read, write and execute bits of an
    existing target are kept; the temporary file is never more permissive
    than the target. Where the platform can set the mode of an open file,
    the bits are set before the replacement, and any failure removes the
    temporary file and leaves the target as it was. Elsewhere they are set
    after it, and a failure of that last step leaves the new content in place.

    The directory of the target must be writable, the replacement breaks
    hard links to the old file, the new file belongs to the writing process
    and does not take over the owner, group or access control list of the
    old one, and the name of the temporary file is 38 bytes longer than the
    target's.

    Raises
    ------
    ValueError
        If the target exists and is not a regular file (a directory, FIFO or
        device), which a replacement would destroy.
    """
    target = Path(os.path.realpath(path))
    try:
        target_mode = target.stat().st_mode
    except FileNotFoundError:
        target_mode = None
    if target_mode is not None and not stat.S_ISREG(target_mode):
        raise ValueError(f"report target is not a regular file: {target}")
    tmp = target.with_name(f".{target.name}.{uuid.uuid4().hex}.tmp")
    # A new file gets the usual default permissions; a replacement starts
    # private and then takes the permission bits of the file it replaces.
    create_mode = 0o666 if target_mode is None else 0o600
    final_mode = None if target_mode is None else stat.S_IMODE(target_mode) & 0o777
    # Encoded first: nothing is created for content that cannot be written.
    data = content.encode("utf-8") if isinstance(content, str) else content
    # POSIX can remove a read-only temporary file, so the bits go on before
    # the replacement there; elsewhere that could leave the file behind.
    mode_before_replace = final_mode is not None and os.name == "posix"
    try:
        descriptor = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, create_mode)
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(data)
            if mode_before_replace:
                handle.flush()
                os.fchmod(handle.fileno(), final_mode)
        os.replace(tmp, target)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    if final_mode is not None and not mode_before_replace:
        os.chmod(target, final_mode)


def _format_dict(d: dict, t: dict[str, str] | None = None) -> str:
    """Format a dict as 'key: value%' pairs for config display."""
    if not d:
        return _EM_DASH
    parts = []
    for k, v in d.items():
        label = t.get(str(k), str(k)) if t else str(k)
        if isinstance(v, float):
            parts.append(f"{label}: {v:.0%}")
        else:
            parts.append(f"{label}: {v}")
    return ", ".join(parts)
