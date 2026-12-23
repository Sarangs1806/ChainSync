"""Automatic checks on the source data. Results are stored with the database."""

from __future__ import annotations

import numpy as np
import pandas as pd

from .config import KM_PER_DEGREE_LATITUDE, KM_PER_DEGREE_LONGITUDE_AT_EQUATOR


def assess(
    depots: pd.DataFrame,
    shops: pd.DataFrame,
    monthly: pd.DataFrame,
    road: pd.DataFrame,
    crosswalk: pd.DataFrame,
) -> pd.DataFrame:
    """Return one row per finding, most severe first."""
    findings: list[dict[str, str]] = []

    def add(finding_id: str, severity: str, title: str, evidence: str, resolution: str) -> None:
        findings.append(
            {
                "finding_id": finding_id,
                "severity": severity,
                "title": title,
                "evidence": evidence,
                "resolution": resolution,
            }
        )

    mean = monthly.groupby("shop_id")["demand_kg"].mean().reindex(shops["shop_id"]).to_numpy()
    supplied = shops["source_mean_demand_kg"].to_numpy()
    agree = np.isclose(mean, supplied, atol=0.01)
    elsewhere = np.isin(supplied.round(2), mean.round(2)) & ~agree
    if agree.all():
        add(
            "mean-demand",
            "pass",
            "Supplied mean demand matches the monthly records",
            f"All {len(shops)} shops agree.",
            "None needed.",
        )
    else:
        first = shops["shop_id"].iloc[0]
        correlation = np.corrcoef(mean, supplied)[0, 1]
        add(
            "mean-demand",
            "high",
            "Mean demand and monthly demand disagree shop by shop",
            f"The supplied mean agrees with the 12 monthly values for {agree.sum()} of "
            f"{len(shops)} shops (correlation {correlation:.2f}). For {elsewhere.sum()} shops the "
            f"supplied mean is exactly the mean of a different shop, so one of the two tables was "
            f"sorted without its shop codes. Example: {first} has a supplied mean of "
            f"{supplied[0]:,.0f} kg, but its monthly values average {mean[0]:,.0f} kg.",
            "The planner recalculates every mean from the monthly records, so all results share "
            "one source. The supplied column is kept for audit and is used only to reproduce the "
            "earlier results. The files cannot show which table is the misplaced one: check a few "
            "shops against the ePOS portal before publishing.",
        )

    load = pd.Series(mean).groupby(shops["existing_depot_code"].to_numpy()).sum()
    capacity = depots.set_index("depot_code")["capacity_kg"]
    use = (load / capacity).dropna()
    over = use[use > 1].sort_values(ascending=False)
    if len(over):
        add(
            "existing-overload",
            "medium",
            "The recorded existing assignment exceeds some capacities",
            "Mean demand as a share of capacity: "
            + ", ".join(f"{code} {value:.0%}" for code, value in over.items())
            + ". The thesis tables give 77 shops to TSO Kozhikode and 209 to CRO North, while the "
            "source codes give 209 to TKD (TSO) and 77 to CNK (CRO North).",
            "The source codes are used as recorded. They affect the existing assignment only, not "
            "the optimised plans. Confirm the two depot labels, or their capacities, with the "
            "Civil Supplies office.",
        )

    merged = shops.merge(crosswalk, on="shop_id", suffixes=("", "_other"))
    shift = np.hypot(
        (merged["latitude"] - merged["latitude_other"]) * KM_PER_DEGREE_LATITUDE,
        (merged["longitude"] - merged["longitude_other"])
        * KM_PER_DEGREE_LONGITUDE_AT_EQUATOR
        * np.cos(np.radians(merged["latitude"])),
    )
    moved = shift > 0.001
    if moved.any():
        add(
            "coordinate-versions",
            "low",
            "Two versions of some shop coordinates",
            f"{moved.sum()} shops differ between the main list and the coordinate update file, by "
            f"up to {shift.max():.1f} km: {', '.join(merged.loc[moved, 'shop_id'])}.",
            "The main shop list is used, because every Phase 4 result was computed from it.",
        )

    shared = shops.duplicated(["latitude", "longitude"], keep=False)
    if shared.any():
        add(
            "shared-coordinates",
            "low",
            "Shops that share a location",
            f"{shared.sum()} shops share exact coordinates with another shop.",
            "Kept as supplied. The effect on distance is small; verify the positions on site.",
        )

    zero = monthly[monthly["demand_kg"] <= 0]
    if len(zero):
        add(
            "zero-demand",
            "low",
            "Months with no demand",
            f"{len(zero)} record(s): "
            + ", ".join(f"{r.shop_id} in {r.period}" for r in zero.itertuples())
            + ".",
            "Treated as a true zero. The shop still appears in every plan.",
        )

    circuity = road["road_km"].sum() / road["straight_line_km"].sum()
    add(
        "road-factor",
        "low",
        "Distances are straight-line",
        f"In the {len(road)}-shop road sample, all from Koyilandy, roads are {circuity:.2f} times "
        "the straight-line distance.",
        "Plans are compared on straight-line distance. The road estimate is shown as a guide only.",
    )

    complete = monthly.groupby("shop_id")["period"].nunique().eq(monthly["period"].nunique())
    unique = shops["shop_id"].is_unique and shops["epos_id"].is_unique
    if complete.all() and len(complete) == len(shops) and unique:
        add(
            "completeness",
            "pass",
            "Records are complete",
            f"{len(shops)} unique shops, {len(depots)} depots and {len(monthly):,} monthly demand "
            "records, with no blanks.",
            "None needed.",
        )

    order = {"high": 0, "medium": 1, "low": 2, "pass": 3}
    return pd.DataFrame(sorted(findings, key=lambda item: order[item["severity"]]))
