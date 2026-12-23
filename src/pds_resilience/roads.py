"""Road distances between every depot and shop, from open road data.

Only ``scripts/build_road_distances.py`` runs this module, and only when locations or roads change.
The planner itself reads the two small files it writes, so the app needs no map service or key.

Roads and water come from the Overture Maps transportation and base themes. The road lines are
mostly OpenStreetMap. Every location is joined to the nearest point on a road that lorries can use,
so a shop in an isolated place is measured from the closest reachable road, plus the straight gap
to it.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor
from itertools import pairwise
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from scipy.sparse import csr_array
from scipy.sparse.csgraph import connected_components, dijkstra

from .config import KM_PER_DEGREE_LATITUDE, KM_PER_DEGREE_LONGITUDE_AT_EQUATOR
from .geo import FloatArray

BUCKET = "overturemaps-us-west-2/release"
MARGIN_DEGREES = 0.2
"""Width of the strip added around the shops, so that routes may leave the district."""

LORRY_ROADS = frozenset(
    {
        "motorway",
        "trunk",
        "primary",
        "secondary",
        "tertiary",
        "unclassified",
        "residential",
        "living_street",
        "service",
        "unknown",
    }
)
"""Road classes used for routing. Paths, steps and farm tracks are left out."""

_LORRY_MODES = {"vehicle", "motor_vehicle", "hgv"}
_THEMES = {
    "roads": (
        "theme=transportation/type=segment",
        [
            "geometry",
            "bbox",
            "subtype",
            "class",
            "connectors",
            "access_restrictions",
            "road_flags",
            "names",
        ],
    ),
    "water": ("theme=base/type=water", ["geometry", "bbox", "subtype", "names"]),
}

Record = dict[str, Any]


def latest_release() -> str:
    folders = _storage().ls(BUCKET)
    return str(max(folder.rstrip("/").rsplit("/", 1)[-1] for folder in folders))


def download(folder: Path, release: str, coordinates: FloatArray) -> None:
    """Save the roads and water around ``coordinates`` as two Parquet files in ``folder``."""
    import pyarrow as pa
    import pyarrow.parquet as pq

    south, west = coordinates.min(axis=0) - MARGIN_DEGREES
    north, east = coordinates.max(axis=0) + MARGIN_DEGREES
    limits = (
        ("xmin", "<=", east),
        ("xmax", ">=", west),
        ("ymin", "<=", north),
        ("ymax", ">=", south),
    )
    storage = _storage()

    def matching(path: str) -> list[tuple[str, int]]:
        """Row groups whose stated bounds touch the area, read from the file footer alone."""
        meta = pq.ParquetFile(storage.open(path)).metadata
        column = {meta.schema.column(i).path: i for i in range(meta.num_columns)}
        found = []
        for group in range(meta.num_row_groups):
            stats = {
                name: meta.row_group(group).column(column[f"bbox.{name}"]).statistics
                for name, _, _ in limits
            }
            if (
                stats["xmin"].min <= east
                and stats["xmax"].max >= west
                and stats["ymin"].min <= north
                and stats["ymax"].max >= south
            ):
                found.append((path, group))
        return found

    folder.mkdir(parents=True, exist_ok=True)
    for name, (theme, columns) in _THEMES.items():
        with ThreadPoolExecutor(16) as pool:
            files = storage.ls(f"{BUCKET}/{release}/{theme}")
            groups = [item for found in pool.map(matching, files) for item in found]

            def read(item: tuple[str, int], columns: list[str] = columns) -> pa.Table:
                table = pq.ParquetFile(storage.open(item[0])).read_row_group(item[1], columns)
                box = table["bbox"].combine_chunks()
                keep = np.ones(len(table), dtype=bool)
                for side, sign, limit in limits:
                    values = box.field(side).to_numpy(zero_copy_only=False)
                    keep &= values <= limit if sign == "<=" else values >= limit
                return table.filter(pa.array(keep)).drop_columns("bbox")

            parts = list(pool.map(read, groups))
        pq.write_table(pa.concat_tables(parts), folder / f"{name}.parquet")


def _storage() -> Any:
    import s3fs

    return s3fs.S3FileSystem(anon=True, client_kwargs={"region_name": "us-west-2"})


def read_extract(folder: Path) -> tuple[list[Record], list[Record]]:
    """Return the downloaded road and water records, with geometries decoded."""
    import pyarrow.parquet as pq
    import shapely

    result = []
    for name in _THEMES:
        records = pq.read_table(folder / f"{name}.parquet").to_pylist()
        for record in records:
            record["geometry"] = shapely.from_wkb(record["geometry"])
        result.append(records)
    return result[0], result[1]


def lorry_directions(rules: Iterable[Record] | None) -> tuple[bool, bool]:
    """Whether a lorry may drive a road forwards and backwards.

    Rules apply in order and the last match wins. Rules for part of a road, for certain hours or for
    certain users are ignored, because the plan is not tied to a time or a permit.
    """
    forward = backward = True
    for rule in rules or ():
        when = rule.get("when") or {}
        if rule.get("between") or any(
            when.get(key) for key in ("during", "using", "recognized", "vehicle")
        ):
            continue
        if when.get("mode") and not _LORRY_MODES & set(when["mode"]):
            continue
        allowed = rule["access_type"] != "denied"
        if when.get("heading") != "backward":
            forward = allowed
        if when.get("heading") != "forward":
            backward = allowed
    return forward, backward


def _usable(record: Record) -> bool:
    building = any("is_under_construction" in f["values"] for f in record.get("road_flags") or ())
    return (
        record["subtype"] == "road"
        and record["class"] in LORRY_ROADS
        and not building
        and any(lorry_directions(record.get("access_restrictions")))
    )


def _graph(
    roads: list[Record], lengths: FloatArray, stops: dict[int, list[tuple[float, str]]]
) -> tuple[dict[str, int], csr_array]:
    """Directed road graph in metres. ``stops`` adds nodes part-way along a road."""
    nodes: dict[str, int] = {}
    edges: list[tuple[int, int, float]] = []
    for index, road in enumerate(roads):
        forward, backward = lorry_directions(road.get("access_restrictions"))
        points = [(c["at"], c["connector_id"]) for c in road["connectors"]]
        points = sorted(points + stops.get(index, []), key=lambda point: point[0])
        for (at, a), (next_at, b) in pairwise(points):
            u, v = nodes.setdefault(a, len(nodes)), nodes.setdefault(b, len(nodes))
            # Zero-length edges would vanish from a sparse matrix.
            length = max((next_at - at) * lengths[index], 0.001)
            if forward:
                edges.append((u, v, length))
            if backward:
                edges.append((v, u, length))

    # Two roads may join the same pair of nodes: keep the shorter one.
    table = pd.DataFrame(edges, columns=["start", "end", "metres"])
    table = table.groupby(["start", "end"], as_index=False)["metres"].min()
    size = (len(nodes), len(nodes))
    return nodes, csr_array((table["metres"], (table["start"], table["end"])), shape=size)


def measure(
    coordinates: FloatArray, roads: list[Record], water: list[Record]
) -> tuple[FloatArray, pd.DataFrame]:
    """Return metres by road from every location to every other, and how each one joins a road.

    A distance is the shortest drive between the two joining points plus the straight gap at each
    end.
    Entry ``[i, j]`` is the drive from ``i`` to ``j``; one-way roads can make ``[j, i]`` differ.
    """
    import shapely

    reference = float(coordinates[:, 0].mean())
    scale = 1000 * np.array(
        [KM_PER_DEGREE_LONGITUDE_AT_EQUATOR * np.cos(np.radians(reference)), KM_PER_DEGREE_LATITUDE]
    )
    places = shapely.points(coordinates[:, ::-1] * scale)

    roads = [road for road in roads if _usable(road)]
    lines = shapely.transform([road["geometry"] for road in roads], lambda xy: xy * scale)
    lengths = shapely.length(lines)

    # Join only to the main network, where every point can reach every other, never to a fragment.
    nodes, graph = _graph(roads, lengths, {})
    _, group = connected_components(graph, connection="strong")
    main = group == np.bincount(group).argmax()
    connected = np.flatnonzero(
        [all(main[nodes[c["connector_id"]]] for c in road["connectors"]) for road in roads]
    )
    (_, nearest), gap = shapely.STRtree(lines[connected]).query_nearest(
        places, return_distance=True, all_matches=False
    )
    joined = connected[nearest]
    position = shapely.line_locate_point(lines[joined], places, normalized=True)

    stops: dict[int, list[tuple[float, str]]] = defaultdict(list)
    for place, (road, at) in enumerate(zip(joined, position, strict=True)):
        stops[int(road)].append((float(at), f"place-{place}"))
    nodes, graph = _graph(roads, lengths, stops)
    own = [nodes[f"place-{place}"] for place in range(len(places))]
    drive = np.vstack([dijkstra(graph, indices=node)[own] for node in own])
    metres = drive + gap[:, None] + gap[None, :]
    np.fill_diagonal(metres, 0.0)

    foot = shapely.get_coordinates(
        shapely.line_interpolate_point(lines[joined], position, normalized=True)
    )
    return metres, pd.DataFrame(
        {
            "road_latitude": foot[:, 1] / scale[1],
            "road_longitude": foot[:, 0] / scale[0],
            "gap_m": gap,
            "road_class": [roads[road]["class"] for road in joined],
            "road_name": [_name(roads[road]) for road in joined],
            "water": _water_at(places, water, scale),
        }
    )


def _name(record: Record) -> str:
    return (record.get("names") or {}).get("primary") or ""


def _water_at(places: Any, water: list[Record], scale: FloatArray) -> list[str]:
    """Name or kind of the water body that contains each place, or an empty string."""
    import shapely

    areas = [w for w in water if w["geometry"].geom_type in ("Polygon", "MultiPolygon")]
    result = [""] * len(places)
    if areas:
        shapes = shapely.transform([area["geometry"] for area in areas], lambda xy: xy * scale)
        for place, area in shapely.STRtree(shapes).query(places, predicate="intersects").T:
            result[place] = _name(areas[area]) or areas[area]["subtype"]
    return result
