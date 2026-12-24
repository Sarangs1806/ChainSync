"""Automatic checks on the source data. Results are stored with the database."""

from __future__ import annotations

from collections.abc import Callable

import numpy as np
import pandas as pd

from .alignment import pattern_fit
from .config import (
    KM_PER_DEGREE_LATITUDE,
    KM_PER_DEGREE_LONGITUDE_AT_EQUATOR,
    MODELLED_SHOP_COUNTS,
)
from .geo import FloatArray, distance_matrix

REMOTE_GAP_M = 200
"""Shops further than this from a mapped road are listed for checking."""

_Add = Callable[[str, str, str, str, str], None]


def _by_shop(shops: pd.DataFrame, monthly: pd.DataFrame, column: str) -> FloatArray:
    wide = monthly.pivot(index="shop_id", columns="period", values=column)
    return wide.reindex(shops["shop_id"]).to_numpy(float)


def _check_demand(shops: pd.DataFrame, monthly: pd.DataFrame, add: _Add) -> None:
    supplied = shops["source_mean_demand_kg"].to_numpy(float)
    source = _by_shop(shops, monthly, "source_demand_kg")
    agree = np.isclose(source.mean(axis=1), supplied, atol=0.01)
    filed_under = shops["demand_filed_under"]
    if (filed_under == shops["shop_id"]).all():
        add(
            "mean-demand",
            "pass" if agree.all() else "medium",
            "Supplied mean demand against the monthly records",
            f"{agree.sum()} of {len(shops)} shops agree.",
            "The monthly records are used as supplied.",
        )
        return

    office = shops["recorded_depot_code"].to_numpy(str)
    corrected = _by_shop(shops, monthly, "demand_kg")
    found = filed_under.notna().to_numpy()
    exact = np.isclose(corrected.mean(axis=1), supplied, atol=0.01) & found
    _, chance_before = pattern_fit(source, office)
    _, chance_after = pattern_fit(corrected[found], office[found])
    first = shops.iloc[0]
    add(
        "demand-misfiled",
        "high",
        "Monthly demand was filed under the wrong shops",
        f"As supplied, the mean demand agrees with the 12 monthly values for {agree.sum()} of "
        f"{len(shops)} shops. For {exact.sum()} shops it is exactly the mean of the records filed "
        f"under another shop, in long unbroken blocks. Example: the records of "
        f"{first['shop_id']} are filed under {first['demand_filed_under']}. Shops of one office "
        f"share a seasonal pattern, which shows the side that moved: with the records as filed, "
        f"{chance_before:.0%} of all possible shifts match the offices at least as well, so the "
        f"filing is no better than chance. Moved beside their own mean, only {chance_after:.1%} "
        "do.",
        f"The records of {found.sum()} shops were moved to the shop they belong to. "
        f"{(~found).sum()} Thamarassery shops have a supplied mean but no records: their mean is "
        "spread over the months like the rest of that office. The supplied workbook is unchanged. "
        "Confirm a few shops on the ePOS portal before publishing.",
    )


