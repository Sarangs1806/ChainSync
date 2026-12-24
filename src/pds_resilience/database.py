"""Build and read the SQLite reference database."""

from __future__ import annotations

import hashlib
import os
import re
import sqlite3
import tempfile
from contextlib import closing
from dataclasses import replace
from pathlib import Path

import numpy as np
import pandas as pd

from .config import (
    ASSUMED_LOCATION_OFFICES,
    DATABASE_PATH,
    RAW_DATA_DIR,
    ROAD_ACCESS_PATH,
    ROAD_MATRIX_PATH,
    SCHEMA_PATH,
)
from .epos import OFFICE_CODES
from .geo import FloatArray
from .network import Depot, IntArray, Metric, Network, RoadData, SuppliedData
from .placement import place_shops
from .quality import assess

EPOS_FILE = "epos_monthly_demand.csv"

SOURCE_FILES = {
    EPOS_FILE: "Rice and wheat issued by each shop, September 2024 to August 2025, from ePOS",
    "depot_capacity.xlsx": "Depot locations and storage capacities",
    "shop_static_demand.xlsx": "Shop locations, depot codes and earlier mean demand",
    "shop_monthly_demand.xlsx": "Earlier demand by month, used only to reproduce the thesis",
    "shop_id_crosswalk.xlsx": "Local shop code to ePOS shop number",
    "road_distance_sample.xlsx": "Road distances measured for 30 Koyilandy shops",
}

_MONTHS = (
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
)


class DataError(ValueError):
    """Raised when a source file or the database does not have the expected content."""


def _require(frame: pd.DataFrame, columns: set[str], file_name: str) -> None:
    missing = columns - set(frame.columns)
    if missing:
        raise DataError(f"{file_name} is missing columns: {', '.join(sorted(missing))}")


def _depot_code(text: str) -> str:
    match = re.search(r"\(([A-Z]{3})\)", text)
    if match is None:
        raise DataError(f"Depot name without a three-letter code: {text!r}")
    return match.group(1)


def read_depots(raw_dir: Path) -> pd.DataFrame:
    frame = pd.read_excel(raw_dir / "depot_capacity.xlsx")
    _require(
        frame,
        {"Depot Name", "Location", "Latitude", "Longitude", "Capacity(kg)"},
        "depot_capacity.xlsx",
    )
    return pd.DataFrame(
        {
            "depot_code": frame["Depot Name"].map(_depot_code),
            "name": frame["Depot Name"].str.replace(r"\s*\([A-Z]{3}\)", "", regex=True),
            "location": frame["Location"].str.strip(),
            "latitude": frame["Latitude"].astype(float),
            "longitude": frame["Longitude"].astype(float),
            "capacity_kg": frame["Capacity(kg)"].astype(float),
            "sort_order": range(1, len(frame) + 1),
        }
    )


def read_crosswalk(raw_dir: Path) -> pd.DataFrame:
    frame = pd.read_excel(
        raw_dir / "shop_id_crosswalk.xlsx",
        header=None,
        names=["shop_id", "epos_id", "taluk_code", "depot", "latitude", "longitude"],
        dtype={"shop_id": str, "epos_id": str},
    )
    return frame


def read_shops(raw_dir: Path) -> pd.DataFrame:
    frame = pd.read_excel(raw_dir / "shop_static_demand.xlsx")
    _require(frame, {"ID", "Depot", "Latitude", "Longitude", "Demand"}, "shop_static_demand.xlsx")
    shop_id = frame["ID"].astype(str).str.strip()
    crosswalk = read_crosswalk(raw_dir).set_index("shop_id")["epos_id"]
    return pd.DataFrame(
        {
            "shop_id": shop_id,
            # Shops listed directly by ePOS number are their own cross-reference.
            "epos_id": shop_id.map(crosswalk).fillna(shop_id),
            "latitude": frame["Latitude"].astype(float),
            "longitude": frame["Longitude"].astype(float),
            "existing_depot_code": frame["Depot"].str.replace("DPT_", "", regex=False),
            "source_mean_demand_kg": frame["Demand"].astype(float),
            "source_row": range(1, len(frame) + 1),
        }
    )


