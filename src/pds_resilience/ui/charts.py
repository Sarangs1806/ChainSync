"""Plotly charts. Colours follow one validated palette in light and dark mode."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from ..labels import period_label
from ..planning import Plan

# One fixed colour per depot (validated categorical order), so that a depot looks the same
# on every page and a closure never repaints the others.
_DEPOT_SLOTS = {"VDK": 0, "KYD": 1, "TSY": 2, "CNK": 3, "TKD": 4, "CSK": 5}
_LIGHT = ("#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647")
_DARK = ("#338ced", "#e76624", "#00a888", "#d28e05", "#e24d8b", "#0aac23", "#9887ef", "#eb6263")


@dataclass(frozen=True)
class Palette:
    series: tuple[str, ...]
    text: str
    muted: str
    grid: str
    surface: str
    neutral: str
    critical: str = "#dc3c3d"


def is_dark() -> bool:
    return st.context.theme.type == "dark"


def palette() -> Palette:
    if is_dark():
        return Palette(_DARK, "#efefef", "#9c9c9c", "#34373a", "#191919", "#6b6f75")
    return Palette(_LIGHT, "#191919", "#666666", "#e6e9ee", "#ffffff", "#a9b0ba")


def depot_colour(code: str) -> str:
    """Fixed map colour. The light steps are used because the map tiles are always light."""
    return _LIGHT[_DEPOT_SLOTS.get(code, 6)]


def _figure(height: int, **layout: object) -> go.Figure:
    colours = palette()
    figure = go.Figure()
    figure.update_layout(
        height=height,
        margin={"l": 8, "r": 16, "t": 28, "b": 8},
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font={"color": colours.text, "size": 13, "family": "Source Sans, sans-serif"},
        hoverlabel={"font": {"size": 13}},
        legend={"orientation": "h", "y": 1.02, "yanchor": "bottom", "x": 0, "title": None},
        barcornerradius=4,
        **layout,
    )
    axis = {
        "gridcolor": colours.grid,
        "zeroline": False,
        "automargin": True,
        "tickfont": {"color": colours.muted},
        "title_font": {"color": colours.muted},
    }
    figure.update_xaxes(**axis)
    figure.update_yaxes(**axis)
    return figure


def show(figure: go.Figure, key: str) -> None:
    st.plotly_chart(figure, key=key, theme=None, config={"displayModeBar": False})


def utilisation_bars(plans: list[Plan], limit: float) -> go.Figure:
    """Share of capacity used per depot, for one or two plans."""
    colours = palette()
    figure = _figure(120 + 52 * plans[0].network.n_depots, barmode="group", bargap=0.35)
    names = [depot.name for depot in plans[0].network.depots]
    fills = [colours.neutral, colours.series[0]] if len(plans) == 2 else [colours.series[0]]
    top = max(1.1, *(plan.peak_utilisation for plan in plans)) * 1.12
    for plan, fill in zip(plans, fills, strict=True):
        figure.add_bar(
            y=names,
            x=plan.utilisation,
            name=plan.label,
            orientation="h",
            # Plotly shrinks inside labels to clear rounded corners, so these bars are square.
            marker={"color": fill, "cornerradius": 0},
            text=[
                f"{value:.0%}" if is_open else "Closed"
                for value, is_open in zip(plan.utilisation, plan.open_mask, strict=True)
            ],
            # Long bars carry their value inside, clear of the capacity line.
            textposition=["inside" if value > 0.45 else "outside" for value in plan.utilisation],
            insidetextanchor="end",
            constraintext="none",
            textangle=0,
            cliponaxis=False,
            insidetextfont={
                "color": "#ffffff" if fill == colours.series[0] else "#191919",
                "size": 12,
            },
            outsidetextfont={"color": colours.text},
            customdata=np.column_stack((plan.loads / 1000, plan.network.capacity / 1000)),
            hovertemplate="%{y}<br>%{x:.1%} of capacity<br>%{customdata[0]:,.0f} t of "
            "%{customdata[1]:,.0f} t<extra>" + plan.label + "</extra>",
        )
    figure.add_vline(
        x=limit,
        line={"color": colours.muted, "width": 1.5, "dash": "6px,4px"},
        annotation={
            "text": f"Limit {limit:.0%}",
            "font": {"color": colours.muted, "size": 12},
            "yanchor": "bottom",
            "y": 1,
        },
    )
    figure.update_xaxes(tickformat=".0%", range=[0, top])
    figure.update_yaxes(autorange="reversed", showgrid=False, tickfont={"color": colours.text})
    figure.update_layout(showlegend=len(plans) > 1, legend_y=1.08)
    return figure


def method_bars(plans: list[Plan]) -> go.Figure:
    """Direct distance by method; plans that break a capacity limit are grey."""
    colours = palette()
    figure = _figure(230, bargap=0.45)
    for feasible, name, fill in (
        (True, "Within every capacity limit", colours.series[0]),
        (False, "Over a capacity limit", colours.neutral),
    ):
        chosen = [plan for plan in plans if plan.feasible is feasible]
        figure.add_bar(
            y=[plan.label for plan in chosen],
            x=[plan.direct_km for plan in chosen],
            name=name,
            orientation="h",
            marker_color=fill,
            text=[f"{plan.direct_km:,.0f}" for plan in chosen],
            textposition="outside",
            cliponaxis=False,
            hovertemplate="%{y}<br>%{x:,.1f} km<extra></extra>",
        )
    figure.update_xaxes(
        title="Direct distance (km)",
        tickformat=",",
        range=[0, max(plan.direct_km for plan in plans) * 1.2],
    )
    figure.update_yaxes(
        categoryorder="array",
        categoryarray=[plan.label for plan in plans][::-1],
        showgrid=False,
        tickfont={"color": colours.text},
    )
    return figure


def tradeoff_chart(penalty: pd.DataFrame, frontier: pd.DataFrame, alpha: float) -> go.Figure:
    colours = palette()
    figure = _figure(360)
    marker = {"size": 9, "line": {"color": colours.surface, "width": 2}}
    figure.add_scatter(
        x=frontier["peak_utilisation"],
        y=frontier["direct_km"],
        mode="lines+markers",
        name="Shortest possible",
        line={"color": colours.series[0], "width": 2},
        marker={**marker, "color": colours.series[0]},
        hovertemplate="Busiest depot %{x:.0%}<br>%{y:,.0f} km<extra>Shortest possible</extra>",
    )
    figure.add_scatter(
        x=penalty["peak_utilisation"],
        y=penalty["direct_km"],
        mode="markers",
        name="Penalty function",
        marker={**marker, "color": colours.series[1], "size": 11},
        customdata=penalty["setting"],
        hovertemplate="Weight %{customdata:g}<br>Busiest depot %{x:.0%}<br>%{y:,.0f} km"
        "<extra>Penalty function</extra>",
    )
    labelled = penalty[penalty["setting"].isin({0.0, alpha, float(penalty["setting"].max())})]
    for row in labelled.itertuples():
        figure.add_annotation(
            x=row.peak_utilisation,
            y=row.direct_km,
            text=f"Weight {row.setting:g}",
            showarrow=False,
            xanchor="left",
            xshift=10,
            font={"color": colours.muted, "size": 12},
        )
    high = max(frontier["peak_utilisation"].max(), penalty["peak_utilisation"].max())
    figure.update_xaxes(
        title="Load on the busiest depot (share of capacity)",
        tickformat=".0%",
        range=[frontier["peak_utilisation"].min() - 0.02, high + 0.045],
    )
    figure.update_yaxes(title="Direct distance (km)", tickformat=",")
    return figure


def monthly_load_chart(table: pd.DataFrame) -> go.Figure:
    colours = palette()
    months = [period_label(period)[:3] + " " + period[2:4] for period in table["period"]]
    figure = _figure(320, hovermode="x unified")
    for column, name, colour in (
        ("baseline_peak_utilisation", "If no shop moves", colours.neutral),
        ("peak_utilisation", "After re-clustering", colours.series[0]),
    ):
        if table[column].notna().any():
            figure.add_scatter(
                x=months,
                y=table[column],
                name=name,
                mode="lines+markers",
                line={"color": colour, "width": 2},
                marker={"size": 8, "line": {"color": colours.surface, "width": 2}},
                hovertemplate="%{y:.0%}",
            )
    figure.add_hline(
        y=1,
        line={"color": colours.muted, "width": 1.5, "dash": "6px,4px"},
        annotation={
            "text": "Capacity 100%",
            "font": {"color": colours.muted},
            "xanchor": "right",
            "x": 1,
            "yanchor": "top",
        },
    )
    figure.update_xaxes(showgrid=False)
    figure.update_yaxes(title="Busiest depot", tickformat=".0%")
    return figure


def monthly_bars(
    periods: Sequence[str], values: Sequence[float], title: str, unit: str = ""
) -> go.Figure:
    colours = palette()
    months = [f"{period_label(period)[:3]}<br>{period[:4]}" for period in periods]
    figure = _figure(260, bargap=0.4)
    figure.add_bar(
        x=months,
        y=values,
        marker_color=colours.series[0],
        customdata=[period_label(period) for period in periods],
        hovertemplate="%{customdata}<br>%{y:,.0f}" + unit + "<extra></extra>",
    )
    figure.update_xaxes(showgrid=False, tickangle=0, tickfont={"size": 11})
    figure.update_yaxes(title=title, tickformat=",")
    return figure


def utilisation_heatmap(plans: dict[str, Plan]) -> go.Figure:
    """Depot by month, after re-clustering."""
    colours = palette()
    first = next(iter(plans.values()))
    values = np.array([plan.utilisation for plan in plans.values()]).T
    values = np.where(first.open_mask[:, None], values, np.nan)
    ramp = (
        ["#1b2f49", "#1757ac", "#338ced", "#9dc8f7"]
        if is_dark()
        else ["#eaf3fe", "#9dc8f7", "#338ced", "#0e3d7e"]
    )
    months = [period_label(period)[:3] + " " + period[2:4] for period in plans]
    figure = _figure(300)
    figure.add_heatmap(
        x=months,
        y=[depot.name for depot in first.network.depots],
        z=values,
        zmin=0,
        zmax=1,
        colorscale=[[i / 3, colour] for i, colour in enumerate(ramp)],
        xgap=2,
        ygap=2,
        texttemplate="%{z:.0%}",
        textfont={"size": 12},
        showscale=False,
        hovertemplate="%{y}, %{x}<br>%{z:.1%} of capacity<extra></extra>",
    )
    figure.update_xaxes(showgrid=False)
    figure.update_yaxes(autorange="reversed", showgrid=False, tickfont={"color": colours.text})
    return figure


def elbow_chart(table: pd.DataFrame, recommended: int, selected: int) -> go.Figure:
    colours = palette()
    figure = _figure(320)
    figure.add_scatter(
        x=table["k"],
        y=table["total_km"],
        mode="lines+markers",
        showlegend=False,
        line={"color": colours.series[0], "width": 2},
        marker={
            "size": 9,
            "color": colours.series[0],
            "line": {"color": colours.surface, "width": 2},
        },
        customdata=np.column_stack((table["improvement"].fillna(0), table["largest_load"])),
        hovertemplate="%{x} depots<br>%{y:,.0f} km<br>%{customdata[0]:.1%} shorter than one "
        "fewer<br>Largest load %{customdata[1]:.0%} of capacity<extra></extra>",
    )
    notes = {recommended: "Recommended"}
    if selected in set(table["k"]) and selected != recommended:
        notes[selected] = "Selected"
    for k, text in notes.items():
        figure.add_annotation(
            x=k,
            y=float(table.loc[table["k"] == k, "total_km"].iloc[0]),
            text=f"{text}: {k}",
            showarrow=True,
            arrowhead=0,
            ax=26,
            ay=-44,
            arrowcolor=colours.muted,
            font={"color": colours.text},
        )
    figure.update_xaxes(title="Number of depots", dtick=1, showgrid=False)
    figure.update_yaxes(title="Direct distance (km)", tickformat=",", rangemode="tozero")
    return figure