def _check_city_shops(
    depots: pd.DataFrame, shops: pd.DataFrame, monthly: pd.DataFrame, add: _Add
) -> None:
    city = shops["recorded_depot_code"].isin(list(MODELLED_SHOP_COUNTS)).to_numpy()
    points = shops[["latitude", "longitude"]].to_numpy(float)
    office = shops["recorded_depot_code"].to_numpy(str)

    def spacing(chosen: np.ndarray) -> tuple[FloatArray, float]:
        """Distance to the nearest other shop, and share of the five nearest in the same office."""
        between = distance_matrix(points[chosen], points[chosen])
        np.fill_diagonal(between, np.inf)
        nearest = np.argsort(between, axis=1)[:, :5]
        same = office[chosen][nearest] == office[chosen][:, None]
        return between.min(axis=1), float(same.mean())

    city_gap, city_same = spacing(city)
    other_gap, other_same = spacing(~city)
    add(
        "city-locations",
        "high",
        f"The locations of {city.sum()} Kozhikode city shops look generated, not surveyed",
        f"These are the shops coded CNK, CSK and TKD. No two are closer than "
        f"{city_gap.min():.2f} km, although {(other_gap < city_gap.min()).mean():.0%} of the other "
        f"shops are closer than that to a neighbour. They are spread evenly, and their "
        f"coordinates carry up to 15 decimals against mostly 6 or 7 elsewhere. The locations also "
        f"have no link with the depot: {city_same:.0%} of a city shop's five nearest neighbours "
        f"share its depot, against {other_same:.0%} for the other shops.",
        "The locations are used as supplied, because the files hold no others. Every distance for "
        "these shops is therefore provisional. Replace them with surveyed coordinates before "
        "using the plan for a supply order.",
    )

    demand = _by_shop(shops, monthly, "demand_kg").mean(axis=1)
    capacity = depots.set_index("depot_code")["capacity_kg"]

    def use(column: str) -> str:
        load = pd.Series(demand).groupby(shops[column].to_numpy()).sum()
        return ", ".join(
            f"{code} {load[code] / capacity[code]:.0%}" for code in MODELLED_SHOP_COUNTS
        )

    counts = pd.Series(office).value_counts()
    add(
        "existing-assignment",
        "medium",
        "The existing assignment of the city shops is modelled",
        "The recorded codes mix the three city depots shop by shop, because the locations "
        "look generated. The thesis gives "
        + ", ".join(f"{code} {count}" for code, count in MODELLED_SHOP_COUNTS.items())
        + " shops; the source codes give "
        + ", ".join(f"{code} {counts[code]}" for code in MODELLED_SHOP_COUNTS)
        + f". Share of capacity used under the recorded codes: {use('recorded_depot_code')}.",
        "The city shops get the shortest total distance, by straight line, that keeps the shop "
        "counts of the thesis. Almost nothing with these counts is shorter, so savings against it "
        "are cautious. "
        f"Capacity used: {use('existing_depot_code')}. The recorded codes stay available as "
        '"Recorded codes". Replace the model when the official shop list is available.',
    )


def assess(
    depots: pd.DataFrame,
    shops: pd.DataFrame,
    monthly: pd.DataFrame,
    road: pd.DataFrame,
    crosswalk: pd.DataFrame,
    access: pd.DataFrame,
) -> pd.DataFrame:
    """Return one row per finding, most severe first.

    ``road`` holds the measured road sample, with the distance of the road model in ``model_km``.
    """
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

    _check_demand(shops, monthly, add)
    _check_city_shops(depots, shops, monthly, add)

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

    at_shop = access[access["kind"] == "shop"]
    in_water = at_shop[at_shop["water"] != ""]
    if len(in_water):
        add(
            "shops-in-water",
            "medium",
            "Shops located inside a river, lake or backwater",
            f"{len(in_water)} shops: "
            + ", ".join(f"{r.place_id} ({r.water})" for r in in_water.itertuples())
            + ". Either the coordinates are off or the mapped shoreline is.",
            "Measured from the nearest road that connects to the network, plus the straight gap "
            "to it. The source coordinates are unchanged. Correct them on site: the nearest road "
            "may be on the wrong bank.",
        )
    remote = at_shop[(at_shop["gap_m"] > REMOTE_GAP_M) & (at_shop["water"] == "")]
    if len(remote):
        furthest = remote.loc[remote["gap_m"].idxmax()]
        add(
            "shops-off-road",
            "low",
            f"Shops more than {REMOTE_GAP_M} m from a road",
            f"{len(remote)} shops on land. The furthest is {furthest['place_id']}, "
            f"{furthest['gap_m']:,.0f} m from the nearest mapped road. Half of all shops are "
            f"within {at_shop['gap_m'].median():.0f} m.",
            "Measured from the nearest road that connects to the network, plus the straight gap "
            "to it. Check the coordinates, or whether a local road is missing from the map.",
        )

    ratio = road["model_km"].sum() / road["road_km"].sum()
    error = (road["model_km"] / road["road_km"] - 1).abs()
    add(
        "road-model",
        "pass" if abs(ratio - 1) < 0.05 else "medium",
        "Road distances agree with the measured sample",
        f"For the {len(road)} Koyilandy shops with a measured road distance, the model total is "
        f"{ratio:.1%} of the measured total. The typical difference for one shop is "
        f"{error.median():.0%} and the largest is {error.max():.0%}.",
        "The model is used for all shops. It finds the shortest drive, which can be shorter than "
        "the route a map service suggests.",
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