def read_monthly_demand(raw_dir: Path) -> pd.DataFrame:
    frame = pd.read_excel(raw_dir / "shop_monthly_demand.xlsx")
    _require(frame, {"ID"}, "shop_monthly_demand.xlsx")
    periods: dict[str, str] = {}
    for column in frame.columns:
        match = re.fullmatch(r"Demand (\w+) (\d{4})", column)
        if match and match.group(1) in _MONTHS:
            periods[column] = f"{match.group(2)}-{_MONTHS.index(match.group(1)) + 1:02d}"
    if not periods:
        raise DataError("shop_monthly_demand.xlsx has no 'Demand <month> <year>' columns.")
    long = frame.rename(columns={"ID": "shop_id"}).melt(
        id_vars="shop_id", value_vars=list(periods), var_name="period", value_name="demand_kg"
    )
    long["shop_id"] = long["shop_id"].astype(str).str.strip()
    long["period"] = long["period"].map(periods)
    long["demand_kg"] = pd.to_numeric(long["demand_kg"], errors="raise").astype(float)
    if long["demand_kg"].isna().any():
        raise DataError("shop_monthly_demand.xlsx has blank demand values.")
    return long


def read_epos_demand(raw_dir: Path) -> pd.DataFrame:
    """Read the quantities published by the ePOS portal, one row per shop and month."""
    frame = pd.read_csv(raw_dir / EPOS_FILE, dtype={"epos_id": str, "office_code": str})
    _require(frame, {"period", "office_code", "epos_id", "issued_kg", "delivered_kg"}, EPOS_FILE)
    unknown = set(frame["office_code"]) - set(OFFICE_CODES)
    if unknown:
        raise DataError(f"{EPOS_FILE} has unknown offices: {', '.join(sorted(unknown))}")
    return frame


def combine_demand(shops: pd.DataFrame, epos: pd.DataFrame, earlier: pd.DataFrame) -> pd.DataFrame:
    """Give every shop its ePOS demand, with the figure of the earlier workbook beside it."""
    issued = epos.pivot(index="epos_id", columns="period", values="issued_kg")
    wide = issued.reindex(shops["epos_id"]).set_index(shops["shop_id"].to_numpy())
    if wide.isna().any().any():
        raise DataError(f"{EPOS_FILE} has no figure for some shops in one or more months.")
    demand = (
        wide.rename_axis("shop_id")
        .reset_index()
        .melt(id_vars="shop_id", var_name="period", value_name="demand_kg")
    )
    monthly = demand.merge(
        earlier.rename(columns={"demand_kg": "source_demand_kg"}), on=["shop_id", "period"]
    )
    if len(monthly) != len(demand) or len(monthly) != len(earlier):
        raise DataError(f"{EPOS_FILE} and shop_monthly_demand.xlsx cover different months.")
    return monthly


