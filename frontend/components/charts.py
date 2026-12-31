"""Plotly charts for GaitGuard. Missing measurements are left out, never drawn as 0."""

from __future__ import annotations

from typing import Any

import pandas as pd
import plotly.graph_objects as go

from config import GAIT_METRICS, PALETTE, SESSION_STATUS_LABELS


def get_value(session: dict[str, Any], metric: str, side: str = "both") -> float | None:
    """Return one stored measurement of a session, or None if it is missing."""
    return session["measurements"].get((metric, side), {}).get("value")


def _apply_base_layout(fig: go.Figure, title: str, height: int = 350) -> go.Figure:
    fig.update_layout(
        title={"text": title, "font": {"size": 15, "color": PALETTE["navy"]}},
        height=height,
        margin={"l": 24, "r": 24, "t": 52, "b": 32},
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(248,250,252,0.7)",
        font={"family": "Inter, sans-serif", "color": PALETTE["navy"], "size": 12},
        legend={"orientation": "h", "yanchor": "bottom", "y": 1.02, "xanchor": "right", "x": 1},
    )
    fig.update_xaxes(showgrid=True, gridcolor="#E2E8F0", zeroline=False)
    fig.update_yaxes(showgrid=True, gridcolor="#E2E8F0", zeroline=False)
    return fig


def build_progress_chart(sessions: list[dict[str, Any]], metric: str) -> go.Figure | None:
    """Line chart of one measurement over time, or None if nothing was measured."""
    label, unit, _ = GAIT_METRICS[metric]
    points = [(s["created_at"], get_value(s, metric)) for s in reversed(sessions)]
    if all(value is None for _, value in points):
        return None
    fig = go.Figure(
        go.Scatter(
            x=[p[0] for p in points],
            y=[p[1] for p in points],
            mode="lines+markers",
            line={"color": PALETTE["primary"], "width": 3},
            marker={"size": 9},
        )
    )
    _apply_base_layout(fig, f"{label} Over Time")
    fig.update_yaxes(title=unit)
    fig.update_xaxes(title="Session Date")
    return fig


def build_left_right_chart(session: dict[str, Any]) -> go.Figure | None:
    """Left and right values, for measurements where both sides were measured."""
    rows = []
    for metric, (label, unit, _) in GAIT_METRICS.items():
        left, right = get_value(session, metric, "left"), get_value(session, metric, "right")
        if left is not None and right is not None:
            rows.append((f"{label} ({unit})", left, right))
    if not rows:
        return None
    labels = [r[0] for r in rows]
    fig = go.Figure(
        [
            go.Bar(name="Left", x=labels, y=[r[1] for r in rows], marker_color=PALETTE["secondary"]),
            go.Bar(name="Right", x=labels, y=[r[2] for r in rows], marker_color=PALETTE["primary"]),
        ]
    )
    fig.update_layout(barmode="group")
    return _apply_base_layout(fig, "Left and Right Comparison")


def build_phase_donut_chart(session: dict[str, Any]) -> go.Figure | None:
    """Measured stance and swing phase, if both exist."""
    stance, swing = get_value(session, "stance_phase"), get_value(session, "swing_phase")
    if stance is None or swing is None:
        return None
    fig = go.Figure(
        go.Pie(
            labels=["Stance Phase", "Swing Phase"],
            values=[stance, swing],
            hole=0.58,
            marker={"colors": [PALETTE["primary"], PALETTE["secondary"]]},
        )
    )
    return _apply_base_layout(fig, "Gait Cycle Phase Split")


def _count_axis(fig: go.Figure, highest: int) -> None:
    """Show whole numbers only; small counts would otherwise get half steps."""
    fig.update_yaxes(title="Sessions", tickformat="d", rangemode="tozero", dtick=1 if highest <= 8 else None)


def build_monthly_sessions_chart(sessions: list[dict[str, Any]]) -> go.Figure:
    """Number of uploaded sessions per month."""
    months = pd.Series([s["created_at"][:7] for s in sessions]).value_counts().sort_index()
    fig = go.Figure(go.Bar(x=list(months.index), y=months.tolist(), marker_color=PALETTE["primary"]))
    _apply_base_layout(fig, "Sessions per Month")
    fig.update_xaxes(title="Month", type="category")
    _count_axis(fig, max(months))
    return fig


def build_status_chart(sessions: list[dict[str, Any]]) -> go.Figure:
    """Number of sessions by processing status (not a clinical status)."""
    counts = pd.Series([SESSION_STATUS_LABELS[s["status"]] for s in sessions]).value_counts()
    fig = go.Figure(go.Bar(x=list(counts.index), y=counts.tolist(), marker_color=PALETTE["secondary"]))
    _apply_base_layout(fig, "Sessions by Processing Status")
    _count_axis(fig, max(counts))
    return fig
