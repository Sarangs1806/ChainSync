"""Automatic checks on the source data. Results are stored with the database."""

from __future__ import annotations

from collections.abc import Callable

import numpy as np
import pandas as pd

from .config import (
    ASSUMED_LOCATION_OFFICES,
    KM_PER_DEGREE_LATITUDE,
    KM_PER_DEGREE_LONGITUDE_AT_EQUATOR,
)
from .epos import OFFICE_CODES
from .geo import FloatArray, distance_matrix
from .network import BoolArray

REMOTE_GAP_M = 200
"""Shops further than this from a mapped road are listed for checking."""

_Add = Callable[[str, str, str, str, str], None]


def _by_shop(shops: pd.DataFrame, monthly: pd.DataFrame, column: str) -> FloatArray:
    wide = monthly.pivot(index="shop_id", columns="period", values=column)
    return wide.reindex(shops["shop_id"]).to_numpy(float)


def _check_demand(
    shops: pd.DataFrame, monthly: pd.DataFrame, epos: pd.DataFrame, add: _Add
) -> None:
    issued = _by_shop(shops, monthly, "demand_kg")
    earlier = _by_shop(shops, monthly, "source_demand_kg")
    open_shops = issued.sum(axis=1) > 0
    n_periods = monthly["period"].nunique()

    def agreement(first: FloatArray, second: FloatArray) -> float:
        return float(np.corrcoef(first[open_shops], second[open_shops])[0, 1])

    month_to_month = agreement(issued[:, 0], issued[:, -1])
    against_earlier = agreement(issued.mean(axis=1), earlier.mean(axis=1))
    supplied_mean = shops["source_mean_demand_kg"].to_numpy(float)
    against_mean = agreement(issued.mean(axis=1), supplied_mean)
    first = shops.iloc[0]
    add(
        "demand-source",
        "high",
        "The earlier demand figures do not match the ePOS portal",
        f"The earlier workbooks have almost no relation to the quantities that ePOS publishes for "
        f"the same shops and months: the correlation is {against_earlier:.2f} for the monthly "
        f"figures and {against_mean:.2f} for the separate mean column. The ePOS figures of the "
        f"first and last month have a correlation of {month_to_month:.2f} with each other. "
        f"Example: {first['shop_id']} issued {issued[0].mean():,.0f} kg a month on average. "
        f"The workbooks give {earlier[0].mean():,.0f} kg and {supplied_mean[0]:,.0f} kg.",
        "Every plan uses the rice and wheat issued by each shop according to ePOS. The earlier "
        "figures are used only to reproduce the thesis results.",
    )

    closed = shops.loc[~open_shops, "shop_id"]
    if len(closed):
        add(
            "closed-shops",
            "medium",
            f"{len(closed)} listed shops issued nothing in {n_periods} months",
            f"ePOS shows no rice or wheat for: {', '.join(closed)}.",
            "Treated as closed and left out of every plan.",
        )

    totals = epos.groupby("epos_id")["issued_kg"].sum()
    missing = totals[(totals > 0) & ~totals.index.isin(shops["epos_id"])]
    if len(missing):
        add(
            "unlisted-shops",
            "medium",
            f"{len(missing)} shops on ePOS are not in the shop list",
            f"They issued {missing.sum() / totals.sum():.1%} of all rice and wheat: "
            f"{', '.join(missing.index)}.",
            "Left out, because their locations are not known. Add them to the shop list once they "
            "have coordinates.",
        )

    total, delivered = epos["issued_kg"].sum(), epos["delivered_kg"].sum()
    difference = delivered / total - 1
    add(
        "issued-delivered",
        "pass" if abs(difference) < 0.1 else "low",
        "Quantities issued and delivered are close over the year",
        f"The shops of the district issued {total / 1e6:,.1f} million kg and "
        f"received {delivered / 1e6:,.1f} million kg in {n_periods} months, a difference of "
        f"{abs(difference):.0%}.",
        "The quantity issued is used as demand, because deliveries swing from month to month.",
    )