def place_city_shops(
    depots: pd.DataFrame, shops: pd.DataFrame, access: pd.DataFrame
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Place the shops with an assumed location, and move their road access points with them."""
    columns = ["latitude", "longitude"]
    codes = depots["depot_code"].tolist()
    placed = place_shops(
        shops[columns].to_numpy(float),
        shops["existing_depot_code"].map(codes.index).to_numpy(np.int64),
        depots[columns].to_numpy(float),
        shops["existing_depot_code"].isin(ASSUMED_LOCATION_OFFICES).to_numpy(),
    )
    ids = shops["shop_id"].to_numpy()
    moved = shops.assign(location_from=ids[placed])
    moved[columns] = shops[columns].to_numpy(float)[placed]
    at_shop = access.set_index("place_id").loc[ids[placed]].assign(place_id=ids)
    at_depot = access[access["kind"] == "depot"]
    return moved, pd.concat([at_depot, at_shop[access.columns]], ignore_index=True)


def read_road_sample(raw_dir: Path) -> pd.DataFrame:
    frame = pd.read_excel(raw_dir / "road_distance_sample.xlsx")
    sample = pd.DataFrame(
        {
            "epos_id": pd.to_numeric(frame["Unnamed: 1"], errors="coerce"),
            "straight_line_km": pd.to_numeric(frame["Euclidean distance (km)"], errors="coerce"),
            "road_km": pd.to_numeric(frame["Road distance (km)"], errors="coerce"),
        }
    ).dropna()
    sample["epos_id"] = sample["epos_id"].astype(int).astype(str)
    sample.insert(1, "depot_code", "KYD")
    return sample


def read_road_access(depots: pd.DataFrame, shops: pd.DataFrame, path: Path) -> pd.DataFrame:
    """Read where each location joins the road, and check that it belongs to these locations."""
    access = pd.read_csv(path, dtype={"place_id": str}, keep_default_na=False)
    expected = np.vstack(
        [frame[["latitude", "longitude"]].to_numpy(float) for frame in (depots, shops)]
    )
    ids = [*depots["depot_code"], *shops["shop_id"]]
    if access["place_id"].tolist() != ids or not np.allclose(
        access[["latitude", "longitude"]].to_numpy(float), expected, atol=1e-6
    ):
        raise DataError(
            "The road distances were measured for other locations. "
            "Run: python scripts/build_road_distances.py"
        )
    return access.drop(columns=["latitude", "longitude"])


def read_road_matrix(path: Path = ROAD_MATRIX_PATH) -> tuple[list[str], FloatArray, str]:
    """Return location codes, kilometres between them and the road data release."""
    if not path.exists():
        raise DataError(f"{path} not found. Run: python scripts/build_road_distances.py")
    with np.load(path) as stored:
        return stored["place_id"].tolist(), stored["metres"] / 1000, str(stored["release"])


def build_database(
    raw_dir: Path = RAW_DATA_DIR,
    target: Path = DATABASE_PATH,
    schema_path: Path = SCHEMA_PATH,
    road_access_path: Path = ROAD_ACCESS_PATH,
) -> Path:
    """Validate the source workbooks and write them to a fresh SQLite database.

    The file is built in a temporary directory and moved into place only when complete,
    so a failed build never damages an existing database.
    """
    depots = read_depots(raw_dir)
    shops = read_shops(raw_dir)
    epos = read_epos_demand(raw_dir)
    monthly = combine_demand(shops, epos, read_monthly_demand(raw_dir))
    road = read_road_sample(raw_dir)
    access = read_road_access(depots, shops, road_access_path)
    shops, access = place_city_shops(depots, shops, access)
    findings = assess(
        depots, shops, monthly, epos, _with_model(road, shops), read_crosswalk(raw_dir), access
    )
    sources = pd.DataFrame(
        [
            {
                "file_name": name,
                "sha256": hashlib.sha256((raw_dir / name).read_bytes()).hexdigest(),
                "row_count": _row_count(raw_dir / name),
                "role": role,
            }
            for name, role in SOURCE_FILES.items()
        ]
    )

    with tempfile.TemporaryDirectory() as scratch:
        draft = Path(scratch) / "network.db"
        with closing(sqlite3.connect(draft)) as connection:
            connection.executescript(schema_path.read_text(encoding="utf-8"))
            for table, frame in (
                ("depot", depots),
                ("shop", shops),
                ("monthly_demand", monthly),
                ("road_distance_sample", road),
                ("road_access", access),
                ("source_file", sources),
                ("data_finding", findings),
            ):
                frame.to_sql(table, connection, if_exists="append", index=False)
            connection.commit()
            broken = connection.execute("PRAGMA foreign_key_check").fetchall()
            if broken:
                raise DataError(f"Foreign key violations: {broken[:5]}")
            connection.execute("VACUUM")
        target.parent.mkdir(parents=True, exist_ok=True)
        staged = target.with_suffix(".tmp")
        staged.write_bytes(draft.read_bytes())
        os.replace(staged, target)
    return target


def _row_count(path: Path) -> int:
    return len(pd.read_csv(path) if path.suffix == ".csv" else pd.read_excel(path))


def _with_model(sample: pd.DataFrame, shops: pd.DataFrame) -> pd.DataFrame:
    """Add the modelled road distance to the measured sample."""
    ids, km, _ = read_road_matrix()
    shop_of = shops.set_index("epos_id")["shop_id"]
    column = {place: index for index, place in enumerate(ids)}
    modelled = [
        km[column[row.depot_code], column[shop_of[row.epos_id]]] for row in sample.itertuples()
    ]
    return sample.assign(model_km=modelled)


def read_table(name: str, path: Path = DATABASE_PATH) -> pd.DataFrame:
    """Read one reference table or view."""
    if not re.fullmatch(r"[a-z_]+", name):
        raise ValueError(f"Invalid table name: {name!r}")
    if not path.exists():
        raise DataError(f"{path} not found. Run: python scripts/build_database.py")
    with closing(sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True)) as connection:
        return pd.read_sql_query(f"SELECT * FROM {name}", connection)


def _by_period(monthly: pd.DataFrame, shop_ids: pd.Series, column: str) -> dict[str, FloatArray]:
    wide = monthly.pivot(index="shop_id", columns="period", values=column).reindex(shop_ids)
    if wide.isna().any().any():
        raise DataError("Some shops have no demand value for one or more months.")
    return {period: wide[period].to_numpy(float) for period in sorted(wide)}


def _load_all_shops(path: Path) -> tuple[Network, pd.DataFrame, pd.DataFrame]:
    """Return the network with every listed shop, and the shop and demand tables behind it."""
    depots = read_table("depot", path).sort_values("sort_order")
    shops = read_table("shop", path).sort_values("source_row").reset_index(drop=True)
    monthly = read_table("monthly_demand", path)
    codes = depots["depot_code"].tolist()
    ids, km, release = read_road_matrix()
    if ids != [*codes, *shops["shop_id"]]:
        raise DataError(
            "The road distances do not match the database. "
            "Run: python scripts/build_road_distances.py"
        )
    access = read_table("road_access", path).set_index("place_id").loc[shops["shop_id"]]
    n = len(codes)
    at = _location_rows(shops)  # The road data is by location.
    network = Network(
        depots=tuple(
            Depot(r.depot_code, r.name, r.location, r.latitude, r.longitude, r.capacity_kg)
            for r in depots[
                ["depot_code", "name", "location", "latitude", "longitude", "capacity_kg"]
            ].itertuples(index=False, name="Row")
        ),
        shop_ids=tuple(shops["shop_id"]),
        epos_ids=tuple(shops["epos_id"]),
        shop_coordinates=shops[["latitude", "longitude"]].to_numpy(float),
        existing=shops["existing_depot_code"].map(codes.index).to_numpy(np.int64),
        monthly_demand=_by_period(monthly, shops["shop_id"], "demand_kg"),
        road=RoadData(
            from_depot=km[:n, n + at].T,
            between_shops=km[np.ix_(n + at, n + at)],
            points=access[["road_latitude", "road_longitude"]].to_numpy(float),
            gap_km=access["gap_m"].to_numpy(float) / 1000,
            water=tuple(access["water"]),
            release=release,
        ),
    )
    return network, shops, monthly


def _location_rows(shops: pd.DataFrame) -> IntArray:
    """Row of the source list whose location each shop has."""
    row_of = {shop: row for row, shop in enumerate(shops["shop_id"])}
    return shops["location_from"].map(row_of).to_numpy(np.int64)


def load_network(path: Path = DATABASE_PATH, metric: Metric = Metric.ROAD) -> Network:
    """Load the reference database and road distances as an in-memory :class:`Network`.

    Shops that issued nothing in any month are closed, so they are left out.
    """
    network, _, _ = _load_all_shops(path)
    return network.subset(network.mean_demand > 0).measured_by(metric)


def load_supplied_data(path: Path = DATABASE_PATH) -> SuppliedData:
    """Load the data of the earlier scripts, at the supplied locations. For validation only."""
    network, shops, monthly = _load_all_shops(path)
    coordinates = np.empty_like(network.shop_coordinates)
    coordinates[_location_rows(shops)] = network.shop_coordinates
    supplied = replace(network, shop_coordinates=coordinates, metric=Metric.STRAIGHT)
    return SuppliedData(
        network=replace(
            supplied, monthly_demand=_by_period(monthly, shops["shop_id"], "source_demand_kg")
        ),
        mean_demand=shops["source_mean_demand_kg"].to_numpy(float),
        epos=supplied,
    )
