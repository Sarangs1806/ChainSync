"""Folium maps of plans, moves and proposed sites."""

from __future__ import annotations

from html import escape
from typing import Any

import folium
import numpy as np
import pandas as pd
from streamlit_folium import st_folium

from ..geo import distance_matrix
from ..network import Network
from ..planning import Plan
from ..scenario import ScenarioResult
from ..siting import SitePlan
from .charts import _LIGHT, depot_colour

_MOVED = "#d9480f"
_STAYED = "#8a93a0"
_CLOSED = "#666666"
_LABEL_GAP_KM = 5.0


def _base_map(network: Network, *, fit: bool = True) -> folium.Map:
    points = network.shop_coordinates
    low, high = points.min(axis=0), points.max(axis=0)
    chart = folium.Map(
        ((low + high) / 2).tolist(),
        zoom_start=10,
        tiles=None,
        control_scale=True,
        prefer_canvas=True,
    )
    folium.TileLayer("OpenStreetMap", control=False, class_name="quiet-tiles").add_to(chart)
    # Muted tiles keep the shops and depots in front.
    root: Any = chart.get_root()
    root.header.add_child(
        folium.Element(
            "<style>.quiet-tiles{filter:grayscale(1) brightness(1.08) opacity(.7)}</style>"
        )
    )
    if fit:
        chart.fit_bounds([low.tolist(), high.tolist()])
    return chart


def _shop_layer(
    network: Network, colours: list[str], tips: list[str], radius: list[float]
) -> folium.GeoJson:
    """One GeoJSON layer is far lighter than a thousand separate Folium markers."""
    features = [
        {
            "type": "Feature",
            "geometry": {"type": "Point", "coordinates": [round(lon, 6), round(lat, 6)]},
            "properties": {"colour": colour, "tip": tip, "radius": size},
        }
        for (lat, lon), colour, tip, size in zip(
            network.shop_coordinates.tolist(), colours, tips, radius, strict=True
        )
    ]
    return folium.GeoJson(
        {"type": "FeatureCollection", "features": features},
        marker=folium.CircleMarker(radius=4, weight=1, color="#ffffff", fill=True),
        style_function=lambda feature: {
            "fillColor": feature["properties"]["colour"],
            "fillOpacity": 0.9,
            "color": "#ffffff",
            "weight": 0.8,
            "radius": feature["properties"]["radius"],
        },
        tooltip=folium.GeoJsonTooltip(fields=["tip"], labels=False),
    )


def _label(
    chart: folium.Map,
    position: tuple[float, float],
    text: str,
    colour: str,
    tip: str,
    shift: str = "-50%",
) -> None:
    html = (
        f'<div style="transform:translate(-50%,{shift});width:max-content;padding:3px 8px;'
        f"border-radius:6px;background:#ffffff;border:2px solid {colour};color:#191919;"
        f'font:600 12px system-ui,sans-serif;box-shadow:0 1px 4px rgba(0,0,0,.25)">'
        f"{escape(text)}</div>"
    )
    folium.Marker(
        position, icon=folium.DivIcon(html=html, icon_size=(0, 0)), tooltip=escape(tip)
    ).add_to(chart)


def _depot_labels(chart: folium.Map, plan: Plan) -> None:
    depots = plan.network.depots
    points = np.array([(depot.latitude, depot.longitude) for depot in depots])
    gaps = distance_matrix(points, points)
    for i, depot in enumerate(depots):
        # Two depots stand close together in the city: their labels go above and below.
        close = [j for j in range(len(depots)) if j != i and gaps[i, j] < _LABEL_GAP_KM]
        shift = "-50%"
        if close:
            shift = "-105%" if depot.latitude > max(points[close, 0]) else "5%"
        is_open = bool(plan.open_mask[i])
        _label(
            chart,
            (depot.latitude, depot.longitude),
            depot.name if is_open else f"{depot.name} (closed)",
            depot_colour(depot.code) if is_open else _CLOSED,
            f"{plan.utilisation[i]:.0%} of capacity used" if is_open else "Closed",
            shift,
        )


