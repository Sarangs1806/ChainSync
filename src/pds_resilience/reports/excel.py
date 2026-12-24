"""Excel workbooks for plans and scenarios."""

from __future__ import annotations

from io import BytesIO

import pandas as pd

from .. import __version__
from ..labels import capacity_sentence, distance_basis, existing_note, period_label
from ..planning import Method, Plan
from ..scenario import ScenarioResult

_FORMATS = {
    "utilisation": "0.0%",
    "capacity_limit": "0%",
    "demand_kg": "#,##0",
    "capacity_kg": "#,##0",
    "latitude": "0.000000",
    "longitude": "0.000000",
}


def _settings(plan: Plan) -> list[tuple[str, object]]:
    config = plan.config
    return [
        ("Penalty weight (alpha)", config.utilisation_weight),
        ("Capacity limit", f"{config.capacity_limit:.0%}"),
        ("Vehicle capacity (kg)", config.vehicle_capacity_kg),
        ("Largest gap between paired shops (km)", config.pair_max_separation_km),
        ("Smallest saving for a pair (km)", config.pair_min_saving_km),
        ("Largest added distance per shop (km)", config.max_extra_km or "No limit"),
        ("Distance basis", distance_basis(plan.network)),
        ("Software version", __version__),
    ]


def _measures(plan: Plan) -> list[tuple[str, object]]:
    return [
        ("Method", plan.label),
        ("Demand used", period_label(plan.period)),
        (
            "Closed depots",
            ", ".join(
                code
                for code, is_open in zip(plan.network.depot_codes, plan.open_mask, strict=True)
                if not is_open
            )
            or "None",
        ),
        ("Direct distance (km)", round(plan.direct_km, 1)),
        ("Delivery distance with pairing (km)", round(plan.delivery_km, 1)),
        ("Busiest depot (share of capacity)", f"{plan.peak_utilisation:.1%}"),
        ("Capacity check", capacity_sentence(plan)),
    ]


def _write(sheets: dict[str, pd.DataFrame]) -> bytes:
    buffer = BytesIO()
    with pd.ExcelWriter(buffer, engine="xlsxwriter") as writer:
        book = writer.book
        header = book.add_format(
            {"bold": True, "bg_color": "#0E3D7E", "font_color": "#FFFFFF", "valign": "vcenter"}
        )
        for name, frame in sheets.items():
            labels = [str(column).replace("_", " ").capitalize() for column in frame.columns]
            frame.to_excel(writer, sheet_name=name, index=False, header=False, startrow=1)
            sheet = writer.sheets[name]
            for index, (column, label) in enumerate(zip(frame.columns, labels, strict=True)):
                sheet.write(0, index, label, header)
                pattern = _FORMATS.get(str(column))
                if pattern is None and pd.api.types.is_float_dtype(frame[column]):
                    pattern = "#,##0.0"
                longest = frame[column].astype(str).str.len().max() if len(frame) else 0
                numeric = pd.api.types.is_numeric_dtype(frame[column])
                width = max(len(label), 12 if numeric else min(int(longest), 70)) + 2
                sheet.set_column(
                    index,
                    index,
                    width,
                    book.add_format({"num_format": pattern}) if pattern else None,
                )
            sheet.freeze_panes(1, 0)
            if len(frame) > 20:
                sheet.autofilter(0, 0, len(frame), len(frame.columns) - 1)
    return buffer.getvalue()


def plan_workbook(plan: Plan, reference: Plan | None = None) -> bytes:
    rows = _measures(plan) + _settings(plan)
    if Method.EXISTING in (plan.label, reference.label if reference else None):
        rows.append(("Existing assignment", existing_note(plan.network)))
    summary = pd.DataFrame(rows, columns=["item", "value"])
    return _write(
        {
            "Summary": summary,
            "Depots": plan.depot_table(),
            "Shops": plan.shop_table(reference),
        }
    )


def scenario_workbook(result: ScenarioResult) -> bytes:
    plan = result.plan
    summary = [
        ("Scenario", result.name),
        *_measures(plan),
        ("Shops that change depot", result.moved),
        ("Change in direct distance (km)", round(result.extra_direct_km, 1)),
        *_settings(plan),
    ]
    shops = plan.shop_table(result.baseline)
    return _write(
        {
            "Summary": pd.DataFrame(summary, columns=["item", "value"]),
            "Depots": plan.depot_table(),
            "Moved shops": shops[shops["moved"]].drop(columns="moved"),
            "All shops": shops,
        }
    )
