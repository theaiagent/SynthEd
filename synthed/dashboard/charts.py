"""Plotly chart builders for SynthEd Dashboard."""

from __future__ import annotations

import math
from dataclasses import dataclass
from numbers import Real
from typing import Any

import plotly.graph_objects as go

from .theme import (
    SURFACE, BORDER, TEXT_PRIMARY, TEXT_SECONDARY, TEXT_MUTED,
    ACCENT, ACCENT_LIGHT, SUCCESS, WARNING, ERROR, INFO,
)


@dataclass(frozen=True)
class ChartSettings:
    """User-configurable chart appearance settings."""

    bins: int = 30
    bar_opacity: float = 0.8
    bar_edge: bool = True
    bar_edge_width: float = 1.0
    show_mean: bool = True
    show_median: bool = True
    show_pass_line: bool = True
    show_dist_line: bool = True
    show_legend: bool = False
    line_width: int = 3
    marker_size: int = 7
    eng_x_label: str = "Final Engagement"
    eng_y_label: str = "Count"
    gpa_x_label: str = "Cumulative GPA"
    gpa_y_label: str = "Count"
    dropout_x_label: str = "Week"
    dropout_y_label: str = "Cumulative Dropout %"

_GRID_COLOR = "rgba(30, 33, 48, 0.5)"
_GPA_SCALE_MAX = 4.0  # upper end of the cumulative GPA scale

_LAYOUT_DEFAULTS = dict(
    paper_bgcolor="rgba(0,0,0,0)",
    plot_bgcolor="rgba(0,0,0,0)",
    font=dict(family="Inter, system-ui, sans-serif", color=TEXT_SECONDARY, size=12),
    margin=dict(l=40, r=20, t=30, b=40),
    xaxis=dict(gridcolor=_GRID_COLOR, zerolinecolor=_GRID_COLOR),
    yaxis=dict(gridcolor=_GRID_COLOR, zerolinecolor=_GRID_COLOR),
    hoverlabel=dict(bgcolor=SURFACE, font_color=TEXT_PRIMARY, bordercolor=BORDER),
    colorway=[ACCENT, ACCENT_LIGHT, SUCCESS, WARNING, ERROR, INFO],
    height=400,
)


def _base_layout(**overrides: Any) -> dict:
    layout = {**_LAYOUT_DEFAULTS}
    layout.update(overrides)
    return layout


def enrollment_timeline(terms: list[dict], settings: ChartSettings | None = None) -> go.Figure:
    """Plot status at semester close, including decreases after returns."""
    s = settings or ChartSettings()
    fig = go.Figure()
    semesters = [row["semester"] for row in terms]
    for key, name, color, line in (
        ("dropout_rate", "Current dropout", ACCENT, "solid"),
        ("ever_left_rate", "Ever left", WARNING, "dash"),
    ):
        fig.add_trace(go.Scatter(
            x=semesters, y=[row[key] for row in terms],
            mode="lines+markers", name=name,
            line=dict(color=color, width=s.line_width, dash=line),
            marker=dict(size=s.marker_size, symbol="circle-open" if key == "ever_left_rate" else "circle"),
            cliponaxis=False,
            hovertemplate="Semester %{x} · %{y:.1%}",
        ))
    fig.update_layout(**_base_layout(
        xaxis_title="Semester", xaxis_tickmode="array", xaxis_tickvals=semesters,
        yaxis_title="Starting cohort", yaxis_tickformat=".0%", yaxis_range=[0, 1],
        showlegend=True, legend=dict(orientation="h", y=1.03),
    ))
    return fig


def dropout_timeline(
    weekly_dropouts: list[int],
    n_students: int,
    settings: ChartSettings | None = None,
) -> go.Figure:
    """Cumulative dropout percentage by week — line chart."""
    s = settings or ChartSettings()
    if n_students <= 0 or not weekly_dropouts:
        fig = go.Figure()
        fig.update_layout(**_base_layout(
            xaxis_title=s.dropout_x_label,
            yaxis_title=s.dropout_y_label,
            showlegend=s.show_legend,
        ))
        fig.add_annotation(
            text="No dropout data", showarrow=False,
            font=dict(color=TEXT_MUTED, size=14),
        )
        return fig

    cumulative = _cumulative_percentages(weekly_dropouts, n_students)
    weeks = list(range(1, len(cumulative) + 1))
    fig = go.Figure()
    fig.add_trace(go.Scatter(
        x=weeks, y=cumulative,
        mode="lines+markers",
        line=dict(color=ACCENT, width=s.line_width),
        marker=dict(size=s.marker_size, color=ACCENT),
        name="Cumulative Dropout %",
        hovertemplate="Week %{x}: %{y:.1f}%<extra></extra>",
    ))
    fig.update_layout(**_base_layout(
        xaxis_title=s.dropout_x_label,
        yaxis_title=s.dropout_y_label,
        yaxis_range=[0, max(cumulative[-1] * 1.15, 10) if cumulative else 100],
        showlegend=s.show_legend,
    ))
    return fig


def _cumulative_percentages(weekly: list[int], n_students: int) -> list[float]:
    """Convert weekly dropout counts to cumulative percentage list."""
    result = []
    total = 0
    for count in weekly:
        total += count
        result.append(total / n_students * 100)
    return result