def _render(chart: folium.Map, network: Network, key: str, height: int = 560) -> None:
    key = f"{key}_{network.metric.name}"
    st_folium(chart, key=key, height=height, use_container_width=True, returned_objects=[])


def plan_map(plan: Plan, key: str, height: int = 560) -> None:
    """Shops coloured by the depot that serves them."""
    network = plan.network
    codes = np.array(network.depot_codes)[plan.assignment]
    chart = _base_map(network)
    tips = [
        f"Shop {shop}: {code}, {km:.1f} km, {kg:,.0f} kg"
        for shop, code, km, kg in zip(
            network.shop_ids, codes, plan.assigned_km, plan.demand, strict=True
        )
    ]
    _shop_layer(network, [depot_colour(c) for c in codes], tips, [4] * len(tips)).add_to(chart)
    _depot_labels(chart, plan)
    _render(chart, network, key, height)


def scenario_map(result: ScenarioResult, key: str) -> None:
    """Shops that change depot, each with a line to the new depot."""
    plan, network = result.plan, result.plan.network
    moved = plan.moved_from(result.baseline)
    codes = np.array(network.depot_codes)
    chart = _base_map(network)
    lines = [
        [
            network.shop_coordinates[i].tolist(),
            [
                network.depots[plan.assignment[i]].latitude,
                network.depots[plan.assignment[i]].longitude,
            ],
        ]
        for i in np.flatnonzero(moved)
    ]
    if lines:
        folium.PolyLine(lines, color=_MOVED, weight=1, opacity=0.45).add_to(chart)
    tips = [
        f"Shop {shop}: {codes[old]} to {codes[new]}" if old != new else f"Shop {shop}: {codes[new]}"
        for shop, old, new in zip(
            network.shop_ids, result.baseline.assignment, plan.assignment, strict=True
        )
    ]
    _shop_layer(
        network,
        [_MOVED if m else _STAYED for m in moved],
        tips,
        [5.0 if m else 3.0 for m in moved],
    ).add_to(chart)
    _depot_labels(chart, plan)
    _render(chart, network, key)


def access_map(network: Network, chosen: list[int], key: str) -> None:
    """Given shops, each with a line to the point where it joins the road."""
    road = network.road
    # This map starts in a hidden tab, where Leaflet has no size to fit to.
    chart = _base_map(network, fit=False)
    lines = [[network.shop_coordinates[i].tolist(), road.points[i].tolist()] for i in chosen]
    if lines:
        folium.PolyLine(lines, color="#191919", weight=2).add_to(chart)
    for i in chosen:
        folium.CircleMarker(
            network.shop_coordinates[i].tolist(),
            radius=7,
            color="#ffffff",
            weight=1.5,
            fill=True,
            fill_color=_LIGHT[0] if road.water[i] else _MOVED,
            fill_opacity=0.95,
            tooltip=f"Shop {network.shop_ids[i]}: {road.gap_km[i] * 1000:,.0f} m from the road",
        ).add_to(chart)
    _render(chart, network, key)


def site_map(plan: SitePlan, network: Network, table: pd.DataFrame, key: str) -> None:
    """Proposed sites, their shops and today's depots."""
    chart = _base_map(network)
    colours = [_LIGHT[i % len(_LIGHT)] if i < len(_LIGHT) else _STAYED for i in plan.assignment]
    tips = [
        f"Shop {shop}: site {site + 1}"
        for shop, site in zip(network.shop_ids, plan.assignment, strict=True)
    ]
    _shop_layer(network, colours, tips, [4] * len(tips)).add_to(chart)
    for depot in network.depots:
        folium.Marker(
            (depot.latitude, depot.longitude),
            icon=folium.DivIcon(
                html='<div style="width:12px;height:12px;background:#191919;border:2px solid #fff;'
                'transform:translate(-50%,-50%) rotate(45deg)"></div>',
                icon_size=(0, 0),
            ),
            tooltip=f"{escape(depot.name)} (depot today)",
        ).add_to(chart)
    for row in table.itertuples():
        _label(
            chart,
            (row.latitude, row.longitude),
            f"Site {row.site}",
            _LIGHT[(row.site - 1) % len(_LIGHT)],
            f"{row.shops} shops",
        )
    _render(chart, network, key)