def _check_city_shops(
    depots: pd.DataFrame,
    shops: pd.DataFrame,
    monthly: pd.DataFrame,
    epos: pd.DataFrame,
    add: _Add,
) -> None:
    office = shops["existing_depot_code"].to_numpy(str)
    city = np.isin(office, ASSUMED_LOCATION_OFFICES)
    if not city.any():
        return
    supplied = shops.set_index("location_from").loc[shops["shop_id"], ["latitude", "longitude"]]
    points = supplied.to_numpy(float)

    def spacing(chosen: BoolArray) -> tuple[FloatArray, float]:
        """Distance to the nearest other shop, and share of the five nearest in the same office."""
        between = distance_matrix(points[chosen], points[chosen])
        np.fill_diagonal(between, np.inf)
        nearest = np.argsort(between, axis=1)[:, :5]
        same = office[chosen][nearest] == office[chosen][:, None]
        return between.min(axis=1), float(same.mean())

    city_gap, city_same = spacing(city)
    other_gap, other_same = spacing(~city)
    moved = (shops["location_from"] != shops["shop_id"]).sum()
    add(
        "city-locations",
        "high",
        f"The locations of {city.sum()} Kozhikode city shops are assumed",
        f"No source gives the locations of the shops of CRO North, CRO South and TSO Kozhikode. "
        f"The supplied ones are spread evenly, never closer than {city_gap.min():.2f} km, although "
        f"{(other_gap < city_gap.min()).mean():.0%} of the other shops have a nearer neighbour. "
        f"They also have no link with the office: {city_same:.0%} of a city shop's five nearest "
        f"neighbours belong to its office, against {other_same:.0%} for the other shops.",
        f"The same points are used, but {moved} shops change places so that each office covers one "
        "unbroken area. Every distance for the city shops is provisional. Replace the points with "
        "surveyed coordinates before using a plan for a supply order.",
    )

    listed_by = epos.drop_duplicates("epos_id").set_index("epos_id")["office_code"]
    confirmed = shops["epos_id"].map(listed_by).map(OFFICE_CODES).to_numpy() == office
    counts = pd.Series(office).value_counts()
    listed = ", ".join(f"{code} {counts[code]}" for code in depots["depot_code"])
    add(
        "shop-offices",
        "pass" if confirmed.all() else "high",
        "Every shop belongs to the office that ePOS gives",
        f"ePOS lists {confirmed.sum()} of {len(shops)} shops under the same supply office as this "
        f"database: {listed}.",
        "Each shop's existing depot is the depot of its office. The thesis tables give the counts "
        "of CRO North and TSO Kozhikode the other way round.",
    )

    load = pd.Series(_by_shop(shops, monthly, "demand_kg").mean(axis=1)).groupby(office).sum()
    use = (load / depots.set_index("depot_code")["capacity_kg"]).dropna()
    over = use[use > 1].sort_values(ascending=False)
    if len(over):
        add(
            "existing-overload",
            "medium",
            "The existing assignment exceeds a depot capacity",
            "Mean demand as a share of capacity: "
            + ", ".join(f"{code} {value:.0%}" for code, value in over.items())
            + ".",
            "The supplied capacities are used. Confirm them with Supplyco: a godown may turn over "
            "its stock more than once a month, or serve shops of another office.",
        )


def assess(
    depots: pd.DataFrame,
    shops: pd.DataFrame,
    monthly: pd.DataFrame,
    epos: pd.DataFrame,
    road: pd.DataFrame,
    crosswalk: pd.DataFrame,
    access: pd.DataFrame,
) -> pd.DataFrame:
    """Return one row per finding, most severe first.

    ``epos`` holds the ePOS quantities of every shop in the district, listed here or not.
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

    _check_demand(shops, monthly, epos, add)
    _check_city_shops(depots, shops, monthly, epos, add)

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

    always_closed = monthly.groupby("shop_id")["demand_kg"].transform("sum") == 0
    zero = monthly[(monthly["demand_kg"] <= 0) & ~always_closed]
    if len(zero):
        add(
            "zero-demand",
            "low",
            "Months in which an open shop issued nothing",
            f"{zero['shop_id'].nunique()} shop(s): "
            + ", ".join(
                f"{shop} in {', '.join(rows['period'])}" for shop, rows in zero.groupby("shop_id")
            )
            + ".",
            "Treated as a true zero. The shop still appears in every plan.",
        )

    assumed = shops.loc[shops["existing_depot_code"].isin(ASSUMED_LOCATION_OFFICES), "shop_id"]
    # Assumed locations are covered by their own finding.
    at_shop = access[(access["kind"] == "shop") & ~access["place_id"].isin(assumed)]
    in_water = at_shop[at_shop["water"] != ""]
    if len(in_water):
        add(
            "shops-in-water",
            "medium",
            "Shop located inside a river, lake or backwater",
            f"{len(in_water)} shop(s): "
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
            f"{len(remote)} shops on land, apart from the assumed locations. The furthest is "
            f"{furthest['place_id']}, "
            f"{furthest['gap_m']:,.0f} m from the nearest mapped road. Half of the shops are "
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
