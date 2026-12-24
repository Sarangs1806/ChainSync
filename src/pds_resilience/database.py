"""Build and read the SQLite reference database."""

from __future__ import annotations

import hashlib
import os
import re
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path

import numpy as np
import pandas as pd

from .alignment import NO_RECORD, locate_records, realign
from .baseline import compact_assignment
from .config import (
    DATABASE_PATH,
    MODELLED_SHOP_COUNTS,
    RAW_DATA_DIR,
    ROAD_ACCESS_PATH,
    ROAD_MATRIX_PATH,
    SCHEMA_PATH,
)
from .geo import FloatArray, distance_matrix
from .network import Depot, Metric, Network, RoadData
from .quality import assess

SOURCE_FILES = {
    "depot_capacity.xlsx": "Depot locations and storage capacities",
    "shop_static_demand.xlsx": "Shop locations, existing depot codes and supplied mean demand",
    "shop_monthly_demand.xlsx": "Shop demand by month, September 2024 to August 2025",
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
            "recorded_depot_code": frame["Depot"].str.replace("DPT_", "", regex=False),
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


def correct_demand(shops: pd.DataFrame, source: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Move the monthly records to the shops they belong to, keeping the supplied figures beside."""
    ids = shops["shop_id"].to_numpy()
    wide = source.pivot(index="shop_id", columns="period", values="demand_kg").reindex(ids)
    if wide.isna().any().any():
        raise DataError("Some shops have no demand value for one or more months.")
    months = wide.to_numpy(float)
    supplied = shops["source_mean_demand_kg"].to_numpy(float)
    rows = locate_records(months, supplied)
    office = shops["recorded_depot_code"].to_numpy(str)
    wide.loc[:, :] = realign(months, rows, supplied, office)
    corrected = wide.reset_index().melt(id_vars="shop_id", value_name="demand_kg")
    monthly = corrected.merge(
        source.rename(columns={"demand_kg": "source_demand_kg"}), on=["shop_id", "period"]
    )
    filed_under = [ids[row] if row != NO_RECORD else None for row in rows]
    return shops.assign(demand_filed_under=filed_under), monthly


def add_existing_depots(depots: pd.DataFrame, shops: pd.DataFrame) -> pd.DataFrame:
    """Add the existing depot of each shop: as recorded, or modelled for the city depots."""
    codes = depots["depot_code"].tolist()
    # Straight lines give unbroken service areas. By road the total is within 0.1% of the shortest.
    distances = distance_matrix(
        shops[["latitude", "longitude"]].to_numpy(float),
        depots[["latitude", "longitude"]].to_numpy(float),
    )
    recorded = shops["recorded_depot_code"].map(codes.index).to_numpy(np.int64)
    counts = {codes.index(code): count for code, count in MODELLED_SHOP_COUNTS.items()}
    try:
        existing = compact_assignment(distances, recorded, counts)
    except ValueError as error:
        raise DataError(f"{error} Update MODELLED_SHOP_COUNTS in config.py.") from error
    return shops.assign(existing_depot_code=np.array(codes)[existing])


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
    shops, monthly = correct_demand(shops, read_monthly_demand(raw_dir))
    road = read_road_sample(raw_dir)
    access = read_road_access(depots, shops, road_access_path)
    shops = add_existing_depots(depots, shops)
    findings = assess(
        depots, shops, monthly, _with_model(road, shops), read_crosswalk(raw_dir), access
    )
    sources = pd.DataFrame(
        [
            {
                "file_name": name,
                "sha256": hashlib.sha256((raw_dir / name).read_bytes()).hexdigest(),
                "row_count": len(pd.read_excel(raw_dir / name)),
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


def load_network(path: Path = DATABASE_PATH, metric: Metric = Metric.ROAD) -> Network:
    """Load the reference database and road distances as an in-memory :class:`Network`."""
    depots = read_table("depot", path).sort_values("sort_order")
    shops = read_table("shop", path).sort_values("source_row").reset_index(drop=True)
    monthly = read_table("monthly_demand", path)

    def by_period(column: str) -> dict[str, FloatArray]:
        wide = monthly.pivot(index="shop_id", columns="period", values=column)
        wide = wide.reindex(shops["shop_id"])
        if wide.isna().any().any():
            raise DataError("Some shops have no demand value for one or more months.")
        return {period: wide[period].to_numpy(float) for period in sorted(wide)}

    shop_coordinates = shops[["latitude", "longitude"]].to_numpy(float)
    codes = depots["depot_code"].tolist()
    ids, km, release = read_road_matrix()
    if ids != [*codes, *shops["shop_id"]]:
        raise DataError(
            "The road distances do not match the database. "
            "Run: python scripts/build_road_distances.py"
        )
    access = read_table("road_access", path).set_index("place_id").loc[shops["shop_id"]]
    n = len(codes)
    return Network(
        depots=tuple(
            Depot(r.depot_code, r.name, r.location, r.latitude, r.longitude, r.capacity_kg)
            for r in depots[
                ["depot_code", "name", "location", "latitude", "longitude", "capacity_kg"]
            ].itertuples(index=False, name="Row")
        ),
        shop_ids=tuple(shops["shop_id"]),
        epos_ids=tuple(shops["epos_id"]),
        shop_coordinates=shop_coordinates,
        existing=shops["existing_depot_code"].map(codes.index).to_numpy(np.int64),
        recorded=shops["recorded_depot_code"].map(codes.index).to_numpy(np.int64),
        monthly_demand=by_period("demand_kg"),
        source_monthly_demand=by_period("source_demand_kg"),
        source_mean_demand=shops["source_mean_demand_kg"].to_numpy(float),
        demand_filed_under=tuple(
            code if isinstance(code, str) else None for code in shops["demand_filed_under"]
        ),
        road=RoadData(
            from_depot=km[:n, n:].T,
            between_shops=km[n:, n:],
            points=access[["road_latitude", "road_longitude"]].to_numpy(float),
            gap_km=access["gap_m"].to_numpy(float) / 1000,
            water=tuple(access["water"]),
            release=release,
        ),
        metric=metric,
    )
