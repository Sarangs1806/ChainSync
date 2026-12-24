"""Capacitated clustering for depot siting (thesis section 3.7).

Both versions repeat two steps: assign shops to sites exactly under capacity, then move each site to
the centre of its shops. Each step lowers one shared objective, so the procedure settles.

* Straight line: constrained k-means (Bradley, Bennett and Demiriz, 2000). The centre is the mean.
* Road: a mean position has no road distance, and may fall in a river. The centre is the median
  instead: the shop frontage with the smallest total drive to the shops of its group. The k-means
  centroids are the starting point, improved by vertex substitution (Teitz and Bart, 1968).
"""

from __future__ import annotations

from dataclasses import dataclass
from math import ceil

import numpy as np
import pandas as pd
from sklearn.cluster import KMeans
from sklearn.metrics import silhouette_score

from .config import PlannerConfig
from .exact import solve_assignment
from .geo import FloatArray, distance_matrix, from_plane, to_plane
from .network import IntArray, Metric, Network
from .pairing import Pairing, pair_shops

_MIN_IMPROVEMENT = 1e-3
"""Smaller steps are within the tolerance of the exact solver."""


@dataclass(frozen=True)
class ClusterCountAnalysis:
    table: pd.DataFrame
    elbow: int
    minimum_for_capacity: int

    @property
    def recommended(self) -> int:
        """The elbow, raised when that many sites could not hold the demand."""
        return max(self.elbow, self.minimum_for_capacity)


@dataclass(frozen=True)
class SitePlan:
    sites: FloatArray
    """Latitude and longitude of each proposed depot. By road, always a point on a road."""

    assignment: IntArray
    distances: FloatArray
    demand: FloatArray
    capacity_kg: float
    pairing: Pairing
    iterations: int
    converged: bool
    unconstrained_loads: FloatArray

    @property
    def loads(self) -> FloatArray:
        return np.bincount(self.assignment, weights=self.demand, minlength=len(self.sites))

    @property
    def direct_km(self) -> float:
        return self.pairing.direct_km

    @property
    def delivery_km(self) -> float:
        return self.pairing.delivery_km


def _silhouette(distances: FloatArray, labels: IntArray) -> float:
    return float(silhouette_score(distances, labels, metric="precomputed"))


def elbow_point(counts: FloatArray, values: FloatArray) -> int:
    """Return the elbow of a falling convex curve by the Kneedle rule.

    After scaling both axes to 0-1, the elbow is the point furthest below the straight line
    that joins the two ends (Satopaa et al., 2011).
    """
    x = (counts - counts[0]) / (counts[-1] - counts[0])
    y = (values - values[-1]) / (values[0] - values[-1])
    return int(counts[np.argmax(1 - x - y)])


def _site_options(network: Network) -> FloatArray:
    """Kilometres from the road in front of every shop (row) to every shop (column)."""
    gap = network.road.gap_km
    options = network.between_shops - gap[:, None]
    np.fill_diagonal(options, gap)
    return options


def _nearest_options(network: Network, centres: FloatArray) -> IntArray:
    """The shop frontage closest to each centre, without repeats."""
    distance = distance_matrix(network.road.points, centres)
    chosen: list[int] = []
    for column in distance.T:
        column[chosen] = np.inf
        chosen.append(int(column.argmin()))
    return np.array(chosen, dtype=np.int64)


def substitute(options: FloatArray, sites: IntArray, weights: FloatArray) -> IntArray:
    """Swap one site at a time for a better option until no swap helps (Teitz and Bart, 1968).

    ``options[c, i]`` is the cost of serving shop ``i`` from option ``c``.
    """
    sites = sites.copy()
    cost = options * weights
    k = len(sites)
    while True:
        current = cost[sites]
        owner = current.argmin(axis=0)
        ordered = np.sort(current, axis=0)
        first = ordered[0]
        second = ordered[1] if k > 1 else np.full_like(first, np.inf)
        base = np.minimum(cost, first)
        # When a site goes, its shops fall back on the newcomer or their second-best site.
        fallback = np.minimum(cost, second) - base
        totals = base.sum(axis=1)[:, None] + np.column_stack(
            [fallback[:, owner == site].sum(axis=1) for site in range(k)]
        )
        option, site = divmod(int(totals.argmin()), k)
        if totals[option, site] >= first.sum() - 1e-9:
            return sites
        sites[site] = option


def analyse_cluster_count(
    network: Network, demand: FloatArray, config: PlannerConfig, max_clusters: int = 10
) -> ClusterCountAnalysis:
    """Clustering without capacity for each k, with the usual measures for choosing k."""
    coordinates = network.shop_coordinates
    reference = float(coordinates[:, 0].mean())
    plane = to_plane(coordinates, reference)
    by_road = network.metric is Metric.ROAD
    options = _site_options(network) if by_road else None
    spread = (network.between_shops + network.between_shops.T) / 2
    np.fill_diagonal(spread, 0.0)
    rows = []
    for k in range(1, max_clusters + 1):
        model = KMeans(n_clusters=k, n_init=10, random_state=config.random_seed).fit(plane)
        centres = from_plane(model.cluster_centers_, reference)
        labels = model.labels_
        if options is None:
            total = distance_matrix(coordinates, centres)[np.arange(len(plane)), labels].sum()
        else:
            sites = substitute(options, _nearest_options(network, centres), np.ones(len(plane)))
            labels = options[sites].argmin(axis=0)
            total = options[sites].min(axis=0).sum()
        load = np.bincount(labels, weights=demand, minlength=k)
        rows.append(
            {
                "k": k,
                "total_km": float(total),
                "silhouette": _silhouette(spread, labels) if k > 1 else np.nan,
                "largest_load": float(load.max() / config.new_site_capacity_kg),
            }
        )
    table = pd.DataFrame(rows)
    table["improvement"] = -table["total_km"].pct_change()
    return ClusterCountAnalysis(
        table=table,
        elbow=elbow_point(table["k"].to_numpy(float), table["total_km"].to_numpy()),
        minimum_for_capacity=ceil(demand.sum() / config.new_site_capacity_kg),
    )