def engagement_distribution(
    engagements: list[float],
    settings: ChartSettings | None = None,
    mean: float | None = None,
    median: float | None = None,
) -> go.Figure:
    """Final engagement histogram with mean/median markers.

    ``mean`` and ``median`` place the two markers at statistics computed
    elsewhere, such as those of a report summary, so the chart and the
    summary show the same numbers. Without them the markers are computed
    from ``engagements``.
    """
    import numpy as np

    s = settings or ChartSettings()
    mean_val = float(np.mean(engagements)) if mean is None else mean
    median_val = float(np.median(engagements)) if median is None else median

    edge_kwargs: dict[str, Any] = {}
    if s.bar_edge:
        edge_kwargs = dict(marker_line_color=SURFACE, marker_line_width=s.bar_edge_width)

    fig = go.Figure()
    fig.add_trace(go.Histogram(
        x=engagements,
        nbinsx=s.bins,
        marker_color=ACCENT,
        opacity=s.bar_opacity,
        name="Engagement",
        hovertemplate="Range: %{x}<br>Count: %{y}<extra></extra>",
        **edge_kwargs,
    ))
    if s.show_mean:
        fig.add_vline(x=mean_val, line_dash="dash", line_color=WARNING,
                      annotation_text=f"Mean: {mean_val:.3f}",
                      annotation_font_color=WARNING,
                      annotation_yshift=10)
    if s.show_median:
        fig.add_vline(x=median_val, line_dash="dot", line_color=SUCCESS,
                      annotation_text=f"Median: {median_val:.3f}",
                      annotation_font_color=SUCCESS,
                      annotation_yshift=-10)
    fig.update_layout(**_base_layout(
        xaxis_title=s.eng_x_label,
        yaxis_title=s.eng_y_label,
        showlegend=s.show_legend,
    ))
    return fig


def _gpa_marker(name: str, value: float | None) -> float | None:
    """Check an optional marker position on the cumulative GPA axis."""
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, Real) or not math.isfinite(value):
        raise ValueError(f"{name} must be a finite number or None, got {value!r}")
    if not 0.0 <= value <= _GPA_SCALE_MAX:
        raise ValueError(f"{name} must be in GPA units, 0 to {_GPA_SCALE_MAX:g}, got {value!r}")
    return float(value)


def gpa_distribution(
    gpas: list[float],
    pass_threshold: float | None = None,
    distinction_threshold: float | None = None,
    settings: ChartSettings | None = None,
) -> go.Figure:
    """Cumulative GPA histogram, with marker lines only when asked for.

    Cumulative GPA is the mean of a student's graded items. A course outcome
    is set by other rules (the weighted semester grade, an exam hurdle, or a
    relative scale), so no value on this axis is a pass or distinction
    boundary and the chart draws none by default.

    ``pass_threshold`` and ``distinction_threshold`` are optional positions
    in GPA units (0 to 4) that the caller wants marked; they are drawn where
    given and never converted. ``settings.show_pass_line`` and
    ``settings.show_dist_line`` can hide a given marker.

    Raises
    ------
    ValueError
        If a threshold is not a finite number from 0 to 4, or the pass
        threshold is not below the distinction threshold.
    """
    s = settings or ChartSettings()
    pass_threshold = _gpa_marker("pass_threshold", pass_threshold)
    distinction_threshold = _gpa_marker("distinction_threshold", distinction_threshold)
    if (pass_threshold is not None and distinction_threshold is not None
            and pass_threshold >= distinction_threshold):
        raise ValueError(
            "pass_threshold must be below distinction_threshold, "
            f"got {pass_threshold!r} and {distinction_threshold!r}"
        )

    edge_kwargs: dict[str, Any] = {}
    if s.bar_edge:
        edge_kwargs = dict(marker_line_color=SURFACE, marker_line_width=s.bar_edge_width)

    fig = go.Figure()
    fig.add_trace(go.Histogram(
        x=gpas,
        nbinsx=s.bins,
        marker_color=SUCCESS,
        opacity=s.bar_opacity,
        name="GPA",
        hovertemplate="GPA: %{x:.2f}<br>Count: %{y}<extra></extra>",
        **edge_kwargs,
    ))
    if s.show_pass_line and pass_threshold is not None:
        fig.add_vline(x=pass_threshold, line_dash="dash", line_color=WARNING,
                      annotation_text=f"Pass: {pass_threshold:.2f}",
                      annotation_font_color=WARNING,
                      annotation_yshift=10)
    if s.show_dist_line and distinction_threshold is not None:
        fig.add_vline(x=distinction_threshold, line_dash="dash", line_color=ACCENT,
                      annotation_text=f"Distinction: {distinction_threshold:.2f}",
                      annotation_font_color=ACCENT,
                      annotation_yshift=-10)
    fig.update_layout(**_base_layout(
        xaxis_title=s.gpa_x_label,
        yaxis_title=s.gpa_y_label,
        showlegend=s.show_legend,
    ))
    return fig


def validation_radar(level_scores: dict[str, float]) -> go.Figure:
    """Share of assessed checks passed per category, as a radar chart."""
    categories = list(level_scores.keys())
    values = list(level_scores.values())
    # Close the polygon
    categories_closed = categories + [categories[0]]
    values_closed = values + [values[0]]

    fig = go.Figure()
    fig.add_trace(go.Scatterpolar(
        r=values_closed,
        theta=categories_closed,
        fill="toself",
        fillcolor="rgba(99, 102, 241, 0.15)",
        line=dict(color=ACCENT, width=2),
        marker=dict(size=6, color=ACCENT),
        name="Validation Score",
        hovertemplate="%{theta}: %{r:.0%}<extra></extra>",
    ))
    fig.update_layout(**_base_layout(
        polar=dict(
            bgcolor=SURFACE,
            radialaxis=dict(
                visible=True, range=[0, 1],
                gridcolor=BORDER, linecolor=BORDER,
                tickfont=dict(color=TEXT_MUTED, size=10),
            ),
            angularaxis=dict(
                gridcolor=BORDER, linecolor=BORDER,
                tickfont=dict(color=TEXT_SECONDARY, size=11),
            ),
        ),
        showlegend=False,
    ))
    return fig
