"""Reproduction of the original Phase 4 calculations.

These functions repeat the original scripts rule for rule, including their known faults, so
that every difference between the earlier results and this package can be explained. They are
used for validation only. Planning code never calls them. They always measure
straight lines, as the thesis did.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from .geo import FloatArray, distance_matrix
from .network import IntArray, Metric, Network
from .planning import Method, make_plan

# Values read from the Phase 4 output workbooks.
PHASE4_NEAREST_KM = 8709.417395
PHASE4_SIX_DEPOT_KM = 10033.040291
PHASE4_FIVE_DEPOT_KM = 10400.741026
PHASE4_MONTHLY_MOVES = {
    "2024-09": 64,
    "2024-10": 51,
    "2024-11": 1,
    "2024-12": 35,
    "2025-01": 76,
    "2025-02": 76,
    "2025-03": 51,
    "2025-04": 73,
    "2025-05": 14,
    "2025-06": 0,
    "2025-07": 50,
    "2025-08": 76,
}

_VEHICLE_KG = 12_000
_MAX_SEPARATION_KM = 5
_MIN_SAVING_KM = 2


@dataclass(frozen=True)
class Phase4Result:
    assignment: IntArray
    reported_km: float
    """Cluster total as written by the original script: each paired run is counted twice."""

    corrected_km: float
    """The same plan with each paired run counted once."""

    pairs: int


def phase4_pair_first(
    network: Network, demand: FloatArray, closed: tuple[str, ...] = ()
) -> Phase4Result:
    """Repeat ``code1.py`` and ``code for depot shut down.py``."""
    network = network.measured_by(Metric.STRAIGHT)
    open_depots = np.flatnonzero(network.open_mask(closed))
    to_depot = network.distances[:, open_depots]
    between = distance_matrix(network.shop_coordinates, network.shop_coordinates)
    n = network.n_shops

    first, second = np.triu_indices(n, k=1)
    separation = between[first, second]
    close = (separation <= _MAX_SEPARATION_KM) & (demand[first] + demand[second] <= _VEHICLE_KG)
    first, second, separation = first[close], second[close], separation[close]
    saving = (np.maximum(to_depot[first], to_depot[second]) - separation[:, None]).max(axis=1)
    keep = saving >= _MIN_SAVING_KM
    first, second, saving = first[keep], second[keep], saving[keep]

    used = np.zeros(n, dtype=bool)
    units: list[tuple[int, ...]] = []
    for index in np.argsort(-saving, kind="stable"):
        i, j = int(first[index]), int(second[index])
        if not used[i] and not used[j]:
            used[[i, j]] = True
            units.append((i, j))
    n_pairs = len(units)
    units += [(int(i),) for i in np.flatnonzero(~used)]

    remaining = network.capacity[open_depots].copy()
    assignment = np.full(n, -1, dtype=np.int64)
    reported = corrected = 0.0
    for unit in units:
        load = demand[list(unit)].sum()
        run = to_depot[list(unit)].min(axis=0)
        if len(unit) == 2:
            run = run + between[unit]
        run = np.where(remaining >= load, run, np.inf)
        depot = int(run.argmin())
        if not np.isfinite(run[depot]):
            continue
        remaining[depot] -= load
        assignment[list(unit)] = open_depots[depot]
        corrected += run[depot]
        reported += run[depot] * len(unit)
    return Phase4Result(assignment, float(reported), float(corrected), n_pairs)


def phase4_monthly_moves(network: Network, baseline: IntArray, demand: FloatArray) -> int:
    """Repeat ``monthly code.py``: farthest shop first, to the lowest penalised cost."""
    network = network.measured_by(Metric.STRAIGHT)
    assignment = baseline.copy()
    capacity = network.capacity
    loads = np.bincount(assignment, weights=demand, minlength=network.n_depots)
    for source in range(network.n_depots):
        while loads[source] > capacity[source]:
            members = np.flatnonzero(assignment == source)
            members = members[np.argsort(-network.distances[members, source], kind="stable")]
            for shop in members:
                cost = network.distances[shop] * (1 + loads / capacity)
                cost = np.where(loads + demand[shop] > capacity, np.inf, cost)
                cost[source] = np.inf
                target = int(cost.argmin())
                if np.isfinite(cost[target]):
                    loads[source] -= demand[shop]
                    loads[target] += demand[shop]
                    assignment[shop] = target
                    break
            else:
                break
    return int((assignment != baseline).sum())


def reproduction_table(network: Network) -> pd.DataFrame:
    """Compare the Phase 4 output files with a fresh run of the original rules."""
    network = network.measured_by(Metric.STRAIGHT)
    supplied = network.source_mean_demand
    six = phase4_pair_first(network, supplied)
    five = phase4_pair_first(network, supplied, ("CSK",))
    nearest = make_plan(network, Method.NEAREST)
    rows = [
        ("Nearest depot, total km", PHASE4_NEAREST_KM, nearest.direct_km),
        ("Six depots with pairing, total km", PHASE4_SIX_DEPOT_KM, six.reported_km),
        ("CRO South closed with pairing, total km", PHASE4_FIVE_DEPOT_KM, five.reported_km),
        (
            "Shops moved over 12 months",
            sum(PHASE4_MONTHLY_MOVES.values()),
            sum(
                phase4_monthly_moves(network, six.assignment, network.source_monthly_demand[period])
                for period in PHASE4_MONTHLY_MOVES
            ),
        ),
    ]
    table = pd.DataFrame(rows, columns=["result", "phase4_file", "reproduced"])
    table["matches"] = np.isclose(table["phase4_file"], table["reproduced"], atol=0.01)
    return table


def correction_table(network: Network) -> pd.DataFrame:
    """Show what each correction does to the six-depot plan, one step at a time."""
    network = network.measured_by(Metric.STRAIGHT)
    supplied, true = network.source_mean_demand, network.mean_demand
    original = phase4_pair_first(network, supplied)
    aligned = phase4_pair_first(network, true)
    heuristic = make_plan(network, Method.HEURISTIC)
    exact = make_plan(network, Method.EXACT)

    def peak(assignment: IntArray) -> float:
        loads = np.bincount(assignment, weights=true, minlength=network.n_depots)
        return float((loads / network.capacity).max())

    def direct(assignment: IntArray) -> float:
        return float(network.distances[np.arange(network.n_shops), assignment].sum())

    rows = [
        (
            "Original script as reported",
            original.reported_km,
            direct(original.assignment),
            peak(original.assignment),
        ),
        (
            "Paired runs counted once",
            original.corrected_km,
            direct(original.assignment),
            peak(original.assignment),
        ),
        (
            "Demand records moved to their shops",
            aligned.corrected_km,
            direct(aligned.assignment),
            peak(aligned.assignment),
        ),
        (
            "This package, penalty heuristic",
            heuristic.delivery_km,
            heuristic.direct_km,
            heuristic.peak_utilisation,
        ),
        ("This package, exact optimum", exact.delivery_km, exact.direct_km, exact.peak_utilisation),
    ]
    return pd.DataFrame(rows, columns=["step", "delivery_km", "direct_km", "peak_utilisation"])
