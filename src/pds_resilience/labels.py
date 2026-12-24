"""Wording shared by the interface and the reports."""

from __future__ import annotations

from datetime import date

from .config import MODELLED_SHOP_COUNTS
from .network import MEAN_PERIOD, Metric, Network
from .planning import Plan
from .scenario import ScenarioResult


def period_label(period: str) -> str:
    if period == MEAN_PERIOD:
        return "Average month"
    return date(int(period[:4]), int(period[5:]), 1).strftime("%B %Y")


def distance_basis(network: Network) -> str:
    kind = "road" if network.metric is Metric.ROAD else "straight-line"
    return f"One-way {kind} distance"


def existing_note(network: Network) -> str:
    """What the existing assignment is. Shown wherever a figure is measured against it."""
    counts = ", ".join(f"{code} {count}" for code, count in MODELLED_SHOP_COUNTS.items())
    return (
        f"The existing assignment is modelled for the {network.modelled.sum()} shops of the three "
        f"Kozhikode city depots, because their locations in the source look generated. It is the "
        f"most compact arrangement with the shop counts of the thesis ({counts}). The "
        "other shops keep their recorded depot."
    )


def capacity_sentence(plan: Plan) -> str:
    if plan.feasible:
        return "Every open depot stays within its capacity limit."
    parts = [
        f"{code} at {plan.utilisation[plan.network.depot_codes.index(code)]:.0%}"
        for code in plan.overloaded
    ]
    return f"Over the capacity limit: {', '.join(parts)}."


def scenario_title(closed: tuple[str, ...], period: str) -> str:
    closure = f"{', '.join(closed)} closed" if closed else "All depots open"
    month = "average month" if period == MEAN_PERIOD else period_label(period)
    return f"{closure}, {month}"


def signed_km(value: float) -> str:
    return "no change" if abs(value) < 0.5 else f"{value:+,.0f} km"


def scenario_sentence(result: ScenarioResult) -> str:
    plan = result.plan
    n = plan.network.n_shops
    if result.moved == 0:
        return f"No shop needs to move. {capacity_sentence(plan)}"
    change = result.extra_direct_km
    direction = "adds" if change >= 0 else "saves"
    noun = "shop changes" if result.moved == 1 else "shops change"
    return (
        f"{result.moved:,} of {n:,} {noun} depot, which {direction} {abs(change):,.0f} km of "
        f"direct distance. {capacity_sentence(plan)}"
    )
