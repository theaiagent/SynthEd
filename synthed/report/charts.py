"""Print-friendly chart builders for SynthEd reports.

All charts render with white backgrounds and dark text,
optimized for PDF/print output rather than on-screen display.
"""

from __future__ import annotations

import logging
from numbers import Integral

import numpy as np
import plotly.graph_objects as go

from . import chart_data
from .translations import TRANSLATIONS

logger = logging.getLogger(__name__)

# ── Print-friendly color constants ──
_BG_WHITE = "#FFFFFF"
_TEXT_DARK = "#1F2937"
_TEXT_SECONDARY = "#6B7280"
_GRID_COLOR = "rgba(209, 213, 219, 0.5)"
_ACCENT = "#6366F1"
_SUCCESS = "#10B981"
_WARNING = "#F59E0B"
_ERROR = "#F43F5E"
_INFO = "#3B82F6"

_PRINT_LAYOUT: dict = dict(
    paper_bgcolor=_BG_WHITE,
    plot_bgcolor=_BG_WHITE,
    font=dict(family="Inter, system-ui, sans-serif", color=_TEXT_DARK, size=12),
    margin=dict(l=50, r=30, t=40, b=50),
    xaxis=dict(gridcolor=_GRID_COLOR, zerolinecolor=_GRID_COLOR),
    yaxis=dict(gridcolor=_GRID_COLOR, zerolinecolor=_GRID_COLOR),
    hoverlabel=dict(bgcolor=_BG_WHITE, font_color=_TEXT_DARK, bordercolor=_GRID_COLOR),
    colorway=[_ACCENT, _SUCCESS, _WARNING, _ERROR, _INFO],
    height=400,
)


def _print_layout(**overrides) -> dict:
    layout = {**_PRINT_LAYOUT}
    layout.update(overrides)
    return layout


def figure_to_png(fig: go.Figure, width: int = 700, height: int = 400) -> bytes:
    """Convert a Plotly figure to PNG bytes.

    Uses Playwright Chromium to render charts as PNG images.
    This avoids kaleido compatibility issues across platforms.
    """
    fig.update_layout(
        paper_bgcolor=_BG_WHITE,
        plot_bgcolor=_BG_WHITE,
        **{k: v for k, v in _PRINT_LAYOUT.items()
           if k not in ("paper_bgcolor", "plot_bgcolor")},
    )
    return _figure_to_png_playwright(fig, width, height)


def _figure_to_png_playwright(
    fig: go.Figure,
    width: int = 700,
    height: int = 400,
) -> bytes:
    """Render a Plotly figure to PNG via Playwright (fallback)."""
    from playwright.sync_api import sync_playwright

    html = fig.to_html(full_html=True, include_plotlyjs=True)
    with sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": width, "height": height})
            page.set_content(html, wait_until="networkidle")
            page.wait_for_selector(".js-plotly-plot", timeout=10000)
            element = page.query_selector(".js-plotly-plot")
            png_bytes = element.screenshot(type="png") if element else page.screenshot(type="png")
        finally:
            browser.close()
    return png_bytes


def message_chart(text: str) -> go.Figure:
    """An empty chart that states why there is nothing to draw."""
    fig = go.Figure()
    fig.update_layout(**_print_layout(
        xaxis=dict(visible=False), yaxis=dict(visible=False), showlegend=False,
    ))
    fig.add_annotation(
        text=text, showarrow=False, xref="paper", yref="paper", x=0.5, y=0.5,
        font=dict(color=_TEXT_SECONDARY, size=22),
    )
    return fig


