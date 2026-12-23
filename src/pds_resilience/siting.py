"""Capacitated k-means for depot siting (thesis section 3.7).

The assignment step is solved exactly under capacity (constrained k-means, Bradley, Bennett
and Demiriz, 2000) and the update step moves each site to the mean of its shops. Both steps
lower the same squared-distance objective, so the procedure settles instead of cycling.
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
from .network import IntArray, Network
from .pairing import Pairing, pair_shops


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
    """Latitude and longitude of each proposed depot."""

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


def elbow_point(counts: FloatArray, values: FloatArray) -> int:
    """Return the elbow of a falling convex curve by the Kneedle rule.

    After scaling both axes to 0-1, the elbow is the point furthest below the straight line
    that joins the two ends (Satopaa et al., 2011).
    """
    x = (counts - counts[0]) / (counts[-1] - counts[0])
    y = (values - values[-1]) / (values[0] - values[-1])
    return int(counts[np.argmax(1 - x - y)])


def analyse_cluster_count(
    network: Network, demand: FloatArray, config: PlannerConfig, max_clusters: int = 10
) -> ClusterCountAnalysis:
    """Plain k-means for each k, with the usual measures for choosing k."""
    coordinates = network.shop_coordinates
    reference = float(coordinates[:, 0].mean())
    plane = to_plane(coordinates, reference)
    rows = []
    for k in range(1, max_clusters + 1):
        model = KMeans(n_clusters=k, n_init=10, random_state=config.random_seed).fit(plane)
        centres = from_plane(model.cluster_centers_, reference)
        total = distance_matrix(coordinates, centres)[np.arange(len(plane)), model.labels_].sum()
        load = np.bincount(model.labels_, weights=demand, minlength=k)
        rows.append(
            {
                "k": k,
                "total_km": float(total),
                "silhouette": float(silhouette_score(plane, model.labels_)) if k > 1 else np.nan,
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
    centres = start.cluster_centers_
    unconstrained_loads = np.bincount(start.labels_, weights=demand, minlength=k)

    best = np.inf
    converged = False
    iterations = 0
    while iterations < max_iterations and not converged:
        iterations += 1
        squared = ((plane[:, None, :] - centres[None, :, :]) ** 2).sum(axis=2)
        labels = solve_assignment(weights[:, None] * squared, demand, capacity).assignment
        total = np.bincount(labels, weights=weights, minlength=k)
        moved = centres.copy()
        used = total > 0
        for axis in range(2):
            sums = np.bincount(labels, weights=weights * plane[:, axis], minlength=k)
            moved[used, axis] = sums[used] / total[used]
        inertia = float((weights * ((plane - moved[labels]) ** 2).sum(axis=1)).sum())
        if inertia >= best * (1 - 1e-4):
            converged = True
        else:
            best, centres = inertia, moved

    # Number the sites from north to south, so that they read in order on the map.
    north_first = np.argsort(-centres[:, 1])
    sites = from_plane(centres[north_first], reference)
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
        pairing=pair_shops(coordinates, demand, assignment, assigned_km, config),
        iterations=iterations,
        converged=converged,
        unconstrained_loads=unconstrained_loads,
    )


def site_table(plan: SitePlan, network: Network) -> pd.DataFrame:
    """One row per proposed site, with the nearest depot in use today."""
    depot_coordinates = np.array([(d.latitude, d.longitude) for d in network.depots])
    to_depot = distance_matrix(plan.sites, depot_coordinates)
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