def propose_sites(
    network: Network,
    demand: FloatArray,
    k: int,
    config: PlannerConfig,
    *,
    weight_by_demand: bool = False,
    max_iterations: int = 40,
) -> SitePlan:
    """Find ``k`` depot sites whose clusters all fit ``config.new_site_capacity_kg``.

    Raises :class:`~pds_resilience.exact.InfeasiblePlanError` when ``k`` sites are too few.
    """
    coordinates = network.shop_coordinates
    reference = float(coordinates[:, 0].mean())
    plane = to_plane(coordinates, reference)
    weights = np.maximum(demand, 1e-9) if weight_by_demand else np.ones(len(demand))
    capacity = np.full(k, config.new_site_capacity_kg)

    start = KMeans(n_clusters=k, n_init=10, random_state=config.random_seed)
    start.fit(plane, sample_weight=weights)
    if network.metric is Metric.ROAD:
        options = _site_options(network)
        chosen = _nearest_options(network, start.cluster_centers_)
        chosen = substitute(options, chosen, weights)
        free = options[chosen].argmin(axis=0)
        chosen, iterations, converged = _capacitated_medians(
            options, chosen, demand, weights, capacity, max_iterations
        )
        sites = network.road.points[chosen]
    else:
        free = start.labels_
        centres, iterations, converged = _constrained_kmeans(
            plane, start.cluster_centers_, demand, weights, capacity, max_iterations
        )
        sites = from_plane(centres, reference)

    # Number the sites from north to south, so that they read in order on the map.
    north_first = np.argsort(-sites[:, 0], kind="stable")
    sites = sites[north_first]
    if network.metric is Metric.ROAD:
        distances = options[chosen[north_first]].T
    else:
        distances = distance_matrix(coordinates, sites)
    # Sites are now fixed, so the final assignment minimises distance like every other plan.
    assignment = solve_assignment(distances, demand, capacity).assignment
    assigned_km = distances[np.arange(len(demand)), assignment]
    return SitePlan(
        sites=sites,
        assignment=assignment,
        distances=distances,
        demand=demand,
        capacity_kg=config.new_site_capacity_kg,
        pairing=pair_shops(network.between_shops, demand, assignment, assigned_km, config),
        iterations=iterations,
        converged=converged,
        unconstrained_loads=np.bincount(free, weights=demand, minlength=k),
    )


def _constrained_kmeans(
    plane: FloatArray,
    centres: FloatArray,
    demand: FloatArray,
    weights: FloatArray,
    capacity: FloatArray,
    max_iterations: int,
) -> tuple[FloatArray, int, bool]:
    k = len(centres)
    best = np.inf
    for iteration in range(1, max_iterations + 1):
        squared = ((plane[:, None, :] - centres[None, :, :]) ** 2).sum(axis=2)
        labels = solve_assignment(weights[:, None] * squared, demand, capacity).assignment
        total = np.bincount(labels, weights=weights, minlength=k)
        moved = centres.copy()
        used = total > 0
        for axis in range(2):
            sums = np.bincount(labels, weights=weights * plane[:, axis], minlength=k)
            moved[used, axis] = sums[used] / total[used]
        inertia = float((weights * ((plane - moved[labels]) ** 2).sum(axis=1)).sum())
        if inertia >= best * (1 - _MIN_IMPROVEMENT):
            return centres, iteration, True
        best, centres = inertia, moved
    return centres, max_iterations, False


def _capacitated_medians(
    options: FloatArray,
    chosen: IntArray,
    demand: FloatArray,
    weights: FloatArray,
    capacity: FloatArray,
    max_iterations: int,
) -> tuple[IntArray, int, bool]:
    cost = options * weights
    best = np.inf
    for iteration in range(1, max_iterations + 1):
        labels = solve_assignment(cost[chosen].T, demand, capacity).assignment
        moved = np.array(
            [
                cost[:, labels == site].sum(axis=1).argmin() if (labels == site).any() else option
                for site, option in enumerate(chosen)
            ]
        )
        total = float(cost[moved[labels], np.arange(len(labels))].sum())
        if total >= best * (1 - _MIN_IMPROVEMENT):
            return chosen, iteration, True
        best, chosen = total, moved
    return chosen, max_iterations, False


def site_table(plan: SitePlan, network: Network) -> pd.DataFrame:
    """One row per proposed site, with the nearest depot in use today."""
    to_depot = distance_matrix(plan.sites, network.depot_coordinates)
    nearest = to_depot.argmin(axis=1)
    k = len(plan.sites)
    shops = np.bincount(plan.assignment, minlength=k)
    km = np.bincount(
        plan.assignment,
        weights=plan.distances[np.arange(len(plan.assignment)), plan.assignment],
        minlength=k,
    )
    return pd.DataFrame(
        {
            "site": np.arange(1, k + 1),
            "latitude": plan.sites[:, 0],
            "longitude": plan.sites[:, 1],
            "shops": shops,
            "demand_kg": plan.loads,
            "utilisation": plan.loads / plan.capacity_kg,
            "direct_km": km,
            "mean_km": np.divide(km, shops, out=np.zeros_like(km), where=shops > 0),
            "nearest_depot": [network.depots[i].name for i in nearest],
            "km_to_nearest_depot": to_depot[np.arange(k), nearest],
        }
    )
