"""Measure road distances between all depots and shops, and save them in data/roads.

Needed only after a depot or shop location changes, or to use newer road data:

    pip install -e ".[roads]"
    python scripts/build_road_distances.py
    python scripts/build_database.py

The first run downloads about 50 MB of road data for the district to data/cache.
"""

import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from pds_resilience import roads
from pds_resilience.config import PROJECT_ROOT, RAW_DATA_DIR, ROAD_ACCESS_PATH, ROAD_MATRIX_PATH
from pds_resilience.database import read_depots, read_shops


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--release", help="Overture Maps release, by default the latest")
    parser.add_argument("--cache", type=Path, default=PROJECT_ROOT / "data" / "cache")
    options = parser.parse_args()

    depots, shops = read_depots(RAW_DATA_DIR), read_shops(RAW_DATA_DIR)
    places = pd.concat(
        [
            depots.rename(columns={"depot_code": "place_id"}).assign(kind="depot"),
            shops.rename(columns={"shop_id": "place_id"}).assign(kind="shop"),
        ],
        ignore_index=True,
    )[["place_id", "kind", "latitude", "longitude"]]
    coordinates = places[["latitude", "longitude"]].to_numpy(float)

    release = options.release or roads.latest_release()
    folder = options.cache / release
    if not (folder / "water.parquet").exists():
        print(f"Downloading Overture Maps {release}...")
        roads.download(folder, release, coordinates)
    print("Measuring...")
    metres, access = roads.measure(coordinates, *roads.read_extract(folder))

    ROAD_ACCESS_PATH.parent.mkdir(parents=True, exist_ok=True)
    table = pd.concat([places, access], axis=1).round(
        {"road_latitude": 7, "road_longitude": 7, "gap_m": 1}
    )
    table.to_csv(ROAD_ACCESS_PATH, index=False, lineterminator="\n")
    np.savez_compressed(
        ROAD_MATRIX_PATH,
        place_id=places["place_id"].to_numpy(str),
        metres=np.rint(metres).astype(np.int32),
        release=np.array(release),
    )
    print(f"Wrote {len(places)} locations to {ROAD_ACCESS_PATH.parent}")


if __name__ == "__main__":
    main()