def age_distribution_chart(
    population_summary: dict,
    lang: str = "en",
) -> go.Figure:
    """Histogram of the students' ages.

    Drawn from the age counts of the summary. A summary without them, from an
    older report, gives a normal curve shaped from the mean and the standard
    deviation; :func:`synthed.report.chart_data.ages` says which of the two
    applies. Without either the chart states that the ages are not recorded.
    """
    t = TRANSLATIONS.get(lang, TRANSLATIONS["en"])
    data = chart_data.ages(population_summary)
    if not data.values:
        return message_chart(t[f"chart_{data.reason}"])
    ages = data.values
    mean_age = float(np.mean(ages)) if data.mean is None else data.mean
    # One bar per year of age when the ages are counted.
    bins = dict(nbinsx=20) if data.approximate else dict(xbins=dict(size=1))

    fig = go.Figure()
    fig.add_trace(go.Histogram(
        x=ages,
        **bins,
        marker_color=_ACCENT,
        opacity=0.85,
        marker_line_color=_BG_WHITE,
        marker_line_width=1,
        name=t.get("age", "Age"),
    ))
    fig.add_vline(
        x=mean_age, line_dash="dash", line_color=_WARNING,
        annotation_text=f"{t.get('mean', 'Mean')}: {mean_age:.1f}",
        annotation_font_color=_WARNING,
    )
    fig.update_layout(**_print_layout(
        xaxis_title=t.get("age", "Age"),
        yaxis_title=t.get("count", "Count"),
        showlegend=False,
    ))
    return fig


def gender_distribution_chart(
    population_summary: dict,
    lang: str = "en",
) -> go.Figure:
    """Bar chart with one bar per gender category of the population."""
    t = TRANSLATIONS.get(lang, TRANSLATIONS["en"])
    shares = population_summary.get("gender_distribution", {})
    n = population_summary.get("total_students", 200)

    # Fixed order, because the order of the summary's categories varies between runs.
    known = [label for label in ("male", "female") if label in shares]
    others = sorted(label for label in shares if label not in known)
    # A translation that is also a category of its own gets the original label added.
    labels = [f"{t[label]} ({label})" if t[label] in others else t[label] for label in known]
    labels += others
    percentages = [shares[label] for label in known + others]
    counts = [int(round(share * n)) for share in percentages]
    colors = [{"male": _INFO, "female": _ERROR}.get(label, _ACCENT) for label in known + others]

    fig = go.Figure()
    fig.add_trace(go.Bar(
        x=labels,
        y=counts,
        marker_color=colors,
        opacity=0.85,
        text=[f"{c} ({p:.0%})" for c, p in zip(counts, percentages)],
        textposition="auto",
    ))
    fig.update_layout(**_print_layout(
        xaxis_title="",
        yaxis_title=t.get("count", "Count"),
        showlegend=False,
    ))
    return fig


def employment_chart(
    population_summary: dict,
    lang: str = "en",
) -> go.Figure:
    """Bar chart of the number of employed and not employed students.

    The two bars are the summary's ``employed_count`` and the rest of
    ``total_students``. A headcount is never derived from the mean
    employment intensity, which is not a share of students: a summary
    without ``employed_count``, from an older report, gives a chart that
    states that the count is not recorded.

    Raises
    ------
    ValueError
        If ``employed_count`` or ``total_students`` is not a non-negative
        whole number, or more students are employed than there are students.
    """
    t = TRANSLATIONS.get(lang, TRANSLATIONS["en"])
    if population_summary.get("employed_count") is None:
        return message_chart(t["chart_not_recorded"])
    employed = population_summary["employed_count"]
    n = population_summary.get("total_students")
    for name, value in (("employed_count", employed), ("total_students", n)):
        if isinstance(value, bool) or not isinstance(value, Integral) or value < 0:
            raise ValueError(f"{name} must be a non-negative whole number, got {value!r}")
    if employed > n:
        raise ValueError(f"employed_count {employed} exceeds total_students {n}")
    if n == 0:
        return message_chart(t["chart_no_data"])
    emp_rate = employed / n

    labels = [t["employed"], t["not_employed"]]
    counts = [employed, n - employed]
    colors = [_SUCCESS, _TEXT_SECONDARY]

    fig = go.Figure()
    fig.add_trace(go.Bar(
        x=labels,
        y=counts,
        marker_color=colors,
        opacity=0.85,
        text=[f"{c} ({p:.0%})" for c, p in zip(counts, [emp_rate, 1 - emp_rate])],
        textposition="auto",
    ))
    fig.update_layout(**_print_layout(
        xaxis_title="",
        yaxis_title=t.get("count", "Count"),
        showlegend=False,
    ))
    return fig
