"""Plotly figures shared by the app and the HTML report."""
from __future__ import annotations

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go

RED, DARK, BLUE, GREEN, GREY = "#e11d48", "#0f172a", "#2563eb", "#059669", "#94a3b8"
FORMAT_COLORS = {"Long-form": RED, "Short": BLUE}
TEMPLATE = "plotly_white"


def _style(fig: go.Figure, height: int = 380) -> go.Figure:
    fig.update_layout(template=TEMPLATE, height=height, margin=dict(l=10, r=10, t=90, b=10),
                      font=dict(family="Inter, Arial", size=13), title=dict(y=0.97, yanchor="top"),
                      legend=dict(orientation="h", yanchor="bottom", y=1.01, x=0))
    return fig


def views_by_video(d: pd.DataFrame) -> go.Figure:
    fig = px.scatter(d, x="published_at", y="views", color="format", color_discrete_map=FORMAT_COLORS,
                     hover_name="title", log_y=True, size=d["performance"].fillna(1).clip(0.3, 6),
                     labels={"published_at": "Published", "views": "Views (log scale)", "format": ""},
                     title="Every video: views by publish date (bubble size = performance vs expected)")
    return _style(fig)


def uploads_per_month(monthly: pd.DataFrame) -> go.Figure:
    m = monthly.reset_index().melt(id_vars="publish_month", var_name="format", value_name="uploads")
    fig = px.bar(m, x="publish_month", y="uploads", color="format", color_discrete_map=FORMAT_COLORS,
                 labels={"publish_month": "", "uploads": "Uploads", "format": ""}, title="Uploads per month")
    return _style(fig, 320)


def group_bars(table: pd.DataFrame, by: str, title: str) -> go.Figure:
    t = table.copy()
    t["label"] = t[by].astype(str) if by != "hour" else t[by].map(lambda h: f"{int(h):02d}:00")
    t["color"] = t["enough_data"].map({True: RED, False: GREY})
    fig = go.Figure(go.Bar(x=t["label"], y=t["median_performance"], marker_color=t["color"],
                           text=[f"{v:.2f}×<br>{n} videos" for v, n in zip(t["median_performance"], t["videos"])],
                           textposition="outside", hovertemplate="%{x}: %{y:.2f}× typical<extra></extra>"))
    fig.add_hline(y=1, line_dash="dash", line_color=DARK, annotation_text="typical", annotation_position="top left")
    fig.update_layout(title=title, yaxis_title="Median views vs expected", xaxis_title="")
    return _style(fig)


def ranked_bars(table: pd.DataFrame, label_col: str, title: str, n: int = 15) -> go.Figure:
    t = table.head(n).iloc[::-1]
    fig = go.Figure(go.Bar(y=t[label_col], x=t["median_performance"], orientation="h",
                           marker_color=[RED if v >= 1 else GREY for v in t["median_performance"]],
                           text=[f"{v:.2f}× · {c}" for v, c in zip(t["median_performance"], t["videos"])],
                           textposition="outside"))
    fig.add_vline(x=1, line_dash="dash", line_color=DARK)
    fig.update_layout(title=title, xaxis_title="Median views vs expected (videos)")
    return _style(fig, max(320, 26 * len(t) + 80))


def growth_chart(daily: pd.DataFrame, proj: dict | None) -> go.Figure:
    fig = go.Figure(go.Bar(x=daily["date"], y=daily["views_gained"], name="Views gained per day", marker_color=RED))
    if proj:
        p = proj["daily"]
        fig.add_trace(go.Scatter(x=list(p["date"]) + list(p["date"])[::-1], y=list(p["high"]) + list(p["low"])[::-1],
                                 fill="toself", fillcolor="rgba(37,99,235,.15)", line=dict(width=0), mode="lines",
                                 name="95% interval"))
        fig.add_trace(go.Scatter(x=p["date"], y=p["views"], name="Projection (last 14-day average)", line=dict(color=BLUE, dash="dash", width=3)))
    fig.update_layout(title="Channel views gained per day (from saved snapshots)", yaxis_title="Views")
    return _style(fig)


def retention_chart(rb: pd.DataFrame) -> go.Figure:
    fig = px.bar(rb, x="duration_bucket", y="median", text=rb["median"].map(lambda v: f"{v:.0%}"),
                 labels={"duration_bucket": "Video length", "median": "Average percentage viewed"},
                 title="Retention by video length (long-form, from your Studio export)",
                 color_discrete_sequence=[RED])
    fig.update_yaxes(tickformat=".0%")
    return _style(fig, 340)
